"""Read-only comparison of Block & Brush storage runs. Never supplies a merge receipt."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

import workbench as wb
import workbench_integrations as checks
import workbench_java as java
import workbench_metrics as metrics


MOD = "builders-workshop"
SUITE = "workshop-storage"
MALLET = "src/neoforge/java/net/j40climb/mallet/MalletTests.java"
PALETTE = "src/playtest/java/net/j40climb/mallet/client/PalettePlaytest.java"


def register(sub, extra):
    cli = sub.add_parser("storage-compare", help="Compare two completed Block & Brush storage matrices")
    cli.add_argument("before")
    cli.add_argument("after")
    extra["storage-compare"] = compare


def components(target):
    """Identify changed inputs without retaining paths, Java options or other private values."""
    plan = java.resolve([target])
    inputs = checks.runner_inputs("providers", SUITE)
    inputs["ecosystem.json"] = checks.source_digest(wb.HOME / "ecosystem.json")
    for version, home in plan["homes"].items():
        for path in (Path(home) / "release", Path(home) / "bin" / ("java" + java.EXE)):
            inputs[f"jdk{version}/{path.name}"] = checks.digest(path)
    options = [os.environ.get(k) for k in ("GRADLE_OPTS", "JAVA_TOOL_OPTIONS", "_JAVA_OPTIONS", "JDK_JAVA_OPTIONS")]
    inputs["runtime"] = hashlib.sha256(json.dumps([target, plan["targets"], options], sort_keys=True).encode()).hexdigest()
    return inputs


def fingerprint(inputs):
    return hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()


def environment(target):
    return fingerprint(components(target))


def stamp(target, original, receipt):
    if original.startswith("{"):
        expected = json.loads(original)
        current = components(target)
        if current != expected:
            changed = sorted(k for k in current.keys() | expected.keys() if current.get(k) != expected.get(k))
            raise ValueError("Storage inputs changed: " + ", ".join(changed))
        original = fingerprint(current)
    elif not re.fullmatch("[0-9a-f]{64}", original) or original != environment(target):
        raise ValueError("Toolchain or runner changed")
    data = checks.read(receipt)
    if data["target"] != target:
        raise ValueError("Unexpected receipt target")
    data["storageEnvironment"] = original
    receipt.write_text(json.dumps(data, indent=2), encoding="utf-8")


def proof(row):
    if not row or row["status"] != "PASS" or row["kind"] != "providers":
        raise ValueError("Missing current pass")
    checks.verify_evidence(row)
    data = checks.read(Path(row["evidence"]))
    facts = checks.validate(row, data)
    if any(row[k] != v for k, v in facts.items()):
        raise ValueError("Stored results disagree with evidence")
    for key in ("pins", "providers", "required", "standaloneTests", "tests", "absentTests", "buildSha256"):
        if not row.get(key):
            raise ValueError("Incomplete provider evidence")
    return dict(target=row["target"], pins=row["pins"], required=row["required"], hidden=row["hidden"],
                standaloneTests=row["standaloneTests"], **facts), data.get("storageEnvironment")


def comparison(left, right, changed, jars=None):
    try:
        first, old = proof(left)
        second, new = proof(right)
    except checks.ERRORS as exc:
        return dict(status="unknown", reason=str(exc))
    differences = sorted(k for k in first if first[k] != second[k])
    if changed not in ([PALETTE], [MALLET]):
        differences.append("change outside a single reviewed fixture")
    if jars and all(jars) and jars[0] != jars[1]:
        differences.append("archived JAR")
    if differences:
        return dict(status="different", differences=differences)
    if not all(isinstance(x, str) and re.fullmatch("[0-9a-f]{64}", x) for x in (old, new)):
        return dict(status="unknown", reason="Matching build and tests, missing runner or JDK fingerprint")
    if old != new:
        return dict(status="different", differences=["runner or JDK"])
    if not jars or not all(jars):
        return dict(status="unknown", reason="Missing or damaged parity archive")
    return dict(status="candidate", buildSha256=first["buildSha256"], environmentSha256=old,
                jarSha512=jars[0])


def input_hashes(repo, revision, targets):
    # Use the pinned Git blobs, including the default Fabric loader outside target properties.
    sources = {"harness": "scripts/provider_matrix.py", "providers": "gradle/providers.json",
               "providerBuild": "gradle/providers.gradle", "build": "build.gradle",
               "shared": "gradle/shared.gradle", "properties": "gradle.properties"}
    files = {target: dict(sources, loader=f"versions/{target}/gradle.properties") for target in targets}
    for target, paths in files.items():
        if not re.fullmatch(r"[0-9.]+-(fabric|neoforge)", target):
            raise ValueError("Invalid target")
        if target.endswith("-fabric"):
            paths["fabricLoader"] = "gradle/fabric.gradle"
    paths = sorted({path for group in files.values() for path in group.values()})
    if not paths:
        return {}
    raw = subprocess.check_output(["git", "ls-tree", "-z", revision, "--", *paths], cwd=repo)
    blobs = {}
    for entry in raw.decode().split(chr(0))[:-1]:
        meta, path = entry.split("\t", 1)
        if meta.startswith("100"):
            blobs[path] = meta.split()[-1]
    return {target: {key: blobs.get(path) for key, path in group.items()} for target, group in files.items()}


def compare(before, after):
    if before == after or not all(re.fullmatch("[0-9a-f]{40}", ref) for ref in (before, after)):
        raise ValueError("Supply two different full commit IDs")
    projects, _ = wb.catalog()
    repo = wb.HOME.parent / projects[MOD]["checkout"]
    for ref in (before, after):
        if subprocess.check_output(["git", "cat-file", "-t", ref], cwd=repo).strip() != b"commit":
            raise ValueError("Expected commit objects")
    raw = subprocess.check_output(["git", "diff", "--no-renames", "--name-only", "-z", before, after, "--"], cwd=repo)
    changed = raw.decode().split(chr(0))[:-1]
    rows, builds = {}, {}
    if wb.DB.exists():
        with wb.database(readonly=True) as con:
            con.execute("BEGIN")
            builds = metrics.archived_builds(wb.queue_rows(con), MOD)
            for row in wb.rows(con, "integration"):
                rev = row.get("revisions", {}).get(MOD)
                if row.get("suite") == SUITE and rev in (before, after):
                    rows.setdefault((row["target"], rev), row)
    items = []
    targets = sorted({t for t, _ in rows})
    refs = (before, after)
    hashes = [input_hashes(repo, rev, targets) for rev in refs]
    for target in targets:
        left, right = (rows.get((target, rev)) for rev in refs)
        jobs = [builds.get((rev, target)) for rev in refs]
        jars = [metrics.verified_jar(job, target) for job in jobs]
        inputs = [group[target] for group in hashes]
        result = comparison(left, right, changed, jars)
        if result["status"] == "candidate":
            if inputs[0] != inputs[1]:
                result = dict(status="different", differences=["pinned build or test inputs"])
            elif not all(inputs[0].values()):
                result = dict(status="unknown", reason="Missing pinned build or test inputs")
        items.append(dict(target=target, receipts=[r.get("evidence") if r else None for r in (left, right)],
                          jobs=[job["id"] if job else None for job in jobs], inputBlobs=inputs,
                          archives=jars, **result))
    return dict(before=before, after=after, changed=changed, advisoryOnly=True,
                required="Keep the changed gameplay checks, parity and all integration gates.", items=items)


if __name__ == "__main__":
    # Only the provider launcher records a fingerprint. storage-compare never writes.
    if len(sys.argv) == 2:
        print(json.dumps(components(sys.argv[1]), separators=(",", ":")))
    else:
        stamp(sys.argv[1], sys.argv[2], Path(sys.argv[3]))
