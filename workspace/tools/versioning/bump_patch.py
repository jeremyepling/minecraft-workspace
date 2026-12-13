"""Release one patch per qualifying main push. Run in a disposable Actions checkout."""

import json
import os
from pathlib import Path
import re
import subprocess

PROPERTIES = "gradle.properties"
VERSION = re.compile(rb"(?m)^mod_version[ \t]*=[ \t]*(\d+\.\d+\.\d+)(?=[ \t]*\r?$)")
REGISTRY = Path(__file__).resolve().parents[2] / "ecosystem.json"


def git(*args):
    return subprocess.check_output(["git", *args])


def version(data):
    matches = VERSION.findall(data)
    if len(matches) != 1:
        raise ValueError("Expected one numeric mod_version in gradle.properties")
    return tuple(map(int, matches[0].split(b".")))


def shipped(path):
    parts = path.split("/")
    if parts[0] == "src":
        return parts[1] in {"main", "fabric", "neoforge", "generated", "transfer"}
    return (parts[0] in {"gradle", "versions"} or path == PROPERTIES
            or path.endswith((".gradle", ".gradle.kts")))


def eligible(event, repository):
    if event.get("ref") != "refs/heads/main" or event.get("created") or event.get("deleted"):
        return False
    if event.get("forced"):
        raise ValueError("Review rewritten main history manually")
    projects = json.loads(REGISTRY.read_text(encoding="utf8"))["projects"]
    project = next(p for p in projects if p["repository"] == repository and p["kind"] == "mod")
    before, after = event["before"], event["after"]
    if not all(re.fullmatch("[a-f0-9]{40}", rev) for rev in (before, after)):
        raise ValueError("Invalid push range")
    old, new = [git("show", rev + ":" + PROPERTIES) for rev in (before, after)]
    if b"mod_id=" + project["modId"].encode() not in new.splitlines():
        raise ValueError("Unexpected mod ID for " + repository)
    if version(new) < version(old):
        raise ValueError("Refusing a version downgrade")
    if version(old) != version(new):
        return False  # An intentional release number takes precedence.
    paths = git("diff", "--no-renames", "--name-only", "-z", before, after).decode().split("\0")
    return any(map(shipped, paths))


def publish(event, repository):
    if not eligible(event, repository):
        print("No automatic patch required.")
        return
    after = event["after"]
    marker = "Minecraft-Patch-For: " + after
    for attempt in range(5):
        git("fetch", "--no-tags", "origin", "refs/heads/main")
        tip = git("rev-parse", "FETCH_HEAD").decode().strip()
        git("merge-base", "--is-ancestor", after, tip)
        # Concurrent pushes may complete out of order. Retry on the newest main,
        # counting each source push once without ever force-pushing.
        if git("log", "--fixed-strings", "--grep=" + marker, "-1", "--format=%H", after + ".." + tip):
            print("Already bumped for", after)
            return
        git("checkout", "--detach", tip)
        path = Path(PROPERTIES)
        content = path.read_bytes()
        major, minor, patch = version(content)
        if (major, minor) != version(git("show", after + ":" + PROPERTIES))[:2]:
            print("A later major or minor release already covers this change.")
            return
        updated = f"{major}.{minor}.{patch + 1}"
        start, end = VERSION.search(content).span(1)
        path.write_bytes(content[:start] + updated.encode() + content[end:])
        git("-c", "user.name=github-actions[bot]",
            "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com",
            "commit", "-m", f"Bump patch to {updated}", "-m", marker, "--", PROPERTIES)
        result = subprocess.run(["git", "push", "origin", "HEAD:refs/heads/main"])
        if result.returncode == 0:
            print(repository, updated)
            return
        if attempt == 4 or git("ls-remote", "origin", "refs/heads/main").split()[0].decode() == tip:
            result.check_returncode()


if __name__ == "__main__":
    if os.environ.get("GITHUB_EVENT_NAME") != "push" or os.environ.get("GITHUB_REF") != "refs/heads/main":
        raise SystemExit("Expected a main push")
    publish(json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf8")),
            os.environ["GITHUB_REPOSITORY"])
