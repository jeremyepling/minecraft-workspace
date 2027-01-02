import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import call, patch

from tools.playtest import riverside_build_wake as wake


class RiversideBuildWakeTests(unittest.TestCase):
    revision = 'a' * 40
    remote = 'https://github.com/jeremyepling/block-and-brush.git'

    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(temp)
        self.workspace = self.root / 'workspace'
        self.workspace.mkdir()
        self.checkout = self.root / 'builders-workshop/main'
        self.home = self.root / 'Riverside'
        self.home.mkdir()
        (self.workspace / 'ecosystem.json').write_text(json.dumps({'projects': [
            dict(key='builders-workshop', branch='main', kind='mod', profiles=True,
                 checkout='builders-workshop/main', repository='jeremyepling/block-and-brush'),
        ]}), encoding='utf-8')
        self.enterContext(patch.object(wake, 'WORKSPACE', self.workspace))
        self.git = self.enterContext(patch.object(wake, 'git'))
        self.start_task = self.enterContext(patch.object(wake, 'start_task', return_value=0))
        self.clock = self.enterContext(patch.object(wake.time, 'monotonic', return_value=0))
        self.sleep = self.enterContext(patch.object(wake.time, 'sleep'))

    def test_captures_registered_clean_main_and_checks_canonical_origin(self):
        status = f'# branch.oid {self.revision}\n# branch.head main\n# branch.ab +1 -0'
        for local_status, origin, result in (
            (status, self.remote, self.remote),
            (status + '\n? stray.txt', self.remote, None),
            (status.replace('head main', 'head feature/preview'), self.remote, None),
            (status.replace(self.revision, 'b' * 40), self.remote, None),
            (status, 'https://github.com/someone/block-and-brush.git', None),
        ):
            with self.subTest(local_status=local_status, origin=origin):
                self.git.side_effect = [local_status, origin]
                self.assertEqual(wake.built_main(self.checkout, 'builders-workshop', self.revision), result)
        self.git.reset_mock()
        self.assertIsNone(wake.built_main(self.root / 'feature-copy', 'builders-workshop', self.revision))
        self.assertIsNone(wake.built_main(self.checkout, 'wands', self.revision))
        self.git.assert_not_called()

    def test_waits_for_exact_publication_and_retries_busy_scheduler(self):
        expected = self.revision + '\t' + wake.MAIN
        self.git.side_effect = [subprocess.TimeoutExpired('git', 15), 'b' * 40 + '\t' + wake.MAIN,
                                expected, 'c' * 40 + '\t' + wake.MAIN, expected]
        self.start_task.side_effect = [1, 0]
        wake.wait_for_publication(self.checkout, self.remote, self.revision, self.home)
        query = call(self.checkout, 'ls-remote', '--exit-code', '--refs', self.remote, wake.MAIN)
        self.assertEqual(self.git.call_args_list, [query] * 5)
        self.assertEqual(self.start_task.call_count, 2)
        self.assertEqual(self.sleep.call_count, 4)

    def test_unpublished_commit_expires_without_a_wake(self):
        self.git.return_value = 'b' * 40 + '\t' + wake.MAIN
        self.clock.side_effect = [0, 0, wake.WAIT_SECONDS]
        wake.wait_for_publication(self.checkout, self.remote, self.revision, self.home)
        self.start_task.assert_not_called()

    def test_publication_hint_precedes_wake_and_expires_with_helper(self):
        self.git.return_value = self.revision + '\t' + wake.MAIN
        def on_wake():
            signals = list((self.home / "gameplay-updates/publishing").glob("*/published"))
            self.assertEqual(len(signals), 1)
            self.assertTrue(signals[0].parent.name.startswith("builders-workshop." + self.revision + "."))
            return 0
        self.start_task.side_effect = on_wake
        with patch.object(wake, "built_main", return_value=self.remote), \
                patch.dict(wake.os.environ, LOCALAPPDATA=str(self.root)), \
                patch.object(wake.sys, "argv", ["wake", str(self.checkout), "builders-workshop", self.revision]):
            wake.main()
        self.start_task.assert_called_once()
        self.assertFalse(list((self.home / "gameplay-updates/publishing").iterdir()))

    def test_paused_watcher_avoids_even_querying_publication(self):
        (self.home / 'Pause.txt').touch()
        wake.wait_for_publication(self.checkout, self.remote, self.revision, self.home)
        self.git.assert_not_called()
        self.start_task.assert_not_called()

    def test_disabled_or_missing_task_leaves_polling_to_the_scheduler(self):
        self.git.return_value = self.revision + '\t' + wake.MAIN
        self.start_task.return_value = 2
        wake.wait_for_publication(self.checkout, self.remote, self.revision, self.home)
        self.start_task.assert_called_once_with()
        self.sleep.assert_not_called()
