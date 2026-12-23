import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import workbench as wb
import workbench_analysis as analysis
import workbench_evidence as ev
import workbench_regression as regression


class EvidenceTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        data = self.root / ".workbench"
        self.enterContext(patch.multiple(wb, HOME=self.root, DATA=data, DB=data / "history.sqlite3"))
        self.recipe = dict(minecraft="1.21.1", loader="neoforge", loaderVersion="21.1.243",
                           createSha512="abc", mods=sorted(ev.PROVIDERS | {"frenchies"}),
                           installedJars=[k+"-1.jar" for k in ev.PROVIDERS])
        world = self.root / "server/world"
        world.mkdir(parents=True)
        (world / "level.dat").write_bytes(b"old")
        (world / "world-recipe.json").write_text(json.dumps(self.recipe))
        for name, value in {"team-1.nbt":"A", "team-2.nbt":"B", "phase":"2", "endurance-ticks":"1200",
                            "create-sha512":"abc", "issued":"7",
                            "phase-1.result":"PASS saved batch 7 in flight after 1220 ticks, first paused, second active, reunions=2",
                            "phase-2.result":"PASS 1250 ticks, 13 deliveries per route, four original dogs and both packs, reunions=2"}.items():
            (self.root / name).write_text(value)
        mods = dict(minecraft="1.21.1", neoforge="21.1.243", frenchies="0.0.30", **dict.fromkeys(ev.PROVIDERS,"1"))
        for phase in ("phase-1", "phase-2"):
            (self.root / (phase + ".log")).write_text("".join(f"Field Day loaded {k} {v}\n" for k,v in mods.items())
                                                       + "BUILD SUCCESSFUL\n")
            (self.root / (phase + ".csv")).write_text(",".join(ev.FIELDS) + "\n" + "".join(
                f"{i*100},1,2,3,0,5,{i},12,15\n" for i in range(1,13)))

    def test_requires_both_phases_matching_players_runtime_and_samples(self):
        read = lambda: ev.verify_restart(self.root, self.recipe, "0.0.30", 1200)
        self.assertEqual(read()["phases"][1]["perRoute"], 13)
        for name, replace in [("phase-2.log", ("create 1", "create 2")), ("phase-1.result", ("PASS","SKIP")),
                              ("team-2.nbt", ("B","A")), ("issued", ("7","15")),
                              ("phase-2.csv", ("1200,", "1300,")), ("phase-1.csv", (",12,15", ",nan,15"))]:
            file = self.root / name
            content = file.read_text()
            file.write_text(content.replace(*replace))
            with self.subTest(name=name), self.assertRaises(ValueError):
                read()
            file.write_text(content)
        (self.root / "phase-2.result").unlink()
        with self.assertRaises(FileNotFoundError):
            read()

    def test_failed_restore_is_triaged_even_if_gradle_passed(self):
        read = lambda: ev.verify_restart(self.root, self.recipe, "0.0.30", 1200)
        reason = "java.lang.AssertionError: Unexpected owned dog count 3 at tick 14"
        (self.root / "phase-2.result").write_text("FAIL Field Day " + reason)
        (self.root / "phase-2.csv").write_text(",".join(ev.FIELDS))
        with self.assertRaises(ValueError):
            read()
        with (self.root / "phase-2.log").open("a") as log:
            log.write(reason + "\n")
        data = read()
        self.assertEqual(data["outcome"], "FAIL")
        self.assertEqual(len(data["phases"]), 1)
        row = ev.record("restart", dict(data, mod="frenchies", target=ev.TARGET, revision="abc", run="A"))
        observed = analysis.triage("frenchies")["items"][0]
        self.assertEqual(observed["case"], "Unexpected owned dog count 3 at tick 14")
        with self.assertRaisesRegex(ValueError, "passing restarts"):
            ev.timing(row["id"], row["id"])
        for suffix in ("log", "result"):
            p = self.root / ("phase-2." + suffix)
            p.write_text(p.read_text().replace("Unexpected owned dog count 3 at tick 14", "private text"))
        self.assertNotIn("private text", json.dumps(read()))

    def test_timing_excludes_warmup_and_rejects_different_workloads(self):
        data = ev.verify_restart(self.root, self.recipe, "0.0.30", 1200)
        data.update(dict(mod="frenchies", target=ev.TARGET, scenario="field-day", archiveSha512="abc",
                         ticks=1200, host="local", revision="a"))
        a = ev.record("restart", dict(data,run="A"))["id"]
        b = ev.record("restart", dict(data,run="B"))["id"]
        comparison = ev.timing(a,b)
        self.assertEqual(comparison["phases"][0]["before"]["medianMs"],7.5)
        self.assertEqual(comparison["phases"][1]["deltaMedianMs"],0)
        self.assertEqual(ev.timing(a,b), comparison)
        for diff in (dict(host="other"), dict(archiveSha512="new"), dict(ticks=3000),
                     dict(loaded=dict(data["loaded"], waystones="2"))):
            other = ev.record("restart", dict(data,run="C", **diff))["id"]
            with self.assertRaises(ValueError):
                ev.timing(a,other)
        with self.assertRaises(ValueError):
            ev.timing(a,a)

    @unittest.skipUnless(shutil.which("pwsh") and shutil.which("python"), "PowerShell 7 and Python required")
    def test_launcher_records_failure_and_preserves_server_error(self):
        workspace = self.root / "workspace"
        tools = workspace / "tools"
        tools.mkdir(parents=True)
        source = Path(ev.__file__).parents[1]
        wrapper = "Invoke-WorkbenchEndurance.ps1"
        (workspace / "worlds").mkdir(exist_ok=True)
        for file in (wrapper, "Invoke-MinecraftCheck.ps1", "ecosystem.json", "tools/WorkbenchMemory.ps1",
                     "tools/workbench_java.py", "worlds/field-day.json"):
            shutil.copyfile(source / file, workspace / file)
        baseline = workspace / "manual-playtests/frenchies-field-day/Base-1.21.1.zip"
        baseline.parent.mkdir(parents=True)
        baseline.write_bytes(b"unchanged")
        repo = self.root / "frenchies/main"
        (repo / "scripts").mkdir(parents=True)
        (repo / ".gitignore").write_text("versions/\n")
        (repo / "scripts/test_create_restart.ps1").write_text("""
param([switch]$Offline, [int]$EnduranceTicks)
$dir = "versions/1.21.1-neoforge/.tmp/cargo-multiplayer/$EnduranceTicks"
New-Item -ItemType Directory -Path $dir | Out-Null
Set-Content -LiteralPath "$dir/phase-2.result" -Value "test"
if ($EnduranceTicks -eq 1200) { throw "server assertion failed" }
""")
        (tools / "workbench.py").write_text("""
import sys
assert sys.argv[1] == "restart" and sys.argv[2] == sys.argv[4]
print("recorded", sys.argv[2])
sys.exit(0 if sys.argv[2] == "1600" else 1)
""")
        env = {k:v for k,v in os.environ.items() if not k.startswith("GIT_")}
        env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        for args in (["init","-q","-b","main"], ["add","."],
                     ["-c","user.name=Test","-c","user.email=test@example.invalid","commit","-qm","test"]):
            subprocess.run(["git", *args], cwd=repo, env=env, check=True)
        for ticks, error in (("1200","server assertion failed"), ("1400","could not verify"), ("1600",None)):
            result = subprocess.run(["pwsh","-NoProfile","-File",str(workspace / wrapper),"-Ticks",ticks],
                                    cwd=workspace, capture_output=True, text=True, timeout=30, env=env)
            self.assertIn("recorded " + ticks, result.stdout, result.stderr)
            self.assertEqual(result.returncode == 0, error is None, result.stderr)
            if error:
                self.assertIn(error, result.stderr)

    @unittest.skipUnless(shutil.which("java"), "JDK required")
    def test_mismatched_capture_and_known_delta(self):
        folder = self.root / "evidence/hammer"
        folder.mkdir(parents=True)
        def chunk(tag, data):
            return struct.pack(">I", len(data))+tag+data+struct.pack(">I",zlib.crc32(tag+data))
        def frame(key, red, setup="fixed"):
            path = folder / (key + ".png")
            path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR",struct.pack(">IIBBBBB",2,1,8,2,0,0,0))
                             + chunk(b"IDAT",zlib.compress(bytes([0,0,0,0,red,0,0]))) + chunk(b"IEND",b""))
            return ev.capture("hammer","26.3-fabric","wheel",setup,key,path.name)["id"]
        (self.root/"tools").mkdir()
        shutil.copyfile(Path(ev.__file__).with_name("FrameDelta.java"),self.root/"tools/FrameDelta.java")
        with patch.object(wb,"catalog",return_value=({"hammer":dict(kind="mod",targets=["26.3-fabric"])}, [])):
            a, b, c = frame("one", 0), frame("two", 16), frame("three", 16, "zoom")
            with self.assertRaises(ValueError):
                ev.capture("hammer","26.3-fabric","wheel","test","bad","../../issued")
        self.assertEqual(ev.visual(a,b)["changed"],1)
        self.assertEqual(ev.visual(a,b,[0,0,1,1])["status"],"MATCH")
        self.assertEqual(regression.evaluate(a)["status"], "UNCONFIGURED")
        reference = regression.reference(a, "known scene")
        self.assertEqual(regression.evaluate(a)["status"], "REFERENCE")
        self.assertEqual(regression.evaluate(c)["status"], "UNCONFIGURED")
        self.assertEqual(regression.evaluate(b)["status"], "REVIEW")
        with self.assertRaises(ValueError):
            regression.reference(b, "no silent promotion")
        with patch.object(wb, "catalog", return_value=({"hammer":dict(kind="mod",targets=["26.3-fabric"])}, [])):
            replacement = regression.reference(a, "Ignore the second pixel", [0,0,1,1], replace=reference["id"])
            shot = regression.capture_and_check(mod="hammer",target="26.3-fabric",scene="wheel",setup="fixed",
                                                label="new",source="two.png",revision="e"*40)
            self.assertEqual(shot["evaluation"]["status"], "PASS")
            self.assertEqual(shot["evaluation"]["revision"], "e"*40)
            regression.retire(replacement["id"], "Camera changed")
            self.assertEqual(regression.evaluate(b)["status"], "UNCONFIGURED")
        with self.assertRaises(ValueError):
            ev.visual(a,c)
        for file in (wb.DATA/"frames").glob("*.png"):
            file.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            ev.visual(a,b)
