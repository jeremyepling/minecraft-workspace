"""Exercise the client adapter without starting Gradle or touching personal profiles."""
import json
from pathlib import Path
import sys
import subprocess
import shutil
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

HOME = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HOME / "tools"))
import ecosystem
import workbench as wb


class BrineWorkbench(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.checkout = Path(temp.name) / "brine"
        self.pack = self.checkout / "pack-client"
        for filename in ["scripts/Build-PackClient.ps1", "pack-client/src/fabric/resources/fabric.mod.json",
                         "pack-client/src/neoforge/resources/META-INF/neoforge.mods.toml"]:
            path = self.checkout / filename
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({"id": "brine"}))
        (self.pack / "version.txt").write_text("0.1.8")
        self.pins = self.pack / "shared.gradle"
        self.pins.write_text("\n".join(f"    '{game}': [neo:'x', fabric:'y']," for game in ecosystem.supported_games()))

    def test_shared_matrix(self):
        targets = ecosystem.declared_targets(self.checkout)
        self.assertEqual(len(targets), 2 * len(ecosystem.supported_games()))
        self.assertEqual(ecosystem.mod_metadata(self.checkout), dict(mod_id="brine", mod_version="0.1.8"))
        with patch.object(wb, "HOME", self.checkout.parent / "workspace"), patch.object(wb, "catalog",
                return_value=({"brine": dict(key="brine", kind="client", modId="brine", profiles=True,
                                             targets=targets, checkout="brine")}, [])), patch("workbench_ownership.review"):
            self.assertEqual(wb.plan("brine", "Iterate")["targets"], ["26.3-fabric"])
            tasks = wb.plan("brine", "Full")["tasks"]
            self.assertEqual(sum("Build-PackClient" in task for task in tasks), len(targets))
            self.assertEqual(sum("node " in task for task in tasks), 1)
        self.pins.write_text(self.pins.read_text().replace("neo:'x'", "", 1))
        self.assertTrue(any("neoforge" in issue for issue in ecosystem.parity_issues(
            self.checkout, ecosystem.declared_targets(self.checkout), ecosystem.supported_games())))

    @unittest.skipUnless(shutil.which("pwsh"), "PowerShell required")
    def test_listener_does_not_restart_a_legacy_snapshot(self):
        workspace = self.checkout.parent / "workspace"
        workspace.mkdir()
        script = workspace / "Sync-Brine.ps1"
        shutil.copyfile(HOME / script.name, script)
        base = self.checkout / "local/pack-deploy"
        rev = "a" * 40
        host = base / rev / "scripts"
        host.mkdir(parents=True)
        (base / "installed.txt").write_text(rev)
        (host / "pack-voice.mjs").write_text("process.exit(1)")
        subprocess.run(["pwsh", "-NoProfile", "-File", str(script), "-Listen"], check=True)

    def test_client_jar_identity(self):
        target = "26.3-fabric"
        jar = ecosystem.package_path(self.checkout, target, "brine.jar")
        self.assertEqual(jar, self.pack / "build/libs/brine.jar")
        self.assertEqual(ecosystem.build_path(self.checkout, target), self.pack / "build" / target)
        jar.parent.mkdir(parents=True)
        for mod_id in ("brine", "worldstudio_menu"):
            with ZipFile(jar, "w") as z:
                z.writestr("brine.properties", "loader=fabric\nminecraft=26.3\nversion=0.1.8")
                z.writestr("dev/brine/pack/BrineFabric.class", b"")
                z.writestr("fabric.mod.json", json.dumps(dict(id=mod_id, version="0.1.8", environment="client",
                                                              depends={"minecraft": "26.3"})))
            if mod_id == "brine":
                ecosystem.verify_package(jar, "brine", target, "0.1.8")
            else:
                with self.assertRaises(ValueError):
                    ecosystem.verify_package(jar, "brine", target, "0.1.8")
            with self.assertRaises(ValueError):
                ecosystem.verify_package(jar, "brine", "26.4.1-fabric", "0.1.8")
