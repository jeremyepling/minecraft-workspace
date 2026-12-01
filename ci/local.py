"""Build a local JAR and provenance sidecar for the test pack installer."""
import argparse
from datetime import datetime, timezone
import os
from pathlib import Path
import subprocess

import build


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", help="Target ID in the mod checkout's .github/mod-ci.json")
    parser.add_argument("--checkout", type=Path, default=Path.cwd())
    args = parser.parse_args()
    os.chdir(args.checkout)
    data = build.config()
    targets = {row["id"]: row for row in data["targets"]}
    if args.target not in targets:
        parser.error(f"Choose a target from {', '.join(targets)}")
    target = targets[args.target]
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    dirty = bool(subprocess.check_output(["git", "status", "--porcelain"]))
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S%f")
    major, minor, patch = build.base_components(data)
    version = f"{major}.{minor}.{patch+1}-dev.local.{stamp}.g{commit[:12]}"
    if dirty:
        version += ".dirty"
    output = Path("build", "test-packs", args.target, version).resolve()
    build.build(data, target, Path(target.get("workdir", ".")), version, output, commit)
    print(f'Pack installer argument: --artifact "{data["mod_id"]}={output}"')


if __name__ == "__main__":
    main()
