"""Generate sampled input for Hammer's tap, double-tap and hold recognizer."""

from random import Random


SOURCES = ("gradle/toolkit/sources/input/TapHoldGesture.java",)
MAIN = "net.j40climb.workbench.sequences.HammerSequence"
SCOPE = "Hammer's pinned gesture recognizer. Client context detection, screens, and packets are outside this check."

_EITHER = ("SAMPLE", "WAITNEAR", "WAITEDGE", "WAITPAST", "HOLDEARLY", "HOLDEDGE", "HOLDPAST", "RESET")
_UP = ("PRESS", "CLICK", "DOUBLECLICK")
_DOWN = ("RELEASE", "LATERELEASE", "REPEAT")
ACTIONS = set(_EITHER + _UP + _DOWN)


def generate(seed, steps):
    random = Random(seed)
    actions = []
    down = False
    for _ in range(steps):
        edges = _DOWN if down else _UP
        action = random.choice(edges + edges + _EITHER)
        actions.append(action)
        if action == "PRESS":
            down = True
        elif action in ("RELEASE", "LATERELEASE", "RESET"):
            down = False
    return actions
