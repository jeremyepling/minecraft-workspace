import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
import brine_release as release


class BrineReleaseTest(unittest.TestCase):
    def test_old_pack_and_new_client_use_separate_hosts_and_reject_unknown_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            base = root / "local/pack-deploy"
            profiles = {}
            for number, key in enumerate(("riverside", "other"), start=1):
                revision = str(number) * 40
                version = f"0.1.{number}"
                path = root / "pack-client/version.txt"
                path.parent.mkdir(exist_ok=True)
                path.write_text(version)
                name = f"brine-1.21.1-neoforge-{version}.jar"
                profiles[key] = str(root / key)
                jar = root / key / "mods" / name
                jar.parent.mkdir(parents=True)
                jar.write_bytes(version.encode())
                sha = hashlib.sha512(jar.read_bytes()).hexdigest()
                with patch.object(release.queue, "artifact_path", return_value=jar), \
                        patch.object(release.subprocess, "check_output", return_value=b"export {}"):
                    release.prepare(root, revision, dict(artifacts={"1.21.1-neoforge": dict(name=name, sha512=sha)}))
            config = base / revision / "profiles.json"
            config.write_text(json.dumps(profiles))
            def check():
                return subprocess.run(["node", str(TOOLS / "playtest/brine_listener.mjs"), str(config), "--check"],
                                      capture_output=True, text=True, timeout=15)
            result = check()
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("1"*40 + " riverside", result.stdout)
            self.assertIn("2"*40 + " other", result.stdout)
            jar.write_bytes(b"same version, different build")
            self.assertNotEqual(check().returncode, 0)
            jar.write_bytes(version.encode())
            (base / revision / "scripts/pack-voice.mjs").write_text("export const altered = true")
            self.assertNotEqual(check().returncode, 0)

    def test_latest_failed_or_incomplete_full_prevents_promotion(self):
        spec = dict(scope="Full", mod="brine", kind="parity", branch="main", revision="a"*40,
                    checkout="brine", targets=["one", "two"], dirty=None)
        passed = dict(spec=spec, state="PASS", artifacts=dict(one={}, two={}))
        for change in (dict(state="FAIL"), dict(artifacts=dict(one={})), dict(state="RUNNING")):
            with patch.object(release.wb, "database"), patch.object(release.wb, "parity_data"), patch.object(
                    release.queue, "parity_attempts", return_value=[dict(passed, **change), passed]):
                with self.assertRaises(ValueError):
                    release.full(spec)
