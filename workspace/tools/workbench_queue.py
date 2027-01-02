"""Durable local queue for Workbench. Only the foreground CLI dispatches jobs."""
import argparse
import contextlib
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import uuid
import zipfile

import ecosystem
import workbench as wb

ACTIVE = {"WAITING", "RUNNING"}
PENDING = ACTIVE | {"QUEUED"}


def seconds(start, end):
    return round(max(0, (datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds()), 3)


def job_dir(key):
    if not re.fullmatch("[a-f0-9]{32}", key):
        raise ValueError("Invalid job ID")
    return wb.DATA / "runs" / key


def lookup(con, key):
    job_dir(key)
    row = con.execute("SELECT * FROM queue WHERE id=?", (key,)).fetchone()
    if row is None:
        raise ValueError("Unknown queue ID")
    return dict(json.loads(row["detail"]), state=row["state"], id=key)


def save(con, job, state, **details):
    payload = {k: v for k, v in job.items() if k not in ("id", "state")}
    payload.update(details)
    updated = con.execute("UPDATE queue SET state=?,detail=? WHERE id=? AND state=?",
                          (state, json.dumps(payload), job["id"], job["state"]))
    if updated.rowcount != 1:
        raise ValueError("Job changed during transition")


def insert(con, spec, retry=None, *, after=None, build_pin=None):
    key = uuid.uuid4().hex
    detail = dict(spec=spec, mod=spec["mod"], kind=spec["kind"], queued=wb.now(),
                  retryOf=retry, log=str(job_dir(key) / "run.log"))
    if build_pin:
        detail["buildPin"] = build_pin
    if after:
        detail["after"] = after
    con.execute("INSERT INTO queue VALUES (?, 'QUEUED', ?)", (key, json.dumps(detail)))
    return key


def build_spec(mod, branch, scope, offline):
    projects, _ = wb.catalog()
    project = projects.get(mod)
    if not project or project["kind"] not in ("mod", "client"):
        raise ValueError("Expected a registered mod")
    path = worktree(project, mod, branch)
    return parity_spec(project, mod, branch, scope, offline, path)


def request(mod, branch, scope, offline):
    import workbench_analysis as analysis
    if mod in analysis.RULES:
        return build_spec(mod, branch, scope, offline)
    import workbench_projects as projects
    if mod in projects.CHECKS:
        project = wb.catalog()[0].get(mod)
        if not project:
            raise ValueError("Project is not registered")
        return projects.spec(mod, branch, scope, worktree(project, mod, branch))
    raise ValueError("Project has no parallel check adapter")


def worktree(project, mod, branch):
    main = wb.HOME.parent / project["checkout"]
    entries = ecosystem.git(main, "-c", "core.quotePath=false", "worktree", "list", "--porcelain")
    for entry in entries.split("\n\n"):
        lines = entry.splitlines()
        if "branch refs/heads/" + branch in lines:
            path = Path(lines[0].removeprefix("worktree ")).resolve(strict=True)
            break
    else:
        raise ValueError(f"No registered worktree for {mod} on {branch}")
    return path


def parity_spec(project, mod, branch, scope, offline, path):
    if (ecosystem.pack_client(path) != (project["kind"] == "client") or
            ecosystem.mod_metadata(path)["mod_id"] != project["modId"]):
        raise ValueError("Worktree declares the wrong mod ID")
    targets = ecosystem.declared_targets(path)
    issues = ecosystem.parity_issues(path, targets, ecosystem.supported_games())
    if issues:
        raise ValueError(", ".join(issues))
    targets = ecosystem.scoped_targets(targets, scope)
    revision = ecosystem.git(path, "rev-parse", "HEAD")
    # Include local iteration edits without retaining their contents in the queue.
    dirty = None
    if ecosystem.git(path, "status", "--porcelain"):
        def git_bytes(*args):
            return subprocess.check_output(["git", "-C", str(path), *args],
                                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        h = hashlib.sha256(git_bytes("diff", "--no-ext-diff", "--binary", "HEAD", "--"))
        for name in git_bytes("ls-files", "--others", "--exclude-standard", "-z").split(b"\0"):
            if name:
                h.update(name + b"\0")
                with (path / os.fsdecode(name)).open("rb") as f:
                    h.update(hashlib.file_digest(f, "sha256").digest())
        dirty = h.hexdigest()
    admin = ecosystem.git(path, "rev-parse", "--absolute-git-dir").lower()
    return dict(mod=mod, modId=project["modId"], kind="parity", scope=scope, branch=branch,
                checkout=str(path), revision=revision, dirty=dirty, targets=targets, offline=offline,
                resources=["checkout:" + admin])


class Superseded(ValueError):
    """A real checkout was found, but its inputs no longer match this request."""


def assert_pinned(spec):
    current = (request if spec["kind"] == "project" else build_spec)(spec["mod"], spec["branch"], spec["scope"], spec["offline"])
    if current != spec:
        raise Superseded(f"Build inputs changed since {spec['revision']}. Enqueue the current checkout.")


def parity_attempts(data, mod, revision):
    """Combine direct and queued attempts by start time. Pending queue work always blocks reuse."""
    jobs = {}
    for job in data["queue"]:  # Snapshots are newest first, including repeated IDs.
        if job["kind"] != "parity" or job["mod"] != mod:
            continue
        spec = job["spec"]
        if spec["revision"] == revision and not spec["dirty"] and job["state"] != "CANCELLED":
            jobs.setdefault(job["id"], dict(job))
    for run in data.get("jobs", ()):
        if run["mod"] != mod or run["revision"] != revision or run.get("dirty") or "id" not in run:
            continue
        key = run.get("queueId") or run["id"]
        if run.get("queueId"):
            job = jobs.get(key)
            if not job or "attempt" in job:
                continue
        else:
            job = dict(kind="parity", mod=mod, id=key, spec=run, direct=True,
                       artifacts=data.get("directJars", {}).get(key, {}), state="PASS")
        state = job["state"]
        if state == "PASS":
            state = run["outcome"]
            if state == "OPEN":
                state = "RUNNING"
            elif run["local"]:
                state = "SUPERSEDED"
            elif state == "PASS" and (any(job["spec"][k] != run[k] for k in ("scope", "targets"))
                    or any(type(run["counts"].get(t)) is not int or run["counts"][t] <= 0 for t in run["targets"])):
                state = "INVALID"
        jobs[key] = dict(job, state=state, attempt=run["id"], stamp=run["stamp"])

    # A live history must have the matching parity receipt even for a green queue row.
    for job in jobs.values():
        if "jobs" in data and job["state"] == "PASS" and "attempt" not in job:
            job["state"] = "INVALID"

    def order(job):
        stamp = job.get("stamp", job.get("queued", ""))
        if job["state"] != "PASS":
            stamp = job.get("completed") or stamp
        return job["state"] in PENDING and not job.get("direct"), stamp
    return sorted(jobs.values(), key=order, reverse=True)


def build_source(con, key):
    """A direct archive can supply maintenance checks on the exact clean primary revision."""
    if con.execute("SELECT 1 FROM queue WHERE id=?", (key,)).fetchone():
        return lookup(con, key)
    from workbench_release import artifacts
    data = wb.parity_data(con)
    run = next((j for j in data["jobs"] if j["id"] == key and not j.get("queueId")), None)
    if not run:
        raise ValueError("Unknown parity source")
    spec = build_spec(run["mod"], "main", "Full", False)
    version = ecosystem.mod_metadata(Path(spec["checkout"]))["mod_version"]
    result = artifacts(data, spec, spec["mod"], spec["revision"], version)
    if spec["dirty"] or result["status"] != "PASS" or result["source"] != key:
        raise ValueError("Expected a current verified direct Full archive")
    return dict(id=key, kind="parity", state="PASS", mod=spec["mod"], spec=spec, artifacts=result["jars"])


def reusable_parity(con, spec, equivalent=None, needs_jar=False):
    """Latest clean attempt only. Handoffs require exact inputs. Watch can supply a tree comparison."""
    if spec["dirty"]:
        return None
    mod, head = spec["mod"], spec["revision"]
    def matches(row):
        return row["revision"] == head or (equivalent and equivalent(row["revision"]))

    requested = set(spec["targets"])
    jobs = (r for r in wb.history(con) if r["mod"] == mod and not r["dirty"]
            and requested.intersection(r["targets"]) and matches(r))
    job = next(jobs, None)
    if (not job or job["local"] or job["outcome"] != "PASS"
            or not requested.issubset(job["targets"])
            or (spec["scope"] == "Full" and job["scope"] != "Full")
            or (not equivalent and (job["scope"], job["targets"]) != (spec["scope"], spec["targets"]))
            or any(type(job["counts"].get(t)) is not int or job["counts"][t] <= 0 for t in requested)):
        return None
    # A command can finish JUnit and still fail while capturing the jars.
    source = None
    for row in wb.queue_rows(con):
        queued = row["spec"]
        if (row["kind"] != "parity" or row["mod"] != mod or queued["dirty"]
                or row["state"] == "CANCELLED" or not requested.intersection(queued["targets"])):
            continue
        if row["id"] == job.get("queueId"):
            source = row
        if (row["state"] != "PASS" and (row["state"] in PENDING or
                row.get("completed", row["queued"]) >= job["stamp"]) and matches(queued)):
            return None
    if job.get("queueId") and (not source or source["state"] != "PASS"):
        return None
    if needs_jar:
        # Persistence receipts carry the actual source revision and branch.
        if not source or source["spec"] != spec or job["revision"] != head:
            return None
        from playtest.sync_jar import digest
        try:
            jar = source["artifacts"]["26.3-fabric"]
            version = ecosystem.mod_metadata(Path(spec["checkout"]))["mod_version"]
            if (jar["name"] != f"{spec['modId']}-26.3-fabric-{version}.jar"
                    or digest(artifact_path(jar["sha512"])) != jar["sha512"]):
                return None
        except (ValueError, OSError, KeyError):
            return None
    return job


def baseline(spec):
    if "cacheKey" in spec:
        if not re.fullmatch("[0-9a-f]{64}", spec["cacheKey"]):
            raise ValueError("Invalid Field Day cache key")
        return wb.DATA / "baselines" / spec["modId"] / spec["cacheKey"] / "baseline.zip"
    return (wb.HOME / "manual-playtests/frenchies-field-day" /
            f"Base-{spec['target']}-{spec['modId']}.zip")


def consumer(source, kind, target):
    parent = source["spec"]
    if parent["mod"] == "brine":
        raise ValueError("Use the private brine client fixture, not Field Day")
    if parent["kind"] != "parity" or target not in parent["targets"]:
        raise ValueError("Choose a parity job containing the requested target")
    spec = dict(kind=kind, mod=parent["mod"], modId=parent["modId"], target=target,
                revision=parent["revision"], dirty=parent["dirty"], source=source["id"], resources=[])
    if kind == "prepare":
        import workbench_fixtures as fixtures
        result = fixtures.inspect(spec, source)
        if result["status"] != "READY" and not (source["state"] in PENDING and result["status"] == "UNVERIFIED"):
            raise ValueError("Field Day " + result["status"] + ". " + ". ".join(result["issues"] + [result["next"]]))
        if "cacheKey" in result:
            spec["cacheKey"] = result["cacheKey"]
        spec["baseline"] = result["archiveSha512"]
    return spec


def retry(con, job, source):
    spec = job["spec"]
    if job.get("buildPin"):
        raise ValueError("Resubmit the pilot workflow to pin all dependencies")
    if job["state"] == "BLOCKED":
        if not source:
            raise ValueError("Retry the build first, then supply its new ID with --source")
        replacement = lookup(con, source)
        if replacement["spec"] != lookup(con, spec["source"])["spec"]:
            raise ValueError("Replacement must have the same pinned build inputs")
        spec = dict(spec, source=source)
    elif job["state"] not in ("FAIL", "INTERRUPTED") or source:
        raise ValueError("Retry a failed or interrupted attempt, or rebind a blocked consumer")
    return insert(con, spec, retry=job["id"])


def artifact_path(checksum):
    # Keep paths short under Windows temp roots. Always verify the complete SHA-512.
    if not re.fullmatch("[a-f0-9]{128}", checksum):
        raise ValueError("Invalid artifact digest")
    return wb.DATA / "artifacts" / (checksum[:48] + ".jar")


def archive_jar(source, target):
    from playtest.sync_jar import digest
    cache = wb.DATA / "artifacts"
    checksum = digest(source)
    try:
        cache.mkdir(parents=True, exist_ok=True)
        dest = artifact_path(checksum)
        if not dest.exists():
            temporary = cache / (uuid.uuid4().hex + ".tmp")
            try:
                shutil.copyfile(source, temporary)
                if digest(temporary) != checksum:
                    raise ValueError("Build output changed while copying")
                try:
                    if os.name == "nt":
                        temporary.rename(dest)  # Atomic, fails if the destination already exists.
                    else:
                        os.link(temporary, dest)
                except FileExistsError:
                    pass  # Another checkout published the same bytes.
            finally:
                temporary.unlink(missing_ok=True)
        if digest(dest) != checksum:
            raise ValueError(f"Damaged cached artifact {dest}")
    except OSError as exc:
        # The verified source and checksum survive a cache write failure.
        # Materialization and release still require the exact archived file.
        print(f"Archive unavailable for {target}: {exc}", file=sys.stderr)
    return checksum


def wands_artifact(spec):
    # Capture the release output while the project still holds the checkout lock.
    from playtest.sync_jar import mod_ids
    target = "1.21.1-neoforge"
    root = Path(spec["checkout"]) / "versions" / target / "build/libs"
    source, = root.glob("BuildingWands_*_neoforge_1.21.1.jar")
    if source.resolve() != source or mod_ids(source, "neoforge") != {"wands"}:
        raise ValueError("Unexpected Building Wands release artifact")
    return {target: dict(name=source.name, sha512=archive_jar(source, target))}


def store_artifacts(spec):
    """Called inside the writer's guarded section, after every JUnit suite passes."""
    from playtest.sync_jar import mod_ids
    from workbench_regressions import METHODS
    assert_pinned(spec)
    root = Path(spec["checkout"])
    version = ecosystem.mod_metadata(root)["mod_version"]
    artifacts = {}
    for target in spec["targets"]:
        name = f"{spec['modId']}-{target}-{version}.jar"
        if Path(name).name != name:
            raise ValueError("Invalid jar filename")
        source = ecosystem.package_path(root, target, name)
        if mod_ids(source, target.rsplit("-", 1)[1]) != {spec["modId"]}:
            raise ValueError(f"Unexpected mod in {name}")
        ecosystem.verify_package(source, spec["modId"], target, version)
        checksum = archive_jar(source, target)
        tests, rejected = set(), set()
        for report in (ecosystem.build_path(root, target) / "test-results/test").glob("TEST-*.xml"):
            _, cases = wb.report_cases(report)
            for case in cases:
                owner = case.get("classname", "")
                method = owner + "#" + case.get("name", "").removesuffix("()")
                if all(case.find(k) is None for k in ("failure", "error", "skipped")):
                    tests.add(owner.rsplit(".", 1)[-1])
                    if method in METHODS:
                        tests.add(method)
                else:
                    rejected.add(method)
        artifacts[target] = dict(name=name, sha512=checksum, tests=sorted(tests - rejected - {""}))
    return artifacts


def materialize(job, source):
    from playtest.sync_jar import digest, mod_ids
    from playtest.world_recipe import copy_world
    spec = job["spec"]
    if source["state"] != "PASS":
        raise ValueError("Source build did not pass")
    target = spec["target"]
    jar = source["artifacts"][target]
    game, loader = target.rsplit("-", 1)
    run = job_dir(job["id"]) / "game"
    mods = run / "mods"
    mods.mkdir(parents=True, exist_ok=False)
    private = mods / jar["name"]
    shutil.copyfile(artifact_path(jar["sha512"]), private)
    if digest(private) != jar["sha512"] or mod_ids(private, loader) != {spec["modId"]}:
        raise ValueError("Artifact hash or mod ID mismatch")
    with zipfile.ZipFile(private) as archive:
        if archive.testzip() is not None:
            raise ValueError("Invalid jar contents")
    if spec["kind"] == "prepare":
        local = run.parent / "baseline.zip"
        shutil.copyfile(baseline(spec), local)
        if digest(local) != spec["baseline"]:
            raise ValueError("Field Day baseline changed after enqueue")
        # A pending parent could not supply a JAR digest at submission time.
        import workbench_fixtures as fixtures
        current = fixtures.inspect(spec, source)
        if (current["status"] != "READY" or current["archiveSha512"] != spec["baseline"]
                or current.get("cacheKey") != spec.get("cacheKey")):
            raise ValueError("Field Day inputs changed. " + ". ".join(current["issues"]))
        copy_world(local, run / "saves/Field Day", game, loader, [spec["modId"]])
    return dict(gameDir=str(run), sha512=jar["sha512"])


def complete(con, job, state, reason=None):
    end = wb.now()
    duration = seconds(job["started"], end) if job.get("started") else None
    save(con, job, state, completed=end, elapsedSeconds=duration, reason=reason)
    if job["kind"] == "parity" and state in ("FAIL", "INTERRUPTED", "SUPERSEDED"):
        # A failed worker may have lost its finish write. Never overwrite a recorded result.
        outcome = "INTERRUPTED" if state == "FAIL" else state
        for parity in wb.rows(con, "parity"):
            if parity.get("queueId") == job["id"]:
                wb.append(con, "finish", end, dict(outcome=outcome, changed=True, counts={}), "end-" + parity["id"])


def worker(key, action, lock_ms=0):
    """Transitions called by the worker that holds this attempt's exclusive file."""
    try:
        if action == "offline":
            import workbench_projects as projects
            with wb.database(True) as con:
                job = lookup(con, key)
            if job["state"] != "RUNNING" or job["kind"] != "project":
                raise ValueError("Expected an active project check")
            projects.offline(job["spec"], job_dir(key))
            action = "checked"
        return _transition(key, action, lock_ms)
    except Superseded as error:
        # Commit the rejection separately, even though the launch must exit nonzero.
        with wb.receipt_write() as con:
            job = lookup(con, key)
            if job["state"] in ACTIVE:
                complete(con, job, "SUPERSEDED", str(error))
        raise


def _transition(key, action, lock_ms):
    with wb.receipt_write() as con:
        job = lookup(con, key)
        spec = job["spec"]
        if action in ("start", "capture", "checked") and job.get("buildPin"):
            import workbench_pilot
            if workbench_pilot.identity(workbench_pilot.pins(spec)) != job["buildPin"]:
                raise Superseded("Toolchain, runner or recipe changed after pilot submission")
        if action == "load" and job["state"] == "WAITING":
            return spec
        if action == "start" and job["state"] == "WAITING":
            if spec["kind"] in ("parity", "project"):
                assert_pinned(spec)
            save(con, job, "RUNNING", started=wb.now(), lockSeconds=lock_ms / 1000)
        elif action == "checked" and job["state"] == "RUNNING" and spec["kind"] == "project":
            assert_pinned(spec)
            extra = {}
            if spec["mod"] == "wands" and spec["branch"] == "playtest":
                extra["artifacts"] = wands_artifact(spec)
                assert_pinned(spec)
            save(con, job, "RUNNING", projectChecks=spec["targets"], **extra)
        elif action == "capture" and job["state"] == "RUNNING" and spec["kind"] == "parity":
            save(con, job, "RUNNING", artifacts=store_artifacts(spec))
        elif action == "copy" and job["state"] == "RUNNING":
            save(con, job, "RUNNING", **materialize(job, lookup(con, spec["source"])))
        elif action == "pass" and job["state"] == "RUNNING" and ("artifacts" in job or "gameDir" in job or "projectChecks" in job):
            complete(con, job, "PASS")
        elif action == "fail" and job["state"] == "SUPERSEDED":
            return  # PowerShell cleanup after the pinned check rejected the request.
        elif action == "fail" and job["state"] in ACTIVE:
            complete(con, job, "FAIL", "See run.log")
        else:
            raise ValueError(f"Unexpected {action} for {job['state']}")


@contextlib.contextmanager
def exclusive(path):
    """Nonblocking. On Windows a live PowerShell worker denies even opening its lease."""
    try:
        stream = path.open("a+b")
    except PermissionError:
        yield False
        return
    with stream:
        try:
            if os.name == "nt":
                import msvcrt
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (PermissionError, BlockingIOError):
            yield False
            return
        yield True


@contextlib.contextmanager
def turn(path, timeout=120):
    """Wait without holding a DB transaction or any other scheduler lock."""
    deadline = time.monotonic() + timeout
    while True:
        with exclusive(path) as owner:
            if owner:
                yield
                return
        if time.monotonic() >= deadline:
            raise ValueError(f"Timed out waiting for {path.name}")
        time.sleep(0.2)


def recover(con, job):
    directory = job_dir(job["id"])
    directory.mkdir(parents=True, exist_ok=True)
    # The dispatcher holds launch.lock across the gap before PowerShell opens
    # worker.lock. A second dispatcher must never recover a starting worker.
    with exclusive(directory / "launch.lock") as idle:
        if not idle:
            return False
    with exclusive(directory / "worker.lock") as free:
        if free:
            complete(con, job, "INTERRUPTED", "Worker exited without a completion. Check the log before retrying.")
        return free


def reconcile_failed(con):
    """Close legacy orphan receipts only after both the dispatcher and worker released their leases."""
    for run in wb.history(con):
        key = run.get("queueId")
        if not key or run["outcome"] != "OPEN":
            continue
        row = con.execute("SELECT state FROM queue WHERE id=?", (key,)).fetchone()
        if not row or row[0] not in ("FAIL", "INTERRUPTED", "SUPERSEDED"):
            continue
        folder = job_dir(key)
        folder.mkdir(parents=True, exist_ok=True)
        with exclusive(folder / "launch.lock") as idle, exclusive(folder / "worker.lock") as free:
            if idle and free:
                wb.append(con, "finish", wb.now(), dict(outcome="INTERRUPTED", changed=True, counts={}),
                          "end-" + run["id"])
                yield key


def admit(con, owned, recover_only=False, only=None):
    """One atomic pass in submission order. A blocked writer never holds up an unrelated checkout."""
    con.execute("BEGIN IMMEDIATE")
    jobs = [dict(json.loads(r["detail"]), id=r["id"], state=r["state"]) for r in con.execute(
        "SELECT * FROM queue WHERE state IN ('WAITING','RUNNING','QUEUED') ORDER BY rowid")]
    busy, launch, interrupted, blocked = set(), [], [], []
    requested = {r for j in jobs if only and j["id"] in only for r in j["spec"]["resources"]}
    for j in jobs:
        if j["state"] in ACTIVE:
            if only and j["id"] not in only and requested.isdisjoint(j["spec"]["resources"]):
                busy.update(j["spec"]["resources"])
            elif j["id"] not in owned and recover(con, j):
                interrupted.append(j["id"])
            else:
                busy.update(j["spec"]["resources"])
    if recover_only:
        interrupted.extend(reconcile_failed(con))
    else:
        for j in jobs:
            if j["state"] != "QUEUED" or (only and j["id"] not in only):
                continue
            spec = j["spec"]
            parent = spec.get("source") or j.get("after")
            parent_state = lookup(con, parent)["state"] if parent else "PASS"
            if parent_state != "PASS":
                if parent_state not in PENDING:
                    complete(con, j, "BLOCKED", f"Build {parent} ended {parent_state}")
                    blocked.append(j["id"])
                continue
            if busy.intersection(spec["resources"]):
                continue
            busy.update(spec["resources"])
            stamp = wb.now()
            save(con, j, "WAITING", dispatched=stamp, queueSeconds=seconds(j["queued"], stamp))
            launch.append(j["id"])
    if not (launch or interrupted or blocked):
        # Even an empty IMMEDIATE commit takes an exclusive SQLite lock.
        # Polling a running worker must coexist with long dashboard readers.
        con.rollback()
    return launch, interrupted, blocked


def run(recover_only=False, *, build=None, selected=None, pinned=False):
    wb.DATA.mkdir(exist_ok=True)
    only = selected
    if selected is not None:
        if not selected or recover_only or build is not None:
            raise ValueError("Expected a nonempty set of pilot jobs")
        # A scoped dispatch must never jump an unrelated earlier queued writer.
        with wb.database(True) as con:
            waiting = set()
            for job in reversed(list(wb.queue_rows(con))):
                if job["state"] != "QUEUED":
                    continue
                if job["id"] in selected:
                    if waiting.intersection(job["spec"]["resources"]):
                        raise ValueError("Another queued writer precedes this pilot. Dispatch that work first.")
                else:
                    waiting.update(job["spec"]["resources"])
    if build is not None:
        builds = [build] if isinstance(build, dict) else list(build)
        if recover_only or not builds or any(b["dirty"] or not (b["branch"] == "main" or
                (b["mod"], b["branch"], b["kind"]) == ("wands", "playtest", "project")) for b in builds):
            raise ValueError("Expected a clean main build or Wands playtest project")
        pins = {}
        for spec in builds:
            assert_pinned(spec)
            if pinned:
                import workbench_pilot as pilot
                pins[spec["mod"]] = pilot.identity(pilot.pins(spec))
        with wb.receipt_write() as con:
            con.execute("BEGIN IMMEDIATE")
            only = []
            pending = [j for j in wb.queue_rows(con) if j["state"] in PENDING]
            for spec in builds:
                # Join an identical running build. A scoped request must not
                # dispatch another user's queued work or jump its place.
                same = next((j for j in pending if j["state"] in ACTIVE and j["spec"] == spec), None)
                pin = pins.get(spec["mod"])
                if same:
                    if pin and same.get("buildPin") != pin:
                        raise ValueError("Active job has different runner inputs")
                    only.append(same["id"])
                elif any(j["state"] == "QUEUED" and set(spec["resources"]).intersection(j["spec"]["resources"])
                         for j in pending):
                    raise ValueError("Another job is scheduled for this checkout")
                else:
                    only.append(insert(con, spec, build_pin=pin))
    processes, watched, guards = {}, set(), {}
    with contextlib.ExitStack() as leases:
        while True:
            processes = {k: p for k, p in processes.items() if p.poll() is None}
            for key in guards.keys() - processes.keys():
                guards.pop(key).close()
            # Serialize one admission pass, never the lifetime of a child.
            with turn(wb.DATA / "dispatch.lock"), wb.receipt_write() as con:
                launch, interrupted, blocked = admit(con, processes, recover_only, only)
                for key in launch:
                    directory = job_dir(key)
                    directory.mkdir(parents=True, exist_ok=True)
                    guard = guards[key] = leases.enter_context(contextlib.ExitStack())
                    if not guard.enter_context(exclusive(directory / "launch.lock")):
                        raise ValueError(f"Busy launcher for {key}")
                pending = {r[0] for r in con.execute(
                    "SELECT id FROM queue WHERE state IN ('WAITING','RUNNING','QUEUED')")}
            if only:
                pending.intersection_update(only)
            if recover_only:
                return {"interrupted": interrupted}
            watched.update(pending)
            watched.update(interrupted)
            watched.update(blocked)
            for key in launch:
                with wb.database(True) as con:
                    job = lookup(con, key)
                if job["kind"] in ("parity", "project"):
                    try:
                        assert_pinned(job["spec"])
                    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
                        with wb.receipt_write() as con:
                            state = "SUPERSEDED" if isinstance(exc, Superseded) else "FAIL"
                            complete(con, job, state, str(exc))
                        continue
                directory = job_dir(key)
                try:
                    with (directory / "run.log").open("xb") as log:
                        processes[key] = subprocess.Popen(
                            ["pwsh", "-NoProfile", "-NonInteractive", "-File",
                             str(wb.HOME / "Invoke-WorkbenchJob.ps1"), "-Id", key],
                            stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                except OSError as exc:
                    with wb.receipt_write() as con:
                        complete(con, lookup(con, key), "FAIL", f"Could not start worker. {exc}")
            if not pending and not processes:
                break
            time.sleep(0.3)
        with wb.database(readonly=True) as con:
            results = {k: lookup(con, k)["state"] for k in (only or sorted(watched))}
        for key, state in results.items():
            if state in ("PASS", "FAIL"):
                wb.notify("job", job=key, outcome=state)
        return results


def main(argv):
    parser = argparse.ArgumentParser(prog="workbench.py queue")
    sub = parser.add_subparsers(dest="command", required=True)
    add = sub.add_parser("add", help="Queue a pinned parity build")
    add.add_argument("mod")
    add.add_argument("--branch", default="main")
    add.add_argument("--scope", choices=("Iterate", "Full"), default="Iterate")
    add.add_argument("--offline", action="store_true")
    for name in ("verify", "prepare", "retry", "cancel"):
        action = sub.add_parser(name)
        action.add_argument("id")
        if name in ("verify", "prepare"):
            action.add_argument("--target", default=ecosystem.ITERATION_TARGET)
        if name == "retry":
            action.add_argument("--source", help="Replacement build ID for a blocked consumer")
    for name in ("list", "run", "recover"):
        sub.add_parser(name)
    sub.add_parser("projects", help="Show registered projects and supported parallel checks")
    pilot = sub.add_parser("pilot", aliases=["parallel"], help="Inspect or dispatch pinned pilot submissions")
    pilot.add_argument("submissions", nargs="*")
    group = pilot.add_mutually_exclusive_group()
    group.add_argument("--run", action="store_true")
    group.add_argument("--history", type=int, metavar="COUNT")
    group.add_argument("--audit-failures", action="store_true")
    group.add_argument("--preview", nargs=2, metavar=("MOD", "BRANCH"))
    args = parser.parse_args(argv)
    try:
        if args.command == "projects":
            import workbench_projects
            result = list(workbench_projects.inventory())
        elif args.command in ("pilot", "parallel"):
            import workbench_pilot
            result = workbench_pilot.command(args)
        elif args.command in ("run", "recover"):
            result = run(args.command == "recover")
            if args.command == "run":
                import workbench_pilot
                for item in workbench_pilot.finish_pending():
                    result[item["submission"]] = "PASS" if item["passed"] else "FAIL"
                    if not item["passed"]:
                        print(item.get("reason", "Review affected checks"), file=sys.stderr)
        else:
            with wb.receipt_write() as con:
                if args.command == "list":
                    result = list(wb.queue_rows(con))
                elif args.command == "add":
                    result = insert(con, build_spec(args.mod, args.branch, args.scope, args.offline))
                else:
                    job = lookup(con, args.id)
                    if args.command == "cancel":
                        if job["state"] != "QUEUED":
                            raise ValueError("Only queued jobs can be cancelled")
                        complete(con, job, "CANCELLED")
                        result = args.id
                    elif args.command == "retry":
                        result = retry(con, job, args.source)
                    else:
                        result = insert(con, consumer(job, args.command, args.target))
        print(result if isinstance(result, str) else json.dumps(result, indent=2))
        if args.command in ("pilot", "parallel") and args.run and not result["passed"]:
            raise SystemExit(1)
        if args.command == "run" and any(state != "PASS" for state in result.values()):
            raise SystemExit(1)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    # Internal worker command. The public CLI never accepts arbitrary programs.
    result = worker(sys.argv[1], sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 0)
    if result is not None:
        print(json.dumps(result))
