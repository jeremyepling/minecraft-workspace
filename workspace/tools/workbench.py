"""Local history for Minecraft checks. All paths are relative to the installed workspace."""
import argparse
import contextlib
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import time
import uuid
import xml.etree.ElementTree as ET

import ecosystem
import workbench_coordinator as planning

HOME = ecosystem.WORKSPACE
DATA = HOME / ".workbench"
DB = DATA / "history.sqlite3"
TRACKED_KINDS = {"mod", "client", "modpack", "workspace", "guide", "library", "fork", "tooling"}
STAGES = ("planned", "active", "decision", "review", "done")


def launcher_exited(pid, stamp):
    """Only classify a missing end when the original process is demonstrably gone."""
    if type(pid) is not int or not 0 < pid < 2**32:
        return False
    if os.name != "nt":
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        except (OSError, OverflowError):
            pass
        return False

    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.restype = wintypes.HANDLE
    handle = kernel.OpenProcess(0x1000 | 0x100000, False, pid)  # limited query and synchronize
    if not handle:
        return ctypes.get_last_error() == 87  # invalid PID, not access denied
    handle = wintypes.HANDLE(handle)
    try:
        if kernel.WaitForSingleObject(handle, 0) == 0:
            return True
        times = [ctypes.c_uint64() for _ in range(4)]
        if kernel.GetProcessTimes(handle, *(ctypes.byref(t) for t in times)):
            created = times[0].value / 10_000_000 - 11644473600
            return created > datetime.fromisoformat(stamp).timestamp() + 1
        return False
    finally:
        kernel.CloseHandle(handle)


def now():
    return datetime.now(timezone.utc).isoformat()


COMMIT_RETRIES = 3
RETRY_WAIT_MS = 2000


def commit_history(con):
    """SQLITE_BUSY leaves COMMIT retryable. Never replay the transaction body or a worker."""
    if not con.in_transaction:
        return
    started = time.monotonic()
    for attempt in range(COMMIT_RETRIES + 1):
        try:
            con.commit()
            return
        except sqlite3.OperationalError as exc:
            if (getattr(exc, "sqlite_errorcode", None) != sqlite3.SQLITE_BUSY or not con.in_transaction):
                raise
            print(f"Workbench history busy after {time.monotonic() - started:.3f}s "
                  f"(commit {attempt + 1}/{COMMIT_RETRIES + 1})", file=sys.stderr, flush=True)
            if attempt == COMMIT_RETRIES:
                raise
            con.execute(f"PRAGMA busy_timeout={RETRY_WAIT_MS}")


@contextlib.contextmanager
def database(readonly=False):
    if readonly:
        con = sqlite3.connect(DB.as_uri() + "?mode=ro", uri=True, timeout=10)
    else:
        DATA.mkdir(exist_ok=True)
        con = sqlite3.connect(DB, timeout=10)
    con.row_factory = sqlite3.Row
    with contextlib.closing(con), con:
        if not readonly:
            con.executescript("""
                CREATE TABLE IF NOT EXISTS events (
                    id TEXT PRIMARY KEY, kind TEXT NOT NULL, stamp TEXT NOT NULL,
                    detail TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS chronology ON events(kind, stamp DESC);
                CREATE TABLE IF NOT EXISTS queue (
                    id TEXT PRIMARY KEY, state TEXT NOT NULL, detail TEXT NOT NULL
                );
            """)
        yield con


@contextlib.contextmanager
def receipt_write():
    # Other writers (notably integration checks) have their own retry and revalidation rules.
    with database() as con:
        yield con
        commit_history(con)


def append(con, kind, stamp, detail, key=None):
    payload = json.dumps(detail, sort_keys=True)
    if key is None:
        key = hashlib.sha256((kind + stamp + payload).encode()).hexdigest()
    con.execute("INSERT INTO events VALUES (?,?,?,?) ON CONFLICT(id) DO NOTHING",
                (key, kind, stamp, payload))
    return key


def rows(con, kind):
    for row in con.execute("SELECT * FROM events WHERE kind=? ORDER BY stamp DESC, rowid DESC", (kind,)):
        event = dict(json.loads(row["detail"]), stamp=row["stamp"], id=row["id"])
        # Keep feature history discoverable without rewriting old evidence or its original hashes.
        if kind == "feature" and event.get("mod") == "world-studio":
            event["mod"] = "brine"
        if event.get("mod") == "factory-field-guide":
            event["mod"] = "quest-atlas"
        if event.get("mod") == "workbench-private-site":
            event["mod"] = "minecraft-workspace"
        yield event


def catalog():
    projects, contracts = ecosystem.registry(HOME / "ecosystem.json")
    ecosystem.describe(projects, contracts, HOME.parent)
    return projects, contracts


def plan(mod, scope):
    import workbench_ownership
    projects, contracts = catalog()
    if projects.get(mod, {}).get("kind") not in ("mod", "client") or scope not in ("Iterate", "Full"):
        raise ValueError("Expected a registered mod and Iterate or Full")
    info = projects[mod]
    folder = HOME.parent / info["checkout"]
    issues = ecosystem.parity_issues(folder, info["targets"], ecosystem.supported_games())
    if issues:
        raise ValueError(", ".join(issues))
    impact = ecosystem.impact(projects, contracts, mod, None)
    targets = ecosystem.scoped_targets(info["targets"], scope)
    import workbench_java
    return dict(mod=mod, scope=scope, targets=targets, partners=impact["partners"],
                gradleJava=workbench_java.GRADLE, gameJava=workbench_java.requirements(targets),
                ownership=workbench_ownership.review(mod, folder),
                candidate_scenarios=impact["scenarios"], tasks=ecosystem.parity_tasks(targets, info["kind"] == "client"),
                gameplay="Check the private client and matching host separately." if info["kind"] == "client" else
                "Select applicable server and client cases separately. This plan runs nothing.")


def thread_id(value):
    try:
        return str(uuid.UUID(value))
    except (ValueError, TypeError, AttributeError):
        raise ValueError("Expected a Codex thread UUID") from None


def feature_history(con):
    # A correction attaches to one event, preserving dates, delivery metrics and other branch lifetimes.
    links = {}
    for link in rows(con, "feature-thread"):
        links.setdefault(link["feature"], link["thread"])
    # Old early handoffs wrote review events. Recover only the exact active -> review
    # transition paired with a pinned Iterate dependency. Leave ambiguous requests alone.
    events = list(rows(con, "feature"))
    seen = set()
    early = None
    for i, event in enumerate(events):
        key = event["mod"], event["branch"]
        if (key not in seen and event.get("stage") == "review" and event.get("ask")
                and "inputIntent" not in event):
            before = next((e for e in events[i+1:] if (e["mod"], e["branch"]) == key), {})
            if (before.get("stage") == "active" and not before.get("ask") and before.get("tip") == event.get("tip")
                    and all(event.get(k) == before.get(k) for k in ("tasks", "note", "title", "acceptance", "owner"))):
                if early is None:
                    sources = {j["after"] for j in queue_rows(con) if j.get("after") and j.get("buildPin")
                               and j["spec"].get("scope") == "Full"}
                    early = {r["feature"]: r for r in rows(con, "playtest")
                             if r.get("isolated") and not r.get("intent") and r.get("source") in sources}
                if event["id"] in early and early[event["id"]]["revision"] == event.get("tip"):
                    event.update(stage="active", legacyGoal=event["ask"], ask="")
        seen.add(key)
        if event["id"] in links:
            event["thread"] = links[event["id"]]
        yield event


def notify(kind, **data):
    if (DATA / "coordinator/enabled").is_file():
        try:
            import workbench_notify
            workbench_notify.emit(kind, **data)
        except Exception as exc:
            print("Could not record notification:", type(exc).__name__, file=sys.stderr)


def track(mod, branch, *, clear_tasks=False, resolved=False, thread=None, expected_event=None,
          defer_notice=False, **fields):
    entry = _track(mod, branch, clear_tasks=clear_tasks, resolved=resolved, thread=thread,
                   expected_event=expected_event, **fields)
    # The feature transaction is authoritative. Never roll it back or retry it for a sidecar.
    if not defer_notice and (entry.get("stage") == "done" or planning.needs_input(entry)):
        notify("feature", feature=entry)
    if (DATA / "context" / "enabled.json").is_file():
        import workbench_context
        workbench_context.checkpoint(mod, branch)
    return entry


def _track(mod, branch, *, clear_tasks=False, resolved=False, thread=None, expected_event=None, **fields):
    projects, _ = catalog()
    if mod not in projects or not branch.strip():
        raise ValueError("Expected a registered project and branch")
    with database() as con:
        con.execute("BEGIN IMMEDIATE")
        old = next((r for r in feature_history(con) if (r["mod"], r["branch"]) == (mod, branch)), {})
        if expected_event is not None and old.get("id") != expected_event:
            raise ValueError("Feature changed during handoff. Confirm the current review before retrying.")
        if thread is not None:
            thread = thread_id(thread)
            if old and not (clear_tasks or resolved or any(v is not None for v in fields.values())):
                if old.get("thread") != thread:
                    append(con, "feature-thread", now(), dict(feature=old["id"], thread=thread))
                return dict(old, thread=thread)
        entry = dict(mod=mod, branch=branch, title=branch, scope="Unspecified", stage="active",
                     acceptance="", note="", owner="", tasks=[], ask="", base="", tip="", landed="", thread="",
                     lane="idea", priority="normal", after="", monitoring=False)
        reopening = old.get("stage") == "done" and fields.get("stage") not in (None, "done")
        if not reopening:
            entry.update({k: old[k] for k in entry if k in old})
        entry.update({k: v for k, v in fields.items() if v is not None})
        if thread:
            entry["thread"] = thread
        elif not entry["thread"] and entry["stage"] != "done":
            # Keep the first coordinator across worker updates. Shell-only sessions may lack an ID.
            with contextlib.suppress(ValueError):
                entry["thread"] = thread_id(os.getenv("CODEX_THREAD_ID"))
        if clear_tasks or entry["stage"] == "done":
            entry["tasks"] = []
        if resolved or entry["stage"] == "done":
            entry["ask"] = ""
        if resolved and entry["stage"] in ("decision", "review"):
            entry["stage"] = "active"
        if entry["stage"] != "active":
            if fields.get("monitoring"):
                raise ValueError("Only ongoing work can be monitored")
            entry["monitoring"] = False
        if fields.get("lane") is not None and entry["stage"] != "planned":
            raise ValueError("Use --stage planned for an idea, ready work or parked work")
        entry["inputIntent"] = "required" if planning.needs_input(entry) else "none"
        planning.validate(entry, projects, feature_history(con))
        key = append(con, "feature", now(), entry)
    return dict(entry, id=key)


def begin(checkout, scope, targets, queue_id=None):
    folder = Path(checkout).resolve()
    mod_id = ecosystem.mod_metadata(folder)["mod_id"]
    projects, _ = catalog()
    mod = next(k for k, p in projects.items() if p.get("modId") == mod_id)
    key = uuid.uuid4().hex
    info = dict(mod=mod, checkout=str(folder), scope=scope, targets=targets, queueId=queue_id,
                branch=ecosystem.git(folder, "branch", "--show-current") or "(detached)",
                revision=ecosystem.git(folder, "rev-parse", "HEAD"),
                dirty=bool(ecosystem.git(folder, "status", "--porcelain")))
    with receipt_write() as con:
        append(con, "parity", now(), info, key)
    return key


def finish(key, outcome, counts):
    with receipt_write() as con:
        row = con.execute("SELECT detail FROM events WHERE id=? AND kind='parity'", (key,)).fetchone()
        if not row:
            raise ValueError("Unknown parity run")
        start = json.loads(row[0])
        folder = Path(start["checkout"])
        changed = (ecosystem.git(folder, "rev-parse", "HEAD") != start["revision"]
                   or bool(ecosystem.git(folder, "status", "--porcelain")))
        if outcome == "PASS" and (set(counts) != set(start["targets"]) or
                                  any(type(n) is not int or n <= 0 for n in counts.values())):
            raise ValueError("Passing parity needs executed JUnit cases for each planned target")
        append(con, "finish", now(), dict(outcome=outcome, changed=changed, counts=counts), "end-" + key)


def record_check(target, record):
    with database() as con:
        append(con, "ecosystem", record["completed"], dict(record, target=target))


def report_cases(path):
    with path.open("rb") as f:
        raw = f.read(8_000_001)
    if len(raw) > 8_000_000 or b"<!DOCTYPE" in raw.upper() or b"\0" in raw:
        raise ValueError("Expected a small UTF-8 test report without a DTD")
    root = ET.fromstring(raw)
    cases = list(root.iter("testcase"))
    if not cases:
        raise ValueError("No testcase elements")
    return hashlib.sha256(raw).hexdigest(), cases


def read_report(path, mod):
    digest, cases = report_cases(path)
    def failed(case):
        return case.find("failure") is not None or case.find("error") is not None
    return dict(mod=mod, source=path.relative_to(HOME).as_posix(),
                digest=digest, cases=len(cases),
                skipped=sum(c.find("skipped") is not None for c in cases),
                failures=[c.get("name", "(unnamed)") for c in cases if failed(c)])


def ingest(projects):
    issues = []
    sources = {k: k for k, p in projects.items() if p["kind"] == "mod"}
    sources["bubble-pops"] = "frenchies"
    with database() as con:
        for path in (HOME / ".tmp/ecosystem").glob("*/*.json"):
            try:
                record = json.loads(path.read_text(encoding="utf-8-sig"))
                if (not isinstance(record, dict) or not isinstance(record.get("revisions"), dict)
                        or not isinstance(record.get("check"), str) or record.get("status") not in ("PASS", "FAIL")
                        or not isinstance(record.get("completed"), str) or "definition" not in record):
                    raise ValueError("Incomplete receipt")
                append(con, "ecosystem", record["completed"], dict(record, target=path.parent.name))
            except (OSError, ValueError) as exc:
                issues.append(f"{path.name} • {exc}")
        for name, mod in sources.items():
            for path in (HOME / "evidence" / name).rglob("*.xml"):
                try:
                    if path.stat().st_size > 8_000_000:
                        raise ValueError("Report exceeds size limit")
                    detail = read_report(path, mod)
                    stamp = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat()
                    append(con, "report", stamp, detail, detail["source"] + "#" + detail["digest"])
                except (OSError, ValueError, ET.ParseError) as exc:
                    issues.append(f"{path.name} • {exc}")
    return issues


def queue_rows(con):
    # An existing database may be queried by the read-only server before its first upgrade.
    if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='queue'").fetchone():
        for row in con.execute("SELECT * FROM queue ORDER BY rowid DESC"):
            yield dict(json.loads(row["detail"]), id=row["id"], state=row["state"])


def history(con):
    ends = {r["id"][4:]: r for r in rows(con, "finish")}
    for job in rows(con, "parity"):
        end = ends.get(job["id"], {})
        job.update(outcome=end.get("outcome", "OPEN"), counts=end.get("counts", {}),
                   completed=end.get("stamp"), local=job["dirty"] or end.get("changed", False))
        yield job


def matrix(projects, contracts, states, receipts):
    import workbench_integrations as integrations
    verified = {}
    latest = {}
    for row in receipts:
        latest.setdefault((row["target"], row["check"]), row)
    mods = [m for m, p in projects.items() if p["kind"] == "mod"]
    groups = sorted({c["scenario"] for c in contracts if c["type"] != "pack"} | {"build-" + m for m in mods})
    for target in sorted({t for mod in mods for t in projects[mod]["targets"]}):
        for name in groups:
            keys, definition = ecosystem.scenario_inputs(contracts, name)
            record = latest.get((target, name))
            revisions = {k: states.get(k) for k in keys}
            status = ecosystem.evidence_status(record, revisions, definition) if all(revisions.values()) else "UNKNOWN"
            if status == "PASS" and "integrationSha256" in record:
                key = record["evidence"], record["integrationSha256"]
                if key not in verified:
                    try:
                        integrations.verify_evidence(dict(kind="combined", evidence=key[0], sha256=key[1]))
                        verified[key] = "PASS"
                    except integrations.ERRORS:
                        verified[key] = "STALE"
                status = verified[key]
            yield dict(target=target, check=name, mods=keys, status=status,
                       completed=record and record["completed"])


def coverage(projects, states, jobs, restarts, explorations, timings, visuals, multiplayer=()):
    """Evidence for the primary checkout. A clean branch result counts only at the same commit."""
    for mod, project in projects.items():
        if project["kind"] not in ("mod", "client"):
            continue
        revision = states.get(mod)

        def current(row):
            return bool(revision and row.get("revision") == revision and not revision.endswith("+dirty")
                        and not row.get("local") and not row.get("dirty"))

        builds = {}
        for job in jobs:
            if job["mod"] == mod and current(job):
                for target in job["targets"]:
                    builds.setdefault(target, job["outcome"])
        runs = [r for r in restarts if r["mod"] == mod]
        matched = [r for r in runs if current(r)]
        results = {r["outcome"] for r in matched}
        status = "STALE" if runs else "UNTESTED"
        if results:
            status = "MIXED" if len(results) > 1 else next(iter(results))
        live = [r for r in multiplayer if r["mod"] == mod and current(r)]
        yield dict(mod=mod, revision=revision, targets=project["targets"], builds=builds,
                   restartStatus=status, restartTargets=sorted({r["target"] for r in matched}),
                   restartPasses=sum(r["outcome"] == "PASS" for r in matched),
                   restartFailures=sum(r["outcome"] == "FAIL" for r in matched),
                   restartIds=[r["id"] for r in matched],
                   multiplayer=any(r["players"] >= 2 and r["outcome"] == "PASS" for r in matched),
                   twoPlayerGameTest=live[0]["outcome"] if live else "UNTESTED",
                   twoPlayerTarget=live[0]["target"] if live else None,
                   twoPlayerIds=[r["id"] for r in live],
                   explorationRuns=sum(r["mod"] == mod and current(r) and not r.get("historical")
                                       for r in explorations),
                   timingPairs=sum(r["mod"] == mod and r["revisions"][-1] == revision for r in timings),
                   archivedVisualPairs=sum(r["mod"] == mod for r in visuals))


def parity_data(con):
    return dict(jobs=list(history(con)), queue=list(queue_rows(con)),
                directJars={row["id"][5:]: row["artifacts"] for row in rows(con, "direct-jars")
                            if row["id"].startswith("jars-")})


def coordinator(register=None, capacity=None):
    if register is not None or capacity is not None:
        with database() as con:
            con.execute("BEGIN IMMEDIATE")
            previous = next(rows(con, "coordinator"), {})
            settings = dict(thread=thread_id(register) if register else previous.get("thread", ""),
                            capacity=capacity if capacity is not None else previous.get("capacity", 2))
            if not settings["thread"] or not 1 <= settings["capacity"] <= 20:
                raise ValueError("Register a Codex thread and use a target of 1 to 20 features")
            append(con, "coordinator", now(), settings)
    return snapshot()["coordinator"]


def snapshot():
    started = now()
    import workbench_integrations as integrations
    import workbench_regression as regression
    import workbench_maintenance as maintenance
    import workbench_analysis as analysis
    import workbench_flow as flow
    projects, contracts = catalog()
    states, branches = {}, []
    for key, p in projects.items():
        folder = HOME.parent / p["checkout"]
        if not (folder / ".git").exists():
            continue
        if p["kind"] in TRACKED_KINDS:
            states.update(ecosystem.snapshot(HOME.parent, projects, [key]))
        if p["kind"] in TRACKED_KINDS and p["kind"] != "fork":
            # Fork checkouts include retained upstream work. Track only explicitly started features.
            for block in ecosystem.git(folder, "worktree", "list", "--porcelain").split("\n\n"):
                info = dict(line.split(" ", 1) for line in block.splitlines() if " " in line)
                ref = info.get("branch", "").removeprefix("refs/heads/")
                if ref.startswith("feature/"):
                    branches.append(dict(mod=key, branch=ref, checkout=info["worktree"], revision=info["HEAD"]))
    with database(readonly=True) as con:
        features = list(feature_history(con))
        checks = list(rows(con, "ecosystem"))
        latest = {}
        for feature in features:
            latest.setdefault((feature["mod"], feature["branch"]), feature)
        for item in branches:
            entry = latest.setdefault((item["mod"], item["branch"]),
                                      dict(title=item["branch"], stage="active", scope="Unspecified"))
            latest[item["mod"], item["branch"]] = dict(entry, **item)
        parity = parity_data(con)
        jobs, queue, reports = parity["jobs"], parity["queue"], list(rows(con, "report"))
        restarts = list(rows(con, "restart"))
        multiplayer = list(rows(con, "multiplayer"))
        explorations = list(rows(con, "exploration"))
        timings, visuals = list(rows(con, "timing")), list(rows(con, "visual"))
        benchmarks = {r["id"]: r for r in rows(con, "benchmark")}
        comparisons = list(rows(con, "regression"))
        for item in comparisons:
            if item["kind"] == "benchmark":
                a, b = (benchmarks[key] for key in (item["source"], item["candidate"]))
                item.update(sameJar=a["jar"] == b["jar"], sameWorld=a["archiveSha512"] == b["archiveSha512"])
        data = dict(asOf=started, revisions=states, features=[dict(f) for f in latest.values()], decisions=features,
                    benchmarks=list(benchmarks.values()), regressions=comparisons,
                    baselines=regression.active(con),
                    **parity, reports=reports, receipts=checks,
                    explorations=explorations, restarts=restarts, timings=timings, visuals=visuals,
                    multiplayer=multiplayer, sequenceCases=list(rows(con, "sequence-case")),
                    coverage=list(coverage(projects, states, jobs, restarts, explorations, timings, visuals, multiplayer)),
                    workflows=flow.workflows(con), knowledge=flow.knowledge(con),
                    triage=analysis.failures(jobs, queue, reports, list(rows(con, "comparison")), restarts, multiplayer),
                    matrix=list(matrix(projects, contracts, states, checks)))
        data["integrations"] = integrations.report(states, projects, contracts, rows(con, "integration"))
        data["maintenance"] = maintenance.rank(data, projects)
        annotate_playtests(data["features"], con, parity)
        data["coordinator"] = planning.board(data["features"], next(rows(con, "coordinator"), {}), queue)
        return data


def historic_merge(data, feature, log, ancestors):
    """Recover a fast-forward within this feature's lifetime, before retirement receipts existed."""
    key = feature["mod"], feature["branch"]
    start = None
    for event in data["decisions"]:
        if (event["mod"], event["branch"]) != key:
            continue
        if event["stage"] == "done":
            if start:
                break
            continue
        start = event["stamp"]
    if not start:
        return None
    last = next((j for j in data["jobs"] if (j["mod"], j["branch"]) == key
                 and start <= j["stamp"] <= feature["stamp"]), None)
    lower = int(datetime.fromisoformat(last["stamp"] if last else start).timestamp())
    upper = int(datetime.fromisoformat(feature["stamp"]).timestamp())
    for line in log:
        values = line.split("\t", 2)
        if len(values) != 3:
            continue
        commit, selector, action = values
        stamp = selector.rpartition("@{")[2].rstrip("}")
        if commit not in ancestors or not stamp.isdigit() or not lower <= int(stamp) <= upper:
            continue
        if action == f"merge {feature['branch']}: Fast-forward":
            return commit
        if last and not last["local"] and last["revision"] == commit and action == f"merge {commit}: Fast-forward":
            return commit
    return None


def branch_inventory(data, projects):
    """Compare committed tips with the local target. Never fetch or infer merges from task status."""
    for mod, project in projects.items():
        if project["kind"] not in TRACKED_KINDS:
            continue
        folder = HOME.parent / project["checkout"]
        primary = project["branch"]
        tracked = {f["branch"]: f for f in data["features"] if f["mod"] == mod and f["branch"] != primary}
        refs = {}
        if (folder / ".git").exists():
            raw = ecosystem.git(folder, "for-each-ref", "--format=%(refname)%09%(objectname)%09%(worktreepath)",
                                "refs/heads/", "refs/remotes/origin/")
            for line in raw.splitlines():
                ref, sha, *path = line.split("\t")
                local = ref.startswith("refs/heads/")
                name = ref.removeprefix("refs/heads/" if local else "refs/remotes/origin/")
                if name == "HEAD":
                    continue
                row = refs.setdefault(name, {})
                row["local" if local else "origin"] = sha
                if local and path and path[0]:
                    row["checkout"] = path[0]
        reachable, logs = {}, {}
        for name in sorted((refs.keys() | tracked.keys()) - {primary}):
            feature = tracked.get(name, {})
            ref = refs.get(name, {})
            base = feature.get("base") or primary
            target = refs.get(base, {}).get("local")
            if target and target not in reachable:
                reachable[target] = set(ecosystem.git(folder, "rev-list", target).splitlines())
            ancestors = reachable.get(target, set())
            tip = ref.get("local") or ref.get("origin") or feature.get("tip")
            landed = feature.get("landed") if tip and tip == feature.get("tip") else None
            recovered = None
            if not tip and target and feature.get("stage") == "done":
                if base not in logs:
                    logs[base] = ecosystem.git(folder, "reflog", "show", "--date=unix",
                                               "--format=%H%x09%gD%x09%gs", "refs/heads/" + base).splitlines()
                recovered = historic_merge(data, feature, logs[base], ancestors)
            status = "Unknown"
            if recovered:
                status = "Merged"
            elif target and tip:
                if tip == target and not landed:
                    status = "At base"
                elif tip in ancestors or landed in ancestors:
                    status = "Merged"
                elif ref:
                    status = "Not merged"
            elif not ref and feature.get("stage") == "planned":
                status = "Planned"
            dirty = None
            if ref.get("checkout"):
                try:
                    dirty = bool(ecosystem.git(ref["checkout"], "status", "--porcelain"))
                except (OSError, subprocess.CalledProcessError):
                    pass
            yield dict(mod=mod, branch=name, base=base, target=target, tip=tip, landed=landed,
                       status=status, dirty=dirty, recovered=recovered, **ref)


def publish_dashboard(template, data):
    # A stylesheet works from file:// without a server, executable sidecar or cross-origin fetch.
    version = int(datetime.fromisoformat(data["asOf"]).timestamp() * 1_000_000)
    data["version"] = version
    payload = json.dumps(data, ensure_ascii=True).replace("<", "\\u003c")
    output = DATA / "index.html"
    marker = DATA / "version.css"
    prefix = ":root{--workbench-version:"
    page = DATA / (uuid.uuid4().hex + ".tmp")
    signal = DATA / (uuid.uuid4().hex + ".tmp")
    try:
        page.write_text(template.replace("/*DATA*/", payload), encoding="utf-8")
        signal.write_text(prefix + str(version) + "}", encoding="ascii")
        # Concurrent chats may finish generating in reverse order. Serialize only publication.
        with database() as con:
            con.execute("BEGIN IMMEDIATE")
            if marker.exists() and output.exists():
                prior = marker.read_text(encoding="utf-8", errors="replace").removeprefix(prefix).removesuffix("}")
                if prior.isdecimal() and int(prior) > version:
                    return output
            page.replace(output)
            signal.replace(marker)
    finally:
        page.unlink(missing_ok=True)
        signal.unlink(missing_ok=True)
    return output


def playtest_reviews(con):
    reviews = {}
    for event in rows(con, "playtest"):
        reviews.setdefault(event["feature"], event)
    return reviews


def annotate_playtests(features, con, parity=None):
    # Read only the current feature event, Git and receipts. The local handler revalidates the world.
    reviews = playtest_reviews(con)
    from practice_plan import current_build
    blocked = {r["review"] for r in rows(con, "practice-review-blocked")}
    for f in features:
        f.pop("playtest", None)
        f.pop("playtestGoal", None)
        row = reviews.get(f.get("id"))
        if not row or f["stage"] not in ("active", "review", "decision"):
            continue
        goal = row.get("goal") if row.get("intent") == "optional" else f.get("legacyGoal")
        if not goal and not planning.needs_input(f):
            continue
        f["playtest"] = dict(stale=True)
        if (f.get("revision") != row["revision"] or row["id"] in blocked or row["mod"] != f["mod"]
                or row["branch"] != f["branch"] or not re.fullmatch("[a-f0-9]{32}", row["id"])
                or not re.fullmatch("[a-f0-9]{40}", row["revision"] or "")
                or not re.fullmatch(r"21\.1\.\d+", row.get("loader") or "")):
            continue
        if row.get("isolated"):
            if parity is None:
                parity = parity_data(con)
            if not current_build(parity["queue"], parity["jobs"], row):
                continue
        if f.get("checkout"):
            try:
                if ecosystem.git(Path(f["checkout"]), "status", "--porcelain"):
                    continue
            except (OSError, subprocess.CalledProcessError):
                continue
        f["playtest"] = dict(key=row["id"], loader=row["loader"], barrel=row["barrel"],
                             station=row.get("station"), spawn=row.get("spawn"), name=row.get("name"))
        if goal and not planning.needs_input(f):
            f["playtestGoal"] = goal


def dashboard_feature(f):
    # Presentation only. Use the existing site allowlist so a running sync process
    # can carry the new view without sending an enrollment, protocol URI or job ID.
    if f.get("playtestGoal"):
        import workbench_site
        goal = workbench_site.clean(f["playtestGoal"])
        if re.search(r"\b[a-fA-F0-9]{32,}\b", goal):
            goal = "[Local details omitted]"
        return dict(f, stage="playtest", ask=goal)
    return f


def dashboard():
    import workbench_disk
    import workbench_release as release
    import workbench_metrics as metrics
    projects, _ = catalog()
    issues = ingest(projects)
    data = snapshot()
    data["branches"] = list(branch_inventory(data, projects))
    review = release.gather(data, projects)
    data.update(releases=review["items"], dependencies=review["dependencies"])
    data["efficiency"] = metrics.report()["items"]
    data["contention"] = metrics.contention()
    data["disk"] = workbench_disk.latest()
    data["diskReview"] = workbench_disk.latest("disk-review")
    data["warnings"] = issues
    import workbench_dashboard
    with database(readonly=True) as con:
        import practice_plan
        data["practice"] = practice_plan.snapshot(data, con)
        data["practiceRuntimes"] = next(rows(con, "practice-runtimes"), {}).get("targets", {})
        data["isolatedReviews"] = {r["id"]: r for r in playtest_reviews(con).values() if r.get("isolated")}
    from workbench_network import network
    data["network"] = network(data, DATA, local=True)
    del data["isolatedReviews"]
    template = workbench_dashboard.local(HOME / "dashboard")
    data["features"] = [dashboard_feature(f) for f in data["features"]]
    # General has a separate local register, outside Minecraft tracking, reports and sync.
    import workbench_general
    personal = workbench_general.snapshot()
    if personal is not None:
        data["general"] = personal
    output = publish_dashboard(template, data)
    return dict(path=str(output), warnings=issues, **{k: len(data[k]) for k in
                ("features", "jobs", "queue", "reports", "receipts", "matrix", "triage", "explorations",
                 "restarts", "timings", "visuals", "workflows", "knowledge", "multiplayer",
                 "benchmarks", "baselines", "regressions", "maintenance", "releases", "dependencies", "efficiency", "integrations")})


def main():
    if sys.argv[1:2] == ["context"]:
        import workbench_context
        return workbench_context.main(sys.argv[2:])
    if sys.argv[1:2] == ["library"]:
        import workbench_library
        return workbench_library.main(sys.argv[2:])
    if sys.argv[1:2] == ["explore"]:
        import workbench_explore
        raise SystemExit(workbench_explore.main(sys.argv[2:]))
    if sys.argv[1:2] == ["queue"]:
        import workbench_queue
        return workbench_queue.main(sys.argv[2:])
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="action", required=True)
    import workbench_analysis as analysis
    analysis.commands(sub)
    import workbench_evidence as evidence
    extra = evidence.commands(sub)
    fixtures = sub.add_parser("fixtures", help="Check Practice Worlds provenance without launching Minecraft")
    for option in ("mod", "target", "source"):
        fixtures.add_argument("--" + option)
    def inspect_fixtures(**options):
        from workbench_fixtures import report
        return report(**options)
    extra["fixtures"] = inspect_fixtures
    audit = sub.add_parser("recovery-audit", help="Verify restored integration evidence and parity JARs without launching checks")
    audit.add_argument("--mod")
    audit.add_argument("--since", help="Inclusive ISO timestamp with offset")
    audit.add_argument("--until", help="Exclusive ISO timestamp with offset")
    def recovery_audit(**options):
        from workbench_recovery import audit
        try:
            return audit(**options)
        except (OSError, sqlite3.Error, ValueError) as exc:
            ap.error(str(exc))
    extra["recovery-audit"] = recovery_audit
    pack = sub.add_parser("pack-memory", help="Check a pack export against reviewed testing budgets")
    pack.add_argument("manifest", type=Path)
    pack.add_argument("mode", choices=["client", "server", "pair"])
    def pack_memory(manifest, mode):
        import workbench_packs
        return workbench_packs.plan(workbench_packs.read_manifest(manifest), mode)
    extra["pack-memory"] = pack_memory
    import workbench_java
    import workbench_survival
    java = sub.add_parser("java", help="Check required local JDKs before launching")
    java.add_argument("targets", nargs="+")
    java.add_argument("--direct", action="store_true")
    extra["java"] = workbench_java.resolve
    survival = sub.add_parser("survival", help="Plan Block & Brush Survival GameTests without launching")
    survival.add_argument("target")
    survival.add_argument("--case")
    survival.add_argument("--branch", default="main")
    extra["survival"] = workbench_survival.plan
    import workbench_regression as regression
    extra.update(regression.commands(sub))
    import workbench_maintenance as maintenance
    sub.add_parser("maintenance", help="Recommend checks without launching jobs").add_argument("--mod")
    extra["maintenance"] = maintenance.plan
    import workbench_flow as flow
    extra.update(flow.commands(sub))
    import workbench_release
    import workbench_dependencies
    import workbench_marketing
    import workbench_watch
    import workbench_metrics
    import workbench_integrations
    import workbench_changes
    workbench_changes.register(sub, extra)
    workbench_integrations.register(sub, extra)
    import workbench_storage
    workbench_storage.register(sub, extra)
    import workbench_disk
    workbench_disk.register(sub, extra)
    import workbench_archive
    workbench_archive.register(sub, extra)
    for module in (workbench_release, workbench_dependencies, workbench_marketing, workbench_watch, workbench_metrics):
        module.register(sub, extra)
    sub.add_parser("queue", help="Schedule checks and inspect or recover attempts")
    sub.add_parser("library", help="Open the local Play and Test library")
    sub.add_parser("explore", help="Explore and replay deterministic mod scenarios")
    for name in ("refresh", "status", "mcp"):
        sub.add_parser(name)
    manager = sub.add_parser("coordinator", help="Show the project inbox and suggested starts. Does not launch work.")
    manager.add_argument("--register", type=thread_id, help="Pin the coordinator identity in local Workbench history")
    manager.add_argument("--capacity", type=int, help="Advisory number of concurrent feature commitments")
    extra["coordinator"] = coordinator
    feature = sub.add_parser("track")
    feature.add_argument("--lane", choices=planning.LANES, help="Planned work only. Defaults to idea.")
    feature.add_argument("--priority", choices=planning.PRIORITIES)
    feature.add_argument("--monitoring", action=argparse.BooleanOptionalAction, default=None,
                         help="Follow ongoing observations without occupying an implementation slot")
    deps = feature.add_mutually_exclusive_group()
    deps.add_argument("--after", help="Wait for a tracked project:branch to be done")
    deps.add_argument("--clear-after", action="store_const", const="", dest="after")
    feature.add_argument("mod")
    feature.add_argument("branch")
    feature.add_argument("--thread", type=thread_id, help="Link or transfer this feature to a local Codex thread UUID")
    for field in ("title", "note", "owner", "acceptance", "base", "tip", "landed"):
        feature.add_argument("--" + field)
    feature.add_argument("--stage", choices=STAGES)
    tasks = feature.add_mutually_exclusive_group()
    tasks.add_argument("--task", dest="tasks", action="append", help="Replace remaining steps, in order. Repeat for each step.")
    tasks.add_argument("--clear-tasks", action="store_true")
    attention = feature.add_mutually_exclusive_group()
    attention.add_argument("--ask", help="Specific question or action for Jeremy")
    attention.add_argument("--resolved", action="store_true", help="Clear the request and resume work")
    feature.add_argument("--scope", choices=("Iterate", "Full"))
    preview = sub.add_parser("plan")
    preview.add_argument("mod")
    preview.add_argument("--scope", choices=("Iterate", "Full"), default="Iterate")
    start = sub.add_parser("begin")
    start.add_argument("checkout")
    start.add_argument("scope", choices=("Iterate", "Full"))
    start.add_argument("targets", nargs="+")
    start.add_argument("--queue-id")
    end = sub.add_parser("finish")
    end.add_argument("key")
    end.add_argument("outcome", choices=("PASS", "FAIL"))
    end.add_argument("counts", type=json.loads)
    args = vars(ap.parse_args())
    action = args.pop("action")
    if action == "mcp":
        from workbench_mcp import serve
        serve()
    elif action == "begin":
        print(begin(**args))
    elif action == "finish":
        finish(**args)
    else:
        func = {**extra, "refresh": dashboard, "track": track, "status": snapshot, "plan": plan,
                "triage": analysis.triage, "compare": analysis.compare, "regress": analysis.regress}[action]
        result = func(**args)
        if (action in ("track", "observe-ci") or (action == "coordinator" and any(args.values()))
                or (action == "workflow" and args["operation"] == "start")
                or (action == "disk" and result.get("mode") in ("apply", "review"))):
            try:
                dashboard()
            except (OSError, ValueError, sqlite3.Error, RuntimeError, subprocess.CalledProcessError) as exc:
                print(f"Saved to Workbench. Dashboard refresh failed. Retry refresh: {exc}", file=sys.stderr)
        print(json.dumps(result, indent=2))
        if action == "recovery-audit" and not result["verified"]:
            raise SystemExit(1)
        if action in ("disk", "archive") and result.get("errors"):
            raise SystemExit(1)
        if action == "integration-change" and args["run"] and not result["passed"]:
            raise SystemExit(1)
        if action == "integrations" and args["run"] and not (result["passed"] or result["skipped"]):
            raise SystemExit(1)
        if action == "restart" and result["outcome"] != "PASS":
            raise SystemExit(1)
        if action == "release" and args["strict"] and not result["ready"]:
            raise SystemExit(1)


def cli():
    # Task Scheduler starts pythonw without a console. Run maintenance inside one
    # invisible console so even nested tools inherit it instead of opening windows.
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe" and len(sys.argv) > 1 and sys.argv[1] in {"archive", "disk"}:
        child = subprocess.run([str(exe.with_name("python.exe")), "-B", *sys.argv],
                               creationflags=subprocess.CREATE_NO_WINDOW, stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               env=dict(os.environ, GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never",
                                        GH_PROMPT_DISABLED="1"))
        raise SystemExit(child.returncode)
    main()


if __name__ == "__main__":
    cli()
