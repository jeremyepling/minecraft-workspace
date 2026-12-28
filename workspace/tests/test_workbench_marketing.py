import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

WORKSPACE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WORKSPACE / "tools"))
import workbench_marketing as marketing
import workbench_showcase as showcase

README = """# Hammer

Shape your own route through the cave.

- Carve a staircase.
- Preview lava.
- Bring diamonds back.
- Switch enchantments.

![The Hammer returns from the far wall.](docs/hero.gif)

## Installation

Minecraft 26.3 Fabric and NeoForge.

[Player guide](docs/player-guide.md#dig-a-tunnel) and [repeated heading][repeat].
[repeat]: docs/player-guide.md#dig-a-tunnel-1

```text
[Example](missing.md)
```
"""


class MarketingTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {k: v for k, v in os.environ.items()
                                                 if not k.startswith("GIT_")}, clear=True))
        os.environ.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        # The installed workspace can have a real Hammer checkout alongside it.
        home = self.root / "workspace"
        home.mkdir()
        (home / "ecosystem.json").write_bytes((WORKSPACE / "ecosystem.json").read_bytes())
        self.checkout = self.root / "hammer" / "main"
        self.checkout.mkdir(parents=True)
        self.git("init", "-q")
        self.git("config", "user.name", "Marketing fixture")
        self.git("config", "user.email", "fixture@example.com")
        self.write("README.md", README)
        self.write("docs/player-guide.md", "# Dig a tunnel\n## Dig a tunnel\n")
        self.write("docs/hero.gif", "fixture media")
        self.write("gradle.properties", "mod_version=1.2.3\n")
        self.write("versions/26.3-fabric/gradle.properties", "minecraft_version=26.3\n")
        self.write("versions/26.3-neoforge/gradle.properties", "minecraft_version=26.3\n")
        self.commit("Previous release")
        self.enterContext(patch.multiple(marketing.wb, HOME=home, DATA=self.root / "data", DB=self.root / "empty.db"))

    def git(self, *args):
        subprocess.run(["git", "-C", str(self.checkout), *args], check=True, capture_output=True)

    def write(self, path, text):
        destination = self.checkout / path
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(text, encoding="utf-8")

    def commit(self, summary):
        self.git("add", ".")
        self.git("commit", "-qm", summary)

    def audit(self):
        result = marketing.report("hammer", checkout=self.checkout)
        return result, {row["id"]: row for row in result["items"]}

    def test_prepare_is_separate_and_plan_is_revision_specific(self):
        from workbench_campaign import plan_status
        rev = marketing.report("hammer")["revision"]
        self.assertEqual(plan_status("hammer", rev)["status"], "REVIEW")
        with patch("workbench_production.render") as renderer:
            result = marketing.marketing("prepare", mod="hammer")
            renderer.assert_not_called()
        folder = Path(result["folder"])
        self.assertTrue((folder / "draft.json").is_file())
        self.assertTrue((folder / "Listing-and-shots.md").is_file())
        self.assertIn("Hammer", (folder / "Launch-plan.md").read_text(encoding="utf-8"))
        self.assertEqual(plan_status("hammer", rev)["status"], "PASS")
        self.assertEqual(plan_status("hammer", "a"*40)["status"], "REVIEW")
        (folder / "Launch-plan.md").write_text(" ")
        self.assertEqual(plan_status("hammer", rev)["status"], "REVIEW")

    def test_unrelated_checkout_cannot_stand_in_for_the_registered_mod(self):
        other = self.root / "unrelated"
        subprocess.run(["git", "clone", "-q", "--local", str(self.checkout), str(other)], check=True)
        result = marketing.report("hammer", checkout=other)
        self.assertEqual(result["status"], "UNKNOWN")
        self.assertIn("registered", str(result["items"]))

    def test_audit_pins_tree_and_leaves_media_for_review(self):
        self.write("README.md", README + "\n[Broken](not-committed.md)\n")
        result, checks = self.audit()
        self.assertEqual(result["status"], "REVIEW")
        self.assertEqual(checks["worktree"]["status"], "REVIEW")
        for check in ("opening", "links", "player-guide", "installation", "standalone"):
            self.assertEqual(checks[check]["status"], "PASS")
        self.assertEqual(checks["media"]["status"], "REVIEW")
        self.assertEqual(checks["media"]["evidence"]["hero"], "docs/hero.gif")
        self.assertEqual(checks["media"]["evidence"]["missingAlt"], [])

    def test_broken_destinations_are_blocked_and_sibling_mentions_are_reviewable(self):
        self.write("README.md", README + "\nPlay with FloraFauna and a hammer. [Bad](docs/player-guide.md#wrong). "
                   "[Escape](../other.md). ![](docs/missing.png)\n")
        self.commit("Introduce bad links")
        result, checks = self.audit()
        self.assertEqual(result["status"], "BLOCKED")
        self.assertEqual(len(checks["links"]["evidence"]), 3)
        self.assertEqual(checks["standalone"]["evidence"]["mentions"], ["FloraFauna"])
        self.assertEqual(checks["media"]["evidence"]["missingAlt"], ["docs/missing.png"])

    def test_known_ambiguous_sibling_name(self):
        projects, _ = marketing.ecosystem.registry(WORKSPACE / "ecosystem.json")
        checks, _ = marketing.inspect_readme("# A mod\nUse a hammer. Try Hammer mod.", set(), None, projects, "florafauna")
        self.assertEqual(next(x for x in checks if x["id"] == "standalone")["evidence"]["mentions"], ["Hammer mod"])

    def test_block_and_brush_branding(self):
        projects, _ = marketing.ecosystem.registry(WORKSPACE / "ecosystem.json")
        profile = marketing.PROFILES["builders-workshop"]
        self.assertEqual(profile["name"], "Block & Brush")
        self.assertEqual(profile["tagline"], "An artisan’s toolkit for Minecraft")
        checks, _ = marketing.inspect_readme("# Hammer\nTry Block & Brush.", set(), None, projects, "hammer")
        mentions = next(x for x in checks if x["id"] == "standalone")["evidence"]["mentions"]
        self.assertEqual(mentions, ["Block & Brush"])

    def test_frenchies_style_opening_has_no_bullet_limit_and_accepts_a_story_still(self):
        projects, _ = marketing.ecosystem.registry(WORKSPACE / "ecosystem.json")
        providers = "Sophisticated Backpacks, Farmer's Delight and Create"
        for count in (4, 5, 6, 12):
            opening = "".join(f"- Benefit {i}\n" for i in range(count - 1))
            body = (f"# Frenchies\nMeet your dog.\n{opening}- Try {providers}.\n"
                    "## Meet the captain\nA little story.\n![Captain](captain.png)\n"
                    f"## Around the base\n{providers} [Versions](docs/optional-integrations.md)")
            checks, _ = marketing.inspect_readme(body, {"captain.png", "docs/optional-integrations.md"},
                                                  lambda _: "", projects, "frenchies")
            rows = {row["id"]: row for row in checks}
            self.assertEqual(rows["opening"]["status"], "PASS")
            self.assertEqual(rows["optional-integrations"]["status"], "PASS")
            self.assertEqual(rows["media"]["evidence"]["hero"], "captain.png")

    def test_freshness_ignores_doc_changes_then_flags_runtime_changes_and_replacement(self):
        self.write("README.md", README + "\nA new description.\n")
        self.write("src/test/java/UnitTest.java", "fixture")
        self.commit("Describe the feature")
        def asset():
            return self.audit()[0]["showcase"]["assets"][0]
        self.assertEqual(asset()["status"], "PASS")
        self.write("src/main/java/HammerRenderer.java", "fixture")
        self.commit("Change how the tool looks")
        self.assertEqual(asset()["changedPaths"], ["src/main/java/HammerRenderer.java"])
        self.write("docs/hero.gif", "updated fixture")
        self.commit("Show the new rendering")
        self.assertEqual(asset()["status"], "PASS")

    def test_courier_requires_both_complete_shots_and_a_verified_handoff(self):
        scene = self.root / "couriermedia"
        shots = scene / "screenshots"
        shots.mkdir(parents=True)
        result = scene / "phase-1.result"
        for name, count in (("handoff", 55), ("dispatch", 12)):
            for i in range(count):
                (shots / f"courier-{name}-{i:03}.png").write_bytes(b"frame")
        result.write_text("FAIL")
        with self.assertRaisesRegex(ValueError, "handoff"):
            showcase.courier_frames(self.root)
        result.write_text("PASS")
        dest, frames = showcase.courier_frames(self.root)
        self.assertEqual(len(frames), 64)
        self.assertEqual(frames[0], (0, dest / "frames/courier-dispatch-001.png"))
        self.assertEqual(frames[11], (733, dest / "frames/courier-handoff-001.png"))
        self.assertEqual(frames[38][1].name, "courier-handoff-029.png")
        (shots / "courier-dispatch-004.png").unlink()
        with self.assertRaisesRegex(ValueError, "dispatch"):
            showcase.courier_frames(self.root)
        with self.assertRaisesRegex(ValueError, "delay"):
            showcase.record("frenchies", "couriermedia", delay=2)

    def test_guard_and_target_required_and_only_selected_mod(self):
        log = self.root / "client.log"
        self.assertEqual(set(marketing.PROFILES), set(showcase.SCENES))
        for mod in marketing.PROFILES:
            self.assertTrue(showcase.scenes(mod))
            body = ("Minecraft playtest: mouse capture blocked, window hidden (SDL)\n"
                    "Minecraft playtest: SDL mouse capture and warping blocked\n"
                    f"- minecraft 26.3\n- fabricloader 0.19.5\n- {'block_and_brush' if mod == 'builders-workshop' else mod} 1\n")
            log.write_text(body)
            self.assertEqual(showcase.loaded(log, mod)["minecraft"], "26.3")
            for bad in (body.replace("hidden", "visible"), body.replace("26.3", "26.4"),
                        body + "Showcase recorder failed", body + ("- hammer 1" if mod != "hammer" else "- frenchies 1")):
                log.write_text(bad)
                with self.assertRaises(ValueError):
                    showcase.loaded(log, mod)
        with self.assertRaises(ValueError):
            showcase.record("hammer", "weather")

    def test_take_timing_and_checksums_prevent_mislabeled_exports(self):
        directory = showcase.new_dir("takes")
        log = self.root / "client.log"
        log.write_text("Minecraft playtest: mouse capture blocked, window hidden (SDL)\n"
                       "Minecraft playtest: SDL mouse capture and warping blocked\n"
                       "- minecraft 26.3\n- fabricloader 0.19.5\n- hammer 1\n")
        pairs = [(ms, directory / f"{ms}.png") for ms in (0, 110, 215)]
        for ms, path in pairs:
            path.write_bytes(str(ms).encode())
        key = showcase.save_take(directory, "hammer", "stair-outline", None, pairs, log, origin="archive")["take"]
        self.assertEqual(marketing.marketing("takes", mod="hammer")[0]["take"], key)
        self.assertEqual(marketing.marketing("takes", mod="frenchies"), [])
        draft = showcase.render(key, start=0.2, still=True)
        self.assertEqual(Path(draft["preview"]).read_bytes(), b"110")
        self.assertEqual(self.audit()[0]["showcase"]["assets"][-1]["status"], "UNKNOWN")
        pairs[1][1].write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "changed"):
            showcase.render(key, start=0.2, still=True)
        with self.assertRaisesRegex(ValueError, "inside"):
            showcase.render(key, duration=5)
        with self.assertRaises(ValueError):
            showcase.render("../other", still=True)

    def test_packet_pins_range_changes_captures_and_current_copy(self):
        self.write("docs/player-guide.md", "# Dig a tunnel\n## Dig a tunnel\nUpdated instructions.")
        self.commit("Clarify the tunnel controls")
        result, _ = self.audit()
        with marketing.wb.database() as connection:
            for source, scene in (("0" * 40, "Old scene"), (result["revision"], "The right scene")):
                marketing.wb.append(connection, "capture", "2026-01-01", dict(
                    mod="hammer", revision=source, scene=scene, target="26.3-fabric", sha256="1" * 64))
        output = self.root / "packet.md"
        packet = marketing.packet("hammer", checkout=self.checkout, base="HEAD^", output=output)
        self.assertEqual(output.read_text(encoding="utf-8"), packet["markdown"])
        self.assertIn("Clarify the tunnel controls", packet["markdown"])
        self.assertIn("Carve a staircase.", packet["markdown"])
        self.assertIn("Bring me those diamonds", packet["markdown"])
        self.assertNotIn("Previous release", packet["markdown"])
        self.assertNotIn("Old scene", packet["markdown"])
        self.assertEqual(packet["captures"][0]["scene"], "The right scene")
        self.assertEqual(packet["changedPaths"], ["docs/player-guide.md"])
        with self.assertRaises(FileExistsError):
            marketing.packet("hammer", checkout=self.checkout, output=output)

    def test_unavailable_revision_and_cli_registration(self):
        self.assertEqual(marketing.report("hammer", checkout=self.root / "missing")["status"], "UNKNOWN")
        parser = argparse.ArgumentParser()
        extra = {}
        marketing.register(parser.add_subparsers(dest="action", required=True), extra)
        args = vars(parser.parse_args(["marketing", "audit", "hammer", "--checkout", str(self.checkout)]))
        action = args.pop("action")
        self.assertEqual(extra[action](**args)["status"], "REVIEW")


if __name__ == "__main__":
    unittest.main()
