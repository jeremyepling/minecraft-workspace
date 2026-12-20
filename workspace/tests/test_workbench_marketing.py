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
        self.checkout = self.root / "hammer"
        self.checkout.mkdir()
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
        self.enterContext(patch.multiple(marketing.wb, HOME=WORKSPACE, DB=self.root / "empty.db"))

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

    def test_audit_pins_tree_and_leaves_media_for_review(self):
        self.write("README.md", README + "\n[Broken](not-committed.md)\n")
        result, checks = self.audit()
        self.assertEqual(result["status"], "REVIEW")
        self.assertEqual(checks["worktree"]["status"], "REVIEW")
        for check in ("opening", "links", "player-guide", "installation", "standalone"):
            self.assertEqual(checks[check]["status"], "PASS")
        self.assertEqual(checks["media"]["status"], "REVIEW")
        self.assertIn("1 loop candidates after the benefits", checks["media"]["detail"])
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
