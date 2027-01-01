"""Fail closed at the Git boundary. Evidence is local and cannot authorize publication."""
import hashlib
import re
import xml.etree.ElementTree as ET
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


def verify_outcome(mod, scenario, raw, marker):
    """Validate the archived test outcome as well as the caller-supplied marker."""
    from workbench_regressions import GAME_TESTS
    if not (marker or "").strip() or marker.encode() not in raw:
        raise ValueError("The named success marker was not found in this run's log")
    required = GAME_TESTS.get((mod, scenario), set())
    if (mod, scenario) == ("builders-workshop", "air-placement"):
        scroll = raw.find(b"Brush Studio OK: scroll once at the pinned Circle to increase its radius")
        done = raw.find(b"Brush Studio OK: Air placement complete", scroll)
        if (scroll < 0 or done < 0 or raw.find(b"Brush Studio: PASS", done) < 0
                or any(bad in raw for bad in (b"Brush Studio: FAIL", b"BUILD FAILED"))):
            raise ValueError("Expected pinned Circle scroll, completed Air placement and client pass")
        return

    if raw.removeprefix(b"\xef\xbb\xbf").lstrip().startswith(b"<"):
        if len(raw) > 8_000_000 or b"<!DOCTYPE" in raw.upper() or b"\0" in raw:
            raise ValueError("Expected a small UTF-8 GameTest report without a DTD")
        try:
            root = ET.fromstring(raw)
        except ET.ParseError as exc:
            raise ValueError("Malformed GameTest XML") from exc
        cases = [case.get("name") for case in root.iter("testcase")]
        if (root.tag not in ("testsuite", "testsuites") or not cases
                or any(node.tag in ("failure", "error", "skipped") for node in root.iter())
                or any(node.get(k, "0") != "0" for node in root.iter() if node.tag in ("testsuite", "testsuites")
                       for k in ("failures", "errors", "skipped", "disabled"))
                or any(node.get("status", "").lower() in ("notrun", "skipped", "failed", "disabled", "error")
                       for node in root.iter("testcase"))):
            raise ValueError("Expected passing GameTest cases without failures, errors or skips")
        if not required:
            required = {name for name in cases if name and marker in (name, f'name="{name}"')}
        if not required or any(cases.count(name) != 1 for name in required):
            raise ValueError("Missing or duplicate named GameTest in report")
        return

    # A selector is printed before the game runs. It is also present in failure logs.
    text = re.sub(r"\x1b\[[0-9;]*m", "", raw.decode("utf-8", errors="replace"))
    selectors = re.findall(r"(?:Will run tests matching|Each test that matches) (\S+)", text)
    if selectors:
        selection = re.search(r"(?:Will run tests matching \S+ \(1 tests?\)|"
                              r"Each test that matches \S+ will be run 1 times \(total: 1\))", text)
    elif required or "Running test batch '" in text or re.search(r"\brequired tests? (passed|failed)\b", text):
        # Legacy runners sometimes print only a namespace for the selected batch.
        # Require a fully qualified batch or the fixture's explicit completion.
        batches = re.findall(r"Running test batch '([\w.-]+:[\w./-]+):\d+' \(1 tests?\)", text)
        name = next(iter(required)) if len(required) == 1 else None
        if not required and len(batches) == 1 and batches[0] in marker:
            name = batches[0]
        selection = None
        if name:
            selection = re.search(r"Running test batch '" + re.escape(name) + r":\d+' \(1 tests?\)", text)
            if name == "florafauna:dash_safe_landing" and not selection:
                selection = re.search(r"\bdash_safe_landing passed delayed, blocked and horizontal ledge landings\b", text)
            selectors = [name]
    else:
        return  # Non-GameTest client and custom runner markers.
    if (not selection or len(selectors) != 1 or (required and required != set(selectors))
            or (not required and selectors[0] not in marker)):
        raise ValueError("Expected the exact named GameTest selection or a passing XML report")
    successes = list(re.finditer(r"\bAll \d+ required tests? passed\b", text))
    if (len(successes) != 1 or successes[0].start() <= selection.end()
            or not successes[0][0].startswith("All 1 ")
            or re.search(r"\b(?:[1-9]\d* (?:required |optional )?tests? (?:failed|skipped)|"
                         r"BUILD FAILED|FAILURE: Build failed)\b", text, re.I)):
        raise ValueError("GameTest selection requires a successful final result without failures")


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
        else:
            verify_outcome(start["mod"], start["scenario"], raw, marker)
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
            raw = (wb.DATA / "gameplay" / result["sha256"]).read_bytes()
            valid = (result["result"] == "pass" and result["case"] == key
                     and hashlib.sha256(raw).hexdigest() == result["sha256"])
            if valid and not result.get("manual"):
                verify_outcome(spec["mod"], pair[1], raw, result.get("marker"))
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
