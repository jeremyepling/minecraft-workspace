"""Read-only station planning. A build, a generated save, a check and a person's report are separate facts."""
import json
import re

import workbench as wb
import workbench_regressions as regressions
from playtest import practice

WAIT = "Waiting for a clean, passing build of this revision. Check the Workbench queue."

MODS = {"hammer": "hammer", "builders-workshop": "block_and_brush",
        "frenchies": "frenchies", "florafauna": "florafauna"}
TARGET = "1.21.1-neoforge"
RISKS = {"irreversible": 5, "persistence": 4, "multiplayer": 4, "interaction": 2}


def words(text):
    return " " + " ".join(re.findall(r"[a-z0-9]+", re.sub(r"([a-z])([A-Z])", r"\1 \2", text).lower())) + " "


def matching(stations, text):
    terms = words(text)
    scored = [(sum(len(k.split()) for k in s["keywords"] if words(k) in terms), s) for s in stations]
    best = max((n for n, _ in scored), default=0)
    return [s for n, s in scored if best and n == best]


def choose(mod, ask, title="", exercise=None):
    stations = practice.world(MODS[mod])["stations"]
    if exercise:
        if not any(s["id"] == exercise for s in stations):
            raise ValueError("Select an exercise from this mod's practice plan")
        return exercise
    hits = matching(stations, ask) or matching(stations, title)
    return (hits or stations)[0]["id"]


def bindings(mod, stations, data):
    for f in data.get("features", []):
        if f["mod"] != mod:
            continue
        if f["stage"] == "done" and f.get("landed") != data["revisions"].get(mod):
            continue
        title, ask = f.get("title") or "", f.get("ask") or ""
        # The dashboard adds a placeholder for every local branch. A bare branch name
        # is not evidence of gameplay work. Keep other editions and release tasks separate.
        if not ask and not f.get("acceptance") and title == f["branch"]:
            continue
        terms = words(title)
        if any(t in terms for t in (" bedrock playtest ", " bedrock prototype ", " bedrock edition ")):
            continue
        if not ask and any(t in terms for t in (" release planning ", " release prep ", " marketing ", " showcase gallery ")):
            continue
        hits = (matching(stations, ask) or matching(stations, title)
                or matching(stations, f.get("acceptance") or ""))
        yield f, {s["id"] for s in hits}


def revision_checks(data, mod, revision, stations, station):
    if not revision:
        return []
    results = []
    job = next((j for j in data.get("queue", []) if j.get("kind") == "parity" and j.get("mod") == mod
                and j["spec"].get("revision") == revision and not j["spec"].get("dirty")
                and TARGET in j["spec"]["targets"] and j["state"] != "CANCELLED"), None)
    if job and job["state"] == "PASS":
        tests = job.get("artifacts", {}).get(TARGET, {}).get("tests", [])
        for test in tests:
            if station in matching(stations, test):
                results.append(dict(kind="Related JUnit", target=TARGET, label=test, id=job["id"], result="PASS"))
    for key, label in (("explorations", "Sequence"), ("restarts", "Restart"), ("multiplayer", "Multiplayer"),
                       ("sequenceCases", "Regression")):
        for row in data.get(key, []):
            if (row.get("mod") != mod or row.get("revision") != revision or row.get("dirty") or row.get("historical")
                    or row.get("outcome") not in ("PASS", "FAIL")):
                continue
            case = row.get("scenario") or row.get("case") or row.get("title", "")
            if station in matching(stations, case):
                results.append(dict(kind=label, label=case, target=row.get("target", "Java"),
                                    result=row["outcome"], id=row["id"]))
    return results


def regression_cases(mod, stations, station):
    cases = [method.split("#")[-1] for owner, sources, method in regressions.UNIT_CASES
             if owner == mod and station in matching(stations, " ".join(sorted(sources)) + " " + method.split(".")[-1])]
    cases.extend(label for (owner, label), _ in regressions.GAME_TESTS.items()
                 if owner == mod and station in matching(stations, label))
    return cases


def plan(data, mod, ready, reports=()):
    world = practice.world(MODS[mod])
    stations = world["stations"]
    head = data["revisions"].get(mod)
    features = list(bindings(mod, stations, data))
    rows = []
    for s in stations:
        related = [f for f, ids in features if s["id"] in ids]
        asks = [f["ask"] for f in related if f.get("ask") and f["stage"] != "done"]
        changes = [f["title"] for f in related if f.get("title") and f["stage"] != "planned"]
        issues = [r for r in data.get("triage", []) + data.get("regressions", [])
                  if r.get("mod") == mod and (r.get("status", r.get("state")) == "FAIL"
                     or r.get("kind") in ("restart", "multiplayer", "report") and "case" in r
                     and not r.get("status") and not r.get("state"))
                  and s in matching(stations, " ".join(str(r.get(k, "")) for k in
                                                      ("scenario", "title", "classification", "next", "case")))]
        known = regression_cases(mod, stations, s)
        verified = revision_checks(data, mod, head, stations, s)
        manual = next((r for r in reports if r["mod"] == mod and r["revision"] == ready.get("revision", head)
                       and r["station"] == s["id"] and r["world"] == ready.get("identity")), None)
        weights = {risk: RISKS[risk] for risk in s["risks"]}
        if asks:
            weights["active request"] = 12
        if changes:
            weights["linked change"] = 3
        if issues or any(e["result"] == "FAIL" for e in verified):
            weights["failure history"] = 8
        if known:
            weights["known regression"] = 4
        if not verified:
            weights["no matching automated check"] = 2
        if not manual or manual["result"] != "pass":
            weights["manual failure" if manual else "needs a person"] = 12 if manual else 3
        rows.append(dict(station=s["id"], title=s["title"], origin=s["origin"], kit=s["kit"],
                         priority=sum(weights.values()), reasons=weights, asks=asks, changes=changes,
                         checks=verified, regressions=known, failures=[r["id"] for r in issues], manual=manual,
                         variants=s["variants"], retry=s["retry"]))
    gaps = []
    for f, hits in features:
        if hits or not f.get("title") or f["stage"] == "done":
            continue
        gaps.append(dict(branch=f["branch"], title=f["title"], ask=f.get("ask") or f.get("acceptance"),
                         next="Draft a separate plot, a safe refusal and a successful retry. Check stock after rejoin.",
                         command=f"python -B tools/workbench_practice.py draft {mod} {f['branch']}"))
    return dict(mod=mod, name=world["name"], revision=head, ready=ready,
                exercises=sorted(rows, key=lambda r: -r["priority"]), gaps=gaps)


def draft(data, mod, branch):
    """Produce a reviewable, inert starting point. Never import tracker strings as commands."""
    world = practice.world(MODS[mod])
    feature = next(f for f in data["features"] if f["mod"] == mod and f["branch"] == branch)
    template = json.loads(json.dumps(world["stations"][0]))
    slug = re.sub("[^a-z0-9-]", "-", branch.removeprefix("feature/").lower()).strip("-")
    if slug and not slug[0].isalpha():
        slug = "try-" + slug
    slug = slug[:31].rstrip("-")
    if not slug or slug in {s["id"] for s in world["stations"]}:
        raise ValueError("Choose an unassigned exercise ID")
    template["origin"][0] = 20 * len(world["stations"])
    template.update(id=slug, title=slug.replace("-", " ").title()[:13].strip(), keywords=[slug.replace("-", " ")],
                    variants=[dict(action=feature.get("ask") or feature["title"],
                                   expect=feature.get("acceptance") or "Describe the visible change"),
                              dict(action="Block the action and retry", expect="No unrelated change or cost")])
    return template


def latest(con, kind):
    current = {}
    for row in wb.rows(con, kind):
        current.setdefault(row["mod"], row)
    return current


def newest(queue, row):
    for job in queue:
        spec = job.get("spec", {})
        if (job.get("kind") != "parity" or job.get("mod") != row["mod"]
                or spec.get("branch") != row["branch"] or spec.get("revision") != row["revision"]
                or spec.get("dirty") or TARGET not in spec["targets"] or job["state"] == "CANCELLED"):
            continue
        # Only the dependent Full job may coexist with its own fast preview.
        if (row["branch"].startswith("feature/") and row.get("source") and job.get("after") == row["source"]
                and spec.get("scope") == "Full" and (job["state"] in ("QUEUED", "WAITING", "RUNNING")
                or (job["state"] == "PASS" and row.get("digest")
                    and job.get("artifacts", {}).get(TARGET, {}).get("sha512") == row["digest"]))):
            continue
        return job["id"]


def current_build(queue, history, row):
    """Apply the same supersession and failure rules to snapshots and launches."""
    if newest(queue, row) != row["source"]:
        return False
    job = next((j for j in queue if j["id"] == row["source"]), None)
    if (not job or job["state"] != "PASS"
            or job.get("artifacts", {}).get(TARGET, {}).get("sha512") != row["digest"]):
        return False
    for run in history:
        if (run["mod"] != row["mod"] or run["revision"] != row["revision"]
                or run["dirty"] or TARGET not in run["targets"]):
            continue
        passed = run["outcome"] == "PASS" and not run["local"] and run["counts"].get(TARGET, 0) > 0
        if run.get("queueId") == job["id"]:
            return passed
        if not run.get("queueId") and not passed:
            return False
    return not job.get("buildPin")


def main_source(data, mod, head, target=TARGET):
    from workbench_prose import preview_source
    project = wb.ecosystem.registry(wb.HOME / "ecosystem.json")[0][mod]
    return preview_source(wb.HOME.parent / project["checkout"], head, mod, target, data)


def main_attempt(data, mod, head, target=TARGET):
    import workbench_queue as queue
    revision = main_source(data, mod, head, target)
    attempts = queue.parity_attempts(data, mod, revision)
    for job in sorted(attempts, key=lambda j: j["state"] in queue.PENDING, reverse=True):
        spec = job["spec"]
        if spec["branch"] != "main" or target not in spec["targets"]:
            continue
        # A direct success alone cannot be enrolled as a Practice World.
        if job.get("direct") and job["state"] == "PASS":
            continue
        return job


def snapshot(data, con):
    # Read receipts only. No filesystem probes of profiles, URI registration or preparation.
    ready, states = latest(con, "practice"), latest(con, "practice-status")
    reports = list(wb.rows(con, "practice-manual"))
    result = []
    for mod in [*MODS, "riverside"]:
        row, state = ready.get(mod), states.get(mod, {})
        revision = data["revisions"].get(mod)
        current = row and row["revision"] == revision
        attempt = main_attempt(data, mod, revision) if row and mod in MODS else None
        if attempt and attempt["state"] == "PASS" and attempt["id"] == row.get("source"):
            current = row["revision"] == attempt["spec"]["revision"]
        elif current and mod in MODS:
            current = False
            state = dict(state="Updating", reason="A newer build needs verification. Run practice refresh.")
        view = dict(state=state.get("state", "Not prepared"), reason=state.get("reason", WAIT),
                    targets=state.get("targets", {}))
        if row:
            view.update(identity=row["identity"], revision=row["revision"], loader=row["loader"],
                        source=row.get("source"), stations=row.get("stations"), jar=row.get("jar"))
            if current and state.get("state") != "Blocked":
                view["key"] = row["id"]
            if not current or state.get("state") == "Updating":
                view.update(state="Last verified", reason=state.get("reason") or "Checking the latest build. Saved progress is preserved.")
        if mod in MODS:
            result.append(plan(data, mod, view, reports))
        else:
            result.append(dict(mod=mod, name="Riverside Industrial Yard", revision=revision, ready=view, exercises=[], gaps=[]))
    return result
