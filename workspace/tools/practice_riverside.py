"""Pack-only handoff. The exporter belongs to Riverside. The URI cannot invoke it."""
from contextlib import ExitStack
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

import ecosystem
import practice_profiles as profiles
from playtest import riverside_delivery as delivery, sync_jar
import workbench as wb
import workbench_playtest as pt

NAME = "Riverside Industrial Yard"
MISSING = "Riverside practice is missing. Prepare it from verified Riverside main."
MISMATCH = "Riverside does not match the verified pack. Check the installed release, then refresh Practice Worlds."


def pinned():
    repo = wb.HOME.parent / "riverside"
    revision = ecosystem.git(repo, "rev-parse", "HEAD")
    pt.require(ecosystem.git(repo, "branch", "--show-current") == "main"
               and revision == ecosystem.git(repo, "rev-parse", "origin/main")
               and not ecosystem.git(repo, "status", "--porcelain"), MISMATCH)
    path = profiles.safe(repo / "riverside/pack.json")
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    manifest = json.loads(raw)
    delivery.pins(manifest)
    pt.require(manifest["loader"] == "neoforge-21.1.268", MISMATCH)
    pins = {r["name"]: r["sha256"] for r in manifest["mods"]}
    pt.require(len(pins) == len(manifest["mods"]) and all(
        Path(k).name == k and k.endswith(".jar") and re.fullmatch("[a-f0-9]{64}", v)
        for k, v in pins.items()), MISMATCH)
    with profiles.db() as con:
        profile, key, version, _, _ = profiles.installed(con, delivery.NAME, by_title=True)
    pt.require(manifest["loader"] == "neoforge-" + version and profile != pt.PROFILE, MISMATCH)
    profiles.safe(profile)
    row = dict(mod="riverside", branch="main", revision=revision, instance=key, loader=version,
               identity=digest, name=NAME, pack=True)
    return repo, profile, pins, row


def validate(world, row):
    profiles.world_files(world)
    marker = json.loads(profiles.safe(world / "workbench-practice.json").read_bytes())
    stations = marker.get("stations") if isinstance(marker, dict) else None
    pt.require(marker == dict(schema=1, mod="riverside", packSha256=row["identity"], game=pt.GAME,
                              loader="neoforge-" + row["loader"], name=NAME, stations=stations)
               and type(marker["schema"]) is int and isinstance(stations, list) and stations
               and all(isinstance(s, str) and s.strip() and len(s) <= 100 for s in stations), MISSING)
    return stations


def visit(enrolled=None, *, launch=False, prepare=False):
    repo, profile, pins, row = pinned()
    world = profile / "saves" / ("Workbench-riverside-" + row["identity"][:12])
    if enrolled is not None:
        pt.require(all(enrolled[k] == v for k, v in row.items()), MISMATCH)
    if prepare and not world.exists():
        pt.require(enrolled is None and not launch, MISSING)
        exporter = repo / "riverside/practice/export.py"
        pt.require(exporter.is_file() and profiles.safe(exporter)
                   and ecosystem.git(repo, "ls-files", "--", "riverside/practice/export.py")
                   == "riverside/practice/export.py", MISSING)
        # A passing project check and the exact published tree are both required before executing code.
        delivery.checked_job(wb.DB, row["revision"], row["identity"])
        with sync_jar.profile_lock(profile), ExitStack() as held:
            profiles.idle(profile)
            profiles.check_jars(profile, pins, "sha256", held, mismatch=MISMATCH)
        pt.require(pinned()[3] == row, MISMATCH)
        subprocess.run([sys.executable, "-B", "riverside/practice/export.py", "--prepare"], cwd=repo,
                       check=True, timeout=1800)
    with sync_jar.profile_lock(profile), ExitStack() as held:
        pending = profiles.idle(profile)
        pt.require(world.is_dir(), MISSING)
        profiles.check_jars(profile, pins, "sha256", held, mismatch=MISMATCH)
        stations = validate(world, row)
        pt.require(pinned()[3] == row, MISMATCH)
        if enrolled is not None:
            pt.require(stations == enrolled["stations"], MISSING)
            return profiles.quick_play(row["instance"], world, pending, launch)
        return dict(row, stations=stations)
