"""Read local Workbench receipts. Only record-cost writes an event."""
from collections import defaultdict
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
    cost = sub.add_parser("record-cost", help="Record one measured agent charge from a billing receipt")
    cost.add_argument("--mod", choices=sorted(SCENARIOS), required=True)
    for field in ("agent", "reference", "usd"):
        cost.add_argument("--" + field, required=True)
    extra.update({"metrics": report, "record-cost": record_cost})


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
                         "restart", "multiplayer", "agent-cost"):
                history[kind] = list(wb.rows(con, kind))
    return dict(days=days, since=since, asOf=end.isoformat(),
                items=[summarize(m, history, since) for m in ([mod] if mod else sorted(SCENARIOS))])


if __name__ == "__main__":
    observe_junit(sys.argv[1], int(sys.argv[2]))
