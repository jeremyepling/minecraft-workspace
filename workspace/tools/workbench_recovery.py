"""Read-only integrity check of restored Workbench records. Never issues receipts."""
from collections import Counter
from datetime import datetime
from pathlib import Path

import workbench as wb
import workbench_integrations as checks
import workbench_queue as queue
from workbench_evidence import digest


def audit(mod=None, since=None, until=None):
    start = datetime.fromisoformat(since) if since else None
    end = datetime.fromisoformat(until) if until else None
    if any(t and not t.tzinfo for t in (start, end)) or (start and end and start >= end):
        raise ValueError("Use ordered timestamps with UTC offsets")

    def selected(stamp):
        time = datetime.fromisoformat(stamp)
        return (not start or start <= time) and (not end or time < end)

    issues = []
    totals = {kind: Counter(checked=0, verified=0) for kind in ("receipts", "phaseLogs", "jars")}
    jobs = accepted = 0
    # Snapshot record metadata, then release SQLite before reading large archives.
    if not wb.DB.is_file():
        raise ValueError(f"Restore Workbench history first: {wb.DB}")
    with wb.database(readonly=True) as con:
        con.execute("BEGIN")
        receipts = [r for r in wb.rows(con, "integration") if r["status"] == "PASS"
                    and (not mod or mod in r["revisions"]) and selected(r["stamp"])]
        builds = [r for r in wb.queue_rows(con) if r["kind"] == "parity" and r["state"] == "PASS"
                  and (not mod or r["mod"] == mod) and selected(r["completed"])]

    def verify(kind, record, path, expected, folder, target):
        counts = totals[kind]
        counts["checked"] += 1
        algorithm = "sha512" if kind == "jars" else "sha256"
        try:
            if not path.resolve().is_relative_to(folder.resolve()):
                status = "outsideArchive"
            elif digest(path, algorithm) != expected:
                status = "changed"
            else:
                counts["verified"] += 1
                return True
        except FileNotFoundError:
            status = "missing"
        except (OSError, RuntimeError):
            status = "unreadable"
        issues.append(dict(kind=kind, id=record, target=target, path=str(path), status=status))
        return False

    for row in receipts:
        before = len(issues)
        try:
            path = Path(row["evidence"])
            if not verify("receipts", row["id"], path, row["sha256"], wb.DATA / "integrations", row["target"]):
                continue
            if row["kind"] == "combined":
                # Follow phase paths only after verifying the manifest against the database.
                manifest = checks.read(path)
                if "logSha256" not in manifest and manifest.get("scenarios"):
                    issues.append(dict(kind="receipts", id=row["id"], target=row["target"],
                                       path=str(path), status="unhashedPhaseLogs"))
                    continue
                for log, expected in checks.phase_hashes(manifest).items():
                    verify("phaseLogs", row["id"], Path(log), expected, path.parent / "logs", row["target"])
        except (KeyError, TypeError, ValueError, OSError, AttributeError):
            issues.append(dict(kind="receipts", id=row["id"], target=row.get("target"), status="invalidManifest"))
        accepted += len(issues) == before

    for job in builds:
        before = len(issues)
        targets = job["spec"].get("targets", [])
        if not targets:
            issues.append(dict(kind="jars", id=job["id"], status="missingTargets"))
        for target in targets:
            try:
                expected = job["artifacts"][target]["sha512"]
                path = queue.artifact_path(expected)
            except (KeyError, TypeError, ValueError):
                issues.append(dict(kind="jars", id=job["id"], target=target, status="invalidManifest"))
                continue
            verify("jars", job["id"], path, expected, wb.DATA / "artifacts", target)
        jobs += len(issues) == before

    return dict(mod=mod, since=since, until=until, readOnly=True,
                verified=bool(receipts or builds) and not issues,
                integrationPasses=len(receipts), verifiedIntegrations=accepted,
                parityJobs=len(builds), verifiedJobs=jobs, files=totals,
                problems=Counter(i["status"] for i in issues), issues=issues)
