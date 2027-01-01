"""Protected headless preparation. Never called by rendering or Quick Play."""
import argparse
import io
from pathlib import Path
import shutil
import subprocess
import tempfile
import zipfile

import ecosystem
import workbench as wb
import workbench_fixtures as fixtures
import workbench_persistence as persistence
import workbench_playtest as pt
import workbench_queue as queue
from playtest import field_day, practice, sync_jar, world_recipe

TARGET = pt.TARGET
FABRIC = "26.3-fabric"


def generator(mod_id, checkout=None):
    sources = [Path(field_day.__file__), Path(world_recipe.__file__), Path(practice.__file__)]
    return pt.fingerprint([sync_jar.digest(field_day.LAYOUT), persistence.station_digest(mod_id, "sha512"),
                           *[sync_jar.digest(p) for p in sources],
                           persistence.adapter_digest(checkout) if checkout else None])


def runtime(target, version):
    game, loader = target.rsplit("-", 1)
    root = wb.HOME / "manual-playtests/frenchies-field-day"
    choices = [root / "runtimes" / target]
    if target == TARGET:
        choices += [root / "rectangle-cube-c60db0b-runtime-268", root / "server"]
    if target == FABRIC:
        choices.append(root / "fabric")
    for path in choices:
        if not (path / "eula.txt").is_file() or "eula=true" not in (path / "eula.txt").read_text().splitlines():
            continue
        if loader == "neoforge" and (path / world_recipe.neoforge_args(version)).is_file():
            return path
        if loader == "fabric" and all((path / n).is_file() for n in ("server.jar", "fabric-server-launch.jar")):
            loaders = list((path / "libraries/net/fabricmc/fabric-loader").glob("*/fabric-loader-*.jar"))
            if len(loaders) == 1 and loaders[0].parent.name == version:
                return path


def verified_jar(artifact, mod_id, target):
    game, loader = target.rsplit("-", 1)
    jar = queue.artifact_path(artifact["sha512"])
    name = artifact["name"]
    pt.require(Path(name).name == name and ":" not in name and name.startswith(f"{mod_id}-{target}-") and name.endswith(".jar")
               and jar.is_file() and sync_jar.digest(jar) == artifact["sha512"], pt.STALE)
    with zipfile.ZipFile(jar) as z:
        pt.require(sync_jar.read_mod_ids(z, loader) == {mod_id} and sync_jar.targets_game(z, mod_id, game, loader)
                   and sync_jar.pack_filename(jar, game, loader) == name and not z.testzip(), pt.STALE)
    return jar


def inputs(runtime, target, version):
    if target.endswith("-neoforge"):
        return {"arguments": sync_jar.digest(runtime / world_recipe.neoforge_args(version))}
    api = field_day.inventory(runtime, "fabric")["fabric-api"]
    return {name: sync_jar.digest(runtime / name) for name in ("server.jar", "fabric-server-launch.jar", "mods/" + api)}


def pinned_adapter(stage, spec):
    # Never put a mutable worktree or untracked Python module on the server builder's import path.
    root, revision = Path(spec["checkout"]), spec["revision"]
    paths = ["scripts/field_day", "scripts/provider_matrix.py", "gradle/providers.json", ".github/mod-ci.json"]
    raw = subprocess.check_output(["git", "archive", "--format=zip", revision, "--", *paths], cwd=root)
    checkout = stage / "adapter"
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        archive.extractall(checkout)
    return checkout


def trusted_adapter(spec):
    if spec["modId"] != "frenchies":
        return
    primary = wb.HOME.parent / "frenchies/main"
    revision = ecosystem.git(primary, "rev-parse", "origin/main")
    pt.require(ecosystem.git(primary, "rev-parse", "HEAD") == revision
               and not ecosystem.git(primary, "status", "--porcelain"), pt.STALE)
    files = ("scripts/field_day", "scripts/provider_matrix.py", "gradle/providers.json", ".github/mod-ci.json")
    pt.require(not ecosystem.git(primary, "diff", "--name-only", revision, spec["revision"], "--", *files),
               "Frenchies adapter changed. Use an explicit handoff to review this generator.")


def archive(job, target, version, exercise, runtime_path=None):
    spec = job["spec"]
    mod_id = spec["modId"]
    checkout = Path(spec["checkout"])
    artifact = job["artifacts"][target]
    jar = verified_jar(artifact, mod_id, target)
    source = runtime_path or runtime(target, version)
    pt.require(source, f"Missing {target} {version} server. Configure runtimes/{target} with an accepted EULA.")
    resources = inputs(source, target, version)
    adapter = checkout if mod_id == "frenchies" else None
    gen = generator(mod_id, adapter)
    key = pt.fingerprint([gen, target, version, resources, artifact["sha512"], exercise, spec["revision"]])
    if target == FABRIC and runtime_path is None and source.name == "fabric":
        api = next(k[5:] for k in resources if k.startswith("mods/"))
        jars = {api: resources["mods/" + api], artifact["name"]: artifact["sha512"]}
        loaded = persistence.expected_runtime(source, mod_id, artifact, api)
        path = persistence.cache_path(source, mod_id, loaded, jars, adapter)
    else:
        path = wb.DATA / "baselines" / mod_id / key / "baseline.zip"
    proof = path.parent / "sha512"
    if not path.exists():
        path.parent.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=path.parent.parent) as temp:
            stage = Path(temp) / "result"
            stage.mkdir()
            output = stage / path.name
            command = ["pwsh", "-NoProfile", "-NonInteractive", "-File", str(Path(__file__).resolve().parents[1] /
                       "Build-PracticeWorld.ps1"), "-Workspace", str(wb.HOME), "-Checkout", str(checkout),
                       "-Target", target, "-Runtime", str(source), "-Archive", str(output), "-Version", version,
                       "-Exercise", exercise, "-ModId", mod_id, "-Jar", str(jar), "-Name", artifact["name"]]
            if adapter:
                command += ["-Adapter", str(pinned_adapter(Path(temp), spec))]
            subprocess.run(command, check=True)
            pt.require(gen == generator(mod_id, adapter) and resources == inputs(source, target, version), pt.STALE)
            check(output, mod_id, artifact, target, version, exercise, resources)
            (stage / "sha512").write_text(sync_jar.digest(output), encoding="ascii")
            try:
                stage.rename(path.parent)
            except OSError:
                if not path.is_file():
                    raise
    pt.require(proof.read_text("ascii") == sync_jar.digest(path), "Practice archive changed. Inspect the cache.")
    check(path, mod_id, artifact, target, version, exercise, resources)
    return path


def check(path, mod_id, artifact, target, version, exercise, resources=None):
    recipe = fixtures.read_archive(path)
    api = next((dict(name=k[5:], sha512=v) for k, v in (resources or {}).items() if k.startswith("mods/")), None)
    issues = list(fixtures.differences(recipe, target, mod_id, artifact, version, api))
    pt.require(not issues, "Rebuild Practice Worlds. " + ", ".join(issues))
    pt.require(recipe["practice"]["exercise"] == exercise, "Rebuild with --exercise " + exercise)
    return recipe


def build(args):
    # Only the pinned mod and, for Fabric, the configured API enter the private server.
    game, loader = args.target.rsplit("-", 1)
    with tempfile.TemporaryDirectory() as scratch:
        root = Path(scratch)
        server = root / "template"
        mods = server / "mods"
        mods.mkdir(parents=True)
        shutil.copyfile(args.runtime / "eula.txt", server / "eula.txt")
        shutil.copytree(args.runtime / "libraries", server / "libraries")
        if loader == "fabric":
            for name in ("server.jar", "fabric-server-launch.jar"):
                shutil.copyfile(args.runtime / name, server / name)
            api = field_day.inventory(args.runtime, loader)["fabric-api"]
            shutil.copyfile(args.runtime / "mods" / api, mods / api)
        shutil.copyfile(args.jar, mods / args.name)
        field_day.build(server, args.archive, game, loader, "java", args.adapter or args.checkout, work_dir=root,
                        selected=[args.mod_id], exercise=args.exercise,
                        neoforge_version=args.version if args.target == TARGET else None)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("runtime", "jar", "checkout", "archive"):
        parser.add_argument("--" + key, type=Path, required=True)
    for key in ("name", "target", "exercise", "version", "mod-id"):
        parser.add_argument("--" + key, required=True)
    parser.add_argument("--adapter", type=Path)
    build(parser.parse_args())
