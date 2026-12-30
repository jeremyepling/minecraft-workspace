import hashlib
import json
import os
from contextlib import chdir
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch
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

    @patch("build.subprocess.run")
    def test_brush_survival_cannot_be_omitted_by_push_messages(self, run):
        targets = []
        for loader in ("fabric", "neoforge"):
            name = "26.3-" + loader
            tasks = [f":{name}:{task}" for task in ("test", "assemble", "compilePlaytestJava")]
            targets.append(dict(id=name, minecraft="26.3", loader=loader, tasks=tasks,
                                server_adapter="brush-survival"))
        def read():
            Path(".github/mod-ci.json").write_text(json.dumps(dict(mod_id="block_and_brush", targets=targets)))
            return build.config()
        with patch.dict(os.environ, GITHUB_EVENT_NAME="push", GITHUB_REF="refs/heads/main",
                        PUSH_MESSAGES="docs [unit-only]\\nship player fix"):
            for target in read()["targets"]:
                build.server(target, Path("."), "1.0.0")
        self.assertEqual(run.call_count, 2)
        self.assertEqual(run.call_args.args[0][-2:], ["scripts/survival.py", "26.3-neoforge"])
        targets[0]["tasks"].pop()
        with self.assertRaises(ValueError):
            read()
        targets.pop()
        with self.assertRaises(ValueError):
            read()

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

class DownloadTests(unittest.TestCase):
    rate = ("Could not resolve all artifacts for configuration 'classpath'.\n"
            "Could not GET 'https://repo.maven.apache.org/maven2/x.jar'.\n   > Received status code 429 "
            "from server: Too Many Requests\n")

    def process(self, code, output):
        proc = MagicMock(returncode=code, stdout=output.splitlines(keepends=True))
        proc.__enter__.return_value = proc
        return proc

    @patch("build.time.sleep")
    @patch("build.subprocess.Popen")
    def test_recovers_then_stops(self, launch, sleep):
        launch.side_effect = [self.process(1, self.rate), self.process(0, "BUILD SUCCESSFUL")]
        build.run_build(["gradlew", "build"], Path("."))
        self.assertEqual(launch.call_count, 2)
        sleep.assert_called_once_with(15)

    @patch("build.time.sleep")
    @patch("build.subprocess.Popen")
    def test_throttling_is_bounded(self, launch, sleep):
        launch.side_effect = [self.process(1, self.rate) for _ in range(3)]
        with self.assertRaises(build.subprocess.CalledProcessError):
            build.run_build(["gradlew"], Path("."))
        self.assertEqual(launch.call_count, 3)
        self.assertEqual([c.args[0] for c in sleep.call_args_list], [15, 45])

    def test_no_retries_for_tests_or_other_errors(self):
        for output in ("> Task :test FAILED\n" + self.rate, self.rate.replace("429", "403"),
                       self.rate.replace("repo.maven.apache.org", "example.org"),
                       "Execution failed for task ':test'.", "AssertionError: status code 429"):
            with self.subTest(output=output), patch("build.subprocess.Popen", return_value=self.process(1, output)) as run:
                with self.assertRaises(build.subprocess.CalledProcessError):
                    build.run_build(["gradlew"], Path("."))
                run.assert_called_once()
