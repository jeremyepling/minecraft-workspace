"""Personal enrollment must never touch the real launcher database or mods folder."""
import json
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.playtest import brine_profiles as registry


class PersonalProfiles(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.pack = self.root / "profiles/Example-0.1.1"
        (self.pack / "mods").mkdir(parents=True)
        self.config = self.root / "profiles.json"
        self.workspace = self.root / "workspace"
        self.workspace.mkdir()
        self.launcher = self.root / "Instances"
        self.launcher.mkdir()
        for stub in (patch.object(registry, "busy", return_value=False),
                     patch.object(registry, "WORKSPACE", self.workspace),
                     patch.object(registry, "launcher_roots", return_value=[self.pack.parent, self.launcher])):
            stub.start()
            self.addCleanup(stub.stop)
        db = sqlite3.connect(self.root / "app.db")
        db.executescript("""
          CREATE TABLE instances(path, install_stage, applied_content_set_id);
          CREATE TABLE instance_content_sets(id, game_version, loader);
          INSERT INTO instances VALUES ('Example-0.1.1','installed',3);
          INSERT INTO instance_content_sets VALUES (3,'1.21.1','neoforge');
        """)
        db.close()

    def cli(self, *args):
        with patch.object(registry, "CONFIG", self.config), patch.object(sys, "argv", ["cli", *args]):
            registry.main()

    def test_riverside_is_listener_only_and_private_instances_are_excluded(self):
        entry, = registry.enrolled(dict(riverside=str(self.pack)), [])
        self.assertTrue(entry["hostOnly"])
        with self.assertRaisesRegex(ValueError, "promotion"):
            registry.install(entry, self.make_build())
        (self.pack / ".workbench-instance").touch()
        self.assertEqual(registry.enrolled(dict(personal=str(self.pack)), []), [])

    def mock_full(self):
        # Model an immutable queue archive, including recovery after cache damage.
        (self.workspace / "tools/brine_release.py").write_text("""
import json, hashlib, sys
from pathlib import Path
root = Path(__file__).parents[2]
brine = root / 'brine'
folder = brine / 'local/pack-deploy' / sys.argv[2]
cache = folder / 'artifacts'
cache.mkdir(parents=True, exist_ok=True)
(folder / 'release.json').write_text('{}')
clients = {}
for source in [*root.glob('profiles/*/mods/brine-*.jar'), *brine.glob('pack-client/build/libs/brine-*.jar')]:
    data = source.read_bytes()
    dest = cache / source.name
    if not dest.exists() or dest.read_bytes() != data:
        dest.write_bytes(data)
        with (brine / 'scripts/count').open('a') as log:
            print(source.name[6:-10], file=log)
    clients[source.name] = hashlib.sha512(data).hexdigest()
print(json.dumps(clients))
""")
        (self.workspace / "tools/playtest/riverside_build_wake.py").touch()

    def test_register_update_and_remove(self):
        self.cli("register", "example", str(self.pack))
        self.cli("register", "example", str(self.pack))
        entry, = registry.profiles(json.loads(self.config.read_text()))
        self.assertEqual(entry, dict(key="example", game="1.21.1", loader="neoforge", path=str(self.pack)))
        src = self.root / "brine-1.21.1-neoforge-0.1.8.jar"
        with ZipFile(src, "w") as jar:
            jar.writestr("brine.properties", "minecraft=1.21.1\nloader=neoforge\nversion=0.1.8")
            jar.writestr("META-INF/neoforge.mods.toml", """
                [[mods]]
                modId="brine"
                version="0.1.8"
                [[dependencies.brine]]
                modId="minecraft"
                versionRange="[1.21.1]"
            """)
        if sys.platform == "win32":
            self.cli("install", "example", str(src))
            self.cli("install", "example", str(src))
            self.assertEqual((self.pack / "mods" / src.name).read_bytes(), src.read_bytes())
        self.cli("remove", "example")
        self.assertEqual(json.loads(self.config.read_text()), {})

    def test_reject_reserved_duplicate_bad_keys_and_missing_loader(self):
        for key in ["fabric-263", "../bad", "Two Words"]:
            with self.assertRaises(ValueError):
                registry.profiles({key: str(self.pack)})
        with self.assertRaises(ValueError):
            registry.profiles({"one": str(self.pack), "two": str(self.pack)})
        with patch.object(registry, "target", return_value=("1.20.1", "neoforge")):
            with self.assertRaises(ValueError):
                registry.profiles({"unsupported": str(self.pack)})
        (self.pack / "install-journal.json").touch()
        with self.assertRaises(ValueError):
            registry.profiles({"busy": str(self.pack)})

    def test_curseforge_profile(self):
        folder = self.root / "My pack"
        (folder / "mods").mkdir(parents=True)
        file = folder / "minecraftinstance.json"
        file.write_text(json.dumps(dict(gameVersion="1.21.1", isValid=True, isEnabled=True,
                                        baseModLoader=dict(name="neoforge-21.1.268"))))
        self.assertEqual(registry.target(folder), ("1.21.1", "neoforge"))
        file.write_text(json.dumps(dict(isValid=True, isEnabled=False)))
        with self.assertRaises(ValueError):
            registry.target(folder)

    def make_build(self, version="0.1.8"):
        path = self.root / f"brine/pack-client/build/libs/brine-1.21.1-neoforge-{version}.jar"
        path.parent.mkdir(parents=True, exist_ok=True)
        with ZipFile(path, "w") as jar:
            jar.writestr("brine.properties", f"minecraft=1.21.1\nloader=neoforge\nversion={version}")
            jar.writestr("META-INF/neoforge.mods.toml", f"""
                [[mods]]
                modId="brine"
                version="{version}"
                [[dependencies.brine]]
                modId="minecraft"
                versionRange="[1.21.1]"
            """)
        return path

    @unittest.skipUnless(sys.platform == "win32", "Windows profile lock")
    def test_recheck_running_target_after_taking_lock(self):
        source = self.make_build()
        entry, = registry.profiles(dict(example=str(self.pack)))
        with patch.object(registry, "busy", side_effect=[False, True]), self.assertRaises(registry.ProfilePending):
            registry.install(entry, source)
        self.assertFalse(list((self.pack / "mods").glob("*.jar")))

    @unittest.skipUnless(sys.platform == "win32" and shutil.which("pwsh"), "Windows profile lock and pwsh")
    def test_deployment_reuses_verified_targets_until_personal_profile_closes(self):
        source = Path(__file__).resolve().parents[1]
        tools = self.workspace / "tools/playtest"
        tools.mkdir(parents=True)
        self.config.write_text(json.dumps({"example":str(self.pack)}))
        for rel in ("Sync-Brine.ps1", "Build-PlaytestMod.ps1", "ecosystem.json",
                    "tools/ecosystem.py", "tools/playtest/sync_jar.py"):
            shutil.copyfile(source / rel, self.workspace / rel)
        (tools / "profile_activity.py").write_text("def busy(profile): return False")
        (tools / "brine_profiles.py").write_text(f"""import sys
sys.path.insert(0, {str(source)!r})
from tools.playtest import brine_profiles as r
r.CONFIG = r.Path({str(self.config)!r})
r.WORKSPACE = r.Path({str(self.workspace)!r})
r.launcher_roots = lambda: []
r.busy = lambda path: (path / "active").exists()
try:
    r.main()
except r.ProfilePending:
    sys.exit(75)
""")
        (self.workspace / "Invoke-MinecraftCheck.ps1").write_text("""
param($MinecraftVersion, $Kind, $Checkout, $Run)
Push-Location $Checkout
try { & $Run } finally { Pop-Location }
""")
        self.mock_full()
        probe = self.workspace / "probe.ps1"
        probe.write_text(r"""
$ErrorActionPreference = 'Stop'
$env:PLAYTEST_PROFILES_DIR = Join-Path (Split-Path $PSScriptRoot) 'profiles'
function git {
    $global:LASTEXITCODE = 0
    if ($args -contains 'branch') { return 'main' }
    if ($args -contains 'remote') { return 'https://github.com/jeremyepling/brine.git' }
    if ($args -contains 'status') { return }
    return ('a' * 40)
}
function Get-ScheduledTask { [pscustomobject]@{State='Ready'} }
function Start-ScheduledTask { 'listener-restart' }
& "$PSScriptRoot/Sync-Brine.ps1"
""")
        self.make_build()
        brine = self.root / "brine"
        (brine / "pack-client/version.txt").write_text("0.1.8")
        deploy = brine / "local/pack-deploy"
        revision = "a" * 40
        for name in ["pack-voice.mjs", "brine-voice.mjs", "brine-supplies.mjs", "codex-runtime.mjs",
                     "voice/WindowsVoiceHost.cs", "voice/WindowsAudio.cs"]:
            file = brine / "scripts" / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.touch()
        builds = brine / "scripts/count"
        (brine / "scripts/Build-PackClient.ps1").write_text("""
param($Target,$Loader,$Version)
Add-Content -LiteralPath "$PSScriptRoot/count" -Value "$Target-$Loader"
""")
        for name in registry.DEFAULT_NAMES:
            path = self.pack.parent / name
            (path / "mods").mkdir(parents=True)
            game, loader = name.lower().split()
            with ZipFile(brine / f"pack-client/build/libs/brine-{game}-{loader}-0.1.8.jar", "w") as jar:
                if loader == "fabric":
                    jar.writestr("fabric.mod.json", json.dumps(
                        dict(id="brine", version="0.1.8", depends=dict(minecraft=game))))
                else:
                    jar.writestr("META-INF/neoforge.mods.toml", f"""
                        [[mods]]
                        modId="brine"
                        version="0.1.8"
                        [[dependencies.brine]]
                        modId="minecraft"
                        versionRange="[{game}]"
                    """)

        def tick():
            result = subprocess.run(["pwsh","-NoProfile","-File",str(probe)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            return result.stdout

        active = self.pack / "active"
        active.touch()
        for attempt in range(2):
            output = tick()
            self.assertIn("Queued", output)
            if attempt:
                self.assertEqual(output.count("Already verified:"), 3)
            self.assertEqual(len(builds.read_text().splitlines()), 4)
            self.assertFalse((deploy / "installed.txt").exists())
            self.assertFalse((self.pack / ".playtest-builds").exists())
            self.assertFalse(list((self.pack / "mods").iterdir()))
        # Never trust a changed snapshot. Rebuild just the damaged target, then
        # install the remaining destination after the player exits without Gradle.
        (deploy / revision / "artifacts" / "brine-26.3-fabric-0.1.8.jar").write_bytes(b"damaged")
        self.assertIn("Queued", tick())
        self.assertEqual(builds.read_text().splitlines()[4:], ["26.3-fabric"])
        active.unlink()
        self.assertIn("listener-restart", tick())
        self.assertEqual((deploy / "installed.txt").read_text(), revision)
        self.assertEqual(len(builds.read_text().splitlines()), 5)
        self.assertEqual(len(list((self.pack / "mods").glob("brine-*.jar"))), 1)

    @unittest.skipUnless(shutil.which("pwsh"), "PowerShell 7 required")
    def test_listener_refresh_for_install_idle_and_disable(self):
        # Exercise the real deployment path with isolated launcher roots, Git and task scheduler.
        source = Path(__file__).resolve().parents[1]
        bridge = self.workspace / "tools/playtest/brine_profiles.py"
        bridge.parent.mkdir(parents=True)
        bridge.write_text(f"""import sys
sys.path.insert(0, {str(source)!r})
from tools.playtest import brine_profiles as r
r.WORKSPACE = r.Path({str(self.workspace)!r})
r.CONFIG = r.Path({str(self.config)!r})
r.launcher_roots = lambda: [r.Path({str(self.pack.parent)!r})]
r.main()
""", encoding="utf8")
        shutil.copyfile(source / "Sync-Brine.ps1", self.workspace / "Sync-Brine.ps1")
        self.mock_full()
        probe = self.workspace / "probe.ps1"
        probe.write_text(r"""
$ErrorActionPreference = 'Stop'
$env:PLAYTEST_PROFILES_DIR = Join-Path (Split-Path $PSScriptRoot) 'profiles'
function git {
    $global:LASTEXITCODE = 0
    if ($args -contains 'ls-remote' -and (Test-Path "$PSScriptRoot/../brine/local/pack-deploy/registered.json")) {
        throw 'Reusing a published host for a profile change should work offline'
    }
    if ($args -contains 'branch') { return 'main' }
    if ($args -contains 'remote') { return 'https://github.com/jeremyepling/brine.git' }
    if ($args -contains 'status') { return }
    return ('a' * 40)
}
function Get-ScheduledTask { [pscustomobject]@{State='Ready'} }
function Start-ScheduledTask { 'listener-restart' }
& "$PSScriptRoot/Sync-Brine.ps1"
""")
        build = self.make_build()
        brine = self.root / "brine"
        (brine / "pack-client/version.txt").write_text("0.1.8")
        deploy = brine / "local/pack-deploy"
        deploy.mkdir(parents=True)
        revision = "a" * 40
        (deploy / "installed.txt").write_text(revision)
        for name in ["pack-voice.mjs", "brine-voice.mjs", "brine-supplies.mjs", "codex-runtime.mjs",
                     "voice/WindowsVoiceHost.cs", "voice/WindowsAudio.cs"]:
            file = brine / "scripts" / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.touch()
        for name in registry.DEFAULT_NAMES:
            path = self.pack.parent / name
            (path / "mods").mkdir(parents=True)
            (path / ".playtest-builds").mkdir()
            jar = path / "mods" / ("brine-" + name.lower().replace(" ", "-") + "-0.1.8.jar")
            jar.touch()
            (path / ".playtest-builds/brine.sha512").write_text(registry.digest(jar))

        def check(restart):
            result = subprocess.run(["pwsh", "-NoProfile", "-File", str(probe)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.count("listener-restart"), int(restart))
            self.assertFalse(self.config.exists())
            self.assertEqual((deploy / "installed.txt").read_text(), revision)
            return json.loads((deploy / revision / "profiles.json").read_text(encoding="utf8"))

        installed = self.pack / "mods" / build.name
        shutil.copy2(build, installed)
        key = registry.enrolled({}, [])[0]["key"]
        self.assertEqual(check(True)[key], str(self.pack))
        self.assertEqual(check(False)[key], str(self.pack))
        disabled = installed.rename(installed.with_suffix(".jar.disabled"))
        self.assertEqual(set(check(True)), registry.DEFAULT_KEYS)
        self.assertTrue(disabled.is_file())
        self.assertFalse(installed.exists())

    def test_detect_without_config_then_disable_remove_and_reinstall(self):
        build = self.make_build()
        installed = self.pack / "mods/brine.jar"
        self.assertFalse(registry.enrolled({}, []))
        shutil.copy2(build, installed)
        entry, = registry.enrolled({}, [])
        self.assertEqual(entry["path"], str(self.pack))
        self.assertTrue(entry["automatic"])
        self.assertFalse(self.config.exists())
        self.assertFalse((self.pack / ".playtest-builds").exists())
        self.assertEqual([e["key"] for e in registry.enrolled({"manual": str(self.pack)}, [])], ["manual"])
        disabled = installed.rename(installed.with_suffix(".jar.disabled"))
        self.assertFalse(registry.enrolled({}, []))
        disabled.rename(installed)
        self.assertEqual(registry.enrolled({}, []), [entry])
        installed.unlink()
        self.assertFalse(registry.enrolled({}, []))
        with self.assertRaises(FileNotFoundError):
            registry.install(entry, build)
        self.assertFalse(installed.exists())

    def test_fabric_with_an_unrelated_broken_pack(self):
        build = self.root / "brine/pack-client/build/libs/brine-26.3-fabric-0.1.8.jar"
        build.parent.mkdir(parents=True)
        with ZipFile(build, "w") as jar:
            jar.writestr("brine.properties", "minecraft=26.3\nloader=fabric\nversion=0.1.8")
            jar.writestr("fabric.mod.json", json.dumps(dict(id="brine", version="0.1.8", depends={"minecraft": "26.3"})))
        for name in ("Broken", "My Fabric Pack"):
            pack = self.launcher / name
            (pack / "mods").mkdir(parents=True)
            data = dict(gameVersion="26.3", isEnabled=True, isValid=True, baseModLoader=dict(name="fabric-0.19"))
            (pack / "minecraftinstance.json").write_text(json.dumps([] if name == "Broken" else data))
            shutil.copy2(build, pack / "mods" / build.name)
        entry, = registry.enrolled({}, [])
        self.assertEqual((entry["game"], entry["loader"], entry["path"]), ("26.3", "fabric", str(pack)))

    def test_reject_duplicate_modified_wrong_target_and_unrelated_pack(self):
        build = self.make_build()
        installed = self.pack / "mods/brine.jar"
        installed.write_bytes(build.read_bytes() + b"changed")
        self.assertFalse(registry.enrolled({}, []))
        shutil.copy2(build, installed)
        with patch.object(registry, "target", return_value=("26.3", "neoforge")):
            self.assertFalse(registry.enrolled({}, []))
        with patch.object(registry, "target", return_value=("1.21.1", "fabric")):
            self.assertFalse(registry.enrolled({}, []))
        shutil.copy2(build, self.pack / "mods/a-different-filename.jar")
        self.assertFalse(registry.enrolled({}, []))
        folder = self.launcher / "Other game"
        (folder / "mods").mkdir(parents=True)
        (folder / "minecraftinstance.json").write_text("bad json")
        shutil.copy2(build, folder / "mods/brine.jar")
        self.assertFalse(registry.enrolled({}, []))

    def test_curseforge_and_modrinth_distinct_and_opt_out_is_sticky(self):
        build = self.make_build()
        folder = self.launcher / "Example-0.1.1"
        (folder / "mods").mkdir(parents=True)
        (folder / "minecraftinstance.json").write_text(json.dumps(dict(gameVersion="1.21.1", isValid=True,
            isEnabled=True, baseModLoader=dict(name="neoforge-21.1.268"))))
        for root in (folder, self.pack):
            shutil.copy2(build, root / "mods" / build.name)
        a, b = registry.enrolled({}, [])
        self.assertNotEqual(a["key"], b["key"])
        self.cli("remove", a["key"])
        blocked = self.root / "excluded-profiles.json"
        self.assertEqual(registry.enrolled({}, json.loads(blocked.read_text())), [b])
        self.cli("register", "explicit", str(self.pack))
        self.assertEqual(json.loads(blocked.read_text()), [])
        self.cli("remove", "explicit")
        self.assertEqual(registry.enrolled({}, json.loads(blocked.read_text())), [b])

    def test_clean_workbench_receipt_survives_build_cleanup(self):
        build = self.make_build()
        db = self.workspace / ".workbench/history.sqlite3"
        db.parent.mkdir()
        shutil.copy2(build, self.pack / "mods" / build.name)
        row = dict(mod="brine", spec=dict(kind="parity", branch="main", dirty=None),
                   artifacts={"1.21.1-neoforge": dict(name=build.name, sha512=registry.digest(build))})
        build.unlink()
        con = sqlite3.connect(db)
        con.execute("CREATE TABLE queue (state,detail)")
        con.execute("INSERT INTO queue VALUES ('FAIL',?)", (json.dumps(row),))
        con.commit()
        self.assertFalse(registry.enrolled({}, []))
        con.execute("UPDATE queue SET state='PASS'")
        con.commit()
        con.close()
        self.assertEqual(len(registry.enrolled({}, [])), 1)

    @unittest.skipUnless(sys.platform == "win32", "Windows profile lock")
    def test_upgrade_auto_profile_without_reinstalling_removed_jar(self):
        older, newer = self.make_build(), self.make_build("0.1.9")
        shutil.copy2(older, self.pack / "mods" / older.name)
        current, = registry.enrolled({}, [])
        registry.install(current, newer)
        updated, = registry.enrolled({}, [])
        self.assertEqual(updated["version"], "0.1.9")
        self.assertEqual(current["key"], updated["key"])
        with self.assertRaises(ValueError):
            registry.install(updated, older)
