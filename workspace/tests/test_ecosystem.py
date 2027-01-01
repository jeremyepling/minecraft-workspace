import copy
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

WORKSPACE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WORKSPACE / "tools"))
import ecosystem


class EcosystemTest(unittest.TestCase):
    def setUp(self):
        self.source = WORKSPACE / "ecosystem.json"
        self.projects, self.contracts = ecosystem.registry(self.source)

    def test_campaign_contract_participants(self):
        data = json.loads(self.source.read_text(encoding="utf8"))
        guide = next(c for c in data["contracts"] if c["id"] == "riverside-guide")
        self.assertEqual(set(guide["projects"]), {"riverside", "quest-atlas", "modpack-toolkit", "brine"})
        self.assertEqual(guide["scenario"], "riverside-guide")

    def invalid(self, mutate):
        data = json.loads(self.source.read_text(encoding="utf8"))
        mutate(data)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.json"
            path.write_text(json.dumps(data))
            with self.assertRaises(ValueError):
                ecosystem.registry(path)

    def test_registry_integrity(self):
        self.invalid(lambda d: d["projects"].append(d["projects"][0]))
        self.invalid(lambda d: d["projects"][0].update(modId="hammer"))
        self.invalid(lambda d: d["contracts"][0]["projects"].append("not-installed"))
        self.invalid(lambda d: d["projects"][0].update(checkout="../elsewhere"))
        self.invalid(lambda d: d.update(schemaVersion=2))

    def test_scopes(self):
        family = {k for k, p in self.projects.items() if p["kind"] == "mod"}
        self.assertEqual(family, {"florafauna", "hammer", "frenchies", "builders-workshop"})
        self.assertEqual({p["key"] for p in self.projects.values() if p["profiles"]}, family | {"wands", "brine"})
        for c in self.contracts:
            if c["scenario"] == "companions":
                self.assertEqual(set(c["projects"]), family)
        self.assertEqual(self.projects["builders-workshop"]["repository"], "jeremyepling/block-and-brush")
        self.assertEqual(self.projects["builders-workshop"]["modId"], "block_and_brush")

    def test_impact_reads_pins_and_excludes_unrelated_modules(self):
        with tempfile.TemporaryDirectory() as temp:
            for key in ("hammer", "builders-workshop", "frenchies"):
                p = self.projects[key]
                pin = Path(temp) / p["checkout"] / p["toolkitProperties"]
                pin.parent.mkdir(parents=True)
                modules = "inventory" if key == "frenchies" else "radial,input"
                pin.write_text(f"modules={modules}\nnamespace={key}\nrevision=fixture")
            ecosystem.describe(self.projects, self.contracts, Path(temp))
            result = ecosystem.impact(self.projects, self.contracts, None, "radial")
            self.assertEqual(set(result["direct"]), {"minecraft-toolkit", "hammer", "builders-workshop"})
            self.assertIn("shared-wheels", result["scenarios"])
            self.assertIn("wands", result["partners"])
            self.assertNotIn("wands", result["profiles"])
            with self.assertRaises(ValueError):
                ecosystem.impact(self.projects, self.contracts, None, "absent")

    @unittest.skipUnless(shutil.which("pwsh"), "PowerShell 7 required for the local parity runner")
    def test_parity_plans_keep_iteration_separate_from_full_checks(self):
        runner = WORKSPACE / "Invoke-MinecraftParity.ps1"
        targets = {f"{game}-{loader}" for game in ecosystem.supported_games()
                   for loader in ("fabric", "neoforge")}
        tasks = {"test", "assemble", "compilePlaytestJava"}
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "test checkout"
            for target in targets:
                props = root / "versions" / target / "gradle.properties"
                props.parent.mkdir(parents=True)
                props.write_text(f"minecraft_version={target.rsplit('-', 1)[0]}\n")
            (root / "gradle.properties").write_text("mod_id=block_and_brush\n")

            def plan(*args):
                result = subprocess.run(["pwsh", "-NoProfile", "-File", str(runner),
                                         "-Checkout", str(root), "-Plan", *args],
                                        capture_output=True, text=True, timeout=30)
                self.assertEqual(result.returncode, 0, result.stderr)
                return result.stdout.splitlines()

            full = [f":{target}:{task}" for target in targets for task in tasks]
            self.assertCountEqual(plan(), full)
            self.assertCountEqual(plan("-Scope", "Full"), full)
            self.assertCountEqual(plan("-Scope", "Iterate"), [f":1.21.1-neoforge:{task}" for task in tasks])

    def test_parity_checks_both_loaders_and_independent_manifests(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for loader in ("fabric", "neoforge"):
                props = root / "versions" / f"26.3-{loader}" / "gradle.properties"
                props.parent.mkdir(parents=True)
                props.write_text("minecraft_version=26.3")
            targets = ecosystem.declared_targets(root)
            self.assertEqual([], ecosystem.parity_issues(root, targets, ["26.3"]))
            self.assertIn("missing 26.3-neoforge", ecosystem.parity_issues(root, targets[:1], ["26.3"]))
            props.write_text("minecraft_version=26.4")
            (root / ".github").mkdir()
            (root / ".github/mod-ci.json").write_text(json.dumps({"targets": [{"id": targets[0]}]}))
            (root / ".github/mod-publishing.json").write_text(json.dumps({"dependencies": {targets[1]: {}}}))
            issues = ecosystem.parity_issues(root, targets, ["26.3"])
            self.assertIn("wrong minecraft_version in 26.3-neoforge", issues)
            self.assertIn("mod-ci disagrees with Gradle about 26.3-neoforge", issues)
            self.assertIn("mod-publishing disagrees with Gradle about 26.3-fabric", issues)

    def test_managed_profiles(self):
        with tempfile.TemporaryDirectory() as folder:
            def checks(target, loader):
                return {row["check"] for row in ecosystem.installed(
                    Path(folder), self.projects, Path(folder), loader, target)}
            owned = {"installed/" + p["modId"] for p in self.projects.values() if p["kind"] in {"mod", "client"}}
            self.assertEqual(checks("1.21.1", "neoforge"), owned | {"installed/wands"})
            self.assertEqual(checks("26.3", "fabric"), owned)
            self.assertEqual(checks("26.1.2", "neoforge"), owned | {"installed/wands"})
            with self.assertRaises(ValueError):
                checks("26.3", "neoforge")

    def test_revision_specific_evidence(self):
        state = {"hammer": "123", "builders-workshop": "abc"}
        record = dict(status="PASS", revisions=copy.copy(state), definition="A")
        self.assertEqual(ecosystem.evidence_status(None, state, "A"), "UNTESTED")
        self.assertEqual(ecosystem.evidence_status(record, state, "A"), "PASS")
        self.assertEqual(ecosystem.evidence_status(record, state, "B"), "STALE")
        record["status"] = "FAIL"
        self.assertEqual(ecosystem.evidence_status(record, state, "A"), "FAIL")
        state["hammer"] = "456"
        self.assertEqual(ecosystem.evidence_status(record, state, "A"), "STALE")
        state["hammer"] += "+dirty"
        record["revisions"] = state
        self.assertEqual(ecosystem.evidence_status(record, state, "A"), "STALE")


if __name__ == "__main__":
    unittest.main()
