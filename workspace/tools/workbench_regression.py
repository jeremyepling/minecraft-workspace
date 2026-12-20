"""Explicit reference selection. Never promote an observed change automatically."""
import hashlib
import math
import uuid

import workbench as wb
from workbench_evidence import digest, lookup, record, visual

# Noise floors in milliseconds and MiB. These are investigation triggers only.
FLOORS = {"tickMs": 0.05, "heapMiB": 32, "flushMs": 10}


def evidence(key):
    kind = key.partition("-")[0]
    if kind not in ("capture", "benchmark"):
        raise ValueError("Choose a saved capture or a complete server benchmark")
    with wb.database(readonly=True) as con:
        return kind, lookup(con, kind, key)


def group(kind, row):
    # Each camera/setup has its own explicit reference. Benchmark context is
    # checked separately to explain why a machine or workload cannot be compared.
    return [kind, row["mod"], row["target"], *(
        [row["scene"], row["setup"]] if kind == "capture" else [row["scenario"]])]


def active(con):
    current = {}
    for row in wb.rows(con, "baseline"):
        current.setdefault(tuple(row["group"]), row)
    return [r for r in current.values() if not r.get("retired")]


def update_baseline(data):
    # Concurrent chats must not replace each other's reference between checking and writing.
    with wb.database() as con:
        con.execute("BEGIN IMMEDIATE")
        previous = next((r["id"] for r in active(con) if r["group"] == data["group"]), None)
        if previous != data["replaces"]:
            raise ValueError(f"Reference changed. Review the active baseline before replacing {previous}")
        key = "baseline-" + uuid.uuid4().hex
        wb.append(con, "baseline", wb.now(), data, key)
        return dict(data, id=key)


def reference(key, note, region=None, tolerance=8, max_pixels=0, percent=25, replace=None):
    kind, row = evidence(key)
    if not note.strip():
        raise ValueError("Record why this reference is appropriate")
    identity = group(kind, row)
    if kind == "capture":
        if digest(wb.DATA / "frames" / (row["sha256"] + ".png")) != row["sha256"]:
            raise ValueError("Saved capture changed")
        width, height = row["width"], row["height"]
        x, y, w, h = region or [0, 0, width, height]
        if (not 0 <= tolerance < 255 or not 0 <= max_pixels < w*h or min(x, y) < 0
                or min(w, h) < 1 or x+w > width or y+h > height or percent != 25):
            raise ValueError("Invalid capture region, tolerance or changed-pixel budget")
        policy = dict(region=[x, y, w, h], tolerance=tolerance, maxPixels=max_pixels)
    else:
        if region or tolerance != 8 or max_pixels or not 0 < percent <= 1000:
            raise ValueError("Use a positive performance threshold up to 1000 percent")
        validate_metrics(row)
        policy = dict(percent=percent, floors=FLOORS)
    return update_baseline(dict(group=identity, source=key, note=note.strip(), policy=policy,
                           mod=row["mod"], target=row["target"], revision=row.get("revision"), replaces=replace))


def retire(key, note):
    with wb.database(readonly=True) as con:
        row = next((r for r in active(con) if r["id"] == key), None)
    if not row or not note.strip():
        raise ValueError("Choose an active baseline and give a reason")
    return update_baseline(dict(group=row["group"], retired=True, replaces=key, mod=row["mod"],
                           target=row["target"], note=note.strip()))


def validate_metrics(row):
    if set(row["metrics"]) != FLOORS.keys() or any(
            not math.isfinite(x) or x <= 0 for x in row["metrics"].values()):
        raise ValueError("Invalid performance metrics")


def matched_workload(left, right):
    if left == right:
        return True
    # Git for Windows can check out identical tracked text with either line ending.
    # Accept a difference only when both hashes can be reproduced from local bytes.
    files = {"recipe": "worlds/field-day.json", "generator": "tools/playtest/field_day.py",
             "adapter": "tools/playtest/persistence_cases.py"}
    if left.keys() != right.keys():
        return False
    for key in left:
        if left[key] == right[key]:
            continue
        if key not in files or not isinstance(left[key], str) or not isinstance(right[key], str):
            return False
        path = wb.HOME / files[key]
        if not path.is_file():
            return False
        lf = path.read_bytes().replace(b"\r\n", b"\n")
        if {left[key], right[key]} != {hashlib.sha256(raw).hexdigest() for raw in
                                       (lf, lf.replace(b"\n", b"\r\n"))}:
            return False
    return True


def compare_metrics(a, b, policy):
    validate_metrics(a)
    validate_metrics(b)
    if a["run"] == b["run"]:
        raise ValueError("Record an independent benchmark")
    if not matched_workload(a["setup"], b["setup"]):
        return dict(status="INCOMPATIBLE", reason="Host, runtime, providers or workload changed")
    changes = {}
    for name, before in a["metrics"].items():
        after = b["metrics"][name]
        threshold = before + max(policy["floors"][name], before * policy["percent"] / 100)
        changes[name] = dict(before=before, after=after, threshold=threshold,
                             percent=round(100 * (after / before - 1), 2), exceeded=after > threshold)
    return dict(status="REVIEW" if any(r["exceeded"] for r in changes.values()) else "PASS", metrics=changes)


def evaluate(key):
    kind, candidate = evidence(key)
    identity = group(kind, candidate)
    with wb.database(readonly=True) as con:
        base = next((r for r in active(con) if r["group"] == identity), None)
    if not base:
        return dict(status="UNCONFIGURED", candidate=key)
    if key == base["source"]:
        return dict(status="REFERENCE", candidate=key, baseline=base["id"])
    _, original = evidence(base["source"])
    policy = base["policy"]
    if kind == "benchmark":
        result = compare_metrics(original, candidate, policy)
    elif candidate["source"] == original["source"] and candidate["sha256"] == original["sha256"]:
        return dict(status="REFERENCE", candidate=key, baseline=base["id"])
    elif any(original[k] != candidate[k] for k in ("width", "height")):
        result = dict(status="INCOMPATIBLE", reason="Frame dimensions changed")
    else:
        delta = visual(base["source"], key, policy["region"], policy["tolerance"])
        result = dict(status="REVIEW" if delta["changed"] > policy["maxPixels"] else "PASS",
                      changed=delta["changed"], pixels=delta["pixels"], comparison=delta["id"])
    return record("regression", dict(mod=base["mod"], target=base["target"], kind=kind,
                  baseline=base["id"], source=base["source"], candidate=key, policy=policy,
                  revision=candidate.get("revision"), **result))


def capture_and_check(**args):
    from workbench_evidence import capture
    shot = capture(**args)
    return dict(shot, evaluation=evaluate(shot["id"]))


def commands(sub):
    parser = sub.add_parser("baseline", help="Manage local visual and performance references")
    ops = parser.add_subparsers(dest="operation", required=True)
    create = ops.add_parser("approve")
    create.add_argument("key")
    create.add_argument("--note", required=True)
    create.add_argument("--replace")
    create.add_argument("--region", nargs=4, type=int)
    create.add_argument("--tolerance", type=int, default=8)
    create.add_argument("--max-pixels", type=int, default=0)
    create.add_argument("--percent", type=float, default=25)
    remove = ops.add_parser("retire")
    remove.add_argument("key")
    remove.add_argument("--note", required=True)
    ops.add_parser("check").add_argument("key")
    ops.add_parser("list")
    return dict(baseline=dispatch, capture=capture_and_check)


def dispatch(operation, **args):
    if operation == "list":
        with wb.database(readonly=True) as con:
            return active(con)
    return {"approve": reference, "check": evaluate, "retire": retire}[operation](**args)
