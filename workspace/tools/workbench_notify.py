"""Local coordinator inbox. A producer commits facts, never a prompt or a command."""
import argparse
import contextlib
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import uuid

import workbench as wb


def root():
    return wb.DATA / "coordinator"


def registered():
    with wb.database(True) as con:
        return wb.thread_id(next(wb.rows(con, "coordinator"), {}).get("thread"))


@contextlib.contextmanager
def inbox():
    with contextlib.closing(sqlite3.connect(root() / "notifications.sqlite3", timeout=3)) as db, db:
        db.row_factory = sqlite3.Row
        yield db


def setup(thread):
    if registered() != thread:
        raise ValueError("Register this coordinator first")
    root().mkdir(parents=True, exist_ok=True)
    (root() / "signals").mkdir(exist_ok=True)
    with inbox() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS notices(
            key TEXT PRIMARY KEY, thread TEXT, event TEXT, created TEXT, batch TEXT, state TEXT)""")
    (root() / "enabled").write_text(thread, encoding="ascii")


def signal():
    (root() / "signals/pending").touch()


def emit(kind, **data):
    """Optional sidecar. Never fail a successful feature write or deployment."""
    try:
        enabled = root() / "enabled"
        if not enabled.exists():
            return
        thread = enabled.read_text(encoding="ascii")
        if registered() != thread:
            return
        if kind == "job":
            import workbench_continue
            workbench_continue.changed(job=data["job"])
            if data.pop("outcome") != "FAIL":
                return
            kind = "failure"
        if kind == "feature" and data["feature"]["stage"] == "done":
            import workbench_continue
            workbench_continue.changed(feature=data["feature"])
        if kind == "feature" and os.getenv("CODEX_THREAD_ID") == thread:
            return  # The coordinator is already reporting its own work.
        if kind == "feature":
            f = data["feature"]
            if not f.get("thread") or f.get("monitoring"):
                return
            if f["stage"] == "done":
                kind = "completed"
            elif wb.planning.needs_input(f) and f["stage"] != "planned":
                kind = "input"
            else:
                return
            data = dict(mod=f["mod"], branch=f["branch"], owner=f["thread"],
                        revision=f.get("landed") or f.get("tip"), ask=f.get("ask", ""))
        elif kind == "playtest":
            r = data["review"]
            data = dict(mod=r["mod"], branch=r["branch"], revision=r["revision"], review=r["id"],
                        required=r.get("intent") == "required")
        payload = dict(kind=kind, **data)
        event = json.dumps(payload, sort_keys=True)
        # A second request from the owner is still the same approved step.
        payload.pop("fromOwner", None)
        identity = json.dumps(payload, sort_keys=True)
        key = hashlib.sha256((thread + identity).encode()).hexdigest()
        with inbox() as db:
            added = db.execute("INSERT OR IGNORE INTO notices VALUES(?,?,?,?,NULL,'pending')",
                               (key, thread, event, wb.now())).rowcount
            if kind == "continue" and not added:
                # A later handoff can retry a known hold. Never replay a queued or uncertain send.
                added = db.execute("UPDATE notices SET state='pending',batch=NULL,event=? "
                                   "WHERE key=? AND state LIKE 'held: %'", (event, key)).rowcount
        if added:
            signal()
    except Exception as exc:
        print("Workbench notification unavailable:", type(exc).__name__, file=sys.stderr)


def promotions(prior, rows, state):
    for mod, row in rows.items():
        if not row.get("revision") or row == prior.get(mod):
            continue
        if row["state"] == "installed":
            release = json.loads((state / "installed.json").read_bytes())
            emit("riverside", state="installed", revision=release["revision"], version=release["version"],
                 mods=sorted(release["changes"]))
        elif row["state"] == "blocked" and row.get("diagnosis") in (
                "needs-review", "delivery-failed", "verification-failed", "baseline-match"):
            emit("riverside", state="blocked", revision=row["revision"], mod=mod)


def current(event):
    """Only actionable, current events survive a delayed delivery."""
    kind = event["kind"]
    if kind == "continue":
        import workbench_continue
        return bool(workbench_continue.validate(event))
    if kind == "riverside":
        path = Path(os.environ["LOCALAPPDATA"]) / "Riverside/gameplay-updates"
        if event["state"] == "installed":
            return json.loads((path / "installed.json").read_bytes())["revision"] == event["revision"]
        rows = json.loads((path / "promotions.json").read_bytes())
        row = rows.get(event["mod"], {})
        return row.get("state") == "blocked" and row.get("revision") == event["revision"]
    with wb.database(True) as con:
        if kind == "failure":
            job = next((j for j in wb.queue_rows(con) if j["id"] == event["job"]), None)
            if not job or job["state"] != "FAIL":
                return False
            spec = job["spec"]
            if any(j["spec"] == spec and j["id"] != job["id"] and
                   j.get("queued", "") > job.get("queued", "") for j in wb.queue_rows(con)):
                return False
            mod, branch = spec["mod"], spec["branch"]
        else:
            mod, branch = event["mod"], event["branch"]
        f = next((f for f in wb.feature_history(con) if (f["mod"], f["branch"]) == (mod, branch)), {})
    if not f.get("thread") or f.get("monitoring") or f["stage"] == "planned":
        return False
    if kind == "failure":
        return f["stage"] in ("active", "review", "decision") and (
            not f.get("tip") or f["tip"] == spec.get("revision"))
    if kind == "playtest":
        import workbench_playtest as pt
        token = event["review"]
        if f["stage"] == "done" or not re.fullmatch("[0-9a-f]{32}", token):
            return False
        if f'"key": "{token}"' not in (wb.DATA / "index.html").read_text(encoding="utf8"):
            return False
        pt.open_review(pt.SCHEME + "://playtest/" + token, launch=False)
        return True
    if f["thread"] != event["owner"] or (f.get("landed") or f.get("tip")) != event["revision"]:
        return False
    if kind == "completed":
        return f["stage"] == "done"
    return kind == "input" and wb.planning.needs_input(f) and f.get("ask", "") == event["ask"]


def update(batch, state):
    with inbox() as db:
        db.execute("UPDATE notices SET state=? WHERE batch=?", (state, batch))


def enabled(thread):
    flag = root() / "enabled"
    return flag.is_file() and flag.read_text("ascii") == thread and registered() == thread


def dispatch(thread, deliver):
    if not enabled(thread):
        return
    batch = uuid.uuid4().hex
    with inbox() as db:
        db.execute("BEGIN IMMEDIATE")
        rows = list(db.execute("SELECT * FROM notices WHERE thread=? AND state='pending'", (thread,)))
        if not rows:
            return
        db.execute("UPDATE notices SET state='checking',batch=? WHERE thread=? AND state='pending'",
                   (batch, thread))
    valid = []
    work = []
    for row in rows:
        try:
            event = json.loads(row["event"])
            if current(event):
                if event["kind"] == "continue":
                    work.append(row["key"])
                    continue
                label = "required" if event["kind"] == "playtest" and event.get("required") else event["kind"]
                valid.append(label)
                continue
            state = "superseded"
        except Exception as exc:
            state = "check failed: " + type(exc).__name__
        with inbox() as db:
            db.execute("UPDATE notices SET batch=NULL,state=? WHERE key=?", (state, row["key"]))
    # A continuation gets a separate single-use ticket even in a mixed burst.
    for key in work:
        token = uuid.uuid4().hex
        with inbox() as db:
            db.execute("UPDATE notices SET batch=?,state='sending' WHERE key=?", (token, key))
        try:
            deliver(thread, token, ["continue"])
        except Exception as exc:
            update(token, "delivery uncertain: " + type(exc).__name__)
    if valid:
        # Crash recovery may recheck unsent events. An ambiguous send must never auto-retry.
        update(batch, "sending")
        try:
            state = deliver(thread, batch, valid)
        except Exception as exc:
            state = "delivery uncertain: " + type(exc).__name__
        update(batch, state)


def describe(event):
    """Recheck stale queues at consumption time. Report only the relevant local details."""
    if not current(event):
        return dict(kind=event["kind"], superseded=True)
    if event["kind"] in ("riverside", "continue"):
        return event
    with wb.database(True) as con:
        if event["kind"] == "failure":
            job = next(j for j in wb.queue_rows(con) if j["id"] == event["job"])
            event.update(mod=job["mod"], branch=job["spec"]["branch"], revision=job["spec"].get("revision"))
        feature = next(f for f in wb.feature_history(con)
                       if (f["mod"], f["branch"]) == (event["mod"], event["branch"]))
        event.update(thread=feature["thread"], title=feature["title"], note=feature.get("note", ""))
        if event["kind"] == "playtest":
            review = wb.playtest_reviews(con)[feature["id"]]
            if review["id"] != event["review"]:
                return dict(kind="playtest", superseded=True)
            event.update(goal=review.get("goal"), url="minecraft-workbench://playtest/" + review["id"])
    return event


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["enable", "disable", "listen", "show", "status", "retry"])
    parser.add_argument("value", nargs="?")
    args = parser.parse_args()
    if args.action == "disable":
        (root() / "enabled").unlink(missing_ok=True)
    elif args.action == "enable":
        setup(wb.thread_id(args.value))
    elif args.action == "listen":
        import workbench_wake
        workbench_wake.listen(wb.thread_id(args.value))
    elif args.action == "retry":
        with inbox() as db:
            db.execute("UPDATE notices SET state='pending' WHERE state='send failed' AND thread=?", (registered(),))
        signal()
    elif args.action == "show":
        if not re.fullmatch("[0-9a-f]{32}", args.value or ""):
            parser.error("Expected a batch ID")
        with inbox() as db:
            for row in db.execute("SELECT event FROM notices WHERE thread=? AND batch=?", (registered(), args.value)):
                try:
                    print(json.dumps(describe(json.loads(row[0]))))
                except Exception as exc:
                    print(json.dumps(dict(unverified=type(exc).__name__)))
    elif not (root() / "enabled").exists():
        print("Disabled")
    else:
        print("Enabled for", registered())
        with inbox() as db:
            for row in db.execute("SELECT created,batch,state FROM notices WHERE thread=? ORDER BY rowid DESC LIMIT 12",
                                  (registered(),)):
                print(*row)


if __name__ == "__main__":
    main()
