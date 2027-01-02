"""Resolve a published Riverside pin against protected, archived Workbench evidence."""
from contextlib import closing
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
from zipfile import ZipFile

if __package__:
    from . import sync_jar as sync
else:
    import sync_jar as sync

TOOLS = Path(__file__).resolve().parents[1]
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))
import workbench as wb
import workbench_queue as queue
import ecosystem

TARGET = "1.21.1-neoforge"
PROJECTS = {p["modId"]: p for p in sync._PROJECTS if p["kind"] == "mod" or p.get("riversidePromotion")}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def history(db):
    with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)) as con:
        con.row_factory = sqlite3.Row
        con.execute("BEGIN")
        return wb.parity_data(con)


def _validated(data, mod, job):
    project = PROJECTS[mod]
    spec = job["spec"]
    require(spec["scope"] in ("Iterate", "Full") and
            Path(spec["checkout"]) == wb.HOME.parent / project["checkout"], "Wrong build inputs")
    if not job.get("direct"):
        require(spec["kind"] == "parity" and spec["mod"] == project["key"]
                and spec["modId"] == mod and spec["dirty"] is None, "Wrong project receipt")
    if job["state"] != "PASS":
        return job
    run = next(r for r in data["jobs"] if r["id"] == job["attempt"])
    require(not run["dirty"] and not run["local"]
            and all(run[k] == spec[k] for k in ("branch", "checkout", "revision", "scope", "targets"))
            and set(run["counts"]) == set(spec["targets"]), "Wrong parity receipt")
    if job.get("direct") and not job["artifacts"]:
        return None  # A direct check without sealed bytes needs a queued target build.
    require(set(job["artifacts"]) == set(spec["targets"]), "Incomplete archived targets")
    return job


def latest(data, mod, revision, approved=None):
    """Keep an approval pinned. A newer failure needs a clean same-byte recovery."""
    attempts = queue.parity_attempts(data, PROJECTS[mod]["key"], revision)
    applicable = [job for job in attempts if job["spec"]["branch"] == "main"
                  and TARGET in job["spec"]["targets"]]
    if not approved:
        return _validated(data, mod, applicable[0]) if applicable else None

    # Attempts are newest first. Never replace an approved receipt with a
    # different job. Only a validated retry after the most recent failure
    # can clear that failure, and only for the exact approved archive.
    retry = failure = None
    for job in applicable:
        if job["id"] == approved:
            pinned = _validated(data, mod, job)
            if not failure:
                return pinned
            if not pinned or pinned["state"] != "PASS" or retry is None:
                return failure
            recovered = _validated(data, mod, retry)
            if not recovered:
                return failure
            original, replacement = (j["artifacts"][TARGET] for j in (pinned, recovered))
            if original["sha512"] != replacement["sha512"] or original["name"] != replacement["name"]:
                return failure
            return pinned
        if not failure:
            if job["state"] in ("FAIL", "INVALID"):
                failure = job
            elif job["state"] == "PASS" and not retry:
                retry = job
    if failure:
        return failure
    raise ValueError("Missing approved receipt for " + mod)


def finishing(job):
    if job.get("direct") or job["state"] != "RUNNING":
        return False
    # A stale queue row cannot justify holding a ready batch. Only probe existing leases.
    lease = queue.job_dir(job["id"]) / "worker.lock"
    if lease.is_file():
        with queue.exclusive(lease) as free:
            return not free
    return False


def companion(revision, name, digest):
    """Bind this client to the published Windows host, independent of other game targets."""
    from versioning.bump_patch import HOST_FILES
    root = wb.HOME.parent / PROJECTS["brine"]["checkout"]
    folder = root / "local/pack-deploy" / revision
    record = folder / "release.json"
    require(record.resolve() == record, "Redirected Brine snapshot")
    release = json.loads(record.read_bytes())
    require(release["revision"] == revision and release["clients"].get(name) == digest
            and set(release["scripts"]) == set(HOST_FILES), "Missing verified Brine companion")
    for script in HOST_FILES:
        path = folder / "scripts" / script
        body = subprocess.check_output(["git", "show", revision + ":scripts/" + script], cwd=root,
                                       timeout=10, stderr=subprocess.DEVNULL)
        require(path.resolve() == path and sync.digest(path) == release["scripts"][script]
                == hashlib.sha512(body).hexdigest(), "Changed Brine companion")


def artifact(job, mod, revision, name, source=None):
    require(job and job["state"] == "PASS", "Missing passing published build for " + mod)
    item = job["artifacts"][TARGET]
    checksum = item["sha512"]
    require(re.fullmatch("[a-f0-9]{40}", revision) and job["spec"]["revision"] == revision
            and item["name"] == name and re.fullmatch(mod + r"-1\.21\.1-neoforge-\d+\.\d+\.\d+\.jar", name),
            "Wrong published artifact for " + mod)
    archive = queue.artifact_path(checksum)
    require(archive.resolve() == archive and sync.digest(archive) == checksum and
            (source is None or sync.digest(source) == checksum), "Unverified published jar for " + mod)
    with ZipFile(archive) as jar:
        require(sync.read_mod_ids(jar, "neoforge") == {mod} and "fabric.mod.json" not in jar.namelist()
                and sync.targets_game(jar, mod, "1.21.1", "neoforge") and not jar.testzip()
                and sync.pack_filename(archive, "1.21.1", "neoforge") == name, "Wrong target for " + mod)
    ecosystem.verify_package(archive, mod, TARGET, name[:-4].rsplit("-", 1)[1])
    if mod == "brine":
        companion(revision, name, checksum)
    return dict(job=job["id"], sha512=checksum)


def prepare(mod, item):
    """Keep admission independent. A conflicting writer must not cancel another build."""
    try:
        spec = queue.request(PROJECTS[mod]["key"], "main", "Iterate", True)
        if spec["revision"] == item["revision"] and spec["dirty"] is None and spec["targets"] == [TARGET]:
            queue.run(build=spec)
    except (OSError, ValueError, subprocess.SubprocessError):
        return  # Re-read actual receipts in the watcher. Never infer success from dispatch.
