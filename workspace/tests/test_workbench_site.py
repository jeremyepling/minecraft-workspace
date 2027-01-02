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

    def test_map_uses_live_receipts_and_keeps_their_scopes_distinct(self):
        import workbench as wb
        import workbench_network as graph
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            home = root / ".workbench"
            sha, older = "a" * 40, "b" * 40
            targets = ["1.21.1-neoforge", "1.21.1-fabric"]
            registry = [dict(key=mod, branch="main", checkout="private path", repository="jeremyepling/" + mod,
                             kind=kind) for mod, kind in (("hammer", "mod"), ("minecraft-toolkit", "library"))]
            (root / "ecosystem.json").write_text(json.dumps(dict(projects=registry)))
            data = dict(revisions={"hammer": sha, "minecraft-toolkit": sha}, features=[
                dict(mod="minecraft-toolkit", stage="done", landed=sha, note="secret note details")])
            stale = dict(mod="minecraft-toolkit", kind="project", state="PASS", projectChecks=["library-build"],
                         spec=dict(revision=older, targets=["library-build"], scope="Full"))

            def when(second):
                return f"2027-01-01T06:00:{second:02}+00:00"

            def run(con, key, second, outcome, *, scope="Full", queue_id=None, revision=sha, dirty=False, changed=False):
                planned = targets if scope == "Full" else targets[:1]
                wb.append(con, "parity", when(second), dict(mod="hammer", scope=scope, targets=planned,
                    revision=revision, dirty=dirty, queueId=queue_id, checkout="private path"), key)
                if outcome:
                    wb.append(con, "finish", when(second+1), dict(outcome=outcome, changed=changed,
                        counts=dict.fromkeys(planned, 110) if outcome == "PASS" else {}), "end-" + key)

            def snapshot():
                return graph.network(data, home)

            with patch.object(wb, "DATA", home), patch.object(wb, "DB", home / "history.sqlite3"):
                with wb.database() as con:
                    con.execute("INSERT INTO queue VALUES (?,?,?)", ("old", "PASS", json.dumps(stale)))
                    run(con, "failed", 1, "FAIL")
                    run(con, "passed", 3, "PASS")
                    run(con, "wrong-revision", 5, "FAIL", revision=older)
                    run(con, "dirty", 7, "FAIL", dirty=True)
                    run(con, "focused", 9, "PASS", scope="Iterate")
                first = snapshot()
                hammer, toolkit = first["nodes"]
                self.assertEqual((hammer["check"]["state"], hammer["check"]["source"], hammer["check"]["count"]),
                                 ("PASS", "Direct", 2))
                self.assertEqual(hammer["focused"]["target"], targets[0])
                self.assertTrue(hammer["focused"]["latest"])
                self.assertTrue(toolkit["featureNote"])
                self.assertNotIn("check", toolkit)
                self.assertNotIn("secret", str(first))
                self.assertNotIn("private path", str(first))
                with wb.database() as con:
                    run(con, "new-failure", 11, "FAIL")
                    run(con, "unclosed", 13, None)
                failed = snapshot()
                self.assertGreater(failed["observedVersion"], first["observedVersion"])
                hammer = failed["nodes"][0]
                self.assertEqual(hammer["check"]["state"], "FAIL")
                self.assertFalse(hammer["focused"]["latest"])
                self.assertEqual(hammer["active"][0]["state"], "OPEN")

                queued = dict(mod="hammer", kind="parity", started=when(15), completed=when(17),
                              spec=dict(revision=sha, targets=targets, scope="Full"))
                with wb.database() as con:
                    con.execute("INSERT INTO queue VALUES (?,?,?)", ("retry", "PASS", json.dumps(queued)))
                self.assertEqual(snapshot()["nodes"][0]["check"]["state"], "INCOMPLETE")
                with wb.database() as con:
                    run(con, "retry-receipt", 15, "PASS", queue_id="retry")
                check = snapshot()["nodes"][0]["check"]
                self.assertEqual((check["state"], check["source"]), ("PASS", "Queue"))
                with wb.database() as con:
                    con.execute("UPDATE queue SET state='FAIL' WHERE id='retry'")
                self.assertEqual(snapshot()["nodes"][0]["check"]["state"], "FAIL")
                with wb.database() as con:
                    run(con, "changed", 19, "PASS", changed=True)
                self.assertEqual(snapshot()["nodes"][0]["check"]["state"], "SUPERSEDED")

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
                self.assertEqual(hammer.pop("comparison"), dict(state="unknown", main={}))
                self.assertEqual(hammer.pop("riversideComparison"), dict(state="unknown", main={}))
                self.assertEqual(frenchies["riversideComparison"]["state"], "duplicate")
                self.assertEqual(brush["riversideComparison"]["state"], "missing")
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

    def test_suggestions_share_only_the_status(self):
        items = [dict(mod="hammer", branch=name, stage="planned") for name in ("first", "second", "third")]
        snapshot = site.project(dict(asOf="time", version=1, features=items, branches=[], releases=[],
            decisions=[], coordinator=dict(ready=[dict(items[0], reason="private")], waiting=[items[1]])))
        self.assertEqual(snapshot["features"], [dict(items[0], suggested=True), dict(items[1], waiting=True), items[2]])
        self.assertNotIn("coordinator", snapshot)
        self.assertNotIn("private", str(snapshot))

    def test_private_fields_stay_on_pc(self):
        item = dict(mod="hammer", branch="feature/test", title="Test", thread="chat", monitoring=True, lane="parked",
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
        self.assertIs(data["features"][0]["monitoring"], True)
        self.assertIs(data["features"][0]["parked"], True)
        self.assertNotIn("lane", data["features"][0])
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
