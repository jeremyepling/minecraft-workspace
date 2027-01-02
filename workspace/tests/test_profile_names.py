from contextlib import nullcontext
import hashlib
import os
import shutil
import subprocess
import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

workspace = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(workspace / "skills/minecraft-playtest-profile/scripts"))
sys.path.insert(0, str(workspace))
from tools.playtest import sync_jar as updater, profile_activity
from export_mrpack import installed_changes


def fixture_root(name):
    # Hosted Windows TEMP can contain a DOS short alias. Canonicalize only
    # the trusted fixture parent, leaving repair children subject to checks.
    return Path(name).resolve(strict=True)


class ProfileNamesTest(unittest.TestCase):
    def setUp(self):
        busy = patch.object(profile_activity, "busy", return_value=False)
        self.busy = busy.start()
        self.addCleanup(busy.stop)
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = fixture_root(temp.name)
        self.profile = self.root / "26.1.2 Fabric"
        self.mods = self.profile / "mods"
        self.mods.mkdir(parents=True)
        self.receipts = self.profile / ".playtest-builds"
        self.receipts.mkdir()

    def jar(self, path, mod="hammer", version="1", loader="fabric", minecraft="26.1.2"):
        with ZipFile(path, "w") as jar:
            if loader == "fabric":
                jar.writestr("fabric.mod.json", json.dumps({
                    "id": mod, "version": version, "depends": {"minecraft": minecraft}
                }))
            else:
                jar.writestr("META-INF/neoforge.mods.toml", f'[[mods]]\nmodId="{mod}"\nversion="{version}"')
            if mod == "florafauna":
                jar.writestr("assets/florafauna/blockstates/storage_anchor.json", "")
        return path

    def riverside_jar(self, path, mod, version):
        with ZipFile(path, "w") as jar:
            jar.writestr("META-INF/neoforge.mods.toml",
                         f'[[mods]]\nmodId="{mod}"\nversion="{version}"\n[[dependencies.{mod}]]\n'
                         'modId="minecraft"\nversionRange="[1.21.1]"')
            if mod == "florafauna":
                jar.writestr("assets/florafauna/blockstates/storage_anchor.json", "")
            if mod == "frenchies":
                for recipe in ("exercise_wheel", "chicken_training_treat", "hearty_dog_stew", "homemade_dog_biscuit"):
                    provider = "create" if recipe == "exercise_wheel" else "farmersdelight"
                    jar.writestr(f"data/frenchies/recipe/{recipe}.json", json.dumps({
                        "neoforge:conditions":[{"type":"neoforge:mod_loaded","modid":provider}]}))
        return path

    def test_profile_build_defaults_to_neoforge_and_respects_explicit_targets(self):
        app = self.root / "workspace"
        app.mkdir()
        for name in ("ecosystem.json", "Build-PlaytestMod.ps1"):
            shutil.copyfile(workspace / name, app / name)
        checkout = self.root / "hammer/worktrees/demo"
        for name in ("1.21.1-neoforge", "26.3-fabric", "26.1.2-fabric", "26.1.2-neoforge"):
            folder = checkout / "versions" / name
            folder.mkdir(parents=True)
            (folder / "gradle.properties").touch()
        def plan(*args):
            return subprocess.run(["pwsh", "-NoProfile", "-File", str(app / "Build-PlaytestMod.ps1"),
                                   "-Checkout", str(checkout), "-DryRun", *args],
                                  capture_output=True, text=True, timeout=20)
        blocked = plan()
        self.assertNotEqual(blocked.returncode, 0)
        self.assertIn("Feature Playtest", blocked.stderr)
        checkout = self.root / "hammer/main"
        (checkout.parent / "worktrees/demo").rename(checkout)
        subprocess.check_call(["git", "init", "-q", "-b", "main", str(checkout)])
        self.assertEqual(plan().stdout.split()[-1], ":1.21.1-neoforge:assemble")
        self.assertEqual(plan("-Target", "26.3").stdout.split()[-1], ":26.3-fabric:assemble")
        self.assertEqual(plan("-Target", "26.1.2", "-Loader", "both").stdout.split()[-2:],
                         [":26.1.2-fabric:assemble", ":26.1.2-neoforge:assemble"])

    def test_unfinished_brine_build_cannot_target_registered_profiles(self):
        app = self.root / "workspace"
        app.mkdir()
        for name in ("ecosystem.json", "Build-PlaytestMod.ps1"):
            shutil.copyfile(workspace / name, app / name)
        checkout = self.root / "brine/worktrees/demo"
        (checkout / "scripts").mkdir(parents=True)
        (checkout / "scripts/Build-PackClient.ps1").touch()
        (checkout / "pack-client").mkdir()
        (checkout / "pack-client/version.txt").write_text("0.1.0")
        cmd = ["pwsh", "-NoProfile", "-File", str(app / "Build-PlaytestMod.ps1"),
               "-Checkout", str(checkout), "-DryRun"]
        self.assertIn("Feature Playtest", subprocess.run(cmd, capture_output=True, text=True, timeout=20).stderr)
        all_profiles = subprocess.run([*cmd, "-AllProfiles"], text=True, capture_output=True, timeout=20)
        self.assertNotEqual(all_profiles.returncode, 0)
        self.assertIn("registered main or playtest checkout", all_profiles.stderr)

    def test_iteration_bootstrap_and_update_are_isolated_from_riverside(self):
        preview = self.root / "1.21.1 NeoForge"
        self.enterContext(patch.object(updater, "PREVIEW_PATH", preview.resolve()))
        mods = preview / "mods"
        mods.mkdir(parents=True)
        pack = self.root / "Riverside-0.1.1" / "mods"
        pack.mkdir(parents=True)
        live = self.riverside_jar(pack / "hammer.jar", "hammer", "1")
        saved = live.read_bytes()
        source = self.riverside_jar(self.root / "preview.jar", "hammer", "2")
        for attempt in (lambda: updater.sync("neoforge", source, preview, required_id="hammer"),
                        lambda: updater.replace_enrolled("neoforge", source, preview, {"hammer"}),
                        lambda: updater.finish_pending(preview, "hammer", "neoforge", mods / "hammer.jar")):
            with self.assertRaisesRegex(ValueError, "Integration Preview"):
                attempt()
        self.assertFalse(list(mods.iterdir()))
        self.assertEqual(live.read_bytes(), saved)

    @unittest.skipUnless(os.name == "nt", "Windows path aliases")
    def test_repair_fixture_recognizes_short_and_long_temporary_roots(self):
        import ctypes
        parent = self.root / "Workbench Test With Spaces"
        parent.mkdir()
        short = ctypes.create_unicode_buffer(32768)
        size = ctypes.windll.kernel32.GetShortPathNameW(str(parent), short, len(short))
        self.assertTrue(0 < size < len(short))
        # Volumes with 8.3 names disabled may return the original long path.
        self.assertEqual(fixture_root(short.value), parent)
        self.assertEqual(fixture_root(parent), parent)

    def test_repair_rejects_redirected_child_even_under_canonical_home(self):
        scope = hashlib.sha256(os.fsencode(os.path.normcase(str(self.profile.resolve())))).hexdigest()[:32]
        cache = self.root / "Riverside" / "workbench-v1" / scope
        cache.mkdir(parents=True)
        resolve = Path.resolve
        def redirect(path, *args, **kwargs):
            if path == cache:
                return self.root / "other"
            return resolve(path, *args, **kwargs)
        with patch.dict(os.environ, LOCALAPPDATA=str(self.root)), patch.object(Path, "resolve", redirect):
            with self.assertRaisesRegex(ValueError, "Redirected profile repair directory"):
                updater.repair_directory(self.profile)

    def test_repair_cache_only_tracks_installs_into_an_enrolled_profile(self):
        profile = self.root / "Riverside"
        mods = profile / "mods"
        mods.mkdir(parents=True)
        receipts = profile / ".playtest-builds"
        receipts.mkdir()
        scope = hashlib.sha256(os.fsencode(os.path.normcase(str(profile.resolve())))).hexdigest()[:32]
        cache = self.root / "Riverside" / "workbench-v1" / scope
        with patch.dict(os.environ, LOCALAPPDATA=str(self.root)):
            for mod in ("hammer", "brine", "florafauna", "frenchies", "block_and_brush"):
                with self.subTest(mod=mod):
                    old = self.jar(mods / f"{mod}-old.jar", mod, "1", "neoforge")
                    source = self.riverside_jar(self.root / f"{mod}.jar", mod, "2")
                    if mod == "hammer":
                        updater.replace_enrolled("neoforge",source,profile,{mod},minecraft="1.21.1")
                        self.assertFalse(cache.exists())
                        cache.mkdir(parents=True)
                        installed = mods / "hammer-1.21.1-neoforge-2.jar"
                        for loader in ("fabric", "neoforge"):
                            wrong = self.jar(self.root / "wrong.jar", loader=loader)
                            with self.assertRaisesRegex(ValueError, "Riverside"):
                                updater.replace_enrolled(loader, wrong, profile, {mod})
                            self.assertEqual(installed.read_bytes(), source.read_bytes())
                            self.assertEqual(list(cache.iterdir()), [])
                    if mod == "brine":
                        with self.assertRaisesRegex(ValueError, "promotion"):
                            updater.replace_enrolled("neoforge", source, profile, {mod})
                        with self.assertRaisesRegex(ValueError, "promotion"):
                            updater.finish_pending(profile, mod, "neoforge", old.name)
                        with self.assertRaisesRegex(ValueError, "promotion"):
                            updater.cache_repair_build(profile, mod, old, updater.digest(old))
                        self.assertTrue(old.exists())
                        self.assertFalse((cache / "brine.jar").exists())
                        continue
                    updater.replace_enrolled("neoforge", source, profile, {mod})
                    cached = cache / f"{mod}.jar"
                    self.assertFalse(old.exists())
                    self.assertEqual(cached.read_bytes(),source.read_bytes())
                    self.assertEqual(updater.digest(cached),(receipts/f"{mod}.sha512").read_text())
                    other = self.riverside_jar(self.root / "other.jar",mod,"3")
                    updater.replace_enrolled("neoforge",other,profile,{mod},minecraft="1.21.1")
                    self.assertEqual(cached.read_bytes(),other.read_bytes())
            self.assertEqual(len(list(cache.iterdir())),4)

    @unittest.skipUnless(sys.platform == "win32", "Windows deferred installer")
    def test_repair_copy_advances_only_after_pending_install(self):
        profile = self.root / "Riverside"
        (profile / "mods").mkdir(parents=True)
        current = self.jar(profile / "mods/hammer-old.jar",loader="neoforge")
        source = self.riverside_jar(self.root / "new.jar","hammer","2")
        scope = hashlib.sha256(os.fsencode(os.path.normcase(str(profile.resolve())))).hexdigest()[:32]
        cache = self.root / "Riverside" / "workbench-v1" / scope
        cache.mkdir(parents=True)
        error = PermissionError()
        error.winerror = 32
        with patch.dict(os.environ, LOCALAPPDATA=str(self.root)):
            with patch.object(updater,"install",side_effect=error), patch.object(updater.subprocess,"Popen"):
                updater.sync("neoforge",source,profile,required_id="hammer",minecraft="1.21.1")
            self.assertEqual(list(cache.iterdir()),[])
            updater.finish_pending(profile,"hammer","neoforge",current)
            self.assertEqual((cache/"hammer.jar").read_bytes(),source.read_bytes())

    def test_current_name_with_identical_bytes_and_upstream_exception(self):
        for mod in ("hammer", "florafauna", "frenchies", "block_and_brush", "wands"):
            source = self.jar(self.root / (mod + "_upstream.jar"), mod)
            old = self.mods / (mod + "-old.jar")
            old.write_bytes(source.read_bytes())
            updater.replace_enrolled("fabric", source, self.profile, {mod})
            expected = source.name if mod == "wands" else f"{mod}-26.1.2-fabric-1.jar"
            self.assertEqual((self.mods / expected).read_bytes(), source.read_bytes())
            self.assertFalse(old.exists())
            self.assertEqual((self.receipts / f"{mod}.sha512").read_text(), updater.digest(source))

    def test_deferred_brine_install_blocks_host_activation(self):
        source = self.jar(self.root / "brine-26.1.2-fabric-0.1.8.jar", "brine", "0.1.8")
        self.busy.return_value = True
        with self.assertRaisesRegex(updater.ProfilePending, "Waiting"):
            updater.sync_brine("fabric", source, self.profile)

    def test_brine_first_install_replaces_only_its_enabled_identity(self):
        unrelated = self.jar(self.mods / "hammer.jar")
        for version in ("0.1.1", "0.1.2"):
            name = f"brine-26.1.2-fabric-{version}.jar"
            source = self.jar(self.root / name, "brine", version)
            updater.sync_brine("fabric", source, self.profile)
            self.assertCountEqual([path.name for path in self.mods.iterdir()], [name, unrelated.name])
            self.assertEqual((self.receipts / "brine.sha512").read_text(), updater.digest(source))
        installed = self.mods / name
        disabled = installed.with_suffix(".jar.disabled")
        installed.rename(disabled)
        with self.assertRaisesRegex(ValueError, "disabled"):
            updater.sync_brine("fabric", source, self.profile)
        self.assertCountEqual([path.name for path in self.mods.iterdir()], [disabled.name, unrelated.name])

    def test_brine_upgrade_backs_up_the_old_id_and_keeps_only_the_new_jar(self):
        old = self.jar(self.mods / "old-companion.jar", updater.LEGACY_BRINE_MOD_ID, "0.1.7")
        previous = old.read_bytes()
        source = self.jar(self.root / "brine-26.1.2-fabric-0.1.8.jar", "brine", "0.1.8")
        updater.sync_brine("fabric", source, self.profile)
        self.assertFalse(old.exists())
        self.assertEqual((self.mods / source.name).read_bytes(), source.read_bytes())
        self.assertEqual(list(self.receipts.glob("backup-brine-*/*.jar"))[0].read_bytes(), previous)
        self.assertEqual((self.receipts / "brine.sha512").read_text(), updater.digest(source))

    def test_brine_upgrade_rolls_back_on_receipt_failure(self):
        old = self.jar(self.mods / "legacy-name.jar", updater.LEGACY_BRINE_MOD_ID, "0.1.7")
        previous = old.read_bytes()
        source = self.jar(self.root / "brine-26.1.2-fabric-0.1.8.jar", "brine", "0.1.8")
        with patch.object(updater, "write_receipt", side_effect=OSError("locked")), self.assertRaisesRegex(OSError, "locked"):
            updater.sync_brine("fabric", source, self.profile)
        self.assertEqual(list(self.mods.iterdir()), [old])
        self.assertEqual(old.read_bytes(), previous)

    def test_brine_upgrade_respects_disabled_legacy_and_rejects_duplicate_ids(self):
        legacy = self.jar(self.mods / "previous.jar.disabled", updater.LEGACY_BRINE_MOD_ID, "0.1.7")
        source = self.jar(self.root / "brine-26.1.2-fabric-0.1.8.jar", "brine", "0.1.8")
        with self.assertRaisesRegex(ValueError, "disabled"):
            updater.sync_brine("fabric", source, self.profile)
        self.assertEqual(list(self.mods.iterdir()), [legacy])
        legacy.rename(legacy.with_suffix(""))
        (self.mods / source.name).write_bytes(source.read_bytes())
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            updater.sync_brine("fabric", source, self.profile)
        self.assertEqual(set(self.mods.iterdir()), {legacy.with_suffix(""), self.mods / source.name})

    def test_update_installed_pack_renames_legacy_brine_by_manifest(self):
        old = self.jar(self.mods / "previous.jar", updater.LEGACY_BRINE_MOD_ID, "0.1.7")
        source = self.jar(self.root / "brine-26.1.2-fabric-0.1.8.jar", "brine", "0.1.8")
        def manifest(path):
            data = path.read_bytes()
            return {("mods", path.name): (hashlib.sha512(data).hexdigest(), data)}

        legacy_manifest = manifest(old)
        desired = manifest(source)
        changes = installed_changes(self.profile, legacy_manifest, desired, self.root, "fabric")
        self.assertEqual(changes, {old: None, self.mods / source.name: source.read_bytes()})
        updater.sync_brine("fabric", source, self.profile)
        self.assertEqual(installed_changes(self.profile, legacy_manifest, desired, self.root, "fabric"), {})

    def test_neoforge_export_uses_metadata_and_target(self):
        jar = self.jar(self.root / "frenchies-26.1-0.0.6.jar", "frenchies", "0.0.16", "neoforge")
        self.assertEqual(updater.pack_filename(jar, "26.3", "neoforge"), "frenchies-26.3-neoforge-0.0.16.jar")

    def test_main_sync_uses_each_targets_own_jar_and_receipt(self):
        profiles = ("26.1.2 Fabric", "26.1.2 NeoForge", "26.3 Fabric")
        for name in profiles[1:]:
            (self.root / name / "mods").mkdir(parents=True)
            (self.root / name / ".playtest-builds").mkdir()
        for mod in ("hammer", "florafauna", "frenchies", "block_and_brush", "wands"):
            with self.subTest(mod=mod), patch.object(updater, "profile_lock", return_value=nullcontext()):
                builds = []
                for name in profiles:
                    minecraft, loader = name.lower().split()
                    self.jar(self.root / name / "mods" / f"{mod}-old.jar", mod, loader=loader)
                    builds.append(self.jar(self.root / f"{mod}_{name}.jar", mod, "2", loader, minecraft))
                updater.sync_main_profiles(mod, self.root, *builds)
                for name, source in zip(profiles, builds):
                    profile = self.root / name
                    minecraft, loader = name.lower().split()
                    if name == "26.3 Fabric" and mod == "wands":
                        self.assertTrue((profile / "mods/wands-old.jar").exists())
                        self.assertFalse((profile / ".playtest-builds/wands.sha512").exists())
                        continue
                    expected = source.name if mod == "wands" else f"{mod}-{minecraft}-{loader}-2.jar"
                    self.assertEqual((profile / "mods" / expected).read_bytes(), source.read_bytes())
                    self.assertFalse((profile / "mods" / f"{mod}-old.jar").exists())
                    self.assertEqual((profile / ".playtest-builds" / f"{mod}.sha512").read_text(), updater.digest(source))

    def test_all_profiles_keep_their_own_runtime_artifacts(self):
        with patch.object(updater, "sync") as sync, patch.object(updater, "observe_build") as observe:
            updater.sync_main_profiles("hammer", self.root, "a.jar", "b.jar", "c.jar", neo_1211="d.jar")
            observe.assert_called_once_with(None, "d.jar", "hammer")
            self.assertEqual({args.args[2].name: args.args[1] for args in sync.call_args_list},
                             {"26.1.2 Fabric": "a.jar", "26.1.2 NeoForge": "b.jar", "26.3 Fabric": "c.jar"})

    def test_two_profile_sync_never_reuses_fabric_jar_for_263(self):
        with patch.object(updater, "sync") as sync:
            updater.sync_main_profiles("hammer", self.root, "fabric.jar", "neoforge.jar")
            self.assertEqual([args.args[2].name for args in sync.call_args_list], ["26.1.2 Fabric", "26.1.2 NeoForge"])

    def test_263_rejects_a_mislabelled_2612_build(self):
        profile = self.root / "26.3 Fabric"
        (profile / "mods").mkdir(parents=True)
        old = self.jar(profile / "mods/old.jar", minecraft="26.3")
        source = self.jar(self.root / "hammer-26.3-fabric-2.jar", version="2")
        with self.assertRaisesRegex(ValueError, "Expected a 26.3 Fabric build"):
            updater.replace_enrolled("fabric", source, profile, {"hammer"})
        self.assertEqual(list((profile / "mods").iterdir()), [old])

    def test_collision_preserves_both_files(self):
        source = self.jar(self.root / "incoming.jar")
        old = self.jar(self.mods / "old.jar")
        other = self.jar(self.mods / "hammer-26.1.2-fabric-1.jar", "another")
        with self.assertRaises(FileExistsError):
            updater.replace_enrolled("fabric", source, self.profile, {"hammer"})
        self.assertEqual(updater.mod_ids(other, "fabric"), {"another"})
        self.assertTrue(old.exists())

    def test_failed_install_restores_old_name(self):
        old = self.jar(self.mods / "old.jar")
        target = self.mods / "new.jar"
        with patch.object(updater.os, "replace", side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                updater.install(self.root / "incoming.jar", old, target)
        self.assertTrue(old.exists())
        self.assertFalse(target.exists())

    def test_refresh_matches_old_export_and_renamed_local_build_by_id(self):
        old = self.jar(self.root / "old.jar")
        current = self.jar(self.mods / "hammer-26.1.2-fabric-2.jar", version="2")
        new = self.jar(self.root / "hammer-26.1.2-fabric-3.jar", version="3")
        previous = {("mods", old.name): (updater.digest(old), old.read_bytes())}
        desired = {("mods", new.name): (updater.digest(new), new.read_bytes())}
        with self.assertRaises(ValueError):
            installed_changes(self.profile, previous, desired, self.root, "fabric")
        updater.write_receipt(self.receipts, "hammer", updater.digest(current))
        changes = installed_changes(self.profile, previous, desired, self.root, "fabric")
        self.assertIsNone(changes[current])
        self.assertEqual(changes[self.mods / new.name], new.read_bytes())
        self.assertIsNone(changes[self.receipts / "hammer.sha512"])
        current.rename(current.with_suffix(".jar.disabled"))
        with self.assertRaises(ValueError):
            installed_changes(self.profile, previous, desired, self.root, "fabric")

    @unittest.skipUnless(sys.platform == "win32", "Windows profile locking")
    def test_263_slow_earlier_request_cannot_displace_newer_queue_or_install(self):
        profile = self.root / "26.3 Fabric"
        (profile / "mods").mkdir(parents=True)
        old = self.jar(profile / "mods/old.jar", minecraft="26.3")
        slow = self.jar(self.root / "slow.jar", version="2", minecraft="26.3")
        fast = self.jar(self.root / "fast.jar", version="3", minecraft="26.3")
        error = PermissionError()
        error.winerror = 32
        with patch.object(updater, "install", side_effect=error), patch.object(updater.subprocess, "Popen") as worker:
            updater.sync("fabric", fast, profile, required_id="hammer", requested=30)
            updater.sync("fabric", slow, profile, required_id="hammer", requested=20)
            self.assertEqual(worker.call_count, 1)
        self.assertTrue(old.exists())
        updater.finish_pending(profile, "hammer", "fabric", old)
        updater.sync("fabric", slow, profile, required_id="hammer", requested=20)
        self.assertEqual([p.name for p in (profile / "mods").glob("*.jar")], ["hammer-26.3-fabric-3.jar"])
        self.assertEqual((profile / ".playtest-builds/hammer.sha512").read_text(), updater.digest(fast))

    @unittest.skipUnless(sys.platform == "win32", "Windows profile locking")
    def test_pending_install_never_overwrites_manual_change(self):
        old = self.jar(self.mods / "old.jar")
        source = self.jar(self.root / "build.jar", version="2")
        error = PermissionError()
        error.winerror = 32
        with patch.object(updater, "install", side_effect=error), patch.object(updater.subprocess, "Popen"):
            updater.sync("fabric", source, self.profile)
        self.jar(old, version="3")
        before = old.read_bytes()
        with self.assertRaisesRegex(ValueError, "destination changed"):
            updater.finish_pending(self.profile, "hammer", "fabric", old)
        self.assertEqual(before, old.read_bytes())

    @unittest.skipUnless(sys.platform == "win32", "Windows profile locking")
    def test_latest_queued_name_wins(self):
        old = self.jar(self.mods / "old.jar")
        error = PermissionError()
        error.winerror = 32
        with patch.object(updater, "install", side_effect=error), patch.object(updater.subprocess, "Popen"):
            for version in ("2", "3"):
                source = self.jar(self.root / "build.jar", version=version)
                updater.sync("fabric", source, self.profile, required_id="hammer")
        updater.finish_pending(self.profile, "hammer", "fabric", old)
        self.assertEqual(list(self.mods.glob("*.jar")), [self.mods / "hammer-26.1.2-fabric-3.jar"])
        self.assertEqual((self.receipts / "hammer.sha512").read_text(), updater.digest(source))
