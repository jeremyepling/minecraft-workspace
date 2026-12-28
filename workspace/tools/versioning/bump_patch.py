"""Share patch rules between local main merges and the fallback GitHub action."""

import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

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


def patched(content):
    major, minor, patch = version(content)
    updated = f"{major}.{minor}.{patch + 1}"
    start, end = VERSION.search(content).span(1)
    return updated, content[:start] + updated.encode() + content[end:]


def increment(content):
    updated, data = patched(content)
    Path(PROPERTIES).write_bytes(data)
    return updated


def wide_check(record=False, now=None):
    """Advisory, repository-local counter. An ordinary rebuild never advances it."""
    now = int(time.time()) if now is None else now
    key = "minecraft.wideCheck"
    value = git("config", "--local", "--default", f"{now} 0 0", "--get", key).decode()
    start, count, reminded = map(int, value.split())
    if record:
        start, count, reminded = now, 0, 0
    else:
        count += 1
        if count >= 5 or now - start >= 14 * 86400:
            if not reminded or now - reminded >= 7 * 86400:
                print(f"Optional wider test: {count} gameplay merges tracked over {(now-start)//86400} days. "
                      "Consider another Minecraft version and loader.")
                reminded = now
    git("config", "--local", key, f"{start} {count} {reminded}")


def verified_landing(candidate):
    head = git("rev-parse", "HEAD").decode().strip()
    if git("branch", "--show-current").strip() != b"main" or git("status", "--porcelain"):
        raise ValueError("Expected clean local main after merge")
    if head == candidate:
        return head
    if (git("rev-list", "--parents", "-1", head).decode().split() != [head, candidate]
            or git("diff", "--name-only", "-z", candidate, head) != b"gradle.properties\0"
            or git("diff", "--summary", candidate, head)
            or "Minecraft-Patch-For: " + candidate not in git("log", "-1", "--format=%B", head).decode().splitlines()
            or git("show", head + ":" + PROPERTIES) != patched(git("show", candidate + ":" + PROPERTIES))[1]):
        raise ValueError("Unexpected local main change after the verified feature")
    return head


def merge_local(repository, branch):
    """Fast-forward a verified local feature, committing the patch before packaging."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from workbench_changes import verified_merge
    if git("branch", "--show-current").strip() != b"main" or git("status", "--porcelain"):
        raise ValueError("Expected a clean main checkout")
    if not branch.startswith("feature/"):
        raise ValueError("Expected a feature branch")
    before = git("rev-parse", "HEAD").decode().strip()
    after = git("rev-parse", "--verify", "refs/heads/" + branch).decode().strip()
    if git("rev-parse", "refs/remotes/origin/" + branch).decode().strip() != after:
        raise ValueError("Publish the tested feature branch first")
    git("merge-base", "--is-ancestor", before, after)
    bump = eligible(dict(before=before, after=after, ref="refs/heads/main"), repository)
    with verified_merge(repository, branch, before, after):
        if git("status", "--porcelain") or git("rev-parse", "HEAD").decode().strip() != before:
            raise ValueError("Main changed during the integration check")
        git("merge", "--ff-only", after)
        if bump:
            updated = increment(Path(PROPERTIES).read_bytes())
            git("commit", "-m", "Bump patch to " + updated, "-m", "Minecraft-Patch-For: " + after,
                "--", PROPERTIES)
    if bump:
        try:
            wide_check()
        except (ValueError, subprocess.CalledProcessError) as error:
            print("Skipped optional testing reminder:", error)
    print("Local main", git("rev-parse", "HEAD").decode().strip(),
          "version", ".".join(map(str, version(Path(PROPERTIES).read_bytes()))))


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
        updated = increment(content)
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
    if sys.argv[1:] == ["--record-wide-check"]:
        wide_check(record=True)
        sys.exit(0)
    if len(sys.argv) == 4 and sys.argv[1] == "--merge-local":
        merge_local(sys.argv[2], sys.argv[3])
        sys.exit(0)
    if os.environ.get("GITHUB_EVENT_NAME") != "push" or os.environ.get("GITHUB_REF") != "refs/heads/main":
        raise SystemExit("Expected a main push")
    publish(json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf8")),
            os.environ["GITHUB_REPOSITORY"])
