"""Update only the personal brine pin and the matching Ultimate Selection client."""
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import sys
import tempfile
from zipfile import is_zipfile

from sync_jar import BRINE_IDENTITIES, digest, mod_ids, validate_brine_jar

HOME = Path("C:/Minecraft/Ultimate Selection Extras")
PROFILE = "Create Ultimate Selection 2 _ Create Aeronautics  Create Addons & Aeronautics Addons"


def require(value, message):
    if not value:
        raise RuntimeError(message)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def version(name):
    ids = "|".join(sorted(BRINE_IDENTITIES))
    match = re.fullmatch(rf"(?:{ids})-1\.21\.1-neoforge-(\d+\.\d+\.\d+)\.jar", name)
    require(match, "Expected the 1.21.1 NeoForge brine client.")
    return tuple(map(int, match[1].split(".")))


def publish(home, pack, source):
    mods, pins_file, pinned = pack / "mods", home / "pins.json", home / "Pinned"
    for path in (home, pack, mods, pins_file, pinned):
        require(path.exists() and path.resolve() == path, "Check the local pack path: " + str(path))
    require(not (home / "Pause.txt").exists() and not (pack / "install-journal.json").exists(),
            "Ultimate Selection is paused or updating.")
    info, manifest = read_json(pack / "minecraftinstance.json"), read_json(pack / "manifest.json")
    installed = info["installedModpack"]
    loader = info["baseModLoader"]["name"]
    require(info["guid"] == "bf86adaf-87dd-42b1-bf30-0dfa671bb520" and installed["addonID"] == 1324409
            and info["isEnabled"] and info["isValid"] and installed.get("isEnabled", True)
            and manifest["name"] == "Create Ultimate Selection 2"
            and manifest["minecraft"]["version"] == info["gameVersion"] == "1.21.1"
            and re.fullmatch(r"neoforge-21\.1\.\d+", loader) and int(loader.split(".")[-1]) >= 268
            and any(x["id"] == loader for x in manifest["minecraft"]["modLoaders"]),
            "Unknown or disabled Ultimate Selection client.")
    for addon in info["installedAddons"]:
        if addon.get("isEnabled") is False:
            name = (str(addon.get("name")) + str(addon.get("fileNameOnDisk"))).lower()
            require(not any(identity in name for identity in BRINE_IDENTITIES | {"world studio"}),
                    "Disabled brine addon.")
    validate_brine_jar(source, "1.21.1", "neoforge")
    wanted = version(source.name)
    sha = digest(source)
    pins = read_json(pins_file)
    old = [name for name in pins if name.split("-", 1)[0] in BRINE_IDENTITIES]
    require(len(old) <= 1, "Duplicate brine pins.")
    matches = []
    for f in mods.iterdir():
        if not f.is_file():
            continue
        if f.name.lower().endswith(".jar.disabled"):
            claimed = any(f.name.lower().startswith(identity + "-") for identity in BRINE_IDENTITIES)
            if claimed or is_zipfile(f) and mod_ids(f, "neoforge") & BRINE_IDENTITIES:
                raise RuntimeError("Disabled or conflicting brine file.")
        if f.suffix.lower() == ".jar":
            ids = mod_ids(f, "neoforge")
            if ids & BRINE_IDENTITIES:
                require(len(ids) == 1, "Conflicting brine mod identity.")
                matches.append(f)
    require(len(matches) <= 1, "Duplicate enabled brine clients.")
    if old:
        previous = old[0]
        require(version(previous) <= wanted, "Refusing to downgrade brine.")
        require(digest(pinned / previous) == pins[previous], "Modified previous brine pin.")
        if matches:
            require(matches[0].name == previous and digest(matches[0]) == pins[previous],
                    "Unrecognized brine build in the pack.")
    elif matches:
        require(matches[0].name == source.name and digest(matches[0]) == sha,
                "Unmanaged brine build in the pack.")
    target, pin = mods / source.name, pinned / source.name
    if matches == [target] and pins.get(source.name) == sha:
        return sha
    for dest in [pin, target]:
        if dest.exists():
            require(dest.resolve() == dest and (dest.name in old or digest(dest) == sha),
                    "Destination collision: " + dest.name)
    backup = Path(tempfile.mkdtemp(prefix="Backup-brine-", dir=home))
    # Save distinct copies of both the enabled client and the pin even on same-version refreshes.
    saved = {}
    old_pins = [pinned / name for name in old if name != source.name]
    for path in dict.fromkeys([pins_file, pin, target, *matches, *old_pins]):
        require(path.resolve() == path, "Redirected brine file.")
        if path.exists():
            saved[path] = Path(shutil.copy2(path, backup / (path.parent.name + "-" + path.name)))
        else:
            saved[path] = None
    try:
        for dest in (pin, target):
            staged = backup / "incoming"
            shutil.copyfile(source, staged)
            require(digest(staged) == sha, "brine build changed while copying.")
            os.replace(staged, dest)
        if matches and matches[0] != target:
            matches[0].unlink()
        for previous_pin in old_pins:
            previous_pin.unlink()
        for key in old:
            del pins[key]
        pins[source.name] = sha
        stage = backup / "pins.new"
        stage.write_text(json.dumps(pins, indent=2) + "\n", encoding="utf8")
        os.replace(stage, pins_file)
        require(read_json(pins_file) == pins and digest(target) == digest(pin) == sha,
                "brine verification failed.")
    except BaseException:
        for dest, prior in saved.items():
            if prior:
                shutil.copy2(prior, dest)
            elif dest.exists() and digest(dest) == sha:
                dest.unlink()
        raise
    print("brine backup:", backup)
    return sha


def main(artifact):
    import msvcrt
    require(HOME.is_dir(), "Ultimate Selection Extras is missing.")
    with (HOME / "sync.lock").open("a+b") as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
        # Reuse the overlay's exact busy-game check. Leave its quests and other pins alone.
        overlay = runpy.run_path(str(HOME / "Sync.py"))
        pack = HOME.parent / "CurseForge/minecraft/Instances" / PROFILE
        require(overlay["PACK"] == pack and not overlay["running"](),
                "Waiting for Minecraft to close before updating Ultimate Selection.")
        sha = publish(HOME, pack, artifact)
        print("Playtest ready:", pack / "mods" / artifact.name, sha)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
