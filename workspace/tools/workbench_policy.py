"""Local merge policy. Release checks always evaluate their own exact candidate."""
from functools import lru_cache
from pathlib import Path
import re
import subprocess

import workbench as wb


def changed(root, base, head):
    raw = subprocess.check_output(["git", "-C", root, "diff", "--no-ext-diff", "--no-renames",
                                   "--name-only", "-z", base, head, "--"])
    return sorted(set(raw.decode().split("\0")) - {""})


def documentation(path):
    return path in {"README.md", "CHANGELOG.md", "AGENTS.md", "CONTRIBUTING.md"} or (
        path.startswith("docs/") and path.endswith((".md", ".txt")))


def equivalent(spec):
    """Only earlier commits of this branch separated by documentation are eligible."""
    head = spec["revision"]
    root = spec["checkout"]

    # Bound work even when the dashboard contains years of unrelated revisions.
    @lru_cache(1)
    def recent():
        return set(wb.ecosystem.git(Path(root), "rev-list", "--first-parent", "-32", head).split())

    @lru_cache(None)
    def matches(revision):
        if revision == head:
            return True
        if not re.fullmatch("[0-9a-f]{40}", revision):
            return False
        try:
            if revision not in recent():
                return False
            return all(map(documentation, changed(root, revision, head)))
        except subprocess.CalledProcessError:
            return False

    return matches


# Review is driven by changed production operations, not a feature title or a
# recommendation about where a utility should live.
SENSITIVE = re.compile(
    r"saveAdditional|loadAdditional|readAdditionalSaveData|addAdditionalSaveData|"
    r"serializeNBT|deserializeNBT|SavedData|DataFixer|DataMigrat|"
    r"insertItem|extractItem|removeItem|giveItem|dropItem|\.shrink\(|\.consume\(|"
    r"ItemTransaction|Transaction\.|handleServer|ServerPlayNetworking|"
    r"registerGlobalReceiver|Serverbound|PayloadRegistrar|sendToServer|"
    r"setBlockAndUpdate|destroyBlock\(|discard\(|changeDimension\(")
RISK_PATH = re.compile(r"(?:Migration|Rollback|ItemTransfer|Transaction|SavedData|Serverbound|"
                       r"InventoryTransfer|Payment|Recovery|Undo|SaveCodec|Persistence)[^/]*\.java$")
TEST = re.compile(r"/(?:test|playtest|gametest)/")


def review_reasons(root, base, head, paths):
    sources = [p for p in paths if p.endswith((".java", ".kt")) and not TEST.search(p)]
    reasons = []
    if len(sources) >= 10:
        reasons.append("broad production change")
    if any(RISK_PATH.search(p) for p in sources):
        reasons.append("state, transfer or recovery code")
    if sources:
        patch = subprocess.check_output(["git", "-C", root, "diff", "--no-ext-diff", "--no-textconv",
                                         "--no-renames", "-U0", base, head, "--", "*.java", "*.kt",
                                         ":(exclude)**/test/**", ":(exclude)**/playtest/**",
                                         ":(exclude)**/gametest/**"]).decode(errors="replace")
        if any(SENSITIVE.search(line) for line in patch.splitlines()
               if line.startswith(("+", "-")) and not line.startswith(("+++", "---"))):
            reasons.append("persistence, item custody, networking or world mutation")
    return reasons


# Narrowly listed pure helpers must have actual passing named tests on every
# target. New code defaults to gameplay, even when a planner finds a unit test.
PURE = {
    ("hammer", "src/main/java/net/j40climb/hammer/common/item/abilities/multiblock/MiningGeometry.java"):
        "MiningGeometryTest",
    ("builders-workshop", "src/main/java/net/j40climb/mallet/client/OutlineEdges.java"):
        "OutlineEdgesTest",
}


def policy(spec, base):
    from versioning.bump_patch import shipped
    from workbench_changes import version_input
    root, head = spec["checkout"], spec["revision"]
    paths = changed(root, base, head)
    production = [p for p in paths if shipped(p)]
    review = review_reasons(root, base, head, production)
    targets, units = set(), set()
    for path in production:
        if TEST.search(path) or re.search(r"/assets/[^/]+/lang/[^/]+\.json$", path):
            continue
        if path.startswith("versions/") and not path.endswith((".properties", ".gradle", ".gradle.kts")):
            affected = [t for t in spec["targets"] if version_input(spec["mod"], t,
                        wb.ecosystem.properties(Path(root) / "versions" / t / "gradle.properties"), path)]
            targets.update(affected or spec["targets"])
        elif path.startswith("src/"):
            source = path.split("/")[1]
            candidates = [t for t in spec["targets"] if source not in ("fabric", "neoforge")
                          or t.endswith("-" + source)]
            unit = PURE.get((spec["mod"], path))
            if not review and unit and source == "main":
                units.add(unit)
                continue
            # Explicit adapters and sensitive changes need each affected runtime.
            # Shared behavior uses one representative runtime per loader.
            if review or source in ("fabric", "neoforge"):
                targets.update(candidates)
            else:
                for loader in ("fabric", "neoforge"):
                    available = [t for t in candidates if t.endswith("-" + loader)]
                    if available:
                        preferred = "26.3-" + loader
                        targets.add(preferred if preferred in available else available[0])
    return dict(level="substantial" if review or targets else "routine", review=review,
                shipped=bool(production), gameplayTargets=sorted(targets), unitTests=sorted(units))


def sync_base(spec):
    """Merge a clean, advanced local base into the assigned feature before planning."""
    import workbench_queue as queue
    # A Wands upstream feature must never absorb changes from the private playtest branch.
    if spec["mod"] == "wands" or not spec["branch"].startswith("feature/"):
        return False
    if not (Path(spec["checkout"]) / ".git").exists():
        return False
    project = wb.catalog()[0][spec["mod"]]
    main = wb.HOME.parent / project["checkout"]
    root = Path(spec["checkout"])
    if not (main / ".git").exists():
        return False  # Planning or an isolated checkout without a local base.
    git = wb.ecosystem.git
    branch = project["branch"]
    if git(main, "branch", "--show-current") != branch or git(main, "status", "--porcelain"):
        raise ValueError("Expected a clean integration branch before syncing")
    base, head = git(main, "rev-parse", "HEAD"), spec["revision"]
    if git(root, "merge-base", head, base) == base:
        return False
    if spec["dirty"] or git(root, "status", "--porcelain"):
        raise ValueError("Commit the feature before integrating its base")
    preview = subprocess.run(["git", "-C", root, "merge-tree", "--write-tree", head, base],
                             capture_output=True, text=True)
    if preview.returncode:
        raise ValueError(f"Cannot integrate {branch} cleanly. Feature unchanged. "
                         + (preview.stderr or preview.stdout)[-700:])
    queue.assert_pinned(spec)
    if git(main, "rev-parse", "HEAD") != base:
        raise ValueError("Integration branch changed during preparation")
    git(root, "merge", "--no-edit", "--no-autostash", base)
    if git(root, "rev-parse", "HEAD^{tree}") != preview.stdout.splitlines()[0]:
        raise ValueError("Combined tree changed during preparation. Inspect the feature.")
    return True
