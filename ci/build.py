"""Build a target from the caller checkout. Requires Python 3.11+."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import time
import tomllib
import zipfile


def config():
    data = json.loads(Path(".github/mod-ci.json").read_text(encoding="utf-8"))
    targets = data["targets"]
    ids = [t["id"] for t in targets]
    if not ids or len(set(ids)) != len(ids):
        raise ValueError("Expected nonempty, unique targets")
    if not all(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", name) for name in ids):
        raise ValueError("Invalid target ID")
    if data["mod_id"] == "block_and_brush":
        games = {t["minecraft"] for t in targets}
        if set(ids) != {f"{game}-{loader}" for game in games for loader in ("fabric", "neoforge")}:
            raise ValueError("Block & Brush requires both loaders on each game")
        if Path("versions").exists() and set(ids) != {
                p.parent.name for p in Path("versions").glob("*/gradle.properties")}:
            raise ValueError("Block & Brush target set differs from Stonecutter")
        for t in targets:
            if (t["id"] != f"{t['minecraft']}-{t['loader']}" or t.get("server_adapter") != "brush-survival"
                    or not {f":{t['id']}:{task}" for task in ("test","assemble","compilePlaytestJava")}
                    .issubset(t["tasks"])):
                raise ValueError("Missing Block & Brush survival or client fixture coverage")
    return data


def base_components(data):
    base = data.get("base_version")
    if base is None:
        properties = Path("gradle.properties").read_text(encoding="utf-8")
        base = re.search(r"^mod_version\s*=\s*([^\s]+)\s*$", properties, re.M)[1]
    return tuple(map(int, base.split(".")))


def version_for(data, requested):
    if requested:
        if not re.fullmatch(r"\d+\.\d+\.\d+(?:-(?:alpha|beta|rc)\.\d+)?", requested):
            raise ValueError("Expected X.Y.Z or X.Y.Z-{alpha,beta,rc}.N")
        return requested
    major, minor, patch = base_components(data)
    env = os.environ
    return f"{major}.{minor}.{patch+1}-dev.{env['GITHUB_RUN_ID']}.{env['GITHUB_RUN_ATTEMPT']}.g{env['GITHUB_SHA'][:12]}"


def plan(data):
    version = version_for(data, os.environ.get("REQUESTED_VERSION"))
    matrix = [
        {"id": t["id"], "java": t["java"], "client": bool(t.get("client_start_task") or t.get("client_tasks")),
         "diagnostics": "\n".join(t.get("diagnostics", []))}
        for t in data["targets"]
    ]
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
        print("matrix=" + json.dumps({"include": matrix}), file=out)
        print("version=" + version, file=out)


def command(target, tasks, version):
    wrapper = "gradlew.bat" if os.name == "nt" else "./gradlew"
    return [wrapper, "--no-daemon", "--stacktrace", "--max-workers=2",
            "-Dorg.gradle.jvmargs=-Xms256m -Xmx4g -XX:MaxMetaspaceSize=1g",
            f"-P{target.get('version_property', 'mod_version')}={version}",
            *target.get("gradle_args", []), *tasks]


def package(data, target, workdir, version, output=None, commit=None):
    jars = list(workdir.glob(target["jar"].replace("{version}", version)))
    if len(jars) != 1 or jars[0].suffix != ".jar":
        raise ValueError(f"Expected one distribution JAR for {target['id']}, got {jars}")
    jar = jars[0]
    with zipfile.ZipFile(jar) as archive:
        if target["loader"] == "fabric":
            mod = json.loads(archive.read("fabric.mod.json"))
            identities = [(mod["id"], mod["version"])]
        elif target["loader"] == "neoforge":
            mods = tomllib.loads(archive.read("META-INF/neoforge.mods.toml").decode())["mods"]
            identities = [(m["modId"], m["version"]) for m in mods]
        else:
            raise ValueError(f"Unsupported loader {target['loader']}")
    if (data["mod_id"], version) not in identities:
        raise ValueError(f"Packaged mod identity/version mismatch: {identities}")
    if output is None:
        output = Path("mod-output")
    output.mkdir(parents=True)
    shutil.copyfile(jar, output / jar.name)
    with jar.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    metadata = dict(mod_id=data["mod_id"], target=target["id"], minecraft=target["minecraft"],
                    game_versions=target.get("game_versions", [target["minecraft"]]), loader=target["loader"],
                    version=version, jar=jar.name, sha256=digest, commit=commit or os.environ["GITHUB_SHA"])
    (output / "metadata.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")


def run_build(args, workdir):
    """Retry Maven Central throttling during configuration, before any task executes."""
    args = [*args, "--console=plain"]
    for delay in (15, 45, None):
        task_started = classpath = throttled = central = False
        with subprocess.Popen(args, cwd=workdir, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              text=True, encoding="utf-8", errors="replace") as process:
            for line in process.stdout:
                print(line, end="", flush=True)
                task_started |= line.lstrip().startswith("> Task ") or "Execution failed for task " in line
                classpath |= "Could not resolve all artifacts for configuration 'classpath'" in line
                # Gradle prints the URL and status on adjacent lines, or together.
                request = "Could not GET 'https://repo.maven.apache.org/maven2/" in line
                throttled |= (request or central) and "Received status code 429 from server" in line
                central = request
        if process.returncode == 0:
            return
        if task_started or not (classpath and throttled and delay):
            raise subprocess.CalledProcessError(process.returncode, args)
        print(f"::warning::Maven Central throttled Gradle configuration. Retrying in {delay}s.", flush=True)
        time.sleep(delay)


def build(data, target, workdir, version, output=None, commit=None):
    # Data generation must finish before Gradle configures its consuming build.
    for tasks in [target.get("prepare_tasks", []), target["tasks"]]:
        if tasks:
            run_build(command(target, tasks, version), workdir)
    package(data, target, workdir, version, output, commit)


def server(target, workdir, version):
    if target.get("server_adapter") == "brush-survival":
        # The owning verifier checks the exact expected names and freshness,
        # including the legacy NeoForge log-only target.
        subprocess.run([sys.executable, "-I", "scripts/survival.py", target["id"]],
                       cwd=workdir, check=True)
        return
    tasks = target.get("server_tasks", [])
    if tasks:
        subprocess.run(command(target, tasks, version), cwd=workdir, check=True)
        report = target.get("server_report")
        if report:
            from xml.etree import ElementTree
            matches = list(workdir.glob(report))
            if len(matches) != 1:
                raise ValueError(f"Expected one fresh GameTest report matching {report}, found {matches}")
            cases = ElementTree.parse(matches[0]).findall(".//testcase")
            if not cases or not any(case.find("skipped") is None for case in cases):
                raise ValueError(f"No executed cases in {report}")
            if any(case.find(tag) is not None for case in cases for tag in ("error", "failure")):
                raise ValueError(f"Failed cases in {report}")


def client(target, workdir, version):
    tasks = target.get("client_tasks", [])
    if tasks:
        subprocess.run(command(target, tasks, version), cwd=workdir, check=True)
    task = target.get("client_start_task")
    if not task:
        return
    log = Path("client-smoke.log")
    with log.open("wb") as writer, log.open("r", errors="replace") as reader:
        proc = subprocess.Popen(command(target, [task], version), cwd=workdir,
                                stdout=writer, stderr=subprocess.STDOUT, start_new_session=True)
        deadline = time.monotonic() + 600
        rendered = None
        partial = ""
        failed_backends = set()
        try:
            while time.monotonic() < deadline:
                if proc.poll() is not None:
                    raise RuntimeError(f"Client exited before readiness ({proc.returncode})")
                chunk = partial + reader.read()
                for line in chunk.splitlines():
                    if any(marker in line for marker in ("Backend library:", "Failed to create backend",
                                                         "Using graphics backend", "Using graphics device:")):
                        print(line, flush=True)
                    for backend in ("Vulkan", "OpenGL"):
                        if f"Failed to create backend {backend}" in line:
                            failed_backends.add(backend)
                if len(failed_backends) == 2:
                    raise RuntimeError("Minecraft failed to initialize both software graphics backends")
                if rendered is None and re.search(r"Created: .*textures/atlas/gui\.png", chunk):
                    rendered = time.monotonic()
                if rendered and time.monotonic() - rendered >= 10:
                    print("Client loaded the GUI texture atlas and stayed running for 10 seconds")
                    return
                partial = chunk.rsplit("\n", 1)[-1][-150:]
                time.sleep(1)
            raise TimeoutError("Client did not initialize its GUI atlas within 10 minutes")
        except Exception:
            print(log.read_text(errors="replace")[-10000:], file=sys.stderr)
            raise
        finally:
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGTERM)
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait()


if __name__ == "__main__":
    data = config()
    operation = sys.argv[1]
    if operation == "plan":
        plan(data)
    else:
        target = next(t for t in data["targets"] if t["id"] == os.environ["TARGET"])
        workdir = Path(target.get("workdir", "."))
        version = os.environ["MOD_VERSION"]
        if operation == "client":
            client(target, workdir, version)
        elif operation == "server":
            server(target, workdir, version)
        elif operation == "build":
            build(data, target, workdir, version)
        else:
            sys.exit("Use plan, build, server, or client")
