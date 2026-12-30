"""Prepare only the pinned Windows CI guard dependency. Local builds stay offline."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen

from workspace.tools.playtest.mouse import build_guard

ASM_URL = "https://maven.fabricmc.net/org/ow2/asm/asm/9.9.1/asm-9.9.1.jar"


def prepare(home):
    folder = home / "caches/modules-2/files-2.1/org.ow2.asm/asm/9.9.1/ci"
    jar = folder / "asm-9.9.1.jar"
    if jar.is_file() and build_guard.digest(jar) == build_guard.ASM_SHA256:
        return
    folder.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=folder) as temp:
        candidate = Path(temp) / jar.name
        with urlopen(ASM_URL, timeout=30) as response:
            candidate.write_bytes(response.read())
        if build_guard.digest(candidate) != build_guard.ASM_SHA256:
            raise ValueError("Downloaded ASM 9.9.1 does not match the guard SHA-256 pin")
        candidate.replace(jar)


if __name__ == "__main__":
    prepare(Path(os.environ.get("GRADLE_USER_HOME") or Path.home() / ".gradle"))
    build_guard.build(build_guard.OUTPUT, check=False)
