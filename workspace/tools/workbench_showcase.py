"""Guarded, opt-in gameplay recordings and local marketing drafts. Audits never run a client."""
from bisect import bisect_right
import hashlib
import json
from pathlib import Path
import posixpath
import re
import shutil
import sqlite3
import subprocess
from urllib.parse import unquote, urlsplit
import uuid

import workbench as wb

TARGET = "26.3-fabric"
SCENES = {
    "hammer": {
        "throw-input": "Charge, release and recover the Hammer",
        "stair-outline": "Preview the staircase before mining",
        "powers": "Explore Hammer powers",
    },
    "builders-workshop": {
        "MaterialPreviewOnly": "Preview materials on the Brush Studio wall",
        "BoxOnly": "Frame the Paintbrush selection box",
    },
    "florafauna": {
        "onboarding": "Start the symbiote journey",
        "pods": "Watch living mining pods at work",
        "recovery": "Recover from a husk",
    },
    "frenchies": {
        "adventure": "See adventure outfits in context",
        "weather": "Watch the coat change with the weather",
        "delivery": "Follow a courier delivery",
        "couriermedia": "Film a parcel leaving and arriving at the bed, with the HUD hidden",
    },
}


def scenes(mod):
    return [dict(scene=key, description=value, target=TARGET,
                 command=f"python -B tools/workbench.py marketing record {mod} {key}")
            for key, value in SCENES[mod].items()]


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def takes(mod):
    """List recorded source material, including takes that have never been cut."""
    result = []
    for manifest in (wb.DATA / "showcase" / "takes").glob("*/take.json"):
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
            if data["mod"] != mod:
                continue
            frames = data["frames"]
            result.append(dict(take=manifest.parent.name, scene=data["scene"], revision=data["revision"],
                               phase=data.get("phase"), lastMs=frames[-1]["ms"], frames=len(frames),
                               recorded=manifest.stat().st_mtime, origin=data["origin"]))
        except (ValueError, OSError, KeyError, IndexError, TypeError):
            continue
    return sorted(result, key=lambda item: item["recorded"], reverse=True)


def inventory(result, media, files, git):
    """Use last asset edit as a review boundary for existing README art, never as capture provenance."""
    mod, folder, rev = result["mod"], result["checkout"], result["revision"]
    assets, changes = [], {}
    paths = set()
    for entry in media["references"]:
        url = urlsplit(entry["source"])
        path = posixpath.normpath(unquote(url.path))
        if not url.netloc and not url.scheme and path in files:
            paths.add(path)

    def inspect(path, base, **metadata):
        record = dict(path=path, base=base, **metadata)
        assets.append(record)
        if not base:
            record.update(status="UNKNOWN", reason="Historical footage without a verified capture revision.")
            return
        if base not in changes:
            try:
                if git(folder, "merge-base", base, rev).strip() != base:
                    raise ValueError("Different history")
                diff = git(folder, "diff", "--name-only", "--no-renames", "-z", base, rev)
                changes[base] = [p for p in diff.split("\0") if
                                 re.search(r"(^|/)src/(?!test|playtest|gametest|[^/]*playtest)", p, re.I)
                                 or p.endswith((".gradle", ".gradle.kts", ".accesswidener"))]
            except ValueError:
                changes[base] = None
        delta = changes[base]
        if delta is None:
            record.update(status="UNKNOWN", reason="Cannot compare this source to the selected revision.")
        elif delta:
            record.update(status="REVIEW", reason=f"{len(delta)} runtime paths changed. Check for outdated visuals.",
                          changedPaths=delta[:8])
        else:
            record.update(status="PASS", reason="No runtime path changes since the reference revision.")

    # Read the latest modification of all committed assets in a single history walk.
    if paths:
        history = git(folder, "--literal-pathspecs", "log", "--full-history", "--format=commit:%H",
                      "--name-only", rev, "--", *sorted(paths))
        bases = {}
        for line in history.splitlines():
            if line.startswith("commit:"):
                base = line[7:]
            elif line in paths:
                bases.setdefault(line, base)
        for path in sorted(paths):
            inspect(path, bases.get(path), kind="published")
    if wb.DB.is_file():
        try:
            with wb.database(readonly=True) as con:
                seen = set()
                for row in wb.rows(con, "showcase"):
                    key = (row["scene"], row["format"])
                    if row["mod"] != mod or key in seen:
                        continue
                    seen.add(key)
                    path = row["path"]
                    inspect(path, row["revision"], kind="draft", scene=row["scene"], sha256=row["sha256"],
                            take=row["take"], target=row["target"], start=row["start"], duration=row["duration"])
                    source = wb.DATA / path
                    if not source.is_file() or digest(source) != row["sha256"]:
                        assets[-1].update(status="UNKNOWN", reason="Local draft missing or checksum changed.")
        except (sqlite3.Error, OSError, KeyError) as error:
            assets.append(dict(path="Local drafts", status="UNKNOWN", reason=str(error)))
    pending = sum(a["status"] != "PASS" for a in assets)
    summary = f"{len(paths)} committed visuals · {len(assets)-len(paths)} local drafts · {pending} need a freshness check."
    return dict(summary=summary, scenes=scenes(mod), assets=assets, takes=takes(mod))


def new_dir(name):
    path = wb.DATA / "showcase" / name / uuid.uuid4().hex
    path.mkdir(parents=True)
    return path


def loaded(log, mod):
    text = log.read_text(encoding="utf-8", errors="replace")
    if ("Minecraft playtest: mouse capture blocked, window hidden" not in text
            or "SDL mouse capture and warping blocked" not in text or "Showcase recorder failed" in text):
        raise ValueError(f"Check the hidden guard and recorder in {log}")
    mods = dict(re.findall(r"^[ \t]*-[ \t]+([\w.-]+)[ \t]+([^\s(]\S*)", text, re.M))
    projects, _ = wb.catalog()
    present = {key for key in SCENES if projects[key]["modId"] in mods}
    if mods.get("minecraft") != "26.3" or "fabricloader" not in mods or present != {mod}:
        raise ValueError(f"Expected standalone {mod} on {TARGET} in {log}")
    return mods


def save_take(directory, mod, scene, revision, frames, log, **details):
    if (details.get("origin") == "scripted" and
            "Minecraft playtest: all sound muted" not in log.read_text(encoding="utf-8", errors="replace")):
        raise ValueError(f"Missing background audio guard in {log}")
    if not frames:
        raise ValueError(f"No recorded frames in {directory}")
    entries = [dict(ms=ms, file=path.relative_to(directory).as_posix(), sha256=digest(path))
               for ms, path in frames]
    data = dict(mod=mod, scene=scene, target=TARGET, revision=revision, loaded=loaded(log, mod),
                frames=entries, logSha256=digest(log), **details)
    shutil.copyfile(log, directory / "client.log")
    manifest = directory / "take.json"
    manifest.write_text(json.dumps(data, indent=2), encoding="utf-8")
    take = directory.name
    seconds = min(6, (entries[-1]["ms"] + 100) // 1000)
    cut = f"--duration {seconds}" if seconds and len(entries) > 1 else "--still"
    return dict(take=take, scene=scene, revision=revision, frames=len(entries), lastMs=entries[-1]["ms"],
                source=str(directory), render=f"python -B tools/workbench.py marketing render {take} --start 0 {cut}")


def courier_frames(root):
    """The Frenchies fixture samples one frame per tick during the two actions only."""
    source = root / "couriermedia"
    if (source / "phase-1.result").read_text(encoding="utf-8").strip() != "PASS":
        raise ValueError("Courier handoff did not pass")
    paths = []
    for shot, minimum, maximum in (("dispatch", 12, 42), ("handoff", 55, 55)):
        group = sorted((source / "screenshots").glob(f"courier-{shot}-*.png"))
        if not minimum <= len(group) <= maximum or any(
                path.name != f"courier-{shot}-{i:03}.png" or not path.stat().st_size
                or not path.resolve().is_relative_to(source.resolve()) for i, path in enumerate(group)):
            raise ValueError(f"Incomplete courier {shot} sequence in {source}")
        # The first framebuffer after each camera switch still shows the old position.
        switches = {0, 28} if shot == "handoff" else {0}
        paths.extend(path for i, path in enumerate(group) if i not in switches)
    dest = new_dir("takes")
    (dest / "frames").mkdir()
    frames = []
    for i, path in enumerate(paths):
        target = dest / "frames" / path.name
        shutil.copyfile(path, target)
        frames.append((round(i * 1000 / 15), target))
    return dest, frames


def record(mod, scene, checkout=None, offline=False, delay=0):
    import workbench_marketing as marketing
    if scene not in SCENES[mod]:
        raise ValueError(f"Choose a {mod} scene from {list(SCENES[mod])}")
    if scene == "couriermedia" and delay:
        raise ValueError("Courier capture follows the action automatically. Omit --delay.")
    result = marketing.report(mod, checkout)
    folder, revision = Path(result["checkout"]), result["revision"]
    if (not revision or result["status"] == "UNKNOWN" or TARGET not in result["targets"]
            or marketing.git(folder, "status", "--porcelain").strip()):
        raise ValueError("Choose a clean registered worktree supporting 26.3 Fabric")
    run = new_dir("runs")
    script = wb.HOME / "tools/playtest/showcase/Record-Scene.ps1"
    cmd = ["pwsh", "-NoProfile", "-File", str(script), "-Checkout", str(folder),
           "-Destination", str(run), "-Mod", mod, "-Scene", scene, "-Delay", str(delay)]
    if offline:
        cmd.append("-Offline")
    log = run / "runner.log"
    with log.open("wb") as out:
        proc = subprocess.run(cmd, stdout=out, stderr=subprocess.STDOUT)
    match = re.search(r"^(?:Test worlds, logs and results: |Disposable save, screenshots and log in )(.+)$",
                      log.read_text(encoding="utf-8", errors="replace"), re.M)
    if proc.returncode or not match:
        raise ValueError(f"Recording failed. Inspect {log}")
    root = Path(match[1].strip()).resolve()
    if not root.is_relative_to(folder):
        raise ValueError("Unexpected client output location")
    if (marketing.git(folder, "rev-parse", "HEAD").strip() != revision
            or marketing.git(folder, "status", "--porcelain").strip()):
        raise ValueError(f"Source changed during capture. Inspect {log}")
    if scene == "couriermedia":
        client = root / scene / "phase-1.log"
        loaded(client, mod)
        dest, frames = courier_frames(root)
        take = save_take(dest, mod, scene, revision, frames, client, phase=client.stem,
                         checkout=str(folder), command=cmd, origin="scripted", fps=15)
        return dict(takes=[take], runner=str(log))
    logs = sorted(root.rglob("phase-*.log")) if mod != "builders-workshop" else [root / "brush-studio.log"]
    groups = sorted(run.glob("frames-*"), key=lambda p: p.stat().st_ctime_ns)
    if not logs or len(groups) != len(logs):
        raise ValueError(f"Expected one guarded frame sequence per phase. Inspect {log} and {root}")
    takes = []
    for group, client in zip(groups, logs):
        dest = new_dir("takes")
        group.rename(dest / "frames")
        frames = sorted((int(p.stem[6:]), p) for p in (dest / "frames").glob("frame-*.png"))
        takes.append(save_take(dest, mod, scene, revision, frames, client, phase=client.stem,
                               checkout=str(folder), command=cmd, delay=delay, origin="scripted"))
    return dict(takes=takes, runner=str(log))


def import_frames(mod, scene, source, prefix, fps):
    """An earlier fixture may include uncommitted work. Keep its provenance separate."""
    root = Path(source).resolve(strict=True)
    if (not root.is_relative_to((wb.HOME / "evidence" / mod).resolve())
            or not re.fullmatch(r"[a-zA-Z0-9_-]+", prefix) or not re.fullmatch(r"[a-zA-Z0-9_-]+", scene)):
        raise ValueError("Choose a saved evidence folder for this mod and a simple scene name and file prefix")
    log = root / "phase-1.log"
    loaded(log, mod)
    files = sorted((root / "screenshots").glob(prefix + "-[0-9][0-9][0-9][0-9].png"))
    if not files or any(p.name != f"{prefix}-{i:04}.png" for i, p in enumerate(files)):
        raise ValueError("Expected a contiguous PNG series starting at 0000")
    dest = new_dir("takes")
    frames = []
    for i, path in enumerate(files):
        frame = dest / path.name
        shutil.copyfile(path, frame)
        frames.append((round(i * 1000 / fps), frame))
    return save_take(dest, mod, scene, None, frames, log, origin="archive", source=str(root), fps=fps)


def render(take, start=0, duration=6, still=False, width=640, ffmpeg=None, clip=False):
    if clip and still:
        raise ValueError("Choose a clip or a still")
    if (not re.fullmatch("[a-f0-9]{32}", take) or not 0 <= start < 3600
            or not 1 <= duration <= 30 or not 160 <= width <= 1920):
        raise ValueError("Choose a take ID, start time, 1–30 seconds and a width from 160 to 1920")
    folder = wb.DATA / "showcase" / "takes" / take
    data = json.loads((folder / "take.json").read_text(encoding="utf-8"))
    frames = data["frames"]
    times = [entry["ms"] for entry in frames]
    first = round(start * 1000)
    last = first if still else first + duration * 1000 - 100
    if first < times[0] or last > times[-1] + (0 if still else 100):
        raise ValueError(f"Choose a cut inside the recording ({times[-1]} ms)")
    if clip:
        width = 1280
        indexes = [bisect_right(times, first + round(i * 1000 / 30)) - 1 for i in range(duration * 30)]
    else:
        indexes = [bisect_right(times, ms) - 1 for ms in range(first, last + 1, 100)]
    if not still and len(set(indexes)) < 2:
        raise ValueError("The cut contains fewer than two recorded frames")
    paths = []
    for i in indexes:
        path = (folder / frames[i]["file"]).resolve(strict=True)
        if not path.is_relative_to(folder.resolve()) or digest(path) != frames[i]["sha256"]:
            raise ValueError("Source frame changed since capture")
        paths.append(path)
    dest = new_dir("drafts")
    ext = "png" if still else ("mp4" if clip else "gif")
    output = dest / ("preview." + ext)
    if still:
        shutil.copyfile(paths[0], output)
    else:
        tool = ffmpeg or shutil.which("ffmpeg") or wb.HOME / ".tools/showcase/ffmpeg.exe"
        if not Path(tool).is_file():
            raise ValueError("Install FFmpeg on PATH or specify --ffmpeg")
        # Feed only verified frames. Sample by time so low FPS and pauses retain their duration.
        filters = (f"scale=min({width}\\,iw):-1:flags=lanczos,split[a][b];"
                   "[a]palettegen=stats_mode=diff[p];[b][p]paletteuse=dither=sierra2_4a")
        encode = ["-filter_complex", filters, "-loop", "0"]
        if clip:
            encode = ["-vf", "scale=1280:720:force_original_aspect_ratio=decrease:flags=lanczos,"
                      "pad=1280:720:(ow-iw)/2:(oh-ih)/2,setsar=1", "-an", "-c:v", "libx264",
                      "-pix_fmt", "yuv420p", "-crf", "10", "-threads", "5"]
        cmd = [str(tool), "-v", "error", "-n", "-f", "image2pipe", "-framerate", "30" if clip else "10",
               "-c:v", "png", "-i", "pipe:0", *encode, str(output)]
        with subprocess.Popen(cmd, stdin=subprocess.PIPE) as proc:
            with proc.stdin as pipe:
                for path in paths:
                    with path.open("rb") as source:
                        shutil.copyfileobj(source, pipe)
            if proc.wait(timeout=120):
                raise ValueError("FFmpeg failed to encode the cut")
        subprocess.run([str(tool), "-v", "error", "-xerror", "-i", str(output), "-f", "null", "-"],
                       check=True, timeout=90)
    record = dict(mod=data["mod"], scene=data["scene"], target=data["target"], revision=data["revision"],
                  take=take, start=start, duration=0 if still else duration, format=ext,
                  frames=len(paths), uniqueFrames=len(set(indexes)), width=None if still else width,
                  path=output.relative_to(wb.DATA).as_posix(), sha256=digest(output))
    (dest / "draft.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
    with wb.database() as con:
        wb.append(con, "showcase", wb.now(), record)
    return dict(record, preview=str(output), review="Check framing, continuity, accuracy and alt text before use.")


def run(mode, **args):
    return {"scenes": scenes, "takes": takes, "record": record, "render": render, "import": import_frames}[mode](**args)


def register(commands):
    for name, help_text in (
        ("scenes", "List repeatable standalone scenes without launching a client"),
        ("takes", "Find recorded takes that can be trimmed without running the game again"),
        ("record", "Run a hidden 26.3 Fabric scene and save timestamped frames"),
        ("capture", "Alias for record using the same guarded client"),
        ("import", "Copy an earlier guarded PNG sequence as historical footage"),
        ("render", "Render a mod production or trim a recorded take"),
    ):
        parser = commands.add_parser(name, help=help_text)
        if name == "render":
            parser.add_argument("take", help="Standalone mod key or recorded take ID")
            parser.add_argument("--library", dest="library_root", type=Path)
            parser.add_argument("--output", type=Path)
            parser.add_argument("--checkout")
            parser.add_argument("--start", type=float, default=0, help="Seconds from the first recorded frame")
            parser.add_argument("--duration", type=int, default=6)
            parser.add_argument("--still", action="store_true")
            parser.add_argument("--clip", action="store_true", help="Silent 1280x720 MP4 at 30 fps for a production")
            parser.add_argument("--width", type=int, default=640)
            parser.add_argument("--ffmpeg", type=Path)
            continue
        parser.add_argument("mod", choices=SCENES)
        if name in ("scenes", "takes"):
            continue
        parser.add_argument("scene")
        if name in ("record", "capture"):
            parser.add_argument("--checkout")
            parser.add_argument("--offline", action="store_true")
            parser.add_argument("--delay", type=int, default=0, help="Wait 0–600 seconds after joining before recording")
        else:
            parser.add_argument("--source", required=True)
            parser.add_argument("--prefix", required=True)
            parser.add_argument("--fps", type=int, choices=range(1, 61), required=True, metavar="1..60")
