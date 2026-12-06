"""Adapt the shared playtest client snapshot for the target version and loader."""

from pathlib import Path


def client_settings(snapshot: Path, minecraft: str, loader: str) -> dict[str, bytes]:
    options = (snapshot / "options.txt").read_text(encoding="utf-8-sig").splitlines()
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
        if not path.is_file() or path.name == "options.txt":
            continue
        name = path.relative_to(snapshot).as_posix()
        if loader == "fabric" and name == "config/neoforge-client.toml":
            continue
        if minecraft != "1.21.11" and name == "config/florafauna_frenchies.properties":
            name = "config/frenchies.properties"
        settings[name] = path.read_bytes()
    return settings
