"""Revision watch for the installed standalone main checkouts. No shell command input."""
import contextlib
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
            return last
        return empty(mod, revision, "PENDING" if last else "UNKNOWN")
    except ERRORS as exc:
        return empty(mod, revision, "BLOCKED", str(exc))


def documentation(name):
    return (name.endswith((".md", ".rst")) and
            ("/" not in name or name.startswith("docs/")))


def plan(spec, retry):
    mod, head = spec["mod"], spec["revision"]
    rows = list(history(mod))
    last = rows[0] if rows else None
    verified = next((r for r in rows if r.get("verified")), None)
    if last and last["revision"] == head:
        if last.get("verified") or not retry:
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
    if base and all(map(documentation, paths)):
        # Preserve the coverage limits of the inherited result.
        item.update(inherited=verified.get("inherited", base), gaps=list(verified["gaps"]))
        if previous:
            item["gaps"].append(previous)
        return item
    item["planned"] = FRENCHIES if mod == "frenchies" else STEPS
    item["gaps"] = list(diff["gaps"])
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
    if len(records) != (RUNS if step == "explore" else 1):
        raise ValueError(f"Missing or ambiguous {step} receipts")
    for index, row in enumerate(records):
        if (row["mod"] != item["mod"] or row["revision"] != item["revision"] or row["branch"] != "main"
                or row.get("dirty") or row.get("historical") or row["outcome"] != "PASS"):
            raise ValueError(f"Mismatched {step} evidence")
        if step == "explore" and (row["seed"] != SEED + index or row["scenario"] != SCENARIOS[item["mod"]]):
            raise ValueError("Wrong exploration sequence")
        if step == "endurance" and (row["scenario"] != "field-day-endurance" or row["ticks"] != 1600):
            raise ValueError("Wrong endurance fixture")
        if step == "multiplayer" and row["scenario"] != "server-gametest":
            raise ValueError("Wrong multiplayer fixture")
        if step in ("station", "two-player") and (row["source"] != item["evidence"]["full"]["id"]
                                                 or row["scenario"] != "field-day-" + step):
            raise ValueError("Wrong restart source or scenario")
    return [r["id"] for r in records]


def execute(item, spec, step):
    if step == "full":
        ((key, state),) = queue.run(build=spec).items()
        item["evidence"][step] = dict(id=key, log=str(queue.job_dir(key) / "run.log"))
        if state != "PASS":
            raise ValueError(f"Full parity {state}")
        return
    path = wb.DATA / "watch" / item["attempt"] / (step + ".log")
    path.parent.mkdir(exist_ok=True, parents=True)
    detail = item["evidence"][step] = dict(log=str(path))
    with wb.database(readonly=True) as con:
        start = con.execute("SELECT coalesce(max(rowid),0) FROM events").fetchone()[0]
    args = command(spec["mod"], step, item["evidence"]["full"]["id"], spec["offline"])
    with path.open("xb") as out:
        subprocess.run(args, cwd=wb.HOME, check=True, stdout=out, stderr=subprocess.STDOUT,
                       stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    detail["ids"] = receipts(item, step, start, path.read_text(encoding="utf8", errors="replace"))


def save(item):
    with wb.database() as con:
        wb.append(con, "watch", wb.now(), item)


def inspect(mod, run, retry, offline):
    spec = None
    try:
        spec = primary(mod, offline)
        item = plan(spec, retry)
        if not run or item.get("attempt"):
            return item
        item.update(attempt=uuid.uuid4().hex, verified=False)
        save(item)
    except ERRORS as exc:
        return empty(mod, spec and spec["revision"], "BLOCKED", str(exc))
    try:
        for step in item["planned"]:
            queue.assert_pinned(spec)
            execute(item, spec, step)
            queue.assert_pinned(spec)
            item["completed"].append(step)
            save(item)
        queue.assert_pinned(spec)
        item.update(status="REVIEW" if item["gaps"] else "PASS", verified=True)
    except ERRORS as exc:
        item.update(status="BLOCKED")
        item["gaps"].append(str(exc))
    save(item)
    return item


def watch(mod=None, run=False, retry=False, offline=False):
    if mod is not None and mod not in SCENARIOS:
        raise ValueError("Expected a standalone mod")
    mods = [mod] if mod else sorted(SCENARIOS)
    if run:
        wb.DATA.mkdir(exist_ok=True)
    with (queue.exclusive(wb.DATA / "watch.lock") if run else contextlib.nullcontext(True)) as owner:
        if not owner:
            return dict(items=[empty(m, None, "BLOCKED", "Another watcher is active") for m in mods])
        return dict(items=[inspect(m, run, retry, offline) for m in mods])
