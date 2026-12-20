"""Generated Frenchies logistics detours on a ten-tick polling schedule."""

import random

SOURCES = (
    "src/main/java/net/j40climb/frenchies/common/entity/frenchie/logistics/PickupAttempts.java",
)
MAIN = "net.j40climb.frenchies.common.entity.frenchie.logistics.FrenchiesSequence"
ACTIONS = frozenset(
    ("TARGETA", "TARGETB", "SCAN", "WAIT", "WAITLONG", "NUDGE", "APPROACH", "STALL", "ABANDON")
)
SCOPE = (
    "Live logistics detour progress, abandonment, and per-item retry timing. "
    "Runs PickupAttempts without Minecraft navigation, item transfer, or world saves."
)


def generate(seed: int, steps: int) -> list[str]:
    rng = random.Random(seed)
    actions = []
    tick = 0
    target = None
    retry_at = [0, 0]
    remaining_eighths = 0
    progress_tick = 0
    pending_nudge = False
    while len(actions) < steps:
        if target is None:
            choices = ["SCAN", "WAIT", "WAITLONG"]
            for index, name in enumerate(("TARGETA", "TARGETB")):
                if tick >= retry_at[index]:
                    choices.extend([name] * 4)
            action = rng.choice(choices)
            if action in ("TARGETA", "TARGETB"):
                target = int(action == "TARGETB")
                progress_tick = tick
                remaining_eighths = 144  # From 20 blocks to the two-block lower bound
                pending_nudge = False
            elif action == "WAIT":
                tick += 10
            elif action == "WAITLONG":
                tick += 100
        else:
            choices = ["STALL"] * 4 + ["ABANDON"]
            if remaining_eighths >= 1:
                choices.extend(["NUDGE"] * 2)
            if remaining_eighths >= 2:
                choices.extend(["APPROACH"] * 2)
            action = rng.choice(choices)
            if action == "ABANDON":
                target = None
            elif action == "STALL":
                tick = progress_tick + 60
                retry_at[target] = tick + 100
                target = None
            else:
                tick += 10
                moved = 1 if action == "NUDGE" else 2
                remaining_eighths -= moved
                # Each sample is relative to the best accepted position. Two
                # consecutive nudges therefore add up to real progress.
                if action == "APPROACH" or pending_nudge:
                    progress_tick = tick
                    pending_nudge = False
                else:
                    pending_nudge = True
                if tick == progress_tick + 60:
                    retry_at[target] = tick + 100
                    target = None
        actions.append(action)
    return actions
