"""Default dependency scheduling using existing queue workers and integration leases."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import math
from statistics import median
from pathlib import Path

import workbench as wb
import workbench_analysis as analysis
import workbench_changes as changes
import workbench_integrations as checks
import workbench_java as java
import workbench_queue as queue
from workbench_evidence import lookup


MODS = frozenset(analysis.RULES)
FAST = wb.ecosystem.ITERATION_TARGET


def identity(inputs):
    return hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()


def pins(spec):
    # The source commit includes build scripts, mappings, resources, tests and providers.
    tools = ("Invoke-MinecraftParity.ps1", "Invoke-MinecraftCheck.ps1", "Invoke-WorkbenchJob.ps1",
             "tools/WorkbenchMemory.ps1", "tools/workbench_java.py", "tools/workbench_queue.py",
             "tools/workbench_pilot.py", "tools/ecosystem.py", "worlds/field-day.json", "ecosystem.json")
    if spec["kind"] == "project":
        import workbench_projects as projects
        files = ("Invoke-WorkbenchJob.ps1", "tools/workbench_queue.py", "tools/workbench_projects.py",
                 "tools/workbench_pilot.py", "ecosystem.json")
        if spec["mod"] in projects.GRADLE:
            files += ("Invoke-MinecraftCheck.ps1", "tools/WorkbenchMemory.ps1", "tools/workbench_java.py")
        return dict(build=spec, runtime=projects.runtime(spec),
                    files={file: checks.source_digest(wb.HOME / file) for file in files})
    if spec["mod"] == "brine":
        import subprocess
        runtime = java.resolve(spec["targets"])
        return dict(build=spec, java=runtime["targets"], jdks={str(v): checks.digest(Path(home) / "release")
                    for v, home in runtime["homes"].items()},
                    node=subprocess.check_output(["node", "--version"], text=True).strip(),
                    files={file: checks.source_digest(wb.HOME / file) for file in tools if file != "worlds/field-day.json"})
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


def assessment(spec):
    if spec["mod"] == "brine" or spec["kind"] == "project" or spec["branch"] == "main":
        return dict(revision=spec["revision"], base=spec["revision"], items=[], passed=True)
    return changes.change(spec["mod"], spec["branch"], offline=spec["offline"])


def merge_receipt(con, spec):
    if spec["scope"] != "Full" or not spec["branch"].startswith("feature/") or spec["mod"] == "brine":
        return queue.reusable_parity(con, spec)
    from workbench_policy import equivalent
    return queue.reusable_parity(con, spec, equivalent=equivalent(spec))


def receipt_for(con, spec, pilot):
    if spec["kind"] != "project":
        return merge_receipt(con, spec)
    # Never treat a project check as a parity receipt, even on the same revision.
    latest = next((j for j in wb.queue_rows(con) if j["spec"] == spec and j["state"] != "CANCELLED"), None)
    if (latest and latest["id"] == pilot["full"] and latest["state"] == "PASS"
            and latest.get("buildPin") == pilot["buildPin"] and latest.get("projectChecks") == spec["targets"]):
        return dict(id=latest["id"], queueId=latest["id"])


def graph(spec, plan):
    mod, branch = spec["mod"], spec["branch"]
    project = spec["kind"] == "project"
    if (spec["dirty"] or spec["scope"] != "Full" or
            (not project and (mod not in MODS or FAST not in spec["targets"] or
                              (branch != "main" and not branch.startswith("feature/"))))):
        raise ValueError("Parallel runs require a clean Full submission on main or a feature branch for parity")
    review = assessment(spec)
    if review["revision"] != spec["revision"] or plan["targets"] != spec["targets"]:
        raise queue.Superseded("Submission changed during planning")
    build = pins(spec)
    inputs = dict(build, integrations=integration_inputs(review), scenarios=plan["checks"])
    queue.assert_pinned(spec)
    return dict(inputs=inputs, digest=identity(inputs), buildPin=identity(build),
                firstPin=None if project else identity(pins(dict(spec, targets=[FAST], scope="Iterate"))))


def reusable(con, graph, receipt):
    """Pre-pilot attempts have no evidence for the toolchain and recipe identity."""
    if not receipt or not receipt.get("queueId"):
        return False
    previous = queue.lookup(con, receipt["queueId"])
    if previous.get("buildPin") == graph["buildPin"]:
        return True
    # Compare every runner, pin, JDK, checkout and target except the proven
    # documentation-only revision. Release and materialization stay exact.
    inputs = graph["inputs"]
    build = inputs["build"]
    old = previous["spec"]
    if old["revision"] == build["revision"] or dict(old, revision=build["revision"]) != build:
        return False
    from workbench_policy import equivalent
    fields = {k: v for k, v in inputs.items() if k not in ("integrations", "scenarios")}
    return (equivalent(build)(old["revision"])
            and previous.get("buildPin") == identity(dict(fields, build=old)))


def intact(job, target):
    from playtest.sync_jar import digest
    try:
        checksum = job["artifacts"][target]["sha512"]
        return job["state"] == "PASS" and digest(queue.artifact_path(checksum)) == checksum
    except (KeyError, OSError, ValueError):
        return False


def early_build(key):
    """Dispatch only the pinned Iterate dependency. Leave Full and integrations queued."""
    row = current(key)
    pilot = row["pilot"]
    spec = pilot["inputs"]["build"]
    first = pilot["first"]
    if not first or spec["mod"] == "brine" or not spec["branch"].startswith("feature/"):
        raise ValueError("Expected a standalone feature submission with an Iterate job")
    if queue.run(selected=[first]).get(first) != "PASS":
        raise ValueError("Fast build failed. Inspect its log before resubmission.")
    current(key)
    with wb.database(True) as con:
        job = queue.lookup(con, first)
        if (job["spec"] != dict(spec, scope="Iterate", targets=[FAST])
                or job.get("buildPin") != pilot["firstPin"] or not intact(job, FAST)):
            raise ValueError("Fast build inputs or archived jar changed")
    return first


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
    if spec["kind"] == "project":
        return dict(graph, first=None, full=queue.insert(con, spec, build_pin=graph["buildPin"]))
    quick = dict(spec, targets=[FAST], scope="Iterate")
    existing = same(quick, graph["firstPin"])
    if not existing and not fresh:
        # Reuse an exact Iterate result only with a live parity receipt and intact archive.
        latest = queue.reusable_parity(con, quick)
        if latest and latest.get("queueId"):
            candidate = queue.lookup(con, latest["queueId"])
            if candidate["spec"] == quick and candidate.get("buildPin") == graph["firstPin"]:
                if intact(candidate, FAST):
                    existing = candidate
    if existing:
        first = existing["id"]
    else:
        first = queue.insert(con, quick, build_pin=graph["firstPin"])
    return dict(graph, first=first, full=queue.insert(con, spec, after=first, build_pin=graph["buildPin"]))


def progress(con, row, review):
    """Re-evaluate the live inputs and latest receipts before accepting pilot evidence."""
    pilot = row["pilot"]
    spec = pilot["inputs"]["build"]
    try:
        if review is None:
            queue.assert_pinned(spec)
            review = assessment(spec)
        if (review["revision"] != row["revision"] or
                pilot["digest"] != identity(dict(pins(spec), integrations=integration_inputs(review),
                                                  scenarios=row["plan"]["checks"]))):
            return dict(status="STALE", next="resubmit changed inputs")
        receipt = receipt_for(con, spec, pilot)
        if not receipt or (pilot["full"] and receipt.get("queueId") != pilot["full"]) or (
                row["parityId"] and row["parityId"] != receipt["id"]):
            return dict(status="PENDING", next="check latest project run" if spec["kind"] == "project" else "check latest parity attempt")
        if not review["passed"]:
            return dict(status="PENDING", next="review affected integrations")
        completed = next((r for r in wb.rows(con, "pilot") if r["submission"] == row["id"]), None)
        if completed and completed["digest"] == pilot["digest"] and completed["passed"]:
            return dict(status="PASS", receipt=completed["id"])
        return dict(status="PENDING", next="queue parallel " + row["id"] + " --run")
    except checks.ERRORS as exc:
        return dict(status="BLOCKED", next=str(exc))


def current(key):
    with wb.database(True) as con:
        row = lookup(con, "handoff", key)
        if row["step"] != "submit" or ("pilot" not in row and "prose" not in row["plan"]):
            raise ValueError("Expected a pilot submission ID")
        latest = next(r for r in wb.rows(con, "handoff") if r["workflow"] == row["workflow"]
                      and r["step"] in ("submit", "close", "landed"))
        if latest["id"] != key:
            raise queue.Superseded("Submission is closed, merged or superseded")
    if "prose" in row["plan"]:
        import workbench_flow as flow
        state = flow.show(row["workflow"])
        if state.get("submission") != key or state["status"] not in ("HANDOFF", "ITERATED"):
            raise queue.Superseded("Prose handoff is no longer current")
        return row
    pilot = row["pilot"]
    spec = pilot["inputs"]["build"]
    if pilot["digest"] != graph(spec, row["plan"])["digest"]:
        raise queue.Superseded("Pilot input drift. Resubmit this feature.")
    return row


def outstanding(con):
    """Only the latest open, unattempted submission can be finished by a general drain."""
    seen = set()
    attempted = {r["submission"] for r in wb.rows(con, "pilot")}
    for row in wb.rows(con, "handoff"):
        if row["step"] not in ("submit", "landed", "close") or row["workflow"] in seen:
            continue
        seen.add(row["workflow"])
        if row["step"] != "submit" or "pilot" not in row or row["id"] in attempted:
            continue
        if row["queueId"] and queue.lookup(con, row["queueId"])["state"] != "PASS":
            continue
        yield row["id"]


def finish_pending():
    # The regular dispatcher has already honored writer order. Never dispatch new jobs here.
    with wb.database(True) as con:
        keys = list(outstanding(con))
    with ThreadPoolExecutor() as pool:
        return list(pool.map(lambda key: execute(key, drained=True), keys))


def execute(key, drained=False):
    result = dict(submission=key, passed=False)
    try:
        row = current(key)
        if "prose" in row["plan"]:
            return dict(result, passed=True, build="SKIPPED", prose=row["plan"]["prose"])
        pilot = row["pilot"]
        spec = pilot["inputs"]["build"]
        result.update(digest=pilot["digest"], revision=row["revision"], mod=row["mod"])
        jobs = [p for p in (pilot["first"], pilot["full"]) if p]
        if jobs and not drained:
            result["jobs"] = queue.run(selected=jobs)
            if any(state != "PASS" for state in result["jobs"].values()):
                raise ValueError("A build dependency failed or was interrupted. Review its log before resubmission.")
        # Joined builds can have several coordinators. Hold no DB transaction while waiting.
        with queue.turn(wb.DATA / ("pilot-" + pilot["digest"] + ".lock"), timeout=3600):
            current(key)
            with wb.database(True) as con:
                if drained:
                    prior = next((r for r in wb.rows(con, "pilot") if r["submission"] == key), None)
                    if prior:
                        return prior
                receipt = receipt_for(con, spec, pilot)
                if not receipt or (pilot["full"] and receipt.get("queueId") != pilot["full"]) or (
                        row["parityId"] and row["parityId"] != receipt["id"]):
                    raise ValueError("Latest Full receipt changed or missing")
            if spec["kind"] == "project":
                result.update(projectJob=receipt["id"], checks=spec["targets"], passed=True)
                with wb.database() as writer:
                    wb.append(writer, "pilot", wb.now(), result)
                return result
            result["parityId"] = receipt["id"]
            mod, branch = spec["mod"], spec["branch"]
            before = assessment(spec)
            if any(r["status"] not in ("PASS", "PENDING", "UNAVAILABLE") for r in before["items"]):
                raise ValueError("Inspect affected integration failures or active attempts before an explicit retry.")
            result["integrationStarted"] = wb.now()
            if not before["passed"]:
                changes.change(mod, branch, run=True, offline=spec["offline"])
            current(key)
            after = assessment(spec)
            with wb.database(True) as con:
                latest = merge_receipt(con, spec)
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
                       if r["step"] == "submit" and "prose" not in r["plan"] and r["mod"] in MODS and r["plan"]["scope"] == "Full"][:count]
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
        mod, branch = args.preview
        spec = queue.request(mod, branch, "Full", False)
        if not spec["dirty"] and branch.startswith("feature/"):
            import workbench_flow as flow
            prose = flow.prose_plan(spec, spec["revision"])
            if prose:
                return dict(prose=prose, targets=[], checks=[])
        if spec["kind"] == "project":
            import workbench_projects as projects
            return graph(spec, projects.plan(spec))
        return graph(spec, analysis.regress(mod, branch, None, "Full"))
    if args.history is not None or args.audit_failures:
        if args.submissions:
            raise ValueError("Do not combine historical audits with submission IDs")
        return checks.audit_failures() if args.audit_failures else history(args.history)
    keys = list(dict.fromkeys(args.submissions))
    if not keys:
        raise ValueError("Supply one or more current pilot submission IDs")
    if not args.run:
        return dict(items=[dict(submission=r["id"], **r.get("pilot", r["plan"])) for r in map(current, keys)])
    with ThreadPoolExecutor() as pool:
        items = list(pool.map(execute, keys))
    return dict(passed=all(r["passed"] for r in items), items=items)
