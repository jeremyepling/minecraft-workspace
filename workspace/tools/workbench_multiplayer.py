"""Pinned two-player GameTests. Called inside Invoke-WorkbenchMultiplayer's checkout lock."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import shutil
import uuid

import workbench as wb
import workbench_queue as queue
from workbench_evidence import digest, record

CASES = {
    "hammer": ("hammer:hammer_single_is_per_tool", "Two players mine with independent Hammer modes"),
    "builders-workshop": ("block_and_brush:survival_mallet_multiplayer", "Conflicting undo and retry after journal reopen"),
    "florafauna": ("florafauna:containment_replacement_invalidates_menu", "Chamber replacement closes stale inventory access"),
}


def verify(xml, log, selector, version):
    _, cases = wb.report_cases(xml)
    if len(cases) != 1 or cases[0].get("name") != selector or any(
            cases[0].find(tag) is not None for tag in ("failure", "error", "skipped")):
        raise ValueError("Expected exactly one passing named GameTest")
    text = log.read_text(encoding="utf8", errors="replace")
    if "All 1 required tests passed" not in text:
        raise ValueError("Missing GameTest completion")
    if selector == CASES["builders-workshop"][0]:
        rows = re.findall(r"(?m)^\s*[^()\n]+? (\S+) \(([\w-]+)\)$", text)
        loaded = {mod: v for v, mod in rows}
        if (len(loaded) != len(rows) or loaded.get("block_and_brush") != version or loaded.get("minecraft") != "26.3"
                or not loaded.get("neoforge", "").startswith("26.3.")
                or loaded.keys() & {"hammer", "frenchies", "florafauna"}):
            raise ValueError("Unexpected Block & Brush NeoForge runtime")
        return {k: loaded[k] for k in ("block_and_brush", "minecraft", "neoforge")}
    loader = re.search(r"Loading Minecraft 26\.3 with Fabric Loader (\S+)", text)
    entries = re.findall(r"(?m)^[ \t]+- ([\w-]+) (\S+)$", text)
    loaded = dict(entries)
    mod = selector.split(":")[0]
    if (not loader or len(loaded) != len(entries) or loaded.get(mod) != version or
            loaded.get("minecraft") != "26.3" or loaded.get("fabricloader") != loader[1] or
            "fabric-api" not in loaded or loaded.keys() & {"hammer", "block_and_brush", "florafauna", "frenchies"} != {mod}):
        raise ValueError("Unexpected runtime or missing GameTest completion")
    return {k: loaded[k] for k in (mod, "minecraft", "fabric-api", "fabricloader")}


def run(mod, offline):
    # Block & Brush registers the journal conflict case only on NeoForge.
    target = "26.3-neoforge" if mod == "builders-workshop" else "26.3-fabric"
    spec = queue.build_spec(mod, "main", "Full", offline)
    if target not in spec["targets"]:
        raise ValueError("Unsupported GameTest target")
    root = Path(spec["checkout"])
    if spec["dirty"] or root != Path.cwd().resolve():
        raise ValueError("Run the guarded wrapper from the installed workspace using a clean main checkout")
    version = wb.ecosystem.properties(root / "gradle.properties")["mod_version"]
    selector, title = CASES[mod]
    if mod == "builders-workshop":
        from workbench_survival import inventory
        inventory(root, [target], selector)
    key = uuid.uuid4().hex
    archive = wb.DATA / "multiplayer" / key
    archive.mkdir(parents=True)
    folder = root / "versions" / target
    server = folder / "run/gameTestServer"
    report = (folder / "build/test-results" if mod == "florafauna" else server) / "gametest.xml"
    log = server / "logs/latest.log"
    args = [str(root / "gradlew.bat"), "--console=plain", "-PskipPlaytestSync",
            "-PgameTestFilter=" + selector, ":" + target + ":runGameTestServer"]
    if offline:
        args.append("--offline")
    data = dict(mod=mod, revision=spec["revision"], branch="main", target=target, title=title,
                case=selector, players=2, scenario="server-gametest", run=key,
                path=archive.relative_to(wb.HOME).as_posix())
    print("GameTest", selector, archive, flush=True)
    previous = {p: (p.stat().st_mtime_ns, digest(p)) for p in (report, log) if p.is_file()}
    stage = "Gradle launch"
    try:
        with (archive / "gradle.log").open("wb") as out:
            result = subprocess.run(args, cwd=root, stdout=out, stderr=subprocess.STDOUT)
        for path in (report, log):
            if path.is_file() and previous.get(path) != (path.stat().st_mtime_ns, digest(path)):
                shutil.copyfile(path, archive / path.name)
        stage = "server execution"
        if (archive / log.name).exists() and f"Test selection matcher ({selector}) found no tests" in (
                archive / log.name).read_text(encoding="utf8", errors="replace"):
            stage = "unregistered GameTest"
            raise ValueError(f"No GameTest registered for {selector} on {target}")
        result.check_returncode()
        stage = "report verification"
        data["loaded"] = verify(archive / report.name, archive / log.name, selector, version)
        stage = "revision verification"
        queue.assert_pinned(spec)
    except Exception as exc:
        record("multiplayer", dict(data, outcome="FAIL", failure=stage, error=type(exc).__name__), key)
        raise
    return record("multiplayer", dict(data, outcome="PASS", hashes={
        p.name: digest(archive / p.name) for p in (report, log)}), key)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mod", choices=CASES)
    parser.add_argument("--offline", action="store_true")
    print(json.dumps(run(**vars(parser.parse_args())), indent=2))
