"""Check Minecraft role discovery inputs without reading a personal Codex home."""
from pathlib import Path
import re
import tomllib
import unittest


ROOT = Path(__file__).resolve().parents[1]
READ_ONLY = {
    "minecraft_ecosystem_reviewer", "minecraft_failure_triage", "minecraft_mod_reviewer",
    "minecraft_regression_planner", "minecraft_release_reviewer",
    "minecraft_riverside_integration", "minecraft_visual_qa",
}
WRITERS = {
    "minecraft_playtester", "minecraft_release_editor", "minecraft_scenario_author",
    "minecraft_version_porter",
}


class AgentRoutingTests(unittest.TestCase):
    def test_riverside_batch_preserves_playtester_and_independent_review(self):
        prompt = (ROOT / "docs/riverside-agent.md").read_text(encoding="utf8")
        self.assertIn("minecraft_riverside_integration", prompt)
        self.assertIn("minecraft_playtester", prompt)
        self.assertIn("one combined", prompt)
        self.assertIn("independent review", prompt)

    def test_role_files_match_routing_and_access(self):
        guide = (ROOT / "docs/agent-routing.md").read_text(encoding="utf8")
        rows = re.findall(r"^\| (minecraft_\w+) \| (\S+) \| (\w+) \|", guide, re.M)
        routes = {name: (model, effort) for name, model, effort in rows}
        self.assertEqual(len(rows), len(routes))
        self.assertEqual(set(routes), READ_ONLY | WRITERS)
        files = {p.stem: p for p in (ROOT / "agents").glob("minecraft_*.toml")}
        self.assertEqual(set(files), set(routes))
        for name, path in files.items():
            with self.subTest(role=name):
                role = tomllib.loads(path.read_text(encoding="utf8"))
                self.assertEqual(role["name"], name)
                self.assertEqual(role["sandbox_mode"],
                                 "read-only" if name in READ_ONLY else "workspace-write")
                self.assertEqual((role["model"], role["model_reasoning_effort"]), routes[name])
                if name == "minecraft_visual_qa":
                    self.assertEqual(routes[name], ("gpt-6.1-terra", "medium"))
                elif name == "minecraft_riverside_integration":
                    self.assertEqual(routes[name], ("gpt-6.3-astra", "medium"))
                else:
                    self.assertIn(role["model"], {"gpt-6.2-sol", "gpt-6.3-astra"})
                self.assertIn(role["model_reasoning_effort"], {"medium", "high"})
                self.assertTrue(role["developer_instructions"].strip())
