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


MOD = "builders-workshop"
SUITE = "workshop-storage"
PALETTE = "src/playtest/java/net/j40climb/mallet/client/PalettePlaytest.java"


def register(sub, extra):
    cli = sub.add_parser("storage-compare", help="Compare two completed Block & Brush storage matrices")
    cli.add_argument("before")
    cli.add_argument("after")
    extra["storage-compare"] = compare


def environment(target):
    """Fingerprint the selected toolchains and guard inputs. Keep local paths and options private."""
    plan = java.resolve([target])
    sources = [Path(__file__), Path(checks.__file__), Path(java.__file__),
               wb.HOME / "Invoke-WorkbenchProviders.ps1", wb.HOME / "Invoke-MinecraftCheck.ps1",
               wb.HOME / "tools/WorkbenchMemory.ps1", wb.HOME / "ecosystem.json"]
    for home in plan["homes"].values():
        sources.extend([Path(home) / "release", Path(home) / "bin" / ("java" + java.EXE)])
    inputs = [target, plan["targets"], [checks.digest(path) for path in sources],
              [os.environ.get(k) for k in ("GRADLE_OPTS", "JAVA_TOOL_OPTIONS", "_JAVA_OPTIONS", "JDK_JAVA_OPTIONS")]]
    return hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()


def stamp(target, original, receipt):
    if not re.fullmatch("[0-9a-f]{64}", original) or original != environment(target):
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


def comparison(left, right, changed):
    try:
        first, old = proof(left)
        second, new = proof(right)
    except checks.ERRORS as exc:
        return dict(status="unknown", reason=str(exc))
    differences = sorted(k for k in first if first[k] != second[k])
    if changed != [PALETTE]:
        differences.append("source outside palette fixture or no fixture change")
    if differences:
        return dict(status="different", differences=differences)
    if not all(isinstance(x, str) and re.fullmatch("[0-9a-f]{64}", x) for x in (old, new)):
        return dict(status="unknown", reason="Matching build and tests, missing runner or JDK fingerprint")
    if old != new:
        return dict(status="different", differences=["runner or JDK"])
    return dict(status="candidate", buildSha256=first["buildSha256"])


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
    rows = {}
    if wb.DB.exists():
        with wb.database(readonly=True) as con:
            for row in wb.rows(con, "integration"):
                rev = row.get("revisions", {}).get(MOD)
                if row.get("suite") == SUITE and rev in (before, after):
                    rows.setdefault((row["target"], rev), row)
    items = []
    for target in sorted({t for t, _ in rows}):
        left, right = (rows.get((target, rev)) for rev in (before, after))
        items.append(dict(target=target, receipts=[r.get("evidence") if r else None for r in (left, right)],
                          **comparison(left, right, changed)))
    return dict(before=before, after=after, changed=changed, advisoryOnly=True,
                required="Keep the changed Palette client and all integration gates.", items=items)


if __name__ == "__main__":
    # Only the provider launcher records a fingerprint. storage-compare never writes.
    if len(sys.argv) == 2:
        print(environment(sys.argv[1]))
    else:
        stamp(sys.argv[1], sys.argv[2], Path(sys.argv[3]))
