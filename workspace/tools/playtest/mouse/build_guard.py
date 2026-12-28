"""Build the local test-only input and music guard with the pinned ASM dependency from Gradle."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

SOURCE = Path(__file__).resolve().parent
OUTPUT = SOURCE.parents[2] / ".tools" / "mouse"
ASM_SHA256 = "6f3828a215c920059a5efa2fb55c233d6c54ec5cadca99ce1b1bdd10077c7ddd"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build(output, check):
    sources = sorted(SOURCE.glob("*.java"))
    stamp = "\n".join(digest(src) for src in [Path(__file__), *sources])
    jar = output / "mouse.jar"
    asm = output / "asm.jar"
    manifest = output / "build.sha256"
    if (jar.is_file() and asm.is_file() and manifest.is_file() and digest(asm) == ASM_SHA256
            and manifest.read_text() == stamp + "\n" + digest(jar)):
        return
    if check:
        raise SystemExit("Missing or stale playtest guard. Run Install-MinecraftWorkspace.ps1 -InstallCodex.")
    home = Path(os.environ.get("GRADLE_USER_HOME") or Path.home() / ".gradle")
    cache = home / "caches/modules-2/files-2.1/org.ow2.asm/asm/9.9.1"
    # A restored workstation can have a verified local copy before the first Gradle run.
    dependency = asm if asm.is_file() and digest(asm) == ASM_SHA256 else next(
        (file for file in cache.glob("*/asm-9.9.1.jar") if digest(file) == ASM_SHA256), None)
    if not dependency:
        raise SystemExit(f"Expected ASM 9.9.1 in {cache}. Populate the Gradle cache before client tests.")
    output.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=output) as folder:
        temp = Path(folder)
        classes = temp / "classes"
        subprocess.run(["javac", "--release", "17", "-proc:none", "-cp", dependency,
                        "-d", classes, *sources], check=True)
        (temp / "manifest").write_text("Premain-Class: minecraft.playtest.PlaytestAgent\n")
        subprocess.run(["jar", "--create", "--file", temp / "mouse.jar", "--manifest", temp / "manifest",
                        "-C", classes, "."], check=True)
        if not asm.exists() or digest(asm) != ASM_SHA256:
            shutil.copyfile(dependency, temp / "asm.jar")
            (temp / "asm.jar").replace(asm)
        (temp / "mouse.jar").replace(jar)
        manifest.write_text(stamp + "\n" + digest(jar))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    build(args.output, args.check)
