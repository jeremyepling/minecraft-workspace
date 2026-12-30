import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from playtest import profile_activity as activity


class ProfileActivityTest(unittest.TestCase):
    def test_match_other_unknown_and_recycled_pid(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        profile = root / "profiles/Riverside"
        other = root / "profiles/Test"
        profile.mkdir(parents=True)
        other.mkdir()
        with sqlite3.connect(root / "app.db") as db:
            db.executescript("""
                CREATE TABLE instances(id INTEGER, path TEXT);
                CREATE TABLE processes(pid INTEGER, start_time INTEGER, instance_id INTEGER);
                INSERT INTO instances VALUES(1,'Test');
                INSERT INTO processes VALUES(11,1750000000000,1);
            """)
        db.close()
        running = dict(pid=11, started=1750000000, directory=None)
        self.assertFalse(activity.matches(profile, [running]))
        self.assertTrue(activity.matches(other, [running]))
        self.assertTrue(activity.matches(profile, [dict(running, started=1750001000)]))
        self.assertTrue(activity.matches(profile, [dict(running, pid=99)]))
        self.assertTrue(activity.matches(profile, [running, dict(running, directory=str(profile))]))
        self.assertFalse(activity.matches(profile, [dict(running, directory=str(other))]))
        self.assertFalse(activity.matches(profile, []))

    @unittest.skipUnless(os.name == "nt", "Windows client probe")
    def test_probe_filters_daemons_servers_and_credentials(self):
        fake = r"""function Get-CimInstance($Filter) {
            foreach ($line in @('org.gradle.launcher.daemon', '-jar server.jar nogui',
                'client --gameDir "C:\a b" --accessToken private', 'client --gameDir C:\other', 'unknown')) {
                [PSCustomObject]@{ProcessId=45; Name='javaw.exe'; CommandLine=$line; CreationDate=(Get-Date)}
            }
        }
        """
        with patch.object(activity, "_PROBE", fake + activity._PROBE):
            rows = activity.clients()
        self.assertEqual([r["directory"] for r in rows], [r"C:\a b", r"C:\other", None])
        self.assertNotIn("private", json.dumps(rows))
        with patch.object(activity, "clients", side_effect=subprocess.TimeoutExpired("probe", 1)):
            self.assertTrue(activity.busy(Path("Riverside")))
