"""Send the latest reduced Workbench snapshot to the owner's private ChatGPT Site."""
import argparse
import ctypes
from datetime import datetime, timezone
import getpass
import json
import os
from pathlib import Path
import re
import time
from urllib import request
from urllib.error import HTTPError

HOME = Path(__file__).resolve().parents[1] / ".workbench"
CREDENTIAL = "Minecraft Workbench private Site"
FEATURE = "id mod branch stage title acceptance tasks ask note owner thread scope stamp revision"
BRANCH = "mod branch base tip target status local origin dirty landed recovered"
RELEASE = "mod branch version revision status blocked pending"


def clean(value):
    if isinstance(value, list):
        return [clean(item) for item in value if isinstance(item, str)]
    if isinstance(value, str):
        # Exclude whole free-text fields with host paths, credential-like text or commands.
        if re.search(r"(?i)(?:minecraft-workbench:|[a-z]:[\\/]|\\\\|file:|/users/|/home/|/mnt/|bearer\s|"
                     r"password\s*[:=]|secret\s*[:=]|token\s*[:=]|sk-[a-z0-9_-]{15}|"
                     r"gh[pousr]_|github_pat_|-----BEGIN |(?:powershell|pwsh|cmd)\.exe)", value):
            return "[Local details omitted]"
        return value[:1800]
    return value if isinstance(value, (bool, int)) else None


def project(data):
    def pick(item, fields):
        return {k: clean(item[k]) for k in fields.split() if k in item}

    result = dict(version=data["version"], asOf=data["asOf"])
    for name, fields in (("features", FEATURE), ("decisions", FEATURE), ("branches", BRANCH)):
        result[name] = [pick(row, fields) for row in data[name]]
    # Share only display flags. Planning metadata and the register stay on this PC.
    plan = data.get("coordinator") or {}
    groups = {name: {(f["mod"], f["branch"]) for f in plan.get(name, [])}
              for name in ("ready", "waiting")}
    for source, row in zip(data["features"], result["features"]):
        key = (source.get("mod"), source.get("branch"))
        if key in groups["ready"]:
            row["suggested"] = True
        elif key in groups["waiting"]:
            row["waiting"] = True
        if source.get("monitoring") is True:
            row["monitoring"] = True
        if source.get("lane") == "parked":
            row["parked"] = True
    # All launch references and station plans stay local.
    result["releases"] = [
        dict(pick(row, RELEASE), gates={name: pick(gate, "status reason")
                                        for name, gate in row["gates"].items()})
        for row in data["releases"]]
    return result


def snapshot():
    page = (HOME / "index.html").read_text(encoding="utf-8")
    data, _ = json.JSONDecoder().raw_decode(page.split("const data = ", 1)[1])
    from workbench_network import network
    data.pop("general", None)  # Exclude local projects before constructing either hosted payload.
    result = project(data)
    result["network"] = network(data, HOME)
    # Keep the dashboard timestamp intact. Later queue transitions advance the hosted version.
    result["dashboardVersion"] = result["version"]
    result["version"] = max(result["version"], result["network"]["observedVersion"])
    return result


def credential(origin=None):
    """Windows Credential Manager, persisted for this user on this machine only."""
    from ctypes import wintypes as win

    class Credential(ctypes.Structure):
        _fields_ = [("flags", win.DWORD), ("type", win.DWORD), ("name", win.LPWSTR),
                    ("comment", win.LPWSTR), ("modified", win.FILETIME), ("size", win.DWORD),
                    ("blob", win.LPVOID), ("persist", win.DWORD), ("count", win.DWORD),
                    ("attrs", win.LPVOID), ("alias", win.LPWSTR), ("user", win.LPWSTR)]

    api = ctypes.WinDLL("advapi32", use_last_error=True)
    if origin:
        validate_origin(origin)
        token = getpass.getpass("Private Site credential (hidden): ").encode("utf-16-le")
        if not token:
            raise ValueError("Missing service credential")
        blob = ctypes.create_string_buffer(token)
        item = Credential(type=1, name=CREDENTIAL, size=len(token), blob=ctypes.addressof(blob),
                          persist=2, user=origin)
        if not api.CredWriteW(ctypes.byref(item), 0):
            raise ctypes.WinError(ctypes.get_last_error())
    ptr = ctypes.POINTER(Credential)()
    if not api.CredReadW(CREDENTIAL, 1, 0, ctypes.byref(ptr)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        item = ptr.contents
        validate_origin(item.user)
        return item.user, ctypes.string_at(item.blob, item.size).decode("utf-16-le")
    finally:
        api.CredFree(ptr)


def validate_origin(origin):
    if not re.fullmatch(r"https://(?:[a-z0-9-]+\.)+chatgpt\.site", origin):
        raise ValueError("Use a ChatGPT Site origin without a path")


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def upload(data):
    origin, token = credential()
    client = request.build_opener(NoRedirect())
    headers = {"OAI-Sites-Authorization": "Bearer " + token, "X-Workbench-Sync": "1",
               "Content-Type": "application/json"}
    for path, body in (("/sync", json.dumps(data).encode()), ("/version", None)):
        req = request.Request(origin + path, data=body, headers=headers)
        with client.open(req, timeout=15) as response:
            remote = json.load(response)
            if remote["version"] < data["version"]:
                raise ValueError("Older snapshot returned")
    return remote


def health(data, remote=None):
    if remote is None:
        origin, token = credential()
        req = request.Request(origin + "/version", headers={"OAI-Sites-Authorization": "Bearer " + token})
        with request.build_opener(NoRedirect()).open(req, timeout=15) as response:
            remote = json.load(response)
    node = next((n for n in data["network"]["nodes"] if n["mod"] == "minecraft-workspace"), {})
    local = node.get("expected")
    return dict(version=data["version"], hosted=remote["version"], build=remote.get("build"),
                revision=remote.get("revision"), release=remote.get("state"),
                publisher=node.get("delivery"), installed=node.get("installed"),
                state="synced" if remote["version"] >= data["version"] else "behind",
                deployment="unknown" if not local or not remote.get("build") else
                           "matched" if local == remote["build"] else "different")


def sync():
    data = snapshot()
    upload(data)
    return data["version"]


def practice_watch():
    """One environment at a time. Coalesce rapid handoffs and catch up after missed ticks."""
    import subprocess
    import sys
    program = Path(sys.executable).with_name("python.exe")
    script = Path(__file__).with_name("workbench_practice.py")
    while True:
        try:
            with (HOME / "practice.log").open("ab") as log:
                subprocess.run([str(program), "-B", str(script), "refresh", "--scheduled"],
                               stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                               creationflags=subprocess.CREATE_NO_WINDOW)
        except OSError:
            pass
        time.sleep(180)


def watch():
    import threading
    import workbench_deploy
    threading.Thread(target=workbench_deploy.watch, name="workbench-ui", daemon=True).start()
    threading.Thread(target=practice_watch, name="practice-worlds", daemon=True).start()
    sent = last_version = last_promotions = None
    poll_at = 0
    delay = 5
    while True:
        try:
            marker = (HOME / "version.css").read_text(encoding="ascii")
            state = (marker, *(p.stat().st_mtime_ns if p.exists() else 0 for p in
                               (HOME/"history.sqlite3", HOME/"history.sqlite3-wal", HOME/"ui-deploy.json")))
            if sent == state and time.monotonic() < poll_at:
                time.sleep(5)
                continue
            data = snapshot()
            # A checkout can advance or become dirty without changing any dashboard or JAR timestamp.
            promotions = [(n.get("promotion"), n.get("pipeline"), n.get("night"))
                          for n in data["network"]["nodes"]]
            if last_version is not None and data["version"] <= last_version:
                data["version"] = last_version
                if promotions != last_promotions:
                    data["version"] = max(last_version + 1, time.time_ns() // 1000)
            if last_version != data["version"]:
                status = health(data, upload(data))
                last_version, last_promotions = data["version"], promotions
            elif time.monotonic() >= poll_at:
                status = health(data)
                if status["state"] == "behind":
                    status = health(data, upload(data))
            else:
                sent = state
                time.sleep(5)
                continue
            sent = state
            poll_at = time.monotonic() + 300
            delay = 5
        except Exception as exc:
            status = {"state": "retrying", "error": type(exc).__name__}
            if isinstance(exc, HTTPError):
                status["http"] = exc.code
            delay = min(300, delay * 2)
        status["checked"] = datetime.now(timezone.utc).isoformat()
        try:
            (HOME / "site-sync.json").write_text(json.dumps(status), encoding="utf-8")
        except OSError:
            pass
        time.sleep(delay)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--configure", metavar="HTTPS_ORIGIN")
    group.add_argument("--watch", action="store_true")
    group.add_argument("--status", action="store_true")
    args = parser.parse_args()
    if args.configure:
        if os.name != "nt" or not os.isatty(0):
            parser.error("Configure from an interactive Windows terminal")
        credential(args.configure)
        print("Saved private Site access in Windows Credential Manager")
    elif args.status:
        record = health(snapshot())
        print(json.dumps(record, indent=2))
        if (record["state"] != "synced" or record["deployment"] != "matched"
                or record.get("publisher") != "verified" or record.get("release") != "live"):
            raise SystemExit(1)
    elif args.watch:
        watch()
    else:
        print("Verified hosted snapshot", sync())
