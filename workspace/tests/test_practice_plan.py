import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import practice_plan as planner
import workbench_practice as worlds


class PracticePlan(unittest.TestCase):
    def setUp(self):
        self.mod = "builders-workshop"
        self.revision = "a"*40
        self.data = dict(features=[
            dict(mod=self.mod, title="Preview", stage="review", branch="feature/shape",
                 ask="Copy the wall with a sketchbook, rotate and paste"),
            dict(mod=self.mod, title="Teleport wand", stage="active", branch="feature/travel",
                 acceptance="Reach a second dimension")],
            revisions={self.mod: self.revision}, queue=[], multiplayer=[], regressions=[])
        self.world = {"identity": "live"}

    def test_build_does_not_prove_gameplay_or_manual_acceptance(self):
        self.data["queue"] = [dict(id="a"*32, kind="parity", mod=self.mod, state="PASS",
                                   spec=dict(revision=self.revision, targets=[planner.TARGET]),
                                   artifacts={planner.TARGET: dict(tests=["BrushPacketsTest"])})]
        self.data["multiplayer"].append(dict(id="old", mod=self.mod, revision="0"*40,
                                              scenario="brush", outcome="PASS"))
        manual = dict(mod=self.mod, revision=self.revision, world="old", station="studio", result="pass")
        result = planner.plan(self.data, self.mod, self.world, [manual])
        rows = {s["station"]:s for s in result["exercises"]}
        self.assertEqual([s["kind"] for s in rows["studio"]["checks"]], ["Related JUnit"])
        self.assertFalse(rows["studio"]["manual"])
        self.assertTrue(rows["studio"]["regressions"])
        self.assertIn("active request", rows["copy"]["reasons"])
        self.assertEqual(planner.choose(self.mod, self.data["features"][0]["ask"]), "copy")
        self.assertEqual(planner.choose(self.mod, "Undo the last edit"), "history")
        self.assertEqual(planner.choose(self.mod, "Manual exercise", exercise="hut"), "hut")
        self.assertEqual([g["branch"] for g in result["gaps"]], ["feature/travel"])
        self.data["queue"][0]["spec"]["dirty"] = "changed"
        stale = planner.plan(self.data, self.mod, self.world)["exercises"]
        self.assertFalse(any(s["checks"] for s in stale))

    def test_draft_is_inert_and_uses_next_lane(self):
        before = planner.practice.LAYOUT.read_bytes()
        draft = planner.draft(self.data, self.mod, "feature/travel")
        self.assertEqual(draft["id"], "travel")
        self.assertEqual(draft["origin"][0], 20 * len(planner.practice.world("block_and_brush")["stations"]))
        self.assertEqual(planner.practice.LAYOUT.read_bytes(), before)

    def test_snapshot_is_read_only_and_suppresses_stale_launch(self):
        row = dict(mod=self.mod, id="c"*32, revision="d"*40, loader="21.1.268", identity="different")
        with patch.object(planner.wb, "rows", side_effect=lambda con, k: iter([row] if k=="practice" else [])), \
                patch.object(worlds, "prepare", side_effect=AssertionError("snapshot must not build")):
            result = planner.snapshot(self.data, None)
        self.assertEqual(len(result), 5)
        workshop = next(r for r in result if r["mod"] == self.mod)
        self.assertEqual(workshop["ready"]["state"], "Last verified")
        self.assertNotIn("key", workshop["ready"])
        self.assertNotIn("minecraft-workbench://", json.dumps(result))
