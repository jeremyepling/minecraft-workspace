"""Read the mod's declarative case inventory without executing checkout code."""
import json
from pathlib import Path


def inventory(root, targets, case=None):
    path = Path(root) / "gradle/survival.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    cases = {}
    for target in targets:
        names = data["cases"].get(data["targets"].get(target))
        if not names or len(set(names)) != len(names) or any(
                not name.startswith("block_and_brush:survival_") for name in names):
            raise ValueError(f"Invalid Survival inventory on {target}")
        if case and case not in names:
            raise ValueError(f"Unsupported Survival GameTest {case} on {target}")
        cases[target] = [case] if case else sorted(names)
    return cases


def plan(target, branch="main", case=None):
    import workbench_queue as queue
    spec = queue.build_spec("builders-workshop", branch, "Full", False)
    if target not in spec["targets"]:
        raise ValueError(f"Unsupported target {target}")
    cases = inventory(spec["checkout"], [target], case)
    queue.assert_pinned(spec)
    return dict(revision=spec["revision"], dirty=spec["dirty"], cases=cases)
