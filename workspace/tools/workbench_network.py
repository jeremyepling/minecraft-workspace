"""Owner-only, allowlisted repository and delivery facts. No paths or raw log text."""
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import uuid

ACTIVE = {"RUNNING", "WAITING", "QUEUED"}
STATES = ACTIVE | {"PASS", "FAIL", "BLOCKED", "INTERRUPTED", "SUPERSEDED", "CANCELLED"}
SHORT = re.compile(r"[0-9a-f]{40}")
VERSION = re.compile(r"\d+(?:\.\d+){1,4}(?:[-+][a-zA-Z0-9.]+)?")
PACK_TOOLS = ("modpack-toolkit", "quest-atlas")


def live_jobs(db, fallback):
    if not db.is_file():
        return fallback
    try:
        connection = sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=.2)
        try:
            return [dict(json.loads(detail), state=state) for detail, state in connection.execute(
                "SELECT detail,state FROM queue ORDER BY rowid DESC")]
        finally:
            connection.close()
    except (sqlite3.Error, ValueError):
        return fallback


def stamp(job):
    for field in ("completed", "started", "dispatched", "queued"):
        try:
            return datetime.fromisoformat(job[field]).isoformat()
        except (TypeError, ValueError, KeyError):
            continue


def summary(job):
    spec = job["spec"]
    rev = spec.get("revision", "")
    return dict(state=job["state"] if job["state"] in STATES else "UNKNOWN",
                revision=rev if SHORT.fullmatch(rev) else None,
                scope="Project" if job["kind"] == "project" else
                "Full" if spec.get("scope") == "Full" else "Iterate",
                count=len(spec.get("targets", [])), at=stamp(job))


def observe_ci(mod, revision):
    """One bounded observation, outside merge, snapshot and release processing."""
    import workbench as wb
    project = wb.catalog()[0].get(mod)
    if not project or not SHORT.fullmatch(revision):
        raise ValueError("Expected a registered project and full Git SHA")
    repository = project["repository"]
    repo = repository.split("/")[-1]
    try:
        raw = subprocess.check_output(
            ["gh", "run", "list", "--repo", repository, "--commit", revision, "--limit", "100",
             "--json", "headSha,status,conclusion,databaseId"],
            timeout=20, stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            env=dict(os.environ, GH_PROMPT_DISABLED="1", GIT_TERMINAL_PROMPT="0"))
        runs = [r for r in json.loads(raw) if r["headSha"] == revision]
    except (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError) as exc:
        raise ValueError("Cannot read GitHub Actions. Preserved prior observations.") from exc
    if runs:
        path = wb.HOME / "evidence/workbench/hosted" / f"ci-{repo}-{revision}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix("." + uuid.uuid4().hex + ".tmp")
        try:
            temp.write_text(json.dumps(runs), encoding="utf-8")
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)
    return dict(mod=mod, revision=revision, runs=len(runs), ci=github(wb.HOME, repo, revision))


def github(workspace, repo, revision):
    # Bounded background checks write only local, timestamped observations.
    files = (workspace/"evidence/workbench").glob("*/ci-" + repo + "-" + revision + ".json")
    latest = None
    for path in files:
        try:
            runs = [r for r in json.loads(path.read_text(encoding="utf-8-sig"))
                    if r.get("headSha") == revision]
            if not runs:
                continue
            failures = [r for r in runs if r.get("conclusion") in ("failure","timed_out","action_required")]
            state = ("Failed" if failures else "Pending" if any(r.get("status") != "completed" for r in runs)
                     else "Passed" if all(r.get("conclusion") == "success" for r in runs) else "Incomplete")
            observed = path.stat().st_mtime_ns
            if latest is None or observed > latest[0]:
                ids = [r["databaseId"] for r in failures if isinstance(r.get("databaseId"), int)]
                latest = observed, dict(state=state, observed=observed // 1_000_000_000, failedRuns=ids)
        except (ValueError, TypeError, OSError, AttributeError):
            continue
    return latest[1] if latest else None


def deployed(jar):
    name = jar.get("name", "")
    if not re.fullmatch(r"[a-z0-9_.-]+-1\.21\.1-neoforge-[a-zA-Z0-9.+-]+\.jar", name):
        return None
    if not os.environ.get("APPDATA"):
        return None
    file = Path(os.environ["APPDATA"]) / "ModrinthApp/profiles/1.21.1 NeoForge/mods" / name
    try:
        with file.open("rb") as f:
            return "Matches" if hashlib.file_digest(f, "sha512").hexdigest() == jar["sha512"] else "Different"
    except (KeyError, OSError):
        return None


def pins(path, revision, projects):
    def read(name):
        return json.loads(subprocess.check_output(["git","show",revision+":riverside/"+name],
                                                 cwd=path, stderr=subprocess.DEVNULL, timeout=4,
                                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)))
    result = {}
    try:
        manifest = read("pack.json")
        for p in projects:
            if p["kind"] not in ("mod", "client"):
                continue
            prefix = p["modId"]+"-"+manifest["game"]+"-"+manifest["loader"].split("-")[0]+"-"
            versions = [m["name"][len(prefix):-4] for m in manifest["mods"]
                        if m["name"].startswith(prefix) and m["name"].endswith(".jar")]
            if len(versions) == 1 and VERSION.fullmatch(versions[0]):
                result[p["key"]] = versions[0]
        for key, commit in read("toolchain.json").items():
            if key == "factory-field-guide":  # Archived manifests
                key = "quest-atlas"
            if key in PACK_TOOLS and SHORT.fullmatch(commit):
                result[key] = commit[:8]
    except (OSError, KeyError, TypeError, AttributeError, ValueError, subprocess.SubprocessError):
        pass
    return result


def network(data, home):
    workspace = home.parent
    projects = json.loads((workspace/"ecosystem.json").read_text(encoding="utf-8-sig"))["projects"]
    jobs = live_jobs(home/"history.sqlite3", data.get("queue", []))
    nodes, links, history = [], [], []
    delivery_update = 0
    for project in projects:
        mod = project["key"]
        value = data["revisions"].get(mod, "")
        revision = value.removesuffix("+dirty")
        dirty = value.endswith("+dirty")
        revision = revision if SHORT.fullmatch(revision) else None
        path = workspace.parent / project["checkout"]
        node = dict(mod=mod, revision=revision, dirty=dirty, branch=project["branch"])
        nodes.append(node)
        if not revision:
            continue
        if project["kind"] == "mod":
            links.append(["minecraft-toolkit",mod,"Embeds Java"])
        if mod == "riverside":
            for key, version in pins(path, revision, projects).items():
                links.append([key,mod,version])
        if mod == "minecraft-workspace":
            import workbench_dashboard as ui
            try:
                node["expected"] = ui.build_id(ui.render(ui.sources(workspace/"dashboard"), "hosted"))
            except (OSError, ValueError):
                node["expected"] = None
            try:
                status_file = home/"ui-deploy.json"
                deployment = json.loads(status_file.read_text(encoding="utf8"))
                delivery_update = status_file.stat().st_mtime_ns // 1000
                for item in deployment.get("history", [])[:8]:
                    if (isinstance(item, dict) and SHORT.fullmatch(str(item.get("revision")))
                            and item.get("state") in ("trial","live","rollback") and isinstance(item.get("at"),int)):
                        history.append({k:item[k] for k in ("revision","at","state")})
                node["hosted"] = deployment["build"] if re.fullmatch("[0-9a-f]{16}", deployment.get("build","")) else None
                node["installed"] = node["expected"]
                if re.fullmatch("[0-9a-f]{16}", deployment.get("expected","")):
                    node["expected"] = deployment["expected"]
                # A local install may precede the watcher seeing the completed push.
                # Never let an older receipt conceal that the new UI has not arrived.
                if (node["installed"] and node["installed"] != node["expected"] and
                        deployment.get("revision") != revision and node["hosted"] == node["expected"]):
                    node["expected"] = node["installed"]
                node["delivery"] = deployment["state"] if deployment["state"] in ("verified","failed","rollback","pending") else None
            except (OSError, TypeError, KeyError, ValueError):
                pass
        repo = project["repository"].split("/")[-1]
        node["ci"] = github(workspace, repo, revision)
        matching = [j for j in jobs if j["mod"] == mod and j["kind"] in ("parity","project")]
        node["active"] = [summary(j) for j in matching if j["state"] in ACTIVE][:12]
        checked = next((j for j in matching if j["spec"].get("revision") == revision
                        and not j["spec"].get("dirty") and j["state"] != "CANCELLED"
                        and j["spec"].get("scope") == "Full"), None)
        if checked:
            node["check"] = summary(checked)
            if checked["state"] == "PASS" and not dirty:
                jar = checked.get("artifacts", {}).get("1.21.1-neoforge")
                if jar:
                    node["profile"] = deployed(jar)
    # A finished feature job leaves the active list even if it never matched main.
    # Advance the snapshot for that transition so a stale running card cannot persist.
    latest = max((int(datetime.fromisoformat(t).timestamp() * 1_000_000)
                  for job in jobs if (t := stamp(job))), default=0)
    for node in nodes:
        if node.get("ci"):
            latest = max(latest, node["ci"]["observed"] * 1_000_000)
    return dict(nodes=nodes, links=links, history=history, observedVersion=max(delivery_update, latest))
