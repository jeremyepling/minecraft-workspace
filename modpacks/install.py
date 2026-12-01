"""Install a versioned Minecraft test pack into a dedicated instance."""

import argparse
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import tomllib
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from zipfile import BadZipFile, ZipFile


HERE = Path(__file__).resolve().parent
STATE = ".minecraft-test-pack.json"
USER_AGENT = "jeremyepling/minecraft-workspace test packs (github.com/jeremyepling/minecraft-workspace)"


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def jar_name(name):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.+()-]*\.jar", name, re.IGNORECASE):
        raise ValueError(f"Expected a jar basename, got {name!r}")
    return name


def open_url(url):
    if urlsplit(url).scheme != "https":
        raise ValueError(f"Expected an HTTPS URL, got {url}")
    request = Request(url, headers={"User-Agent": USER_AGENT})
    return urlopen(request, timeout=30)


def mod_identities(path):
    with ZipFile(path) as jar:
        names = set(jar.namelist())
        if "fabric.mod.json" in names:
            mod = json.loads(jar.read("fabric.mod.json"))
            yield "fabric", mod["id"], mod.get("version")
        for name in ("META-INF/neoforge.mods.toml", "META-INF/mods.toml"):
            if name in names:
                metadata = tomllib.loads(jar.read(name).decode("utf-8"))
                loader = "neoforge" if name == "META-INF/neoforge.mods.toml" else "forge"
                yield from ((loader, mod["modId"], mod.get("version")) for mod in metadata.get("mods", []))


def mod_ids(path):
    return {mod_id for _, mod_id, _ in mod_identities(path)}


def artifact(directory, mod_id, pack, expected_commit=None):
    metadata = read_json(directory / "metadata.json")
    jar = directory / jar_name(metadata["jar"])
    expected = {key: pack[key] for key in ("target", "minecraft", "loader")}
    expected["mod_id"] = mod_id
    for key, value in expected.items():
        if metadata.get(key) != value:
            raise ValueError(f"{directory} has {key}={metadata.get(key)!r}, expected {value!r}")
    if (not re.fullmatch(r"[0-9a-f]{40}", metadata["commit"])
            or (expected_commit and metadata["commit"] != expected_commit)):
        raise ValueError(f"{directory} is not from the expected Git revision")
    if not metadata["version"] or sha256(jar) != metadata["sha256"].lower():
        raise ValueError(f"Missing version or checksum mismatch for {jar}")
    if (pack["loader"], mod_id, metadata["version"]) not in set(mod_identities(jar)):
        raise ValueError(f"{jar} does not declare {mod_id} {metadata['version']} for {pack['loader']}")
    return jar, metadata


def gh_json(*args):
    return json.loads(subprocess.check_output(["gh", *args], text=True, encoding="utf-8"))


def fetch(repo, branch, workflow, run_id, target, destination):
    if run_id is None:
        runs = gh_json("run", "list", "--repo", repo, "--workflow", workflow, "--branch", branch,
                       "--event", "push", "--status", "success", "--limit", "1", "--json", "databaseId")
        if not runs:
            raise ValueError(f"No successful {workflow} push run for {repo} on {branch}")
        run_id = str(runs[0]["databaseId"])
    if not run_id.isascii() or not run_id.isdecimal():
        raise ValueError(f"Expected a numeric GitHub Actions run ID, got {run_id!r}")
    run = gh_json("api", f"repos/{repo}/actions/runs/{run_id}")
    if (run["conclusion"] != "success"
            or run["event"] not in ("push", "workflow_dispatch")
            or (run.get("head_repository") or {}).get("full_name", "").casefold() != repo.casefold()
            or run["path"].partition("@")[0] != f".github/workflows/{workflow}"
            or (branch and run["head_branch"] != branch)):
        raise ValueError(f"Run {run['html_url']} is outside the designated successful workflow, branch, or source")
    subprocess.run(["gh", "run", "download", run_id, "--repo", repo, "--name", f"mod-{target}",
                    "--dir", str(destination)], check=True)
    return run


def pinned_file(pin, cache_dirs, stage, offline):
    filename = jar_name(pin["filename"])
    for directory in cache_dirs:
        cached = directory / filename
        if cached.is_file() and sha256(cached) == pin["sha256"]:
            return cached
    if offline:
        raise ValueError(f"Add the pinned {filename} to --cache, or omit --offline to download it")
    path = stage / filename
    with open_url(pin["url"]) as response, path.open("wb") as output:
        shutil.copyfileobj(response, output)
    if sha256(path) != pin["sha256"]:
        raise ValueError(f"Checksum mismatch for pinned download {filename}")
    return path


def entries(args, pack, stage):
    local = dict(args.artifact)
    runs = dict(args.run)
    keys = pack["profiles"][args.profile][args.side]
    used_artifacts = set(keys) & pack["artifacts"].keys()
    unused = (local.keys() | runs.keys()) - used_artifacts
    if unused or local.keys() & runs.keys():
        raise ValueError(f"Supply exactly one source per requested artifact; unused sources: {sorted(unused)}")

    jars = {}
    for key in keys:
        if key in pack["pins"]:
            pin = pack["pins"][key]
            path = pinned_file(pin, args.cache, stage, args.offline)
            jars[jar_name(pin["filename"])] = {"path": path, "sha256": pin["sha256"], "source": pin["url"]}
            continue
        run = None
        if key in local:
            directory = Path(local[key])
        else:
            if args.offline or (key not in runs and args.branch is None):
                raise ValueError(f"Supply --artifact {key}=DIRECTORY, --run {key}=RUN_ID, or --branch BRANCH")
            directory = stage / key
            run = fetch(pack["artifacts"][key], args.branch, args.workflow, runs.get(key), pack["target"], directory)
        path, metadata = artifact(directory, key, pack, run["head_sha"] if run else None)
        jars[f"{key}-development.jar"] = {
            "path": path,
            "sha256": metadata["sha256"].lower(),
            "source": run["html_url"] if run else str(directory.resolve()),
            "commit": metadata["commit"],
            "version": metadata["version"],
        }
    return jars


@contextmanager
def instance_lock(instance):
    if not instance.is_dir():
        raise ValueError(f"Create the test instance first: {instance}")
    lock = instance / ".minecraft-test-pack.lock"
    try:
        lock.mkdir()
    except FileExistsError as error:
        raise ValueError(f"Pack update is already in progress or needs recovery: {lock}") from error
    try:
        yield
    finally:
        lock.rmdir()


def install(instance, profile, side, target, jars):
    with instance_lock(instance), tempfile.TemporaryDirectory(prefix=".pack-update-", dir=instance) as temp:
        mods = instance / "mods"
        state = instance / STATE
        if mods.is_symlink() or state.is_symlink() or mods.is_junction():
            raise ValueError("The instance mods directory and pack state must be local to the instance")
        previous = read_json(state) if state.is_file() else {"jars": {}, "target": target, "side": side}
        if previous["target"] != target or previous["side"] != side:
            raise ValueError("Use a separate instance for a different Minecraft target or side")
        old_jars = previous["jars"]
        paths = {name: mods / jar_name(name) for name in old_jars.keys() | jars.keys()}
        for name, path in paths.items():
            if path.is_symlink() or (path.exists() and not path.is_file()):
                raise ValueError(f"Cannot manage non-regular file {path}")
            allowed = {entry[name]["sha256"] for entry in (old_jars, jars) if name in entry}
            if path.exists() and sha256(path) not in allowed:
                raise ValueError(f"Managed jar was modified or would overwrite a different file: {path}")
            if path.with_suffix(".jar.disabled").exists():
                raise ValueError(f"Review the disabled jar before updating: {path.with_suffix('.jar.disabled')}")
        desired_ids = set()
        for entry in jars.values():
            ids = mod_ids(entry["path"])
            if desired_ids.intersection(ids):
                raise ValueError(f"Duplicate mod ID in pack input {entry['path']}")
            desired_ids.update(ids)
        for path in mods.glob("*.jar"):
            if path.name not in paths and desired_ids.intersection(mod_ids(path)):
                raise ValueError(f"Remove the duplicate unmanaged mod from this test instance: {path}")

        prepared = Path(temp)
        backup = prepared / "backup"
        backup.mkdir()
        changes = {}
        for name, path in paths.items():
            if name in jars:
                if path.exists() and sha256(path) == jars[name]["sha256"]:
                    continue
                staged = prepared / name
                shutil.copyfile(jars[name]["path"], staged)
                if sha256(staged) != jars[name]["sha256"]:
                    raise ValueError(f"Pack input changed during update: {jars[name]['path']}")
                changes[path] = staged
            elif path.exists():
                changes[path] = None
        output = {"target": target, "profile": profile, "side": side, "jars": {
            name: {key: value for key, value in entry.items() if key != "path"} for name, entry in jars.items()
        }}
        manifest = prepared / STATE
        manifest.write_text(json.dumps(output, indent=2) + "\n", encoding="utf-8")
        changes[state] = manifest
        mods.mkdir(exist_ok=True)
        for path in changes:
            if path.exists():
                shutil.copyfile(path, backup / path.name)
        applied = []
        try:
            for path, staged in changes.items():
                if staged is None:
                    path.unlink()
                else:
                    staged.replace(path)
                applied.append(path)
        except OSError:
            for path in reversed(applied):
                saved = backup / path.name
                if saved.is_file():
                    saved.replace(path)
                else:
                    path.unlink()
            raise
    print(f"{instance}: {profile} ({target}, {side}), {len(jars)} jars; see {STATE}")


def assignment(value):
    key, separator, source = value.partition("=")
    if not key or not separator or not source:
        raise argparse.ArgumentTypeError("Expected MOD_ID=VALUE")
    return key, source


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile")
    parser.add_argument("--definition", type=Path, default=HERE / "26.3-neoforge.json")
    parser.add_argument("--side", choices=("client", "server"), default="client")
    parser.add_argument("--instance", type=Path, action="append", required=True,
                        help="game directory; repeat to install the same resolved build into multiple instances")
    parser.add_argument("--artifact", type=assignment, action="append", default=[], metavar="MOD_ID=DIRECTORY")
    parser.add_argument("--run", type=assignment, action="append", default=[], metavar="MOD_ID=RUN_ID")
    parser.add_argument("--branch", help="use the latest successful CI push run on this designated branch")
    parser.add_argument("--workflow", default="build.yml", help="workflow filename for branch-based selection")
    parser.add_argument("--cache", type=Path, action="append", default=[], help="search this directory for pinned jars")
    parser.add_argument("--offline", action="store_true", help="use only local artifacts and cached pinned jars")
    args = parser.parse_args()
    try:
        pack = read_json(args.definition)
        if args.profile not in pack["profiles"] or args.side not in pack["profiles"][args.profile]:
            raise ValueError(f"Unknown profile/side: {args.profile}/{args.side}; profiles: {', '.join(pack['profiles'])}")
        if len(dict(args.artifact)) != len(args.artifact) or len(dict(args.run)) != len(args.run):
            raise ValueError("Specify each artifact source once")
        with tempfile.TemporaryDirectory(prefix="minecraft-test-pack-") as temp:
            jars = entries(args, pack, Path(temp))
            for instance in args.instance:
                install(instance.resolve(), args.profile, args.side, pack["target"], jars)
    except (OSError, ValueError, KeyError, TypeError, BadZipFile, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Test pack: {error}\n")


if __name__ == "__main__":
    main()
