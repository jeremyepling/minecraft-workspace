"""Private Workbench marketing snapshots. No credentials, game directories or live database."""
import hashlib
import json
from pathlib import Path
import re
import shutil
import tempfile
import zipfile

import marketing_library as media
import workbench as wb


def allowed(name, mod):
    if "\\" in name or any(media.key(part) != part for part in name.split("/")):
        return False
    return bool(re.fullmatch(
        r"showcase/takes/[0-9a-f]{32}/(?:take\.json|client\.log|(?:frames/)?[^/]+\.png)"
        r"|showcase/drafts/[0-9a-f]{32}/(?:draft\.json|preview\.(?:png|mp4|gif))"
        rf"|(?:marketing|productions)/{re.escape(mod)}/[^/]+/(?:Media/)?[^/]+\.(?:md|csv|json|mp4|srt|png|txt|zip)"
        rf"|releases/{re.escape(mod)}/[0-9a-f]{{40}}/[0-9a-f]{{12}}/(?:readiness\.json|marketing\.md)", name))


def inputs(mod):
    for kind, marker in (("takes", "take.json"), ("drafts", "draft.json")):
        for record in (wb.DATA / "showcase" / kind).glob("*/" + marker):
            data = json.loads(record.read_text(encoding="utf-8"))
            if data["mod"] != mod:
                continue
            yield record, None
            if kind == "drafts":
                path = wb.DATA / data["path"]
                if path.parent != record.parent:
                    raise ValueError("Invalid draft location")
                yield path, data["sha256"]
            else:
                yield record.parent / "client.log", data["logSha256"]
                for frame in data["frames"]:
                    yield record.parent / frame["file"], frame["sha256"]
    for sub in ("marketing", "productions", "releases"):
        root = wb.DATA / sub / mod
        candidates = root.glob("*/*/*") if sub == "releases" else root.rglob("*")
        for file in candidates:
            if file.is_file() and allowed(file.relative_to(wb.DATA).as_posix(), mod):
                yield file, None


def backup(mod, edition, library_root=None):
    dest = media.library(mod, "snapshots", edition, library_root)
    if dest.exists():
        raise ValueError("Choose a new private snapshot edition")
    hashes = {}
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        with zipfile.ZipFile(folder / "media.zip", "x") as archive:
            for path, expected in inputs(mod):
                name = path.relative_to(wb.DATA).as_posix()
                if not allowed(name, mod) or path.resolve() != path.absolute():
                    raise ValueError(f"Unexpected media path {name}")
                actual = media.digest(path)
                if expected and expected != actual:
                    raise ValueError(f"Changed source {name}")
                if name not in hashes:
                    archive.write(path, name)
                    hashes[name] = actual
        if not hashes:
            raise ValueError("No local production material found")
        (folder / "files.json").write_text(json.dumps(hashes, indent=2), encoding="utf-8")
        dest.mkdir(parents=True, exist_ok=False)
        for name in ("media.zip", "files.json"):
            with (folder / name).open("rb") as source, (dest / name).open("xb") as out:
                shutil.copyfileobj(source, out, 1024 * 1024)
    with zipfile.ZipFile(dest / "media.zip") as archive:
        if hashes != json.loads((dest / "files.json").read_text(encoding="utf-8")):
            raise ValueError("Snapshot index readback failed")
        for name, expected in hashes.items():
            with archive.open(name) as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                    raise ValueError(f"Snapshot readback failed for {name}")
    return dict(folder=str(dest), files=len(hashes), verified="Local SHA-256 readback")


def restore(mod, edition, library_root=None):
    folder = media.library(mod, "snapshots", edition, library_root)
    hashes = json.loads((folder / "files.json").read_text(encoding="utf-8"))
    drafts = []
    restored = 0
    with zipfile.ZipFile(folder / "media.zip") as archive:
        if not hashes or sorted(archive.namelist()) != sorted(hashes):
            raise ValueError("Snapshot index mismatch")
        # Preflight every entry before writing. Never overwrite a different working copy.
        for name, expected in hashes.items():
            path = wb.DATA / name
            if not allowed(name, mod) or path.resolve() != path.absolute():
                raise ValueError(f"Unexpected recovery path {name}")
            if path.exists() and media.digest(path) != expected:
                raise ValueError(f"Local file differs, preserved {name}")
            with archive.open(name) as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                    raise ValueError(f"Corrupt snapshot entry {name}")
            if name.startswith("showcase/") and path.name in ("take.json", "draft.json"):
                record = json.loads(archive.read(name))
                if record["mod"] != mod:
                    raise ValueError("Mismatched snapshot mod")
                if path.name == "draft.json":
                    if (wb.DATA / record["path"]).parent != path.parent or hashes.get(record["path"]) != record["sha256"]:
                        raise ValueError("Mismatched draft")
                    drafts.append(record)
        for name, expected in hashes.items():
            path = wb.DATA / name
            if not path.exists():
                path.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(name) as src, path.open("xb") as out:
                    shutil.copyfileobj(src, out)
                if media.digest(path) != expected:
                    raise ValueError(f"Restore failed for {name}")
                restored += 1
    with wb.database() as con:
        known = {row["path"] for row in wb.rows(con, "showcase")}
        for draft in drafts:
            if draft["path"] not in known:
                wb.append(con, "showcase", wb.now(), draft)
    return dict(verified=len(hashes), restored=restored, drafts=len(drafts))
