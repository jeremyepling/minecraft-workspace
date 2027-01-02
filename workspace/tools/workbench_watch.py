"""Revision watch for the installed standalone main checkouts. No shell command input."""
import contextlib
from functools import lru_cache
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import uuid

import workbench as wb
import workbench_analysis as analysis
from workbench_maintenance import SCENARIOS
import workbench_queue as queue

ERRORS = (ValueError, KeyError, OSError, sqlite3.Error, subprocess.SubprocessError)
STEPS = ["full", "explore", "multiplayer", "station", "two-player"]
FRENCHIES = ["full", "explore", "endurance"]
SEED = 20261220
RUNS = 16


def register(sub, extra):
    cli = sub.add_parser("watch", help="Preview automatic main checks or run the headless suite")
    cli.add_argument("--mod", choices=sorted(SCENARIOS))
    cli.add_argument("--run", action="store_true")
    cli.add_argument("--offline", action="store_true", help="Use the Gradle dependency cache")
    cli.add_argument("--full", action="store_true", help="Request the entire release suite instead of change selection")
    cli.add_argument("--retry", action="store_true", help="Retry a blocked or interrupted attempt")
    extra["watch"] = watch


def history(mod):
    if wb.DB.exists():
        with wb.database(readonly=True) as con:
            for row in wb.rows(con, "watch"):
                if row["mod"] == mod:
                    yield row


def empty(mod, revision, status, *gaps):
    return dict(mod=mod, revision=revision, status=status, planned=[], completed=[], gaps=list(gaps), evidence={})


def primary(mod, offline=False):
    spec = queue.build_spec(mod, "main", "Full", offline)
    if Path(spec["checkout"]) != (wb.HOME.parent / mod / "main").resolve(strict=True):
        raise ValueError("Expected main in its registered primary checkout")
    if spec["dirty"]:
        raise ValueError("Uncommitted changes in main")
    return spec


def summary(mod, revision=None):
    """Read the latest result only when it still applies. Never refresh or dispatch."""
    if mod not in SCENARIOS:
        raise ValueError("Expected a standalone mod")
    try:
        if revision is None:
            revision = primary(mod)["revision"]
        if revision.endswith("+dirty"):
            return empty(mod, revision, "BLOCKED", "Uncommitted changes in main")
        last = next(history(mod), None)
        if last and last["revision"] == revision:
            if last.get("verified"):
                from workbench_explore import corpus_hash
                current = corpus_hash(SCENARIOS[mod])
                if current and last.get("corpusHash") != current:
                    return empty(mod, revision, "PENDING", "Regression cases changed")
            return last
        return empty(mod, revision, "PENDING" if last else "UNKNOWN")
    except ERRORS as exc:
        return empty(mod, revision, "BLOCKED", str(exc))


def documentation(name):
    return ((name.endswith((".md", ".rst")) and "/" not in name)
            or (name.startswith("docs/") and name.lower().endswith(
                (".md", ".rst", ".gif", ".png", ".jpg", ".jpeg", ".webp", ".mp4", ".webm"))))


def workflow(name):
    return bool(re.fullmatch(r"\.github/workflows/[^/]+\.ya?ml", name))


def reuse_build(item, spec):
    """Skip only the parity step. Compare tracked trees including deleted and renamed inputs."""
    if not wb.DB.exists():
        return
    @lru_cache(None)
    def equivalent(revision):
        if not re.fullmatch("[0-9a-f]{40}", revision):
            return False
        try:
            raw = subprocess.check_output(["git", "-C", spec["checkout"], "diff", "--no-ext-diff",
                "--no-renames", "--name-only", "-z", revision, spec["revision"], "--"],
                stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            paths = raw.decode("utf8").split("\0")
            return all(not p or documentation(p) or workflow(p) for p in paths)
        except (UnicodeError, subprocess.CalledProcessError):
            return False

    step = item["planned"][0]
    requested = dict(spec, targets=item["targets"], scope=step.capitalize())
    with wb.database(readonly=True) as con:
        job = queue.reusable_parity(con, requested, equivalent, "station" in item["planned"])
    if job:
        item["reuse"] = dict(step=step, parityId=job["id"], revision=job["revision"],
                             id=job.get("queueId") or job["id"], equivalent=job["revision"] != spec["revision"])


def version_only(spec, base):
    """Ignore the release workflow's patch bump only if all other properties are identical."""
    def without_version(ref):
        value = wb.ecosystem.git(Path(spec["checkout"]), "show", ref + ":gradle.properties")
        return re.sub(r"(?m)^mod_version\s*=\s*\d+\.\d+\.\d+$", "mod_version", value)
    return without_version(base) == without_version(spec["revision"])


def select_steps(mod, paths):
    """Choose the smallest available guarded runner for each affected behavior."""
    all_steps = FRENCHIES if mod == "frenchies" else STEPS
    if any(p.startswith(("versions/", "gradle/", "src/neoforge/", "src/transfer/")) or
           p.endswith((".gradle", ".gradle.kts")) or p in ("gradle.properties", "gradlew", "gradlew.bat")
           for p in paths):
        return all_steps, "Build, target, provider or loader inputs changed"
    names = "\n".join(paths).lower()
    steps = ["iterate"]
    if re.search({"hammer": "gesture|wheel|input|control|charge",
                  "builders-workshop": "brush|preview|paint|stroke",
                  "frenchies": "pickup|fetch|defer",
                  "florafauna": "transaction|transfer|storage"}[mod], names):
        steps.append("explore")
    persistent = re.search("save|persist|reload|serializ|codec|component|owner|inventory|recover|restart", names)
    if mod == "frenchies":
        if persistent or re.search("courier|mail|parcel|deliver|create|cargo|team", names):
            steps.append("endurance")
    else:
        shared = re.search("multiplayer|player|conflict|journal|history|undo|chamber|menu|mode", names)
        station = re.search({"hammer": "mode|charge|hammeritem", "builders-workshop": "brush|preset",
                             "florafauna": "storage|anchor|husk"}[mod], names)
        if persistent or shared:
            steps.append("multiplayer")
        if persistent or station:
            steps.extend(["station","two-player"])
    if "station" in steps:
        # The restart adapters consume a pinned 26.3 Fabric jar from this very job.
        steps[0] = "full"
        return steps, "Station restarts require a separate 26.3 Fabric runtime in the Full build"
    return steps, f"{wb.ecosystem.ITERATION_TARGET} plus matching headless cases"


def plan(spec, retry, full=False, nightly=False):
    from workbench_explore import corpus_hash
    mod, head = spec["mod"], spec["revision"]
    corpus = corpus_hash(SCENARIOS[mod])
    rows = list(history(mod))
    last = rows[0] if rows else None
    verified = next((r for r in rows if r.get("verified")), None)
    suite = FRENCHIES if mod == "frenchies" else STEPS
    if nightly:
        from workbench_nightly import watch_inputs, previous_attempt
        pin = watch_inputs(spec, corpus)
        if last and not retry:
            prior = previous_attempt(spec, pin, last, suite)
            if prior:
                return prior
    elif last and last["revision"] == head:
        widen = last.get("verified") and ((full and not set(suite).issubset(last.get("completed", [])))
                 or (corpus and last.get("corpusHash") != corpus))
        if not widen and (last.get("verified") or not retry):
            return last
    base = verified["revision"] if verified else None
    diff = analysis.regress(mod, base=base, scope="Full")
    queue.assert_pinned(spec)
    if diff["revision"] != head or diff["dirty"]:
        raise ValueError("Regression plan no longer matches this main checkout")
    paths = set(diff["unmapped"])
    for check in diff["checks"]:
        paths.update(check["triggers"])
    item = empty(mod, head, "PENDING")
    item.update(base=base, comparedTo=diff["base"], targets=spec["targets"], changes=len(paths),
                offline=spec["offline"])
    previous = None
    if last and not last.get("verified"):
        previous = f"Review previous incomplete attempt {last['attempt']} on {last['revision']}."
    item["corpusHash"] = corpus
    needs_cases = corpus and (not verified or verified.get("corpusHash") != corpus)
    item["ignoredPaths"] = sorted(p for p in paths if documentation(p) or workflow(p))
    paths.difference_update(item["ignoredPaths"])
    if base and "gradle.properties" in paths and version_only(spec, base):
        paths.remove("gradle.properties")
        item["ignoredPaths"].append("gradle.properties")
    if nightly:
        item.update(nightlyPin=pin, planned=list(suite), reason="Nightly suite inputs changed")
    elif base and not paths and not full:
        # Preserve the coverage limits of the inherited result.
        item.update(inherited=verified.get("inherited", base), gaps=list(verified["gaps"]),
                    reason="No local build inputs changed", targets=[])
        if needs_cases:
            item.update(planned=["explore"], reason="Regression cases changed")
        if previous:
            item["gaps"].append(previous)
        return item
    elif full or not base:
        item["planned"] = list(suite)
        item["reason"] = "Explicit full suite" if full else "Initial baseline"
    else:
        item["planned"], item["reason"] = select_steps(mod, paths)
    if needs_cases and "explore" not in item["planned"]:
        item["planned"].insert(1, "explore")
    if item["planned"][0] == "iterate":
        item["targets"] = wb.ecosystem.scoped_targets(spec["targets"], "Iterate")
    if nightly:
        from workbench_nightly import reuse_main
        reuse_main(item, spec)
    elif not full and not retry and not previous:
        reuse_build(item, spec)
    item["gaps"] = list(diff["gaps"])
    item["recommendations"] = [dict(runner=c["runner"], fixture=c["fixture"], assertion=c.get("assertion", ""))
                               for c in diff["checks"]]
    if diff.get("ownership", {}).get("required"):
        item["ownership"] = diff["ownership"]
    if previous:
        item["gaps"].append(previous)
    for check in diff["checks"]:
        if check["runner"] != "JUnit":
            item["gaps"].append(f"Review {check['runner']} {check['fixture']} separately.")
    return item


def command(mod, step, source, offline=False):
    if step == "explore":
        return [sys.executable, "-B", str(wb.HOME / "tools/workbench.py"), "explore", SCENARIOS[mod],
                "--seed", str(SEED), "--steps", "128", "--runs", str(RUNS)]
    if step == "multiplayer":
        script, args = "Multiplayer", ["-Mod", mod]
    elif step == "endurance":
        script, args = "Endurance", ["-Ticks", "1600"]
    elif step in ("station", "two-player") and re.fullmatch("[a-f0-9]{32}", source):
        script, args = "Persistence", ["-SourceId", source]
        if step == "two-player":
            args.append("-TwoPlayers")
    else:
        raise ValueError("Unsupported check or missing build ID")
    if offline and step in ("multiplayer", "endurance"):
        args.append("-Offline")
    return ["pwsh", "-NoProfile", "-NonInteractive", "-File", str(wb.HOME / f"Invoke-Workbench{script}.ps1"), *args]


def receipts(item, step, start, log):
    """Require fresh durable receipts from this command, including every generated seed."""
    kind = {"explore": "exploration", "multiplayer": "multiplayer"}.get(step, "restart")
    with wb.database(readonly=True) as con:
        recent = con.execute("SELECT id,detail FROM events WHERE kind=? AND rowid>? ORDER BY rowid", (kind, start))
        records = [dict(json.loads(r["detail"]), id=r["id"]) for r in recent if r["id"] in log]
    return validate_records(item, step, records)


def validate_records(item, step, records):
    if len(records) != (RUNS if step == "explore" else 1):
        raise ValueError(f"Missing or ambiguous {step} receipts")
    for index, row in enumerate(records):
        if (row["mod"] != item["mod"] or row["revision"] != item["revision"] or row["branch"] != "main"
                or row.get("dirty") or row.get("historical") or row["outcome"] != "PASS"):
            raise ValueError(f"Mismatched {step} evidence")
        if step == "explore" and (row["seed"] != SEED + index or row["scenario"] != SCENARIOS[item["mod"]]):
            raise ValueError("Wrong exploration sequence")
        if step == "explore" and item.get("corpusHash") != row.get("corpusHash"):
            raise ValueError("Regression cases changed during exploration")
        if step == "endurance" and (row["scenario"] != "field-day-endurance" or row["ticks"] != 1600):
            raise ValueError("Wrong endurance fixture")
        if step == "multiplayer" and row["scenario"] != "server-gametest":
            raise ValueError("Wrong multiplayer fixture")
        if step in ("station", "two-player") and (row["source"] != item["evidence"][item["planned"][0]]["id"]
                                                 or row["scenario"] != "field-day-" + step):
            raise ValueError("Wrong restart source or scenario")
    return [r["id"] for r in records]


def execute(item, spec, step):
    if step in ("full", "iterate"):
        ((key, state),) = queue.run(build=spec, pinned=bool(item.get('nightlyPin'))).items()
        item["evidence"][step] = dict(id=key, log=str(queue.job_dir(key) / "run.log"))
        if state != "PASS":
            raise ValueError(f"{step} parity {state}")
        return
    path = wb.DATA / "watch" / item["attempt"] / (step + ".log")
    path.parent.mkdir(exist_ok=True, parents=True)
    detail = item["evidence"][step] = dict(log=str(path))
    with wb.database(readonly=True) as con:
        start = con.execute("SELECT coalesce(max(rowid),0) FROM events").fetchone()[0]
    source = item["evidence"].get(item["planned"][0], {}).get("id", "")
    args = command(spec["mod"], step, source, spec["offline"])
    with path.open("xb") as out:
        subprocess.run(args, cwd=wb.HOME, check=True, stdout=out, stderr=subprocess.STDOUT,
                       stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    detail["ids"] = receipts(item, step, start, path.read_text(encoding="utf8", errors="replace"))


def save(item):
    with wb.database() as con:
        wb.append(con, "watch", wb.now(), item)


def prepare(mod, run, retry, offline, full, nightly=False):
    spec = None
    try:
        spec = primary(mod, offline)
        item = plan(spec, retry, full, nightly)
        if not run or item.get("attempt"):
            return item, None
        if item["planned"][:1] == ["iterate"]:
            spec = dict(spec, scope="Iterate", targets=item["targets"])
            queue.assert_pinned(spec)
        item.update(attempt=uuid.uuid4().hex, verified=False)
        if item.get("reuse"):
            step = item["reuse"]["step"]
            item["evidence"][step] = item["reuse"]
            item["completed"].append(step)
        save(item)
    except ERRORS as exc:
        return empty(mod, spec and spec["revision"], "BLOCKED", str(exc)), None
    return item, spec


def execute_plan(pair):
    item, spec = pair
    if spec is None:
        return item
    try:
        for step in item["planned"][len(item["completed"]):]:
            queue.assert_pinned(spec)
            execute(item, spec, step)
            queue.assert_pinned(spec)
            item["completed"].append(step)
            save(item)
        queue.assert_pinned(spec)
        if item.get("nightlyPin"):
            from workbench_nightly import watch_inputs
            from workbench_explore import corpus_hash
            if watch_inputs(spec, corpus_hash(SCENARIOS[item["mod"]])) != item["nightlyPin"]:
                raise ValueError("Nightly runner or fixture changed during checks")
        item.update(status="REVIEW" if item["gaps"] else "PASS", verified=True)
    except ERRORS as exc:
        item.update(status="BLOCKED")
        item["gaps"].append(str(exc))
    save(item)
    return item


def watch(mod=None, run=False, retry=False, offline=False, full=False, nightly=False):
    if mod is not None and mod not in SCENARIOS:
        raise ValueError("Expected a standalone mod")
    mods = [mod] if mod else sorted(SCENARIOS)
    if run:
        wb.DATA.mkdir(exist_ok=True)
    with contextlib.ExitStack() as locks:
        if run:
            for name in sorted(mods):
                if not locks.enter_context(queue.exclusive(wb.DATA / f"watch-{name}.lock")):
                    return dict(items=[empty(m, None, "BLOCKED", f"Another watcher is active for {name}") for m in mods])
        plans = [prepare(m, run, retry, offline, full, nightly) for m in mods]
        builds = [(r, s) for r, s in plans if s and not r["completed"] and r["planned"]
                  and r["planned"][0] in ("iterate", "full")]
        if len(builds) > 1:
            try:
                jobs = queue.run(build=[s for r, s in builds], pinned=nightly)
                for (item, _), (key, state) in zip(builds, jobs.items(), strict=True):
                    step = item["planned"][0]
                    item["evidence"][step] = dict(id=key, log=str(queue.job_dir(key) / "run.log"))
                    if state == "PASS":
                        item["completed"].append(step)
                    else:
                        item.update(status="BLOCKED")
                        item["gaps"].append(f"{step} parity {state}")
                    save(item)
            except ERRORS as exc:
                for item, _ in builds:
                    item.update(status="BLOCKED")
                    item["gaps"].append(str(exc))
                    save(item)
        with ThreadPoolExecutor(max_workers=len(mods)) as pool:
            return dict(items=list(pool.map(execute_plan, [(r, None if r["status"] == "BLOCKED" else s)
                                                          for r, s in plans])))
