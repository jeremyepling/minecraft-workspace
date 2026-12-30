"""Fail closed at the Git boundary. Evidence is local and cannot authorize publication."""
import hashlib
from pathlib import Path
import subprocess
import time
import uuid

import workbench as wb
import workbench_queue as queue
from workbench_evidence import lookup


def requirements(spec, base):
    from versioning.bump_patch import shipped
    from workbench_changes import version_input
    raw = subprocess.check_output(["git", "-C", spec["checkout"], "diff", "--no-renames",
                                   "--name-only", "-z", base, spec["revision"], "--"])
    paths = [p for p in raw.decode().split("\0") if p and shipped(p)]
    targets = set()
    for path in paths:
        if path.startswith("src/"):
            source = path.split("/")[1]
            targets.update(t for t in spec["targets"] if source not in ("fabric", "neoforge")
                           or t.endswith("-" + source))
        elif path.startswith("versions/") and not path.endswith((".properties", ".gradle", ".gradle.kts")):
            if any(s in path for s in ("/test/", "/playtest/", "/gametest/")):
                continue
            affected = [t for t in spec["targets"] if version_input(spec["mod"], t,
                        wb.ecosystem.properties(Path(spec["checkout"]) / "versions" / t / "gradle.properties"), path)]
            targets.update(affected or spec["targets"])
    return bool(paths), sorted(targets)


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
    with wb.database() as con:
        wb.append(con, "direct-jars", wb.now(), dict(artifacts=jars), "jars-" + key)


def parity(con, spec):
    from workbench_release import artifacts
    run = queue.reusable_parity(con, spec)
    remedy = f"Run queue add {spec['mod']} --branch {spec['branch']} --scope Full, then queue run."
    if not run:
        raise ValueError("Missing current clean Full parity. " + remedy)
    if run.get("queueId"):
        job = queue.lookup(con, run["queueId"])
        if any(job["spec"][k] != spec[k] for k in ("revision", "mod", "targets", "scope", "dirty")):
            raise ValueError("Parity archive inputs differ. " + remedy)
    else:
        try:
            jars = lookup(con, "direct-jars", "jars-" + run["id"])["artifacts"]
        except ValueError as exc:
            raise ValueError("Direct parity has no pinned archives. " + remedy) from exc
        job = dict(kind="parity", state="PASS", mod=spec["mod"], spec=spec, artifacts=jars, id=run["id"])
    version = wb.ecosystem.mod_metadata(Path(spec["checkout"]))["mod_version"]
    result = artifacts(dict(queue=[job]), spec, spec["mod"], spec["revision"], version)
    if result["status"] != "PASS":
        raise ValueError(result["reason"] + ". " + remedy)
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


def gameplay(con, spec, targets):
    latest = {}
    for row in wb.rows(con, "gameplay-start"):
        if all(row[k] == spec[k] for k in ("mod", "branch", "revision")) and row["target"] in targets:
            latest.setdefault((row["target"], row["scenario"]), row["id"])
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
    shipped, targets = requirements(spec, base)
    if not shipped:
        return dict(shipped=False, cases=[])
    if not wb.DB.exists():
        raise ValueError("Missing current clean Full parity. No Workbench receipts are available.")
    with wb.database(True) as con:
        return dict(shipped=True, parity=parity(con, spec), cases=gameplay(con, spec, targets))


def preview(mod, branch):
    import workbench_changes as changes
    spec = queue.build_spec(mod, branch, "Full", False)
    base = changes.main_snapshot(wb.catalog()[0][mod])["revision"]
    shipped, targets = requirements(spec, base)
    row = dict(mod=mod, branch=branch, revision=spec["revision"], base=base,
               fullRequired=shipped, gameplayTargets=targets)
    try:
        if spec["dirty"]:
            raise ValueError("Commit the feature first")
        return dict(row, evidence=verify(spec, base))
    except ValueError as exc:
        return dict(row, gap=str(exc))


def dispatch(operation, **flags):
    return {"begin":begin, "finish":finish, "preview":preview}[operation](**flags)
