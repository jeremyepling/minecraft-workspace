"""Known failures and their existing owner-side assertions, selected by production source."""
from pathlib import PurePosixPath


# (mod, affected source names, exact JUnit methods). A different passing method
# in the same class must not conceal a removed or disabled regression.
UNIT_CASES = (
    ("builders-workshop", {"BrushPackets"},
     "net.j40climb.mallet.BrushPacketsTest#airTargetsAcceptOnlyPinnedCircleAdjustments"),
    ("builders-workshop", {"PaintIntentV1", "PaintAtlasV1"},
     "net.j40climb.mallet.brush.PaintIntentV1Test#occludedLipStillCastsShadowButCannotBePainted"),
    ("builders-workshop", {"PaintInsightsV1", "PaintAtlasV1"},
     "net.j40climb.mallet.brush.PaintInsightsV1Test#measuredProviderCanStudyEligibleFacesOutsideTheOfflineCatalog"),
    ("builders-workshop", {"BrushRequests", "PreviewRequests"},
     "net.j40climb.mallet.client.BrushSequenceTest#lateCloseReplyLeavesTheNewUseAvailableForAcceptance"),
    ("builders-workshop", {"MalletPlanner", "Plan", "Engine"},
     "net.j40climb.mallet.edit.EngineTest#identicalReplacementChecksDestinationAndRefundSpaceAcrossReplay"),
    ("builders-workshop", {"MalletPlanner", "Plan"},
     "net.j40climb.mallet.edit.MoveBoxTest#occupiedDestinationsAreRefundedAndRestoredAlongsideClearOnes"),
    ("frenchies", {"SwimPose", "FrenchieEntity"},
     "net.j40climb.frenchies.common.entity.frenchie.SwimPoseTest#newlyTrackedDiverStartsLevelAndCanResurface"),
)
METHODS = frozenset(case for _, _, case in UNIT_CASES)

# Versions here are extra requirements, independent of commit descriptions.
# None means run the scenario on the targets already selected by the policy.
GAMEPLAY_CASES = (
    ("builders-workshop", {"ExtrudePlants", "SurfaceFinder"}, None, "survival_material_freedom"),
    ("florafauna", {"DashPayload", "ServerPlayerAdaptationMixin", "SymbioteAbilityEvents"}, None, "dash-safe-landing"),
    ("frenchies", {"DeliveryScreen", "DeliveryPreview"}, "1.21.1", "delivery"),
    ("frenchies", {"SwimPose"}, None, "adventureswim"),
    ("hammer", {"HammerEnchantments", "HammerItem"}, None, "adaptive-progress-and-saved-stack"),
    ("hammer", {"HammerEnchantments", "HammerItem"}, "26.3", "progression-enchantments"),
)


def requirements(mod, sources, available, selected):
    names = {PurePosixPath(path).stem for path in sources if path.endswith((".java", ".kt"))}
    units = {case for owner, triggers, case in UNIT_CASES if owner == mod and triggers & names}
    cases = {}
    for owner, triggers, version, scenario in GAMEPLAY_CASES:
        if owner != mod or not triggers & names:
            continue
        for target in available:
            game = target.rsplit("-", 1)[0]
            if (version is None and target in selected) or game == version:
                cases.setdefault(target, []).append(scenario)
    return units, cases
