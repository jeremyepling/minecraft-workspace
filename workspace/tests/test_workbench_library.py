import gzip
import http.client
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import workbench_library as lib


class LibraryTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        home = Path(temp.name).resolve()
        (home / "modpack-memory.json").write_text('{"profiles":[],"nativeGiBPerJvm":4}')
        self.lib = lib.Library(home / "Minecraft", home / "Roaming", home / "Local", home)
        self.profile = self.lib.root / "Modrinth/profiles/26.3 Fabric"
        self.world = self.profile / "saves/Test"
        self.world.mkdir(parents=True)
        self.level = self.world / "level.dat"
        self.level.write_bytes(gzip.compress(
            b"\x0a\0\0\x0a\0\x04Data\x08\0\x09LevelName\0\x05Build\x00\x00"))
        (self.world / "session.lock").write_bytes(b"abc")
        self.key = lib.identity(self.world)

    def act(self, op, **kw):
        return self.lib.action(dict(op=op, id=self.key, **kw))

    def row(self, key=None):
        return next(r for r in self.lib.scan()["rows"] if r["id"] == (key or self.key))

    def test_roles_do_not_move_files(self):
        self.assertEqual(self.row()["title"], "Build")
        self.assertEqual(self.row()["role"], "Test")
        self.act("label", role="Play")
        self.assertEqual(self.row()["role"], "Play")
        self.assertTrue(self.level.exists())
        self.act("label", role="Auto")
        self.assertEqual(self.row()["role"], "Test")

    def test_copies_are_independent(self):
        before = self.level.read_bytes()
        for op, role in [("test", "Test"), ("backup", "Archive")]:
            key = self.act(op)["created"]
            row = self.row(key)
            self.assertEqual(row["role"], role)
            path = Path(row["path"])
            self.assertFalse((path / "session.lock").exists())
            self.assertFalse(self.act("compare", other=key)["differences"])
            (path / "level.dat").write_bytes(b"changed")
            self.assertEqual(self.act("compare", other=key)["differences"], ["level.dat"])
            self.assertEqual(self.level.read_bytes(), before)
        self.assertEqual((self.world / "session.lock").read_bytes(), b"abc")

    def test_corrupt_copy_never_published(self):
        with patch.object(lib.shutil, "copy2", side_effect=lambda a, b: b.write_bytes(b"bad")):
            with self.assertRaises(ValueError):
                self.act("backup")
        self.assertFalse(list((self.lib.store / "Backups").iterdir()))

    def test_unknown_paths_and_roles(self):
        with self.assertRaises(KeyError):
            self.lib.action(dict(op="folder", id=str(self.world)))
        with self.assertRaises(ValueError):
            self.act("label", role="../../other")
        with self.assertRaises(ValueError):
            self.act("delete")

    def test_bedrock_and_archives(self):
        path = self.lib.roaming / "Minecraft Bedrock/Users/u/games/com.mojang/minecraftWorlds/w"
        path.mkdir(parents=True)
        (path / "level.dat").write_bytes(b"\0"*8 + b"\x0a\0\0\x08\x09\0LevelName\x04\0Town\0")
        self.assertEqual(self.row(lib.identity(path))["title"], "Town")
        folder = self.profile / "backups"
        folder.mkdir()
        with zipfile.ZipFile(folder / "example.zip", "w") as z:
            z.write(self.level, "Test/level.dat")
        self.assertEqual(self.row(lib.identity(folder / "example.zip"))["role"], "Archive")

    def test_guide_only_for_expected_project(self):
        root = self.lib.root / "CurseForge/minecraft/Instances/MyPack"
        folder = root / "saves/Scout"
        folder.mkdir(parents=True)
        (folder / "level.dat").write_bytes(self.level.read_bytes())
        self.assertFalse(self.row(lib.identity(root))["guide"])
        self.lib.prefs.parent.mkdir()
        (self.lib.prefs.parent / "library-settings.json").write_text('{"guides":{"1234":"https://example.org/"}}')
        (root / "minecraftinstance.json").write_text('{"installedModpack":{"addonID":1234}}')
        for path in (root, folder):
            self.assertEqual(self.row(lib.identity(path))["guide"], "https://example.org/")

    def test_recycle_requires_current_single_use_confirmation(self):
        with patch.object(lib.actions, "recycle") as recycle:
            with self.assertRaises(ValueError):
                self.act("recycle")
            review = self.act("review")
            (self.world / "region.dat").write_bytes(b"new progress")
            with self.assertRaises(ValueError):
                self.act("recycle", confirm=review["review"])
            review = self.act("review")
            other = self.act("backup")["created"]
            with self.assertRaises(ValueError):
                self.lib.action(dict(op="recycle", id=other, confirm=review["review"]))
            with self.assertRaises(ValueError):
                self.lib.action(dict(op="review", id=lib.identity(self.profile)))
            recycle.assert_not_called()
            token = self.act("review")["review"]
            self.act("recycle", confirm=token)
            recycle.assert_called_once_with(self.world)
            with self.assertRaises(ValueError):
                self.act("recycle", confirm=token)

    def test_block_nested_and_development_deletion(self):
        nested = self.world / "old"
        nested.mkdir()
        (nested / "level.dat").write_bytes(self.level.read_bytes())
        with self.assertRaises(ValueError):
            self.act("review")
        self.lib.dev[nested] = "evidence"
        with self.assertRaises(ValueError):
            self.lib.action(dict(op="review", id=lib.identity(nested)))

    def test_quick_launch_copy_and_downgrade_guard(self):
        target = self.lib.root / "Modrinth/profiles/Workbench Test 26.4"
        target.mkdir()
        key = lib.identity(target)
        db = {self.profile.name.casefold(): ("26.3 Fabric", "26.3", "fabric", "1", "local:old"),
              target.name.casefold(): (target.name, "26.4", "vanilla", None, "local:new")}
        original = self.level.read_bytes()
        with (patch.object(lib, "modrinth", return_value=db),
              patch.object(lib, "metadata", return_value=dict(title="Build", saved="26.3")),
              patch.object(lib.actions, "quick_play") as play):
            self.act("open")
            play.assert_called_once_with(self.lib.local, "local:old", self.world.name)
            with self.assertRaises(ValueError):
                self.act("playcopy", target=key, version="26.1.2")
            result = self.act("playcopy", target=key, version="26.4")
            created = Path(self.row(result["created"])["path"])
            self.assertEqual(created.parent, target / "saves")
            play.assert_called_with(self.lib.local, "local:new", created.name)
            self.assertEqual((created / "level.dat").read_bytes(), original)
            self.assertEqual(self.level.read_bytes(), original)
            self.assertEqual(self.row(result["created"])["role"], "Test")
            with patch.object(lib, "metadata", return_value=dict(title="Build", saved="26.4.1")):
                with self.assertRaises(ValueError):
                    self.act("playcopy", target=key, version="26.4")
                with self.assertRaises(ValueError):
                    self.act("open")

    def test_quick_play_url_is_one_argument(self):
        app = self.lib.local / "Modrinth App/Modrinth App.exe"
        app.parent.mkdir(parents=True)
        app.touch()
        with patch.object(lib.actions.subprocess, "Popen") as spawn:
            lib.actions.quick_play(self.lib.local, "local:test", "Map + & stuff")
            self.assertEqual(spawn.call_args.args[0], [
                str(app), "modrinth://launch/instance/local:test?singleplayer_world=Map+%2B+%26+stuff"])
            with self.assertRaises(ValueError):
                lib.actions.quick_play(self.lib.local, "local:test", "../Map")

    def test_vanilla_import_is_a_local_pack_with_a_copy(self):
        java = self.lib.roaming / ".minecraft/versions/26.4"
        java.mkdir(parents=True)
        (java / "26.4.json").write_text("{}")
        with (patch.object(lib, "metadata", return_value=dict(title="Build", saved="26.3")),
              patch.object(lib.subprocess, "Popen") as open_app):
            with self.assertRaises(ValueError):
                self.act("import", version="../../oops")
            result = self.act("import", version="26.4")
            item = self.row(result["archive"])
            self.assertEqual(item["count"], 1)
            self.assertEqual(open_app.call_args.args[0][1], item["path"])
            with zipfile.ZipFile(item["path"]) as archive:
                manifest = json.loads(archive.read("modrinth.index.json"))
                self.assertEqual(manifest["dependencies"], {"minecraft": "26.4"})
                self.assertEqual(archive.read("overrides/saves/WB-Build/level.dat"), self.level.read_bytes())
                self.assertEqual(len(archive.namelist()), 2)
            self.assertFalse(any(r["source"] == "Java" for r in self.lib.scan()["rows"]))

    def test_loopback_requests(self):
        with lib.server(self.lib, 0) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                def send(headers):
                    conn = http.client.HTTPConnection(server.host, timeout=4)
                    conn.request("POST", "/api", '{"op":"scan"}', headers)
                    response = conn.getresponse()
                    result = response.status, response.read()
                    conn.close()
                    return result
                good = {"Origin": "http://" + server.host, "X-Workbench": server.token}
                self.assertEqual(send({})[0], 403)
                self.assertEqual(send(dict(good, Host="example.org"))[0], 403)
                self.assertEqual(send(dict(good, Origin="https://example.org"))[0], 403)
                self.assertTrue(json.loads(send(good)[1])["rows"])
            finally:
                server.shutdown()
                thread.join()
