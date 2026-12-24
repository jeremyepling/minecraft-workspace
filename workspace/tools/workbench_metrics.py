"""Read local Workbench receipts. Only record-cost writes an event."""
from collections import Counter, defaultdict
import csv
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


def register(sub, extra):
    cli = sub.add_parser("metrics", help="Show factory efficiency from local receipts")
    cli.add_argument("--mod", choices=sorted(SCENARIOS))
    cli.add_argument("--days", type=int, default=30)
    memory = sub.add_parser("memory-stats", help="Summarize local check memory, waits and outcomes")
    memory.add_argument("--days", type=int, default=7)
    memory.add_argument("--runs", action="store_true", help="Include individual traces and checkout names")
    extra["memory-stats"] = memory_stats
    cost = sub.add_parser("record-cost", help="Record one measured agent charge from a billing receipt")
    cost.add_argument("--mod", choices=sorted(SCENARIOS), required=True)
    for field in ("agent", "reference", "usd"):
        cost.add_argument("--" + field, required=True)
    extra.update({"metrics": report, "record-cost": record_cost})


def _memory_run(path):
    events = []
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            break  # A launcher may still be writing its last record.
    last = events[-1]
    start = next((e["utc"] for e in events if e["event"] == "admitted"), None)
    outcome = last["event"] if last["event"] in ("returned", "error", "timeout") else "open"
    row = dict(id=path.stem, kind=last["kind"], packMode=last.get("packMode") or "",
               pack=last.get("pack") or "", requestedGiB=last["requestedGiB"],
               policy=last.get("policy", "with-margins" if "keepCommitGiB" in last else "pack-only"),
               checkouts=last["checkouts"], outcome=outcome, admitted=start, lastSeen=last["utc"],
               memoryWaitMs=last.get("memoryWaitMs"), resourceWaitMs=last.get("resourceWaitMs"),
               runMs=last.get("runMs"), minFreeRamGiB=last.get("minFreeRamGiB"),
               minFreeCommitGiB=last.get("minFreeCommitGiB"))
    # Completed traces already contain the minima. Recover unfinished runs from durable samples.
    samples = path.with_suffix(".csv")
    if outcome == "open" and start and samples.exists():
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


def record_cost(mod, agent, reference, usd):
    if (mod not in SCENARIOS or not re.fullmatch(r"[0-9]{1,7}(\.[0-9]{1,6})?", usd)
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
        folder = Path(run["checkout"]) / "versions" / target / "build/test-results/test"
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
            attempts.append(entry)
        if len(outcomes) == 2:
            yield dict(kind="integration", revision=row["revisions"][mod], key=key,
                       check=row["target"] + " / " + row["suite"], outcomes=outcomes, attempts=attempts)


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
             ("PASS" in result and set(result) - {"PASS", "INTERRUPTED", "OPEN"})]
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
                repeats=repeats, verifiedWatches=len(watched), reusedWatches=saved, reusedHandoffs=handoffs,
                possibleFlakes=mixed, deliveries=delivered,
                medianLeadMinutes=median(r["minutes"] for r in delivered) if delivered else None,
                costUsd=sum(costs.values())/1_000_000 if costs else None,
                agentUsd={agent: value/1_000_000 for agent, value in costs.items()})


def report(mod=None, days=30):
    if (mod is not None and mod not in SCENARIOS) or type(days) is not int or not 1 <= days <= 3650:
        raise ValueError("Expected a standalone mod and a window of 1 to 3650 days")
    end = datetime.now(timezone.utc)
    since = (end - timedelta(days=days)).isoformat()
    history = defaultdict(list)
    if wb.DB.exists():
        with wb.database(readonly=True) as con:
            con.execute("BEGIN")
            history["parity"] = list(wb.history(con))
            for kind in ("feature", "handoff", "watch", "junit", "exploration", "sequence-case",
                         "restart", "multiplayer", "agent-cost", "integration"):
                history[kind] = list(wb.rows(con, kind))
    return dict(days=days, since=since, asOf=end.isoformat(),
                items=[summarize(m, history, since) for m in ([mod] if mod else sorted(SCENARIOS))])


if __name__ == "__main__":
    observe_junit(sys.argv[1], int(sys.argv[2]))
