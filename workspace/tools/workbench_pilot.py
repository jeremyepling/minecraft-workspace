"""Opt-in dependency scheduling using existing queue workers and integration leases."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import math
from statistics import median
from pathlib import Path

import workbench as wb
import workbench_changes as changes
import workbench_integrations as checks
import workbench_java as java
import workbench_queue as queue
from workbench_evidence import lookup


MODS = ("builders-workshop", "frenchies")
FAST = "26.3-fabric"


def identity(inputs):
    return hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()


def pins(spec):
    # The source commit includes build scripts, mappings, resources, tests and providers.
    tools = ("Invoke-MinecraftParity.ps1", "Invoke-MinecraftCheck.ps1", "Invoke-WorkbenchJob.ps1",
             "tools/WorkbenchMemory.ps1", "tools/workbench_java.py", "tools/workbench_queue.py",
             "tools/workbench_pilot.py", "tools/ecosystem.py", "worlds/field-day.json", "ecosystem.json")
    project = wb.catalog()[0][spec["mod"]]
    toolkit = wb.ecosystem.properties(Path(spec["checkout"]) / project["toolkitProperties"])
    runtime = java.resolve(spec["targets"])
    return dict(build=spec, toolkit={k: toolkit[k] for k in ("revision", "modules")},
                java=runtime["targets"], jdks={str(v): checks.digest(Path(home) / "release")
                                              for v, home in runtime["homes"].items()},
                files={file: checks.source_digest(wb.HOME / file) for file in tools})


def integration_inputs(assessment):
    rows = []
    for row in assessment["items"]:
        if not row.get("key") and row["status"] != "UNAVAILABLE":
            raise ValueError(f"Missing integration plan for {row['suite']} {row['target']}")
        rows.append({k: row[k] for k in ("suite", "target", "key", "pins", "required", "standaloneTests",
                                         "revisions", "runnerInputs") if k in row})
    return dict(base=assessment["base"], checks=rows)


def graph(spec, plan):
    mod, branch = spec["mod"], spec["branch"]
    if (mod not in MODS or not branch.startswith("feature/") or spec["dirty"] or
            spec["scope"] != "Full" or FAST not in spec["targets"]):
        raise ValueError("Pilot requires a clean Full feature of Block & Brush or Frenchies")
    assessment = changes.change(mod, branch, offline=spec["offline"])
    if assessment["revision"] != spec["revision"] or plan["targets"] != spec["targets"]:
        raise queue.Superseded("Submission changed during planning")
    build = pins(spec)
    inputs = dict(build, integrations=integration_inputs(assessment), scenarios=plan["checks"])
    queue.assert_pinned(spec)
    return dict(inputs=inputs, digest=identity(inputs), buildPin=identity(build),
                firstPin=identity(pins(dict(spec, targets=[FAST], scope="Iterate"))))


def reusable(con, graph, receipt):
    """Pre-pilot attempts have no evidence for the toolchain and recipe identity."""
    if not receipt or not receipt.get("queueId"):
        return False
    previous = queue.lookup(con, receipt["queueId"])
    return previous.get("buildPin") == graph["buildPin"]


def enqueue(con, spec, graph, parity, fresh):
    """Run inside the submission's IMMEDIATE transaction. Never add a fast job behind a Full job."""
    if parity:
        return dict(graph, first=None, full=None, reuse=parity)
    pending = [j for j in wb.queue_rows(con) if j["state"] in queue.PENDING]

    def same(request, pin):
        existing = next((j for j in pending if j["spec"] == request), None)
        if existing and existing.get("buildPin") != pin:
            raise ValueError("Another build has different or unrecorded runner inputs. Wait for completion.")
        return existing

    existing = same(spec, graph["buildPin"])
    if existing:
        if fresh:
            raise ValueError("Matching Full work already in progress. Join it or wait before --fresh.")
        return dict(graph, first=existing.get("after"), full=existing["id"])
    quick = dict(spec, targets=[FAST], scope="Iterate")
    existing = same(quick, graph["firstPin"])
    if existing:
        first = existing["id"]
    else:
        first = queue.insert(con, quick, build_pin=graph["firstPin"])
    return dict(graph, first=first, full=queue.insert(con, spec, after=first, build_pin=graph["buildPin"]))


def progress(con, row, assessment):
    """Re-evaluate the live inputs and latest receipts before accepting pilot evidence."""
    pilot = row["pilot"]
    spec = pilot["inputs"]["build"]
    try:
        if (assessment["revision"] != row["revision"] or
                pilot["digest"] != identity(dict(pins(spec), integrations=integration_inputs(assessment),
                                                  scenarios=row["plan"]["checks"]))):
            return dict(status="STALE", next="resubmit changed inputs")
        receipt = queue.reusable_parity(con, spec)
        if not receipt or (pilot["full"] and receipt.get("queueId") != pilot["full"]) or (
                row["parityId"] and row["parityId"] != receipt["id"]):
            return dict(status="PENDING", next="check latest parity attempt")
        if not assessment["passed"]:
            return dict(status="PENDING", next="review affected integrations")
        completed = next((r for r in wb.rows(con, "pilot") if r["submission"] == row["id"]), None)
        if completed and completed["digest"] == pilot["digest"] and completed["passed"]:
            return dict(status="PASS", receipt=completed["id"])
        return dict(status="PENDING", next="queue pilot " + row["id"] + " --run")
    except checks.ERRORS as exc:
        return dict(status="BLOCKED", next=str(exc))


def current(key):
    with wb.database(True) as con:
        row = lookup(con, "handoff", key)
        if row["step"] != "submit" or "pilot" not in row:
            raise ValueError("Expected a pilot submission ID")
        latest = next(r for r in wb.rows(con, "handoff") if r["workflow"] == row["workflow"]
                      and r["step"] in ("submit", "close", "landed"))
        if latest["id"] != key:
            raise queue.Superseded("Submission is closed, merged or superseded")
    pilot = row["pilot"]
    spec = pilot["inputs"]["build"]
    if pilot["digest"] != graph(spec, row["plan"])["digest"]:
        raise queue.Superseded("Pilot input drift. Resubmit this feature.")
    return row


def execute(key):
    result = dict(submission=key, passed=False)
    try:
        row = current(key)
        pilot = row["pilot"]
        spec = pilot["inputs"]["build"]
        result.update(digest=pilot["digest"], revision=row["revision"], mod=row["mod"])
        jobs = [p for p in (pilot["first"], pilot["full"]) if p]
        if jobs:
            result["jobs"] = queue.run(selected=jobs)
            if any(state != "PASS" for state in result["jobs"].values()):
                raise ValueError("A build dependency failed or was interrupted. Review its log before resubmission.")
        # Joined builds can have several coordinators. Hold no DB transaction while waiting.
        with queue.turn(wb.DATA / ("pilot-" + pilot["digest"] + ".lock"), timeout=3600):
            current(key)
            with wb.database(True) as con:
                receipt = queue.reusable_parity(con, spec)
                if not receipt or (pilot["full"] and receipt.get("queueId") != pilot["full"]) or (
                        row["parityId"] and row["parityId"] != receipt["id"]):
                    raise ValueError("Latest Full receipt changed or missing")
                result["parityId"] = receipt["id"]
            mod, branch = spec["mod"], spec["branch"]
            before = changes.change(mod, branch, offline=spec["offline"])
            if any(r["status"] not in ("PASS", "PENDING", "UNAVAILABLE") for r in before["items"]):
                raise ValueError("Inspect affected integration failures or active attempts before an explicit retry.")
            result["integrationStarted"] = wb.now()
            if not before["passed"]:
                changes.change(mod, branch, run=True, offline=spec["offline"])
            current(key)
            after = changes.change(mod, branch, offline=spec["offline"])
            with wb.database(True) as con:
                latest = queue.reusable_parity(con, spec)
                if not latest or latest["id"] != result["parityId"]:
                    raise ValueError("Full receipt changed during integration checks")
            result.update(passed=after["passed"] and after["revision"] == spec["revision"] and
                          integration_inputs(after) == pilot["inputs"]["integrations"],
                          integrations=[{k:r[k] for k in ("suite","target","status","id") if k in r}
                                        for r in after["items"]])
    except checks.ERRORS as exc:
        result["reason"] = str(exc)
    if result.get("digest"):
        with wb.database() as con:
            wb.append(con, "pilot", wb.now(), result)
    return result


def history(count):
    if not 1 <= count <= 1000:
        raise ValueError("Select 1 to 1000 historical submissions")
    with wb.database(True) as con:
        parity = list(wb.history(con))
        jobs = {r["id"]:r for r in wb.queue_rows(con)}
        handoffs = list(wb.rows(con, "handoff"))
        submissions = [r for r in handoffs
                       if r["step"] == "submit" and r["mod"] in MODS and r["plan"]["scope"] == "Full"][:count]
    comparisons = []
    for row in submissions:
        expected = set(row["plan"]["targets"])
        run = next((r for r in parity if (r["id"] == row["parityId"] or
                    (row["queueId"] and r.get("queueId") == row["queueId"])) and r["mod"] == row["mod"]
                    and r["revision"] == row["revision"] and r["scope"] == "Full"), None)
        actual = set(run["targets"]) if run else set()
        counts = run.get("counts", {}) if run and run["outcome"] == "PASS" and not run["local"] else {}
        positive = {k for k,v in counts.items() if type(v) is int and v > 0}
        job = jobs.get(row["queueId"], {})
        first = jobs.get(row.get("pilot", {}).get("first"), job)
        timing = {k:job[k] for k in ("queueSeconds", "lockSeconds", "elapsedSeconds") if k in job}
        if first.get("completed") and first["state"] in ("PASS", "FAIL"):
            timing["firstBuildResult"] = queue.seconds(row["stamp"], first["completed"])
        landed = next((r for r in handoffs if r["step"] == "landed" and r["submission"] == row["id"]), None)
        if landed:
            timing["landed"] = queue.seconds(row["stamp"], landed["stamp"])
        comparisons.append(dict(submission=row["id"], mod=row["mod"], revision=row["revision"],
                                timing=timing, pilot="pilot" in row,
                                outcome=run["outcome"] if run else job.get("state", "MISSING"),
                                planned=sorted(expected),
                                missing=sorted(expected - actual), extra=sorted(actual - expected),
                                unverified=sorted(expected - positive)))
    times = {}
    for pilot in (False, True):
        group = times["pilot" if pilot else "standard"] = {}
        for field in ("firstBuildResult", "landed"):
            values = sorted(r["timing"][field] for r in comparisons if r["pilot"] == pilot and field in r["timing"])
            if values:
                group[field] = dict(samples=len(values), medianSeconds=median(values),
                                    p95Seconds=values[math.ceil(.95 * len(values)) - 1])
    return dict(scope="Recorded Full parity targets only. Historical integration plans are not reconstructed.",
                timing=times,
                compared=len(comparisons), exact=sum(not (r["missing"] or r["extra"]) for r in comparisons),
                verified=sum(not r["unverified"] for r in comparisons), items=comparisons)


def command(args):
    if args.preview:
        if args.submissions:
            raise ValueError("Preview needs a mod and branch only")
        import workbench_analysis as analysis
        mod, branch = args.preview
        spec = queue.build_spec(mod, branch, "Full", False)
        return graph(spec, analysis.regress(mod, branch, None, "Full"))
    if args.history is not None or args.audit_failures:
        if args.submissions:
            raise ValueError("Do not combine historical audits with submission IDs")
        return checks.audit_failures() if args.audit_failures else history(args.history)
    keys = list(dict.fromkeys(args.submissions))
    if not keys:
        raise ValueError("Supply one or more current pilot submission IDs")
    if not args.run:
        return dict(items=[dict(submission=k, **current(k)["pilot"]) for k in keys])
    with ThreadPoolExecutor() as pool:
        items = list(pool.map(execute, keys))
    return dict(passed=all(r["passed"] for r in items), items=items)
