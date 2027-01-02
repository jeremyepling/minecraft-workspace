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

    def test_planning_ignores_placeholders_and_release_admin_but_counts_real_failure_cases(self):
        for title in ("feature/showcase-gallery", "Release planning", "Bedrock playtest"):
            branch = title if title.startswith("feature/") else "feature/" + title.lower().replace(" ", "-")
            self.data["features"].append(dict(mod=self.mod, title=title, branch=branch,
                                             stage="planned", ask=None, acceptance=""))
        self.data["triage"] = [dict(mod=self.mod, kind="report", id="history", case="Paintbrush"),
                               dict(mod=self.mod, kind="parity", state="INTERRUPTED",
                                    id="interrupted", case="Paintbrush")]
        plan = planner.plan(self.data, self.mod, self.world)
        self.assertEqual([g["branch"] for g in plan["gaps"]], ["feature/travel"])
        studio = next(s for s in plan["exercises"] if s["station"] == "studio")
        self.assertEqual(studio["failures"], ["history"])
        self.assertIn("failure history", studio["reasons"])
        self.assertFalse(studio["checks"])

    def test_iterate_build_backfills_missing_configured_target_without_retrying_failures(self):
        extra = "26.3-fabric"
        targets = {t: dict(configured=True, version="test") for t in (planner.TARGET, extra)}
        spec = dict(dirty=None, revision=self.revision, checkout=".", targets=list(targets))
        self.enterContext(patch.object(worlds.queue, "build_spec", return_value=spec))
        self.enterContext(patch.object(worlds.ecosystem, "git", return_value=self.revision))
        self.enterContext(patch.object(worlds.builds, "trusted_adapter"))
        self.enterContext(patch.object(worlds, "status"))
        self.enterContext(patch.object(worlds, "prepare", return_value={"id": "ready"}))
        def checked(job, *args):
            if job["state"] != "PASS":
                raise worlds.pt.Refused("Previous failure")
            return job

        self.enterContext(patch.object(worlds, "checked", side_effect=checked))
        build = self.enterContext(patch.object(worlds.queue, "run"))
        archive = self.enterContext(patch.object(worlds.builds, "archive"))
        iterate = dict(state="PASS", spec=dict(spec, targets=[planner.TARGET]))
        full = dict(state="PASS", spec=spec)
        with patch.object(worlds, "jobs", side_effect=[iterate, None, full, full]):
            worlds.upkeep(self.mod, targets, True)
        build.assert_called_once_with(build=spec)
        archive.assert_called_once()
        build.reset_mock()
        with patch.object(worlds, "jobs", side_effect=[iterate, dict(state="FAIL"), dict(state="FAIL")]):
            worlds.upkeep(self.mod, targets, True)
        build.assert_not_called()
        archive.assert_called_once()

    def test_inherited_practice_notes_stay_on_the_source_world(self):
        source = "b" * 40
        manual = dict(mod=self.mod, revision=source, world="live", station="studio", result="pass")
        result = planner.plan(self.data, self.mod, dict(self.world, revision=source), [manual])
        studio = next(s for s in result["exercises"] if s["station"] == "studio")
        self.assertEqual(studio["manual"], manual)
        self.assertEqual(result["revision"], self.revision)
        self.assertEqual(studio["checks"], [])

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
