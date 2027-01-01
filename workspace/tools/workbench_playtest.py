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


def current(mod, branch):
    with wb.database(readonly=True) as con:
        row = next((f for f in wb.feature_history(con) if (f["mod"], f["branch"]) == (mod, branch)), None)
    require(row and row["stage"] == "review" and row.get("ask"), EXPIRED)
    return row["id"]


def latest(con):
    reviews = {}
    for event in wb.rows(con, "playtest"):
        reviews.setdefault(event["feature"], event)
    return reviews


def annotate(features, con):
    reviews = latest(con)
    for f in features:
        row = reviews.get(f.get("id"))
        if row and f["stage"] == "review" and f.get("ask"):
            f["playtest"] = (dict(key=row["id"], loader=row["loader"], barrel=row["barrel"])
                             if f.get("revision") == row["revision"] else dict(stale=True))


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


def review(source):
    with wb.database(readonly=True) as con:
        job = queue.lookup(con, source)
    spec = job["spec"]
    artifact = job.get("artifacts", {}).get(f"{GAME}-{LOADER}")
    require(job["kind"] == "parity" and job["state"] == "PASS" and not spec["dirty"] and artifact,
            "Choose a passing, clean 1.21.1 NeoForge parity job.")
    mod, branch = spec["mod"], spec["branch"]
    return dict(mod=mod, branch=branch, feature=current(mod, branch), source=source,
                revision=spec["revision"], digest=artifact["sha512"])


def build(mod, branch, revision, digest):
    project = ecosystem.registry(wb.HOME / "ecosystem.json")[0][mod]
    mod_id = project["modId"]
    require(mod_id in field_day.OWNED and branch.startswith("feature/"), STALE)
    checkout = queue.worktree(project, mod, branch)
    require(ecosystem.git(checkout, "rev-parse", "HEAD") == revision
            and not ecosystem.git(checkout, "status", "--porcelain"), STALE)
    mods = field_day.inventory(PROFILE, LOADER)
    name = mods.get(mod_id)
    require(name and name.startswith(f"{mod_id}-{GAME}-{LOADER}-"), STALE)
    jar = PROFILE / "mods" / name
    artifact = checkout / "versions" / f"{GAME}-{LOADER}" / "build/libs" / name
    require(library.available(jar) and artifact.is_file() and sync_jar.digest(jar) == digest
            and sync_jar.digest(artifact) == digest, STALE)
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


def checked_target(row, archive, startup):
    """Serialize against profile installers. Only explicit preparation may create a save."""
    mod, branch = row["mod"], row["branch"]
    require(current(mod, branch) == row["feature"], EXPIRED)
    key, version = instance()
    with sync_jar.profile_lock(PROFILE):
        pending = PROFILE / ".playtest-builds/quick-play.pending"
        require(not pending.exists() or (library.available(pending) and time.time() - pending.stat().st_mtime > 180), BUSY)
        require(not profile_activity.busy(PROFILE), BUSY)
        mod_id, jar = build(mod, branch, row["revision"], row["digest"])
        if archive is not None:
            recipe = fixtures.read_archive(archive)
            issues = list(fixtures.differences(recipe, f"{GAME}-{LOADER}", mod_id, jar, version))
            require(not issues, "Rebuild Field Day for this preview. " + ", ".join(issues))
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
                wb.append(con, "playtest", wb.now(), row, key=secrets.token_hex(16))
        if startup is not None:
            stream = startup.enter_context((PROFILE / "mods" / jar["name"]).open("rb"))
            require(hashlib.file_digest(stream, "sha512").hexdigest() == row["digest"], STALE)
            with wb.database(readonly=True) as con:
                require(latest(con)[row["feature"]]["id"] == row["id"], EXPIRED)
            pending.touch()
            startup.callback(pending.unlink, missing_ok=True)
            actions.quick_play(local, key, world.name)
        return world


def open_review(uri, launch=True):
    match = re.fullmatch(SCHEME + r"://playtest/([0-9a-f]{32})", uri)
    require(match, EXPIRED)
    with wb.database(readonly=True) as con:
        row = next((e for e in latest(con).values() if e["id"] == match[1]), None)
    require(row, EXPIRED)
    return handoff(row, launch=launch)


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
    check = commands.add_parser("check")
    check.add_argument("uri")
    opts = cli.parse_args(args)
    if opts.action == "register":
        register()
    elif opts.action == "check":
        print("Verified Quick Play target", open_review(opts.uri, launch=False).name)
    else:
        print("Prepared", handoff(review(opts.source), archive=opts.archive).name)
        wb.dashboard()


if __name__ == "__main__":
    main(sys.argv[1:])
