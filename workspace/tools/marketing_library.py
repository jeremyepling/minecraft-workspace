"""Local OneDrive media library. Only explicit preservation commands write here."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil


def key(name):
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*(?:\.[A-Za-z0-9_-]+)*", name):
        raise ValueError(f"Expected a single portable filename or edition: {name!r}")
    if name.split('.')[0].upper() in {"CON", "PRN", "NUL", "AUX", *[f"{p}{i}" for p in ("COM", "LPT") for i in range(10)]}:
        raise ValueError("Reserved device name")
    return name


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def library(mod, section, edition, root=None):
    if root is None:
        drive = os.environ.get("OneDriveConsumer") or os.environ.get("OneDrive")
        if not drive or not Path(drive).is_dir():
            raise ValueError("Connect OneDrive or supply --library pointing to a restored library")
        root = Path(drive) / "Minecraft Mod Media"
    root = Path(root).resolve()
    folder = (root / key(mod) / key(section) / key(edition)).resolve()
    if not folder.is_relative_to(root):
        raise ValueError("Library path leaves its root")
    return folder


def checked(folder, name, wanted):
    path = folder / key(name)
    if not path.is_file() or path.resolve().parent != folder.resolve() or digest(path) != wanted:
        raise ValueError(f"Missing or changed file: {name}")
    return path


def preserve(source, dest, hashes):
    """Copy an explicit list. A repeat verifies existing content and never replaces a file."""
    if source.resolve() == dest.resolve() or not hashes:
        raise ValueError("Supply a separate non-empty source folder")
    for name, wanted in hashes.items():
        checked(source, name, wanted)
    dest.mkdir(parents=True, exist_ok=True)
    for name, wanted in hashes.items():
        path = dest / name
        if not path.exists():
            with (source / name).open("rb") as src, path.open("xb") as dst:
                shutil.copyfileobj(src, dst, 1024 * 1024)
        checked(dest, name, wanted)
    return {"folder": str(dest), "verifiedFiles": len(hashes), "verification": "local SHA-256 readback"}


def archive(mod, edition, source, library_root=None):
    """Private archive of a curated directory, never included by the public packager."""
    source = Path(source).resolve(strict=True)
    dest = library(mod, "archive", edition, library_root)
    if source.is_relative_to(dest) or dest.is_relative_to(source):
        raise ValueError("Archive and input must be separate")
    paths = [p for p in source.rglob("*") if p.is_file()]
    if not paths or any(p.resolve() != p or p.is_symlink() or ".git" in p.parts for p in paths):
        raise ValueError("Archive only a curated directory of regular files")
    manifest = dest / "archive-sha256.json"
    if manifest.exists() or (source / manifest.name).exists():
        raise ValueError("Choose a new archive edition")
    dest.mkdir(parents=True, exist_ok=False)
    receipts = {}
    for path in sorted(paths):
        rel = path.relative_to(source)
        saved = dest / rel
        saved.parent.mkdir(parents=True, exist_ok=True)
        with path.open("rb") as src, saved.open("xb") as dst:
            shutil.copyfileobj(src, dst, 1024 * 1024)
        receipts[rel.as_posix()] = digest(path)
        if digest(saved) != receipts[rel.as_posix()]:
            raise ValueError(f"Failed private readback: {rel}")
    with manifest.open("x", encoding="utf-8") as stream:
        json.dump(receipts, stream, indent=2, sort_keys=True)
    return {"folder": str(dest), "verifiedFiles": len(receipts), "verification": "local SHA-256 readback"}
