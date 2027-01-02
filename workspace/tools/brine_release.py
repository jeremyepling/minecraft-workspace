"""Bind the Windows listener and private client archives to a clean Full build."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

import workbench as wb
import workbench_queue as queue
from versioning.bump_patch import HOST_FILES
from playtest.sync_jar import digest


def require(condition, message):
    if not condition:
        raise ValueError(message)


def full(spec, *, build=False):
    require(spec["mod"] == "brine" and spec["scope"] == "Full" and not spec["dirty"],
            "Expected a clean Full Brine job")
    with wb.database(True) as con:
        data = wb.parity_data(con)
        rows = [j for j in queue.parity_attempts(data, "brine", spec["revision"])
                if not j.get("direct") and all(j["spec"].get(k) == spec[k] for k in ("branch", "checkout", "scope"))]
    if not rows and build:
        queue.run(build=spec)
        return full(spec)
    require(rows and not any(j["state"] in queue.PENDING for j in rows), "Missing or pending Full Brine check")
    job = rows[0]
    require(job["state"] == "PASS" and job["spec"]["kind"] == "parity" and
            job["spec"]["targets"] == spec["targets"] and set(job["artifacts"]) == set(spec["targets"]),
            "Latest Full Brine build is incomplete or failed")
    run = next(r for r in data["jobs"] if r["id"] == job["attempt"])
    require(all(run[k] == spec[k] for k in ("branch", "revision", "checkout", "targets"))
            and set(run["counts"]) == set(spec["targets"]), "Invalid Brine parity receipt")
    for item in job["artifacts"].values():
        source = queue.artifact_path(item["sha512"])
        require(source.resolve() == source and digest(source) == item["sha512"], "Changed Full archive")
    return job


def store(path, body):
    require(path.resolve() == path, "Redirected deployment file")
    if path.exists() and path.read_bytes() == body:
        return
    path.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(body)
    os.replace(tmp.name, path)


def prepare(root, revision, job):
    folder = root / "local/pack-deploy" / revision
    require(folder.resolve() == folder, "Redirected release snapshot")
    version = (root / "pack-client/version.txt").read_text().strip()
    require(re.fullmatch(r"\d+\.\d+\.\d+", version), "Invalid Brine version")
    clients, scripts = {}, {}
    for target, item in job["artifacts"].items():
        name = f"brine-{target}-{version}.jar"
        require(item["name"] == name, "Unexpected Brine archive")
        checksum = clients[name] = item["sha512"]
        body = queue.artifact_path(checksum).read_bytes()
        require(hashlib.sha512(body).hexdigest() == checksum, "Changed Brine archive")
        store(folder / "artifacts" / name, body)
        store(folder / "artifacts" / (name + ".sha512"), checksum.encode())
    for name in HOST_FILES:
        body = subprocess.check_output(["git", "show", revision + ":scripts/" + name], cwd=root)
        scripts[name] = hashlib.sha512(body).hexdigest()
        store(folder / "scripts" / name, body)
    record = dict(revision=revision, clients=clients, scripts=scripts)
    store(folder / "release.json", json.dumps(record, sort_keys=True).encode())
    return clients


def approved(db, revision, key, source):
    """Recheck the historical published snapshot without requiring main to stand still."""
    root = wb.HOME.parent / "brine"
    require(db.resolve() == wb.DB.resolve() and re.fullmatch("[0-9a-f]{40}", revision), "Unexpected Brine history")
    spec = dict(queue.request("brine", "main", "Full", True), revision=revision, dirty=None)
    job = full(spec)
    folder = root / "local/pack-deploy" / revision
    release = json.loads((folder / "release.json").read_bytes())
    require(job["id"] == key and folder.resolve() == folder and release["revision"] == revision
            and release["clients"].get(source.name) == digest(source)
            and set(release["scripts"]) == set(HOST_FILES), "Missing verified Brine companion")
    for name in HOST_FILES:
        path = folder / "scripts" / name
        body = subprocess.check_output(["git", "show", revision + ":scripts/" + name], cwd=root)
        require(path.resolve() == path and digest(path) == release["scripts"][name] == hashlib.sha512(body).hexdigest(),
                "Changed Brine companion")


def feature(key):
    """Stage one verified client and its host outside launcher roots for a private scripted trial."""
    with wb.database(True) as con:
        job = queue.lookup(con, key)
    spec = job["spec"]
    require(job["state"] == "PASS" and spec["kind"] == "parity" and spec["mod"] == "brine"
            and not spec["dirty"] and spec["branch"].startswith("feature/"), "Expected a clean Brine feature PASS")
    queue.assert_pinned(spec)
    target = "1.21.1-neoforge"
    item = job["artifacts"][target]
    require(re.fullmatch(r"brine-1\.21\.1-neoforge-\d+\.\d+\.\d+\.jar", item["name"]), "Unexpected client")
    body = queue.artifact_path(item["sha512"]).read_bytes()
    require(hashlib.sha512(body).hexdigest() == item["sha512"], "Changed Brine feature archive")
    root = Path(tempfile.mkdtemp(dir=wb.DATA, prefix="brine-playtest-"))
    profile = root / "Feature Playtest"
    store(profile / ".workbench-instance", key.encode())
    store(profile / "mods" / item["name"], body)
    for name in HOST_FILES:
        store(root / "scripts" / name, subprocess.check_output(
            ["git", "show", spec["revision"] + ":scripts/" + name], cwd=spec["checkout"]))
    queue.assert_pinned(spec)
    store(root / "profiles.json", json.dumps({"feature-" + key: str(profile)}).encode())
    print(root)


def main(action, revision):
    if action == "feature":
        return feature(revision)
    spec = queue.request("brine", "main", "Full", True)
    require(spec["revision"] == revision and not spec["dirty"], "Brine main changed")
    root = Path(spec["checkout"])
    job = full(spec, build=True)
    queue.assert_pinned(spec)
    if action == "check":
        print("Verified Full Brine main", revision, job["id"])
        return
    if action == "active":
        base = root / "local/pack-deploy"
        require((base / "installed.txt").read_text().strip() == revision and
                (base / revision / "release.json").is_file(), "Run Sync-Brine before manual packaging")
    require(action in ("active", "prepare") and subprocess.check_output(
        ["git", "rev-parse", "refs/remotes/origin/main"], cwd=root).decode().strip() == revision,
        "Expected published Brine main")
    clients = prepare(root, revision, job)
    queue.assert_pinned(spec)
    print(json.dumps(clients))


if __name__ == "__main__":
    main(*sys.argv[1:])
