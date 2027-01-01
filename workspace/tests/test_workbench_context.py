import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
from unittest.mock import patch
import uuid

WORKSPACE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WORKSPACE / "tools"))
import workbench as wb
import workbench_context as pilot


class ContextPilot(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.home = self.root / "workspace"
        self.home.mkdir()
        shutil.copy(WORKSPACE / "ecosystem.json", self.home)
        data = self.home / ".workbench"
        self.enterContext(patch.multiple(wb, HOME=self.home, DATA=data, DB=data / "history.sqlite3"))
        self.thread = str(uuid.uuid4())
        self.enterContext(patch.dict(os.environ, CODEX_THREAD_ID=self.thread))
        self.config = self.root / ".codex" / "config.toml"
        self.config.parent.mkdir()
        self.original = b'model = "example"\r\n[mcp_servers.workspace]\r\ncommand = "existing"\r\n'
        self.config.write_bytes(self.original)
        self.payload = dict(hook_event_name="SessionStart", source="compact",
                            session_id=self.thread, cwd=str(self.root))
        self.key = ("hammer", "feature/pilot")
        pilot.configure(True)

    def test_settings_restore_and_no_write_when_disabled(self):
        same = self.config.read_bytes()
        pilot.configure(True)
        self.assertEqual(self.config.read_bytes(), same)
        settings = tomllib.loads(self.config.read_text("utf8"))
        self.assertEqual(settings["model"], "example")
        self.assertEqual(settings["tool_output_token_limit"], 4000)
        self.assertEqual(set(settings["hooks"]), {"SessionStart", "PreCompact"})
        pilot.configure(False)
        self.assertEqual(self.config.read_bytes(), self.original)
        wb.track(*self.key)
        self.assertFalse((pilot.root() / "tasks").exists())
        self.assertIsNone(pilot.hook(self.payload))
        self.config.write_text("tool_output_token_limit = 800\n")
        with self.assertRaises(ValueError):
            pilot.configure(True)

    def test_reuse_reopen_transfer_and_no_injection(self):
        wb.track(*self.key, note="secret-test", tasks=["Verify after restart"])
        path, = (pilot.root() / "tasks").glob("*.json")
        first = json.loads(path.read_text("utf8"))
        wb.track(*self.key, stage="review")
        self.assertEqual(first["instance"], json.loads(path.read_text("utf8"))["instance"])
        reminder = pilot.hook(self.payload)
        self.assertIn("context resume", str(reminder))
        self.assertNotIn("secret-test", str(reminder))
        self.assertNotIn("secret-test", next(pilot.root().glob("*.jsonl")).read_text())
        self.assertIsNone(pilot.hook(dict(self.payload, cwd=str(self.root.parent))))
        self.assertIsNone(pilot.hook(dict(self.payload, source="startup")))
        second = str(uuid.uuid4())
        wb.track(*self.key, thread=second)
        self.assertIsNone(pilot.hook(self.payload))
        self.assertEqual(pilot.recover(second)["task"]["next"], "Verify after restart")
        wb.track(*self.key, stage="done")
        self.assertFalse(path.exists())
        self.assertEqual(pilot.recover(second)["matches"], 0)
        wb.track(*self.key, stage="active")
        self.assertNotEqual(first["instance"], pilot.recover(self.thread)["task"]["instance"])

    def test_ambiguous_never_chooses_latest(self):
        wb.track(*self.key, note="private one")
        wb.track("hammer", "feature/other", note="private two")
        result = pilot.recover(self.thread)
        self.assertEqual(result["matches"], 2)
        self.assertNotIn("private", str(result))
        selected = pilot.recover(self.thread, *self.key)
        self.assertEqual(selected["task"]["note"], "private one")
        self.assertEqual(selected["checkpoint"], "unverified")

    def test_precompact_refresh_dirty_and_mismatched_receipt(self):
        git = dict(checkout=str(self.root), revision="a"*40, dirty=False)
        with patch.object(pilot, "live_git", return_value=git):
            wb.track(*self.key, note="real")
            self.assertEqual(pilot.recover(self.thread)["checkpoint"], "current")
            git["revision"] = "b"*40
            self.assertEqual(pilot.recover(self.thread)["checkpoint"], "changed")
            pilot.hook(dict(self.payload, hook_event_name="PreCompact"))
            self.assertEqual(pilot.recover(self.thread)["checkpoint"], "current")
            git["dirty"] = True
            self.assertEqual(pilot.recover(self.thread)["checkpoint"], "unverified")
            git["dirty"] = False
            with wb.database() as con:
                wb.append(con, "parity", wb.now(), dict(mod=self.key[0], branch=self.key[1],
                                                      revision="a"*40, dirty=False), "test-run")
                wb.append(con, "finish", wb.now(), dict(outcome="PASS", changed=False), "end-test-run")
            result = pilot.recover(self.thread)
            self.assertEqual(result["checkpoint"], "unverified")
            self.assertEqual(result["task"]["evidence"]["parity"], "test-run")

    def test_lost_or_malformed_file_never_supplies_instructions(self):
        wb.track(*self.key, note="real")
        path, = (pilot.root() / "tasks").glob("*.json")
        path.write_text('{"note":"invented"}')
        self.assertEqual(pilot.recover(self.thread)["task"]["note"], "real")
        path.write_text('{')
        wb.track(*self.key, note="repaired")
        self.assertEqual(json.loads(path.read_text("utf8"))["note"], "repaired")
        with patch.object(pilot, "save", side_effect=PermissionError()):
            wb.track(*self.key, note="committed")
        self.assertEqual(pilot.recover(self.thread)["task"]["note"], "committed")

    def test_real_command_with_isolated_python(self):
        (self.home / "tools").mkdir()
        for name in ("workbench_context.py", "workbench.py", "workbench_coordinator.py", "ecosystem.py"):
            shutil.copy(WORKSPACE / "tools" / name, self.home / "tools")
        wb.track(*self.key, note="secret-test")
        settings = tomllib.loads(self.config.read_text("utf8"))
        for hook in ("PreCompact", "SessionStart"):
            command = settings["hooks"][hook][0]["hooks"][0]["command"]
            output = subprocess.check_output(shlex.split(command), input=json.dumps(dict(self.payload, hook_event_name=hook)),
                                             text=True, cwd=self.root)
            if hook == "PreCompact":
                self.assertEqual(output, "")
            else:
                self.assertEqual(json.loads(output)["hookSpecificOutput"]["hookEventName"], "SessionStart")
                self.assertNotIn("secret-test", output)

    @unittest.skipUnless(shutil.which("node"), "daily audit requires Node")
    def test_daily_windows_and_archived_sessions(self):
        script = WORKSPACE / "tools" / "context-report.cjs"
        pilot.save(pilot.root() / "enabled.json", dict(started="2026-12-20T03:00:00Z", config=""))
        folder = self.root / "sessions"
        archive = self.root / "archived_sessions"
        folder.mkdir()
        archive.mkdir()
        def line(t, kind, **payload):
            return json.dumps(dict(timestamp="2026-12-20T0"+t+":00Z", type=kind, payload=payload),
                              separators=(",", ":")) + "\n"
        def usage(t, i):
            return line(t, "token_usage_record", thread_id=self.thread, turn_id="a", response_id=i,
                        model="sample", usage=dict(input_tokens=60, cached_input_tokens=20, output_tokens=5))
        def meta(thread, cwd, source):
            return line("2:00", "session_meta", id=thread, cwd=str(cwd), thread_source=source)
        events = (line("2:01", "event_msg", type="task_started") + usage("2:30","old") +
                  line("3:00", "compacted") + usage("3:01","post")*2 +
                  line("3:02", "response_item", type="custom_tool_call_output", output="private"*1600) +
                  usage("4:00","outside"))
        file = folder / ("rollout-x-"+self.thread+".jsonl")
        file.write_text(meta(self.thread,self.root,"user")+events,encoding="utf8")
        for location, source in ((self.root.parent,"user"), (self.root,"subagent")):
            other = str(uuid.uuid4())
            (folder / ("rollout-x-"+other+".jsonl")).write_text(meta(other,location,source)+events,encoding="utf8")
        target = archive / (file.name+".zst")
        node = "const z=require('node:zlib'),f=require('node:fs'); if(z.zstdCompressSync) f.writeFileSync(process.argv[2],z.zstdCompressSync(f.readFileSync(process.argv[1])))"
        subprocess.check_call(["node","-e",node,str(file),str(target)])
        if target.exists():
            file.unlink()
        log = [
            dict(event="compact", at="2026-12-20T03:01:00Z", matches=1, thread=self.thread),
            dict(event="read", at="2026-12-20T03:02:00Z", state="current", thread=self.thread),
            dict(event="read", at="2026-12-20T03:03:00Z", state="current", thread=self.thread),
            dict(event="resume", at="2026-12-20T03:04:00Z", matches=1, thread=self.thread),
            dict(event="read", at="2026-12-20T03:18:00Z", state="changed", thread=self.thread),
        ]
        (pilot.root() / "2026-12-20.jsonl").write_text("\n".join(map(json.dumps, log)))
        code = ("require(process.argv[1]).report(process.argv[2], process.argv[2],"
                "Date.parse('2026-12-20T03:00Z'),Date.parse('2026-12-20T04:00Z'),'excluded')"
                ".then(r=>console.log(JSON.stringify(r)))")
        raw = subprocess.check_output(["node","-e",code,str(script),str(self.root)],text=True)
        result = json.loads(raw)
        self.assertNotIn("private", raw)
        self.assertEqual(result["baseline"]["calls"],1)
        self.assertEqual(result["pilot"]["calls"],1)
        self.assertEqual(result["compactHooks"],1)
        self.assertEqual(result["pilot"]["events"]["compact.followedByRead"], 1)
        self.assertNotIn("resume.followedByRead", result["pilot"]["events"])
        self.assertEqual(result["review"]["medianFirstPostUncached"],40)
        self.assertEqual(result["review"]["largeReplyPct"],100)
        self.assertEqual(result["review"]["compactions"],1)
        self.assertFalse(any(result["gaps"].values()))
