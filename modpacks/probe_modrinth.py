"""Verify anonymous Modrinth resolution and create a one-file launcher import probe."""

import argparse
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import urlsplit
from zipfile import ZIP_DEFLATED, ZipFile

from install import jar_name, open_url


API = "https://api.modrinth.com/v2"


def api(resource, identifier):
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", identifier):
        raise ValueError(f"Invalid Modrinth identifier {identifier!r}")
    with open_url(f"{API}/{resource}/{identifier}") as response:
        return json.load(response)


def probe(project_id, version_id, minecraft, loader, loader_version, output):
    project = api("project", project_id)
    if project["status"] != "unlisted":
        raise ValueError(f"Expected an unlisted project, got {project['status']}")
    version = api("version", version_id)
    if version["project_id"] != project["id"]:
        raise ValueError("Version belongs to another project")
    if minecraft not in version["game_versions"] or loader not in version["loaders"]:
        raise ValueError(f"Version does not support Minecraft {minecraft} with {loader}")
    if any(dependency["dependency_type"] == "required" for dependency in version["dependencies"]):
        raise ValueError("Use a dependency-free version for this one-file import probe")
    primary = next((item for item in version["files"] if item["primary"]), version["files"][0])
    filename = jar_name(primary["filename"])
    if urlsplit(primary["url"]).hostname != "cdn.modrinth.com":
        raise ValueError("Expected the official Modrinth CDN")
    with open_url(primary["url"]) as response:
        data = response.read()
    hashes = {algorithm: hashlib.new(algorithm, data).hexdigest() for algorithm in ("sha1", "sha512")}
    if hashes != {algorithm: primary["hashes"][algorithm] for algorithm in hashes} or len(data) != primary["size"]:
        raise ValueError(f"CDN checksum or size mismatch for {filename}")

    index = {
        "formatVersion": 1,
        "game": "minecraft",
        "versionId": version_id,
        "name": "Unlisted Modrinth import probe",
        "dependencies": {"minecraft": minecraft, "fabric-loader" if loader == "fabric" else loader: loader_version},
        "files": [{
            "path": f"mods/{filename}",
            "hashes": hashes,
            "env": {"client": "required", "server": "required"},
            "downloads": [primary["url"]],
            "fileSize": len(data),
        }],
    }
    with ZipFile(output, "x", ZIP_DEFLATED) as pack:
        pack.writestr("modrinth.index.json", json.dumps(index, indent=2))
    print(f"Project {project['id']} status={project['status']}; version {version_id} status={version['status']}")
    print(f"Anonymous CDN verified: {filename}, {len(data)} bytes, SHA-512 {hashes['sha512']}")
    print(f"Import {output.resolve()} into a fresh launcher instance and compare the installed jar hash.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project")
    parser.add_argument("version")
    parser.add_argument("--minecraft", required=True)
    parser.add_argument("--loader", choices=("fabric", "neoforge"), required=True)
    parser.add_argument("--loader-version", required=True)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if args.output.suffix != ".mrpack":
        parser.error("Use a .mrpack output filename")
    try:
        probe(args.project, args.version, args.minecraft, args.loader, args.loader_version, args.output)
    except (OSError, ValueError, KeyError, IndexError) as error:
        parser.exit(1, f"Modrinth probe: {error}\n")


if __name__ == "__main__":
    main()
