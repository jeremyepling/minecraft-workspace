import sys
from pathlib import Path
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import workbench_site as site


class SiteTests(unittest.TestCase):
    def test_deployment_health_is_independent_of_sync(self):
        data = dict(version=11, network=dict(nodes=[dict(mod="workbench-private-site",expected="abc")]))
        self.assertEqual(site.health(data,dict(version=11,build="def"))["deployment"], "different")
        self.assertEqual(site.health(data,dict(version=11))["deployment"], "unknown")
        self.assertEqual(site.health(data,dict(version=10,build="abc"))["state"], "behind")
        self.assertEqual(site.health(data,dict(version=12,build="abc"))["deployment"], "matched")

    def test_map_never_ships_checkout_paths_or_reuses_different_revisions(self):
        import tempfile, json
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
