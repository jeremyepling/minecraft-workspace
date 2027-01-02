"""Watch published gameplay versions. Only the verification agent can submit a pack for delivery."""
import argparse
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
from zipfile import BadZipFile, ZipFile

if __package__:
    from . import riverside_delivery as delivery, riverside_comparison as comparison, riverside_receipts as receipts
else:
    import riverside_delivery as delivery, riverside_comparison as comparison, riverside_receipts as receipts

require = delivery.require
WORKSPACE = Path(__file__).resolve().parents[2]
ROOT = Path(os.environ.get("MINECRAFT_WORKSPACE", WORKSPACE.parent))
REPO = ROOT / "riverside"
PROJECTS = json.loads((WORKSPACE / "ecosystem.json").read_bytes())["projects"]
FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)
SHA = re.compile("[a-f0-9]{40}")
DB = WORKSPACE / ".workbench/history.sqlite3"
WINDOW = 90
INPUT_ERRORS = (OSError, ValueError, KeyError, TypeError, BadZipFile, subprocess.SubprocessError)


def git(repo, *args, timeout=60):
    return subprocess.check_output(["git", "-C", str(repo), *args], timeout=timeout, creationflags=FLAGS,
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
    return source_version(project, tip)


def source_version(project, tip):
    repo = ROOT / project["checkout"]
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
    with ThreadPoolExecutor(max_workers=6) as pool:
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
    require("started" in active, "No active verification attempt")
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
    expected = active["request"]
    require(expected["base"] == base and set(record["changes"]) == set(expected["updates"]),
            "Unexpected gameplay changes outside this attempt")
    require(expected.get("privateVersion", record["version"]) == record["version"], "Wrong private version")
    for mod, item in expected["updates"].items():
        if mod in prior.get("changes", {}):
            require(versions[mod]["revision"] == item["revision"], "Approved source changed")
            continue
        tip = versions.get(mod, {}).get("revision")
        require(tip and SHA.fullmatch(item["revision"]), "Published source unavailable")
        if tip != item["revision"]:
            # A descendant does not invalidate a published snapshot. Reject rewritten history.
            project = receipts.PROJECTS[mod]
            git(ROOT / project["checkout"], "merge-base", "--is-ancestor", item["revision"], tip)
            versions[mod] = source_version(project, item["revision"])
        require(item["version"] == versions[mod]["version"], "Unexpected pinned version")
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
            item = expected["updates"][mod]
            job = delivery.checked_jar(DB, mod, tip, source, item.get("sha512"), item.get("job"))
            record["sources"][mod] = dict(revision=tip, job=job, sha512=delivery.sync.digest(source))
    with tempfile.NamedTemporaryFile(dir=state, mode="w", delete=False) as f:
        json.dump(record, f, indent=2)
    # Extend an idle-deferred release only after verifying the complete new archive.
    try:
        with state_lock(state / "handoff.lock"):
            require(read(state / "attempt.json") == active and read(pending) == prior,
                    "Verification attempt or pending release changed")
            local_main(revision)
            if prior:
                os.replace(f.name, pending)
            else:
                os.link(f.name, pending)
    finally:
        Path(f.name).unlink(missing_ok=True)
    return dict(state="queued", **record)


def read(path):
    return json.loads(path.read_bytes()) if path.is_file() else {}


@contextmanager
def state_lock(path):
    import msvcrt
    with path.open("a+b") as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        yield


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


class AgentUnavailable(RuntimeError):
    """A failed launcher cannot be diagnosed by trying different mod subsets."""


def agent(state, request):
    (state / "agent-result.txt").unlink(missing_ok=True)
    prompt = (WORKSPACE / "docs/riverside-agent.md").read_text("utf8") + "\n" + json.dumps(request)
    # Resolve the installed CLI at run time, including after a Windows Store update.
    pwsh = Path(os.environ["LOCALAPPDATA"]) / "Microsoft/WindowsApps/pwsh.exe"
    cmd = [str(pwsh) if pwsh.exists() else "pwsh.exe", "-NoProfile", "-NonInteractive", "-File", str(WORKSPACE / "Start-RiversideAgent.ps1"),
           "-Result", str(state / "agent-result.txt")]
    try:
        result = subprocess.run(cmd, input=prompt.encode("utf8"), stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, cwd=ROOT, creationflags=FLAGS)
    except OSError as exc:
        raise AgentUnavailable("Cannot start verification agent") from exc
    if result.returncode and not (state / "agent-result.txt").is_file():
        raise AgentUnavailable(f"Verification agent exited {result.returncode}. Check Codex login")
    require(result.returncode == 0, f"Verification agent exited {result.returncode}. Check Codex login and agent-result.txt")


def report(state, rows):
    path = state / "promotions.json"
    prior = read(path)
    if prior == rows:
        return
    write(path, rows)
    if __name__ == "__main__":
        if (WORKSPACE / ".workbench/coordinator/enabled").exists():
            try:
                sys.path.insert(0, str(WORKSPACE / "tools"))
                import workbench_notify
                workbench_notify.promotions(prior, rows, state)
            except Exception as exc:
                print("Riverside notification unavailable:", type(exc).__name__, file=sys.stderr)
            finally:
                sys.path.pop(0)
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
            delivery.checked_jar(DB, mod, item["revision"], source, item.get("sha512"), item.get("job"))
        evidence = comparison.compare(candidate, baseline, json.loads(manifest(request["base"])),
                                      request["updates"], pack.live_profile(), survival_check)
    require(read(state / "attempt.json") == active, "Verification attempt changed")
    write(state / "comparison.json", dict(attempt=active, **evidence))
    return evidence


def private_version(home, current):
    versions = [delivery.version(release(current))]
    for path in home.glob("Riverside-*.mrpack"):
        match = re.fullmatch(r"Riverside-(\d+\.\d+\.\d+)\.mrpack", path.name, re.I)
        if match:
            versions.append(delivery.version(match[1]))
    major, minor, patch = max(versions)
    return f"{major}.{minor}.{patch + 1}"


def pending_updates(base, current, versions, queued, previous):
    changes = plan(base, versions)["updates"]
    outstanding = set()
    if base != current:
        before = delivery.pins(json.loads(manifest(base)))
        published_pins = delivery.pins(json.loads(manifest(current)))
        saved = previous.get("request", {}).get("updates", {})
        # Recovery binds to bytes actually pushed, never to a newer upstream version.
        for mod, pin in published_pins.items():
            if pin == before[mod]:
                continue
            outstanding.add(mod)
            if queued.get("changes", {}).get(mod, {}).get("new") == pin:
                source = queued["sources"][mod]
            else:
                source = saved.get(mod, {})
                if source.get("version") != pin["version"]:
                    source = versions.get(mod, {})
                require(source.get("version") == pin["version"], "Check interrupted release or rollback")
            changes[mod] = dict(project=receipts.PROJECTS[mod]["key"], version=pin["version"],
                                revision=source["revision"], previous=before[mod]["version"])
            if source.get("sha512"):
                changes[mod]["sha512"] = source["sha512"]
            if source.get("job"):
                changes[mod]["job"] = source["job"]
        require(outstanding or not queued, "Review outstanding release after a version rollback")
    return changes, outstanding


def live_signal(signal, project, revision):
    key, tip, pid, _ = signal.name.split(".", 3)
    stamp = signal.stat().st_ctime
    return (project["key"] == key and tip == revision and 0 <= time.time() - stamp <= 900
            and not receipts.wb.launcher_exited(int(pid), datetime.fromtimestamp(stamp, timezone.utc).isoformat())
            and git(ROOT / project["checkout"], "rev-parse", "refs/heads/main",
                    timeout=2).decode().strip() == revision)


def publishing(state, exclude, versions, before, rows):
    """Only live clean-main wake helpers for another upgrade can request collection."""
    for signal in (state / "publishing").glob("*"):
        try:
            key, revision, _, _ = signal.name.split(".", 3)
            mod, = [m for m, project in receipts.PROJECTS.items() if project["key"] == key]
            if mod in exclude or not SHA.fullmatch(revision) or mod not in versions:
                continue
            project = receipts.PROJECTS[mod]
            if (rows.get(mod, {}).get("revision") == revision and rows[mod].get("retryAfter", 0) > time.time()):
                continue
            if not live_signal(signal, project, revision):
                continue
            item = source_version(project, revision)
            old = before[mod]["version"]
            if delivery.version(item["version"]) > max(delivery.version(old), delivery.version(versions[mod]["version"])):
                yield mod, dict(item, previous=old), signal
        except INPUT_ERRORS:
            continue


def inspect_builds(items):
    ready, running, missing = {}, {}, {}
    if items:
        data = receipts.history(DB)
        for mod, item in items.items():
            try:
                tip = item["revision"]
                job = receipts.latest(data, mod, tip, item.get("job"))
                if job is None:
                    missing[mod] = item
                elif receipts.finishing(job):
                    running[mod] = item
                elif job["state"] == "PASS":
                    name = f"{mod}-{receipts.TARGET}-{item['version']}.jar"
                    proof = receipts.artifact(job, mod, tip, name)
                    require(item.get("sha512", proof["sha512"]) == proof["sha512"], "Pinned artifact changed")
                    ready[mod] = dict(item, **proof)
            except INPUT_ERRORS:
                continue  # A bad receipt, archive or host excludes only its own pin.
    return ready, running, missing


def observe_candidates(running, waiting, deadline):
    """Read-only observations. Only the watcher can advance the candidate set."""
    running, waiting = dict(running), dict(waiting)
    for mod, (item, signal) in list(waiting.items()):
        project = receipts.PROJECTS[mod]
        try:
            if not live_signal(signal, project, item["revision"]):
                del waiting[mod]
            elif (signal / "published").exists():
                del waiting[mod]
                url = "https://github.com/" + project["repository"] + ".git"
                left = deadline - time.monotonic()
                if left > 0 and git(ROOT / project["checkout"], "ls-remote", "--exit-code", url,
                                    "refs/heads/main", timeout=min(5, left)).decode().split() == [
                                        item["revision"], "refs/heads/main"]:
                    running[mod] = item
        except INPUT_ERRORS:
            waiting.pop(mod, None)
    observed = dict(running, **{m: pair[0] for m, pair in waiting.items()})
    passed, active, _ = inspect_builds(observed)
    return ({m: passed[m] for m in running if m in passed},
            {m: active[m] for m in running if m in active},
            {m: pair for m, pair in waiting.items() if m in active or m in passed})


def collect(state, rows, items, hints):
    """Freeze the first deadline. Do not join a slow observation after timeout."""
    start = time.time()
    ready, running, missing = inspect_builds(items)
    if not ready:
        return ready, missing
    first = min(rows[m].setdefault("readySince", start) for m in ready)
    deadline = time.monotonic() + max(0, WINDOW - max(0, time.time() - first))

    def discover():
        waiting = {}
        for mod, item, signal in hints:
            if mod not in items:
                usable, active, _ = inspect_builds({mod: item})
                if usable or active:
                    waiting[mod] = item, signal
        return waiting

    pool = ThreadPoolExecutor(max_workers=1)
    def bounded(fn, *args):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError
        result = pool.submit(fn, *args).result(timeout=remaining)
        if time.monotonic() > deadline:
            raise TimeoutError
        return result
    try:
        waiting = bounded(discover)
        if waiting or running:
            report(state, rows)
        while (waiting or running) and not (state.parent / "Pause.txt").exists():
            passed, running, waiting = bounded(observe_candidates, running, waiting, deadline)
            ready.update(passed)
            left = deadline - time.monotonic()
            if (waiting or running) and left > 0:
                time.sleep(min(1, left))
    except TimeoutError:
        pass
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    return ready, missing


def observe(state, rows, versions, changes):
    for mod in delivery.IDS:
        info = changes.get(mod) or versions.get(mod)
        old = rows.get(mod, {})
        if not info:
            rows[mod] = dict(old, state="blocked", diagnosis="source-unavailable")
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
    with ThreadPoolExecutor(max_workers=len(delivery.IDS)) as builders:
        return promote(home, state, builders)


def promote(home, state, builders):
    rows = read(state / "promotions.json")
    attempt, pending = state / "attempt.json", state / "pending.json"
    previous = read(attempt)
    interrupted = "started" in previous
    tried, prepared, preparing, splits = set(), set(), set(), []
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
        base = queued.get("base") or previous.get("request", {}).get("base") or current
        changes, outstanding = pending_updates(base, current, versions, queued, previous)
        if interrupted:
            # Recover a completed push immediately. Only orphaned, unpublished work backs off.
            for mod, row in rows.items():
                if (row["state"] == "verifying" and mod in previous["request"]["updates"]
                        and mod not in outstanding):
                    row.update(state="blocked", diagnosis="needs-review", retryAfter=time.time() + 3600)
            interrupted = False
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
                    with state_lock(state / "handoff.lock"):
                        require(read(pending) == queued, "Pending release changed")
                        outcome = install(home, state, current)
                except Exception:
                    for mod in queued["changes"]:
                        rows[mod].update(state="blocked", diagnosis="delivery-failed")
                    report(state, rows)
                    raise
                for mod in queued["changes"]:
                    rows[mod] = dict(changes[mod], state=outcome["state"])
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
                # Retain the old approval and exact historical sources for a cumulative recovery.
                previous = dict(request=dict(base=base, updates={m: changes[m] for m in outstanding}))
                with state_lock(state / "handoff.lock"):
                    require(read(pending) == queued, "Pending release changed")
                    write(attempt, previous)
                    os.replace(pending, state / "superseded.json")
                queued = {}

        prefix = set(queued.get("changes", {}))
        recovery = outstanding - prefix
        candidates = recovery or (set(changes) - prefix)
        available = {m: changes[m] for m in delivery.IDS if m in candidates
                     and rows[m].get("retryAfter", 0) <= time.time()}
        if recovery:
            # A pushed pack is indivisible. Never retry it in the same pass or re-version it.
            if set(available) != recovery or recovery & tried:
                return outcome or dict(state="retry scheduled", retryAfter=max(
                    rows[m].get("retryAfter", 0) for m in recovery))
            selected, _, missing = inspect_builds(available)
            if set(selected) != recovery:
                selected = {}
        elif splits:
            group = splits.pop(0)
            # Revalidate each smaller group after a sibling succeeds. Do not substitute newer work.
            subset = {m: item for m, item in group.items() if m in available
                      and available[m]["revision"] == item["revision"]}
            selected, _, missing = inspect_builds(subset)
            if not selected:
                continue
        else:
            available = {m: item for m, item in available.items() if m not in tried}
            hints = publishing(state, prefix | tried | set(available), versions,
                               delivery.pins(json.loads(manifest(base))), rows)
            selected, missing = collect(state, rows, available, hints)
        if (home / "Pause.txt").exists():
            continue
        if not selected:
            # Never delay ready pins to start a missing build. Only one scoped preparation per pass.
            todo = {m: item for m, item in missing.items() if m not in prepared}
            for mod, item in todo.items():
                prepared.add(mod)
                preparing.add(builders.submit(receipts.prepare, mod, item))
            if preparing:
                # Observe the first result immediately. Slow siblings can join only within the window.
                finished, preparing = wait(preparing, return_when=FIRST_COMPLETED)
                for task in finished:
                    task.result()
                continue
            for mod in available:
                rows[mod].update(state="blocked", diagnosis="needs-review")
            report(state, rows)
            if outcome:
                return outcome
            retry = [rows[m]["retryAfter"] for m in candidates if rows[m].get("retryAfter")]
            return dict(state="retry scheduled", retryAfter=min(retry)) if retry else dict(state="blocked")

        tried.update(selected)
        updates = {m: changes[m] for m in prefix}
        updates.update(selected)
        version = release(current) if recovery else private_version(home, current)
        request = dict(base=base, updates=updates, privateVersion=version)
        active = dict(request=request, currentRiverside=current, started=time.time(), selected=sorted(selected))
        with state_lock(state / "handoff.lock"):
            require(read(pending) == queued, "Pending release changed")
            write(attempt, active)
        for mod, item in selected.items():
            old = rows.get(mod, {})
            count = old.get("count", 0) if old.get("revision") == item["revision"] else 0
            rows[mod] = dict(item, state="verifying", count=count + 1)
        report(state, rows)
        write(state / "status.json", dict(state="verifying", **active))
        previous = active
        try:
            agent(state, dict(request, currentRiverside=current, selected=sorted(selected)))
            approved = read(pending)
            require(approved and approved != queued, "No verified candidate. See agent-result.txt")
        except Exception as exc:
            if read(pending) != queued:
                continue  # The handoff committed before the agent exited.
            if recovery:
                failed_attempt(state, rows, selected, active, exc)
                return dict(state="blocked", mods=sorted(selected), error=str(exc))
            if heads()[0] != current:
                # The next run must recover this push, even if an upstream tip advances first.
                return dict(state="blocked", mods=sorted(selected), error=str(exc))
            # Only unpublished candidates can be divided. A matching baseline failure
            # applies to the whole group. Charge backoff once, at the failing leaf.
            evidence = read(state / "comparison.json")
            baseline = evidence.get("attempt") == active and evidence.get("diagnosis") == "baseline-match"
            if len(selected) > 1 and not baseline and not isinstance(exc, AgentUnavailable):
                members = list(selected.items())
                middle = len(members) // 2
                splits[:0] = [dict(members[:middle]), dict(members[middle:])]
                for mod in selected:
                    rows[mod].update(state="queued", count=rows[mod]["count"] - 1)
                report(state, rows)
            else:
                failed_attempt(state, rows, selected, active, exc)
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
    with state_lock(state / "watch.lock"):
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
