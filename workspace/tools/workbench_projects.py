"""Registered project checks that cannot produce standalone parity receipts."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import zipfile

import workbench as wb

CHECKS = {
    "minecraft-workspace": ["workspace-tests", "dashboard-dom"],
    "modpack-toolkit": ["campaign", "book", "items", "modrinth"],
    "riverside": ["pack", "knowledge", "guide-navigation"],
    "quest-atlas": ["relay", "server", "example", "navigation"],
    "wands": [wb.ecosystem.ITERATION_TARGET, "26.1.2-fabric", "26.1.2-neoforge"],
    "minecraft-toolkit": ["library-build"],
}
GRADLE = {"wands", "minecraft-toolkit"}


def inventory():
    for key, p in wb.catalog()[0].items():
        path = wb.HOME.parent / p["checkout"]
        mode = {"mod": "standalone", "client": "pack-client"}.get(p["kind"])
        yield dict(project=key, branch=p["branch"], checkout=p["checkout"], installed=(path/".git").exists(),
                   checks=CHECKS.get(key, p["targets"] if mode else []),
                   parallel=mode or ("guarded-build" if key in GRADLE else
                                     "offline" if key in CHECKS else None))


def spec(mod, branch, scope, path):
    if scope != "Full":
        raise ValueError("Use Full for the complete project-specific checks")
    git = wb.ecosystem.git
    revision = git(path, "rev-parse", "HEAD")
    if git(path, "status", "--porcelain"):
        raise ValueError("Commit the project changes before scheduling checks")
    admin = git(path, "rev-parse", "--absolute-git-dir").lower()
    result = dict(mod=mod, branch=branch, revision=revision, checkout=str(path), dirty=None,
                  scope=scope, kind="project", offline=True, resources=["checkout:" + admin],
                  targets=CHECKS[mod])
    if mod == "riverside":
        manifest = subprocess.check_output(["git", "show", revision + ":riverside/pack.json"], cwd=path)
        pack = json.loads(manifest)
        pins_path = "riverside/toolchain.json"
        pinned = git(path, "ls-tree", "--name-only", revision, "--", pins_path)
        if pinned:
            pins = json.loads(subprocess.check_output(["git","show",revision+":"+pins_path],cwd=path))
            for project, key in [("quest-atlas","guide"),("modpack-toolkit","toolkit")]:
                checkout = wb.HOME.parent / wb.catalog()[0][project]["checkout"]
                # Archived pack releases keep their original manifest and import names.
                sha = pins.get(project, "")
                if project == "quest-atlas" and project not in pins:
                    sha = pins.get("factory-field-guide", "")
                if not re.fullmatch("[a-f0-9]{40}",sha) or git(checkout,"rev-parse","--verify",sha+"^{commit}") != sha:
                    raise ValueError("Missing pinned revision of "+project)
                result[key] = dict(checkout=str(checkout.resolve()),revision=sha)
        else:
            # Support archived Riverside releases before the shared toolkit.
            guide = wb.HOME.parent / wb.catalog()[0]["quest-atlas"]["checkout"]
            readme = subprocess.check_output(["git", "show", revision + ":riverside/README.md"], cwd=path, text=True, encoding="utf8")
            pins = re.findall(r"(?:QUEST_ATLAS_ROOT|FIELD_GUIDE_ROOT)[^\n]*?([a-f0-9]{40})", readme)
            if len(pins) != 1 or git(guide, "rev-parse", "--verify", pins[0] + "^{commit}") != pins[0]:
                raise ValueError("Missing or ambiguous local Quest Atlas revision for Riverside")
            result["guide"] = dict(checkout=str(guide.resolve()), revision=pins[0])
        result["pack"] = dict(game=pack["game"], loader=pack["loader"],
                              manifestSha256=hashlib.sha256(manifest).hexdigest())
    return result


def plan(build):
    return dict(build, checks=[dict(name=name) for name in build["targets"]],
                ownership=dict(required=False), gaps=["No gameplay, deployment or release approval"])


def runtime(build):
    if build["mod"] == "modpack-toolkit":
        return dict(python=sys.version)
    if build["mod"] in GRADLE:
        import workbench_java
        java = workbench_java.resolve(build["targets"] if build["mod"] == "wands" else ["26.3-fabric"])
        return dict(launch=java["launch"], jdks={str(v): hashlib.sha256((Path(home)/"release").read_bytes()).hexdigest()
                                                  for v, home in java["homes"].items()})
    root = wb.HOME / ".tools/project-checks"
    jsdom = root / "node_modules/jsdom/package.json"
    return dict(python=sys.version, node=subprocess.check_output(["node", "--version"], text=True).strip(),
                jsdom=json.loads(jsdom.read_text())["version"] if jsdom.exists() else None,
                pythonPackages=sorted(p.name for p in (root/"python").glob("*.dist-info")))


def test_summary(script, text):
    """Only explicitly optional fixtures may be absent. Never turn a zero-run into a pass."""
    ran = re.search(r"(?m)^Ran ([1-9]\d*) tests? in ", text)
    ok = re.search(r"(?m)^OK(?: \(skipped=(\d+)\))?$", text)
    if not ran or not ok:
        raise ValueError(f"{script} has missing or failed checks. Inspect test dependencies.")
    skipped = int(ok[1] or 0)
    optional = [line for line in text.splitlines()
                if re.search(r"\.\.\. skipped ['\"]optional fixture: .+['\"]$", line, re.I)]
    if int(ran[1]) <= skipped or len(optional) != skipped:
        raise ValueError(f"{script} has missing or skipped checks. Inspect test dependencies.")
    for line in optional:
        print(f"Optional coverage gap in {script}: {line}", flush=True)


def offline(build, folder):
    # Only tracked files from this exact commit. Never run an importer, relay or sync against a profile.
    tools = wb.HOME / ".tools/project-checks"
    env = dict(os.environ, NODE_PATH=str(tools/"node_modules"), PYTHONPATH=str(tools/"python"),
               PYTHONUTF8="1", PYTHONNOUSERSITE="1")
    # Some Windows fixtures create nested worktrees. Keep their parent paths short.
    with tempfile.TemporaryDirectory(dir=None if build["mod"] == "minecraft-workspace" else folder) as temp:
        root = Path(temp)
        archive = root / "source.zip"
        subprocess.run(["git", "archive", "--format=zip", "-o", str(archive), build["revision"]],
                       cwd=build["checkout"], check=True)
        source = root / "source"
        with zipfile.ZipFile(archive) as files:
            files.extractall(source)
        def run(*args):
            # unittest emits its summary on stderr. A test can itself print example skip summaries.
            split = "unittest" in args
            p = subprocess.run(args, cwd=source, env=env, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE if split else subprocess.STDOUT, text=True,
                               encoding="utf8", errors="replace", timeout=600 if split else 240)
            print(p.stdout + (p.stderr or ""), flush=True)
            p.check_returncode()
            return p.stderr if split else p.stdout
        def tests(script):
            test_summary(script, run(sys.executable, "-B", script, "-v"))
        if build["mod"] == "modpack-toolkit":
            tests("test_toolkit.py")
            return
        if runtime(build)["jsdom"] != "26.1.0":
            raise ValueError("Install jsdom 26.1.0 in .tools/project-checks")
        if build["mod"] == "minecraft-workspace":
            # Run the tracked copy in isolation, including both local and hosted DOMs.
            source = source / "workspace"
            from concurrent.futures import ThreadPoolExecutor
            # Each module uses disposable fixtures. Keep the slow checkout and scheduler suites
            # independent, and require a nonempty success summary from every module.
            def module(path):
                output = run(sys.executable, "-B", "-m", "unittest", "discover", "-v", "-s", "tests",
                             "-p", path.name)
                if path.name == "test_workbench_java.py":
                    output = output.replace("... skipped 'Install the local JVM guard first'",
                                            "... skipped 'optional fixture: installed JVM guard'")
                test_summary(path.name, output)
            paths = sorted((source / "tests").glob("test*.py"), key=lambda p: -p.stat().st_size)
            if not paths:
                raise ValueError("Missing Workbench tests")
            with ThreadPoolExecutor(max_workers=4) as pool:
                list(pool.map(module, paths))
            run(sys.executable, "-B", "tools/workbench_dashboard.py")
            source = source / "dashboard"
            for test in ("test", "test-map", "test-coordinator", "test-playtest"):
                run("node", "scripts/" + test + ".mjs")
            return
        if build["mod"] == "riverside":
            if hashlib.sha256((source/"riverside/pack.json").read_bytes()).hexdigest() != build["pack"]["manifestSha256"]:
                raise ValueError("Archived pack manifest differs from the committed pins")
            env.pop("FIELD_GUIDE_ROOT", None)
            for key,env_name in [("guide","QUEST_ATLAS_ROOT"),("toolkit","MODPACK_TOOLKIT_ROOT")]:
                env.pop(env_name,None)
                if key not in build:
                    continue
                dep = build[key]
                archive = root/(key+".zip")
                subprocess.run(["git","archive","--format=zip","-o",str(archive),dep["revision"]],
                               cwd=dep["checkout"],check=True)
                with zipfile.ZipFile(archive) as files:
                    files.extractall(root/key)
                env[env_name] = str(root/key)
                if key == "guide" and (root/key/"field_guide.py").is_file():
                    env["FIELD_GUIDE_ROOT"] = str(root/key)
            tests("riverside/test_pack.py")
            tests("riverside/test_knowledge.py")
            output = run("node", "riverside/checks/guide.cjs", "riverside/guide/index.html")
            if not re.search(r"PASS [1-9]\d* quests,", output):
                raise ValueError("Guide navigation was not confirmed")
        elif build["mod"] == "quest-atlas":
            tests("desktop/test_relay.py")
            if "Server checks passed" not in run("node", "test.mjs"):
                raise ValueError("Server checks did not finish")
            renderer = "quest_atlas.py" if (source/"quest_atlas.py").is_file() else "field_guide.py"
            run(sys.executable, "-B", renderer, "examples/orchard.json", "out.html")
            if "Independent two-region guide passed" not in run("node", "test-pack.cjs", "out.html"):
                raise ValueError("Example guide did not pass")
        else:
            raise ValueError("Unsupported offline project")
