"""Plan from the original client export. The guarded launcher owns admission."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import zipfile

import workbench_java as java

CONFIG = Path(__file__).resolve().parents[1] / "modpack-memory.json"


def read_manifest(path):
    if path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path) as archive:
            return json.loads(archive.read("manifest.json"))
    return json.loads(path.read_bytes())


def fingerprint(manifest):
    data = json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(data).hexdigest()


def plan(manifest, mode, config=CONFIG):
    policy = json.loads(config.read_text(encoding="utf-8"))
    digest = fingerprint(manifest)
    profiles = [p for p in policy["profiles"] if p["manifestSha256"] == digest]
    if len(profiles) != 1:
        raise ValueError(f"Review official pack RAM guidance for manifest {digest} before testing")
    profile = profiles[0]
    mc = manifest["minecraft"]
    if (not profile.get("sources") or not profile.get("basis") or not profile.get("reviewed")
            or profile["minecraft"] != mc["version"]
            or profile["loader"] not in [x["id"] for x in mc["modLoaders"]]
            or profile["manifestMiB"] != mc.get("recommendedRam")):
        raise ValueError("Missing memory review or mismatched pack metadata")
    overhead = policy["nativeGiBPerJvm"]
    heaps = {"client": profile["clientGiB"], "server": profile["serverGiB"]}
    if (any(type(size) is not int or size <= 0 for size in [overhead, *heaps.values()])
            or heaps["client"] * 1024 < (profile["manifestMiB"] or 0)):
        raise ValueError("Invalid or undersized pack memory settings")
    if mode != "pair":
        heaps = {mode: heaps[mode]}
    return dict(pack=profile["pack"], thirdParty=profile.get("personal") is not True, minecraft=mc["version"], java=java.major(mc["version"]), manifestSha256=digest, mode=mode, heapsGiB=heaps,
                reserveGiB=sum(heaps.values()) + overhead * len(heaps))


def pack_java(role, args, *, env=None, **kwargs):
    """Use in a guarded pair fixture in place of Popen, once per role at a time."""
    plan = json.loads(os.environ.get("WORKBENCH_PACK_PLAN") or "{}")
    heaps = plan.get("heapsGiB", {})
    if role not in heaps:
        raise RuntimeError(f"No Workbench modpack reservation for {role}")
    heap = heaps[role]
    if not isinstance(args, (list, tuple)) or not args or kwargs.get("shell") or "executable" in kwargs:
        raise ValueError("Supply a Java command as an argument list")
    binary = java.executable(plan["minecraft"], args[0])
    child = dict(os.environ)
    if env is not None:
        child.update(env)
    child["JAVA_HOME"] = str(Path(binary).parents[1])
    child["PATH"] = str(Path(binary).parent) + os.pathsep + child["PATH"]
    if "JAVA_TOOL_OPTIONS" in os.environ:
        child["JAVA_TOOL_OPTIONS"] = os.environ["JAVA_TOOL_OPTIONS"]
    # HotSpot reads this after command line and @argfile flags. Keep the
    # launcher's input protection and avoid changing the sibling JVM.
    child["_JAVA_OPTIONS"] = (child.get("_JAVA_OPTIONS", "") + f" -Xmx{heap}G").strip()
    return subprocess.Popen([binary, *args[1:]], env=child, **kwargs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path, help="Official client ZIP or its original manifest.json")
    parser.add_argument("mode", choices=["client", "server", "pair"])
    args = parser.parse_args()
    try:
        print(json.dumps(plan(read_manifest(args.manifest), args.mode)))
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as error:
        parser.error(str(error))
