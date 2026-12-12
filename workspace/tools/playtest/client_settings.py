"""Adapt the shared playtest client snapshot for the target version and loader."""

import argparse
import os
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile

MASTER = Path("D:/Minecraft/Keybinds/2026-12-11-Fabric-26.1.2/Master.txt")
JEI = {"key.jei.focusSearch": "key.keyboard.f", "key.jei.toggleOverlay": "key.keyboard.o"}
MASK = {"SHIFT": 1, "CONTROL": 2, "CONTROL_OR_COMMAND": 2, "ALT": 4}


def preferences(lines, minecraft, loader, *, export=False, master=None):
    """Merge shared controls without importing unrelated settings or foreign key formats."""
    path = master or Path(os.environ.get("MINECRAFT_KEYBIND_MASTER", MASTER))
    if path.is_file():
        keys = dict(line.split(":", 1) for line in path.read_text(encoding="utf-8-sig").splitlines()
                    if line.startswith("key_") and ":" in line)
    elif master or "MINECRAFT_KEYBIND_MASTER" in os.environ:
        raise FileNotFoundError(path)
    else:
        print(f"No keybind master at {path}. Keeping profile bindings.", file=sys.stderr)
        keys = {}

    fabric = loader == "fabric"
    modern_fabric = fabric and minecraft == "26.1.2"
    current = dict(line.split(":", 1) for line in lines if ":" in line)
    updates = {"bobView": "false", "guiScale": "4"}
    # A fresh Fabric export starts from NeoForge, which lacks Fabric-only controls.
    if export and modern_fabric:
        updates.update(keys)
    for name, old in current.items():
        if not name.startswith("key_"):
            continue
        action = name[4:]
        if action.startswith("key.jei.") and fabric and not modern_fabric:
            continue
        value = keys.get(name, old)
        modifier_name = "jei_modifiers_" + action
        if value == "key.keyboard.unknown" and (
            ":" in old or current.get(modifier_name, "0") != "0"
        ):
            value = old
        if modern_fabric and action.startswith("key.jei.") and ":" in value:
            value, modifier = value.rsplit(":", 1)
            updates[modifier_name] = str(MASK[modifier])
        updates[name] = value

    if export or any(name.startswith("key_key.jei.") for name in current):
        for action, key in JEI.items():
            if modern_fabric:
                updates["key_" + action] = key
                updates["jei_modifiers_" + action] = "2"
            elif not fabric:
                modifier = "CONTROL" if minecraft == "1.21.1" else "CONTROL_OR_COMMAND"
                updates["key_" + action] = f"{key}:{modifier}"

    result = []
    for line in lines:
        name = line.partition(":")[0]
        if name in updates:
            line = f"{name}:{updates[name]}"
        result.append(line)
    result.extend(f"{k}:{v}" for k, v in updates.items() if k not in current)
    return result


def apply_preferences(path: Path, minecraft: str, loader: str):
    original = path.read_bytes()
    text = original.decode("utf-8-sig")
    lines = preferences(text.splitlines(), minecraft, loader)
    newline = "\r\n" if "\r\n" in text else "\n"
    updated = newline.join(lines) + (newline if text.endswith("\n") else "")
    if updated == text:
        return
    def bindings(rows):
        fields = dict(row.split(":", 1) for row in rows if ":" in row)
        return {name: (value, fields.get("jei_modifiers_" + name[4:], "0"))
                for name, value in fields.items() if name.startswith("key_") and value != "key.keyboard.unknown"}

    previous = bindings(text.splitlines())
    groups = {}
    for name, binding in bindings(lines).items():
        groups.setdefault(binding, []).append(name)
    for binding, names in groups.items():
        if len(names) > 1 and any(previous.get(name) != binding for name in names):
            print(f"Check shared key {binding[0]}: {', '.join(names)}")
    data = updated.encode("utf-8-sig" if original.startswith(b"\xef\xbb\xbf") else "utf-8")
    with NamedTemporaryFile(dir=path.parent, prefix="options-", suffix=".bak", delete=False) as backup:
        backup.write(original)
    print(f"Options backup: {backup.name}")
    with NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        temp.write(data)
    try:
        if path.read_bytes() != original:
            raise RuntimeError(f"Options changed during update: {path}")
        os.replace(temp.name, path)
    finally:
        Path(temp.name).unlink(missing_ok=True)


def client_settings(snapshot: Path, minecraft: str, loader: str) -> dict[str, bytes]:
    options = (snapshot / "options.txt").read_text(encoding="utf-8-sig").splitlines()
    options = preferences(options, minecraft, loader, export=True)
    data_version = {"1.21.11": "4671", "26.1.2": "4790"}.get(minecraft)
    excluded = {
        "preferredGraphicsBackend", "startedCleanly", "lastServer", "joinedFirstServer",
        "soundDevice", "fullscreenResolution", "resourcePacks", "incompatibleResourcePacks",
    }
    settings = {"options.txt": ("\n".join(
        f"version:{data_version}" if line.startswith("version:") and data_version else line
        for line in options if line.partition(":")[0] not in excluded
    ) + "\n").encode()}

    for path in sorted(snapshot.rglob("*")):
        if not path.is_file() or path.name == "options.txt" or path.suffix == ".bak":
            continue
        name = path.relative_to(snapshot).as_posix()
        if loader == "fabric" and name == "config/neoforge-client.toml":
            continue
        if minecraft != "1.21.11" and name == "config/florafauna_frenchies.properties":
            name = "config/frenchies.properties"
        settings[name] = path.read_bytes()
    return settings


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("options", type=Path)
    parser.add_argument("minecraft")
    parser.add_argument("loader", choices=("fabric", "neoforge"))
    args = parser.parse_args()
    apply_preferences(args.options, args.minecraft, args.loader)
