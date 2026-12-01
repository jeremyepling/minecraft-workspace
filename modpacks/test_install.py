import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import install


class PackDefinitionsTest(unittest.TestCase):
    def test_matrix_profiles_have_matching_client_and_server_dependencies(self):
        targets = {
            "26.1-fabric": ("0.19.5", "fabric-api-0.145.1+26.1.jar"),
            "26.3-fabric": ("0.19.5", "fabric-api-0.165.2+26.3.jar"),
            "26.1-neoforge": ("26.1.0.19-beta", None),
            "26.3-neoforge": ("26.3.0.101", None),
        }
        mods = ["florafauna", "frenchies", "hammer"]
        for target, (loader_version, fabric_api) in targets.items():
            with self.subTest(target=target):
                definition = install.read_json(install.HERE / f"{target}.json")
                self.assertEqual(definition["target"], target)
                self.assertEqual(f"{definition['minecraft']}-{definition['loader']}", target)
                self.assertEqual(definition["loaderVersion"], loader_version)
                self.assertEqual(set(definition["artifacts"]), set(mods))
                required = ["fabric_api"] if fabric_api else []
                if fabric_api:
                    pin = definition["pins"]["fabric_api"]
                    self.assertEqual(pin["filename"], fabric_api)
                    self.assertRegex(pin["sha256"], r"^[a-f0-9]{64}$")
                for mod in mods:
                    self.assertEqual(definition["profiles"][f"baseline-{mod}"]["client"], [mod, *required])
                for side in ("client", "server"):
                    self.assertEqual(definition["profiles"]["multiplayer"][side], [*mods, *required])


class PackTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.instance = self.root / "instance"
        self.instance.mkdir()
        self.pack = install.read_json(install.HERE / "26.3-neoforge.json")

    def artifact(self, folder, version):
        directory = self.root / folder
        directory.mkdir()
        jar = directory / "hammer.jar"
        with ZipFile(jar, "w") as archive:
            archive.writestr("META-INF/neoforge.mods.toml", f'[[mods]]\nmodId="hammer"\nversion="{version}"\n')
        metadata = {key: self.pack[key] for key in ("target", "minecraft", "loader")}
        metadata.update(mod_id="hammer", version=version, jar=jar.name,
                        sha256=install.sha256(jar), commit="a" * 40)
        (directory / "metadata.json").write_text(json.dumps(metadata), encoding="utf-8")
        return install.artifact(directory, "hammer", self.pack)

    def install(self, jar, metadata):
        install.install(self.instance, "baseline-hammer", "client", self.pack["target"], {
            "hammer-development.jar": {**metadata, "path": jar}
        })

    def test_update_replaces_only_managed_jar(self):
        before, metadata = self.artifact("before", "1.0.0")
        after, newer = self.artifact("after", "1.0.1")
        self.install(before, metadata)
        save = self.instance / "options.txt"
        save.write_text("test setting")
        self.install(after, newer)
        self.assertEqual(list((self.instance / "mods").iterdir()), [self.instance / "mods/hammer-development.jar"])
        self.assertEqual(install.sha256(self.instance / "mods/hammer-development.jar"), newer["sha256"])
        self.assertEqual(save.read_text(), "test setting")

    def test_refuses_modified_jar_and_leaves_state(self):
        before, metadata = self.artifact("before", "1.0.0")
        after, newer = self.artifact("after", "1.0.1")
        self.install(before, metadata)
        installed = self.instance / "mods" / "hammer-development.jar"
        original_state = (self.instance / install.STATE).read_bytes()
        installed.write_bytes(b"other jar")
        with self.assertRaisesRegex(ValueError, "Managed jar was modified"):
            self.install(after, newer)
        self.assertEqual(installed.read_bytes(), b"other jar")
        self.assertEqual((self.instance / install.STATE).read_bytes(), original_state)

    def test_rejects_duplicate_existing_mod(self):
        jar, metadata = self.artifact("before", "1.0.0")
        existing = self.instance / "mods/renamed.jar"
        existing.parent.mkdir()
        existing.write_bytes(jar.read_bytes())
        with self.assertRaisesRegex(ValueError, "duplicate unmanaged mod"):
            self.install(jar, metadata)

    def test_source_verification_rejects_forks_and_other_workflows(self):
        run = {"conclusion": "success", "event": "push", "head_branch": "test/dev",
               "path": ".github/workflows/build.yml", "head_repository": {"full_name": "jeremyepling/hammer"},
               "html_url": "https://github.com/jeremyepling/hammer/actions/runs/1"}
        variants = [
            {"event": "pull_request"},
            {"head_repository": {"full_name": "fork/hammer"}},
            {"path": ".github/workflows/release.yml"},
            {"head_branch": "test/alternate"},
        ]
        for values in variants:
            with self.subTest(values=values), patch.object(install, "gh_json", return_value={**run, **values}):
                with patch.object(install.subprocess, "run") as download:
                    with self.assertRaisesRegex(ValueError, "outside the designated"):
                        install.fetch("jeremyepling/hammer", "test/dev", "build.yml", "1",
                                      self.pack["target"], self.root)
                    download.assert_not_called()

    def test_latest_run_requests_successful_push_artifact(self):
        run = {"conclusion": "success", "event": "push", "head_branch": "test/dev",
               "path": ".github/workflows/build.yml", "head_repository": {"full_name": "jeremyepling/hammer"},
               "html_url": "https://github.com/jeremyepling/hammer/actions/runs/1"}
        with patch.object(install, "gh_json", side_effect=[[{"databaseId": 1}], run]) as gh:
            with patch.object(install.subprocess, "run") as download:
                install.fetch("jeremyepling/hammer", "test/dev", "build.yml", None, self.pack["target"], self.root)
        self.assertIn("--event", gh.call_args_list[0].args)
        self.assertIn("push", gh.call_args_list[0].args)
        self.assertEqual(gh.call_args_list[1].args, ("api", "repos/jeremyepling/hammer/actions/runs/1"))
        self.assertIn("mod-26.3-neoforge", download.call_args.args[0])


if __name__ == "__main__":
    unittest.main()
