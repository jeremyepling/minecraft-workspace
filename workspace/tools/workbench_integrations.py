"""Run the local integration matrix. The registry selects suites, never shell commands."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import subprocess
import shutil
import uuid

import ecosystem
import workbench as wb
import workbench_queue as queue

ERRORS = (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError)


def register(sub, extra):
    cli = sub.add_parser("integrations", help="Inspect or run real provider and companion checks")
    cli.add_argument("--mod")
    cli.add_argument("--suite")
    cli.add_argument("--target")
    cli.add_argument("--branch", default="main", help="Registered branch of each participating mod")
    cli.add_argument("--run", action="store_true")
    cli.add_argument("--offline", action="store_true")
    cli.add_argument("--retry", action="store_true", help="Repeat failed or interrupted checks")
    cli.add_argument("--fresh", action="store_true", help="Repeat even current passes")
    extra["integrations"] = integrations


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def suites():
    return read(wb.HOME / "ecosystem.json")["integrations"]


def participants(suite, contracts):
    keys = {suite["owner"]}
    for name in suite.get("scenarios", []):
        if not any(c["scenario"] == name for c in contracts):
            raise ValueError(f"Missing integration contract {name}")
        keys.update(ecosystem.scenario_inputs(contracts, name)[0])
    return sorted(keys)


def providers(folder, target, renderer=None):
    game, loader = target.rsplit("-", 1)
    data = read(folder / "gradle/providers.json")
    if data["schemaVersion"] != 1:
        raise ValueError("Unsupported provider schema")
    version = data["aliases"].get(game, game)
    rows = data["versions"][version]
    official = read(wb.HOME / "ecosystem.json")["officialProviders"]
    pins, cases = {}, set()
    for name, row in rows.items():
        coordinates = row.get(loader) or row.get("both")
        if not coordinates:
            continue
        provider = data["providers"][name]
        if renderer:
            if name != renderer:
                continue
            if not provider.get("clientOnly"):
                raise ValueError(f"Expected a client renderer for {name}")
            tests = ["mininglight"]
        elif provider.get("clientOnly"):
            continue
        else:
            tests = provider["tests"]
        if not tests or not isinstance(coordinates, list) or not all(coordinates):
            raise ValueError(f"Missing runtime coordinates or tests for {name}")
        for pin in coordinates:
            if not isinstance(pin, str) or pin.rpartition(":")[0] not in official.get(name, ()):
                raise ValueError(f"Unrecognized distribution for {name}: {pin}")
            if not pin.rpartition(":")[2] or pin.endswith("+") or "latest." in pin:
                raise ValueError(f"Expected a fixed version for {name}: {pin}")
        pins[name] = coordinates
        cases.update(tests)
    return pins, sorted(cases)


def plan_row(name, suite, target, projects, states, contracts):
    mods = participants(suite, contracts)
    owner = suite["owner"]
    folder = wb.HOME.parent / projects[owner]["checkout"]
    row = dict(suite=name, kind=suite["kind"], mod=owner, target=target, mods=mods,
               revisions={m: states.get(m) for m in mods}, status="PENDING", pins={}, required=[])
    try:
        for m in mods:
            if target not in projects[m]["targets"]:
                raise ValueError(f"{m} does not declare {target}")
            if not states.get(m) or states[m].endswith("+dirty"):
                raise ValueError(f"Missing or dirty checkout for {m}")
        if suite["kind"] == "providers":
            row["pins"], row["required"] = providers(folder, target)
            if not row["pins"]:
                return dict(row, status="UNAVAILABLE", reason="No runtime pins for this target")
        elif suite["kind"] == "combined":
            row["required"] = suite["scenarios"]
            row["definitions"] = {s: ecosystem.scenario_inputs(contracts, s)[1] for s in row["required"]}
            row["loaded"] = [projects[m]["modId"] for m in mods]
        elif suite["kind"] == "lights":
            row.update(required=["mininglight"])
            if renderer := suite.get("renderer"):
                row["renderer"] = renderer
                row["pins"], _ = providers(folder, target, renderer)
                if not row["pins"]:
                    return dict(row, status="UNAVAILABLE", reason=f"No runtime pin for {renderer}")
        else:
            raise ValueError("Unrecognized integration suite")
        row["key"] = hashlib.sha256(json.dumps([row, digest(Path(__file__))], sort_keys=True).encode()).hexdigest()
    except ERRORS as exc:
        row.update(status="BLOCKED", reason=f"Invalid integration inputs: {exc}")
    return row


def report(states, projects, contracts, history):
    latest = {}
    for item in history:
        latest.setdefault(item["key"], item)
    results = []
    for name, suite in suites().items():
        for game in ecosystem.supported_games():
            for loader in ("fabric", "neoforge"):
                row = plan_row(name, suite, f"{game}-{loader}", projects, states, contracts)
                previous = latest.get(row.get("key"))
                if previous:
                    row = previous
                    if row["status"] == "PASS":
                        try:
                            if digest(Path(row["evidence"])) != row["sha256"]:
                                raise ValueError("Evidence hash changed")
                        except ERRORS as exc:
                            row = dict(row, status="PENDING", reason=f"Evidence unavailable: {exc}")
                results.append(row)
    return results


def coverage(mod=None):
    items = wb.snapshot()["integrations"]
    if mod:
        items = [row for row in items if mod in row["mods"]]
        if not items:
            raise ValueError("Unknown integration participant")
    return dict(items=items)


def validate(row, result):
    if result["status"] != "passed":
        raise ValueError("No successful completion marker")
    if row["kind"] == "combined":
        if result["minecraft"] + "-" + result["loader"] != row["target"]:
            raise ValueError("Combined runner used a different runtime")
        versions = {}
        for name in row["required"]:
            part = result["scenarios"][name]
            if part["status"] != "passed" or not part["logs"] or not all(
                    Path(p).is_file() for p in part["logs"]):
                raise ValueError(f"Incomplete {name} evidence")
            for mod in row["loaded"]:
                version = part["providers"][mod]
                if not version or versions.setdefault(mod, version) != version:
                    raise ValueError(f"Inconsistent loaded version of {mod}")
        return dict(providers=versions, tests=row["required"])
    if result["target"] != row["target"]:
        raise ValueError("Wrong provider target")
    if row["kind"] == "lights" and result.get("native") is not True:
        raise ValueError("Native mining light was not verified")
    if set(result["providers"]) != set(row["pins"]) or not all(result["providers"].values()):
        raise ValueError("Loaded providers do not match the runtime matrix")
    if not isinstance(result["tests"], list) or set(row["required"]) - set(result["tests"]):
        raise ValueError("Missing required gameplay cases")
    if row["kind"] == "providers" and not (isinstance(result.get("absentTests"), list) and result["absentTests"]):
        raise ValueError("Missing tests without providers")
    return dict(providers=result["providers"], tests=result["tests"], absentTests=result.get("absentTests", []))


def command(row, paths, evidence, offline):
    owner = paths[row["mod"]]
    args = ["pwsh", "-NoProfile", "-NonInteractive", "-File"]
    if row["kind"] == "combined":
        game, loader = row["target"].rsplit("-", 1)
        args += [str(owner / "scripts/test_integrations.ps1"), "-Target", game, "-Loader", loader,
                 "-CoreDir", str(owner), "-HammerDir", str(paths["hammer"]),
                 "-WorkshopDir", str(paths["builders-workshop"]), "-FrenchiesDir", str(paths["frenchies"]),
                 "-EvidencePath", str(evidence)]
    else:
        args += [str(wb.HOME / "Invoke-WorkbenchProviders.ps1"), "-Checkout", str(owner),
                 "-Target", row["target"], "-Evidence", str(evidence.parent), "-Kind", row["kind"]]
        if "renderer" in row:
            args += ["-Renderer", row["renderer"]]
    return args + (["-Offline"] if offline else [])


def save(row, contracts):
    with wb.database() as con:
        stamp = wb.now()
        wb.append(con, "integration", stamp, row)
        if row["status"] == "PASS":
            for name, definition in row.get("definitions", {}).items():
                keys = ecosystem.scenario_inputs(contracts, name)[0]
                receipt = dict(check=name, definition=definition, revisions={m: row["revisions"][m] for m in keys},
                               status="PASS", completed=stamp, target=row["target"], evidence=row["evidence"])
                wb.append(con, "ecosystem", stamp, receipt)


def java_environment():
    candidates = [Path(os.environ["JAVA_HOME"])] if os.environ.get("JAVA_HOME") else []
    if javac := shutil.which("javac"):
        candidates.append(Path(javac).resolve().parents[1])
    if os.name == "nt":
        candidates.extend((Path(os.environ["ProgramFiles"]) / "Eclipse Adoptium").glob("jdk-25*"))
    for home in candidates:
        release = home / "release"
        if release.is_file() and any(line.startswith(('JAVA_VERSION="25.', 'JAVA_VERSION="25"'))
                                     for line in release.read_text().splitlines()):
            env = dict(os.environ, JAVA_HOME=str(home), PATH=str(home / "bin") + os.pathsep + os.environ["PATH"])
            env.setdefault("GRADLE_OPTS", "-Dorg.gradle.jvmargs=-Xmx3G -Dorg.gradle.workers.max=2")
            return env
    raise ValueError("Set JAVA_HOME to JDK 25")


def execute(row, specs, contracts, offline):
    work = wb.DATA / "integrations" / uuid.uuid4().hex
    work.mkdir(parents=True)
    evidence = work / "result.json" if row["kind"] == "combined" else work / "evidence/result.json"
    log = work / "run.log"
    row = dict(row, status="RUNNING", log=str(log), evidence=str(evidence))
    for key in ("stamp", "id", "tests", "absentTests", "reason", "providers", "sha256"):
        row.pop(key, None)
    save(row, contracts)
    paths = {m: Path(specs[m]["checkout"]) for m in row["mods"]}
    try:
        for mod in paths:
            queue.assert_pinned(specs[mod])
        with log.open("xb") as out:
            subprocess.run(command(row, paths, evidence, offline), cwd=wb.HOME,
                           stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, check=True,
                           env=java_environment(),
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        details = validate(row, read(evidence))
        for mod in paths:
            queue.assert_pinned(specs[mod])
        row.update(status="PASS", sha256=digest(evidence), **details)
    except ERRORS as exc:
        row.update(status="FAIL", reason=str(exc))
    save(row, contracts)
    return row

def integrations(mod=None, suite=None, target=None, branch="main", run=False, offline=False,
                 retry=False, fresh=False):
    projects, contracts = wb.catalog()
    configs = {name: s for name, s in suites().items()
               if (not suite or name == suite) and (not mod or mod in participants(s, contracts))}
    if not configs:
        raise ValueError("No matching integration suites")
    specs, states, errors = {}, {}, {}
    for m in sorted({m for s in configs.values() for m in participants(s, contracts)}):
        try:
            spec = queue.build_spec(m, branch, "Full", offline)
            if spec["dirty"]:
                raise ValueError(f"Uncommitted changes in {m}")
            specs[m] = spec
            states[m] = spec["revision"]
            projects[m].update(checkout=spec["checkout"], targets=spec["targets"])
        except ERRORS as exc:
            errors[m] = str(exc)
    history = []
    if wb.DB.exists():
        with wb.database(readonly=True) as con:
            history = list(wb.rows(con, "integration"))
    items = [r for r in report(states, projects, contracts, history)
             if r["suite"] in configs and (not target or r["target"] == target)]
    if not items:
        raise ValueError("Unknown Minecraft target")
    for row in items:
        if any(m in errors for m in row["mods"]):
            row.update(status="BLOCKED", reason=", ".join(errors[m] for m in row["mods"] if m in errors))
    if run:
        wb.DATA.mkdir(exist_ok=True)
        lease = hashlib.sha256(branch.casefold().encode()).hexdigest()
        with queue.exclusive(wb.DATA / f"integrations-{lease}.lock") as owner:
            if not owner:
                raise ValueError("An integration run is already active")
            def run_group(group):
                for index, row in enumerate(items):
                    if row["mod"] != group or row["status"] in ("BLOCKED", "UNAVAILABLE"):
                        continue
                    if row["status"] == "PASS" and not fresh:
                        continue
                    if row["status"] in ("RUNNING", "FAIL") and not (fresh or retry):
                        continue
                    items[index] = execute(row, specs, contracts, offline)
            # Server checks in separate checkouts can overlap. The combined client owns all four.
            with ThreadPoolExecutor() as pool:
                list(pool.map(run_group, sorted({r["mod"] for r in items if r["kind"] != "combined"})))
            for owner_mod in sorted({r["mod"] for r in items if r["kind"] == "combined"}):
                run_group(owner_mod)
    passed = all(r["status"] in ("PASS", "UNAVAILABLE") for r in items) and any(
        r["status"] == "PASS" for r in items)
    return dict(passed=passed, items=items)
