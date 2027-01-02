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
    from . import riverside_delivery as delivery, riverside_comparison as comparison
else:
    import riverside_delivery as delivery, riverside_comparison as comparison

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
    if project["key"] == "brine":
        value = git(repo, "show", tip + ":pack-client/version.txt").decode().strip()
    else:
        props = git(repo, "show", tip + ":gradle.properties").decode()
        value, = re.findall(r"(?m)^mod_version[ \t]*=[ \t]*([^\s]+)[ \t]*\r?$", props)
    delivery.version(value)
    return dict(project=project["key"], revision=tip, version=value)


def heads():
    selected = [p for p in PROJECTS if p["key"] == "riverside" or
                (p.get("modId") in delivery.IDS and (p["kind"] == "mod" or p.get("riversidePromotion")))]
    with ThreadPoolExecutor(max_workers=5) as pool:
        jobs = {p.get("modId", p["key"]): pool.submit(published, p) for p in selected}
        base = jobs.pop("riverside").result()
        require(set(jobs) == set(delivery.IDS), "Unexpected gameplay projects")
        result = {}
        for mod, job in jobs.items():
            try:
                result[mod] = job.result()
            except (OSError, subprocess.SubprocessError, ValueError):
                print(f"Cannot verify published source for {mod}", file=sys.stderr)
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


def survival_check(trial, *, release=False):
    log = (trial / "test.log").read_text("utf8", errors="replace")
    require("Minecraft playtest: all sound muted" in log and "mouse capture blocked, window hidden" in log,
            "Missing protected Survival client markers")
    env = dict(os.environ, PYTHONPATH=str(WORKSPACE / ".tools/project-checks/python"))
    checks = [["riverside/checks/portable/check_bootstrap.py", str(trial)]]
    if release:
        checks.append(["riverside/recipes.py", "--capture", str(trial)])
    for args in checks:
        result = subprocess.run([sys.executable, "-B", *args], check=release, cwd=REPO, env=env, creationflags=FLAGS)
        if result.returncode:
            return False
    return True


def trial_check(trial, archive):
    from modrinth import build
    survival_check(trial, release=True)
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
    pending = state / "pending.json"
    prior = read(pending)
    active = read(state / "attempt.json")
    if prior:
        require(prior["base"] == base and active.get("currentRiverside") == prior["revision"],
                "An earlier pack is pending")
    current, versions = heads()
    require(current == revision, "Riverside main moved")
    local_main(revision)
    record = vetted(base, revision)
    # Earlier verified pins stay at their approved revisions until installed.
    # A later GitHub head is separate work, not a reason to discard the receipt.
    if prior:
        require(set(prior["changes"]) < set(record["changes"]), "Expected an additional upgrade")
        for mod, change in prior["changes"].items():
            require(record["changes"][mod] == change, "Pending pin changed during extension")
            versions[mod] = dict(version=change["new"]["version"], revision=prior["sources"][mod]["revision"])
    if active and "started" in active:
        expected = active["request"]
        require(expected["base"] == base and set(record["changes"]) == set(expected["updates"]),
                "Unexpected gameplay changes outside this attempt")
        require(all(versions.get(mod, {}).get("revision") == item["revision"] for mod, item in expected["updates"].items()),
                "Published source moved during verification")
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
    # Extend an idle-deferred release only after verifying the complete new archive.
    try:
        if prior:
            require(read(pending) == prior, "Pending release changed")
            os.replace(f.name, pending)
        else:
            os.link(f.name, pending)
    finally:
        Path(f.name).unlink(missing_ok=True)
    return dict(state="queued", **record)


def read(path):
    return json.loads(path.read_bytes()) if path.is_file() else {}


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
    (state / "agent-result.txt").unlink(missing_ok=True)
    prompt = (WORKSPACE / "docs/riverside-agent.md").read_text("utf8") + "\n" + json.dumps(request)
    # Resolve the installed CLI at run time, including after a Windows Store update.
    pwsh = Path(os.environ["LOCALAPPDATA"]) / "Microsoft/WindowsApps/pwsh.exe"
    cmd = [str(pwsh) if pwsh.exists() else "pwsh.exe", "-NoProfile", "-NonInteractive", "-File", str(WORKSPACE / "Start-RiversideAgent.ps1"),
           "-Result", str(state / "agent-result.txt")]
    result = subprocess.run(cmd, input=prompt.encode("utf8"), stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, cwd=ROOT, creationflags=FLAGS)
    require(result.returncode == 0, f"Verification agent exited {result.returncode}. Check Codex login and agent-result.txt")


def report(state, rows):
    path = state / "promotions.json"
    if read(path) == rows:
        return
    write(path, rows)
    if __name__ == "__main__":
        # Dashboard refresh is advisory and must never hold up the installer.
        try:
            subprocess.Popen([sys.executable, "-B", "tools/workbench.py", "refresh"], cwd=WORKSPACE,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, creationflags=FLAGS)
        except OSError:
            pass


def compare(state, candidate, baseline):
    active = read(state / "attempt.json")
    request = active["request"]
    sys.path.insert(0, str(REPO / "riverside"))
    with pinned_tools(request["base"]):
        import pack
        for mod, item in request["updates"].items():
            source = candidate / "mods" / f"{mod}-{delivery.GAME}-neoforge-{item['version']}.jar"
            delivery.checked_jar(WORKSPACE / ".workbench/history.sqlite3", mod, item["revision"], source)
        evidence = comparison.compare(candidate, baseline, json.loads(manifest(request["base"])),
                                      request["updates"], pack.live_profile(), survival_check)
    require(read(state / "attempt.json") == active, "Verification attempt changed")
    write(state / "comparison.json", dict(attempt=active, **evidence))
    return evidence


def pending_updates(base, current, versions, queued):
    changes = plan(base, versions)["updates"]
    if queued and current == queued["revision"]:
        for mod, change in queued["changes"].items():
            pin = change["new"]["version"]
            # Keep an already approved prefix immutable, even when the mod's
            # upstream head temporarily cannot be read or a newer one appears.
            source = queued["sources"][mod]
            changes[mod] = dict(project=next(p["key"] for p in PROJECTS if p.get("modId") == mod),
                                version=pin, revision=source["revision"], previous=change["old"]["version"])
    outstanding = set()
    if base != current:
        published_pins = delivery.pins(json.loads(manifest(current)))
        before = delivery.pins(json.loads(manifest(base)))
        outstanding = {m for m, pin in published_pins.items() if pin != before[m]}
        require(all(m in changes for m in outstanding), "Check interrupted release or rollback")
        require(outstanding or not queued, "Review outstanding release after a version rollback")
    return changes, outstanding


def observe(state, rows, versions, changes):
    for mod in delivery.IDS:
        info = versions.get(mod)
        old = rows.get(mod, {})
        if not info:
            rows[mod] = dict(state="blocked", diagnosis="source-unavailable")
        elif mod not in changes:
            rows[mod] = dict(info, state="current")
        elif old.get("revision") != info["revision"] or old.get("version") != info["version"]:
            rows[mod] = dict(info, state="queued")
    report(state, rows)


def failed_attempt(state, rows, selected, active, exc):
    evidence = read(state / "comparison.json")
    if evidence.get("attempt") != active:
        evidence = {}
    diagnosis = evidence.get("diagnosis", "verification-failed")
    for mod in selected:
        row = rows[mod]
        row.update(state="blocked", diagnosis=diagnosis, error=str(exc),
                   retryAfter=time.time() + min(86400, 3600 * 2 ** min(row["count"] - 1, 5)))
        if "failure" in evidence:
            row["failure"] = evidence["failure"]
        result = state / "agent-result.txt"
        if result.is_file():
            (state / f"agent-result-{mod}.txt").write_bytes(result.read_bytes())
    report(state, rows)


def watch(home, state):
    rows = read(state / "promotions.json")
    attempt, pending = state / "attempt.json", state / "pending.json"
    previous = read(attempt)
    # The watch lock proves that a saved in-flight attempt has lost its owner.
    # Recover an outstanding push separately, but never starve another mod by
    # picking the same interrupted request first on every scheduled run.
    if "started" in previous:
        for mod, row in rows.items():
            if row["state"] == "verifying" and mod in previous["request"]["updates"]:
                row.update(state="blocked", diagnosis="needs-review", retryAfter=time.time() + 3600)
        report(state, rows)
    tried = set()
    outcome = None
    while True:
        if (home / "Pause.txt").exists():
            for row in rows.values():
                if row["state"] not in ("current", "installed", "blocked"):
                    row["state"] = "paused"
            report(state, rows)
            return dict(state="paused")
        current, versions = heads()
        queued = read(pending)
        # A push without its receipt (including old batch attempts) must recover
        # the exact outstanding pins before extending the published pack.
        base = queued.get("base") or previous.get("request", {}).get("base") or current
        changes, outstanding = pending_updates(base, current, versions, queued)
        observe(state, rows, versions, changes)
        if not changes and not queued:
            if previous:
                require(base == current, "Review interrupted update after a version rollback")
                attempt.unlink(missing_ok=True)
            return outcome or dict(state="current" if len(versions) == len(delivery.IDS) else "blocked",
                                   revision=current)
        local_main(current)
        if queued:
            if current == queued["revision"]:
                try:
                    outcome = install(home, state, current)
                except Exception:
                    for mod in queued["changes"]:
                        rows[mod].update(state="blocked", diagnosis="delivery-failed")
                    report(state, rows)
                    raise
                for mod in queued["changes"]:
                    rows[mod] = dict(versions.get(mod, changes[mod]), state=outcome["state"])
                    if outcome["state"] == "waiting":
                        rows[mod]["diagnosis"] = "profile-busy"
                report(state, rows)
                if outcome["state"] == "installed":
                    previous = {}
                    if set(changes) == set(queued["changes"]) and all(
                            versions.get(mod, {}).get("version") == item["version"] for mod, item in changes.items()):
                        return outcome
                    continue
            else:
                # Recheck a superseded release without losing its installation base.
                previous = dict(request=dict(base=base, updates=changes), count=0, retryAfter=0)
                write(attempt, previous)
                os.replace(pending, state / "superseded.json")
                queued = {}
        # An approved prefix can be extended while the profile is busy. Verify
        # only one new pin per attempt. Each failure owns its own backoff.
        prefix = set(queued.get("changes", {}))
        recovery = outstanding - prefix
        candidates = recovery or (set(changes) - prefix)
        available = [m for m in delivery.IDS if m in candidates and m not in tried
                     and rows[m].get("retryAfter", 0) <= time.time()]
        if not available or (recovery and len(available) != len(recovery)):
            if outcome:
                return outcome
            retry = [rows[m]["retryAfter"] for m in candidates if rows[m].get("retryAfter")]
            return dict(state="retry scheduled", retryAfter=(max if recovery else min)(retry))
        selected = recovery or {available[0]}
        tried.update(selected)
        request = dict(base=base, updates={m: changes[m] for m in changes if m in prefix | selected})
        started = time.time()
        active = dict(request=request, currentRiverside=current, started=started)
        write(attempt, active)
        for mod in selected:
            rows[mod] = dict(versions[mod], state="verifying", count=rows[mod].get("count", 0) + 1)
        report(state, rows)
        write(state / "status.json", dict(state="verifying", **active))
        previous = active
        try:
            agent(state, dict(request, currentRiverside=current, selected=sorted(selected)))
            approved = read(pending)
            require(approved and approved != queued, "No verified candidate. See agent-result.txt")
        except Exception as exc:
            failed_attempt(state, rows, selected, active, exc)
            # Never start another promotion on top of a push with no approval.
            # Re-read GitHub even on failure. A failed, unpublished change does
            # not reserve the base or stop another eligible mod in this pass.
            if not recovery and heads()[0] == current:
                attempt.unlink(missing_ok=True)
                previous = {}
            outcome = dict(state="blocked", mods=sorted(selected), error=str(exc))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--run", action="store_true", help="Scheduled check and idle delivery")
    mode.add_argument("--queue", nargs=3, metavar=("BASE", "VERIFIED", "SURVIVAL"), help="Submit a tested private pack")
    mode.add_argument("--compare", nargs=2, metavar=("CANDIDATE", "BASELINE"),
                      help="Record the two protected Survival trials for the active attempt")
    args = parser.parse_args()
    if not args.run and not args.queue and not args.compare:
        print(json.dumps(plan(*heads()), indent=2))
        return
    home = Path(os.environ["LOCALAPPDATA"]) / "Riverside"
    state = home / "gameplay-updates"
    state.mkdir(parents=True, exist_ok=True)
    if args.compare:
        print(json.dumps(compare(state, *(Path(arg).resolve() for arg in args.compare)), indent=2))
        return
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
            rows = read(state / "promotions.json")
            for row in rows.values():
                if row["state"] in ("queued", "verifying"):
                    row.update(state="blocked", diagnosis="needs-review", retryAfter=time.time() + 300)
            report(state, rows)
            write(state / "status.json", dict(state="blocked", error=str(exc), checked=time.time()))
            raise
        write(state / "status.json", dict(result, checked=time.time()))
        print(json.dumps(result))


if __name__ == "__main__":
    main()
