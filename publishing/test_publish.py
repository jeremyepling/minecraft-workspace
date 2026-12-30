import hashlib
import json
import runpy
import zipfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import publish


class PublishingTests(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name)
        self.source = self.root / "source"
        self.config_path = ".github/mod-publishing.json"
        (self.source / ".github").mkdir(parents=True)
        self.target = "26.1-fabric"
        self.version = "1.0.0-alpha.1"
        self.commit = "a" * 40
        self.project = "Test1234"
        self.version_id = "Version1"
        self.notes = "- Fixed a crash."
        (self.source / "CHANGELOG.md").write_text(
            f"# Changelog\n\n## [Unreleased]\n\n{self.notes}\n\n## [1.0.0]\n\nOld notes.\n", encoding="utf-8",
        )
        self.config = {
            "name": "Demo",
            "modId": "demo",
            "changelog": "CHANGELOG.md",
            "modrinth": {"stagingProject": self.project, "productionProject": "Prod1234"},
            "curseforge": {"project": 123},
            "dependencies": {
                self.target: {
                    "modrinth": [{"project_id": "P7dR8mSH", "dependency_type": "required"}],
                    "curseforge": [{"slug": "fabric-api", "type": "requiredDependency"}],
                }
            },
        }
        (self.source / self.config_path).write_text(json.dumps(self.config), encoding="utf-8")
        self.artifacts = self.root / "mod-artifacts"
        self.directory = self.artifacts / f"mod-{self.target}"
        self.directory.mkdir(parents=True)
        self.jar = self.directory / "demo.jar"
        self.jar.write_bytes(b"these are the exact built bytes")
        self.artifact = {
            "target": self.target, "mod_id": "demo", "minecraft": "26.1", "loader": "fabric",
            "game_versions": ["26.1", "26.1.1", "26.1.2"], "version": self.version,
            "commit": self.commit, "jar": self.jar.name, "sha256": hashlib.sha256(self.jar.read_bytes()).hexdigest(),
        }
        self.write_artifact()
        self.ci = {"mod_id": "demo", "targets": [{
            "id": self.target, "minecraft": "26.1", "loader": "fabric", "game_versions": self.artifact["game_versions"],
        }]}
        self.write_ci()

    def test_display_name_accepts_brush_brand(self):
        self.config["name"] = "Block & Brush"
        (self.source / self.config_path).write_text(json.dumps(self.config), encoding="utf-8")
        self.assertEqual(self.load()[0]["name"], "Block & Brush")

    def write_artifact(self):
        (self.directory / "metadata.json").write_text(json.dumps(self.artifact), encoding="utf-8")

    def write_ci(self):
        (self.source / ".github/mod-ci.json").write_text(json.dumps(self.ci), encoding="utf-8")

    def load(self):
        return publish.load_plan(self.source, self.artifacts, self.config_path, self.version, self.commit, True)

    def modrinth_response(self, artifact, status):
        return publish.modrinth_metadata(self.project, artifact, self.config, self.notes, True, status) | {
            "id": self.version_id,
            "files": [{"filename": self.jar.name, "hashes": {"sha512": hashlib.sha512(self.jar.read_bytes()).hexdigest()}}],
            "requested_status": None,
        }

    def test_ci_package_round_trip_for_both_loaders(self):
        package = runpy.run_path(str(Path(__file__).resolve().parents[1] / "ci/build.py"))["package"]
        dependencies = self.config["dependencies"][self.target]
        for loader in ("fabric", "neoforge"):
            with self.subTest(loader=loader):
                target = self.ci["targets"][0]
                target.update(loader=loader, id=f"26.1-{loader}", jar="demo-{version}.jar")
                self.write_ci()
                self.config["dependencies"] = {target["id"]: dependencies}
                (self.source / self.config_path).write_text(json.dumps(self.config), encoding="utf-8")
                jar = self.source / target["jar"].format(version=self.version)
                with zipfile.ZipFile(jar, "w") as archive:
                    if loader == "fabric":
                        archive.writestr("fabric.mod.json", json.dumps({"id": "demo", "version": self.version}))
                    else:
                        archive.writestr("META-INF/neoforge.mods.toml",
                                         f'[[mods]]\nmodId="demo"\nversion="{self.version}"\n')
                root = self.root / loader
                package(self.ci, target, self.source, self.version, root / f"mod-{target['id']}", self.commit)
                _, _, [item] = publish.load_plan(self.source, root, self.config_path, self.version, self.commit, True)
                self.assertEqual(item["path"].read_bytes(), jar.read_bytes())
                self.assertEqual(item["target"], target["id"])

    def test_payload_uses_artifact_and_changelog(self):
        config, notes, [artifact] = self.load()
        request = publish.modrinth_metadata(self.project, artifact, config, notes, True, "draft")
        self.assertEqual(request["game_versions"], ["26.1", "26.1.1", "26.1.2"])
        self.assertEqual(request["loaders"], ["fabric"])
        self.assertEqual(request["dependencies"], self.config["dependencies"][self.target]["modrinth"])
        self.assertEqual(request["changelog"], self.notes)
        self.assertEqual(request["version_type"], "alpha")
        self.assertEqual(artifact["path"].read_bytes(), self.jar.read_bytes())

    def test_uses_exact_version_changelog_for_production(self):
        path = self.source / "CHANGELOG.md"
        self.assertEqual(publish.changelog_section(path, "1.0.0", False), "Old notes.")
        self.assertIsNone(publish.changelog_section(path, self.version, False))

    def test_generated_changelog_excludes_current_and_prerelease_tags(self):
        with patch.object(
            publish, "git", side_effect=["v1.0.0\nv0.9.0-rc.1\nv0.8.0", "- Fixed a crash (1122334)"],
        ) as git:
            notes = publish.generated_changelog(self.source, "1.0.0")
        self.assertEqual(notes, "Changes since v0.8.0.\n\n- Fixed a crash (1122334)")
        self.assertEqual(git.call_args.args, (self.source, "log", "--format=- %s (%h)", "v0.8.0..HEAD", "--"))

    def test_generated_first_release_uses_head_history(self):
        with patch.object(publish, "git", side_effect=["v1.0.0", "- First commit (1122334)"]) as git:
            notes = publish.generated_changelog(self.source, "1.0.0")
        self.assertEqual(notes, "Changes in the initial release.\n\n- First commit (1122334)")
        self.assertEqual(git.call_args.args, (self.source, "log", "--format=- %s (%h)", "HEAD", "--"))


    def test_fails_for_mutated_artifact(self):
        self.jar.write_bytes(b"different bytes")
        with self.assertRaisesRegex(publish.ReleaseError, "SHA-256 mismatch"):
            self.load()

    def test_fails_when_one_matrix_target_is_missing(self):
        self.ci["targets"].append({"id": "26.3-neoforge", "minecraft": "26.3", "loader": "neoforge"})
        self.write_ci()
        with self.assertRaisesRegex(publish.ReleaseError, "every configured CI target"):
            self.load()

    def test_fails_for_mismatched_supported_patches(self):
        self.artifact["game_versions"].pop()
        self.write_artifact()
        with self.assertRaisesRegex(publish.ReleaseError, "Invalid supported Minecraft versions"):
            self.load()

    def test_refuses_project_with_public_or_pending_public_status_before_post(self):
        config, notes, [artifact] = self.load()
        for status, requested in [("approved", None), ("unlisted", "approved"), ("processing", "unlisted")]:
            with self.subTest(status=status, requested=requested), patch.object(
                publish, "request_json", return_value={"id": self.project, "status": status, "requested_status": requested},
            ), patch.object(publish, "upload") as upload:
                with self.assertRaisesRegex(publish.ReleaseError, "publicly listed"):
                    publish.publish_modrinth(self.project, artifact, config, notes, "test", True, "draft")
                upload.assert_not_called()

    def test_draft_on_unlisted_project_is_hidden_from_anonymous_requests(self):
        config, notes, [artifact] = self.load()
        project = {"id": self.project, "status": "unlisted", "requested_status": "unlisted"}
        response = self.modrinth_response(artifact, "draft")
        with patch.object(publish, "request_json", side_effect=[
            project, project, response, project, project, None, [],
        ]), patch.object(publish, "upload", return_value=response) as upload, patch.object(publish, "report"):
            publish.publish_modrinth(self.project, artifact, config, notes, "test", True, "draft")
        endpoint, field, metadata, jar = upload.call_args.args
        self.assertEqual((endpoint, field, jar), (f"{publish.MODRINTH}/version", "data", self.jar))
        self.assertEqual(metadata["status"], "draft")

    def test_unlisted_version_must_be_absent_from_anonymous_project_list(self):
        config, notes, [artifact] = self.load()
        project = {"id": self.project, "status": "unlisted"}
        response = self.modrinth_response(artifact, "unlisted")
        with patch.object(publish, "request_json", side_effect=[
            project, project, response, project, project, response, [response],
        ]), patch.object(publish, "upload", return_value=response), patch.object(publish, "report"):
            with self.assertRaisesRegex(publish.ReleaseError, "appeared in the anonymous project version list"):
                publish.publish_modrinth(self.project, artifact, config, notes, "test", True, "unlisted")

    def test_reported_version_visibility_must_match_before_another_upload(self):
        config, notes, [artifact] = self.load()
        project = {"id": self.project, "status": "private", "requested_status": "private"}
        with patch.object(publish, "request_json", side_effect=[project, None]), patch.object(
            publish, "upload", return_value=self.modrinth_response(artifact, "listed"),
        ), patch.object(publish, "report"):
            with self.assertRaisesRegex(publish.ReleaseError, "unexpected visibility"):
                publish.publish_modrinth(self.project, artifact, config, notes, "test", True, "draft")

    def test_multipart_upload_transmits_original_jar_bytes(self):
        jar = self.jar.read_bytes()
        with patch.object(publish, "request_json", return_value={"id": 123}) as request:
            result = publish.upload("https://example.test/upload", "metadata", {"gameVersions": [1, 2]}, self.jar, token="mock")
        self.assertEqual(result, {"id": 123})
        self.assertIn(b'Content-Disposition: form-data; name="metadata"', request.call_args.kwargs["body"])
        self.assertIn(b'Content-Disposition: form-data; name="file"; filename="demo.jar"', request.call_args.kwargs["body"])
        self.assertIn(b"\r\n\r\n" + jar + b"\r\n", request.call_args.kwargs["body"])


if __name__ == "__main__":
    unittest.main()
