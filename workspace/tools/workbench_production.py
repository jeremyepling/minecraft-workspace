"""Produce reviewed 720p30 trailers from committed edit lists and private media."""
import json
import hashlib
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import uuid
import zipfile

import marketing_library as media
import workbench as wb


def template(mod, brief, palette):
    """Plan only. No filesystem or cloud access during a dashboard refresh."""
    edition = f"draft-{brief['revision'][:8]}"
    shots = brief["shots"][:5]
    script = [brief["title"], brief["direction"], ""]
    captions = {}
    for i, shot in enumerate(shots):
        captions[f"type{i}"] = dict(text=shot["caption"], position="bottom-left")
        script.extend([f"shot-{i+1}.mp4   {shot['caption']}", shot["action"], ""])
    films = []
    for suffix, seconds in (("Quick", 14), ("Adventure", 26)):
        frames, extra = divmod(30 * (seconds - 2), len(shots))
        cuts = [dict(clip=f"shot-{i+1}.mp4", start=0, frames=frames + int(i < extra), caption=f"type{i}")
                for i in range(len(shots))]
        cuts.append(dict(clip="end.mp4", start=0, frames=60, caption="title"))
        films.append(dict(name=f"{mod}-{suffix}", music=f"mix-{seconds}.m4a", cuts=cuts))
    recipe = dict(schema=1, title=brief["title"], mod=mod, edition=edition, target="26.3-fabric",
                  revision=brief["revision"], thumbnail="thumbnail.png",
                  palette=palette,
                  films=films, captions=captions, approved={}, sources={})
    return dict(recipe=recipe, script="\n".join(script))


def start(mod, brief):
    recipe = brief["starter"]["recipe"].copy()
    recipe["edition"] += "-" + uuid.uuid4().hex[:8]
    folder = wb.DATA / "productions" / mod / recipe["edition"]
    folder.mkdir(parents=True)
    (folder / "Script.txt").write_text(brief["starter"]["script"], encoding="utf-8")
    (folder / "draft.json").write_text(json.dumps(recipe, indent=2), encoding="utf-8")
    return dict(draft=str(folder), request=brief["request"], stage="Plan only, no recordings")


def index(mod, source, draft, ffmpeg=None):
    recipe = json.loads((draft / "draft.json").read_text(encoding="utf-8-sig"))
    if recipe.get("approved"):
        raise ValueError("Start a new draft without previous output approvals")
    folder = source.resolve(strict=True)
    names = {recipe["thumbnail"]}
    for film in recipe["films"]:
        names.add(film["music"])
        names.update(cut["clip"] for cut in film["cuts"])
    recipe["sources"] = {}
    for name in sorted(names):
        path = folder / media.key(name)
        if path.resolve().parent != folder or not path.is_file():
            raise ValueError(f"Missing local source: {name}")
        recipe["sources"][name] = media.digest(path)
    recipe["encoder"] = media.digest(ffmpeg or wb.HOME / ".tools/showcase/ffmpeg.exe")
    validate(recipe, mod)
    path = draft / "production.json"
    with path.open("x", encoding="utf-8") as out:
        json.dump(recipe, out, indent=2)
        out.write("\n")
    return dict(recipe=str(path), inputs=len(recipe["sources"]), approved=False)


def outputs(recipe):
    names = [recipe["thumbnail"], "Script.txt"]
    for film in recipe["films"]:
        names.extend([film["name"] + ext for ext in (".mp4", ".srt")])
    if len({media.key(n).lower() for n in names}) != len(names):
        raise ValueError("Duplicate output names")
    return names


def validate(recipe, mod):
    if not recipe["title"].strip() or len(recipe["title"].splitlines()) != 1:
        raise ValueError("Supply a single-line trailer title")
    if recipe["schema"] != 1 or recipe["mod"] != mod or not recipe["films"]:
        raise ValueError("Wrong production schema, mod or empty timeline")
    media.key(recipe["edition"])
    if not re.fullmatch("[0-9a-f]{40}", recipe["revision"]) or not recipe["target"]:
        raise ValueError("Identify the source commit and target")
    if not recipe["thumbnail"].endswith(".png"):
        raise ValueError("Supply a PNG thumbnail")
    for color in ("ink", "shade", "face", "edge", "rim", "drop"):
        if not re.fullmatch("[a-fA-F0-9]{6}", recipe["palette"][color]):
            raise ValueError("Use six-digit RGB colors")
    for label, data in recipe["captions"].items():
        if (not re.fullmatch("type[0-9]+", label) or not data["text"].strip()
                or len(data["text"].splitlines()) != 1 or data["position"] not in ("top-right", "bottom-left")):
            raise ValueError(f"Invalid caption {label}")
    used = {recipe["thumbnail"]}
    for film in recipe["films"]:
        media.key(film["name"])
        if not film["cuts"] or not film["music"].endswith(".m4a"):
            raise ValueError("Supply clips and a cut-length AAC mix in M4A")
        used.add(film["music"])
        for cut in film["cuts"]:
            used.add(cut["clip"])
            if (not cut["clip"].endswith(".mp4") or type(cut["start"]) is not int or cut["start"] < 0
                    or type(cut["frames"]) is not int or cut["frames"] < 1
                    or (cut["caption"] not in (None, "title") and cut["caption"] not in recipe["captions"])):
                raise ValueError("Invalid clip, frame range or caption")
    if used != set(recipe["sources"]) or len({media.key(n).lower() for n in used}) != len(used):
        raise ValueError("List exactly the referenced assets, with unique filenames")
    expected = set(outputs(recipe))
    if recipe["approved"] and set(recipe["approved"]) != expected:
        raise ValueError("Approval must cover the complete public package")
    if any(not re.fullmatch("[0-9a-f]{64}", h) for h in
           [recipe["encoder"], *recipe["sources"].values(), *recipe["approved"].values()]):
        raise ValueError("Expected SHA-256 digests")


def stamp(frame):
    seconds, ms = divmod(round(frame * 1000 / 30), 1000)
    return f"{seconds // 3600:02}:{seconds // 60 % 60:02}:{seconds % 60:02},{ms:03}"


def timeline(film):
    cues = []
    frame = 0
    for cut in film["cuts"]:
        label = cut["caption"]
        stop = frame + cut["frames"]
        if label and cues and cues[-1][0] == label and cues[-1][2] == frame:
            cues[-1][2] = stop
        elif label:
            cues.append([label, frame, stop])
        frame = stop
    return cues, frame


def render_film(tool, folder, cards, dest, recipe, film):
    # Sources are silent 1280x720 H.264 cuts. Preserve the approved AAC track losslessly.
    args = []
    filters = []
    for i, cut in enumerate(film["cuts"]):
        start = cut["start"]
        args.extend(["-f", "mov", "-i", folder / cut["clip"]])
        filters.append(f"[{i}:v]trim=start_frame={start}:end_frame={start + cut['frames']},"
                       f"setpts=PTS-STARTPTS,setsar=1[v{i}]")
    count = len(film["cuts"])
    filters.append("".join(f"[v{i}]" for i in range(count)) + f"concat=n={count}:v=1:a=0[m0]")
    cues, total = timeline(film)
    layers = 0
    subtitles = []
    for number, (label, start, stop) in enumerate(cues, 1):
        text = recipe["title"] if label == "title" else recipe["captions"][label]["text"]
        subtitles.append(f"{number}\n{stamp(start)} --> {stamp(stop)}\n{text}")
        if label == "title":
            continue  # The animated title is already in the end clip.
        t, end, duration = start / 30, stop / 30, (stop - start) / 30
        args.extend(["-loop", "1", "-framerate", "30", "-t", str(duration), "-i", cards / (label + ".png")])
        filters.append(f"[{count + layers}:v]format=rgba,fade=in:st=0:d=0.135:alpha=1,"
                       f"fade=out:st={duration - .105}:d=0.105:alpha=1,setpts=PTS-STARTPTS+{start}/(30*TB)[g{layers}]")
        filters.append(f"[m{layers}][g{layers}]overlay=x=0:y='2*round(3*pow(max(0,1-(t-{t})/0.16),2))':"
                       f"enable='between(t,{t},{end})':eof_action=pass:repeatlast=0[m{layers+1}]")
        layers += 1
    name = film["name"]
    subprocess.run([tool, "-nostdin", "-loglevel", "error", "-xerror", "-n", *args,
                    "-f", "mov", "-i", folder / film["music"], "-filter_complex_threads", "4",
                    "-filter_complex", ";".join(filters), "-map", f"[m{layers}]", "-map", f"{count+layers}:a:0",
                    "-c:v", "libx264", "-threads", "6", "-preset", "fast", "-crf", "16",
                    "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart", "-t", str(total / 30),
                    dest / (name + ".mp4")], check=True)
    (dest / (name + ".srt")).write_text("\n\n".join(subtitles) + "\n", encoding="utf-8", newline="\r\n")


def render(tool, folder, dest, recipe, script):
    dest.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory() as temp:
        cards = Path(temp)
        job = {"labels": [dict(data, id=k) for k, data in recipe["captions"].items()], "palette": recipe["palette"]}
        (cards / "job.json").write_text(json.dumps(job), encoding="utf-8")
        subprocess.run(["pwsh", "-NoProfile", "-NonInteractive", "-File",
                        Path(__file__).with_name("Render-MarketingCards.ps1")], cwd=cards, check=True)
        for film in recipe["films"]:
            render_film(tool, folder, cards, dest, recipe, film)
    shutil.copyfile(folder / recipe["thumbnail"], dest / recipe["thumbnail"])
    (dest / "Script.txt").write_text(script, encoding="utf-8", newline="\r\n")


def verify(tool, dest, recipe):
    hashes = {}
    for name in outputs(recipe):
        file = dest / name
        if not file.is_file() or file.resolve().parent != dest.resolve() or not file.stat().st_size:
            raise ValueError(f"Missing production output {name}")
        hashes[name] = media.digest(file)
    for film in recipe["films"]:
        _, count = timeline(film)
        result = subprocess.run([tool, "-nostdin", "-v", "error", "-xerror", "-i", dest / (film["name"] + ".mp4"),
                                 "-map", "0:v:0", "-map", "0:a:0", "-progress", "pipe:1", "-f", "null", "-"],
                                check=True, capture_output=True, text=True)
        frames = re.findall(r"^frame=(\d+)", result.stdout, re.M)
        if not frames or int(frames[-1]) != count:
            raise ValueError(f"Expected {count} decoded frames in {film['name']}")
    if recipe["approved"]:
        changes = [name for name in hashes if hashes[name] != recipe["approved"][name]]
        if changes:
            raise ValueError(f"Different from approved outputs: {changes}")
    return hashes


def package(dest, recipe, hashes):
    if not recipe["approved"] or hashes != recipe["approved"]:
        raise ValueError("Review the draft and commit approved digests before packaging")
    output = dest / (recipe["mod"] + "-" + recipe["edition"] + ".zip")
    with zipfile.ZipFile(output, "x") as archive:
        for name in outputs(recipe):
            path = media.checked(dest, name, hashes[name])
            with path.open("rb") as source, archive.open(zipfile.ZipInfo(name), "w") as target:
                shutil.copyfileobj(source, target)
    with zipfile.ZipFile(output) as archive:
        if archive.namelist() != outputs(recipe):
            raise ValueError("Package readback failed")
        for name, wanted in hashes.items():
            with archive.open(name) as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != wanted:
                    raise ValueError(f"Package readback failed for {name}")
    return {"zip": str(output), "sha256": media.digest(output)}


def production(mode, mod, read, source=None, library_root=None, output=None, ffmpeg=None):
    recipe = json.loads(read("docs/marketing/production.json"))
    validate(recipe, mod)
    folder = media.library(mod, "sources", recipe["edition"], library_root)
    if mode == "preserve":
        return media.preserve(source, folder, recipe["sources"])
    for name, wanted in recipe["sources"].items():
        media.checked(folder, name, wanted)
    tool = Path(ffmpeg or wb.HOME / ".tools/showcase/ffmpeg.exe").resolve()
    if not tool.is_file() or media.digest(tool) != recipe["encoder"]:
        raise ValueError("Install the recipe's FFmpeg build or specify its location with --ffmpeg")
    dest = (output or wb.DATA / "productions" / mod / recipe["edition"]).resolve()
    if folder.is_relative_to(dest) or dest.is_relative_to(folder):
        raise ValueError("Render outside the input library")
    if mode == "render":
        render(tool, folder, dest, recipe, read("docs/marketing/Script.txt"))
    hashes = verify(tool, dest, recipe)
    result = dict(output=str(dest), edition=recipe["edition"], sourceRevision=recipe["revision"],
                  target=recipe["target"], approved=bool(recipe["approved"]), hashes=hashes)
    if mode == "package":
        result.update(package(dest, recipe, hashes))
    return result
