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
                       r"InventoryTransfer|Payment|Refund|Recovery|Undo|SaveCodec|Persistence|"
                       r"ItemConversion|StackConversion|HammerEnchantments)[^/]*\.(?:java|kt)$", re.I)
ITEM_OPERATION = re.compile(
    r"\b\w*(?:refund|rollback|roll_back|recover|reimburse|migrat|restoreItems?|restoreStack|"
    r"returnItems?|returnStack|convertStack|convertItem|convertLegacy|upgradeStack|upgradeItem)"
    r"\w*\s*\(|\b(?:HammerEnchantments|ItemStack\w*|Stack\w*)\s*\.\s*normalize\s*\(|"
    r"\b(?:normalize|convert|upgrade)\w*\s*\(\s*(?:ItemStack\s+|stack\b|itemStack\b)", re.I)
TEST = re.compile(r"/(?:test|playtest|gametest)/")


def source_diff(root, base, head, context=0):
    patch = subprocess.check_output(["git", "-C", root, "diff", "--no-ext-diff", "--no-textconv",
                                     "--no-renames", f"-U{context}", base, head, "--", "*.java", "*.kt",
                                     ":(exclude)**/test/**", ":(exclude)**/playtest/**",
                                     ":(exclude)**/gametest/**"]).decode(errors="replace")
    return patch.splitlines()


def changed_lines(diff):
    return [line[1:].strip() for line in diff
            if line.startswith(("+", "-")) and not line.startswith(("+++ ", "--- "))]


def review_reasons(root, base, head, paths, lines=None):
    sources = [p for p in paths if p.endswith((".java", ".kt")) and not TEST.search(p)]
    reasons = []
    if len(sources) >= 10:
        reasons.append("broad production change")
    if any(RISK_PATH.search(p) for p in sources):
        reasons.append("state, transfer or recovery code")
    if sources:
        if lines is None:
            lines = changed_lines(source_diff(root, base, head))
        if any(SENSITIVE.search(line) for line in lines):
            reasons.append("persistence, item custody, networking or world mutation")
        # A Move plan can transfer a displaced cell through the engine without
        # calling a refund method itself. Include removal of the operation too.
        move = any(p.endswith(("/edit/MalletPlanner.java", "/edit/Plan.java")) for p in sources)
        if any(ITEM_OPERATION.search(line) or (move and re.search(r"\bdisplaced\b", line))
               for line in lines if not line.startswith(("//", "/*", "*"))):
            reasons.append("item conversion, refund, rollback or recovery")
    return reasons


VERSION = re.compile(r"(?<![\w.])((?:1\.\d+\.\d+|2\d\.\d+(?:\.\d+)?))(?!\w|\.\d)(?:-(fabric|neoforge)\b)?", re.I)


def guarded_targets(diff, available):
    """Read both sides, including unchanged enclosing Stonecutter directives."""
    import operator
    ops = {"<": operator.lt, ">": operator.gt, "<=": operator.le, ">=": operator.ge,
           "==": operator.eq, "=": operator.eq, "!=": operator.ne}

    def matches(expr, target):
        game, loader = target.rsplit("-", 1)
        if expr in ("fabric", "neoforge"):
            return loader == expr
        test = re.fullmatch(r"(<=|>=|==|!=|[<>=])?\s*(\d+(?:\.\d+)+)", expr)
        if not test:
            return None
        version = lambda value: tuple(map(int, value.split(".")))
        return ops[test[1] or "="](version(game), version(test[2]))

    selected = set()
    for sign in "+-":
        stack = []
        for line in diff:
            if line.startswith("diff --git "):
                stack.clear()
                continue
            if not line.startswith((sign, " ")):
                continue
            body = line[1:].strip().removeprefix("*/").strip()
            if body.startswith("//?"):
                token = body[3:].strip()
                if token.startswith("}") and stack:
                    active, remaining = stack.pop()
                    if line.startswith(sign):
                        selected.update(active)
                    token = token[1:].strip()
                    if not token.startswith("else"):
                        continue
                    token = token[4:].strip()
                else:
                    remaining = stack[-1][0] if stack else set(available)
                if not token.endswith("{"):
                    continue
                if token.startswith("if "):
                    terms = [s.strip() for s in token[3:-1].split("&&")]
                    possible, definite = set(), set()
                    for target in remaining:
                        results = [matches(term, target) for term in terms]
                        if False not in results:
                            possible.add(target)
                        if all(results):
                            definite.add(target)
                    stack.append((possible, remaining - definite))
                else:
                    stack.append((remaining, set()))
            if stack and line.startswith(sign):
                selected.update(stack[-1][0])
    return selected


def version_targets(root, base, head, available, lines, shared):
    """Add named runtimes across the full range, including a fix followed by a cleanup."""
    # A root commit's diff uses the empty tree, which is not a commit range.
    revisions = [head] if base == "4b825dc642cb6eb9a060e54bf8d69288fbee4904" else [base + ".." + head]
    messages = subprocess.check_output(["git", "-C", root, "log", "--format=%B", *revisions, "--"]
                                       ).decode(errors="replace")
    targets = set()
    for row in messages.splitlines():
        if row.lower().startswith("minecraft-targets:"):
            requested = row.split(":", 1)[1].replace(",", " ").split()
            if not requested:
                raise ValueError("Invalid Minecraft-Targets declaration: " + row)
            for value in requested:
                matches = {a for a in available if value in (a, a.rsplit("-", 1)[0])}
                if not matches:
                    raise ValueError("Invalid Minecraft-Targets declaration: " + row)
                targets.update(matches)
    # Loader-only and version adapters already select all applicable targets.
    if not shared:
        return targets
    hints = [line for line in lines if "//?" not in line and
             (line.startswith(("//", "*", "/*")) or '"' in line)]
    for version, loader in VERSION.findall(messages + "\n" + "\n".join(hints)):
        for target in available:
            game, platform = target.rsplit("-", 1)
            if game == version or game.startswith(version + "."):
                if not loader or platform == loader.lower():
                    targets.add(target)
    return targets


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
    from workbench_regressions import requirements
    root, head = spec["checkout"], spec["revision"]
    paths = changed(root, base, head)
    production = [p for p in paths if shipped(p)]
    sources = [p for p in production if not TEST.search(p) and p.endswith((".java", ".kt"))]
    shared = any(p.startswith(("src/main/", "src/generated/", "src/transfer/")) for p in production
                 if not TEST.search(p) and not re.search(r"/assets/[^/]+/lang/[^/]+\.json$", p))
    # Full context keeps enclosing guards even when only the body changed.
    diff = source_diff(root, base, head, 1000000 if shared else 0) if sources else []
    lines = changed_lines(diff)
    review = review_reasons(root, base, head, production, lines)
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
                        preferred = wb.ecosystem.ITERATION_GAME + "-" + loader
                        targets.add(preferred if preferred in available else available[0])
    versions = set()
    if production:
        shared_diff = []
        include = False
        for line in diff:
            if line.startswith("diff --git "):
                include = line.startswith(("diff --git a/src/main/", "diff --git a/src/generated/",
                                           "diff --git a/src/transfer/"))
            if include:
                shared_diff.append(line)
        versions = version_targets(root, base, head, spec["targets"], changed_lines(shared_diff), shared)
        versions.update(guarded_targets(shared_diff, spec["targets"]))
    targets.update(versions)
    methods, cases = requirements(spec["mod"], sources, spec["targets"], targets)
    targets.update(cases)
    return dict(level="substantial" if review or targets else "routine", review=review,
                shipped=bool(production), gameplayTargets=sorted(targets), unitTests=sorted(units | methods),
                versionTargets=sorted(versions), gameplayCases=cases)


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
