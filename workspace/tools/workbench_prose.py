"""Conservative, offline change classification shared with the pinned Actions workflow."""
import json
import os
from pathlib import Path
import re
import subprocess


# Reviewed human-facing paths only. Never infer prose from an extension or directory.
PROSE = frozenset({
    "README.md", "ARCHITECTURE.md", "INTEGRATIONS.md", "DEVELOPMENT.md",
    "docs/player-guide.md", "docs/changes.md", "docs/usage.md",
    "docs/architecture.md", "docs/known-limitations.md", "docs/roadmap.md",
    "docs/product-vision.md", "docs/behavior-decisions.md",
})
SHA = re.compile("[a-f0-9]{40}")


def git(root, *args):
    return subprocess.check_output(["git", "-C", root, *args], stderr=subprocess.DEVNULL)


def classify(root, base, head):
    """Require a complete, nonempty, fast-forward diff of normal text additions/edits."""
    try:
        if not all(isinstance(s, str) and SHA.fullmatch(s) for s in (base, head)) or base == head:
            return None
        git(root, "merge-base", "--is-ancestor", base, head)
        raw = git(root, "diff", "--no-ext-diff", "--no-renames", "--no-textconv", "--raw",
                  "-z", base, head, "--").decode("utf8").split("\0")
        paths = []
        for i in range(0, len(raw)-1, 2):
            old, new, _, _, change = raw[i].split()
            path = raw[i+1]
            if (path not in PROSE or new != "100644"
                    or (old, change) not in {(":000000", "A"), (":100644", "M")}):
                return None
            paths.append(path)
        for path in paths:
            content = git(root, "show", head + ":" + path).decode("utf8")
            if not content.strip() or "\0" in content:
                return None
        if paths:
            return dict(base=base, revision=head, paths=paths)
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return None


def hosted(root, event, payload, ref, head):
    if event == "push" and ref.startswith("refs/heads/"):
        if payload.get("after") == head and not any(payload.get(k) for k in ("created", "deleted", "forced")):
            return classify(root, payload.get("before"), head)
    if event == "pull_request" and ref.endswith("/merge") and SHA.fullmatch(head):
        pr = payload["pull_request"]
        base, tip = pr["base"]["sha"], pr["head"]["sha"]
        # Compare what the PR would actually land, including every commit.
        if git(root, "rev-list", "--parents", "-1", head).decode().split() == [head, base, tip]:
            return classify(root, base, head)
    return None


if __name__ == "__main__":
    env = os.environ
    result = None
    try:
        result = hosted(".", env["GITHUB_EVENT_NAME"], json.loads(Path(env["GITHUB_EVENT_PATH"]).read_bytes()),
                        env["GITHUB_REF"], env["GITHUB_SHA"])
    except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.SubprocessError):
        print("Scope unavailable. Run normal checks.")
    with open(env["GITHUB_OUTPUT"], "a", encoding="utf8") as stream:
        print("prose=" + ("true" if result else "false"), file=stream)
    print("Prose only. No build or gameplay required." if result else "Run normal checks.")
