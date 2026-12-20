"""Portable action-only regression fixtures for Workbench sequence adapters."""
import hashlib
import json
from pathlib import Path
import re
import tempfile

from sequences import florafauna, frenchies, hammer

ADAPTERS = {"hammer": hammer, "frenchies": frenchies, "florafauna": florafauna}
ACTIONS = {"USE", "ACCEPT", "ESCAPE", "ACK", "DENY", "RESET"}
MAX_STEPS = 256
FILE = Path(__file__).with_name("sequences") / "regressions.json"


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def validate_actions(scenario, actions):
    if scenario not in ("brush", *ADAPTERS):
        raise ValueError("Unknown regression scenario")
    allowed = ACTIONS if scenario == "brush" else ADAPTERS[scenario].ACTIONS
    if (not isinstance(actions, list) or not 1 <= len(actions) <= MAX_STEPS
            or any(not isinstance(a, str) or a not in allowed for a in actions)):
        raise ValueError("Invalid regression actions")


def case_name(case):
    return f"{case['scenario']}-{case['signature'][5:]}-{digest(case['actions'])[:12]}"


def validate(case):
    if not isinstance(case, dict) or set(case) != {
        "scenario", "signature", "actions", "fixtureSha256", "failedRevision", "fixedRevision"
    }:
        raise ValueError("Unexpected regression case fields")
    validate_actions(case["scenario"], case["actions"])
    for field, pattern in (("signature", r"FAIL:[a-z][a-z0-9-]{0,79}"),
                           ("fixtureSha256", "[0-9a-f]{64}"), ("failedRevision", "[0-9a-f]{40}"),
                           ("fixedRevision", "[0-9a-f]{40}")):
        if not isinstance(case[field], str) or not re.fullmatch(pattern, case[field]):
            raise ValueError(f"Invalid regression {field}")
    if case["failedRevision"] == case["fixedRevision"]:
        raise ValueError("Expected a different fixed revision")
    return case


def load(path):
    cases = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(cases, list):
        raise ValueError("Expected a regression list")
    seen = set()
    for case in cases:
        validate(case)
        key = case["scenario"], tuple(case["actions"])
        if key in seen:
            raise ValueError("Duplicate regression actions")
        seen.add(key)
    return cases


def selected(scenario):
    return [case for case in load(FILE) if case["scenario"] == scenario]


def confirmed(key, failure, replay, control):
    scenario = failure["scenario"]
    validate_actions(scenario, failure["actions"])
    reduced = failure["reduced"]
    validate_actions(scenario, reduced)
    original = iter(failure["actions"])
    if ("replayOf" in failure or failure["reductionComplete"] is not True
            or any(action not in original for action in reduced)):
        raise ValueError("Expected a completed original reduction")
    adapter = ADAPTERS.get(scenario)
    if failure["mod"] != (scenario if adapter else "builders-workshop"):
        raise ValueError("Regression belongs to a different mod")
    fixture = adapter.MAIN.split(".")[-1] + ".java" if adapter else "BrushSequence.java"
    names = {Path(p).name for p in adapter.SOURCES} if adapter else {"BrushRequests.java", "PreviewRequests.java"}
    sources = failure["sourceSha256"]
    if not isinstance(failure["historical"], bool):
        raise ValueError("Invalid historical flag")
    for row in (failure, replay, control):
        hashes = row["sourceSha256"]
        if (row["dirty"] is not None or "observations" in row or not isinstance(hashes, dict)
                or set(hashes) != names | {fixture}
                or any(not isinstance(h, str) or not re.fullmatch("[0-9a-f]{64}", h) for h in hashes.values())
                or hashes[fixture] != sources[fixture]
                or any(row[k] != failure[k] for k in ("scenario", "mod", "seed", "java"))):
            raise ValueError("Expected clean matching inputs and the same assertion fixture")
    for row, is_control in ((replay, False), (control, True)):
        if row["replayOf"] != key or row["control"] is not is_control or row["actions"] != reduced:
            raise ValueError("Both receipts must replay the same reduced failure")
    if (any(failure[k] != replay[k] for k in ("sourceSha256", "revision", "historical", "outcome"))
            or control["historical"] is not False or control["outcome"] != "PASS"
            or control["sourceSha256"] == sources):
        raise ValueError("Expected a matching failure and a passing fixed control")
    return validate(dict(scenario=scenario, signature=failure["outcome"], actions=reduced,
                         fixtureSha256=sources[fixture], failedRevision=failure["revision"],
                         fixedRevision=control["revision"]))


def candidates(rows):
    """Match actual replay pairs and suppress fixtures already installed."""
    from collections import defaultdict
    linked = defaultdict(list)
    for row in rows:
        if row.get("replayOf"):
            linked[row["replayOf"], row.get("control")].append(row)
    known = {(case["scenario"], tuple(case["actions"])) for case in load(FILE)}
    for row in rows:
        key = row["id"]
        for replay in linked.get((key, False), ()):
            for control in linked.get((key, True), ()):
                try:
                    case = confirmed(key, row, replay, control)
                except (ValueError, KeyError, TypeError):
                    continue
                identity = case["scenario"], tuple(case["actions"])
                if identity not in known:
                    known.add(identity)
                    yield dict(case=case_name(case), failure=key, replay=replay["id"], control=control["id"])


def promote(checkout, case):
    root = Path(checkout).resolve(strict=True)
    path = root / "workspace/tools/sequences/regressions.json"
    if not (root / "Install-MinecraftWorkspace.ps1").is_file() or path.resolve() != path:
        raise ValueError("Choose a workspace-config source checkout")
    cases = load(path)
    for existing in cases:
        if existing["scenario"] == case["scenario"] and existing["actions"] == case["actions"]:
            if existing != case:
                raise ValueError("Review conflicting evidence for an existing regression")
            return False
    cases.append(validate(case))
    cases.sort(key=case_name)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write((json.dumps(cases, indent=2, sort_keys=True) + "\n").encode())
    Path(tmp.name).replace(path)
    return True
