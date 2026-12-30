import hashlib
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from ci import prepare_guard


class GuardDependencyTest(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory()))
        self.jar = self.home / "caches/modules-2/files-2.1/org.ow2.asm/asm/9.9.1/ci/asm-9.9.1.jar"
        self.enterContext(patch.object(prepare_guard.build_guard, "ASM_SHA256", hashlib.sha256(b"valid").hexdigest()))
        self.fetch = self.enterContext(patch.object(prepare_guard, "urlopen"))

    def test_cold_then_offline(self):
        self.fetch.return_value = BytesIO(b"valid")
        prepare_guard.prepare(self.home)
        self.assertEqual(self.jar.read_bytes(), b"valid")
        self.fetch.side_effect = AssertionError("unexpected network access on cache hit")
        prepare_guard.prepare(self.home)
        self.fetch.assert_called_once_with(prepare_guard.ASM_URL, timeout=30)

    def test_corrupt_cache_and_bad_download(self):
        self.jar.parent.mkdir(parents=True)
        self.jar.write_bytes(b"stale")
        self.fetch.return_value = BytesIO(b"wrong")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            prepare_guard.prepare(self.home)
        self.assertEqual(self.jar.read_bytes(), b"stale")
        self.fetch.return_value = BytesIO(b"valid")
        prepare_guard.prepare(self.home)
        self.assertEqual(self.jar.read_bytes(), b"valid")
