"""Project-wide planning over existing Workbench features. Never dispatch work."""
from datetime import datetime, timezone, timedelta

PRIORITIES = ("high", "normal", "low")
LANES = ("idea", "ready", "parked")


def key(item):
    return item["mod"] + ":" + item["branch"]


def validate(entry, projects, history):
    if entry["priority"] not in PRIORITIES or entry.get("lane", "idea") not in LANES:
        raise ValueError("Unknown priority or planned lane")
    if entry["stage"] == "planned" and entry["lane"] == "ready" and not entry["acceptance"].strip():
        raise ValueError("Ready work needs an observable acceptance goal")
    if not entry["after"] or entry["stage"] == "done":
        return
    latest = {}
    for old in history:
        latest.setdefault(key(old), old)
    seen = {key(entry)}
    dep = entry["after"]
    while dep:
        mod, _, branch = dep.partition(":")
        if mod not in projects or not branch.strip():
            raise ValueError("Expected dependency project:branch")
        if dep in seen:
            raise ValueError("Circular feature dependency")
        seen.add(dep)
        other = latest.get(dep)
        if not other or other["stage"] == "done":
            break
        dep = other.get("after")


def needs_input(f):
    return f["stage"] != "done" and bool(f.get("ask") or f["stage"] in ("review", "decision"))


def board(features, settings, jobs=(), now=None):
    """Count described commitments, not bare worktrees or background checks."""
    latest = {key(f): f for f in features}
    capacity = settings.get("capacity", 2)
    result = dict(thread=settings.get("thread", ""), capacity=capacity, needsYou=[], readyToPlaytest=[], active=[],
                  monitoring=[], verify=[], ready=[], waiting=[], ideas=[], parked=[], suggested=[])
    pending = [j for j in jobs if j.get("state") in ("RUNNING", "WAITING", "QUEUED")]
    result["checks"] = [{k: j.get(k) for k in ("id", "mod", "state", "branch")} for j in pending]
    occupied = {j.get("mod") for j in pending}
    cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=7)
    candidates = []
    for f in features:
        stage = f["stage"]
        if stage == "done":
            continue
        item = {k: f[k] for k in ("mod", "branch", "title", "stage", "thread", "acceptance", "tasks",
                                  "ask", "owner", "stamp", "note", "revision", "after") if f.get(k)}
        item.update(key=key(f), priority=f.get("priority", "normal"))
        if f.get("playtestGoal") and not needs_input(f):
            # Playability does not free a slot or remove ongoing verification from active work.
            result["readyToPlaytest"].append(dict(item, goal=f["playtestGoal"]))
        if needs_input(f):
            result["needsYou"].append(item)
        elif stage == "planned":
            lane = f.get("lane", "idea")
            if lane == "ready":
                candidates.append(item)
            else:
                result["parked" if lane == "parked" else "ideas"].append(item)
        elif f.get("monitoring"):
            result["monitoring"].append(item)
        elif not (f.get("acceptance") or f.get("tasks") or f.get("title", f["branch"]) != f["branch"]):
            item["reason"] = "Check the worktree and owner before counting it as active"
            result["verify"].append(item)
        else:
            if f.get("stamp") and datetime.fromisoformat(f["stamp"]) < cutoff:
                item["reason"] = "No update for seven days. Verify before resuming"
            result["active"].append(item)
            occupied.add(f["mod"])
    rank = lambda i: (PRIORITIES.index(i["priority"]), i.get("stamp", ""), i["key"])
    result["slots"] = max(0, capacity - len(result["active"]))
    for item in sorted(candidates, key=rank):
        dep = item.get("after")
        if dep and latest.get(dep, {}).get("stage") != "done":
            item["reason"] = "Waiting for " + dep
        elif item["mod"] in occupied:
            item["reason"] = "Coordinate with work or checks on this project"
        elif len(result["suggested"]) >= result["slots"]:
            item["reason"] = "At the suggested parallel workload"
        else:
            result["suggested"].append(item["key"])
            occupied.add(item["mod"])
        result["waiting" if item.get("reason") else "ready"].append(item)
    for group in ("ideas", "parked", "active", "needsYou", "readyToPlaytest", "verify"):
        result[group].sort(key=rank)
    return result
