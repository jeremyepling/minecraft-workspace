"""Enroll a verified gameplay review locally. A browser can only reopen an enrolled review."""
import argparse
import contextlib
import ctypes
import hashlib
import io
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile

# The protocol runs pythonw in isolated mode, without the caller's working directory.
if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import ecosystem
from playtest import field_day, profile_activity, sync_jar, world_recipe
import workbench as wb
import workbench_fixtures as fixtures
import workbench_library as library
import workbench_queue as queue
import workbench_world_actions as actions

GAME, LOADER = "1.21.1", "neoforge"
TARGET = f"{GAME}-{LOADER}"
PROFILE = Path("C:/Minecraft/Modrinth/profiles/1.21.1 NeoForge")
SCHEME = "minecraft-workbench"
EXPIRED = "This playtest has expired. Refresh Workbench and use the current review."
STALE = "The preview no longer matches this build. Ask in the feature chat for a refreshed playtest."
BUSY = "The preview is busy or still starting. Close Minecraft and try again in a minute."
SAVE = "The dedicated Field Day save is missing, changed or in use. Close it or request a new copy."


class Refused(ValueError):
    pass


def require(ok, message):
    if not ok:
        raise Refused(message)


def tracked(mod, branch):
    with wb.database(readonly=True) as con:
        return next((f for f in wb.feature_history(con) if (f["mod"], f["branch"]) == (mod, branch)), None)


def current(mod, branch):
    row = tracked(mod, branch)
    require(row and row["stage"] == "review" and row.get("ask"), EXPIRED)
    return row["id"]


def instance():
    app = Path(os.environ["APPDATA"]) / "ModrinthApp"
    require((app / "profiles").resolve() == PROFILE.parent and PROFILE.resolve() == PROFILE
            and not sync_jar.repair_directory(PROFILE)
            and library.available(PROFILE) and not (PROFILE / "install-journal.json").exists(), STALE)
    name, game, loader, version, key = library.modrinth(app / "app.db").get(
        PROFILE.name.casefold(), (None,) * 5)
    require((name, game, loader) == (PROFILE.name, GAME, LOADER) and key
            and re.fullmatch(r"21\.1\.\d+", version or ""), STALE)
    return key, version


def candidate(source):
    with wb.database(readonly=True) as con:
        job = queue.lookup(con, source)
    spec = job["spec"]
    artifact = job.get("artifacts", {}).get(TARGET)
    require(job["kind"] == "parity" and job["state"] == "PASS" and not spec["dirty"] and artifact,
            "Choose a passing, clean 1.21.1 NeoForge parity job.")
    return dict(mod=spec["mod"], branch=spec["branch"], source=source,
                revision=spec["revision"], digest=artifact["sha512"]), artifact


def review(source):
    row, _ = candidate(source)
    return dict(row, feature=current(row["mod"], row["branch"]))


def feature_checkout(mod, branch, revision):
    project = ecosystem.registry(wb.HOME / "ecosystem.json")[0][mod]
    mod_id = project["modId"]
    require(mod_id in field_day.OWNED and branch.startswith("feature/"), STALE)
    checkout = queue.worktree(project, mod, branch)
    require(ecosystem.git(checkout, "rev-parse", "HEAD") == revision
            and not ecosystem.git(checkout, "status", "--porcelain"), STALE)
    return mod_id, checkout


def build(mod, branch, revision, digest):
    mod_id, _ = feature_checkout(mod, branch, revision)
    mods = field_day.inventory(PROFILE, LOADER)
    name = mods.get(mod_id)
    require(name and name.startswith(f"{mod_id}-{GAME}-{LOADER}-"), STALE)
    jar = PROFILE / "mods" / name
    require(library.available(jar) and sync_jar.digest(jar) == digest, STALE)
    with zipfile.ZipFile(jar) as z:
        require(sync_jar.targets_game(z, mod_id, GAME, LOADER), STALE)
    runtime = field_day.resolve(GAME, LOADER, mods, [mod_id])
    require(not runtime["providers"] and runtime["create"] == "none", STALE)
    return mod_id, dict(name=name, sha512=digest)


def fingerprint(recipe):
    return hashlib.sha256(json.dumps(recipe, sort_keys=True).encode()).hexdigest()


def validate_save(world, identity):
    require(world.resolve() == world and library.available(world)
            and all(library.available(world / f) for f in ("level.dat", "world-recipe.json", ".workbench"))
            and (world / ".workbench").read_text() == identity
            and library.metadata(world, bedrock=False)["saved"] == GAME, SAVE)
    # Never follow a redirected region, datapack or player directory on resume.
    for root, dirs, files in os.walk(world, onerror=lambda exc: require(False, SAVE)):
        require(all(library.available(Path(root) / n) for n in dirs + files), SAVE)


def wait_for_world(world):
    # Modrinth handles its URI asynchronously. Keep the Windows JAR handle through
    # startup so even queued sync workers cannot replace it before Java loads it.
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        try:
            with library.unlocked(world):
                pass
        except PermissionError:
            return
        time.sleep(2)
    raise Refused("Could not confirm Field Day opened. Check Modrinth and close the preview before retrying.")


def handoff(row, archive=None, launch=False):
    with contextlib.ExitStack() as startup:
        world = checked_target(row, archive, startup if launch else None)
        if launch:
            wait_for_world(world)
        return world


def idle(pending):
    require(not pending.exists() or (library.available(pending) and time.time() - pending.stat().st_mtime > 180), BUSY)
    require(not profile_activity.busy(PROFILE), BUSY)


def checked_recipe(archive, mod_id, jar, version):
    recipe = fixtures.read_archive(archive)
    issues = list(fixtures.differences(recipe, TARGET, mod_id, jar, version))
    require(not issues, "Rebuild Field Day for this preview. " + ", ".join(issues))
    return recipe


def checked_target(row, archive, startup):
    """Serialize against profile installers. Only explicit preparation may create a save."""
    mod, branch = row["mod"], row["branch"]
    require(current(mod, branch) == row["feature"], EXPIRED)
    key, version = instance()
    with sync_jar.profile_lock(PROFILE):
        pending = PROFILE / ".playtest-builds/quick-play.pending"
        idle(pending)
        mod_id, jar = build(mod, branch, row["revision"], row["digest"])
        if archive is not None:
            recipe = checked_recipe(archive, mod_id, jar, version)
            row.update(loader=version, instance=key, recipe=fingerprint(recipe),
                       barrel=recipe["kits"].get(mod_id, {}).get("x"))
        require((key, version) == (row["instance"], row["loader"]), STALE)
        identity = fingerprint([mod, branch, row["revision"], jar, version])
        saves = PROFILE / "saves"
        require(saves.resolve() == saves and library.available(saves), SAVE)
        world = saves / f"Workbench-{mod_id}-{row['revision'][:8]}-{identity[:12]}"
        if archive is not None and not world.exists():
            with tempfile.TemporaryDirectory(dir=pending.parent) as temp:
                copy = Path(temp) / "world"
                world_recipe.copy_world(archive, copy, GAME, LOADER, [mod_id])
                with (copy / ".workbench").open("x") as marker:
                    marker.write(identity)
                validate_save(copy, identity)
                require(fingerprint(json.loads((copy / "world-recipe.json").read_bytes())) == row["recipe"], SAVE)
                copy.rename(world)  # Windows rename fails if the destination appeared during preparation.
        validate_save(world, identity)
        with library.unlocked(world):
            require(fingerprint(json.loads((world / "world-recipe.json").read_bytes())) == row["recipe"], SAVE)
        local = Path(os.environ["LOCALAPPDATA"])
        require((local / "Modrinth App/Modrinth App.exe").is_file(), "Install Modrinth App on this PC.")
        require(instance() == (key, version) and current(mod, branch) == row["feature"], EXPIRED)
        if archive is not None:
            with wb.receipt_write() as con:
                row["id"] = wb.append(con, "playtest", wb.now(),
                                      {k: v for k, v in row.items() if k != "id"}, key=secrets.token_hex(16))
        if startup is not None:
            stream = startup.enter_context((PROFILE / "mods" / jar["name"]).open("rb"))
            require(hashlib.file_digest(stream, "sha512").hexdigest() == row["digest"], STALE)
            with wb.database(readonly=True) as con:
                require(wb.playtest_reviews(con)[row["feature"]]["id"] == row["id"], EXPIRED)
            pending.touch()
            startup.callback(pending.unlink, missing_ok=True)
            actions.quick_play(local, key, world.name)
        return world


def open_review(uri, launch=True):
    match = re.fullmatch(SCHEME + r"://playtest/([0-9a-f]{32})", uri)
    require(match, EXPIRED)
    with wb.database(readonly=True) as con:
        row = next((e for e in wb.playtest_reviews(con).values() if e["id"] == match[1]), None)
    require(row, EXPIRED)
    return handoff(row, launch=launch)


def deliver(source, ask, archive=None, runtime=None):
    """Finalize an explicitly requested preview from the immutable, passing artifact."""
    requested = time.time_ns() // 1_000_000
    require(ask.strip() and (archive is None) != (runtime is None),
            "Supply the gameplay request and either a closed archive or a standalone server runtime.")
    row, artifact = candidate(source)
    mod, branch, revision = row["mod"], row["branch"], row["revision"]
    mod_id, checkout = feature_checkout(mod, branch, revision)
    previous = tracked(mod, branch)
    require(previous and previous["stage"] in ("active", "review"),
            "Track or reopen this feature before preparing its gameplay review.")
    key, version = instance()
    register()
    name = artifact["name"]
    require(re.fullmatch(re.escape(f"{mod_id}-{TARGET}-") + r"[0-9A-Za-z][0-9A-Za-z.+_-]*\.jar", name),
            "Run parity again to archive a valid preview JAR.")
    cached = queue.artifact_path(row["digest"])
    require(cached.is_file(), "The parity JAR is missing. Run parity again to archive the preview JAR.")
    with tempfile.TemporaryDirectory() as scratch:
        jar = Path(scratch) / name
        shutil.copyfile(cached, jar)
        require(sync_jar.digest(jar) == row["digest"], "The parity JAR changed. Rerun parity before retrying.")
        with zipfile.ZipFile(jar) as z:
            require(sync_jar.read_mod_ids(z, LOADER) == {mod_id} and sync_jar.targets_game(z, mod_id, GAME, LOADER)
                    and sync_jar.pack_filename(jar, GAME, LOADER) == name,
                    "Run parity again to archive the correct 1.21.1 NeoForge JAR.")
        if runtime is not None:
            require((runtime / world_recipe.neoforge_args(version)).is_file(),
                    f"Supply a configured standalone NeoForge {version} runtime or a matching closed archive.")
            parent = wb.DATA / "playtest-worlds"
            parent.mkdir(exist_ok=True)
            archive = Path(tempfile.mkdtemp(prefix=f"{mod_id}-{revision[:8]}-", dir=parent)) / "Field Day.zip"
            subprocess.run(["pwsh", "-NoProfile", "-File", str(wb.HOME / "Build-WorkbenchPlaytestWorld.ps1"),
                            "-Runtime", str(runtime.resolve()), "-Archive", str(archive), "-Checkout", str(checkout),
                            "-ModId", mod_id, "-LoaderVersion", version, "-Jar", str(jar)], check=True)
        recipe = checked_recipe(archive, mod_id, artifact, version)
        if mod_id == "frenchies":
            stations = json.loads((checkout / "scripts/field_day/stations.json").read_bytes())
            require(stations["checks"] == recipe["checks"], "Rebuild Field Day with the current Frenchies stations.")
        with sync_jar.profile_lock(PROFILE):
            pending = PROFILE / ".playtest-builds"
            idle(pending / "quick-play.pending")
            require(not (pending / f"{mod_id}.pending.jar").exists(),
                    "A profile update is pending. Let it finish with Minecraft closed before retrying.")
            require(instance() == (key, version) and (tracked(mod, branch) or {}).get("id") == previous["id"], EXPIRED)
            feature_checkout(mod, branch, revision)
            order = pending / f"{mod_id}.requested"
            require(not order.exists() or int(order.read_text("ascii")) <= requested,
                    "A newer preview was installed. Confirm the intended revision before retrying.")
            with contextlib.redirect_stdout(io.StringIO()):
                sync_jar.replace_enrolled(LOADER, jar, PROFILE, {mod_id}, required_id=mod_id,
                                          minecraft=GAME, scheduled_retry=True)
            build(mod, branch, revision, row["digest"])
            sync_jar.write_marker(order, str(requested))
    if (previous["stage"], previous.get("ask"), previous.get("tip")) != ("review", ask, revision):
        previous = wb.track(mod, branch, stage="review", ask=ask, tip=revision, expected_event=previous["id"])
    row["feature"] = previous["id"]
    handoff(row, archive=archive)
    result = wb.dashboard()
    uri = SCHEME + "://playtest/" + row["id"]
    require(f'"key": "{row["id"]}"' in Path(result["path"]).read_text(encoding="utf-8"),
            "The Playtest button is missing. Check the current review and refresh the handoff.")
    return uri, open_review(uri, launch=False)


def register():
    """Install only this user's protocol, without replacing another handler."""
    import winreg
    exe = Path(sys.executable).with_name("pythonw.exe")
    require(exe.is_file(), "Install Python for Windows.")
    command = f'"{exe}" -I -B "{Path(__file__).resolve()}" open "%1"'
    path = "Software\\Classes\\" + SCHEME
    subkey = r"shell\open\command"
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_READ | winreg.KEY_WRITE) as root:
        if winreg.QueryInfoKey(root)[:2] != (0, 0):
            require(winreg.QueryValue(root, subkey) == command, "Another protocol handler is installed.")
        winreg.SetValueEx(root, "", 0, winreg.REG_SZ, "URL:Minecraft Workbench Playtest")
        winreg.SetValueEx(root, "URL Protocol", 0, winreg.REG_SZ, "")
        winreg.SetValue(root, subkey, winreg.REG_SZ, command)
        require(winreg.QueryValue(root, subkey) == command, "Protocol verification failed.")


def main(args):
    if args[:1] == ["open"]:
        try:
            require(len(args) == 2, EXPIRED)
            open_review(args[1])
            return
        except Refused as exc:
            message = str(exc)
        except Exception:
            message = "Could not verify the preview or world. Close Minecraft and request a refreshed playtest."
        ctypes.windll.user32.MessageBoxW(None, message, "Workbench playtest", 0x30)
        return
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="action", required=True)
    commands.add_parser("register")
    prepare = commands.add_parser("prepare")
    prepare.add_argument("source", help="Passing, clean parity queue ID for this feature")
    prepare.add_argument("archive", type=Path)
    delivery = commands.add_parser("handoff", help="Install, enroll and verify a gameplay review")
    delivery.add_argument("source", help="Passing, clean parity queue ID for this feature")
    delivery.add_argument("--ask", required=True, help="Gameplay action and expected result for the final review")
    world = delivery.add_mutually_exclusive_group(required=True)
    world.add_argument("--archive", type=Path, help="Closed Field Day archive matching the artifact and installed loader")
    world.add_argument("--runtime", type=Path, help="Standalone server template for the installed NeoForge patch")
    check = commands.add_parser("check")
    check.add_argument("uri")
    opts = cli.parse_args(args)
    if opts.action == "register":
        register()
    elif opts.action == "check":
        print("Verified Quick Play target", open_review(opts.uri, launch=False).name)
    elif opts.action == "handoff":
        try:
            uri, world = deliver(opts.source, opts.ask, opts.archive, opts.runtime)
        except (OSError, ValueError, KeyError, RuntimeError, zipfile.BadZipFile, subprocess.CalledProcessError) as exc:
            cli.exit(1, f"Gameplay handoff blocked. {exc}\nResolve the issue above, then rerun handoff before reporting ready.\n")
        print("Playtest ready:", world.name, uri)
    else:
        print("Prepared", handoff(review(opts.source), archive=opts.archive).name)
        wb.dashboard()


if __name__ == "__main__":
    main(sys.argv[1:])
