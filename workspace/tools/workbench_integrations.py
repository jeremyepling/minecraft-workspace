"""Run the local integration matrix. The registry selects suites, never shell commands."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, ExitStack
import hashlib
import json
import os
import re
from pathlib import Path
import subprocess
import shutil
import sqlite3
import time
import uuid

import ecosystem
import workbench as wb
import workbench_queue as queue
import workbench_private_checkouts as private
from workbench_private_checkouts import private_checkouts

ERRORS = (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError)
WRAPPER_DENIED = "Gradle wrapper lock access denied"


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
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def source_digest(path):
    return hashlib.sha256(Path(path).read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def runner_inputs(kind, suite):
    # Use the same files for plan identity and the before/after execution guard.
    tools = Path(private.__file__).parent
    sources = [Path(__file__), tools / "workbench_java.py", tools.parent / "Invoke-MinecraftCheck.ps1",
               tools / "WorkbenchMemory.ps1"]
    if kind == "combined":
        sources.append(Path(private.__file__))
    else:
        sources.append(tools.parent / "Invoke-WorkbenchProviders.ps1")
        if suite == "workshop-storage":
            sources.append(tools / "workbench_storage.py")
    return {path.name: source_digest(path) for path in sources}


@contextmanager
def integration_lease(mods, branch):
    """Reserve every participating repo on this branch in a deterministic order."""
    with ExitStack() as locks:
        for mod in sorted({m.casefold() for m in mods}):
            key = hashlib.sha256(json.dumps([mod, branch.casefold()]).encode()).hexdigest()
            if not locks.enter_context(queue.exclusive(wb.DATA / f"integrations-{key}.lock")):
                yield False
                return
        yield True


def log_groups(result):
    yield result.get("preparationLogs", [])
    for part in result["scenarios"].values():
        yield part["logs"]


def archive_combined(evidence, result, paths):
    """Keep the runner's original receipt and publish a self-contained copy."""
    folder = evidence.parent / "logs"
    folder.mkdir()
    roots = [path.resolve() for path in paths.values()]
    hashes = {}
    for group in log_groups(result):
        if not isinstance(group, list):
            raise ValueError("Expected a list of integration logs")
        for i, original in enumerate(group):
            source = Path(original).resolve(strict=True)
            if (source.suffix != ".log" or not source.is_file() or
                    not any(source.is_relative_to(root) for root in roots)):
                raise ValueError(f"Invalid integration log: {source}")
            target = folder / f"{len(hashes):02d}-{source.name}"
            shutil.copyfile(source, target)
            if not target.stat().st_size:
                raise ValueError(f"Empty integration log: {source}")
            group[i] = str(target)
            hashes[str(target)] = digest(target)
    result["logSha256"] = hashes
    archive = evidence.with_name("archived.json")
    archive.write_text(json.dumps(result, indent=2), encoding="utf-8")
    return archive


def phase_hashes(result):
    hashes = result["logSha256"]
    logs = [p for group in log_groups(result) for p in group]
    if not logs or set(logs) != set(hashes):
        raise ValueError("Incomplete integration log manifest")
    return hashes


def verify_evidence(row):
    evidence = Path(row["evidence"])
    if digest(evidence) != row["sha256"]:
        raise ValueError("Evidence hash changed")
    if row["kind"] == "combined":
        for path, expected in phase_hashes(read(evidence)).items():
            if digest(Path(path)) != expected:
                raise ValueError(f"Integration log hash changed: {path}")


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
    policy = read(wb.HOME / "ecosystem.json")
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
            ecosystem.validate_runtime_pin(policy, target, name, pin)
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
        if suite["kind"] == "providers" or "renderer" in suite:
            policy = read(wb.HOME / "ecosystem.json")
            expected = ecosystem.expected_providers(policy, suite, target)
            row["pins"], row["required"] = providers(folder, target, suite.get("renderer"))
            if set(row["pins"]) != expected:
                raise ValueError(f"Runtime pins differ from official support: expected {sorted(expected)}, got {sorted(row['pins'])}")
            row["standalone"] = True
            supported = {suite["renderer"]} if "renderer" in suite else set(suite["providers"])
            row["hidden"] = sorted(supported - expected)
            if not row["pins"]:
                return dict(row, status="UNAVAILABLE", reason="Standalone supported. No official provider on this target.")
            if "renderer" in suite:
                row["renderer"] = suite["renderer"]
            else:
                row["standaloneTests"] = suite["standaloneTests"]
        elif suite["kind"] == "combined":
            row["required"] = suite["scenarios"]
            if row["required"] == ["shared-wheels"]:
                runner = Path(__file__).resolve().parents[1] / "Invoke-SharedWheels.ps1"
                row["wheelRunner"] = hashlib.sha256(runner.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
            row["definitions"] = {s: ecosystem.scenario_inputs(contracts, s)[1] for s in row["required"]}
            row["loaded"] = [projects[m]["modId"] for m in mods]
        elif suite["kind"] == "lights":
            row.update(required=["mininglight"])
        else:
            raise ValueError("Unrecognized integration suite")
        row["runnerInputs"] = runner_inputs(row["kind"], name)
        row["key"] = hashlib.sha256(json.dumps(row, sort_keys=True).encode()).hexdigest()
    except ERRORS as exc:
        row.update(status="BLOCKED", reason=f"Invalid integration inputs: {exc}")
    return row


def scoped_suite(suite, scenarios):
    if not scenarios:
        return suite
    if scenarios == ["shared-wheels"]:
        return dict(suite, owner="hammer", scenarios=scenarios)
    return dict(suite, scenarios=scenarios)


def development_receipt(row, candidates, matches):
    """Return the latest attempt with identical runner, scenario, runtime and source inputs."""
    if not row.get("key"):
        return None
    for attempt in candidates:
        if attempt["key"] == row["key"]:
            return attempt
        prior = attempt.get("revisions", {})
        if prior.keys() != row["revisions"].keys():
            continue
        original = dict(row, revisions=prior)
        original.pop("key")
        if (hashlib.sha256(json.dumps(original, sort_keys=True).encode()).hexdigest() == attempt["key"]
                and all(matches[m](rev) for m, rev in prior.items())):
            # Keep attribution. Never write a derived pass into exact release history.
            return dict(attempt, reusedRevisions=prior, revisions=row["revisions"], key=row["key"])


def report(states, projects, contracts, history, focused=None, development=False):
    latest, candidates, matches = {}, {}, {}
    for item in history:
        if item["key"] not in latest:
            latest[item["key"]] = item
            if development:
                candidates.setdefault((item["suite"], item["target"]), []).append(item)
    if development:
        from workbench_policy import equivalent
        matches = {m: equivalent(dict(checkout=wb.HOME.parent / projects[m]["checkout"], revision=rev))
                   for m, rev in states.items() if m in projects and rev}
    results = []
    for name, suite in suites().items():
        for game in ecosystem.supported_games():
            for loader in ("fabric", "neoforge"):
                target = f"{game}-{loader}"
                scope = scoped_suite(suite, (focused or {}).get((name, target)))
                row = plan_row(name, scope, target, projects, states, contracts)
                previous = (development_receipt(row, candidates.get((name, target), ()), matches)
                            if development else latest.get(row.get("key")))
                if previous:
                    row = previous
                    if row["status"] == "RUNNING" and wb.launcher_exited(row.get("runnerPid"), row["stamp"]):
                        row = dict(row, status="INTERRUPTED", reason="Integration launcher exited without a receipt")
                    if row["status"] == "PASS":
                        try:
                            verify_evidence(row)
                        except ERRORS as exc:
                            row = dict(row, status="PENDING", reason=f"Evidence unavailable: {exc}")
                            row.pop("reusedRevisions", None)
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
    if set(row.get("standaloneTests", ())) - set(result.get("absentTests", ())):
        raise ValueError("Missing required standalone behavior checks")
    details = dict(providers=result["providers"], tests=result["tests"], absentTests=result.get("absentTests", []))
    if row["kind"] == "providers":
        builds = result.get("builds", {})
        before = builds.get("absent") if isinstance(builds, dict) else None
        if (not isinstance(before, str) or len(before) != 64 or any(c not in "0123456789abcdef" for c in before)
                or builds.get("present") != before or result.get("order") != ["absent", "present"]):
            raise ValueError("Provider activation requires the same mod build before and after adding providers")
        details["buildSha256"] = before
    return details


def wheel_artifact(row, workshop):
    """Reuse only the newest matching clean parity job. The runner verifies its private copy."""
    if not wb.DB.is_file():
        return []
    target = row["target"]
    with wb.database(readonly=True) as con:
        job = next((j for j in wb.queue_rows(con) if j["kind"] == "parity" and j["mod"] == "builders-workshop"
                    and not j["spec"]["dirty"] and j["spec"]["revision"] == row["revisions"]["builders-workshop"]
                    and target in j["spec"]["targets"]), None)
    if not job or job["state"] != "PASS":
        return []
    jar = job.get("artifacts", {}).get(target)
    version = ecosystem.mod_metadata(workshop)["mod_version"]
    if not jar or jar["name"] != f"block_and_brush-{target}-{version}.jar":
        return []
    path = queue.artifact_path(jar["sha512"])
    if not path.is_file():
        return []
    return ["-CachedJar", str(path), "-CachedSha512", jar["sha512"]]


def command(row, paths, evidence, offline):
    owner = paths[row["mod"]]
    args = ["pwsh", "-NoProfile", "-NonInteractive", "-File"]
    if row["kind"] == "combined":
        game, loader = row["target"].rsplit("-", 1)
        if row["required"] == ["shared-wheels"]:
            return args + [str(wb.HOME / "Invoke-SharedWheels.ps1"), "-Target", game, "-Loader", loader,
                           "-HammerDir", str(owner), "-WorkshopDir", str(paths["builders-workshop"]),
                           "-EvidencePath", str(evidence), *wheel_artifact(row, paths["builders-workshop"])] + (
                               ["-Offline"] if offline else [])
        args += [str(owner / "scripts/test_integrations.ps1")]
        if row["required"] == ["companions"]:
            args += ["-Scenario", "companions"]
        args += ["-Target", game, "-Loader", loader,
                 "-CoreDir", str(owner), "-HammerDir", str(paths["hammer"]),
                 "-WorkshopDir", str(paths["builders-workshop"]), "-FrenchiesDir", str(paths["frenchies"]),
                 "-EvidencePath", str(evidence)]
    else:
        args += [str(wb.HOME / "Invoke-WorkbenchProviders.ps1"), "-Checkout", str(owner),
                 "-Target", row["target"], "-Evidence", str(evidence.parent), "-Kind", row["kind"]]
        if "renderer" in row:
            args += ["-Renderer", row["renderer"]]
    return args + (["-Offline"] if offline else [])


def _write_receipts(row, contracts, stamp):
    with wb.database() as con:
        wb.append(con, "integration", stamp, row)
        if row["status"] == "PASS":
            for name, definition in row.get("definitions", {}).items():
                keys = ecosystem.scenario_inputs(contracts, name)[0]
                receipt = dict(check=name, definition=definition, revisions={m: row["revisions"][m] for m in keys},
                               status="PASS", completed=stamp, target=row["target"], evidence=row["evidence"],
                               integrationSha256=row["sha256"])
                wb.append(con, "ecosystem", stamp, receipt)


def save(row, contracts, specs=None):
    # The stamp and attempt path stay fixed so wb.append derives the same IDs
    # even if a commit succeeded before the connection reported contention.
    stamp = wb.now()
    for attempt in range(3):
        try:
            _write_receipts(row, contracts, stamp)
            return
        except sqlite3.OperationalError as exc:
            code = (getattr(exc, "sqlite_errorcode", None) or 0) & 0xff
            if code not in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED) or attempt == 2:
                raise
        time.sleep(0.1 * (attempt + 1))
        if row["status"] == "PASS":
            if specs is None:
                raise ValueError("Cannot recheck a successful receipt without pinned inputs")
            try:
                for mod in row["mods"]:
                    queue.assert_pinned(specs[mod])
                verify_evidence(row)
            except queue.Superseded as exc:
                row.update(status="SUPERSEDED", staleMod=mod, reason=str(exc))
            except ERRORS as exc:
                row.update(status="FAIL", reason=f"Receipt changed during save: {exc}",
                           diagnostic=diagnostic(Path(row.get("log") or ""), receipt_error=True))


def java_environment():
    import workbench_java
    home = workbench_java.jdk(workbench_java.GRADLE)
    env = dict(os.environ, JAVA_HOME=str(home), PATH=str(home / "bin") + os.pathsep + os.environ["PATH"])
    env.setdefault("GRADLE_OPTS", "-Dorg.gradle.jvmargs=-Xmx3G -Dorg.gradle.workers.max=2")
    return env


def log_tail(log):
    try:
        with log.open("rb") as handle:
            handle.seek(max(0, log.stat().st_size - 256 * 1024))
            return handle.read().decode("utf8", errors="replace")
    except OSError:
        return ""


def generated_source(log, paths, target):
    """Fingerprint only the first javac diagnostic inside a pinned generated source tree."""
    for match in re.finditer(r"(?m)^([^\r\n]+\.java):(\d+): error:", log_tail(log)):
        path = Path(match[1].strip())
        if not path.is_absolute() or ".." in path.parts:
            continue
        for mod, checkout in paths.items():
            root = checkout / "versions" / target / "build/generated/stonecutter"
            if not path.is_relative_to(root):
                continue
            try:
                # Never follow junctions or links from a compiler diagnostic.
                if path.resolve(strict=True) == checkout.resolve() / path.relative_to(checkout):
                    return dict(mod=mod, path=path.relative_to(checkout).as_posix(),
                                line=int(match[2]), sha256=digest(path))
            except (OSError, ValueError, RuntimeError):
                continue


def wrapper_lock(checkout):
    """Resolve the Gradle wrapper ZIP lock for standard workspace distributions only."""
    try:
        props = ecosystem.properties(checkout / "gradle/wrapper/gradle-wrapper.properties")
        url = props["distributionUrl"].replace(r"\:", ":")
        if not re.fullmatch(r"https://services\.gradle\.org/distributions/gradle-[\w.-]+\.zip", url):
            return None
        if any("gradle.user.home" in os.environ.get(key, "") for key in
               ("GRADLE_OPTS", "JAVA_OPTS", "_JAVA_OPTIONS", "JAVA_TOOL_OPTIONS", "JDK_JAVA_OPTIONS")):
            return None
        if props.get("zipStoreBase", "GRADLE_USER_HOME") == "PROJECT":
            base = checkout
        elif props.get("zipStoreBase", "GRADLE_USER_HOME") == "GRADLE_USER_HOME":
            base = Path(os.environ.get("GRADLE_USER_HOME") or Path.home() / ".gradle")
        else:
            return None
        if not base.is_absolute():
            return None
        # Gradle's PathAssembler uses the distribution URL as a base-36 directory ID.
        value = int.from_bytes(hashlib.md5(url.encode(), usedforsecurity=False).digest(), "big")
        key = ""
        while value:
            value, digit = divmod(value, 36)
            key = "0123456789abcdefghijklmnopqrstuvwxyz"[digit] + key
        name = url.rsplit("/", 1)[1]
        return base / props.get("zipStorePath", "wrapper/dists") / name[:-4] / key / (name + ".lck")
    except (KeyError, OSError, UnicodeError):
        return None


def denied_wrapper_lock(log, lock):
    if lock is None:
        return False
    tail = log_tail(log)
    match = re.search(r'(?m)^Exception in thread "main" java\.io\.FileNotFoundException: '
                      r'([^\r\n]+\.zip\.lck) \((?:Access is denied|Permission denied)\)\r?$', tail)
    return bool(match and Path(match[1]) == lock and
                re.search(r"(?m)^\s*at org\.gradle\.wrapper\.GradleWrapperMain\.main\(",
                          tail[match.end():match.end() + 2048]))


def failure_marker(log):
    # Only retain a named test and tick or phase. Raw launcher text stays local.
    tail = log_tail(log)
    match = re.search(r" - ([a-z0-9_]+:[a-z0-9_./-]+): [^\r\n]*? on tick (\d+)", tail)
    if match:
        return f"{match[1]} at tick {match[2]}"
    match = re.search(r"Failed playtests: ([a-z0-9_]+ phase \d+)", tail)
    return match[1] if match else None


# Retain an allowlisted signal, line number and digest. Paths, player names and raw
# launcher commands stay in the local log. A diagnosis never changes the verdict.
SIGNALS = (
    ("infrastructure", "wrapper", "Gradle wrapper lock denied",
     r"\.zip\.lck \((?:Access is denied|Permission denied)\)"),
    ("infrastructure", "runtime", "Native allocation failed",
     r"Native memory allocation .* failed|insufficient memory for the Java Runtime Environment"),
    ("infrastructure", "runtime", "Native invalid handle",
     r"\b(?:0xC0000008|3221225480)\b"),
    ("infrastructure", "inputs", "Toolchain or runner changed", r"ValueError: Toolchain or runner changed"),
    ("unknown", "datagen", "Datagen failed", r"\bDatagen failed\."),
    ("unknown", "compile", "Java compiler error", r"\.java:\d+: error:"),
    ("fixture", "setup", "Missing save or fixture", r"\b(?:Missing|No matching) (?:Field Day|fixture|baseline world)\b"),
    ("fixture", "setup", "Scene precondition failed", r"FAIL Verify the dark cave before the baseline"),
    ("product", "test", "Named GameTest assertion",
     r" - ([a-z0-9_]+:[a-z0-9_./-]+): [^\r\n]+? on tick (\d+)"),
    ("unknown", "test", "Scripted assertion", r"\bFAIL .{0,140}java\.lang\.AssertionError"),
)
SIGNALS = [(category, phase, label, re.compile(pattern, re.I)) for category, phase, label, pattern in SIGNALS]
TEST_START = re.compile(r"\btests? are now running at position|Running test batch|phase [0-9]+ .*?: FAIL ")


def diagnostic(log, receipt_error=False):
    """First recognizable diagnostic in launch order. Missing start markers are inconclusive."""
    info = dict(category="unknown", phase="receipt" if receipt_error else "unknown",
                signal="No verified result" if receipt_error else "Unclassified failure", started=None)
    try:
        digest_ = hashlib.sha256()
        with log.open("rb") as stream:
            for number, raw in enumerate(stream, 1):
                digest_.update(raw)
                if "line" in info:
                    continue
                line = raw[:8192].decode("utf-8", errors="replace")
                if TEST_START.search(line):
                    info["started"] = True
                for category, phase, signal, pattern in SIGNALS:
                    match = pattern.search(line)
                    if not match:
                        continue
                    if phase == "test":
                        info["started"] = True
                    elif not info["started"] and phase in ("wrapper", "datagen", "compile"):
                        info["started"] = False
                    if match.groups():
                        signal = f"{match[1][:140]} at tick {match[2][:12]}"
                    info.update(category=category, phase=phase, signal=signal, line=number)
                    break
        info["logSha256"] = digest_.hexdigest()
    except OSError:
        info["logMissing"] = True
    return info


def audit_failures():
    from collections import Counter
    with wb.database(True) as con:
        failures = [r for r in wb.rows(con, "integration") if r["status"] == "FAIL"]
    folder = (wb.DATA / "integrations").resolve()
    items = []
    for row in failures:
        log = Path(row.get("log") or "")
        if not (log.name == "run.log" and log.parent.parent == folder and log.resolve() == log
                and log.is_file()):
            continue
        info = diagnostic(log)
        if prior := row.get("diagnostic", {}).get("logSha256"):
            info["logChanged"] = prior != info.get("logSha256")
        items.append(dict(id=row["id"], suite=row["suite"], target=row["target"], **info))
    return dict(total=len(failures), inspected=len(items), categories=Counter(r["category"] for r in items),
                items=items)


def execute(row, specs, contracts, offline):
    work = wb.DATA / "integrations" / uuid.uuid4().hex
    work.mkdir(parents=True)
    evidence = work / "result.json" if row["kind"] == "combined" else work / "evidence/result.json"
    log = work / "run.log"
    retry = row.get("id") if row["status"] in ("FAIL", "INTERRUPTED") else None
    row = dict(row, status="RUNNING", log=str(log), evidence=str(evidence), runnerPid=os.getpid())
    for key in ("stamp", "id", "tests", "absentTests", "reason", "providers", "sha256", "buildSha256",
                "staleMod", "failure", "generatedSource", "exitCode", "pinError", "diagnostic", "retryOf", "reusedRevisions"):
        row.pop(key, None)
    if retry:
        row["retryOf"] = retry
    save(row, contracts)
    paths = {m: Path(specs[m]["checkout"]) for m in row["mods"]}

    def check_inputs():
        if "runnerInputs" in row:
            current = runner_inputs(row["kind"], row["suite"])
            changed = sorted(k for k in current.keys() | row["runnerInputs"].keys()
                             if current.get(k) != row["runnerInputs"].get(k))
            if changed:
                raise queue.Superseded("Integration inputs changed: " + ", ".join(changed))
        for mod in paths:
            try:
                queue.assert_pinned(specs[mod])
            except ERRORS:
                row["staleMod"] = mod
                raise

    try:
        check_inputs()
        with ExitStack() as stack:
            if row["kind"] == "combined":
                paths = stack.enter_context(private_checkouts(paths, row["revisions"], work.name))
            args, env = command(row, paths, evidence, offline), java_environment()
            if row["kind"] == "combined" and "org.gradle.configureondemand" not in env.get("GRADLE_OPTS", ""):
                env["GRADLE_OPTS"] = (env.get("GRADLE_OPTS", "") + " -Dorg.gradle.configureondemand=true").strip()
            try:
                with log.open("xb") as out:
                    subprocess.run(args, cwd=wb.HOME, stdout=out, stderr=subprocess.STDOUT,
                                   stdin=subprocess.DEVNULL, check=True, env=env,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except subprocess.CalledProcessError as failure:
                row["exitCode"] = failure.returncode
                if source := generated_source(log, paths, row["target"]):
                    row["generatedSource"] = source
                try:
                    check_inputs()
                except queue.Superseded:
                    raise
                except ERRORS as exc:
                    row["pinError"] = str(exc)
                raise
            result = read(evidence)
            details = validate(row, result)
            if row["kind"] == "combined":
                evidence = archive_combined(evidence, result, paths)
            check_inputs()
            row.update(status="PASS", evidence=str(evidence), sha256=digest(evidence), **details)
    except KeyboardInterrupt:
        row.update(status="INTERRUPTED", reason="Integration launcher interrupted")
        save(row, contracts)
        raise
    except queue.Superseded as exc:
        row.update(status="SUPERSEDED", reason=str(exc))
    except ERRORS as exc:
        row.update(status="FAIL", reason=str(exc))
        row["diagnostic"] = diagnostic(log, receipt_error=not row.get("exitCode") and log.is_file())
        if row.get("exitCode") and denied_wrapper_lock(log, wrapper_lock(paths[row["mod"]])):
            row["failure"] = WRAPPER_DENIED
        elif marker := failure_marker(log):
            row["failure"] = marker
    save(row, contracts, specs)
    return row


def dispatch(row, specs, contracts, offline, stale, denied):
    changed = stale.intersection(row["mods"])
    if changed:
        return dict(row, status="BLOCKED", reason="Superseded inputs: " + ", ".join(sorted(changed)))
    # Shared by the current batch only. Already-running checks finish independently.
    lock = wrapper_lock(Path(specs[row["mod"]]["checkout"]))
    if first := denied.get(lock):
        return dict(row, status="BLOCKED", reason=f"{WRAPPER_DENIED} in attempt {first}")
    result = execute(row, specs, contracts, offline)
    if lock and result["status"] == "FAIL" and result.get("failure") == WRAPPER_DENIED:
        denied.setdefault(lock, Path(result["log"]).parent.name)
    if result.get("staleMod"):
        stale.add(result["staleMod"])
    return result


def run_ready(items, specs, contracts, offline, states):
    """Overlap private combined targets and unrelated owners. Serialize shared Gradle roots."""
    groups = {}
    for i, row in enumerate(items):
        if row["status"] in states:
            group = ("private", i) if row["kind"] == "combined" else ("owner", row["mod"])
            groups.setdefault(group, []).append(i)
    denied = {}

    def run_group(indices):
        stale = set()
        for index in indices:
            row = items[index]
            pins = {m: specs[m] for m in row["mods"]}
            items[index] = dispatch(row, pins, contracts, offline, stale, denied)

    with ThreadPoolExecutor() as pool:
        list(pool.map(run_group, groups.values()))


def integrations(mod=None, suite=None, target=None, branch="main", run=False, offline=False,
                 retry=False, fresh=False, development=False):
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
    items = [r for r in report(states, projects, contracts, history, development=development)
             if r["suite"] in configs and (not target or r["target"] == target)]
    if not items:
        raise ValueError("Unknown Minecraft target")
    for row in items:
        if any(m in errors for m in row["mods"]):
            row.update(status="BLOCKED", reason=", ".join(errors[m] for m in row["mods"] if m in errors))
    if run:
        wb.DATA.mkdir(exist_ok=True)
        with integration_lease({m for row in items for m in row["mods"]}, branch) as owner:
            if not owner:
                raise ValueError("An integration run is already active")
            states = {"PENDING"}
            if retry or fresh:
                states.update(("RUNNING", "INTERRUPTED", "SUPERSEDED", "FAIL"))
            if fresh:
                states.add("PASS")
            run_ready(items, specs, contracts, offline, states)
    passed = all(r["status"] in ("PASS", "UNAVAILABLE") for r in items) and any(
        r["status"] == "PASS" for r in items)
    return dict(passed=passed, skipped=all(r["status"] == "UNAVAILABLE" for r in items), items=items)
