"""Watch published gameplay versions. Only the verification agent can submit a pack for delivery."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
from zipfile import ZipFile

if __package__:
    from . import riverside_delivery as delivery
else:
    import riverside_delivery as delivery

require = delivery.require
WORKSPACE = Path(__file__).resolve().parents[2]
ROOT = Path(os.environ.get("MINECRAFT_WORKSPACE", WORKSPACE.parent))
REPO = ROOT / "riverside"
PROJECTS = json.loads((WORKSPACE / "ecosystem.json").read_bytes())["projects"]
FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)
SHA = re.compile("[a-f0-9]{40}")


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args], timeout=60, creationflags=FLAGS,
                                   env=dict(os.environ, GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never"),
                                   stderr=subprocess.DEVNULL)


def published(project):
    repo = ROOT / project["checkout"]
    url = "https://github.com/" + project["repository"] + ".git"
    require(project["repository"].startswith("jeremyepling/") and project["branch"] == "main"
            and git(repo, "remote", "get-url", "origin").decode().strip() == url,
            "Unexpected main or origin for " + project["key"])
    tip, ref = git(repo, "ls-remote", "--exit-code", url, "refs/heads/main").decode().split()
    require(ref == "refs/heads/main" and SHA.fullmatch(tip), "Invalid published head")
    try:
        git(repo, "cat-file", "-e", tip + "^{commit}")
    except subprocess.CalledProcessError:
        # As in Workbench UI delivery, fetch the exact object without moving a local ref.
        git(repo, "fetch", "--no-write-fetch-head", "--no-tags", "--no-auto-maintenance", url, tip)
    if project["key"] == "riverside":
        return tip
    props = git(repo, "show", tip + ":gradle.properties").decode()
    value, = re.findall(r"(?m)^mod_version[ \t]*=[ \t]*([^\s]+)[ \t]*\r?$", props)
    delivery.version(value)
    return dict(project=project["key"], revision=tip, version=value)


def heads():
    selected = [p for p in PROJECTS if p["key"] == "riverside" or
                (p["kind"] == "mod" and p.get("modId") in delivery.IDS)]
    with ThreadPoolExecutor(max_workers=5) as pool:
        result = {p.get("modId", p["key"]): tip for p, tip in zip(selected, pool.map(published, selected))}
    base = result.pop("riverside")
    require(set(result) == set(delivery.IDS), "Unexpected gameplay projects")
    return base, result


def manifest(revision):
    require(SHA.fullmatch(revision), "Expected a full Riverside revision")
    return git(REPO, "show", revision + ":riverside/pack.json")


def release(revision):
    source = git(REPO, "show", revision + ":riverside/pack.py").decode()
    value, = re.findall(r"""(?m)^VERSION\s*=\s*['"](\d+\.\d+\.\d+)['"]""", source)
    return value


def plan(base, versions):
    current = delivery.pins(json.loads(manifest(base)))
    changes = {mod: dict(info, previous=current[mod]["version"]) for mod, info in versions.items()
               if delivery.version(info["version"]) > delivery.version(current[mod]["version"])}
    return dict(base=base, updates=changes)


def local_main(revision):
    require(git(REPO, "branch", "--show-current").strip() == b"main" and
            git(REPO, "rev-parse", "HEAD").decode().strip() == revision and
            not git(REPO, "status", "--porcelain"), "Wait for clean published Riverside main")


def write(path, value):
    delivery.sync.write_marker(path, json.dumps(value, indent=2))


def vetted(base, revision):
    before, after = manifest(base), manifest(revision)
    git(REPO, "merge-base", "--is-ancestor", base, revision)
    require(delivery.version(release(revision)) > delivery.version(release(base)), "Bump the private version")
    job = delivery.checked_job(WORKSPACE / ".workbench/history.sqlite3", revision, hashlib.sha256(after).hexdigest())
    return dict(base=base, revision=revision, version=release(revision), job=job,
                loader=json.loads(after)["loader"], changes=delivery.upgrades(json.loads(before), json.loads(after)))


@contextmanager
def pinned_tools(revision):
    """Run Riverside with the same dependencies used by the offline workflow."""
    pins = json.loads(git(REPO, "show", revision + ":riverside/toolchain.json"))
    with tempfile.TemporaryDirectory() as folder:
        previous = {}
        try:
            for project, key in (("modpack-toolkit", "MODPACK_TOOLKIT_ROOT"), ("quest-atlas", "QUEST_ATLAS_ROOT")):
                tip = pins[project]
                require(SHA.fullmatch(tip), "Unexpected toolchain revision")
                file = Path(folder) / (project + ".zip")
                git(ROOT / project, "archive", "--format=zip", "-o", str(file), tip)
                with ZipFile(file) as snapshot:
                    snapshot.extractall(Path(folder) / project)
                previous[key] = os.environ.get(key)
                os.environ[key] = str(Path(folder) / project)
            yield
        finally:
            for key, value in previous.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value


def trial_check(trial, archive):
    from modrinth import build
    log = (trial / "test.log").read_text("utf8", errors="replace")
    require("Minecraft playtest: all sound muted" in log and "mouse capture blocked, window hidden" in log,
            "Missing protected Survival client markers")
    env = dict(os.environ, PYTHONPATH=str(WORKSPACE / ".tools/project-checks/python"))
    for args in (["riverside/checks/portable/check_bootstrap.py", str(trial)],
                 ["riverside/recipes.py", "--capture", str(trial)]):
        subprocess.run([sys.executable, "-B", *args], check=True, cwd=REPO, env=env, creationflags=FLAGS)
    # Rebuild from the checked stage and compare uncompressed contents, not ZIP timestamps.
    with tempfile.TemporaryDirectory() as folder:
        reference = Path(folder) / "reference.mrpack"
        build(trial.parent / "stage", reference)
        with ZipFile(reference) as expected, ZipFile(archive) as actual:
            require(sorted(expected.namelist()) == sorted(actual.namelist()) and
                    all(actual.read(path) == expected.read(path) for path in expected.namelist()),
                    "Private archive differs from verified Survival stage")
    return delivery.checksum(trial / "test.log")


def enqueue(home, state, base, revision, trial):
    require(not (state / "pending.json").exists(), "An earlier pack is pending")
    current, versions = heads()
    require(current == revision, "Riverside main moved")
    local_main(revision)
    record = vetted(base, revision)
    for mod, change in record["changes"].items():
        require(change["new"]["version"] == versions[mod]["version"], "Published version moved for " + mod)
    sys.path.insert(0, str(REPO / "riverside"))
    import pack
    profile = pack.live_profile()
    require(delivery.sync.repair_directory(profile), "Missing repair enrollment")
    archive = home / f"Riverside-{record['version']}.mrpack"
    require(archive.resolve() == archive, "Redirected private pack")
    record.update(profile=str(profile), archiveSha256=delivery.checksum(archive))
    record["survivalLogSha256"] = trial_check(trial.resolve(), archive)
    with tempfile.TemporaryDirectory() as folder:
        delivery.extract(archive, record, Path(folder))
        record["sources"] = {}
        for mod, change in record["changes"].items():
            source = Path(folder) / change["new"]["name"]
            tip = versions[mod]["revision"]
            job = delivery.checked_jar(WORKSPACE / ".workbench/history.sqlite3", mod, tip, source)
            record["sources"][mod] = dict(revision=tip, job=job)
    with tempfile.NamedTemporaryFile(dir=state, mode="w", delete=False) as f:
        json.dump(record, f, indent=2)
    # A concurrent submission must never replace an approved pack.
    try:
        os.link(f.name, state / "pending.json")
    finally:
        Path(f.name).unlink()
    return dict(state="queued", **record)


def install(home, state, current):
    pending = state / "pending.json"
    request = json.loads(pending.read_bytes())
    revision = request["revision"]
    require(revision == current, "Riverside main moved after verification")
    local_main(revision)
    for key, value in vetted(request["base"], revision).items():
        if key != "job":  # An identical commit may have a newer passing job.
            require(request[key] == value, "Queued release changed")
    with pinned_tools(revision):
        result = delivery.deliver(REPO, home, request, WORKSPACE / ".workbench/history.sqlite3")
    if result == "installed":
        write(state / "installed.json", request)
        (state / "attempt.json").unlink(missing_ok=True)
        pending.unlink()
    return dict(state=result, version=request["version"], mods=list(request["changes"]))


def agent(state, request):
    prompt = (WORKSPACE / "docs/riverside-agent.md").read_text("utf8") + "\n" + json.dumps(request)
    # Resolve the installed CLI at run time, including after a Windows Store update.
    pwsh = Path(os.environ["LOCALAPPDATA"]) / "Microsoft/WindowsApps/pwsh.exe"
    cmd = [str(pwsh) if pwsh.exists() else "pwsh.exe", "-NoProfile", "-NonInteractive", "-File", str(WORKSPACE / "Start-RiversideAgent.ps1"),
           "-Result", str(state / "agent-result.txt")]
    result = subprocess.run(cmd, input=prompt.encode("utf8"), stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, cwd=ROOT, creationflags=FLAGS)
    require(result.returncode == 0, f"Verification agent exited {result.returncode}. Check Codex login and agent-result.txt")


def watch(home, state):
    if (home / "Pause.txt").exists():
        return dict(state="paused")
    current, versions = heads()
    attempt = state / "attempt.json"
    previous = json.loads(attempt.read_bytes()) if attempt.is_file() else {}
    pending = state / "pending.json"
    if pending.exists():
        queued = json.loads(pending.read_bytes())
        if current == queued["revision"] and all(
                versions[mod]["version"] == change["new"]["version"] for mod, change in queued["changes"].items()):
            return install(home, state, current)
        # Recheck a superseded pack without losing the last installed versions.
        local_main(current)
        previous = dict(request=plan(queued["base"], versions), count=0, retryAfter=0)
        write(attempt, previous)
        os.replace(pending, state / "superseded.json")
    # A push may have succeeded without delivery. Keep all changes since the
    # last installed base even if another mod was published in the meantime.
    base = previous["request"]["base"] if previous else current
    request = plan(base, versions)
    if not request["updates"]:
        require(not previous, "Review interrupted update after a version rollback")
        return dict(state="current", revision=current)
    local_main(current)
    same = previous.get("request") == request
    if same and time.time() < previous["retryAfter"]:
        return dict(state="retry scheduled", retryAfter=previous["retryAfter"], request=request)
    count = previous["count"] + 1 if same else 1
    record = dict(request=request, count=count, retryAfter=time.time() + 3600)
    write(attempt, record)
    write(state / "status.json", dict(state="verifying", request=request, started=time.time()))
    try:
        agent(state, dict(request, currentRiverside=current))
        require((state / "pending.json").is_file(), "No verified candidate. See agent-result.txt")
    except Exception as exc:
        record.update(error=str(exc), retryAfter=time.time() + min(86400, 3600 * 2 ** min(count - 1, 5)))
        write(attempt, record)
        raise
    return install(home, state, heads()[0])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--run", action="store_true", help="Scheduled check and idle delivery")
    mode.add_argument("--queue", nargs=3, metavar=("BASE", "VERIFIED", "SURVIVAL"), help="Submit a tested private pack")
    args = parser.parse_args()
    if not args.run and not args.queue:
        print(json.dumps(plan(*heads()), indent=2))
        return
    home = Path(os.environ["LOCALAPPDATA"]) / "Riverside"
    state = home / "gameplay-updates"
    state.mkdir(parents=True, exist_ok=True)
    if args.queue:
        base, revision, trial = args.queue
        with pinned_tools(revision):
            print(json.dumps(enqueue(home, state, base, revision, Path(trial)), indent=2))
        return
    import msvcrt
    with (state / "watch.lock").open("a+b") as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        try:
            result = watch(home, state)
        except Exception as exc:
            write(state / "status.json", dict(state="blocked", error=str(exc), checked=time.time()))
            raise
        write(state / "status.json", dict(result, checked=time.time()))
        print(json.dumps(result))


if __name__ == "__main__":
    main()
