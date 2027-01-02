"""Select integration checks for a committed feature and enforce them before fast-forward."""
from contextlib import contextmanager
from fnmatch import fnmatchcase
import json
import os
import sys
from pathlib import Path
import subprocess

import ecosystem
import workbench as wb
import workbench_integrations as checks
import workbench_queue as queue
from workbench_watch import documentation, version_only, workflow


def register(sub, extra):
    cli = sub.add_parser("integration-change", help="Preview or check a feature against its local main")
    cli.add_argument("mod")
    cli.add_argument("--branch", required=True)
    cli.add_argument("--run", action="store_true")
    cli.add_argument("--offline", action="store_true")
    cli.add_argument("--prepare", action="store_true", help="Integrate advanced main and refresh affected checks before merging")
    extra["integration-change"] = change
    cases = sub.add_parser("gameplay", help="Preview merge requirements or pin a protected gameplay check")
    commands = cases.add_subparsers(dest="operation", required=True)
    for op in ("begin", "preview"):
        cmd = commands.add_parser(op)
        cmd.add_argument("mod")
        cmd.add_argument("--branch", required=True)
        if op == "begin":
            for name in ("target", "scenario", "owner"):
                cmd.add_argument("--" + name, required=True)
            cmd.add_argument("--manual", action="store_true")
    end = commands.add_parser("finish")
    end.add_argument("key")
    end.add_argument("result", choices=("pass", "fail"))
    for name in ("evidence", "marker", "note"):
        end.add_argument("--" + name)
    def gameplay(**options):
        from workbench_gate import dispatch
        return dispatch(**options)
    extra["gameplay"] = gameplay
    seal = sub.add_parser("seal-parity", help="Archive a direct Full run under the checkout lock")
    seal.add_argument("key")
    def archive_direct(key):
        from workbench_gate import seal
        return seal(key)
    extra["seal-parity"] = archive_direct


def runtime(matrix, target, suite):
    """Compare only the pins and assertions consumed by this loader and suite."""
    if matrix["schemaVersion"] != 1:
        raise ValueError("Unknown provider matrix")
    game, loader = target.rsplit("-", 1)
    rows = matrix["versions"][matrix["aliases"].get(game, game)]
    selected = {}
    for name, row in rows.items():
        pins = row.get(loader) or row.get("both")
        if not pins:
            continue
        provider = matrix["providers"][name]
        if suite.get("renderer"):
            if name != suite["renderer"]:
                continue
        elif provider.get("clientOnly"):
            continue
        selected[name] = (pins, row.get("api"), provider)
    return selected


def version_input(mod, target, props, path):
    game, loader = target.rsplit("-", 1)
    directory, _, rest = path.removeprefix("versions/").partition("/")
    if rest == "gradle.properties":
        return directory == target
    if mod == "frenchies":
        shared = "26.3" if game.startswith("26.4.") else game
        if rest.startswith("target/playtest/"):
            return directory == shared + "-neoforge"
        if rest.startswith("resources/"):
            return directory == shared
    if mod == "hammer" and rest.startswith("target/main/"):
        shared = props.get("shared_target_version", game)
        return directory in (shared, props.get("loader_target_version", shared) + "-" + loader)
    return directory in (game, game + "-shared", target, props.get("shared_target"))


def applies(path, target, suite, mod, props):
    """Unknown shared inputs conservatively affect each suite involving this mod."""
    loader = target.rsplit("-", 1)[1]
    parts = path.split("/")
    if documentation(path) or workflow(path) or path.startswith(("docs/", ".github/", "src/test/")):
        return False
    if path in (".gitignore", ".gitattributes", "LICENSE", "LICENSE.md"):
        return False
    if path.startswith("versions/"):
        if not version_input(mod, target, props, path) or "/target/test/" in path:
            return False
        if "/target/playtest/" in path:
            return suite["kind"] == ("lights" if mod == "frenchies" else "combined")
    if path.startswith("src/"):
        source = parts[1].lower()
        if source.startswith(("fabric", "neoforge")) and not source.startswith(loader):
            return False
        if source in ("fabrictest", "neoforgetest", "lifecycle"):
            return False
        if "gametest" in source:
            return suite["kind"] == "providers"
        if "playtest" in source and (suite["kind"] == "providers" or
                                     (mod == "frenchies" and suite["kind"] == "combined")):
            return False
    if path in ("fabric.gradle", "gradle/fabric.gradle", "neoforge.gradle", "gradle/neoforge.gradle"):
        return parts[-1] == loader + ".gradle"
    if parts[-1] == "MiningLightSodiumMixin.java":
        return suite.get("renderer") == "sodium"
    if mod == "frenchies" and ("MiningLight" in parts[-1] or parts[-1] in
                              ("AdventureOutfitPlaytest.java", "test_mining_light.ps1")):
        return suite["kind"] == "lights"
    if path in ("scripts/test_integrations.ps1", "scripts/test_hammer.ps1"):
        return suite["kind"] == "combined"
    if path == "scripts/provider_matrix.py":
        return suite["kind"] in ("lights", "providers")
    if path == "scripts/test_dev_world.ps1":
        return suite["kind"] == ("lights" if mod == "frenchies" else "combined")
    if path.startswith("scripts/test_") and path.endswith(".py"):
        return False
    return True


def feature_cases(spec, suite, changed, properties):
    """One representative runtime per affected boundary, respecting loader-specific sources."""
    preferred = ecosystem.ITERATION_TARGET

    def priority(target):
        game, loader = target.rsplit("-", 1)
        return target != preferred, game != ecosystem.ITERATION_GAME, loader != ecosystem.ITERATION_LOADER, target

    targets = sorted(spec["targets"], key=priority)
    cases = {}
    for path in sorted(changed):
        if ("playtest" in path.lower() or "gametest" in path.lower()) and path.endswith(
                ("fabric.mod.json", "neoforge.mods.toml")):
            continue  # Test-client mixin metadata is not a change to the installed mod.
        for name, rules in suite["featurePaths"].items():
            patterns = rules.get("*", []) + rules.get(spec["mod"], [])
            if not any(fnmatchcase(path.rsplit("/", 1)[-1], pattern) for pattern in patterns):
                continue
            for target in targets:
                if applies(path, target, suite, spec["mod"], properties.get(target, {})):
                    cases.setdefault(target, set()).add(name)
                    break
    # Explicitly paired branches are a coordinated integration, even for new file names.
    if os.environ.get("MINECRAFT_PAIRED_FEATURES") and targets:
        cases.setdefault(targets[0], set()).update(suite["scenarios"])
    return cases


# These standalone clients have their own launchers. Keep executing the normal plan
# until protected checks and observed integration outcomes justify a narrower one.
MULTIPLAYER_SCRIPTS = {
    "frenchies": "scripts/test_delivery_multiplayer.ps1",
    "florafauna": "scripts/test_husk_multiplayer.ps1",
}


def immediate(suite, paths, lines, sensitive):
    """Keep unknown wiring and sensitive operations conservative. Sample only shared code."""
    for path in paths:
        if path.startswith("src/main/resources/assets/") and "/lang/" in path:
            continue
        if sensitive or not path.startswith("src/") or not path.endswith((".java", ".kt")):
            return True
        if path.startswith(("src/fabric/", "src/neoforge/")):
            return True
        terms = suite.get("featureTerms", ["mininglight", "mining_light", "sodium", "lighting"])
        wiring = ("mixin", "registration", "registries", "integration", "platform", "entrypoint")
        if any(term in path.lower() or term in lines for term in (*terms, *wiring)):
            return True
    return False


def affected(spec, base, contracts, focused=None, comparison=None):
    path = Path(spec["checkout"])
    head, mod = spec["revision"], spec["mod"]
    raw = subprocess.check_output(["git", "-C", path, "diff", "--no-renames", "--name-only", "-z", base, head, "--"])
    changed = set(raw.decode("utf8").split("\0")) - {""}
    if "gradle.properties" in changed and version_only(spec, base):
        changed.remove("gradle.properties")
    registry = checks.read(wb.HOME / "ecosystem.json")
    matrix = "gradle/providers.json"
    pins = None
    if matrix in changed:
        changed.remove(matrix)
        def manifest(ref):
            return json.loads(ecosystem.git(path, "show", ref + ":" + matrix).lstrip("\ufeff"))
        # Removing or corrupting the matrix must never silently drop required checks.
        after = manifest(head)
        for target in spec["targets"]:
            game, loader = target.rsplit("-", 1)
            rows = after["versions"][after["aliases"].get(game, game)]
            for name, row in rows.items():
                for pin in row.get(loader) or row.get("both") or ():
                    ecosystem.validate_runtime_pin(registry, target, name, pin)
        before = manifest(base) if ecosystem.git(path, "ls-tree", base, "--", matrix) else None
        pins = before, after
    import workbench_policy as policy
    lines = policy.changed_lines(policy.source_diff(path, base, head))
    sensitive = bool(policy.review_reasons(path, base, head, changed, lines))
    text = "\n".join(lines).lower()
    version_targets = None
    selected = set()
    script = MULTIPLAYER_SCRIPTS.get(mod)
    compare = comparison is not None and script in changed
    if compare:
        comparison.update(script=script, proposedExclusions=set())
    properties = {target: ecosystem.properties(path / "versions" / target / "gradle.properties")
                  for target in spec["targets"]} if any(p.startswith("versions/") for p in changed) else {}
    for name, suite in checks.suites().items():
        if mod not in checks.participants(suite, contracts):
            continue
        if suite["kind"] == "combined":
            for target, names in feature_cases(spec, suite, changed, properties).items():
                selected.add((name, target))
                if focused is not None:
                    focused[name, target] = [s for s in suite["scenarios"] if s in names]
            continue
        sampled = set()
        for target in sorted(spec["targets"], key=lambda t: (not t.startswith(ecosystem.ITERATION_GAME + "-"), t)):
            def relevant(p):
                return applies(p, target, suite, mod, properties.get(target, {}))
            relevant_paths = [p for p in changed if relevant(p)]
            pin_changed = (pins and suite["owner"] == mod and ("providers" in suite or "renderer" in suite)
                           and (pins[0] is None or runtime(pins[0], target, suite) != runtime(pins[1], target, suite)))
            if pin_changed:
                selected.add((name, target))
            if immediate(suite, relevant_paths, text, sensitive):
                loader = target.rsplit("-", 1)[1]
                if not sensitive and all(p.startswith("src/main/") for p in relevant_paths):
                    if suite["kind"] == "providers" and not ecosystem.expected_providers(registry, suite, target):
                        continue
                    # Stonecutter guards, replacement rules and explicit target trailers
                    # can put the changed behavior outside the iteration runtime.
                    if version_targets is None:
                        version_targets = set(policy.policy(spec, base)["versionTargets"])
                    if loader in sampled and target not in version_targets:
                        continue
                    sampled.add(loader)
                selected.add((name, target))
                if (compare and not pins and suite["kind"] == "providers"
                        and not any(map(relevant, changed - {script}))):
                    comparison["proposedExclusions"].add((name, target))
    return selected


def main_snapshot(project):
    # A namespace change can make the old main unsuitable for building.
    # It is only the Git comparison base, never a runtime participant here.
    path = wb.HOME.parent / project["checkout"]
    if ecosystem.git(path, "branch", "--show-current") != "main" or ecosystem.git(path, "status", "--porcelain"):
        raise ValueError("Integration checks require a clean feature and main")
    return dict(checkout=str(path), revision=ecosystem.git(path, "rev-parse", "HEAD"))


def plan(mod, branch, offline=False, comparison=None):
    if not branch.startswith("feature/"):
        raise ValueError("Choose a committed feature branch")
    projects, contracts = wb.catalog()
    spec = queue.build_spec(mod, branch, "Full", offline)
    base = main_snapshot(projects[mod])
    if spec["dirty"]:
        raise ValueError("Integration checks require a clean feature and main")
    ancestor = ecosystem.git(spec["checkout"], "merge-base", base["revision"], spec["revision"])
    if ancestor != base["revision"]:
        raise ValueError("Integrate the latest main before checking this feature")
    focused = {}
    selected = affected(spec, ancestor, contracts, focused, comparison)
    specs = {mod: spec}
    paired = set(filter(None, os.environ.get("MINECRAFT_PAIRED_FEATURES", "").split(",")))
    if paired - {key for key, value in projects.items() if value["kind"] == "mod"}:
        raise ValueError("Unknown companion in MINECRAFT_PAIRED_FEATURES")
    suites = checks.suites()
    for name, target in sorted(selected):
        scope = checks.scoped_suite(suites[name], focused.get((name, target)))
        for other in checks.participants(scope, contracts):
            if other not in specs:
                other_spec = queue.build_spec(other, branch if other in paired else "main", "Full", offline)
                if other in paired:
                    tip = main_snapshot(projects[other])["revision"]
                    if ecosystem.git(other_spec["checkout"], "merge-base", tip, other_spec["revision"]) != tip:
                        raise ValueError("Integrate the latest companion main for " + other)
                if other_spec["dirty"]:
                    raise ValueError("Dirty integration companion: " + other)
                specs[other] = other_spec
    states = {}
    for key, participant in specs.items():
        projects[key].update(checkout=participant["checkout"], targets=participant["targets"])
        states[key] = participant["revision"]
    history = []
    if wb.DB.exists():
        with wb.database(readonly=True) as con:
            history = list(wb.rows(con, "integration"))
    rows = []
    # A failed optional target for these same inputs is an actual blocker.
    if selected or history:
        for row in checks.report(states, projects, contracts, history, focused, development=True):
            pair = row["suite"], row["target"]
            if (row.get("id") and row.get("mod") == mod and row["status"] in LAUNCH_STATES):
                selected.add(pair)
            if pair in selected:
                rows.append(row)
    if {(r["suite"], r["target"]) for r in rows} != selected:
        raise ValueError("Incomplete integration plan")
    return base, specs, contracts, rows


LAUNCH_STATES = {"PENDING", "FAIL", "RUNNING", "INTERRUPTED", "SUPERSEDED"}


def describe_launch(mod, revision, rows):
    pending = {}
    for row in rows:
        if row["status"] in LAUNCH_STATES:
            pending.setdefault(row["suite"], []).append(row["target"])
    details = " | ".join(f"{suite} ({len(targets)}): {', '.join(targets)}" for suite, targets in pending.items())
    return f"Workbench plan for {mod} {revision[:12]}: " + (details or "no new launches")


def refresh_base(mod, branch, offline):
    """An advanced base is combined and retested in the feature, never on main."""
    import workbench_policy as policy
    import workbench_flow as flow
    import workbench_pilot as pilot
    spec = queue.build_spec(mod, branch, "Full", offline)
    workflows = []
    if wb.DB.exists():
        with wb.database(True) as con:
            for work in wb.rows(con, "workflow"):
                if (work["mod"], work["branch"], work["scope"]) != (mod, branch, "Full"):
                    continue
                history = flow.steps(con, work["id"])
                if not any(s["step"] in ("landed", "close") for s in history):
                    workflows.append(work["id"])
            if any(j["state"] in queue.PENDING and j["spec"].get("checkout") == spec["checkout"]
                   for j in wb.queue_rows(con)):
                raise ValueError("Wait for the active feature check before preparing a merge")
    if not policy.sync_base(spec):
        return
    print(f"Integrated local main into {branch}. Rechecking the combined feature.", file=sys.stderr)
    for key in workflows:
        attempt = flow.submit(key, offline=offline)
        outcome = pilot.execute(attempt["id"])
        if not outcome["passed"]:
            raise ValueError(f"Combined feature checks failed: {outcome}")
    if not workflows:
        spec = queue.build_spec(mod, branch, "Full", offline)
        base = main_snapshot(wb.catalog()[0][mod])["revision"]
        if policy.policy(spec, base)["shipped"]:
            with wb.database() as con:
                if pilot.merge_receipt(con, spec):
                    return
                job = queue.insert(con, spec, build_pin=pilot.identity(pilot.pins(spec)))
            if queue.run(selected=[job]).get(job) != "PASS":
                raise ValueError("Combined feature Full parity failed")


def change(mod, branch, run=False, offline=False, prepare=False):
    if prepare:
        if not run:
            raise ValueError("Preparing a merge requires --run")
        refresh_base(mod, branch, offline)
    superseded = set()
    comparison = {}
    if run:
        wb.DATA.mkdir(exist_ok=True)
        paired = set(filter(None, os.environ.get("MINECRAFT_PAIRED_FEATURES", "").split(",")))
        with checks.integration_lease({mod, *paired}, branch) as owner:
            if not owner:
                raise ValueError("Integration run already active for " + branch)
            base, specs, contracts, rows = plan(mod, branch, offline, comparison)
            print(describe_launch(mod, specs[mod]["revision"], rows), file=sys.stderr, flush=True)
            checks.run_ready(rows, specs, contracts, offline, LAUNCH_STATES)
            for name, spec in specs.items():
                try:
                    queue.assert_pinned(spec)
                except queue.Superseded:
                    superseded.add(name)
            if main_snapshot(wb.catalog()[0][mod]) != base:
                superseded.add(mod)
    else:
        base, specs, contracts, rows = plan(mod, branch, offline, comparison)
    result = assessment(mod, branch, base, specs, rows, superseded)
    if comparison:
        omitted = comparison["proposedExclusions"]
        outcomes = [dict(suite=r["suite"], target=r["target"], status=r["status"], receipt=r.get("id"))
                    for r in rows if (r["suite"], r["target"]) in omitted]
        report = dict(mod=mod, revision=result["revision"], base=result["base"], script=comparison["script"],
                      mode="compare-only", actual=len(rows), proposed=len(rows) - len(outcomes),
                      proposedExclusions=outcomes, superseded=sorted(superseded),
                      requires=["Test-BackgroundClients.ps1", "protected multiplayer scenario"],
                      failures=[r for r in outcomes if r["status"] == "FAIL"])
        result["selectionComparison"] = report
        if run:
            with wb.database() as con:
                wb.append(con, "selection-comparison", wb.now(), report)
    return result


def assessment(mod, branch, base, specs, rows, superseded=()):
    return dict(mod=mod, branch=branch, base=base["revision"], revision=specs[mod]["revision"],
                superseded=sorted(superseded), items=rows,
                passed=not superseded and all(r["status"] in ("PASS", "UNAVAILABLE") for r in rows))


@contextmanager
def verified_merge(repository, branch, before, after):
    """Re-read receipts inside the serialized merge, without launching a client under a build lock."""
    projects, _ = wb.catalog()
    mod = next((m for m,p in projects.items() if (p["kind"] == "mod" or m == "brine") and p["repository"] == repository), None)
    if not mod or (wb.HOME.parent / projects[mod]["checkout"]).resolve() != Path.cwd().resolve():
        raise ValueError("Merge must use the registered main checkout")
    wb.DATA.mkdir(exist_ok=True)
    # Independent chats may finish together. Rebuild the evidence plan only
    # after our turn arrives, since the prior merge can change companion pins.
    with queue.turn(wb.DATA / "integration-merge.lock"):
        import workbench_flow as flow
        if mod == "brine":
            from brine_release import full
            spec = queue.build_spec(mod, branch, "Full", True)
            if spec["dirty"] or spec["revision"] != after:
                raise ValueError("Expected the clean Brine feature tip")
            # Brine still requires a coordinated Full handoff for a prose-only merge.
            from workbench_prose import classify
            if classify(Path.cwd(), before, after):
                result = dict(mod=mod, branch=branch, base=before, revision=after, passed=True, items=[])
                ready = flow.capture_handoffs(result)
                approval = dict(shipped=False, cases=[])
                if ready and all(row.get("evidence") == approval for row in ready):
                    flow.require_handoff(result, ready, approval)
                    queue.assert_pinned(spec)
                    yield
                    flow.record_landing(ready, after)
                    return
            job = full(spec)
            with wb.database(True) as con:
                if not any(row["branch"] == branch and row["status"] == "HANDOFF"
                           and row.get("revision") == after and row.get("scope") == "Full"
                           and any(step.get("queueId") == job["id"] and step["id"] == row["submission"]
                                   for step in row["history"]) for row in flow.workflows(con, mod)):
                    raise ValueError("Brine requires the matching Full workflow handoff")
            queue.assert_pinned(spec)
            yield
            return
        from versioning.bump_patch import verified_landing
        base, specs, _, rows = plan(mod, branch, False)
        result = assessment(mod, branch, base, specs, rows)
        if (result["base"], result["revision"]) != (before, after) or not result["passed"]:
            raise ValueError("Affected integrations are missing, stale or unsuccessful. Run the Workbench preflight.")
        import workbench_gate as gate
        ready = flow.capture_handoffs(result)
        approval = gate.verify(specs[mod], before)
        if wb.DB.exists():
            flow.require_handoff(result, ready, approval)
        for spec in specs.values():
            queue.assert_pinned(spec)
        if main_snapshot(projects[mod]) != base:
            raise ValueError("Main moved during verification")
        yield
        if ready:
            for spec in specs.values():
                queue.assert_pinned(spec)
            for row in rows:
                if row["status"] == "PASS":
                    checks.verify_evidence(row)
            flow.record_landing(ready, verified_landing(after))
