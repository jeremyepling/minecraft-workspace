"""Read local Workbench receipts. Only record-cost writes an event."""
from collections import Counter, defaultdict
import csv
import hashlib
import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from statistics import median
from pathlib import Path
import re
import sys
import xml.etree.ElementTree as ET

import workbench as wb
from workbench_maintenance import SCENARIOS

METRIC_MODS = set(SCENARIOS) | {"brine", "riverside", "factory-field-guide", "modpack-toolkit", "wands", "minecraft-toolkit", "minecraft-workspace", "workbench-private-site"}


def register(sub, extra):
    cli = sub.add_parser("metrics", help="Show factory efficiency from local receipts")
    cli.add_argument("--mod", choices=sorted(METRIC_MODS))
    cli.add_argument("--days", type=int, default=30)
    memory = sub.add_parser("memory-stats", help="Summarize local check memory, waits and outcomes")
    memory.add_argument("--days", type=int, default=7)
    memory.add_argument("--runs", action="store_true", help="Include individual traces and checkout names")
    extra["memory-stats"] = memory_stats
    trial = sub.add_parser("commit-trial", help="Replay low Windows commit decisions without delaying any job")
    trial.add_argument("--since", required=True, help="Inclusive ISO timestamp with UTC offset")
    trial.add_argument("--until", required=True, help="Exclusive ISO timestamp with UTC offset")
    trial.add_argument("--floor", type=int, default=8, help="Trial free commit floor in GiB")
    extra["commit-trial"] = commit_trial
    cost = sub.add_parser("record-cost", help="Record one measured agent charge from a billing receipt")
    cost.add_argument("--mod", choices=sorted(METRIC_MODS), required=True)
    for field in ("agent", "reference", "usd"):
        cost.add_argument("--" + field, required=True)
    extra.update({"metrics": report, "record-cost": record_cost})


def launcher_outcome(last):
    if last["event"] in ("returned", "error", "timeout"):
        return last["event"]
    return "interrupted" if wb.launcher_exited(last.get("pid"), last["utc"]) else "open"


def _memory_run(path):
    events = []
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            break  # A launcher may still be writing its last record.
    last = events[-1]
    start = next((e["utc"] for e in events if e["event"] == "admitted"), None)
    outcome = launcher_outcome(last)
    row = dict(id=path.stem, kind=last["kind"], packMode=last.get("packMode") or "",
               pack=last.get("pack") or "", requestedGiB=last["requestedGiB"],
               policy=last.get("policy", "with-margins" if "keepCommitGiB" in last else "pack-only"),
               checkouts=last["checkouts"], outcome=outcome, admitted=start, lastSeen=last["utc"],
               startupWaitMs=last.get("startupWaitMs"),
               memoryWaitMs=last.get("memoryWaitMs"), resourceWaitMs=last.get("resourceWaitMs"),
               runMs=last.get("runMs"), minFreeRamGiB=last.get("minFreeRamGiB"),
               minFreeCommitGiB=last.get("minFreeCommitGiB"))
    for event in events:
        if event.get("reservation"):
            row["reservation"] = event["reservation"]
        if event.get("reservations"):
            row["reservations"] = event["reservations"]
    # Completed traces already contain the minima. Recover unfinished runs from durable samples.
    samples = path.with_suffix(".csv")
    if outcome in ("open", "interrupted") and start and samples.exists():
        with samples.open(encoding="utf-8", newline="") as data:
            for sample in csv.DictReader(data):
                try:
                    ram = int(sample["freeRamBytes"])
                    commit = int(sample["freeCommitBytes"])
                    if not sample["commitLimitBytes"]:
                        break
                except (ValueError, TypeError, KeyError):
                    break
                row["lastSeen"] = sample["utc"]
                for field, value in (("minFreeRamGiB", ram), ("minFreeCommitGiB", commit)):
                    row[field] = min(row[field] if row[field] is not None else float("inf"), round(value / 2**30, 3))
    return row


def contention():
    """Show current waits and recent changes of blocker at dashboard refresh."""
    now = datetime.now(timezone.utc)
    since = (now - timedelta(days=1)).timestamp()
    rows = []
    for path in (wb.DATA / "memory").glob("*.jsonl"):
        try:
            if path.stat().st_mtime < since:
                continue
            with path.open(encoding="utf-8-sig") as stream:
                first = json.loads(next(stream))
                if first["event"] != "waiting" or "resource" not in first:
                    continue
                events = [first] + [json.loads(line) for line in stream if line.endswith("\n")]
            for i, event in enumerate(events):
                if event["event"] != "waiting":
                    break
                started = datetime.fromisoformat(event["utc"])
                active = i + 1 == len(events)
                if active and launcher_outcome(event) == "interrupted":
                    break
                end = now if active else datetime.fromisoformat(events[i + 1]["utc"])
                owner = event.get("owner") or {}
                checkouts = event["checkouts"]
                mod = re.split(r"[\\/]", checkouts[0])[0] if checkouts else ""
                rows.append(dict(mod=mod, id=event["id"], job=event.get("job"), checkouts=checkouts,
                                 kind=event["kind"], reason=event["reason"], resource=event["resource"],
                                 owner=owner, active=active, started=event["utc"],
                                 seconds=round(max(0, (end - started).total_seconds()), 1)))
        except (KeyError, OSError, TypeError, ValueError, StopIteration, IndexError):
            continue
    rows.sort(key=lambda r: r["started"], reverse=True)
    return [r for r in rows if r["active"]] + [r for r in rows if not r["active"]][:30]


def memory_stats(days=7, runs=False):
    """Group launcher observations without adding overlapping system-wide readings together."""
    if not 1 <= days <= 3650:
        raise ValueError("Expected a window of 1 to 3650 days")
    end = datetime.now(timezone.utc)
    since = end - timedelta(days=days)
    groups = defaultdict(list)
    boundaries, unreadable = [], []
    for path in (wb.DATA / "memory").glob("*.jsonl"):
        try:
            row = _memory_run(path)
            last = datetime.fromisoformat(row["lastSeen"])
            if last < since:
                continue
            if row["admitted"]:
                start = max(since, datetime.fromisoformat(row["admitted"]))
                if start < last:
                    boundaries.extend([(start, 1), (last, -1)])
            groups[tuple(row[k] for k in ("policy", "kind", "packMode", "pack", "requestedGiB"))].append(row)
        except (ValueError, TypeError, IndexError, KeyError, OSError):
            unreadable.append(path.stem)
    live = peak = 0
    for _, delta in sorted(boundaries):
        live += delta
        peak = max(peak, live)
    items = []
    for (policy, kind, mode, pack, size), group in sorted(groups.items()):
        item = dict(policy=policy, kind=kind, packMode=mode, pack=pack, requestedGiB=size, checks=len(group),
                    outcomes=dict(Counter(r["outcome"] for r in group)),
                    startupWaitMs=sum(r["startupWaitMs"] or 0 for r in group),
                    memoryWaitMs=sum(r["memoryWaitMs"] or 0 for r in group),
                    resourceWaitMs=sum(r["resourceWaitMs"] or 0 for r in group))
        for field in ("minFreeRamGiB", "minFreeCommitGiB"):
            measured = [r for r in group if r[field] is not None]
            if measured:
                low = min(measured, key=lambda r: r[field])
                item[field] = low[field]
                item[field + "Trace"] = low["id"]
        if runs:
            item["runs"] = sorted(group, key=lambda r: r["lastSeen"])
        items.append(item)
    return dict(since=since.isoformat(), asOf=end.isoformat(), peakConcurrentChecks=peak,
                unreadable=sorted(unreadable), items=items)


def commit_trial(since, until, floor=8):
    """Shadow decisions using only pre-launch readings. Never simulate reclaimed memory."""
    start, end = map(datetime.fromisoformat, (since, until))
    if not start.tzinfo or not end.tzinfo or start >= end or not 1 <= floor <= 128:
        raise ValueError("Expected ordered timestamps with offsets and a floor of 1 to 128 GiB")
    groups, unknown, excluded = defaultdict(list), [], 0
    for path in sorted((wb.DATA / "memory").glob("*.jsonl")):
        try:
            with path.open(encoding="utf-8-sig") as stream:
                events = [json.loads(line) for line in stream if line.strip()]
            admission = next((e for e in events if e["event"] == "admitted"), None)
            if not admission or not start <= datetime.fromisoformat(admission["utc"]) < end:
                continue
            if (admission.get("policy") != "pack-only" or admission.get("packMode")
                    or admission["requestedGiB"] or admission["reservedGiB"]):
                excluded += 1
                continue
            free = admission["freeCommitGiB"]
            if type(free) not in (float, int) or not 0 <= free < float("inf"):
                raise ValueError("Invalid measurement")
            last = events[-1]
            groups[admission["kind"], free < floor].append(dict(
                trace=path.stem, freeCommitGiB=free, outcome=launcher_outcome(last),
                runMs=last.get("runMs"), sharedWaitMs=last.get("resourceWaitMs"),
                minimum=last.get("minFreeCommitGiB")))
        except (KeyError, OSError, ValueError, TypeError):
            unknown.append(path.stem)
    items = []
    for (kind, pause), rows in sorted(groups.items()):
        lows = [r["minimum"] for r in rows if r["minimum"] is not None]
        items.append(dict(kind=kind, wouldPause=pause, starts=len(rows),
                          outcomes=dict(Counter(r["outcome"] for r in rows)),
                          runMs=sum(r["runMs"] or 0 for r in rows),
                          sharedWaitMs=sum(r["sharedWaitMs"] or 0 for r in rows),
                          minFreeCommitGiB=min(lows, default=None),
                          traces=[r["trace"] for r in rows] if pause else []))
    return dict(since=since, until=until, observationOnly=True, floorGiB=floor, excluded=excluded,
                unavailable=unknown, starts=sum(i["starts"] for i in items),
                wouldPause=sum(i["starts"] for i in items if i["wouldPause"]), items=items)


def record_cost(mod, agent, reference, usd):
    if (mod not in METRIC_MODS or not re.fullmatch(r"[0-9]{1,7}(\.[0-9]{1,6})?", usd)
            or not all(re.fullmatch(r"[\w.-]{1,100}", value) for value in (agent, reference))):
        raise ValueError("Use a standalone mod, simple agent and receipt IDs, and nonnegative USD with up to six decimals")
    key = "cost-" + reference
    charge = dict(mod=mod, agent=agent, microUsd=int(Decimal(usd)*1_000_000))
    with wb.database() as con:
        con.execute("BEGIN IMMEDIATE")
        wb.append(con, "agent-cost", wb.now(), charge, key)
        saved = next(r for r in wb.rows(con, "agent-cost") if r["id"] == key)
        if any(saved[k] != v for k, v in charge.items()):
            raise ValueError("Receipt already recorded with different details")
        return saved


def minutes(start, end):
    return max(0, (datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds() / 60)


def observe_junit(key, started_ms):
    """Under the parity lock, keep failures and subsequent executions of those named tests only."""
    with wb.database(readonly=True) as con:
        run = next(r for r in wb.history(con) if r["id"] == key)
        if run["local"] or run["outcome"] != "OPEN":
            return
        prior = {(r["target"], r["test"]) for r in wb.rows(con, "junit")
                 if r["mod"] == run["mod"] and r["revision"] == run["revision"]}
    observed = {}
    for target in run["targets"]:
        folder = wb.ecosystem.build_path(Path(run["checkout"]), target) / "test-results/test"
        for path in folder.glob("TEST-*.xml"):
            if path.stat().st_mtime_ns < started_ms * 1_000_000:
                continue
            try:
                _, cases = wb.report_cases(path)
            except (ValueError, ET.ParseError):
                continue
            for case in cases:
                if case.find("skipped") is not None or not case.get("name") or not case.get("classname"):
                    continue
                name = case.get("classname") + "." + case.get("name")
                if case.find("error") is not None or case.find("failure") is not None:
                    observed[target, name] = "FAIL"
                elif (target, name) in prior:
                    observed.setdefault((target, name), "PASS")
    if observed:
        with wb.database() as con:
            for (target, name), result in observed.items():
                wb.append(con, "junit", wb.now(), dict(mod=run["mod"], revision=run["revision"],
                          run=key, target=target, test=name, outcome=result))


def deliveries(events, since):
    # Branch names can be reused. Repeated edits to a closed item are not new deliveries.
    opened = {}
    for row in reversed(events):
        branch = row["branch"]
        if row["stage"] == "done":
            start = opened.pop(branch, None)
            if start and row["stamp"] >= since:
                yield dict(branch=branch, start=start, done=row["stamp"],
                           minutes=round(minutes(start, row["stamp"]), 2))
        elif row["stage"] != "planned":
            opened.setdefault(branch, row["stamp"])


def integration_retries(mod, history, since):
    """Compare completed attempts with the same runner, revisions, target and provider pins."""
    groups = defaultdict(dict)
    for row in history:
        if row["stamp"] < since or row["status"] not in ("FAIL", "PASS"):
            continue
        if not row.get("log") or mod not in row["revisions"] or row.get("staleMod") or row.get("reason", "").startswith(
                ("Build inputs changed.", "Receipt changed during save:")):
            continue
        attempt = Path(row["log"]).parent.name
        # History is newest first. Never count an event replay as another run.
        groups[row["key"]].setdefault(attempt, row)
    for key, runs in groups.items():
        outcomes = {}
        attempts = []
        for attempt, row in reversed(runs.items()):
            outcomes[row["status"]] = attempt
            entry = dict(id=attempt, status=row["status"], stamp=row["stamp"])
            if row.get("failure"):
                entry["failure"] = row["failure"]
            for field in ("diagnostic", "retryOf"):
                if field in row:
                    entry[field] = row[field]
            attempts.append(entry)
        if len(outcomes) == 2:
            yield dict(kind="integration", revision=row["revisions"][mod], key=key,
                       check=row["target"] + " / " + row["suite"], outcomes=outcomes, attempts=attempts)


def archived_builds(jobs, mod, since=""):
    """Latest clean queue attempt per revision and target, newest first."""
    latest = {}
    for job in jobs:
        if job.get("kind") != "parity":
            continue
        spec = job["spec"]
        if (spec["mod"] != mod or spec.get("dirty")
                or job.get("completed", job["queued"]) < since):
            continue
        for target in spec["targets"]:
            latest.setdefault((spec["revision"], target), job)
    return latest


def verified_jar(job, target):
    import workbench_queue as queue
    if not job or job["state"] != "PASS":
        return None
    try:
        checksum = job["artifacts"][target]["sha512"]
        with queue.artifact_path(checksum).open("rb") as jar:
            if hashlib.file_digest(jar, "sha512").hexdigest() == checksum:
                return checksum
    except (OSError, KeyError, TypeError, ValueError):
        return None


def repeated_jars(mod, history, since):
    """Report matching archives and observed suite names. No gate consumes these leads."""
    builds = archived_builds(history["queue"], mod, since)
    suites = defaultdict(dict)
    for row in history["integration"]:
        rev = row.get("revisions", {}).get(mod)
        if row["stamp"] >= since and (rev, row["target"]) in builds:
            suites[rev, row["target"]].setdefault(row["suite"], row)
    previous, checked = {}, {}
    for (rev, target), job in reversed(builds.items()):
        sha = job.get("artifacts", {}).get(target, {}).get("sha512")
        if job["state"] != "PASS" or not sha:
            continue
        key = (target, sha)
        old = previous.get(key)
        previous[key] = rev
        if not old:
            continue
        if sha not in checked:
            checked[sha] = verified_jar(job, target)
        if not checked[sha]:
            continue
        before, after = suites[old, target], suites[rev, target]
        repeated = [dict(suite=name, receipts=[before[name]["id"], after[name]["id"]])
                    for name in sorted(before.keys() & after.keys())
                    if before[name]["status"] == after[name]["status"] == "PASS"]
        yield dict(before=old, after=rev, target=target, sha512=sha, advisoryOnly=True,
                   jobs=[builds[old, target]["id"], job["id"]], repeatedSuites=repeated)


def summarize(mod, history, since):
    def rows(kind):
        return [r for r in history[kind] if r["mod"] == mod and r["stamp"] >= since]

    builds = [r for r in rows("parity") if r["completed"]]
    elapsed, repeats, previous = 0, [], {}
    outcomes = defaultdict(dict)
    for run in reversed(builds):
        duration = minutes(run["stamp"], run["completed"])
        elapsed += duration
        if run["local"]:
            continue
        key = (run["revision"], run["scope"], tuple(sorted(run["targets"])))
        if run["outcome"] == "PASS":
            if key in previous:
                repeats.append(dict(id=run["id"], previous=previous[key], minutes=round(duration, 2)))
            previous[key] = run["id"]
        else:
            previous.pop(key, None)
        outcomes[("parity", *key)][run["outcome"]] = run["id"]

    clean = {r["id"] for r in builds if not r["local"] and r["outcome"] in ("PASS", "FAIL")}
    for r in rows("junit"):
        if r["run"] in clean:
            outcomes[("JUnit", r["revision"], r["target"] + " / " + r["test"])].setdefault(r["outcome"], r["run"])
    # A mixed outcome is a lead for investigation, not a diagnosis.
    for kind in ("exploration", "sequence-case", "multiplayer", "restart"):
        for r in rows(kind):
            if r.get("dirty") or r.get("historical") or r.get("control"):
                continue
            identity = (kind, r["revision"], r["scenario"], r.get("target"), r.get("case"),
                        r.get("archiveSha512"), r.get("ticks"), r.get("players"),
                        tuple(r.get("actions", [])), tuple(sorted(r.get("sourceSha256", {}).items())))
            outcomes[identity].setdefault(r["outcome"], r["id"])
    mixed = [dict(kind=k[0], revision=k[1], check=k[2], outcomes=result)
             for k, result in outcomes.items() if "UNSTABLE" in result or
             ("PASS" in result and set(result) - {"PASS", "INTERRUPTED", "SUPERSEDED", "OPEN"})]
    mixed.extend(integration_retries(mod, history["integration"], since))
    latest = {}
    for event in history["watch"]:
        if event["mod"] == mod:
            latest.setdefault(event["attempt"], event)
    watched = [w for w in latest.values() if w.get("verified") and w["stamp"] >= since]
    saved = [w["attempt"] for w in watched if w.get("inherited") or w.get("reuse")]
    handoffs = [r["id"] for r in rows("handoff") if r["step"] == "submit" and r.get("parityId")]
    delivered = list(deliveries([r for r in history["feature"] if r["mod"] == mod], since))
    costs = defaultdict(int)
    for r in rows("agent-cost"):
        costs[r["agent"]] += r["microUsd"]
    return dict(mod=mod, builds=len(builds), buildMinutes=round(elapsed, 2),
                repeatPasses=len(repeats), repeatMinutes=round(sum(r["minutes"] for r in repeats), 2),
                jarMatches=list(repeated_jars(mod, history, since)),
                repeats=repeats, verifiedWatches=len(watched), reusedWatches=saved, reusedHandoffs=handoffs,
                possibleFlakes=mixed, deliveries=delivered,
                medianLeadMinutes=median(r["minutes"] for r in delivered) if delivered else None,
                costUsd=sum(costs.values())/1_000_000 if costs else None,
                agentUsd={agent: value/1_000_000 for agent, value in costs.items()})


def report(mod=None, days=30):
    if (mod is not None and mod not in METRIC_MODS) or type(days) is not int or not 1 <= days <= 3650:
        raise ValueError("Expected a registered mod and a window of 1 to 3650 days")
    end = datetime.now(timezone.utc)
    since = (end - timedelta(days=days)).isoformat()
    history = defaultdict(list)
    if wb.DB.exists():
        with wb.database(readonly=True) as con:
            con.execute("BEGIN")
            history["parity"] = list(wb.history(con))
            history["queue"] = list(wb.queue_rows(con))
            for kind in ("feature", "handoff", "watch", "junit", "exploration", "sequence-case",
                         "restart", "multiplayer", "agent-cost", "integration"):
                history[kind] = list(wb.rows(con, kind))
    return dict(days=days, since=since, asOf=end.isoformat(),
                items=[summarize(m, history, since) for m in ([mod] if mod else sorted(METRIC_MODS))])


if __name__ == "__main__":
    observe_junit(sys.argv[1], int(sys.argv[2]))
