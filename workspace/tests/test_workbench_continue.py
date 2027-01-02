import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import workbench as wb
import workbench_continue as follow
import workbench_notify as notify
import workbench_wake as wake


class Continuations(unittest.TestCase):
    coordinator = "11111111-1111-1111-1111-111111111111"
    owner = "22222222-2222-2222-2222-222222222222"
    key = "hammer:feature/quick"
    tasks = ["Implement the approved change", "Test it"]
    sha = "a" * 40

    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        data = Path(folder) / "local"
        self.enterContext(patch.multiple(wb, DATA=data, DB=data / "history.sqlite3"))
        self.enterContext(patch.dict(os.environ, CODEX_THREAD_ID=self.coordinator))
        with wb.database() as con:
            wb.append(con, "coordinator", wb.now(), dict(thread=self.coordinator))
        notify.setup(self.coordinator)
        self.deliver = Mock(return_value="queued")
        self.track(thread=self.owner, acceptance="Keep tools charged", tasks=self.tasks, tip=self.sha)

    def track(self, **kw):
        return wb.track("hammer", "feature/quick", **kw)

    def run_pending(self):
        notify.dispatch(self.coordinator, self.deliver)
        return [c.args[1] for c in self.deliver.call_args_list if c.args[2] == ["continue"]]

    def start(self):
        follow.command("authorize", self.key)
        follow.command("handoff", self.key)
        token, = self.run_pending()
        return token

    def test_only_coordinator_can_authorize(self):
        with patch.dict(os.environ, CODEX_THREAD_ID=self.owner):
            with self.assertRaises(ValueError):
                follow.command("authorize", self.key)
            with self.assertRaises(ValueError):
                follow.command("handoff", self.key)

    def test_one_claim_by_exact_owner_and_no_note_loop(self):
        token = self.start()
        with self.assertRaises(ValueError):
            follow.ticket(self.coordinator, token, claim=True)
        with patch.dict(os.environ, CODEX_THREAD_ID=self.owner):
            self.assertEqual(follow.ticket(self.coordinator, token, claim=True)["tasks"], self.tasks)
            with self.assertRaises(ValueError):
                follow.ticket(self.coordinator, token, claim=True)
            self.track(note="More evidence")
            follow.command("handoff", self.key)
            self.assertEqual(self.run_pending(), [token])
            self.track(tasks=self.tasks[1:])
            follow.command("handoff", self.key)
            self.assertEqual(len(self.run_pending()), 2)

    def test_decision_stops_and_answer_requires_scope_reconciliation(self):
        token = self.start()
        self.track(stage="decision", ask="New controls?")
        self.track(resolved=True)
        with self.assertRaises(ValueError):
            follow.ticket(self.coordinator, token)
        with self.assertRaises(ValueError):
            follow.command("handoff", self.key)

    def test_changed_assignment_cannot_claim(self):
        for change in [dict(scope="Full"), dict(acceptance="Other"), dict(thread=self.coordinator),
                       dict(tasks=["New work"]), dict(stage="done"), dict(monitoring=True),
                       dict(stage="planned", lane="parked")]:
            with self.subTest(change=change):
                self.track(stage="active", acceptance="Keep tools charged", tasks=self.tasks, thread=self.owner,
                           scope="Iterate", monitoring=False)
                follow.command("authorize", self.key)
                follow.command("handoff", self.key)
                token = self.run_pending()[-1]
                self.track(**change)
                with self.assertRaises(ValueError):
                    follow.ticket(self.coordinator, token)

    def test_pause_revokes_queued_work(self):
        token = self.start()
        follow.command("pause", self.key)
        with self.assertRaises(ValueError):
            follow.ticket(self.coordinator, token)

    def test_only_approved_dependency_edges_on_coordinator_completion(self):
        self.track(stage="planned", lane="ready", after="brine:feature/base")
        wb.track("hammer", "feature/other", stage="planned", lane="ready", acceptance="Other",
                 tasks=["Other"], after="brine:feature/base", thread=self.owner)
        follow.command("authorize", self.key)
        self.assertFalse(self.run_pending())
        wb.track("brine", "feature/base", stage="done")
        token, = self.run_pending()
        self.assertEqual(follow.ticket(self.coordinator, token)["branch"], "feature/quick")
        wb.track("brine", "feature/base", stage="active")
        with self.assertRaises(ValueError):
            follow.ticket(self.coordinator, token)

    def test_idea_lane_and_unowned_drafts_do_not_launch(self):
        self.track(stage="planned", lane="idea")
        with self.assertRaises(ValueError):
            follow.command("authorize", self.key)
        self.track(stage="planned", lane="ready")
        self.assertFalse(self.run_pending())

    def job(self, key, rev, state):
        with wb.database() as con:
            spec = dict(mod="hammer", branch="feature/quick", revision=rev, dirty=False)
            con.execute("INSERT INTO queue VALUES(?,?,?)", (key, state, json.dumps(dict(spec=spec, mod="hammer"))))

    def test_named_job_wakes_exact_task_once(self):
        follow.command("authorize", self.key)
        self.job("wrong", "f"*40, "PASS")
        with self.assertRaises(ValueError):
            follow.command("await-job", self.key, "wrong")
        self.job("test", self.sha, "RUNNING")
        follow.command("await-job", self.key, "test")
        self.assertFalse(self.run_pending())
        with wb.database() as con:
            con.execute("UPDATE queue SET state='PASS' WHERE id='test'")
        wb.notify("job", job="test", outcome="PASS")
        wb.notify("job", job="test", outcome="PASS")
        token, = self.run_pending()
        self.assertEqual(follow.ticket(self.coordinator, token)["job"], "test")
        self.track(tip="b"*40)
        with self.assertRaises(ValueError):
            follow.ticket(self.coordinator, token)

    def test_failure_is_scoped_to_awaited_job(self):
        follow.command("authorize", self.key)
        self.job("test", self.sha, "FAIL")
        wb.notify("job", job="test", outcome="FAIL")
        self.assertFalse(self.run_pending())
        follow.command("await-job", self.key, "test")
        self.assertEqual(len(self.run_pending()), 1)

    def test_only_human_decisions_interrupt(self):
        with patch.object(wake, "toast") as toast, patch.object(wake, "codex", side_effect=FileNotFoundError):
            self.assertEqual(wake.deliver(self.coordinator, "a"*32, ["completed", "playtest", "failure",
                                                                  "riverside"]), "recorded")
            toast.assert_not_called()
            wake.deliver(self.coordinator, "b"*32, ["input", "required", "completed"])
            toast.assert_called_once_with(self.coordinator, ["input", "required"])

    def test_only_idle_minecraft_chat_can_resume_with_write_access(self):
        token = self.start()
        with patch.object(wake, "codex", return_value="codex"), patch.object(wake, "server") as server, \
                patch.object(wake.subprocess, "run", return_value=Mock(returncode=0)) as send:
            app = server.return_value.__enter__.return_value
            info = dict(id=self.owner, cwd=str(wb.HOME))
            app.call.return_value = dict(thread=info)
            wake.continue_work(self.coordinator, token)
            info["cwd"] = str(wb.HOME.parent)
            app.idle_turn.return_value = None
            wake.continue_work(self.coordinator, token)
            send.assert_not_called()
            app.idle_turn.return_value = "abc"
            wake.continue_work(self.coordinator, token)
            send.assert_called_once()
            self.assertEqual(send.call_args.args[0][3], self.owner)
            self.assertNotIn("Keep tools charged", send.call_args.args[0][-1])
            app.resume.assert_called_once_with(self.owner, work=True)

    def test_held_handoff_can_be_offered_again_but_queued_work_cannot(self):
        token = self.start()
        notify.update(token, "held: busy or stopped")
        follow.command("handoff", self.key)
        old, new = self.run_pending()
        self.assertNotEqual(old, new)
        with self.assertRaises(ValueError):
            follow.ticket(self.coordinator, old)
        notify.update(new, "queued")
        follow.command("handoff", self.key)
        self.assertEqual(self.run_pending(), [old, new])

    def test_same_owner_serializes_handoffs(self):
        import workbench_queue
        token = self.start()
        with workbench_queue.exclusive(notify.root() / (self.owner + ".lock")) as owner:
            self.assertTrue(owner)
            with patch.object(wake, "send_work") as sender:
                wake.continue_work(self.coordinator, token)
                sender.assert_not_called()
        with notify.inbox() as db:
            self.assertEqual(db.execute("SELECT state FROM notices").fetchone()[0], "held: owner running")

    def test_duplicate_and_changed_revision_are_rechecked_after_notes(self):
        follow.command("authorize", self.key)
        self.job("job", self.sha, "RUNNING")
        follow.command("await-job", self.key, "job")
        self.track(note="Same input")
        with wb.database() as con:
            con.execute("UPDATE queue SET state='FAIL'")
        wb.notify("job", job="job", outcome="FAIL")
        token, = self.run_pending()
        self.assertEqual(follow.ticket(self.coordinator, token)["job"], "job")
        self.job("retry", self.sha, "PASS")
        with self.assertRaises(ValueError):
            follow.ticket(self.coordinator, token)
