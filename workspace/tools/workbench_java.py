"""Resolve local JDKs without modifying the caller or starting a JVM."""
import argparse
import json
import os
from pathlib import Path
import re

WORKSPACE = Path(__file__).resolve().parents[1]
GRADLE = 25
EXE = ".exe" if os.name == "nt" else ""


def major(version):
    targets = json.loads((WORKSPACE / "worlds/field-day.json").read_text(encoding="utf-8"))["targets"]
    target = targets.get(version)
    if not target or type(target.get("java")) is not int:
        raise ValueError(f"No reviewed Java runtime for Minecraft {version}")
    return target["java"]


def candidates(required):
    for key in (f"JAVA_{required}_HOME", f"JAVA_HOME_{required}_X64", "JAVA_HOME"):
        if os.environ.get(key):
            yield Path(os.environ[key])
    for directory in os.get_exec_path():
        if directory and Path(directory).is_absolute() and (Path(directory) / ("javac" + EXE)).is_file():
            yield (Path(directory) / ("javac" + EXE)).resolve().parents[1]
    roots = [Path.home() / ".jdks", Path.home() / ".gradle/jdks"]
    if os.name == "nt":
        roots.extend(Path(os.environ["ProgramFiles"]) / s for s in ("Eclipse Adoptium", "Microsoft", "Java"))
    else:
        roots.append(Path("/usr/lib/jvm"))
    for root in roots:
        yield from sorted(root.glob("*"), reverse=True)


def jdk(required, explicit=None):
    for home in ([explicit] if explicit else candidates(required)):
        home = home.resolve()
        if not all((home / "bin" / (name + EXE)).is_file() for name in ("java", "javac")):
            continue
        try:
            release = (home / "release").read_text(encoding="utf-8")
        except OSError:
            continue
        if re.search(rf'^JAVA_VERSION="{required}(?:\.|")', release, re.MULTILINE):
            return home
    raise ValueError(f"Expected JDK {required}. Set JAVA_{required}_HOME to a matching JDK installation.")


def executable(version, requested="java"):
    required = major(version)
    if str(requested) in ("java", "java.exe"):
        home = jdk(required)
    else:
        path = Path(requested).resolve()
        if path.name.lower() != "java" + EXE or path.parent.name != "bin":
            raise ValueError(f"Expected a Java executable for Minecraft {version}")
        home = jdk(required, path.parent.parent)
    return str(home / "bin" / ("java" + EXE))


def requirements(targets):
    return {t: major(re.sub(r"-(fabric|neoforge)$", "", t)) for t in targets}


def resolve(targets, direct=False):
    runtimes = requirements(targets)
    if direct and len(runtimes) != 1:
        raise ValueError("Supply one Minecraft version for a direct JVM")
    launch = next(iter(runtimes.values())) if direct else GRADLE
    homes = {v: str(jdk(v)) for v in sorted({launch, *runtimes.values()})}
    return dict(launch=launch, home=homes[launch], targets=runtimes, homes=homes)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--direct", action="store_true")
    parser.add_argument("targets", nargs="*")
    args = parser.parse_args()
    try:
        print(json.dumps(resolve(args.targets, args.direct)))
    except (ValueError, OSError) as error:
        parser.error(str(error))
