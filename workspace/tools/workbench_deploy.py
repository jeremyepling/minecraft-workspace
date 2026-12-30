"""Publish the UI from Jeremy's public Workbench main. Keep service credentials on this PC."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
from urllib import request

import workbench_dashboard as ui
import workbench_site as site

HOME = site.HOME
WORKSPACE = HOME.parent
REPO = WORKSPACE.parent / "workspace-config"
ORIGIN = "https://github.com/jeremyepling/minecraft-workspace.git"
STATUS = HOME / "ui-deploy.json"
FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def git(*args):
    return subprocess.check_output(["git", "-C", str(REPO), *args], timeout=45, creationflags=FLAGS,
                                   env=dict(os.environ, GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never"),
                                   stderr=subprocess.DEVNULL).decode("utf8").replace("\r\n", "\n")


def main_tip():
    if git("remote", "get-url", "origin").strip() != ORIGIN:
        raise ValueError("Unexpected Workbench remote")
    tip, ref = git("ls-remote", "--exit-code", ORIGIN, "refs/heads/main").strip().split()
    if ref != "refs/heads/main" or not re.fullmatch("[0-9a-f]{40}", tip):
        raise ValueError("Invalid remote main")
    return tip


def files_at(tip):
    try:
        git("rev-parse", "--verify", tip+"^{commit}")
    except subprocess.CalledProcessError:
        # Get a remote-only merge without changing the local checkout or branch refs.
        git("fetch", "--no-write-fetch-head", "--no-tags", "--no-auto-maintenance", ORIGIN, tip)
    return {name: git("show", tip+":workspace/dashboard/worker/"+name) for name in ui.FILES}


def node_runtime():
    # A Windows logon task does not inherit the Codex terminal's PATH.
    node = shutil.which("node")
    if node:
        return node
    marker = Path.home() / ".cache/codex-runtimes/codex-primary-runtime/selected-framework"
    if marker.is_file():
        runtime = Path(marker.read_text(encoding="utf-8-sig").strip())
        bundled = runtime / "dependencies/node/bin/node.exe"
        if runtime.is_absolute() and bundled.is_file():
            return str(bundled)
    raise FileNotFoundError("Node.js runtime unavailable")


def child_python():
    # pythonw has no console. Its console-mode grandchildren (e.g. Git during
    # refresh) would each get a new visible console. Give the entire child tree
    # one invisible console with python.exe + CREATE_NO_WINDOW instead.
    exe = Path(sys.executable)
    return str(exe.with_name("python.exe")) if exe.name.lower() == "pythonw.exe" else sys.executable


def refresh():
    subprocess.run([child_python(), "-B", "tools/workbench.py", "refresh"], cwd=WORKSPACE,
                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                   timeout=120, creationflags=FLAGS)


def validate(files):
    # Execute installed tests against only the three pinned UI inputs, with synthetic data.
    env = dict(os.environ, NODE_PATH=str(WORKSPACE/".tools/project-checks/node_modules"), PYTHONUTF8="1")
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        for name in ("scripts", "drizzle"):
            shutil.copytree(ui.ROOT/name, root/name)
        (root/"worker").mkdir()
        for name in ("worker/handler.js", "package.json"):
            shutil.copyfile(ui.ROOT/name, root/name)
        for name, content in files.items():
            (root/"worker"/name).write_text(content, encoding="utf8", newline="\n")
        ui.compose(root)
        node = node_runtime()
        for cmd in ([child_python(),"-B","-m","unittest","discover","-s",str(WORKSPACE/"tests"),"-p","test_workbench_site.py"],
                    [node,"scripts/test.mjs"], [node,"scripts/test-map.mjs"]):
            subprocess.run(cmd, cwd=root, env=env, check=True, timeout=60, creationflags=FLAGS,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT)


def remote(path, payload=None):
    origin, token = site.credential()
    headers = {"OAI-Sites-Authorization": "Bearer "+token, "Cache-Control":"no-cache"}
    if payload is not None:
        headers.update({"Content-Type":"application/json", "X-Workbench-Release":"1"})
    req = request.Request(origin+path, headers=headers,
                          data=None if payload is None else json.dumps(payload).encode())
    with request.build_opener(site.NoRedirect()).open(req, timeout=15) as response:
        return response.read().decode("utf8") if path == "/" else json.load(response)


def verify_page(page, candidate, digest):
    # Compare all served template bytes, excluding only two dynamic JSON literals.
    for prefix, marker in (("const data = ", "/*DATA*/"), ("const deliveries=", "/*DELIVERY*/")):
        head, tail = page.split(prefix, 1)
        _, end = json.JSONDecoder().raw_decode(tail)
        page = head+prefix+marker+tail[end:]
    expected = candidate.replace("/*BUILD*/", digest)
    if not page.startswith(expected):
        raise ValueError("Hosted template differs from the tested template")
    # The hosting edge sometimes appends its asset loader after the complete document.
    # Never discard bytes inside the document, a second element or any other tail.
    extra = page[len(expected):].strip()
    if extra and not (expected.rstrip().endswith("</html>") and "/cdn-cgi/" in extra
                      and re.fullmatch(r"<script>\(function\(\)\{(?:(?!</?script|<[^\s]).)*</script>", extra, re.S)):
        raise ValueError("Unexpected content following the dashboard")


def promote(tip, candidate, active):
    digest = ui.build_id(candidate)
    if main_tip() != tip:
        raise ValueError("Main advanced while checking")
    result = remote("/release", dict(action="stage", id=active["id"], revision=tip,
                                     template=candidate, digest=digest))
    trial = dict(id=result["id"], revision=tip)
    try:
        current = remote("/version")
        if current["id"] != trial["id"] or current["build"] != digest or current.get("revision") != tip:
            raise ValueError("Unexpected trial")
        verify_page(remote("/"), candidate, digest)
        remote("/release", dict(action="confirm", **trial))
    except Exception:
        # Timed-out or interrupted confirmations also revert at the server after 120 s.
        remote("/release", dict(action="rollback", **trial))
        raise
    final = remote("/version")
    if final.get("state") != "live" or final.get("id") != trial["id"] or final["build"] != digest:
        raise ValueError("Unconfirmed UI release")
    return final


def read_status():
    try:
        return json.loads(STATUS.read_text(encoding="utf8"))
    except (OSError, ValueError):
        return {}


def record(state, **values):
    previous = read_status()
    entry = dict(state=state, **values)
    data = dict(entry, checked=datetime.now(timezone.utc).isoformat())
    if entry != {k:v for k,v in previous.items() if k!="checked"}:
        temp = STATUS.with_suffix(".tmp")
        temp.write_text(json.dumps(data), encoding="utf8")
        temp.replace(STATUS)
    return data


def reconcile():
    values = {}
    try:
        tip = main_tip()
        files = files_at(tip)
        candidate = ui.render(files, "hosted")
        digest = ui.build_id(candidate)
        active = remote("/version")
        values.update(revision=tip, expected=digest, build=active["build"], history=active.get("history", []))
        if active.get("state") == "trial":
            return record("pending", **values)
        if active["build"] == digest and active.get("state") == "live":
            return record("verified", **values)
        if values["history"] and values["history"][0]["state"] == "rollback" and values["history"][0]["revision"] == tip:
            return record("rollback", **values)
        validate(files)
        live = promote(tip, candidate, active)
        values.update(build=live["build"], history=live["history"])
        return record("verified", **values)
    except Exception as exc:
        # Never copy HTTP bodies, credentials, raw commands or checkout paths into status.
        reason = "NodeUnavailable" if isinstance(exc, FileNotFoundError) and str(exc) == "Node.js runtime unavailable" else type(exc).__name__
        return record("failed", error=reason, **values)


def checkout_signal():
    # Local main can fast-forward just before git push. Watch origin/main too so
    # the completed push wakes the publisher even if the first poll ran early.
    return git("for-each-ref", "--format=%(refname) %(objectname)",
               "refs/heads/main", "refs/remotes/origin/main").strip()


def watch():
    # Independent of the snapshot loop so an offline GitHub or a slow check cannot stall sync.
    last, due = None, 0
    while True:
        try:
            head = checkout_signal()
            if head != last or time.monotonic() >= due:
                previous = read_status()
                result = reconcile()
                last = head
                due = time.monotonic() + (300 if result["state"] == "verified" else 90)
                if any(previous.get(k) != result.get(k) for k in ("state","expected","build","history")):
                    refresh()
        except Exception:
            pass
        time.sleep(15)


if __name__ == "__main__":
    result = reconcile()
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result["state"] == "verified" else 1)
