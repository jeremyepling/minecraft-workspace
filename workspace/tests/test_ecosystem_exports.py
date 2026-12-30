"""Exercise both refresh commands with disposable checkouts, pins and client settings."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile


WORKSPACE = Path(__file__).resolve().parents[1]
SKILL = Path("skills/minecraft-playtest-profile")
MODS = ("florafauna", "hammer", "block_and_brush", "frenchies")


def write_jar(path, mod, loader, minecraft=None, version="2"):
    path.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(path, "w") as jar:
        if loader == "fabric":
            metadata = {"id": mod, "version": version}
            if minecraft:
                metadata["depends"] = {"minecraft": minecraft}
            jar.writestr("fabric.mod.json", json.dumps(metadata))
        else:
            metadata = f'[[mods]]\nmodId="{mod}"\nversion="{version}"'
            if minecraft:
                metadata += f'\n[[dependencies.{mod}]]\nmodId="minecraft"\nversionRange="[{minecraft}]"\n'
            jar.writestr("META-INF/neoforge.mods.toml", metadata)
        if mod == "florafauna":
            for name in ("items/driftwood_planks", "blockstates/driftwood_planks", "blockstates/storage_anchor"):
                jar.writestr(f"assets/florafauna/{name}.json", "{}")
    return path


class EcosystemExportsTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.workspace = self.root / "workspace"
        self.skill = self.workspace / SKILL
        self.cache = self.workspace / ".tmp/playtest-profiles"
        self.output = self.workspace / "builds/playtest-profiles"
        shutil.copytree(WORKSPACE / SKILL / "scripts", self.skill / "scripts")
        # Fabric only reads metadata, so its actual pins are usable offline.
        shutil.copy(WORKSPACE / SKILL / "addons-26.1.2-fabric.json", self.skill)
        shutil.copytree(WORKSPACE / "tools/playtest", self.workspace / "tools/playtest")
        shutil.copyfile(WORKSPACE / "tools/ecosystem.py", self.workspace / "tools/ecosystem.py")
        self.registry = json.loads((WORKSPACE / "ecosystem.json").read_text())
        self.registry["projects"].reverse()  # Neither data generation nor Frenchies checks depend on order.
        (self.workspace / "ecosystem.json").write_text(json.dumps(self.registry))
        settings = self.cache / "26.3-neoforge/settings"
        settings.mkdir(parents=True)
        self.options = settings / "options.txt"
        self.options.write_text("version:1\n")
        (self.root / "run.ps1").write_text("""
param($Script, $Version, $Feature)
$ErrorActionPreference = 'Stop'
function git { 'fixture' }
function Invoke-WebRequest { throw 'Unexpected download' }
$params = @{}
if ($Version) { $params.Action = 'Refresh'; $params.MinecraftVersion = $Version }
if ($Feature) { $params.WorkshopDir = $Feature }
& $Script -SkipBuild -PackVersion 1.0 @params
""")

    def refresh(self, script, *args):
        command = ["pwsh", "-NoProfile", "-File", self.root / "run.ps1", self.skill / "scripts" / script, *args]
        result = subprocess.run(command, cwd=self.root, capture_output=True, text=True,
                                env={**os.environ, "MINECRAFT_KEYBIND_MASTER": str(self.options)})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def neo_pins(self, minecraft):
        cache = self.cache / f"{minecraft}-neoforge/downloads"
        wands = write_jar(self.workspace / "upstream-Wands.jar", "wands", "neoforge")
        cloth = write_jar(cache / "cloth.jar", "cloth", "neoforge")
        manifest = {
            "minecraft": minecraft, "loader": "neoforge", "loaderVersion": "1",
            "local": {"path": wands.name, "filename": wands.name, "requires": "cloth",
                      "sha256": hashlib.sha256(wands.read_bytes()).hexdigest()},
            "modrinth": [{"project": "cloth", "versionId": "cloth", "folder": "mods", "requires": [],
                          "filename": cloth.name, "url": "https://cdn.modrinth.com/cloth.jar",
                          "sha512": hashlib.sha512(cloth.read_bytes()).hexdigest()}],
        }
        if minecraft != "1.21.11":
            addon = write_jar(cache / "bundled.jar", "bundled", "neoforge")
            manifest["bundledMods"] = [{"project": "bundled", "filename": addon.name, "url": "https://mediafilez.forgecdn.net/bundled.jar",
                                        "requires": [], "sha512": hashlib.sha512(addon.read_bytes()).hexdigest()}]
        filename = "addons.json" if minecraft == "26.3" else f"addons-{minecraft}.json"
        (self.skill / filename).write_text(json.dumps(manifest))

    def test_modern_packs(self):
        for minecraft, loader in (("26.1.2", "fabric"), ("26.1.2", "neoforge"), ("26.3", "neoforge")):
            with self.subTest(minecraft=minecraft, loader=loader):
                target = f"{minecraft}-{loader}"
                expected = {}
                for mod in MODS:
                    checkout = self.root / mod / "main"
                    if mod == "block_and_brush":
                        checkout = self.root / "workshop feature"
                    path = checkout / "versions" / target / "build/libs" / f"{mod}-{target}-1.jar"
                    expected[f"overrides/mods/{mod}-{target}-2.jar"] = write_jar(path, mod, loader).read_bytes()
                    (checkout / "gradle.properties").write_text("mod_version=1")
                brine = self.root / "brine/pack-client"
                name = f"brine-{target}-2.0.0.jar"
                # Pack filenames and the version file must agree with jar metadata.
                brine_jar = write_jar(brine / "build/libs" / name, "brine", loader, minecraft, "2.0.0")
                (brine / "version.txt").write_text("2.0.0")
                expected[f"client-overrides/mods/{name}"] = brine_jar.read_bytes()
                docs = self.root / "frenchies/main/docs"
                docs.mkdir(exist_ok=True)
                (docs / "optional-integrations.md").touch()
                if loader == "fabric":
                    self.refresh("Invoke-FabricPlaytestProfile.ps1", "-Feature", "workshop feature")
                    name = "26.1.2 Fabric"
                else:
                    self.neo_pins(minecraft)
                    self.refresh("Invoke-PlaytestProfile.ps1", "-Version", minecraft, "-Feature", "workshop feature")
                    name = f"{minecraft} NeoForge"
                with ZipFile(self.output / f"{name}.mrpack") as pack:
                    for entry, data in expected.items():
                        self.assertEqual(pack.namelist().count(entry), 1)
                        self.assertEqual(pack.read(entry), data)
                    self.assertEqual("overrides/mods/upstream-Wands.jar" in pack.namelist(), loader == "neoforge")
                    if loader == "fabric":
                        pins = json.loads((self.skill / "addons-26.1.2-fabric.json").read_text())["modrinth"]
                        wands = next(pin["filename"] for pin in pins if pin["project"] == "building-wands")
                        downloads = json.loads(pack.read("modrinth.index.json"))["files"]
                        self.assertIn("mods/" + wands, [file["path"] for file in downloads])

    def test_brine_build_routes_match_managed_profiles_and_ultimate_selection(self):
        shutil.copyfile(WORKSPACE / "Build-PlaytestMod.ps1", self.workspace / "Build-PlaytestMod.ps1")
        helper = self.workspace / "tools/playtest/brine_profiles.py"
        helper.parent.mkdir(parents=True, exist_ok=True)
        helper.write_text("print(" + repr(json.dumps([dict(key="riverside", game="1.21.1", loader="neoforge")])) + ")")
        brine = self.root / "brine/pack-client"
        brine.mkdir(parents=True)
        (brine / "version.txt").write_text("0.1.1")
        (self.workspace / "builds/playtest-profiles").mkdir(parents=True)
        (self.workspace / "builds/playtest-profiles/26.3 NeoForge.mrpack").touch()
        runner = self.root / "routing.ps1"
        runner.write_text("""
param([string]$Script, [switch]$Ultimate)
$ErrorActionPreference = 'Stop'
function git { 'main' }
if ($Ultimate) {
    & $Script brine -UltimateSelection -DryRun
} else {
    & $Script brine -AllProfiles -DryRun
}
""")
        command = ["pwsh", "-NoProfile", "-File", runner, self.workspace / "Build-PlaytestMod.ps1"]
        result = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        expected = {
            "26.1.2 fabric -> 26.1.2 Fabric", "26.1.2 neoforge -> 26.1.2 NeoForge",
            "26.3 fabric -> 26.3 Fabric", "26.3 neoforge -> 26.3 NeoForge",
            "1.21.1 neoforge -> Ultimate Selection",
            "1.21.1 neoforge -> riverside",
        }
        self.assertEqual(set(result.stdout.splitlines()),
                         {f"Building brine 0.1.1 for {line}" for line in expected})
        result = subprocess.run([*command, "-Ultimate"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), "Building brine 0.1.1 for 1.21.1 neoforge -> Ultimate Selection")

    def test_historical_pack_needs_only_combined_checkout(self):
        self.neo_pins("1.21.11")
        checkout = self.output / "florafauna-1.21.11"
        write_jar(checkout / "build/libs/florafauna-1.jar", "florafauna", "neoforge")
        (checkout / "gradle.properties").write_text("mod_version=1\nmod_id=florafauna\nminecraft_version=1.21.11")
        self.refresh("Invoke-PlaytestProfile.ps1", "-Version", "1.21.11")
        with ZipFile(self.output / "1.21.11 NeoForge.mrpack") as pack:
            self.assertCountEqual([name for name in pack.namelist() if name.endswith(".jar")],
                                  ["overrides/mods/florafauna-1.jar", "overrides/mods/upstream-Wands.jar"])

    def test_registry_controls_export_eligibility_and_default_checkout(self):
        for project in self.registry["projects"]:
            project["exports"] = project["key"] == "builders-workshop"
            if project["exports"]:
                project["checkout"] = "custom/workshop"
        (self.workspace / "ecosystem.json").write_text(json.dumps(self.registry))
        checkout = self.root / "custom/workshop"
        jar = write_jar(checkout / "versions/26.1.2-fabric/build/libs/block_and_brush-26.1.2-fabric-1.jar",
                        "block_and_brush", "fabric")
        (checkout / "gradle.properties").write_text("mod_version=1")
        self.refresh("Invoke-FabricPlaytestProfile.ps1")
        with ZipFile(self.output / "26.1.2 Fabric.mrpack") as pack:
            self.assertEqual(pack.read("overrides/mods/block_and_brush-26.1.2-fabric-2.jar"), jar.read_bytes())

    def test_development_profile_matches_four_mod_gradle_directory(self):
        self.neo_pins("26.3")
        for name in ("florafauna", "hammer", "builders-workshop", "frenchies"):
            (self.root / name / "main").mkdir(parents=True)
        docs = self.root / "frenchies/main/docs"
        docs.mkdir()
        (docs / "optional-integrations.md").touch()
        # Record the launch request without running its Gradle script block.
        (self.workspace / "Invoke-MinecraftCheck.ps1").write_text("""
param($Kind, [switch]$RequireMouseCapture, $Checkout, $Run)
@{ sources = $Checkout; properties = $properties; game = $GameDir } | ConvertTo-Json
""")
        command = ["pwsh", "-NoProfile", "-File", self.skill / "scripts/Invoke-PlaytestProfile.ps1",
                   "-Action", "Launch"]
        result = subprocess.run(command, cwd=self.root, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        launch = json.loads(result.stdout)
        core = self.root / "florafauna/main"
        companions = ("builders-workshop", "frenchies", "hammer")
        self.assertEqual(launch["sources"], [str(core), *(str(self.root / mod / "main") for mod in companions)])
        self.assertEqual(launch["properties"], [f"-P{mod}Dir={self.root / mod / 'main'}" for mod in companions])
        self.assertEqual(Path(launch["game"]), core / "versions/26.3-neoforge/run/client-main-builders-workshop-frenchies-hammer")
