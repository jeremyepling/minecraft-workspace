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
        rows = [j for j in wb.queue_rows(con) if j["mod"] == "brine" and
                all(j["spec"].get(k) == spec[k] for k in ("branch", "revision", "checkout", "scope"))
                and j["state"] != "CANCELLED" and not j["spec"]["dirty"]]
    if not rows and build:
        queue.run(build=spec)
        return full(spec)
    require(rows and not any(j["state"] in queue.PENDING for j in rows), "Missing or pending Full Brine check")
    job = rows[0]
    require(job["state"] == "PASS" and job["spec"]["kind"] == "parity" and
            job["spec"]["targets"] == spec["targets"] and set(job["artifacts"]) == set(spec["targets"]),
            "Latest Full Brine build is incomplete or failed")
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
    require(action == "prepare" and subprocess.check_output(
        ["git", "rev-parse", "refs/remotes/origin/main"], cwd=root).decode().strip() == revision,
        "Expected published Brine main")
    clients = prepare(root, revision, job)
    queue.assert_pinned(spec)
    print(json.dumps(clients))


if __name__ == "__main__":
    main(*sys.argv[1:])
