"""Register isolated Modrinth practice instances without changing personal profiles."""
from contextlib import closing
import hashlib
import os
from pathlib import Path
import re
import shutil
import sqlite3
import tempfile
import time
import uuid

import workbench_library as library
import workbench_playtest as pt
from playtest import profile_activity, sync_jar

require = pt.require
UNSAFE = "Practice instance changed. Check Modrinth and prepare a clean instance."
SCHEMA = "Unsupported Modrinth installation. Check the local launcher schema before preparing practice."
MISSING_OPTIONS = "Missing Modrinth game options registration. Refresh this Practice World in Workbench."


def app():
    root = Path(os.environ["APPDATA"]) / "ModrinthApp"
    require((root / "profiles").resolve() == pt.PROFILE.parent and library.available(root / "app.db"), UNSAFE)
    return root


def db(mode="ro"):
    return closing(sqlite3.connect((app() / "app.db").as_uri() + "?mode=" + mode, uri=True, timeout=3))


def installed(con, name, *, by_title=False):
    field = "name" if by_title else "path"
    rows = con.execute(f"""SELECT i.path,i.name,i.id,i.install_stage,s.game_version,s.loader,s.loader_version,
                       s.source_kind,s.status,s.protocol_version,i.launcher_feature_version,i.update_channel
                       FROM instances i LEFT JOIN instance_content_sets s
                       ON i.applied_content_set_id=s.id AND s.instance_id=i.id
                       WHERE lower(rtrim(i.{field},' .'))=lower(?)""", (name,)).fetchall()
    require(len(rows) == 1, UNSAFE)
    path, title, key, stage, game, loader, version, *extra = rows[0]
    require((title if by_title else path) == name and stage == "installed" and key
            and (game, loader) == (pt.GAME, pt.LOADER) and re.fullmatch(r"21\.1\.\d+", version or "")
            and path and Path(path).name == path and path not in (".", "..") and ":" not in path, UNSAFE)
    require(con.execute("SELECT count(*) FROM instances WHERE lower(rtrim(path,' .'))=lower(?)",
                        (path,)).fetchone() == (1,), UNSAFE)
    return pt.PROFILE.parent / path, key, version, title, tuple(extra)


def safe(path):
    require(path.resolve() == path and library.available(path), UNSAFE)
    return path


def identity(row):
    # One immutable game directory per independent mod, branch and artifact.
    return pt.fingerprint([row[k] for k in ("mod", "branch", "digest", "loader")])


def display_name(row):
    label = "Practice World" if row["branch"] == "main" else "Feature Playtest"
    return label + " · " + row["name"] + " · " + identity(row)[:8]


def directory(row):
    return pt.PROFILE.parent / ("Workbench-" + row["mod"] + "-" + identity(row)[:16])


def preference_schema(con):
    for table, columns in (("sync_feature_settings", "feature globally_enabled new_instance_default"),
                           ("instance_sync_preferences", "instance_id feature enabled")):
        require([c[1] for c in con.execute(f"PRAGMA table_info({table})")] == columns.split()
                and not con.execute("SELECT 1 FROM sqlite_master WHERE type='trigger' AND tbl_name=?",
                                    (table,)).fetchone(), SCHEMA)


def check_options(con, key):
    # Even when settings sync is disabled, Modrinth records launcher overrides
    # against this parent row before it can start Minecraft.
    preference_schema(con)
    require(con.execute("SELECT 1 FROM instance_sync_preferences WHERE instance_id=? "
                        "AND feature='game_options'", (key,)).fetchone(), MISSING_OPTIONS)


def seed_preferences(con, key):
    """Match Modrinth's new instance defaults. Never overwrite an existing choice."""
    preference_schema(con)
    con.execute("""INSERT INTO instance_sync_preferences (instance_id, feature, enabled)
                   SELECT ?, feature, new_instance_default FROM sync_feature_settings
                   WHERE NOT EXISTS (SELECT 1 FROM instance_sync_preferences p
                                     WHERE p.instance_id=? AND p.feature=sync_feature_settings.feature)""",
                (key, key))
    check_options(con, key)


def register(row, jar, title):
    """Append only. Existing owned instances can receive missing preference rows."""
    profile = directory(row)
    marker = ".workbench-instance"
    if profile.exists():
        require(safe(safe(profile) / marker).read_text("ascii") == identity(row), UNSAFE)
        with db("rw") as con, con:
            con.execute("PRAGMA foreign_keys=ON")
            con.execute("BEGIN IMMEDIATE")
            key = instance(con, row)[1]
            seed_preferences(con, key)
            return key
    key, content = "local:" + str(uuid.uuid4()), "content-set:" + str(uuid.uuid4())
    with tempfile.TemporaryDirectory(dir=pt.PROFILE.parent) as folder:
        stage = Path(folder) / profile.name
        (stage / "mods").mkdir(parents=True)
        (stage / "saves").mkdir()
        (stage / marker).write_text(identity(row), encoding="ascii")
        shutil.copyfile(jar, stage / "mods" / row["jar"])
        require(sync_jar.digest(stage / "mods" / row["jar"]) == row["digest"], pt.STALE)
        with db("rw") as con, con:
            con.execute("PRAGMA foreign_keys=ON")
            con.execute("BEGIN IMMEDIATE")
            for table, columns in (
                ("instances", "id path applied_content_set_id install_stage launcher_feature_version update_channel "
                 "name icon_path created modified last_played submitted_time_played recent_time_played"),
                ("instance_content_sets", "id instance_id name source_kind status game_version protocol_version "
                 "loader loader_version created modified")):
                require([r[1] for r in con.execute(f"PRAGMA table_info({table})")] == columns.split()
                        and not con.execute("SELECT 1 FROM sqlite_master WHERE type='trigger' AND tbl_name=?",
                                            (table,)).fetchone(), SCHEMA)
            base, _, version, name, extra = installed(con, pt.PROFILE.name)
            require(safe(base) == pt.PROFILE and name in pt.PREVIEW_TITLES and version == row["loader"]
                    and extra == ("local", "available", 767, "migrated_launch_hooks", "release"), SCHEMA)
            require(not con.execute("SELECT 1 FROM instances WHERE lower(rtrim(path,' .'))=lower(?) "
                                    "OR lower(name)=lower(?)", (profile.name, title)).fetchone(), UNSAFE)
            stamp = int(time.time())
            con.execute("""INSERT INTO instances
                (id,path,applied_content_set_id,install_stage,launcher_feature_version,name,created,modified)
                VALUES (?,?,?,'installed',?,?,?,?)""", (key, profile.name, content, extra[3], title, stamp, stamp))
            seed_preferences(con, key)
            con.execute("""INSERT INTO instance_content_sets
                (id,instance_id,name,source_kind,status,game_version,protocol_version,loader,loader_version,created,modified)
                VALUES (?,?,'Default','local','available',?,767,?,?,?,?)""",
                        (content, key, pt.GAME, pt.LOADER, version, stamp, stamp))
            require(installed(con, profile.name)[:3] == (profile, key, version)
                    and not con.execute("PRAGMA foreign_key_check(instance_content_sets)").fetchone(), SCHEMA)
            require(not profile.exists(), UNSAFE)
            stage.rename(profile)  # Windows refuses a collision. Never replace a directory or adopt an orphan.
    return key


def instance(con, row):
    profile = directory(row)
    match, key, version, _, extra = installed(con, profile.name)
    require(safe(match) == profile and version == row["loader"] and extra[:3] == ("local", "available", 767)
            and key == row.get("instance", key)
            and safe(profile / ".workbench-instance").read_text("ascii") == identity(row), UNSAFE)
    return profile, key


def idle(profile):
    safe(profile)
    safe(profile / "mods")
    safe(profile / "saves")
    receipts = safe(profile / ".playtest-builds")
    pending = receipts / "quick-play.pending"
    require(not (profile / "install-journal.json").exists() and not any(receipts.glob("*.pending.jar"))
            and (not pending.exists() or time.time() - safe(pending).stat().st_mtime > 180)
            and not profile_activity.busy(profile), pt.BUSY)
    return pending


def check_jars(profile, expected, algorithm, held, *, mismatch=pt.STALE):
    mods = safe(profile / "mods")
    paths = {p.name: safe(p) for p in mods.iterdir() if p.suffix.lower() == ".jar"}
    missing = sorted(expected.keys() - paths.keys())
    extra = sorted(paths.keys() - expected.keys())
    if missing or extra:
        detail = []
        if missing:
            detail.append("Expected " + ", ".join(missing[:2]))
        if extra:
            detail.append("Unexpected " + ", ".join(extra[:2]))
        raise pt.Refused(mismatch + " " + ". ".join(detail) + ".")
    for name, path in paths.items():
        stream = held.enter_context(path.open("rb"))
        require(hashlib.file_digest(stream, algorithm).hexdigest() == expected[name],
                mismatch + " File contents changed for " + name + ".")
    require(set(paths) == {p.name for p in mods.iterdir() if p.suffix.lower() == ".jar"}, mismatch)


def world_files(world):
    safe(world)
    with library.unlocked(world):
        for folder, dirs, files in os.walk(world, onerror=lambda _: require(False, pt.SAVE)):
            for name in dirs + files:
                safe(Path(folder) / name)
        data = library.nbt(world / "level.dat")
        require(data.get("Version", {}).get("Name") == pt.GAME and data.get("GameType") == 1, pt.SAVE)


def packs(world):
    root = safe(world / "datapacks")
    return pt.fingerprint({p.relative_to(root).as_posix(): hashlib.sha256(safe(p).read_bytes()).hexdigest()
                           for p in sorted(root.rglob("*")) if p.is_file()})


def quick_play(key, world, pending, launch):
    local = Path(os.environ["LOCALAPPDATA"])
    require((local / "Modrinth App/Modrinth App.exe").is_file(), "Install Modrinth App on this PC.")
    if launch:
        pending.touch()
        try:
            pt.actions.quick_play(local, key, world.name)
            pt.wait_for_world(world)
        finally:
            pending.unlink(missing_ok=True)
    return world
