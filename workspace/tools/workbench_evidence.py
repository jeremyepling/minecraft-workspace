"""Local evidence adapters for repeatable save and rendering checks."""
import csv
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import struct
import statistics
import subprocess
import zipfile

import workbench as wb
import workbench_queue as queue

TARGET = "1.21.1-neoforge"
PROVIDERS = {"create", "sophisticatedbackpacks", "sophisticatedcore", "waystones", "balm", "farmersdelight"}
FIELDS = "tick,issued,entities,chunks,forced,tickets,mean_ms,p95_ms,max_ms".split(",")


def digest(path, algorithm="sha256"):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, algorithm).hexdigest()


def record(kind, data, identity=None):
    payload = json.dumps(data, sort_keys=True)
    key = kind + "-" + (identity or hashlib.sha256(payload.encode()).hexdigest()[:32])
    with wb.database() as con:
        wb.append(con, kind, wb.now(), data, key)
        saved = con.execute("SELECT detail FROM events WHERE id=?", (key,)).fetchone()
        if saved["detail"] != payload:
            raise ValueError("Previously recorded evidence changed. Preserve it and run a new check.")
    return dict(data, id=key)


def lookup(con, kind, key):
    row = con.execute("SELECT detail FROM events WHERE id=? AND kind=?", (key, kind)).fetchone()
    if not row:
        raise ValueError(f"Unknown {kind} ID")
    return json.loads(row["detail"])


def samples(path, elapsed):
    with path.open(encoding="utf-8", newline="") as stream:
        rows = csv.DictReader(stream)
        if rows.fieldnames != FIELDS:
            raise ValueError("Unexpected Field Day timing columns")
        values = []
        for i, row in enumerate(rows, 1):
            if None in row or None in row.values() or int(row["tick"]) != 100*i or i > 800:
                raise ValueError("Incomplete or misaligned tick samples")
            if any(int(row[k]) < 0 for k in FIELDS[1:6]):
                raise ValueError("Invalid workload counters")
            mean, p95, peak = (float(row[k]) for k in FIELDS[-3:])
            if not all(math.isfinite(x) and 0 <= x <= peak for x in (mean, p95, peak)):
                raise ValueError("Invalid timing samples")
            values.append(mean)
    if not values or len(values) != elapsed // 100:
        raise ValueError("Missing tick samples")
    return values


def verify_restart(folder, recipe, version, ticks):
    """The owning server verifies actual identities, backpacks, owner access and item counts."""
    if not 200 <= ticks <= 72000 or int((folder / "endurance-ticks").read_text()) != ticks:
        raise ValueError("Unexpected endurance duration")
    if (folder / "phase").read_text().strip() != "2":
        raise ValueError("Expected a completed restart")
    world = folder / "server/world"
    if not (world / "level.dat").is_file() or json.loads((world / "world-recipe.json").read_bytes()) != recipe:
        raise ValueError("The run did not use the expected baseline recipe")
    if (recipe["minecraft"] != "1.21.1" or recipe["loader"] != "neoforge"
            or set(recipe["mods"]) != PROVIDERS | {"frenchies"}
            or recipe.get("stations", ["frenchies"]) != ["frenchies"]
            or (folder / "create-sha512").read_text().strip() != recipe["createSha512"]):
        raise ValueError("Wrong world, stations or providers")
    teams = [folder / f"team-{i}.nbt" for i in (1, 2)]
    if any(not p.stat().st_size for p in teams) or digest(teams[0]) == digest(teams[1]):
        raise ValueError("Expected distinct saved teams")
    patterns = [r"PASS saved batch (\d+) in flight after (\d+) ticks, first paused, second active, reunions=(\d+)",
                r"PASS (\d+) ticks, (\d+) deliveries per route, four original dogs and both packs, reunions=(\d+)"]
    phases, loaded = [], None
    for number, pattern in enumerate(patterns, 1):
        log, result, csv_path = [folder / f"phase-{number}.{suffix}" for suffix in ("log", "result", "csv")]
        outcome = result.read_text().strip()
        text = log.read_text(encoding="utf-8", errors="replace")
        entries = re.findall(r"(?m)^Field Day loaded (\w+) (\S+)$", text)
        actual = dict(entries)
        if ("BUILD SUCCESSFUL" not in text or len(entries) != len(actual)
                or actual.keys() != PROVIDERS | {"minecraft", "neoforge", "frenchies"}
                or actual["minecraft"] != recipe["minecraft"] or actual["neoforge"] != recipe["loaderVersion"]
                or actual["frenchies"] != version or (loaded and actual != loaded)):
            raise ValueError(f"Phase {number} runtime mismatch or unsuccessful build")
        loaded = actual
        for key in PROVIDERS:
            jars = [j.lower() for j in recipe["installedJars"] if j.lower().startswith(key + "-")]
            if len(jars) != 1 or not re.search(r"-" + re.escape(actual[key]) + r"(?:\.\d+)?\.jar$", jars[0]):
                raise ValueError(f"Loaded {key} differs from the archived provider")
        marker = re.fullmatch(pattern, outcome)
        if not marker:
            # Keep failed restores visible without forwarding arbitrary server text to MCP.
            reason = outcome.removeprefix("FAIL Field Day ")
            if (number != 2 or reason == outcome or not reason.startswith("java.lang.AssertionError: ")
                    or reason not in text.splitlines()):
                raise ValueError(f"Missing verified phase {number} assertion")
            detail = reason.removeprefix("java.lang.AssertionError: ")
            failure = (detail if re.fullmatch(r"Unexpected owned dog count \d+ at tick \d+", detail)
                       else "Field Day assertion failed after restart")
            break
        a, b, reunions = map(int, marker.groups())
        count, elapsed = (a, b) if number == 1 else (b, a)
        if elapsed < ticks or count < 1:
            raise ValueError("Incomplete workload")
        phases.append(dict(elapsed=elapsed, perRoute=count, reunions=reunions, meanMs=samples(csv_path, elapsed)))
    if (phases[0]["perRoute"] != int((folder / "issued").read_text())
            or len(phases) == 2 and phases[1]["perRoute"] < phases[0]["perRoute"]):
        raise ValueError("Saved batch and restored deliveries disagree")
    files = teams + [folder / f"phase-{i}.{suffix}" for i in (1, 2) for suffix in ("log", "csv", "result")]
    result = dict(loaded=loaded, phases=phases, hashes={p.name: digest(p) for p in files})
    exercise = folder / "exercise-catch-up"
    if exercise.is_file():
        result["hashes"][exercise.name] = digest(exercise)
        result["catchUpControl"] = True
        if len(phases) == 2:
            result["reunion"] = reunion(text)
    if len(phases) < 2:
        return dict(result, outcome="FAIL", failurePhase=2, failure=failure)
    return dict(result, outcome="PASS")


def reunion(log):
    """Match the live reunion to the very same follower and bounded absence."""
    arrival = re.search(r"Field Day exercised catch-up reunion ([0-9a-f-]{36}) at tick (\d+)", log)
    departures = re.findall(r"Field Day catch-up would fail previous check: Unexpected owned dog count 3 "
                            r"at tick (\d+) dog=([0-9a-f-]{36})", log[:arrival.start()] if arrival else "")
    if not departures or departures[-1][1] != arrival[1] or not 0 < int(arrival[2]) - int(departures[-1][0]) <= 200:
        raise ValueError("Expected a verified catch-up and bounded reunion of the same follower")
    return dict(follower=arrival[1], absentTick=int(departures[-1][0]), returnedTick=int(arrival[2]))


def restart(run, branch, revision, archive_sha512, ticks, host):
    if not re.fullmatch("[0-9a-f]{32}", run) or not host.strip():
        raise ValueError("Supply a run ID and the host used for both phases")
    spec = queue.build_spec("frenchies", branch, "Full", False)
    if spec["revision"] != revision or spec["dirty"]:
        raise ValueError("Use the unchanged clean Frenchies checkout that ran the fixture")
    archive = wb.HOME / "manual-playtests/frenchies-field-day/Base-1.21.1.zip"
    if digest(archive, "sha512") != archive_sha512.lower():
        raise ValueError("The original Field Day archive changed")
    with zipfile.ZipFile(archive) as z:
        manifest, = [p for p in z.namelist() if p.endswith("/world-recipe.json")]
        recipe = json.loads(z.read(manifest))
    jar, = [j for j in recipe["installedJars"] if j.startswith("frenchies-")]
    original = re.fullmatch(r"frenchies-1\.21\.1-neoforge-(\d+\.\d+\.\d+)\.jar", jar)
    if not original:
        raise ValueError("Unknown Frenchies baseline version")
    checkout = Path(spec["checkout"])
    version = wb.ecosystem.properties(checkout / "gradle.properties")["mod_version"]
    folder = checkout / "versions" / TARGET / ".tmp/cargo-multiplayer" / run
    evidence = verify_restart(folder, recipe, version, ticks)
    queue.assert_pinned(spec)
    return record("restart", dict(mod="frenchies", target=TARGET, run=run, revision=revision, branch=branch,
                  host=host.strip().casefold(), ticks=ticks, archiveSha512=archive_sha512.lower(), baselineVersion=original[1],
                  scenario="field-day-catchup" if evidence.get("catchUpControl") else "field-day-endurance",
                  players=2, **evidence), run)


def distribution(values):
    ordered = sorted(values)
    return dict(n=len(values), medianMs=round(statistics.median(values), 5),
                p95Ms=round(ordered[math.ceil(.95 * len(values))-1], 5), maxMs=max(values))


def timing(before, after):
    with wb.database(readonly=True) as con:
        pair = [lookup(con, "restart", key) for key in (before, after)]
    a, b = pair
    if any(r["outcome"] != "PASS" or len(r["phases"]) != 2 for r in pair):
        raise ValueError("Timing requires two passing restarts")
    if any(r.get("scenario") in ("field-day-station", "field-day-two-player") for r in pair):
        raise ValueError("Station readbacks do not measure tick timings")
    if a["run"] == b["run"] or any(a[k] != b[k] for k in ("host", "scenario", "target", "ticks", "archiveSha512")):
        raise ValueError("Use distinct runs with matching machine, target, archive and duration")
    if any(a["loaded"][k] != b["loaded"][k] for k in a["loaded"] if k != "frenchies"):
        raise ValueError("Provider versions differ")
    # Ignore startup and variable settling time. Keep the two workloads separate.
    stop = a["ticks"] // 100
    if stop < 12:
        raise ValueError("Use at least 1200 ticks to retain ten windows after warmup")
    phases = []
    for i in (0, 1):
        left, right = [distribution(r["phases"][i]["meanMs"][2:stop]) for r in pair]
        phases.append(dict(phase=i+1, before=left, after=right,
                           deltaMedianMs=round(right["medianMs"]-left["medianMs"], 5)))
    return record("timing", dict(mod=a["mod"], target=a["target"], before=before, after=after,
                  revisions=[a["revision"], b["revision"]], phases=phases, host=a["host"],
                  workload=a["scenario"], metric="100-tick window means (ms), startup excluded"))


def capture(mod, target, scene, setup, label, source, revision=None):
    project = wb.catalog()[0].get(mod)
    if not project or project["kind"] != "mod" or target not in project["targets"]:
        raise ValueError("Expected a registered mod and target")
    if revision is not None and not re.fullmatch(r"[a-f0-9]{40}", revision):
        raise ValueError("Use the full source commit from the capture or omit --revision")
    if not all(s.strip() for s in (scene, setup, label)):
        raise ValueError("Identify the scene, camera and rendering setup, and source")
    root = (wb.HOME / "evidence" / mod).resolve()
    path = (root / source).resolve(strict=True)
    if not path.is_relative_to(root) or path.suffix.lower() != ".png" or path.stat().st_size > 64000000:
        raise ValueError("Choose a PNG inside this mod's evidence folder")
    with path.open("rb") as stream:
        header = stream.read(24)
    if len(header) != 24 or header[:16] != b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR":
        raise ValueError("Invalid PNG")
    width, height = struct.unpack(">II", header[16:])
    if not width or not height or width * height > 16_777_216:
        raise ValueError("Unsupported dimensions")
    checksum = digest(path)
    output = wb.DATA / "frames" / (checksum + ".png")
    output.parent.mkdir(parents=True, exist_ok=True)
    if not output.exists():
        with path.open("rb") as src, output.open("xb") as dst:
            shutil.copyfileobj(src, dst)
    if digest(output) != checksum:
        raise ValueError("Capture changed during import or stored copy is corrupt")
    return record("capture", dict(mod=mod, target=target, scene=scene, setup=setup, label=label, sha256=checksum,
                                  source=path.relative_to(root).as_posix(), width=width, height=height,
                                  **({"revision": revision} if revision else {})))


def visual(before, after, region=None, tolerance=8):
    with wb.database(readonly=True) as con:
        a, b = [lookup(con, "capture", key) for key in (before, after)]
    if any(a[k] != b[k] for k in ("mod", "target", "scene", "setup", "width", "height")):
        raise ValueError("Compare the same scene, setup, target and dimensions")
    x, y, w, h = region or [0, 0, a["width"], a["height"]]
    if (not 0 <= tolerance <= 255 or min(x,y) < 0 or min(w,h) < 1 or
            x+w > a["width"] or y+h > a["height"]):
        raise ValueError("Invalid pixel tolerance or region")
    files = []
    for shot in (a, b):
        if not re.fullmatch("[a-f0-9]{64}", shot["sha256"]):
            raise ValueError("Invalid capture identity")
        path = wb.DATA / "frames" / (shot["sha256"] + ".png")
        if digest(path) != shot["sha256"]:
            raise ValueError("Saved capture changed")
        files.append(path)
    values = subprocess.check_output(["java", "-Djava.awt.headless=true", str(wb.HOME / "tools/FrameDelta.java"),
                                      *map(str, [*files, x, y, w, h, tolerance])], text=True, timeout=40)
    count, peak, total = map(int, values.split())
    return record("visual", dict(mod=a["mod"], target=a["target"], scene=a["scene"], setup=a["setup"],
                  before=before, after=after, frames=[a,b], region=[x,y,w,h], tolerance=tolerance,
                  changed=count, pixels=w*h, percent=round(100*count/(w*h), 4),
                  maxDelta=peak, meanDelta=round(total/(w*h), 3), status="CHANGED" if count else "MATCH"))


def commands(sub):
    r = sub.add_parser("restart", help="Verify a completed private Frenchies Field Day endurance run")
    r.add_argument("run")
    r.add_argument("--branch", default="main")
    r.add_argument("--ticks", type=int, required=True)
    for flag in ("revision", "archive-sha512", "host"):
        r.add_argument("--" + flag, required=True)
    c = sub.add_parser("capture", help="Register a local evidence PNG")
    c.add_argument("mod")
    c.add_argument("target")
    c.add_argument("source")
    c.add_argument("--revision", help="Operator-supplied source commit, if known")
    for flag in ("scene", "setup", "label"):
        c.add_argument("--" + flag, required=True)
    for name in ("timing", "visual"):
        command = sub.add_parser(name)
        command.add_argument("before")
        command.add_argument("after")
        if name == "visual":
            command.add_argument("--region", nargs=4, type=int, metavar=("X", "Y", "WIDTH", "HEIGHT"))
            command.add_argument("--tolerance", type=int, default=8)
    return dict(restart=restart, timing=timing, capture=capture, visual=visual)
