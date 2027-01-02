"""Owner-only, allowlisted repository and delivery facts. No paths or raw log text."""
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import tomllib
import uuid
from zipfile import BadZipFile, ZipFile

import workbench_preview as preview_builds
from playtest.riverside_delivery import GAME, IDS as GAMEPLAY_IDS, NAME as RIVERSIDE_NAME

ACTIVE = {"RUNNING", "WAITING", "QUEUED"}
STATES = ACTIVE | {"PASS", "FAIL", "BLOCKED", "INTERRUPTED", "SUPERSEDED", "INCOMPLETE", "OPEN"}
SHORT = re.compile(r"[0-9a-f]{40}")
VERSION = re.compile(r"\d+(?:\.\d+){1,4}(?:[-+][a-zA-Z0-9.]+)?")
PACK_TOOLS = ("modpack-toolkit", "quest-atlas")
PROMOTION_STATES = ("current", "queued", "verifying", "blocked", "waiting", "installed", "paused")
PROMOTION_DIAGNOSES = {
    "verification-failed": "Riverside verification failed.",
    "delivery-failed": "Installation of the verified pack failed.",
    "unproven": "Verification evidence is incomplete.",
    "profile-busy": "Waiting for the Riverside client to close.",
    "needs-review": "The promotion needs local review.",
    "baseline-match": "The installed pack reproduced the same failure.",
    "candidate-only": "The candidate failed and the installed pack passed.",
    "baseline-different": "The installed pack failed for a different reason.",
    "source-unavailable": "The published main revision could not be read.",
}


def version_field(value):
    return value if isinstance(value, str) and len(value) <= 48 and VERSION.fullmatch(value) else None


def development(path, branch):
    """Use the last fetched published ref when the watcher has no observation."""
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=path, stderr=subprocess.DEVNULL, timeout=4,
                                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))

    try:
        revision = git("rev-parse", "--verify", "refs/remotes/origin/" + branch).decode().strip()
        if not SHORT.fullmatch(revision):
            return {}
        if path.name == "brine":
            versions = [git("show", revision + ":pack-client/version.txt").decode().strip()]
        else:
            properties = git("show", revision + ":gradle.properties").decode()
            versions = re.findall(r"(?m)^mod_version[ \t]*=[ \t]*([^\s]+)[ \t]*\r?$", properties)
        if len(versions) == 1 and (version := version_field(versions[0])):
            return dict(version=version, revision=revision)
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return {}


def riverside_profile(launcher):
    """Resolve the registered name even if the on-disk instance folder uses an old release name."""
    try:
        database = (launcher / "app.db").resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(database, uri=True, timeout=.2)) as con:
            rows = con.execute("""SELECT i.path, s.game_version, s.loader FROM instances i
                    JOIN instance_content_sets s ON s.id=i.applied_content_set_id
                    WHERE i.name=? AND i.install_stage='installed'""", (RIVERSIDE_NAME,)).fetchall()
        if len(rows) == 1:
            name, game, loader = rows[0]
            if name and Path(name).name == name and (game, loader) == (GAME, "neoforge"):
                return launcher / "profiles" / name
    except (OSError, sqlite3.Error, ValueError):
        pass
    return None


def installed(profile):
    """Read identity and bytes together. Never reuse a checksum by name, size or timestamp."""
    if profile is None:
        return {}, 0
    matches = {mod: [] for mod in GAMEPLAY_IDS}
    try:
        mods = profile / "mods"
        journal = profile / "install-journal.json"
        if mods.resolve() != profile.parent.resolve() / profile.name / "mods" or journal.exists():
            return {}, 0
        started = mods.stat().st_mtime_ns
        latest = started
        for path in mods.iterdir():
            if path.suffix.lower() != ".jar":
                continue
            if path.is_symlink() or not path.is_file():
                return {}, 0
            with path.open("rb") as stream:
                before = os.fstat(stream.fileno())
                with ZipFile(stream) as jar:
                    try:
                        entry = jar.getinfo("META-INF/neoforge.mods.toml")
                    except KeyError:
                        continue
                    if entry.file_size > 256 * 1024:
                        return {}, 0
                    metadata = tomllib.loads(jar.read(entry).decode("utf-8-sig"))
                for mod in metadata.get("mods", []):
                    key = mod.get("modId")
                    if key in matches:
                        row = dict(version=version_field(mod.get("version")))
                        stream.seek(0)
                        row["sha512"] = hashlib.file_digest(stream, "sha512").hexdigest()
                        stream.seek(0)
                        row["sha256"] = hashlib.file_digest(stream, "sha256").hexdigest()
                        matches[key].append(row)
                        latest = max(latest, before.st_mtime_ns)
                after = path.stat()
                if (not os.path.samestat(before, after) or before.st_size != after.st_size
                        or before.st_mtime_ns != after.st_mtime_ns):
                    return {}, 0
        if started == mods.stat().st_mtime_ns and not journal.exists():
            return {mod: found[0] if len(found) == 1 else dict(issue="duplicate" if found else "missing")
                    for mod, found in matches.items()}, latest // 1000
    except (OSError, ValueError, RuntimeError, TypeError, AttributeError, BadZipFile):
        pass
    return {}, 0


def promotion_inputs():
    roaming = Path(os.environ.get("APPDATA", Path.home() / "AppData/Roaming")) / "ModrinthApp"
    launcher = Path(os.environ.get("MODRINTH_HOME") or roaming)
    profiles = Path(os.environ.get("PLAYTEST_PROFILES_DIR") or roaming / "profiles")
    preview, preview_stamp = installed(profiles / f"{GAME} NeoForge")
    riverside, riverside_stamp = installed(riverside_profile(launcher))
    records, recorded = {}, 0
    if home := os.environ.get("LOCALAPPDATA"):
        path = Path(home) / "Riverside/gameplay-updates/promotions.json"
        try:
            with path.open(encoding="utf8") as source:
                data = json.load(source)
                recorded = os.fstat(source.fileno()).st_mtime_ns // 1000
            if isinstance(data, dict):
                records = data
        except (OSError, ValueError):
            pass
    return records, preview, riverside, max(recorded, preview_stamp, riverside_stamp)


def promotion(record, preview, riverside, path, branch):
    record = record if isinstance(record, dict) else {}
    release, revision, state = version_field(record.get("version")), record.get("revision"), record.get("state")
    latest = (dict(version=release, revision=revision) if release and isinstance(revision, str) and
              SHORT.fullmatch(revision) else development(path, branch))
    result = dict(development=latest, preview=preview, riverside=riverside,
                  state=state if state in PROMOTION_STATES else "unknown")
    diagnosis = record.get("diagnosis")
    if isinstance(diagnosis, str) and diagnosis in PROMOTION_DIAGNOSES:
        result["diagnosis"] = PROMOTION_DIAGNOSES[diagnosis]
    elif state == "blocked":
        result["diagnosis"] = "Promotion is blocked. Review the local watcher report."
    if state == "blocked" and record.get("failure") == "create-submarine-disconnect":
        result["diagnosis"] += " Create Deep Seas failed during disconnect."
    retry = record.get("retryAfter")
    if state == "blocked" and type(retry) in (int, float) and 0 < retry < 4_102_444_800:
        result["retryAfter"] = int(retry)
    return result


def live_checks(db, data):
    fallback = {key: data.get(key, default) for key, default in
                (("queue", []), ("jobs", []), ("directJars", {}))}
    if not db.is_file():
        return fallback
    from workbench import parity_data, rows

    try:
        with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=.2)) as con:
            con.row_factory = sqlite3.Row
            con.execute("BEGIN")
            return dict(parity_data(con), nightly=next(rows(con, "nightly"), {}))
    except (sqlite3.Error, ValueError):
        return fallback


def stamp(job, fields=("completed", "started", "dispatched", "queued", "stamp")):
    for field in fields:
        try:
            value = datetime.fromisoformat(job[field])
            return (value if value.tzinfo else value.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)
        except (TypeError, ValueError, KeyError):
            continue


def summary(job, *, direct=False, current=True):
    spec = job["spec"]
    rev, targets, recorded = spec.get("revision", ""), spec.get("targets", []), stamp(job)
    return dict(state=job["state"] if job["state"] in STATES else "UNKNOWN",
                revision=rev if SHORT.fullmatch(rev) else None,
                scope="Project" if job["kind"] == "project" else
                "Full" if spec.get("scope") == "Full" else "Iterate",
                count=len(targets), at=recorded.isoformat() if recorded else None,
                source="Direct" if direct else "Queue", current=current,
                target=targets[0] if len(targets) == 1 and isinstance(targets[0], str)
                and re.fullmatch(r"\d+(?:\.\d+){1,3}-(?:fabric|neoforge)", targets[0]) else None)


def local_checks(node, jobs, runs, jars):
    """Use exact clean inputs. Keep pending work and results in distinct rows."""
    revision = node["revision"]
    linked = {}
    for run in runs:  # Newest start first, including retries of a queue job.
        if run.get("queueId"):
            linked.setdefault(run["queueId"], run)

    def exact(spec):
        return spec.get("revision") == revision and not spec.get("dirty")

    def parity_state(run, spec):
        if not run or not exact(run) or any(run[k] != spec.get(k) for k in ("scope", "targets")):
            return "INCOMPLETE"
        if run["local"]:
            return "SUPERSEDED"
        if run["outcome"] == "PASS":
            counts = run["counts"]
            if not counts or set(counts) != set(run["targets"]) or any(type(n) is not int or n <= 0 for n in counts.values()):
                return "INCOMPLETE"
        return run["outcome"]

    results, active = [], []
    for job in jobs:
        spec, state = job["spec"], job["state"]
        if state in ACTIVE:
            active.append(summary(job, current=exact(spec)))
        elif state != "CANCELLED" and exact(spec):
            run = linked.get(job.get("id")) if job["kind"] == "parity" else None
            if state == "PASS":
                if job["kind"] == "parity":
                    state = parity_state(run, spec)
                elif not job.get("projectChecks") or job["projectChecks"] != spec.get("targets"):
                    state = "INCOMPLETE"
            if state == "OPEN":
                state = "INCOMPLETE"
            started = (run and stamp(run, ("stamp",))) or stamp(job, ("started", "dispatched", "queued", "completed"))
            results.append((started, summary(dict(job, state=state)), job.get("artifacts", {})))

    for run in runs:
        if run.get("queueId") or not exact(run):
            continue
        state = parity_state(run, run)
        item = summary(dict(run, spec=run, state=state, kind="parity"), direct=True)
        if state == "OPEN":
            active.append(item)
        else:
            results.append((stamp(run, ("stamp",)), item, jars.get(run["id"], {})))

    active.sort(key=lambda item: (item["current"], item["at"] or ""), reverse=True)
    node["active"] = active[:12]
    latest = {}
    for started, item, artifacts in sorted(results, key=lambda row: row[0] or datetime.min.replace(tzinfo=timezone.utc), reverse=True):
        key = "focused" if item["scope"] == "Iterate" else "check"
        latest.setdefault(key, (started, item, artifacts))
    for key, (_, item, _) in latest.items():
        node[key] = item
    if "focused" in latest:
        node["focused"]["latest"] = next(iter(latest)) == "focused"
    if "promotion" not in node and "check" in latest and node["check"]["state"] == "PASS" and not node["dirty"]:
        jar = latest["check"][2].get("1.21.1-neoforge")
        if jar:
            node["profile"] = deployed(jar)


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


def review_comparison(comparison, data, mod, mod_id):
    """Only the current enrolled review is relevant. Do not visit or prepare the world."""
    for feature in data.get("features", []):
        if feature.get("mod") != mod or not (key := (feature.get("playtest") or {}).get("key")):
            continue
        row = data.get("isolatedReviews", {}).get(key)
        if not row or row["mod"] != mod or row["branch"] != feature["branch"] or row["feature"] != feature["id"]:
            continue
        review = dict(branch=row["branch"], revision=row["revision"], state="stale")
        comparison.setdefault("reviews", []).append(review)
        branch = next((b for b in comparison["branches"] if b["branch"] == row["branch"]), {})
        if (branch.get("revision") != row["revision"] or branch.get("state") == "dirty"
                or row["digest"] not in branch.get("hashes", [])):
            continue
        import practice_profiles as profiles
        try:
            with profiles.db() as con:
                profile, _ = profiles.instance(con, row)
            jars, _ = installed(profile)
            jar = jars.get(mod_id, {})
            if jar.get("sha512") == row["digest"]:
                review.update(state="match", version=jar.get("version"), sha512=row["digest"])
            else:
                review.update(state=jar.get("issue", "different" if jar else "unavailable"))
        except (OSError, ValueError, sqlite3.Error, profiles.pt.Refused):
            review.update(state="unavailable")


def network(data, home, *, local=False):
    workspace = home.parent
    projects = json.loads((workspace/"ecosystem.json").read_text(encoding="utf-8-sig"))["projects"]
    evidence = live_checks(home/"history.sqlite3", data)
    jobs, runs = evidence["queue"], evidence["jobs"]
    records, preview, riverside, promotion_update = ({}, {}, {}, 0)
    if any(p.get("modId") in GAMEPLAY_IDS for p in projects):
        records, preview, riverside, promotion_update = promotion_inputs()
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
        mod_id = project.get("modId")
        if mod_id in GAMEPLAY_IDS:
            jar = preview.get(mod_id, dict(issue="unavailable"))
            pack_jar = riverside.get(mod_id, dict(issue="unavailable"))
            node["promotion"] = promotion(records.get(mod_id), jar.get("version"),
                                          pack_jar.get("version"), path, project["branch"])
            comparisons = preview_builds.compare_profiles(
                home, project, dict(comparison=jar, riversideComparison=pack_jar), evidence, local=local)
            node["promotion"].update(comparisons)
            comparison = comparisons["comparison"]
            # Hosted polls may read an older dashboard. Bind the remaining checks to the same live main.
            if current := comparison["main"].get("revision"):
                revision = node["revision"] = current
                node["dirty"] = (comparison["main"].get("state") == "dirty" if local
                                 else comparison["main"].get("dirty", False))
            if local:
                review_comparison(comparison, data, mod, mod_id)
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
        if re.fullmatch(r"jeremyepling/[A-Za-z0-9_.-]+", project["repository"]):
            node["repository"] = project["repository"]
        local_checks(node, [j for j in jobs if j["mod"] == mod and j["kind"] in ("parity", "project")],
                     [r for r in runs if r["mod"] == mod], evidence["directJars"])
        if any(f.get("mod") == mod and f.get("stage") == "done" and f.get("landed") == revision and f.get("note")
               for f in data.get("features", [])):
            node["featureNote"] = True
    import workbench_delivery
    workbench_delivery.enrich(home, projects, nodes, riverside, evidence, local)
    # A finished feature job leaves the active list even if it never matched main.
    # Advance the snapshot for that transition so a stale running card cannot persist.
    latest = max((int(t.timestamp() * 1_000_000) for job in (*jobs, *runs) if (t := stamp(job))), default=0)
    for node in nodes:
        if node.get("ci"):
            latest = max(latest, node["ci"]["observed"] * 1_000_000)
    return dict(nodes=nodes, links=links, history=history,
                observedVersion=max(delivery_update, latest, promotion_update))
