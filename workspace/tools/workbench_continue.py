"""Event-triggered continuation of a specific approved Minecraft assignment."""
import argparse
import json
import os
import re
import sys

import workbench as wb
import workbench_notify as notices


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def eligible(f):
    return (f and f.get("thread") and f.get("acceptance", "").strip() and f.get("tasks")
            and all(t.strip() for t in f["tasks"]) and not f.get("monitoring")
            and not wb.planning.needs_input(f) and (f["stage"] == "active" or
                (f["stage"] == "planned" and f.get("lane") == "ready")))


def scope(f):
    return {k: f.get(k, "") for k in ("mod", "branch", "thread", "owner", "scope", "acceptance", "after")}


def latest(con):
    result = {}
    for f in wb.feature_history(con):
        result.setdefault(wb.planning.key(f), f)
    return result


def approved(con, grant):
    """An intervening stop or change invalidates the grant even if later undone."""
    if grant["action"] != "authorize":
        return
    if next(wb.rows(con, "coordinator"), {}).get("thread") != grant["coordinator"]:
        return
    key = grant["key"]
    if next((g["id"] for g in wb.rows(con, "continuation") if g["key"] == key), None) != grant["id"]:
        return
    current = None
    remaining = 0
    for f in wb.feature_history(con):
        if wb.planning.key(f) != key:
            continue
        current = current or f
        if not eligible(f) or scope(f) != grant["scope"]:
            return
        if len(f["tasks"]) < remaining or grant["tasks"][-len(f["tasks"]):] != f["tasks"]:
            return
        remaining = len(f["tasks"])
        if f["id"] == grant["anchor"]:
            return current


def grant_for(con, key):
    return next((g for g in wb.rows(con, "continuation") if g["key"] == key), None)


def command(action, key, job=None):
    coordinator = notices.registered()
    caller = wb.thread_id(os.getenv("CODEX_THREAD_ID"))
    require(action in ("authorize", "pause", "handoff", "await-job"), "Unknown continuation action")
    require(notices.enabled(coordinator), "Enable the registered coordinator listener first")
    with wb.database() as con:
        con.execute("BEGIN IMMEDIATE")
        f = latest(con).get(key)
        require(f and caller in (coordinator, f.get("thread")), "Use the coordinator or owning chat")
        grant = grant_for(con, key)
        if action == "pause":
            wb.append(con, "continuation", wb.now(), dict(key=key, action=action, coordinator=coordinator))
            return "Paused"
        require(eligible(f), "Expected an approved active or ready feature with an owner, goal and tasks")
        wb.thread_id(f["thread"])
        if action == "authorize":
            require(caller == coordinator, "Only the registered coordinator records Jeremy's approval")
            if not grant or not approved(con, grant):
                wb.append(con, "continuation", wb.now(), dict(action=action, key=key, coordinator=coordinator,
                          anchor=f["id"], scope=scope(f), tasks=f["tasks"]))
                grant = grant_for(con, key)
        else:
            require(grant and approved(con, grant), "No current approval for this scope and task list")
        if action == "await-job":
            require(job, "Specify the exact Workbench job")
            row = next((j for j in wb.queue_rows(con) if j["id"] == job), None)
            require(row and matches(row, f), "Job must match the feature, clean revision and tracked tip")
            wb.append(con, "continuation-wait", wb.now(), dict(grant=grant["id"], job=job,
                      step=len(f["tasks"]), tip=f["tip"]))
        else:
            require(not job, "Only await-job takes a job ID")
    # An active owner already working inline does not need another turn on registration.
    if action != "authorize" or f["stage"] == "planned":
        offer(grant, job=job, from_owner=action == "handoff" and caller == f["thread"])
    return dict(action=action, key=key, owner=f["thread"], authorization=grant["id"])


def matches(job, f):
    spec = job["spec"]
    return (spec.get("mod") == f["mod"] and spec.get("branch") == f["branch"]
            and f.get("tip") and spec.get("revision") == f["tip"] and not spec.get("dirty"))


def candidate(con, grant, job=None):
    f = approved(con, grant)
    if not f:
        return
    if f.get("after") and latest(con).get(f["after"], {}).get("stage") != "done":
        return
    jobs = [j for j in wb.queue_rows(con) if j["spec"].get("mod") == f["mod"]
            and j["spec"].get("branch") == f["branch"]]
    if any(j["state"] in ("QUEUED", "RUNNING", "WAITING") for j in jobs):
        return
    waiting = next((w for w in wb.rows(con, "continuation-wait") if w["grant"] == grant["id"]
                    and w["step"] == len(f["tasks"]) and w["tip"] == f.get("tip")), None)
    if waiting or job:
        if not waiting or waiting["job"] != job:
            return
        matched = next((j for j in jobs if j["id"] == job), None)
        if not matched or not matches(matched, f) or matched["state"] not in ("PASS", "FAIL"):
            return
        if next(j for j in jobs if j["spec"] == matched["spec"])["id"] != job:
            return
    return f


def offer(grant, job=None, from_owner=False):
    with wb.database(True) as con:
        f = candidate(con, grant, job)
    if f:
        notices.emit("continue", key=grant["key"], grant=grant["id"], step=len(f["tasks"]),
                     target=f["thread"], job=job, fromOwner=from_owner)


def changed(feature=None, job=None):
    """Only follow exact dependency edges or named jobs. Never scan and start the ready list."""
    with wb.database(True) as con:
        if feature:
            keys = [k for k, f in latest(con).items() if f.get("after") == wb.planning.key(feature)]
            grants = [grant_for(con, k) for k in keys]
        else:
            ids = {w["grant"] for w in wb.rows(con, "continuation-wait") if w["job"] == job}
            grants = [g for g in wb.rows(con, "continuation") if g["id"] in ids]
    for grant in grants:
        if grant:
            offer(grant, job)


def validate(event):
    with wb.database(True) as con:
        grant = grant_for(con, event["key"])
        if not grant or grant["id"] != event["grant"]:
            return
        f = candidate(con, grant, event["job"])
        if f and event["target"] == f["thread"] and event["step"] == len(f["tasks"]):
            return f


def ticket(thread, batch, *, claim=False):
    require(notices.enabled(thread) and re.fullmatch("[0-9a-f]{32}", batch), "Invalid coordinator or batch")
    with notices.inbox() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT event,state FROM notices WHERE thread=? AND batch=?", (thread, batch)).fetchone()
        require(row and row["state"] in ("sending", "queued"), "No live unclaimed handoff")
        event = json.loads(row["event"])
        require(event["kind"] == "continue", "Not a continuation")
        f = validate(event)
        require(f, "Assignment changed or blocked")
        if claim:
            require(os.getenv("CODEX_THREAD_ID") == f["thread"], "Wrong owning conversation")
            db.execute("UPDATE notices SET state='claimed' WHERE batch=?", (batch,))
        return dict(**scope(f), title=f["title"], tasks=f["tasks"], tip=f.get("tip"),
                    job=event["job"], fromOwner=event["fromOwner"])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["authorize", "pause", "handoff", "await-job", "claim"])
    p.add_argument("key", help="mod:branch, or a batch ID for claim")
    p.add_argument("job", nargs="?")
    args = p.parse_args()
    try:
        result = (ticket(notices.registered(), args.key, claim=True) if args.action == "claim"
                  else command(args.action, args.key, args.job))
        print(json.dumps(result))
    except ValueError as exc:
        sys.exit(str(exc))


if __name__ == "__main__":
    main()
