"""Incremental local coverage. Preview by default. No publication or profile updates."""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import sys

import workbench as wb
import workbench_integrations as checks
import workbench_pilot as pilot
import workbench_policy as policy
import workbench_queue as queue
import workbench_watch as watch


def watch_inputs(spec, corpus):
    files = ["tools/workbench_watch.py", "tools/workbench_nightly.py", "tools/workbench_explore.py",
             "tools/workbench_cases.py"]
    if spec["mod"] == "frenchies":
        files.append("Invoke-WorkbenchEndurance.ps1")
    else:
        files.extend(["Invoke-WorkbenchMultiplayer.ps1", "Invoke-WorkbenchPersistence.ps1",
                      "tools/workbench_multiplayer.py", "tools/workbench_persistence.py",
                      "tools/playtest/persistence_cases.py", "tools/playtest/field_day.py",
                      "tools/playtest/world_recipe.py", "tools/playtest/practice.py"])
    from workbench_cases import ADAPTERS
    adapter = ADAPTERS.get(spec["mod"])
    if adapter:
        files.extend(["tools/sequences/" + Path(adapter.__file__).name,
                      "tools/sequences/" + adapter.MAIN.split(".")[-1] + ".java"])
    field_day = wb.HOME / "manual-playtests/frenchies-field-day"
    if spec["mod"] == "frenchies":
        assets = [field_day / "Base-1.21.1.zip"]
    else:
        files.append("tools/playtest/two_player.py")
        server = field_day / "fabric"
        assets = [server / "server.jar", server / "fabric-server-launch.jar", server / "eula.txt",
                  *sorted((server / "mods").glob("*.jar")), *sorted((server / "libraries").rglob("*.jar"))]
    runtime = {str(p.relative_to(field_day)): checks.digest(p) for p in assets}
    inputs = pilot.pins(spec)
    # The comparison below checks both Git trees, separately from runner inputs.
    inputs["build"] = dict(spec, revision=None)
    return pilot.identity(dict(inputs, corpus=corpus, python=sys.version, runtime=runtime,
                               fixtures={f: checks.source_digest(Path(__file__).resolve().parents[1] / f) for f in files}))


def previous_attempt(spec, pin, last, suite):
    equivalent = policy.equivalent(spec)
    if not equivalent(last["revision"]):
        return None
    if not last.get("verified"):
        return dict(last, status="BLOCKED", gaps=[*last["gaps"], "Inspect incomplete watch before retry"])
    if last.get("nightlyPin") != pin or last.get("completed") != suite:
        return None
    # A newer failure must never be hidden by an older successful watch.
    with wb.database(True) as con:
        receipt = queue.reusable_parity(con, spec, equivalent=equivalent)
        if not receipt:
            return dict(last, verified=False, status="BLOCKED", gaps=[*last["gaps"], "Check latest parity attempt"])
        if "station" in suite:
            source = queue.lookup(con, last["evidence"]["full"]["id"])
            original = dict(spec, revision=last["revision"])
            if (source["spec"] != original or not pilot.intact(source, "26.3-fabric")
                    or source.get("buildPin") != pilot.identity(pilot.pins(original))):
                raise ValueError("Invalid station source archive")
        for step in suite[1:]:
            kind = {"explore": "exploration", "multiplayer": "multiplayer"}.get(step, "restart")
            ids = last["evidence"][step]["ids"]
            records = [dict(pilot.lookup(con, kind, key), id=key) for key in ids]
            watch.validate_records(last, step, records)
            for row in wb.rows(con, kind):
                if row["id"] == ids[-1]:
                    break
                if (row.get("mod") == spec["mod"] and row.get("branch") == "main"
                        and not row.get("dirty") and not row.get("historical")
                        and row.get("scenario") == records[0]["scenario"]
                        and row.get("outcome") != "PASS" and equivalent(row["revision"])):
                    return dict(last, verified=False, status="BLOCKED",
                                gaps=[*last["gaps"], "Inspect newer " + step + " failure " + row["id"]])
    return dict(last, reused=True, requestedRevision=spec["revision"])


def reuse_main(item, spec):
    if not wb.DB.exists():
        return
    with wb.database(True) as con:
        receipt = queue.reusable_parity(con, spec, needs_jar="station" in item["planned"])
        if receipt and receipt.get("queueId"):
            source = queue.lookup(con, receipt["queueId"])
            if source["spec"] == spec and source.get("buildPin") == pilot.identity(pilot.pins(spec)):
                item["reuse"] = dict(step="full", id=source["id"], parityId=receipt["id"],
                                     revision=spec["revision"], equivalent=False)


def riverside(run):
    """Use only the registered offline archive tests and the pack's pinned tools."""
    spec = queue.request("riverside", "main", "Full", True)
    pin = pilot.identity(pilot.pins(spec))
    result = dict(revision=spec["revision"], checks=spec["targets"], buildPin=pin)
    if wb.DB.exists():
        with wb.database(True) as con:
            for job in wb.queue_rows(con):
                if job["spec"] != spec or job["state"] == "CANCELLED":
                    continue
                if job["state"] != "PASS":
                    return dict(result, status="BLOCKED", job=job["id"], reason="Inspect " + job["state"])
                if job.get("buildPin") == pin and job.get("projectChecks") == spec["targets"]:
                    return dict(result, status="PASS", reused=True, job=job["id"])
                break
    if not run:
        return dict(result, status="PENDING")
    ((key, state),) = queue.run(build=spec, pinned=True).items()
    queue.assert_pinned(spec)
    with wb.database(True) as con:
        job = queue.lookup(con, key)
        if (state != "PASS" or job.get("buildPin") != pin or job.get("projectChecks") != spec["targets"]
                or pilot.identity(pilot.pins(spec)) != pin):
            return dict(result, status="BLOCKED", job=key, reason="Check offline receipt and inputs")
    return dict(result, status="PASS", job=key)


def nightly(run=False):
    with ExitStack() as locks:
        if run:
            wb.DATA.mkdir(exist_ok=True)
            if not locks.enter_context(queue.exclusive(wb.DATA / "nightly.lock")):
                raise ValueError("Another nightly run is active")
        report = dict(started=wb.now(), preview=not run)
        for name, action in (
                ("standalone", lambda: watch.watch(run=run, offline=True, nightly=True)),
                ("integrations", lambda: checks.integrations(run=run, offline=True, development=True)),
                ("riverside", lambda: riverside(run))):
            try:
                report[name] = action()
            except watch.ERRORS as exc:
                report[name] = dict(status="BLOCKED", reason=str(exc))
        rows = [row for key in ("standalone", "integrations", "riverside")
                for row in report[key].get("items", [report[key]])]
        report["blocked"] = any(r["status"] not in ("PASS", "REVIEW", "UNAVAILABLE") for r in rows)
        report["finished"] = wb.now()
        if run:
            with wb.receipt_write() as con:
                report["id"] = wb.append(con, "nightly", report["finished"], report)
        return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true")
    args = parser.parse_args()
    result = nightly(args.run)
    if sys.stdout:
        print(json.dumps(result, indent=2))
    sys.exit(int(args.run and result["blocked"]))
