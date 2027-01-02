"""Reconcile Integration Preview against local verified archives, never loose build outputs."""
import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import tempfile
import time
from zipfile import BadZipFile, ZipFile

import ecosystem
import practice_profiles as profiles
import workbench as wb
import workbench_playtest as pt
import workbench_queue as queue
import workbench_projects as projects
from playtest import profile_activity, sync_jar as jars

require = pt.require
POLICY = jars.PREVIEW
TARGET = POLICY["target"]
PROJECTS = {p["key"]: p for p in jars._PROJECTS if p["key"] in POLICY["projects"]}
ERRORS = (ValueError, OSError, RuntimeError, TypeError, KeyError, BadZipFile, sqlite3.Error, subprocess.SubprocessError)


@dataclass(frozen=True)
class Build:
    mod: str
    revision: str
    job: str
    source: Path
    name: str
    digest: str


def head(project):
    root = wb.HOME.parent / project["checkout"]
    branch = project["branch"]
    require(root.resolve(strict=True) == root and project["profiles"] and
            branch == ("playtest" if project["key"] == "wands" else "main"), "Unexpected checkout")
    def git(*args):
        return subprocess.check_output(["git", "--no-optional-locks", *args], cwd=root, timeout=10,
                                       stderr=subprocess.DEVNULL).decode().strip()
    revision = git("rev-parse", "--verify", "refs/remotes/origin/" + branch)
    require(git("remote", "get-url", "origin") == f"https://github.com/{project['repository']}.git",
            "Wrong integration repository")
    lines = git("status", "--porcelain=v2", "--branch", "--untracked-files=normal").splitlines()
    require(re.fullmatch("[a-f0-9]{40}", revision) and f"# branch.oid {revision}" in lines and
            f"# branch.head {branch}" in lines and all(line.startswith("# ") for line in lines),
            f"Waiting for clean published {branch}")
    return root, revision


def latest(project, revision):
    # Latest attempt wins, including in-progress and failed attempts. Never search
    # backwards for a convenient PASS or treat a Gradle notification as proof.
    with wb.database(True) as con:
        key = project["key"]
        if key == "wands":
            attempts = (job for job in wb.queue_rows(con) if job["kind"] == "project" and job["mod"] == key
                        and job["spec"]["revision"] == revision and job["state"] != "CANCELLED")
        else:
            data = wb.parity_data(con)
            from workbench_prose import preview_source
            source = preview_source(wb.HOME.parent / project["checkout"], revision, key, TARGET, data)
            attempts = queue.parity_attempts(data, key, source)
            for job in attempts:
                if job["state"] == "PASS" and not job.get("direct"):
                    run = next(r for r in data["jobs"] if r["id"] == job["attempt"])
                    if (any(run[k] != job["spec"][k] for k in ("branch", "checkout", "revision", "targets"))
                            or set(run["counts"]) != set(run["targets"])):
                        job["state"] = "INVALID"
        for job in sorted(attempts, key=lambda item: item["state"] in queue.PENDING, reverse=True):
            spec = job["spec"]
            if spec["branch"] != project["branch"] or TARGET not in spec["targets"]:
                continue
            if key == "brine" and spec["scope"] != "Full":
                continue
            if job.get("direct") and job["state"] == "PASS":
                require(Path(spec["checkout"]) == wb.HOME.parent / project["checkout"], "Wrong direct checkout")
                require(spec["dirty"] is False and spec["scope"] in ("Full", "Iterate"), "Invalid direct build")
                if not job["artifacts"] and (spec["scope"] == "Iterate" or key == "brine"):
                    return None  # Direct checks without a sealed archive need one queued verification.
                require(set(spec["counts"]) == set(spec["targets"]), "Unexpected test receipt")
                job["spec"] = dict(spec, kind="parity", modId=project["modId"], dirty=None)
            if key == "wands" and job["state"] == "PASS" and not job.get("artifacts"):
                # Older project checks only attested task completion.
                return None
            return job


def candidate(key, *, verify=False, deploying=None):
    project = PROJECTS[key]
    root, revision = head(project)
    job = latest(project, revision)
    if job is None and verify:
        spec = queue.request(key, project["branch"], "Full" if key in ("wands", "brine") else "Iterate", True)
        require(not spec["dirty"] and spec["revision"] == revision and Path(spec["checkout"]) == root
                and head(project) == (root, revision), "Build inputs changed")
        queue.run(build=spec)
        return candidate(key, deploying=deploying)
    require(job and job["state"] == "PASS", "Waiting for a passing build" if not job else
            f"Latest build {job['id']} is {job['state']}")
    spec = job["spec"]
    mod = project["modId"]
    require(spec["mod"] == key and spec["kind"] == job["kind"] and spec["dirty"] is None
            and Path(spec["checkout"]) == root and spec["scope"] in ("Full", "Iterate"), "Wrong build inputs")
    if key == "wands":
        require(job.get("projectChecks") == spec["targets"] == projects.CHECKS[key]
                and spec["scope"] == "Full", "Incomplete Wands checks")
    else:
        require(spec["modId"] == mod and set(job["artifacts"]) == set(spec["targets"]), "Incomplete parity")
    item = job["artifacts"][TARGET]
    name, checksum = item["name"], item["sha512"]
    require(re.fullmatch(r"[\w.+-]+\.jar", name), "Unexpected artifact name")
    source = queue.artifact_path(checksum)
    if key == "brine":
        # Sync-Brine can present the new published snapshot before switching hosts.
        # An independent catch-up may only use the already active host revision.
        base = root / "local/pack-deploy"
        archive = base / revision / "artifacts" / name
        require((deploying == archive if deploying else
                 (base / "installed.txt").read_text().strip() == revision) and
                Path(str(archive) + ".sha512").read_text().strip().lower() == checksum and
                archive.resolve() == archive and jars.digest(archive) == checksum, "Waiting for Brine deployment")
    require(source.resolve() == source and jars.digest(source) == checksum, "Changed build archive")
    return Build(mod, spec["revision"], job["id"], source, name, checksum)


def validate(build, source):
    require(jars.digest(source) == build.digest, "Build changed during staging")
    with ZipFile(source) as jar:
        require(jars.read_mod_ids(jar, pt.LOADER) == {build.mod} and "fabric.mod.json" not in jar.namelist()
                and not jar.testzip(), "Wrong mod, loader or corrupt build")
        if build.mod == "wands":
            require(re.fullmatch(r"BuildingWands_.+_neoforge_1\.21\.1\.jar", build.name), "Wrong Wands target")
        else:
            require(jars.targets_game(jar, build.mod, pt.GAME, pt.LOADER)
                    and jars.pack_filename(source, pt.GAME, pt.LOADER) == build.name, "Wrong target or filename")
            ecosystem.validate_standalone_jar(source, build.mod, TARGET)
        if build.mod == "florafauna":
            require("assets/florafauna/blockstates/storage_anchor.json" in jar.namelist(), "Missing generated assets")


def instance(con):
    path, key, version, title, extra = profiles.installed(con, pt.PROFILE.name)
    require(profiles.safe(path) == pt.PROFILE and title in pt.PREVIEW_TITLES and
            extra[:3] == ("local", "available", 767) and not jars.repair_directory(path)
            and not (path / ".workbench-instance").exists(), "Unexpected Integration Preview instance")
    profiles.safe(path / "mods")
    profiles.check_options(con, key)
    return key, title, version


def idle():
    path = pt.PROFILE
    with profiles.db() as con:
        identity = instance(con)
    pending = path / ".playtest-builds/quick-play.pending"
    require(not (path / "install-journal.json").exists() and
            (not pending.exists() or time.time() - profiles.safe(pending).stat().st_mtime > 180)
            and not profile_activity.busy(path), pt.BUSY)
    return identity


def installed(build):
    mods = pt.PROFILE / "mods"
    enabled = []
    for path in mods.iterdir():
        if not path.name.lower().endswith((".jar", ".jar.disabled")):
            continue
        ids = jars.mod_ids(profiles.safe(path), pt.LOADER)
        if build.mod in ids or (build.mod == "brine" and jars.LEGACY_BRINE_MOD_ID in ids):
            require(ids == {build.mod} and path.suffix.lower() == ".jar", "Disabled or ambiguous mod")
            enabled.append(path)
    require(len(enabled) == 1, "Expected exactly one enabled " + build.mod)
    current = enabled[0]
    target = mods / build.name
    require(current == target or not target.exists(), "Filename collision")
    return current, jars.digest(current)


def update(key, build, *, apply=False, deploying=None):
    profile = pt.PROFILE
    receipts = profile / ".playtest-builds"
    marker = receipts / (build.mod + ".sha512")
    current, previous = installed(build)
    target = current.with_name(build.name)
    change = current != target or previous != build.digest
    pending = [receipts / (build.mod + ".pending." + ext) for ext in ("jar", "json", "name")]
    if not change and marker.is_file() and profiles.safe(marker).read_text().strip().lower() == build.digest \
            and not any(p.exists() for p in pending):
        validate(build, current)
        return "current"
    if not apply:
        validate(build, build.source)
        return "would update" if change else "would reconcile receipts"
    with tempfile.TemporaryDirectory(dir=receipts) as scratch:
        staged = Path(scratch) / build.name
        shutil.copyfile(build.source, staged)
        validate(build, staged)
        if change:
            backup = Path(tempfile.mkdtemp(prefix="backup-" + build.mod + "-", dir=receipts)) / current.name
            shutil.copyfile(current, backup)
            require(jars.digest(backup) == previous, "Installed build changed during backup")
        old = profiles.safe(marker).read_text("ascii") if marker.exists() else None
        # Re-read activity, destination, branch and latest receipt at the commit boundary.
        require(candidate(key, deploying=deploying) == build and installed(build) == (current, previous),
                "Build or destination superseded")
        idle()
        if change:
            jars.install(staged, current, target)
        try:
            require(installed(build) == (target, build.digest), "Installed bytes do not match")
            jars.write_marker(marker, build.digest)
            for path in pending:
                path.unlink(missing_ok=True)
        except BaseException:
            if change:
                jars.install(backup, target, current)
            if old is None:
                marker.unlink(missing_ok=True)
            else:
                jars.write_marker(marker, old)
            raise
    return "updated" if change else "reconciled"


def reconcile(key, *, apply=False, verify=False, deploying=None):
    build = candidate(key, verify=verify, deploying=deploying)
    if apply:
        with jars.profile_lock(pt.PROFILE):
            idle()
            require(candidate(key, deploying=deploying) == build, "Build superseded")
            result = update(key, build, apply=True, deploying=deploying)
    else:
        result = update(key, build)
    return dict(result=result, revision=build.revision, job=build.job, name=build.name, sha512=build.digest)


def deploy_brine(path, source):
    require(path.resolve() == pt.PROFILE, "Unknown Integration Preview directory")
    try:
        return reconcile("brine", apply=True, deploying=source)
    except ERRORS as exc:
        raise jars.ProfilePending(f"Integration Preview pending: {exc}") from exc


def rename():
    with jars.profile_lock(pt.PROFILE):
        key, title, _ = idle()
        with profiles.db("rw") as con, con:
            con.execute("BEGIN IMMEDIATE")
            require(instance(con)[:2] == (key, title) and not con.execute(
                "SELECT 1 FROM sqlite_master WHERE type='trigger' AND tbl_name='instances'").fetchone(),
                profiles.SCHEMA)
            require(not con.execute("SELECT 1 FROM instances WHERE lower(rtrim(name,' .'))=lower(?) AND id!=?",
                                    (POLICY["title"], key)).fetchone(), "Duplicate profile title")
            if title != POLICY["title"]:
                require(con.execute("UPDATE instances SET name=? WHERE id=? AND path=? AND name=?",
                                    (POLICY["title"], key, pt.PROFILE.name, title)).rowcount == 1, profiles.UNSAFE)
            require(instance(con)[:2] == (key, POLICY["title"]), profiles.UNSAFE)


def rename_isolated():
    # Only migrate known Workbench-generated names for marked isolated installs.
    # Personal names and pack instances are never eligible.
    with wb.database(True) as con:
        rows = {row["instance"]: row for kind in ("practice", "playtest") for row in wb.rows(con, kind)
                if row.get("isolated") and not row.get("pack") and row["mod"] in PROJECTS}
    for key, row in rows.items():
        profile = profiles.directory(row)
        if not profile.exists():
            continue
        old = row["name"] + (" · Main " if row["branch"] == "main" else " · Review ") + profiles.identity(row)[:8]
        title = profiles.display_name(row)
        with profiles.db() as con:
            if profiles.installed(con, profile.name)[3] != old:
                continue
            profiles.instance(con, row)
        with jars.profile_lock(profile), profiles.db("rw") as con, con:
            profiles.idle(profile)
            con.execute("BEGIN IMMEDIATE")
            require(profiles.instance(con, row) == (profile, key) and not con.execute(
                "SELECT 1 FROM sqlite_master WHERE type='trigger' AND tbl_name='instances'").fetchone(),
                profiles.SCHEMA)
            require(not con.execute("SELECT 1 FROM instances WHERE lower(rtrim(name,' .'))=lower(?)",
                                    (title,)).fetchone(), "Duplicate Workbench title")
            require(con.execute("UPDATE instances SET name=? WHERE id=? AND path=? AND name=?",
                                (title, key, profile.name, old)).rowcount == 1, profiles.UNSAFE)


def migrate_titles(requested):
    # An interrupted one-time rename should not strand a running Feature Playtest
    # or block verified updates to the independent shared instance.
    pending = wb.DATA / "integration-preview-rename.pending"
    if requested:
        jars.write_marker(pending, "1")
    if not pending.exists():
        return
    try:
        rename()
        rename_isolated()
        pending.unlink()
    except ERRORS as exc:
        return str(exc)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--scheduled", action="store_true")
    mode.add_argument("--rename", action="store_true")
    parser.add_argument("--mod", choices=PROJECTS)
    args = parser.parse_args()
    apply = args.apply or args.scheduled
    results = {}
    with queue.exclusive(wb.DATA / "integration-preview.lock") as owner:
        if not owner:
            print("Integration Preview upkeep already running")
            return
        waiting = migrate_titles(args.rename) if args.rename or args.scheduled else None
        try:
            _, title, loader = idle()
        except ERRORS as exc:
            if args.scheduled:
                jars.write_marker(wb.DATA / "integration-preview.json",
                                  json.dumps(dict(result="deferred", reason=str(exc))))
            parser.exit(75, str(exc) + "\n")
        checked = False
        for key in ([args.mod] if args.mod else PROJECTS):
            try:
                verify = apply and not checked and latest(PROJECTS[key], head(PROJECTS[key])[1]) is None
                checked |= verify
                results[key] = reconcile(key, apply=apply, verify=verify)
            except ERRORS as exc:
                results[key] = dict(result="deferred", reason=str(exc))
        report = dict(profile=title, loader=loader, projects=results)
        if waiting:
            report["renameDeferred"] = waiting
        text = json.dumps(report, indent=2)
        print(text)
        if args.scheduled:
            jars.write_marker(wb.DATA / "integration-preview.json", text)
    if waiting or any(row["result"] == "deferred" for row in results.values()):
        raise SystemExit(75)


if __name__ == "__main__":
    main()
