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

# Exact GameTest IDs. Scenario labels alone are insufficient evidence.
GAME_TESTS = {
    ("florafauna", "dash-safe-landing"): {"florafauna:dash_safe_landing"},
    ("frenchies", "mail-power"): {"frenchies:mailbox_offline_delivery"},
    ("frenchies", "mailbox-comparator"): {"frenchies:mailbox_offline_delivery"},
    ("builders-workshop", "survival_material_freedom"): {"block_and_brush:survival_material_freedom"},
    ("hammer", "adaptive-progress-and-saved-stack"): {
        "hammer:hammer_adaptive_mining_progress", "hammer:hammer_adaptive_saved_stack"},
    ("hammer", "progression-enchantments"): {"hammer:hammer_progression_enchantments"},
}

# The movement hook lives in a separate mixin. Changes in a caller must still
# exercise the original 26.3 failure and the new 26.4 callback on both loaders.
DASH_SOURCES = {"DashPayload", "ServerPlayerAdaptationMixin", "SymbioteAbilityEvents"}


def runtime_families(mod, sources, available):
    if mod == "florafauna" and any(PurePosixPath(s).stem in DASH_SOURCES for s in sources):
        return {t for t in available if t.startswith(("26.3-", "26.3.", "26.4-", "26.4."))}
    return set()


# Versions here are extra requirements, independent of commit descriptions.
# None means run the scenario on the targets already selected by the policy.
GAMEPLAY_CASES = (
    ("builders-workshop", {"BrushPackets"}, None, "air-placement"),
    ("frenchies", {"MailboxBlock", "MailboxBlockEntity"}, None, "mail-power"),
    ("builders-workshop", {"ExtrudePlants", "SurfaceFinder"}, None, "survival_material_freedom"),
    ("florafauna", DASH_SOURCES, None, "dash-safe-landing"),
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
