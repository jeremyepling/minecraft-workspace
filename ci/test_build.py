import hashlib
import json
import os
from contextlib import chdir
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import build


class BuildTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.enterContext(chdir(temp.name))
        self.enterContext(patch.dict(os.environ, GITHUB_SHA="e" * 40, GITHUB_RUN_ID="71",
                                     GITHUB_RUN_ATTEMPT="2", GITHUB_OUTPUT="outputs"))
        self.target = dict(id="26.1-fabric", loader="fabric", minecraft="26.1", java=25,
                           jar="demo-{version}.jar", tasks=["build"])
        self.config = dict(mod_id="demo", targets=[self.target])
        Path(".github").mkdir()
        Path(".github/mod-ci.json").write_text(json.dumps(self.config))

    def test_plan_uses_declared_version_and_run_identity(self):
        Path("gradle.properties").write_text("mod_version=0.0.2\n")
        build.plan(build.config())
        matrix, version = Path("outputs").read_text().splitlines()
        self.assertEqual(json.loads(matrix.removeprefix("matrix="))["include"][0]["id"], "26.1-fabric")
        self.assertEqual(version, "version=0.0.3-dev.71.2.geeeeeeeeeeee")
        self.assertEqual(build.version_for(self.config, "1.0.0-rc.3"), "1.0.0-rc.3")
        with self.assertRaises(ValueError):
            build.version_for(self.config, "1.0.0\nuntrusted=value")

    def test_package_checks_embedded_version_and_hashes_bytes(self):
        jar = Path("demo-1.0.0.jar")
        with ZipFile(jar, "w") as archive:
            archive.writestr("fabric.mod.json", '{"id":"demo","version":"1.0.0"}')
        self.target["jar"] = "*.jar"
        with self.assertRaisesRegex(ValueError, "identity/version mismatch"):
            build.package(self.config, self.target, Path("."), "1.0.1")
        build.package(self.config, self.target, Path("."), "1.0.0")
        metadata = json.loads(Path("mod-output/metadata.json").read_text())
        self.assertEqual(metadata["sha256"], hashlib.sha256(jar.read_bytes()).hexdigest())
        self.assertEqual((Path("mod-output") / metadata["jar"]).read_bytes(), jar.read_bytes())
        self.assertEqual(metadata["commit"], "e" * 40)

    @patch("build.subprocess.run")
    def test_server_requires_executed_passing_cases(self, run):
        self.target.update(server_tasks=["runGameTestServer"], server_report="game*/report.xml")
        Path("game-1").mkdir()
        report = Path("game-1/report.xml")
        for cases in ("", "<testcase><skipped/></testcase>", "<testcase><failure/></testcase>"):
            report.write_text(f"<testsuite>{cases}</testsuite>")
            with self.assertRaises(ValueError):
                build.server(self.target, Path("."), "1.0.0")
        report.write_text("<testsuite><testcase/></testsuite>")
        build.server(self.target, Path("."), "1.0.0")
