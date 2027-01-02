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


def classify(root, base, head, *, preview=False):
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
            # CI definitions never enter a local playtest jar. Still run CI on edits to them.
            workflow = preview and re.fullmatch(r"\.github/workflows/[\w.-]+\.ya?ml", path)
            if ((path not in PROSE and not workflow) or new != "100644"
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


def preview_source(root, head, mod, target, data):
    """Choose the nearest main attempt before checking its outcome. Never re-label a receipt."""
    if mod not in {"florafauna", "builders-workshop", "hammer", "frenchies"} or not SHA.fullmatch(head or ""):
        return head

    def relevant(spec):
        return (spec.get("mod") == mod and spec.get("branch") == "main" and not spec.get("dirty")
                and target in spec.get("targets", []))

    candidates = {j["spec"]["revision"] for j in data.get("queue", [])
                  if j.get("kind") == "parity" and j["state"] != "CANCELLED" and relevant(j["spec"])}
    candidates.update(r["revision"] for r in data.get("jobs", []) if relevant(r) and not r.get("queueId"))
    if head in candidates or not candidates:
        return head
    try:
        chain = git(root, "rev-list", "--first-parent", "-32", head).decode().split()
        for parent, tip in zip(chain[1:], chain):
            if not classify(root, parent, tip, preview=True):
                break
            if parent in candidates:
                return parent
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return head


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
