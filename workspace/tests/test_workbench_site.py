from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import workbench_site as site


class SiteTests(unittest.TestCase):
    def test_deployment_health_is_independent_of_sync(self):
        data = dict(version=11, network=dict(nodes=[dict(mod="minecraft-workspace",expected="abc")]))
        self.assertEqual(site.health(data,dict(version=11,build="def"))["deployment"], "different")
        self.assertEqual(site.health(data,dict(version=11))["deployment"], "unknown")
        self.assertEqual(site.health(data,dict(version=10,build="abc"))["state"], "behind")
        self.assertEqual(site.health(data,dict(version=12,build="abc"))["deployment"], "matched")

    def test_map_never_ships_checkout_paths_or_reuses_different_revisions(self):
        import workbench_network as graph
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            (root/"ecosystem.json").write_text(json.dumps(dict(projects=[dict(key="hammer",branch="main",
                checkout="hammer/main",repository="jeremyepling/hammer", kind="mod")])))
            item = dict(spec=dict(revision="b"*40,scope="Full",checkout="private"),mod="hammer",kind="parity",
                        log="private",reason="private",state="PASS")
            data=dict(revisions={"hammer":"a"*40},queue=[item])
            self.assertNotIn("check",graph.network(data,root/"data")["nodes"][0])
            item.update(state="RUNNING", started="2026-12-30T11:00:00+00:00")
            network=graph.network(data,root/"data")
            self.assertEqual(network["nodes"][0]["active"][0]["state"],"RUNNING")
            self.assertNotIn("private",str(network))
            item.update(state="CANCELLED", completed="2026-12-30T11:00:01+00:00")
            final = graph.network(data, root/"data")
            self.assertGreater(final["observedVersion"], network["observedVersion"])
            self.assertFalse(final["nodes"][0]["active"])
            self.assertNotIn("check", final["nodes"][0])

    def test_riverside_promotion_projects_only_versions_and_allowlisted_diagnosis(self):
        import workbench_network as graph
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            launcher = root / "ModrinthApp"
            preview = launcher / "profiles/1.21.1 NeoForge/mods"
            riverside = launcher / "profiles/Old private release name/mods"
            preview.mkdir(parents=True)
            riverside.mkdir(parents=True)
            with closing(sqlite3.connect(launcher / "app.db")) as con, con:
                con.executescript("""
                    CREATE TABLE instances (name,path,install_stage,applied_content_set_id);
                    CREATE TABLE instance_content_sets (id,game_version,loader);
                    INSERT INTO instances VALUES ('Riverside Industrial Company','Old private release name','installed',1);
                    INSERT INTO instance_content_sets VALUES (1,'1.21.1','neoforge');
                """)

            def jar(folder, name, mod, version):
                with ZipFile(folder / name, "w") as release:
                    release.writestr("META-INF/neoforge.mods.toml",
                                     f'[[mods]]\nmodId="{mod}"\nversion="{version}"')

            jar(preview, "legacy-hammer.jar", "hammer", "1.2.4")
            jar(preview, "hammer-1.2.99.jar.disabled", "hammer", "1.2.99")
            jar(riverside, "hammer-misleading-filename.jar", "hammer", "1.2.3")
            jar(riverside, "copy-one.jar", "frenchies", "1.2.1")
            jar(riverside, "copy-two.jar", "frenchies", "1.2.2")
            registry = [dict(key=key, modId=mod, branch="main", kind="mod", checkout="private checkout",
                             repository="jeremyepling/" + key)
                        for key, mod in (("hammer", "hammer"), ("frenchies", "frenchies"),
                                         ("builders-workshop", "block_and_brush"), ("florafauna", "florafauna"))]
            (root / "ecosystem.json").write_text(json.dumps(dict(projects=registry)))
            status = root / "Riverside/gameplay-updates/promotions.json"
            status.parent.mkdir(parents=True)
            status.write_text(json.dumps(dict(hammer=dict(version="1.2.5", revision="a" * 40, state="blocked",
                error=r"C:\Users\secret\raw.log", diagnosis="candidate-only", retryAfter=1820000000.5,
                failure="create-submarine-disconnect"),
                frenchies=dict(state="blocked", diagnosis="token=secret", failure="secret"),
                block_and_brush=dict(state="verifying", version="0.1.5", revision="b" * 40))))
            with patch.dict(os.environ, MODRINTH_HOME=str(launcher), PLAYTEST_PROFILES_DIR=str(preview.parent.parent),
                            LOCALAPPDATA=str(root)), patch.object(graph, "development", return_value={}):
                snapshot = graph.network(dict(revisions={}), root / ".workbench")
                hammer, frenchies, brush, florafauna = [node["promotion"] for node in snapshot["nodes"]]
                self.assertEqual(hammer, dict(development=dict(version="1.2.5", revision="a" * 40),
                    preview="1.2.4", riverside="1.2.3", state="blocked", retryAfter=1820000000,
                    diagnosis="The candidate failed and the installed pack passed. Create Deep Seas failed during disconnect."))
                self.assertIsNone(frenchies["riverside"])
                self.assertEqual(frenchies["diagnosis"], "Promotion is blocked. Review the local watcher report.")
                self.assertEqual(brush["development"]["version"], "0.1.5")
                self.assertEqual(florafauna["state"], "unknown")
                self.assertNotIn("secret", str(snapshot))
                self.assertNotIn("private", str(snapshot))
                self.assertGreaterEqual(snapshot["observedVersion"], status.stat().st_mtime_ns // 1000)
                status.unlink()
                (riverside.parent / "install-journal.json").touch()
                snapshot = graph.network(dict(revisions={}), root / ".workbench")
                self.assertEqual(snapshot["nodes"][0]["promotion"]["state"], "unknown")
                self.assertIsNone(snapshot["nodes"][0]["promotion"]["riverside"])

    def test_development_fallback_reads_the_tracked_remote_revision(self):
        import workbench_network as graph
        revision = "f" * 40
        with patch.object(graph.subprocess, "check_output", side_effect=[revision.encode(), b"mod_version=0.0.11\r\n"]) as git:
            self.assertEqual(graph.development(Path("."), "main"), dict(version="0.0.11", revision=revision))
        self.assertEqual(git.call_args_list[0].args[0][-1], "refs/remotes/origin/main")
        self.assertEqual(git.call_args_list[1].args[0][-1], revision + ":gradle.properties")

    def test_private_fields_stay_on_pc(self):
        item = dict(mod="hammer", branch="feature/test", title="Test", thread="chat",
                    checkout=r"C:\code\test", note=r"File C:\Users\me\log",
                    tasks=["Verify", "token=private"], logs=["private"], extra="private")
        release = dict(mod="hammer", actions=["private"], gates={
            "builds": dict(status="PASS", evidence="private", reason="Matches")})
        data = site.project(dict(asOf="time", version=1, features=[item], branches=[item],
                                 decisions=[item], releases=[release], reports=["private"]))
        self.assertNotIn("private", str(data))
        self.assertNotIn("Users", str(data))
        self.assertNotIn("checkout", str(data))
        self.assertEqual(data["features"][0]["thread"], "chat")
        self.assertEqual(data["releases"][0]["gates"]["builds"]["status"], "PASS")

    def test_no_external_or_redirected_upload(self):
        site.validate_origin("https://example.preview.chatgpt.site")
        for origin in ("https://chatgpt.site.example.org", "http://site.chatgpt.site",
                       "https://user@foo.chatgpt.site", "https://foo.chatgpt.site/path"):
            with self.assertRaises(ValueError):
                site.validate_origin(origin)
        self.assertIsNone(site.NoRedirect().redirect_request())

    def test_sync_checks_readback(self):
        with patch.object(site, "credential", return_value=("https://mine.chatgpt.site", "fake")), \
             patch.object(site.request, "build_opener") as client, \
             patch.object(site.json, "load", side_effect=[{"version": 10}, {"version": 3}]):
            with self.assertRaises(ValueError):
                site.upload({"version": 10})
            requests = [c.args[0] for c in client.return_value.open.call_args_list]
            self.assertEqual([r.selector for r in requests], ["/sync", "/version"])
            self.assertEqual([r.get_method() for r in requests], ["POST", "GET"])
