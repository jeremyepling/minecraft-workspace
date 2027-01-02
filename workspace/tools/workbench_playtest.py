"""Enroll a verified gameplay review locally. A browser can only reopen an enrolled review."""
import argparse
import contextlib
import ctypes
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import tempfile
import time
import zipfile

# The protocol runs pythonw in isolated mode, without the caller's working directory.
if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    sys.modules["workbench_playtest"] = sys.modules[__name__]

import ecosystem
from playtest import field_day, profile_activity, sync_jar, world_recipe
import workbench as wb
import workbench_fixtures as fixtures
import workbench_library as library
import workbench_queue as queue
import workbench_world_actions as actions

GAME, LOADER = "1.21.1", "neoforge"
TARGET = f"{GAME}-{LOADER}"
PROFILE = sync_jar.PREVIEW_PATH
PREVIEW_TITLES = (PROFILE.name, sync_jar.PREVIEW["title"])
SCHEME = "minecraft-workbench"
EXPIRED = "This playtest has expired. Refresh Workbench and use the current review."
STALE = "The preview no longer matches this build. Ask in the feature chat for a refreshed playtest."
BUSY = "The preview is busy or still starting. Close Minecraft and try again in a minute."
SAVE = "The dedicated practice save is missing, changed or in use. Close it or request a new copy."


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


def instance(*, legacy=False):
    app = Path(os.environ["APPDATA"]) / "ModrinthApp"
    require((app / "profiles").resolve() == PROFILE.parent and PROFILE.resolve() == PROFILE
            and not sync_jar.repair_directory(PROFILE)
            and library.available(PROFILE) and not (PROFILE / "install-journal.json").exists(), STALE)
    name, game, loader, version, key = library.modrinth(app / "app.db").get(
        PROFILE.name.casefold(), (None,) * 5)
    require(name in PREVIEW_TITLES and (game, loader) == (GAME, LOADER) and key
            and re.fullmatch(r"21\.1\.\d+", version or ""), STALE)
    if legacy:
        require(name == PROFILE.name, EXPIRED)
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
    raise Refused("Could not confirm practice opened. Check Modrinth and close the preview before retrying.")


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
    require(not issues, "Rebuild practice for this preview. " + ", ".join(issues))
    return recipe


def checked_target(row, archive, startup):
    """Serialize against profile installers. Only explicit preparation may create a save."""
    mod, branch = row["mod"], row["branch"]
    require(current(mod, branch) == row["feature"], EXPIRED)
    # Expire legacy links to the shared folder once the launcher name migrates.
    key, version = instance(legacy=True)
    with sync_jar.profile_lock(PROFILE):
        require(instance(legacy=True) == (key, version), EXPIRED)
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
        require(instance(legacy=True) == (key, version) and current(mod, branch) == row["feature"], EXPIRED)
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
    practice = re.fullmatch(SCHEME + r"://practice/([0-9a-f]{32})", uri)
    if practice:
        import workbench_practice as worlds
        row = worlds.lookup(practice[1])
        require(row["branch"] == "main", EXPIRED)
        return worlds.visit(row, launch=launch)
    match = re.fullmatch(SCHEME + r"://playtest/([0-9a-f]{32})", uri)
    require(match, EXPIRED)
    with wb.database(readonly=True) as con:
        row = next((e for e in wb.playtest_reviews(con).values() if e["id"] == match[1]), None)
    require(row, EXPIRED)
    if row.get("isolated"):
        import workbench_practice as worlds
        return worlds.visit(worlds.lookup(row["id"]), launch=launch)
    return handoff(row, launch=launch)


def deliver(source, ask, archive=None, runtime=None, exercise=None, *, required=False):
    from workbench_practice import handoff as isolated_handoff
    if source.startswith("submission-"):
        from workbench_pilot import early_build
        source = early_build(source)
    return isolated_handoff(source, ask, archive, runtime, exercise, required=required)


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
    delivery = commands.add_parser("handoff", help="Install, enroll and verify a gameplay review")
    delivery.add_argument("source", help="Passing parity queue ID or Full submission ID to run only its Iterate build")
    delivery.add_argument("--ask", required=True, help="What to try and expect. Optional invitation by default.")
    delivery.add_argument("--required", action="store_true", help="Request manual review that must be answered")
    delivery.add_argument("--exercise", help="Start equipped at this station ID")
    world = delivery.add_mutually_exclusive_group()
    world.add_argument("--archive", type=Path, help="Closed practice archive matching the artifact and installed loader")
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
            uri, world = deliver(opts.source, opts.ask, opts.archive, opts.runtime, opts.exercise, required=opts.required)
        except (OSError, ValueError, KeyError, RuntimeError, zipfile.BadZipFile, subprocess.CalledProcessError) as exc:
            cli.exit(1, f"Gameplay handoff blocked. {exc}\nResolve the issue above, then rerun handoff before reporting ready.\n")
        print("Playtest ready:", world.name, uri)


if __name__ == "__main__":
    main(sys.argv[1:])
