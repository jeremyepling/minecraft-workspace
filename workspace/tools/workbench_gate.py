"""Fail closed at the Git boundary. Evidence is local and cannot authorize publication."""
import hashlib
from pathlib import Path
import time
import uuid

import workbench as wb
import workbench_queue as queue
import workbench_policy as policy
from workbench_evidence import lookup


def requirements(spec, base):
    plan = policy.policy(spec, base)
    return plan["shipped"], plan["gameplayTargets"]


def seal(key):
    """Direct Full runs archive their outputs while the launcher still owns the checkout."""
    with wb.database(True) as con:
        run = lookup(con, "parity", key)
    if run.get("queueId") or run["scope"] != "Full" or run["dirty"] or run["mod"] == "brine":
        return
    spec = queue.build_spec(run["mod"], run["branch"], "Full", False)
    if any(spec[k] != run[k] for k in ("revision", "checkout", "targets")) or spec["dirty"]:
        raise ValueError("Full inputs changed before archiving")
    jars = queue.store_artifacts(spec)
    queue.assert_pinned(spec)
    with wb.receipt_write() as con:
        wb.append(con, "direct-jars", wb.now(), dict(artifacts=jars), "jars-" + key)


def parity(con, spec, matches, units):
    from playtest.sync_jar import digest
    run = queue.reusable_parity(con, spec, equivalent=matches)
    remedy = f"Run queue add {spec['mod']} --branch {spec['branch']} --scope Full, then queue run."
    if not run or set(run["targets"]) != set(spec["targets"]):
        raise ValueError("Missing current clean Full parity. " + remedy)
    if run.get("queueId"):
        job = queue.lookup(con, run["queueId"])
        jars = job.get("artifacts", {})
    else:
        try:
            jars = lookup(con, "direct-jars", "jars-" + run["id"])["artifacts"]
        except (ValueError, KeyError) as exc:
            raise ValueError("Missing Full build hashes. " + remedy) from exc
    version = wb.ecosystem.mod_metadata(Path(spec["checkout"]))["mod_version"]
    if set(jars) != set(spec["targets"]):
        raise ValueError("Missing Full build hashes. " + remedy)
    for target, jar in jars.items():
        name = f"{spec['modId']}-{target}-{version}.jar"
        if jar.get("name") != name:
            raise ValueError("Build identity mismatch for " + target)
        path = queue.artifact_path(jar["sha512"])
        if path.exists() and digest(path) != jar["sha512"]:
            raise ValueError("Found damaged cached package for " + target)
        missing = set(units) - set(jar.get("tests", []))
        if missing:
            raise ValueError(f"{target} missing executed unit tests {sorted(missing)}")
    return run["id"]


def begin(mod, branch, target, scenario, owner, manual=False):
    spec = queue.build_spec(mod, branch, "Full", False)
    if (spec["dirty"] or target not in spec["targets"] or not branch.startswith("feature/")
            or not scenario.strip() or not owner.strip()):
        raise ValueError("Choose a clean feature checkout, declared target, scenario and owner")
    key = "case-" + uuid.uuid4().hex
    row = dict(mod=mod, branch=branch, revision=spec["revision"], target=target,
               scenario=scenario.strip(), owner=owner, manual=manual, checkout=spec["checkout"],
               started=time.time_ns())
    with wb.database() as con:
        wb.append(con, "gameplay-start", wb.now(), row, key)
    return dict(row, id=key)


def finish(key, result, evidence=None, marker=None, note=None):
    with wb.database(True) as con:
        start = lookup(con, "gameplay-start", key)
    spec = queue.build_spec(start["mod"], start["branch"], "Full", False)
    if spec["dirty"] or any(spec[k] != start[k] for k in ("revision", "checkout")):
        raise ValueError("Gameplay inputs changed. Run the scenario again.")
    row = dict(start, result=result, note=note, marker=marker, case=key)
    if result == "pass":
        path = Path(evidence or "")
        if not path.is_file() or path.stat().st_mtime_ns < start["started"]:
            raise ValueError("Supply the fresh scenario log or manual capture from this run")
        raw = path.read_bytes()
        if not raw:
            raise ValueError("Empty gameplay evidence")
        if start["manual"]:
            if not (note or "").strip():
                raise ValueError("Manual evidence needs a description of the observation")
        elif not (marker or "").strip() or marker.encode() not in raw:
            raise ValueError("The named success marker was not found in this run's log")
        row["sha256"] = hashlib.sha256(raw).hexdigest()
        dest = wb.DATA / "gameplay" / row["sha256"]
        dest.parent.mkdir(exist_ok=True)
        try:
            with dest.open("xb") as out:
                out.write(raw)
        except FileExistsError:
            if dest.read_bytes() != raw:
                raise ValueError("Damaged gameplay archive")
    with wb.database() as con:
        con.execute("BEGIN IMMEDIATE")
        if con.execute("SELECT 1 FROM events WHERE id=?", ("result-" + key,)).fetchone():
            raise ValueError("Attempt already closed")
        wb.append(con, "gameplay-result", wb.now(), row, "result-" + key)
    return dict(id=key, result=result, target=start["target"], scenario=start["scenario"])


def gameplay(con, spec, targets, matches, required=None):
    latest = {}
    for row in wb.rows(con, "gameplay-start"):
        if (row["mod"] == spec["mod"] and row["branch"] == spec["branch"]
                and row["target"] in spec["targets"] and matches(row["revision"])):
            latest.setdefault((row["target"], row["scenario"]), row["id"])
    absent = [f"{target} / {case}" for target, cases in (required or {}).items()
              for case in cases if (target, case) not in latest]
    if absent:
        raise ValueError("Missing regression gameplay evidence for " + ", ".join(absent))
    missing = sorted(set(targets) - {pair[0] for pair in latest})
    if missing:
        raise ValueError("Missing gameplay evidence for " + ", ".join(missing) +
                         ". Use gameplay begin and gameplay finish around the protected scenario.")
    for pair, key in latest.items():
        try:
            result = lookup(con, "gameplay-result", "result-" + key)
            valid = result["result"] == "pass" and result["case"] == key and (
                hashlib.sha256((wb.DATA / "gameplay" / result["sha256"]).read_bytes()).hexdigest() == result["sha256"])
        except (KeyError, OSError, ValueError):
            valid = False
        if not valid:
            raise ValueError(f"Missing, failed or damaged gameplay receipt for {pair[0]} / {pair[1]}")
    return sorted(latest.values())


def verify(spec, base):
    plan = policy.policy(spec, base)
    if not plan["shipped"]:
        return dict(shipped=False, cases=[])
    if not wb.DB.exists():
        raise ValueError("Missing current clean Full parity. No Workbench receipts are available.")
    with wb.database(True) as con:
        matches = policy.equivalent(spec)
        return dict(shipped=True, parity=parity(con, spec, matches, plan["unitTests"]),
                    cases=gameplay(con, spec, plan["gameplayTargets"], matches, plan["gameplayCases"]),
                    review=plan["review"])


def preview(mod, branch):
    import workbench_changes as changes
    spec = queue.build_spec(mod, branch, "Full", False)
    base = changes.main_snapshot(wb.catalog()[0][mod])["revision"]
    plan = policy.policy(spec, base)
    row = dict(mod=mod, branch=branch, revision=spec["revision"], base=base,
               fullRequired=plan["shipped"], **plan)
    try:
        if spec["dirty"]:
            raise ValueError("Commit the feature first")
        return dict(row, evidence=verify(spec, base))
    except ValueError as exc:
        return dict(row, gap=str(exc))


def dispatch(operation, **flags):
    return {"begin":begin, "finish":finish, "preview":preview}[operation](**flags)
