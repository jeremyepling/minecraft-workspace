"""Local failure observations, reviewed comparisons and diff-based check suggestions."""
from pathlib import Path
import re
import subprocess

import workbench as wb
import workbench_ownership


def commands(sub):
    t = sub.add_parser("triage", help="Inspect archived failure evidence without retrying")
    t.add_argument("--mod")
    t.add_argument("--offset", type=int, default=0)
    c = sub.add_parser("compare", help="Record a reviewed failed case and its passing control")
    c.add_argument("failure", help="Indexed report ID or unique SHA-256")
    c.add_argument("control", help="Indexed report ID or unique SHA-256")
    for name in ("case", "target", "revision", "control-revision", "assertion", "evidence"):
        c.add_argument("--" + name, required=True)
    c.add_argument("--change", required=True, choices=("gameplay", "fixture", "environment", "unknown"))
    r = sub.add_parser("regress", help="Plan checks for a registered checkout without running them")
    r.add_argument("mod")
    r.add_argument("--branch", default="main")
    r.add_argument("--base", help="Full commit SHA to compare directly with the working tree")
    r.add_argument("--scope", choices=("Iterate", "Full"), default="Iterate")


# Return only a predetermined hint. Logs may contain credentials or unrelated text.
SIGNALS = [
    ("environment", ("unsupported class file major version", "requires java", "dependency requires at least jvm runtime version", "java_home is set to",
                     "invalid source release", "invalid target release"),
     "Compare the Gradle JVM and selected toolchain with the target requirements."),
    ("environment", ("access is denied", "permission denied", "could not lock", "timeout waiting to lock"),
     "Check access and the current lock owner before attempting another run."),
    ("fixture", ("baseline changed", "baseline contains", "baseline stations", "matching world"),
     "Check the archive's target, loaded mod IDs and requested stations before launching gameplay."),
    ("inputs", ("artifact hash", "build inputs changed"),
     "Verify the pinned inputs, matching archive and artifact digest."),
    ("build", ("compilation failed", "cannot find symbol", "compilation error"),
     "Inspect the first compiler diagnostic for the affected target."),
]


def hint(job):
    if job["state"] == "BLOCKED":
        return "dependency", "Inspect the source attempt first."
    if job["state"] == "SUPERSEDED":
        return "superseded", "Inspect the newer revision before submitting a replacement."
    if job["state"] == "INTERRUPTED":
        return "interrupted", "Check for surviving workers and incomplete output."
    if re.fullmatch("[0-9a-f]{32}", job["id"]):
        try:
            with (wb.DATA / "runs" / job["id"] / "run.log").open("rb") as f:
                size = f.seek(0, 2)
                f.seek(max(0, size - 131072))
                tail = f.read(131072).decode(errors="replace").lower()
            for category, patterns, action in SIGNALS:
                if any(p in tail for p in patterns):
                    return category + " suspected", action
        except OSError:
            pass
    return "unknown", "Inspect the first failure in the captured log and verify the runtime."


def failures(jobs, queue, reports, comparisons, restarts=(), multiplayer=()):
    result = []
    for run in multiplayer:
        if run["outcome"] == "FAIL":
            result.append(dict(kind="multiplayer", mod=run["mod"], id=run["id"], stamp=run["stamp"],
                               revision=run["revision"], target=run["target"], case=run["case"],
                               classification=run["failure"], next=f"Inspect {run['path']}/gradle.log"))
    for run in restarts:
        if run["outcome"] == "FAIL":
            station = run.get("scenario") in ("field-day-station", "field-day-two-player")
            result.append(dict(kind="restart", mod=run["mod"], id=run["id"], stamp=run["stamp"],
                               revision=run["revision"], target=run["target"], case=run["failure"],
                               classification="station" if station else "assertion",
                               next=(f"Inspect {run['path']}/phase-{run['failurePhase']}.log" if station
                                     else "Inspect saved teams and the phase 2 log.")))
    linked = {j["id"] for j in queue}
    for job in queue:
        if job["state"] not in ("FAIL", "INTERRUPTED", "SUPERSEDED", "BLOCKED"):
            continue
        spec = job["spec"]
        category, action = hint(job)
        result.append(dict(kind=spec["kind"], mod=job["mod"], id=job["id"], stamp=job["queued"],
                           revision=spec["revision"], dirty=spec.get("dirty"), state=job["state"],
                           target=spec.get("target") or ", ".join(spec["targets"]), source=spec.get("source"),
                           retryOf=job.get("retryOf"), classification=category, next=action))
    for job in jobs:
        if job["outcome"] in ("FAIL", "INTERRUPTED") and job.get("queueId") not in linked:
            result.append(dict(kind="parity", mod=job["mod"], id=job["id"], stamp=job["stamp"],
                               revision=job["revision"], dirty=job["local"], target=", ".join(job["targets"]),
                               classification="unknown", next="Inspect the original parity output before retrying."))
    for report in reports:
        for case in dict.fromkeys(report["failures"]):
            reviews = [c for c in comparisons if c["failure"] == report["id"] and c["case"] == case]
            latest = reviews[0] if reviews else {}
            result.append(dict(kind="report", mod=report["mod"], id=report["id"], case=case,
                               stamp=report["stamp"], revision=latest.get("revision"), target=latest.get("target"),
                               classification=("reviewed " + latest["change"]) if reviews else "unclassified",
                               next=latest.get("assertion", "Reproduce on pinned inputs and isolate one change."),
                               comparisons=reviews))
    return sorted(result, key=lambda r: r["stamp"], reverse=True)


def triage(mod=None, offset=0):
    if offset < 0:
        raise ValueError("Expected a non-negative offset")
    with wb.database(readonly=True) as con:
        items = failures(wb.history(con), list(wb.queue_rows(con)), wb.rows(con, "report"),
                         list(wb.rows(con, "comparison")), wb.rows(con, "restart"), wb.rows(con, "multiplayer"))
    matches = [r for r in items if mod is None or mod == r["mod"]]
    return dict(total=len(matches), items=matches[offset:offset+20])


def checked_case(reports, key, case, failed):
    matches = [r for r in reports if key in (r["id"], r["digest"])]
    if len(matches) != 1:
        raise ValueError("Use one exact indexed report ID. Refresh the archive first.")
    report = matches[0]
    path = (wb.HOME / report["source"]).resolve(strict=True)
    if not path.is_relative_to((wb.HOME / "evidence").resolve()) or path.suffix.lower() != ".xml":
        raise ValueError("Expected an archived XML report")
    digest, cases = wb.report_cases(path)
    if digest != report["digest"]:
        raise ValueError("Archived report changed since indexing")
    selected = [c for c in cases if c.get("name") == case]
    if len(selected) != 1 or selected[0].find("skipped") is not None:
        raise ValueError("Expected exactly one executed instance of the named case")
    item = selected[0]
    if (item.find("failure") is not None or item.find("error") is not None) != failed:
        raise ValueError("Expected the case to fail in the first report and pass in the second")
    return report, item.get("classname")


def commit(folder, sha):
    if not re.fullmatch("[a-f0-9]{40}", sha):
        raise ValueError("Expected a full lowercase commit SHA")
    if wb.ecosystem.git(folder, "cat-file", "-t", sha) != "commit":
        raise ValueError("Expected a commit in the owning repository")
    return sha


def compare(failure, control, case, target, revision, control_revision, assertion, evidence, change):
    """Validate the two XML observations. Revision attribution and diagnosis come from the reviewer."""
    with wb.database(readonly=True) as con:
        reports = list(wb.rows(con, "report"))
    red, red_class = checked_case(reports, failure, case, True)
    green, green_class = checked_case(reports, control, case, False)
    mod = red["mod"]
    if green["mod"] != mod or green_class != red_class:
        raise ValueError("Expected the same mod and test class")
    project = wb.catalog()[0][mod]
    if target not in project["targets"] or not all(s.strip() for s in (case, assertion, evidence)):
        raise ValueError("Expected a declared target, named assertion and evidence of the isolated change")
    folder = wb.HOME.parent / project["checkout"]
    record = dict(mod=mod, failure=red["id"], control=green["id"], case=case, target=target,
                  revision=commit(folder, revision), controlRevision=commit(folder, control_revision),
                  assertion=assertion, evidence=evidence, change=change, attribution="reviewer")
    with wb.database() as con:
        wb.append(con, "comparison", wb.now(), record)
    return record


# Patterns match changed paths. Class names identify fixtures to inspect, never executed coverage.
# Match Java basenames so docs, resource names and parent directories cannot trigger benchmarks.
MEASURE = r"(?:MalletMeasure|MalletRuler|PreviewBenchmark)"
SURFACE = r"(?:SurfaceFinder|SurfaceBenchmark|Extrusion|BrushSelection|WorkshopSelection|SelectionBox)"
POINT = r"(?:Plan|PointHash)"
OUTLINE = r"(?:OutlineEdges|WorkshopRender|WorkshopOutline|MalletGhost)"
WIRE = r"(?:BrushPackets|BrushTransport|BrushNetwork|OutlineCodec)"
WHEEL = r"(?:WheelMesh|Radial\w*)"


def java(*names):
    return r"(?:^|/)(?:" + "|".join(names) + r")(?:Test)?\.java$"


RULES = {
    "brine": [
        (r"^pack-client/", "JUnit", "BrineChatTest", "Only addressed prompts reach the private client."),
        (r"^(pack-client/|scripts/|experiments/pack-)", "ScriptedClient", "check-pack-context.py",
         "Check the loaded client, matching host, typed context, saved results and refusal."),
        (r"^(packages/|scripts/)", "Node", "pack-voice.test.mjs", "Verify host routing and isolated replies."),
    ],
    "hammer": [
        ("mininglight|renderer|sodium", "GameTest", "HammerLightingGameTests",
         "Verify light behavior without a renderer first. Check mining-light-sodium only on supported targets. "
         "A rendered light alone does not verify the cut or cancellation."),
        ("mining|hammeritem|tunnel|dimension", "GameTest", "HammerMiningGameTests",
         "Check hammer:hammer_mining_cross_dimension and hammer:hammer_tunnel_gaps. A pending cut must stay in its level."),
        (java("MiningGeometry"), "JUnit", "MiningGeometryTest",
         "Check fixed shapes, traversal order and the vein limit."),
        (java("OreDepositSearch"), "JUnit", "OreDepositSearchTest",
         "Preserve the per-tick search budget and unloaded boundaries."),
        (java(WHEEL), "JUnit", "RadialWedgeTest",
         "Check hit boundaries and the hub, including legacy rendering."),
        (java(WHEEL), "ScriptedClient", "HammerRadialPlaytest",
         "Check the wheel at multiple GUI scales and compare matching captures."),
        ("lighting|torch", "GameTest", "HammerLightingGameTests",
         "Check hammer:hammer_lighting_unloaded_wall and hammer:hammer_lighting_separate_dark_passage."),
        ("wheel|menu|gesture|input|control", "JUnit", "HammerControlGestureTest",
         "Release the binding after switching tools and check cancellation."),
        ("wheel|menu|gesture|input|control", "ScriptedClient", "SharedWheelsPlaytest",
         "Check shared-wheels with Block & Brush and verify that only the held tool responds."),
    ],
    "builders-workshop": [
        ("camera|grayscale", "ScriptedClient", "CameraPlaytest",
         "Reject the unchanged frame, check contrasting grayscale patches and restore color on camera swap."),
        (java(MEASURE), "JUnit", "MalletMeasureTest",
         "Check unloaded edges, odd and even centers and repeated reads of projected columns."),
        (java(POINT), "JUnit", "PointHashTest",
         "Check bucket dispersion on all three dense planes."),
        (java(SURFACE, POINT), "JUnit", "ExtrusionTest",
         "Reject oversized groups, recheck on click and preserve material costs."),
        (java(SURFACE), "JUnit", "BrushSelectionTest",
         "Preserve mixed faces, locked groups, reach and the maximum selection."),
        (java("SelectionBox", "WorkshopSelection", "SelectionChoice"), "JUnit", "SelectionBoxTest",
         "Validate inclusive bounds before reads and reverse the two corners."),
        (java("SelectionBox", "WorkshopSelection", "SelectionChoice"), "ScriptedClient", "BoxPlaytest",
         "Verify the first corner, cancellation and the final Survival edit."),
        (java(OUTLINE), "JUnit", "OutlineEdgesTest",
         "Compare compact and sparse contours including holes and touching corners."),
        (java(MEASURE, POINT, OUTLINE, "Extrusion"), "Benchmark", "PreviewBenchmark",
         "Compare terrain reads and median and p95 times for raise, carve and outline at matched sizes."),
        (java(SURFACE, POINT), "Benchmark", "SurfaceBenchmark",
         "Compare wall and floor scans and retargeting through 32,761 cells."),
        (java(WIRE), "JUnit", "BrushPacketsTest",
         "Compare raw outline bytes, ordering, blocked indices and sparse and dense round trips."),
        (java(WHEEL), "JUnit", "WheelMeshTest",
         "Check wedge coverage and edge gradients at each GUI scale."),
        ("brushrequests|previewrequests|brushclient|brushsequence", "JUnit", "BrushSequenceTest",
         "Accept a use, press Escape and reselect before the old reply. The late reply must leave the new request intact."),
        ("undo|journal|history|replay|buildservice", "JUnit", "JournalAccessTest",
         "Verify the owner and level before replaying an edit."),
        ("paint|brush|stroke|undo|journal|history|replay|buildservice", "ScriptedClient", "BrushPlaytest",
         "Check brush-studio. Preserve structural roles and reject undo after a conflicting change."),
        ("wheel|control|input|gesture|menu", "ScriptedClient", "ControlsPlaytest",
         "Check the equipped tool in isolation, then shared-wheels with Hammer for shared bindings."),
        ("camera|lens", "ScriptedClient", "CameraPlaytest", "Check capture and lens selection with protected input."),
    ],
    "frenchies": [
        (java("SwimPose", "AdventureContext", "AdventureOutfit", "FrenchieEntity"), "JUnit", "SwimPoseTest",
         "Verify both directions of the dive blend and the initial pose of an already submerged dog."),
        (java("SwimPose", "AdventureContext", "AdventureOutfit", "FrenchieEntity", "FrenchieModel",
              "FrenchieRenderState", "FrenchieRenderer", "AdventureSwimPlaytest", "AdventureOutfitPlaytest", "SwimPool"),
         "ScriptedClient", "AdventureSwimPlaytest",
         "Run adventureswim. Verify both transitions, front paws on the surface and all four paws at depth."),
        (java("SwimPose", "FrenchieEntity", "FrenchieModel", "FrenchieRenderState", "FrenchieRenderer",
              "SwimClient", "SwimServer", "SwimPool"), "ScriptedClient", "SwimClient",
         "On NeoForge run test_delivery_multiplayer.ps1 -Scenario swim with a late observer. Check the first pose and resurfacing."),
        (java("CompanionRoster", "RosterAssertions", "CompanionWhistleTests"), "GameTest", "CompanionWhistleTests",
         "Run companion_whistle_unloaded_dismiss. Require physical unload and one intact recall."),
        (java("CompanionRoster", "CompanionTravelTests", "LifecycleMatrixTests", "AgilityGoal", "ToyThrowTests"),
         "GameTest", "LifecycleMatrixTests",
         "Run lifecycle_matrix_agility_ball_catchup and lifecycle_matrix_agility_ball_dimension. Check the original ball in both dimensions."),
        ("courier|mail|parcel|deliver|stackrecovery", "GameTest", "FrenchieDeliveryGameTests",
         "Interrupt delivery across unload and recovery. Account for the marked stack once across owners."),
        ("courier|mail|parcel|deliver|stackrecovery", "ScriptedClient", "DeliveryMultiplayerClient",
         "Run test_delivery_multiplayer.ps1 -Scenario delivery on NeoForge. Verify owner and visitor views. "
         "Check rejoin separately if the fixture does not exercise it."),
        ("courier|mail|parcel|deliver|stackrecovery", "GameTest", "StackRecoveryTests",
         "Interrupt a delivery and account for the original marked stack exactly once after recovery."),
        ("bubble", "GameTest", "BubblePlayTests", "Separate deterministic direct pops from random nose contact."),
        ("weather|snow", "GameTest", "AmbientSnowGameTests", "Verify snow play with the required biome and weather."),
        ("backpack|sophisticated", "GameTest", "SophisticatedBackpackGameTests",
         "Check supported NeoForge targets with the provider and Core. Test provider absence separately."),
        ("create|wrench", "GameTest", "create_wrench_reserved",
         "Use pinned Create on 1.21.1 NeoForge only. Confirm the loaded provider and reserved gesture."),
    ],
    "florafauna": [
        ("registr|content|resources/|storage|transfer|anchor", "GameTest", "FloraFaunaGameTests",
         "Run standalone without companions. Verify registered IDs and resource loading before interaction."),
        ("transfer|anchor|transaction|registr", "GameTest", "StorageRecoveryGameTests",
         "Reject a partial transfer, retry and account for every item in the original and destination inventories."),
        ("husk|storage|recovery", "GameTest", "StorageRecoveryGameTests",
         "Recover once and check ownership and conservation across a retry."),
        ("symbiote|passive", "GameTest", "SymbiotePassiveGameTests", "Verify the passive ability and its prerequisite."),
        ("transport|capture|release", "GameTest", "MobTransportReleaseGameTests",
         "Exercise failed placement then release once with the same mob identity."),
    ],
}


def regress(mod, branch="main", base=None, scope="Iterate"):
    from workbench_queue import build_spec, assert_pinned
    if scope not in ("Iterate", "Full"):
        raise ValueError("Unknown scope")
    spec = build_spec(mod, branch, scope, False)
    root = Path(spec["checkout"])
    head = spec["revision"]
    git = wb.ecosystem.git
    if base is not None:
        base = commit(root, base)
    elif branch != "main":
        base = git(root, "merge-base", "refs/heads/main", head)
    elif spec["dirty"]:
        base = head
    else:
        parents = git(root, "show", "-s", "--format=%P", head).split()
        # A published patch usually has a generated version-only commit on top of the feature.
        marker = git(root, "show", "-s", "--format=%(trailers:key=Minecraft-Patch-For,valueonly)", head)
        if len(parents) == 1 and marker == parents[0]:
            parents = git(root, "show", "-s", "--format=%P", marker).split()
        base = parents[0] if parents else None

    def paths(*args):
        output = subprocess.check_output(["git", "-C", str(root), *args])
        return set(output.decode("utf-8", errors="replace").split("\0")) - {""}

    untracked = paths("ls-files", "--others", "--exclude-standard", "-z")
    files = (paths("ls-files", "--cached", "-z") - paths("ls-files", "--deleted", "-z")) | untracked
    changed = sorted(files)
    if base:
        changed = sorted(paths("diff", "--no-ext-diff", "--no-renames", "--name-only", "-z", base, "--")
                         | untracked)
    checks, gaps, matched = [], [], set()
    for pattern, runner, fixture, assertion in RULES[mod]:
        hits = [f for f in changed if re.search(pattern, f, re.I)]
        if not hits:
            continue
        matched.update(hits)
        targets = spec["targets"]
        if fixture in ("SophisticatedBackpackGameTests", "SwimClient", "DeliveryMultiplayerClient"):
            targets = [t for t in targets if t.endswith("-neoforge")]
        if fixture == "create_wrench_reserved":
            targets = [t for t in targets if t == "1.21.1-neoforge"]
        sources = sorted(f for f in files if f.endswith("/" + fixture + ".java"))
        if mod == "brine" and "." in fixture:
            sources = sorted(f for f in files if f.endswith("/" + fixture))
            if runner == "ScriptedClient":
                targets = [t for t in targets if t == "1.21.1-neoforge"]
        if fixture == "create_wrench_reserved":
            sources = sorted(f for f in files if f.endswith("/CompanionTests.java"))
        if not targets:
            gaps.append(f"{fixture} needs a compatible target outside this scope.")
        if not sources:
            gaps.append(f"Locate or author {fixture} before claiming coverage.")
        checks.append(dict(runner=runner, fixture=fixture, assertion=assertion, sources=sources,
                           targets=targets, triggers=hits))
    if any(check["runner"] == "Benchmark" for check in checks):
        gaps.append("Run the listed benchmarks with WORKSHOP_BENCHMARK=1 and --rerun-tasks. "
                    "Compare matched baseline and candidate runs per docs/preview-performance.md. "
                    "Normal parity skips measurements.")
    if set(changed) - matched:
        gaps.append("Inspect unmapped changes for player-visible behavior and missing cases.")
    if not changed:
        gaps.append("No changes against this base. Select an earlier commit for a wider comparison.")
    contracts = wb.catalog()[0][mod]["contracts"]
    ownership = workbench_ownership.review(mod, root, changed)
    survival = {}
    if mod == "builders-workshop" and (root / "gradle/survival.json").is_file():
        from workbench_survival import inventory
        survival = inventory(root, spec["targets"])
    assert_pinned(spec)
    return dict(ownership=ownership, survival=survival, mod=mod, branch=branch, revision=head, dirty=spec["dirty"], base=base, scope=scope,
                targets=spec["targets"], parityTasks=wb.ecosystem.parity_tasks(spec["targets"], mod == "brine"),
                checks=checks, unmapped=sorted(set(changed) - matched),
                gaps=gaps, candidateContracts=contracts,
                world=dict(stations=[], mods=["brine"], guidance="Use a disposable singleplayer save and private host.")
                if mod == "brine" else dict(stations=[spec["modId"]], mods=[spec["modId"]],
                           guidance="Use isolated GameTests. For save-based checks use a fresh standalone copy. "
                                    "Add only dependencies and stations required by a selected integration."),
                status="Suggestions only. Verify fixture applicability and actual loaded providers per target.")
