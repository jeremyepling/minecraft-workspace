"""Local coordinator handoffs. No model calls, profile changes or publication."""
import json
from pathlib import Path
import re
import subprocess
import uuid

import workbench as wb
import workbench_analysis as analysis
import workbench_ownership
import workbench_queue as queue
from workbench_evidence import lookup

ROLES = {
    "minecraft_ecosystem_reviewer": "Compare consumers and record local, extend or new with reasons and evidence.",
    "implementation": "Implement the acceptance case in the assigned checkout and commit the scoped change.",
    "minecraft_regression_planner": "Review changed paths, provider applicability and gaps in the proposed checks.",
    "minecraft_scenario_author": "Own missing fixtures. Agree on the distinguishing assertion with the reviewer.",
    "minecraft_mod_reviewer": "Check the pinned diff for regressions and plausible false passes.",
    "minecraft_playtester": "Verify the acceptance case. Return named checks, target evidence and explicit gaps.",
    "coordinator": "Resolve decisions, check evidence and follow the owning repository's publication policy.",
}


def workflow_roles(mod):
    """Describe conditional handoffs without adding checks to the workflow."""
    roles = ROLES.copy()
    if mod != "minecraft-toolkit":
        roles["minecraft_visual_qa"] = (
            "For visual acceptance only, inspect supplied model, texture, quest or Workbench captures.")
    if mod == "riverside":
        roles["minecraft_riverside_integration"] = (
            "Independently review the combined pack batch or resolve a compatibility or installation discrepancy.")
    return roles


def required(*values):
    if not all(v.strip() for v in values):
        raise ValueError("Supply nonempty acceptance, owner and evidence text")


def start(mod, branch, scope, title, acceptance, owner, create=False):
    required(title, acceptance, owner)
    native = mod not in analysis.RULES
    if native:
        import workbench_projects
        if mod not in workbench_projects.CHECKS or scope != "Full":
            raise ValueError("Choose a registered project and Full for its offline checks")
    if not (mod == "wands" and branch == "playtest") and not re.fullmatch(r"main|feature/[a-z0-9][a-z0-9.-]*", branch):
        raise ValueError("Use a registered mod and main or feature/name")
    if create:
        if not branch.startswith("feature/"):
            raise ValueError("Choose a new feature name")
        subprocess.run(["pwsh", "-NoProfile", "-File", str(wb.HOME / "Feature.ps1"), "Start", mod,
                        branch.split("/")[1]], cwd=wb.HOME, check=True, stdout=subprocess.PIPE)
    spec = queue.request(mod, branch, scope, False)
    ownership = (dict(required=False) if native else
                 workbench_ownership.review(mod, spec["checkout"], intent=title + " " + acceptance))
    key = "flow-" + uuid.uuid4().hex
    work = dict(mod=mod, branch=branch, title=title, acceptance=acceptance, owner=owner, scope=scope,
                checkout=spec["checkout"], initialRevision=spec["revision"], targets=spec["targets"],
                roles=workflow_roles(mod), ownership=ownership)
    with wb.database() as con:
        wb.append(con, "workflow", wb.now(), work, key)
    if branch.startswith("feature/"):
        wb.track(mod, branch, stage="active", scope=scope, title=title, acceptance=acceptance, owner=owner)
    return dict(show(key), context=recall(mod=mod)["items"][:5])


def steps(con, key):
    return [r for r in wb.rows(con, "handoff") if r["workflow"] == key]


def prose_plan(work, revision):
    """Use the entire integration diff, even for a workflow opened mid-feature."""
    import workbench_prose as prose
    root = Path(work["checkout"])
    if not (root / ".git").exists():
        return None
    try:
        target = wb.ecosystem.registry(wb.HOME / "ecosystem.json")[0][work["mod"]]["branch"]
    except (OSError, KeyError, ValueError):
        return None
    if work["branch"] == target:
        base = work["initialRevision"]
    else:
        try:
            base = prose.git(root, "rev-parse", "--verify", "refs/heads/" + target).decode().strip()
        except (OSError, ValueError, subprocess.SubprocessError):
            return None
    return prose.classify(root, base, revision)


def prose_unavailable(con, work, revision):
    # Do not mask a failed or outstanding attempt with a change classification.
    match = (work["mod"], revision)
    if any((j["mod"], j["spec"]["revision"]) == match and j["state"] != "PASS"
           for j in wb.queue_rows(con)):
        return True
    return any((r["mod"], r["revision"]) == match and r["outcome"] != "PASS" for r in wb.history(con))


def submit(key, parity=None, offline=False, fresh=False, pilot=None):
    if fresh and parity:
        raise ValueError("Choose either a fresh run or a parity receipt")
    with wb.database(True) as con:
        work = lookup(con, "workflow", key)
    mod, branch, scope = (work[k] for k in ("mod", "branch", "scope"))
    spec = queue.request(mod, branch, scope, offline)
    if spec["dirty"] or spec["checkout"] != work["checkout"]:
        raise ValueError("Commit the change in the assigned worktree before submitting it")
    if scope == "Full" and branch.startswith("feature/"):
        import workbench_policy
        with wb.database(True) as con:
            past = steps(con, key)
            if any(s["step"] in ("close", "landed") for s in past):
                raise ValueError("This workflow is closed")
            # Matching builds can join, but never change their working tree.
            busy = any(j["state"] in queue.PENDING and j["spec"].get("checkout") == spec["checkout"]
                       for j in wb.queue_rows(con))
        if not busy and workbench_policy.sync_base(spec):
            spec = queue.request(mod, branch, scope, offline)
    prose = None if fresh or parity else prose_plan(work, spec["revision"])
    if prose:
        queue.assert_pinned(spec)
        with wb.database() as con:
            con.execute("BEGIN IMMEDIATE")
            history = steps(con, key)
            if any(s["step"] in ("close", "landed") for s in history):
                raise ValueError("This workflow is closed")
            last = next((s for s in history if s["step"] == "submit"), None)
            if last and last["queueId"] and queue.lookup(con, last["queueId"])["state"] in queue.PENDING:
                raise ValueError("Wait for the active attempt before resubmitting")
            if not prose_unavailable(con, work, spec["revision"]) and not any(
                    s.get("revision") == spec["revision"] and s.get("result") == "blocked" for s in history):
                plan = dict(scope=scope, targets=[], checks=[], prose=prose)
                row = dict(workflow=key, step="submit", mod=mod, revision=spec["revision"], plan=plan,
                           parityId=None, queueId=None, review=[])
                attempt = "submission-" + uuid.uuid4().hex
                wb.append(con, "handoff", wb.now(), row, attempt)
                return dict(row, id=attempt)
    base = work["initialRevision"] if work["initialRevision"] != spec["revision"] else None
    # Preserve one-target Iterate submissions. Full workflows pin dependencies by default.
    if pilot is None:
        pilot = scope == "Full"
    native = spec["kind"] == "project"
    if native:
        import workbench_projects
        pilot = True
        plan = workbench_projects.plan(spec)
    else:
        plan = analysis.regress(mod, branch, base, scope)
    review = []
    if scope == "Full" and branch.startswith("feature/") and (Path(spec["checkout"]) / ".git").exists():
        import workbench_policy as policy
        root = Path(spec["checkout"])
        target = wb.catalog()[0][mod]["branch"]
        common = wb.ecosystem.git(root, "merge-base", "refs/heads/" + target, spec["revision"])
        paths = policy.changed(root, common, spec["revision"])
        review = policy.review_reasons(root, common, spec["revision"], paths)
        if not native and mod != "brine":
            plan["mergeRequirements"] = policy.policy(spec, common)
    queue.assert_pinned(spec)
    import workbench_pilot
    iterate_pin = None
    if pilot:
        graph = workbench_pilot.graph(spec, plan)
    elif scope == "Iterate" and branch.startswith("feature/"):
        iterate_pin = workbench_pilot.identity(workbench_pilot.pins(spec))
    with wb.database() as con:
        con.execute("BEGIN IMMEDIATE")
        history = steps(con,key)
        if any(s["step"] == "close" for s in history):
            raise ValueError("This workflow is closed")
        last = next((s for s in history if s["step"] == "submit"), None)
        if last and last["queueId"] and queue.lookup(con,last["queueId"])["state"] in queue.PENDING:
            raise ValueError("Wait for the active attempt or cancel queued work before resubmitting")
        job = None
        if not fresh and not native:
            job = workbench_pilot.merge_receipt(con, spec) if pilot else queue.reusable_parity(con, spec)
        if pilot and not workbench_pilot.reusable(con, graph, job):
            job = None
        if iterate_pin and job:
            previous = job.get("queueId") and queue.lookup(con, job["queueId"])
            if (not previous or previous.get("buildPin") != iterate_pin
                    or not workbench_pilot.intact(previous, workbench_pilot.FAST)):
                job = None
        if parity and (not job or job["id"] != parity):
            raise ValueError("Reuse requires the latest passing clean parity run with identical revision, mod, scope and targets")
        parity = job["id"] if job else None
        row = dict(workflow=key, step="submit", mod=mod, revision=spec["revision"], plan=plan,
                   parityId=parity, queueId=None, review=review)
        if pilot:
            row["pilot"] = workbench_pilot.enqueue(con, spec, graph, parity, fresh)
            row["queueId"] = row["pilot"]["full"]
        elif not parity:
            row["queueId"] = queue.insert(con, spec, build_pin=iterate_pin)
        attempt = "submission-" + uuid.uuid4().hex
        wb.append(con,"handoff",wb.now(),row,attempt)
    if not pilot and mod != "brine" and scope == "Full" and branch.startswith("feature/"):
        # Release the database write transaction before starting guarded integration runners.
        import workbench_changes
        result = workbench_changes.change(mod, branch, run=True, offline=offline)
        if result["revision"] != spec["revision"] or not result["passed"]:
            raise ValueError("Affected integrations failed or changed. Inspect Workbench evidence before handoff.")
        row["integrations"] = len(result["items"])
    return dict(row, id=attempt)


def current(work, revision):
    path = Path(work["checkout"])
    if not (path/".git").exists():
        return False
    try:
        return (wb.ecosystem.git(path,"branch","--show-current") == work["branch"]
                and wb.ecosystem.git(path,"rev-parse","HEAD") == revision
                and not wb.ecosystem.git(path,"status","--porcelain"))
    except (OSError, subprocess.CalledProcessError):
        return False


def require_handoff(result, ready, approval):
    """An open coordinated Full submission cannot be bypassed by direct parity."""
    with wb.database(True) as con:
        for work in wb.rows(con, "workflow"):
            if (work["mod"], work["branch"], work["scope"]) != (result["mod"], result["branch"], "Full"):
                continue
            history = steps(con, work["id"])
            if any(s["step"] in ("close", "landed") for s in history):
                continue
            handoff = next((row for row in ready if row["workflow"] == work["id"]), None)
            if not handoff:
                raise ValueError("Complete outstanding checks on the current Full submission before merging")
            if handoff.get("evidence") != approval:
                raise ValueError("Evidence changed during the merge. Retry the current checks.")
    if approval.get("review") and not any(r["checks"].get("review") == "pass" for r in ready):
        raise ValueError("Independent review required for " + ", ".join(approval["review"]))


def report(key, submission, step, result, owner, note, decision=None):
    if step == "ownership" and result == "pass":
        if decision not in ("local", "extend", "new"):
            raise ValueError("Choose an ownership decision and explain the evidence in the note")
    elif decision is not None:
        raise ValueError("Only a passing ownership report takes a decision")
    required(owner,note)
    evidence = None
    if step == "verify" and result == "pass":
        with wb.database(True) as con:
            candidate = lookup(con, "workflow", key)
        if (candidate["mod"] in analysis.RULES and candidate["mod"] != "brine" and candidate["scope"] == "Full"
                and candidate["branch"].startswith("feature/")):
            import workbench_gate as gate
            import workbench_changes as changes
            spec = queue.build_spec(candidate["mod"], candidate["branch"], "Full", False)
            base = changes.main_snapshot(wb.catalog()[0][candidate["mod"]])
            evidence = gate.verify(spec, base["revision"])
    with wb.database() as con:
        con.execute("BEGIN IMMEDIATE")
        work = lookup(con,"workflow",key)
        history = steps(con,key)
        if any(s["step"] == "close" for s in history):
            raise ValueError("This workflow is closed")
        last = next((s for s in history if s["step"] == "submit"), None)
        if not last or last["id"] != submission or not current(work,last["revision"]):
            raise ValueError("The submission changed or is stale. Recheck the current revision.")
        if step == "review" and result == "pass" and owner == work.get("owner") and last.get("review"):
            raise ValueError("High-risk review needs an independent reviewer")
        row = dict(workflow=key, submission=submission, step=step, result=result, owner=owner,
                   note=note, mod=work["mod"], revision=last["revision"])
        if evidence is not None:
            if spec["revision"] != last["revision"]:
                raise ValueError("Verification no longer matches this submission")
            row["evidence"] = evidence
        if decision:
            row["decision"] = decision
        wb.append(con,"handoff",wb.now(),row)
    return row


def incomplete_evidence(con, work, state):
    # A retired checkout cannot be planned again. Keep observed attempts only
    # as historical context. Unlaunched targets belong in the coordinator note.
    stamp = next(r["stamp"] for r in state["history"] if r["id"] == state["submission"])
    attempts = {}
    for row in wb.rows(con, "integration"):
        if row["stamp"] < stamp:
            break
        if row["revisions"].get(work["mod"]) != state["revision"]:
            continue
        key = (row["suite"], row["target"])
        attempts.setdefault(key, dict(suite=row["suite"], target=row["target"],
                                       status="UNFINISHED" if row["status"] == "RUNNING" else row["status"],
                                       event=row["id"], log=row.get("log")))
    return list(attempts.values())


def close(key, note, partial=None):
    required(note)
    with wb.database() as con:
        con.execute("BEGIN IMMEDIATE")
        work = dict(lookup(con,"workflow",key), id=key)
        state = status(con,work)
        if partial is not None:
            if not partial or partial != state.get("submission") or state["status"] in ("CLOSED", "PARTIAL"):
                raise ValueError("Partial closure requires the latest open submission")
            if state["build"] in queue.PENDING:
                raise ValueError("Wait for the active build or cancel its queued attempt")
            from workbench_integrations import integration_lease
            with integration_lease([work["mod"]], work["branch"]) as idle:
                if not idle or any(r["status"] == "RUNNING" for r in state.get("integrations", [])):
                    raise ValueError("Wait for the active integration checks")
        elif state["status"] not in ("HANDOFF","ITERATED"):
            raise ValueError("Resolve outstanding checks and handoffs first")
        row = dict(workflow=key, step="close", submission=state["submission"], revision=state["revision"],
                   mod=work["mod"], owner=work["owner"], note=note)
        if state.get("landing"):
            row["landing"] = state["landing"]["id"]
        if partial is not None:
            # Keep the original incomplete submission and its evidence. Never write a pass.
            row.update(partial=True, priorStatus=state["status"], build=state["build"],
                       checks=state["checks"], integrations=state.get("integrations", []),
                       attempts=incomplete_evidence(con, work, state))
        wb.append(con,"handoff",wb.now(),row)
    return row


def capture_handoffs(result):
    """Snapshot only fully attested submissions while the original base is still checked out."""
    ready = []
    if not wb.DB.exists() or not result["passed"]:
        return ready
    with wb.database(readonly=True) as con:
        con.execute("BEGIN")
        for work in wb.rows(con, "workflow"):
            if (work["mod"], work["branch"], work["scope"]) != (result["mod"], result["branch"], "Full"):
                continue
            state = status(con, work, result)
            if state["status"] != "HANDOFF" or state.get("landing") or state["revision"] != result["revision"]:
                continue
            last = next(r for r in state["history"] if r["id"] == state["submission"])
            fields = ("suite", "target", "status", "reason", "id", "sha256", "key", "revisions")
            ready.append(dict(workflow=work["id"], mod=work["mod"], step="landed", owner=work["owner"],
                              submission=last["id"], revision=last["revision"], base=result["base"],
                              previous=state["history"][0]["id"], checks=state["checks"], evidence=state.get("evidence"),
                              queueId=last["queueId"], parityId=state.get("parityId", last["parityId"]),
                              integrations=[{k: r[k] for k in fields if k in r} for r in result["items"]]))
    return ready


def record_landing(ready, head):
    # No SQLite write lock is held while Git changes main.
    with wb.database() as con:
        con.execute("BEGIN IMMEDIATE")
        for snapshot in ready:
            if steps(con, snapshot["workflow"])[0]["id"] != snapshot["previous"]:
                raise ValueError("Handoff changed during merge. Review the local landing.")
            if snapshot["queueId"] and queue.lookup(con, snapshot["queueId"])["state"] != "PASS":
                raise ValueError("Build changed during merge")
            wb.append(con, "handoff", wb.now(), dict(snapshot, localMain=head))


def status(con, work, assessment=None):
    history = steps(con,work["id"])
    last = next((r for r in history if r["step"] == "submit"), None)
    row = dict(work, history=history, status="IMPLEMENT", next=["implementation","minecraft_regression_planner"])
    if not last:
        return row
    row["ownershipAdvice"] = last["plan"].get("ownership", work.get("ownership", {}))
    row.update(revision=last["revision"], submission=last["id"])
    prose = last["plan"].get("prose")
    if prose:
        row.update(build="SKIPPED", verification="prose", prose=prose)
    landed = next((r for r in history if r["step"] == "landed" and r["submission"] == last["id"]), None)
    if landed and history[0]["step"] in ("landed", "close"):
        row.update(landing={k: landed[k] for k in ("id", "base", "revision", "localMain", "queueId", "parityId")},
                   build="SKIPPED" if prose else "PASS", checks=landed["checks"], integrations=landed["integrations"])
        if history[0] == landed:
            return dict(row, status="HANDOFF", next=["coordinator"])
    if history[0]["step"] == "close":
        closed = history[0]
        if closed.get("partial"):
            return dict(row, status="PARTIAL", next=[], reason=closed["note"],
                        build=closed["build"], checks=closed["checks"], integrations=closed["integrations"],
                        attempts=closed["attempts"])
        return dict(row,status="CLOSED",next=[])
    build = queue.lookup(con,last["queueId"])["state"] if last["queueId"] else "PASS"
    row["build"] = "SKIPPED" if prose else build
    checks = {}
    reviewer = None
    for step in history:
        if step.get("submission") == last["id"] and "result" in step:
            if step["step"] == "review" and "review" not in checks:
                reviewer = step.get("owner")
            checks.setdefault(step["step"],step["result"])
    row["checks"] = checks
    if not current(work,last["revision"]):
        return dict(row,status="STALE",next=["coordinator"])
    if build not in queue.PENDING | {"PASS"} or "blocked" in checks.values():
        return dict(row,status="BLOCKED",next=["coordinator","minecraft_failure_triage"])
    if prose:
        row.update(build="SKIPPED", integrations=[])
        if prose_plan(work, last["revision"]) != prose:
            return dict(row, status="STALE", next=["coordinator"])
        if prose_unavailable(con, work, last["revision"]):
            return dict(row, status="BLOCKED", next=["coordinator"])
        return dict(row, status="HANDOFF" if work["scope"] == "Full" else "ITERATED",
                    next=["coordinator"], evidence=dict(shipped=False, cases=[]))
    missing = []
    if build != "PASS":
        missing.append("parity" if work["mod"] in analysis.RULES else "project checks")
    result = None
    if work["mod"] in analysis.RULES and work["mod"] != "brine" and work["scope"] == "Full" and work["branch"].startswith("feature/"):
        import workbench_changes
        try:
            result = assessment or workbench_changes.change(work["mod"], work["branch"])
            row["integrations"] = [{"suite": r["suite"], "target": r["target"], "status": r["status"]}
                                   for r in result["items"]]
            if result["revision"] != last["revision"] or not result["passed"]:
                missing.append("integrations")
        except workbench_changes.checks.ERRORS as exc:
            return dict(row, status="BLOCKED", next=["coordinator"], reason=str(exc))
    if "pilot" in last:
        import workbench_pilot
        row["pilot"] = workbench_pilot.progress(con, last, result)
        if row["pilot"]["status"] != "PASS":
            missing.append(row["pilot"]["next"])
    if not missing:
        if result is not None:
            import workbench_gate as gate
            try:
                spec = queue.build_spec(work["mod"], work["branch"], "Full", False)
                base = result.get("base") or workbench_changes.main_snapshot(wb.catalog()[0][work["mod"]])["revision"]
                if spec["revision"] != last["revision"] or spec["dirty"]:
                    return dict(row, status="STALE", next=["coordinator"])
                evidence = gate.verify(spec, base)
                row["evidence"] = evidence
                # Earlier submissions may predate the current risk rules.
                if evidence.get("review") and (checks.get("review") != "pass" or not reviewer
                                               or reviewer == work.get("owner")):
                    missing.append("minecraft_mod_reviewer")
                if evidence.get("shipped"):
                    row["parityId"] = evidence["parity"]
            except workbench_changes.checks.ERRORS as exc:
                return dict(row, status="CHECKS", next=["minecraft_playtester"], reason=str(exc))
        if "pilot" in last or row.get("evidence"):
            # Machine evidence is revalidated on every handoff. Do not invent a human review.
            row["verification"] = "automatic"
            checks["verify"] = "pass"
        elif checks.get("verify") != "pass":
            # Legacy submissions without an automated receipt still need evidence.
            missing.append("minecraft_playtester")
    if last.get("review"):
        row["reviewReasons"] = last["review"]
        if checks.get("review") != "pass" and "minecraft_mod_reviewer" not in missing:
            missing.append("minecraft_mod_reviewer")
    if missing:
        return dict(row,status="CHECKS",next=missing)
    return dict(row,status="HANDOFF" if work["scope"]=="Full" else "ITERATED",next=["coordinator"])


def workflows(con, mod=None, key=None):
    return [status(con,w) for w in wb.rows(con,"workflow")
            if (mod is None or w["mod"]==mod) and (key is None or w["id"]==key)]


def show(key):
    with wb.database(True) as con:
        lookup(con,"workflow",key)
        return workflows(con,key=key)[0]


def remember(mod, category, title, note, source, replaces=None):
    required(title,note)
    if mod not in wb.catalog()[0]:
        raise ValueError("Choose a registered project")
    with wb.database() as con:
        con.execute("BEGIN IMMEDIATE")
        event = con.execute("SELECT kind,detail FROM events WHERE id=?", (source,)).fetchone()
        if not event:
            raise ValueError("Link an existing event ID")
        detail = json.loads(event["detail"])
        if detail.get("mod") != mod or event["kind"] not in ("comparison","feature","exploration","restart","multiplayer",
                                                             "visual","timing","handoff","workflow","report","parity"):
            raise ValueError("Choose evidence for the same mod")
        if replaces:
            prior = lookup(con,"knowledge",replaces)
            if prior["mod"] != mod or any(n.get("replaces")==replaces for n in wb.rows(con,"knowledge")):
                raise ValueError("Replace the current note for the same mod")
        entry = dict(mod=mod,category=category,title=title,note=note,source=source,sourceKind=event["kind"],
                     revision=detail.get("revision"),replaces=replaces)
        key = "note-" + uuid.uuid4().hex
        wb.append(con,"knowledge",wb.now(),entry,key)
    return dict(entry,id=key)


def knowledge(con):
    notes = list(wb.rows(con,"knowledge"))
    older = {n["replaces"] for n in notes}
    rows = [dict(n,archived=n["id"] in older) for n in notes]
    for h in wb.rows(con, "handoff"):
        if h.get("decision"):
            rows.append(dict(h, category="decision", title="Code ownership / " + h["decision"], archived=False))
    for f in wb.rows(con,"feature"):
        if f.get("note") or f.get("acceptance"):
            rows.append(dict(f,category="feature",archived=False))
    for c in wb.rows(con,"comparison"):
        rows.append(dict(c,category="comparison",title=c["case"],note=c["assertion"],archived=False))
    return sorted(rows,key=lambda r:r["stamp"],reverse=True)


def recall(query="", mod=None, offset=0, archived=False):
    if offset < 0:
        raise ValueError("Use a non-negative offset")
    with wb.database(True) as con:
        records = knowledge(con)
    words = query.casefold().split()
    results = [n for n in records if (not mod or n["mod"]==mod) and (archived or not n["archived"])
               and all(w in json.dumps(n,ensure_ascii=False).casefold() for w in words)]
    return dict(total=len(results),items=results[offset:offset+20])


def commands(sub):
    flow = sub.add_parser("workflow")
    modes = flow.add_subparsers(dest="operation",required=True)
    new = modes.add_parser("start")
    new.add_argument("mod")
    new.add_argument("branch")
    for flag in ("title","acceptance","owner"):
        new.add_argument("--"+flag,required=True)
    new.add_argument("--scope",choices=("Iterate","Full"),required=True)
    new.add_argument("--create",action="store_true")
    submitter = modes.add_parser("submit")
    submitter.add_argument("key")
    submitter.add_argument("--parity")
    mode = submitter.add_mutually_exclusive_group()
    mode.add_argument("--pilot", "--parallel", action="store_true", default=None,
                      help="Use the default dependency scheduler for Full checks")
    mode.add_argument("--inline", action="store_false", dest="pilot", default=None,
                      help="Compatibility mode for parity submissions with inline integrations")
    submitter.add_argument("--fresh", action="store_true", help="Queue a fresh build even when a clean pass matches")
    submitter.add_argument("--offline",action="store_true")
    handoff = modes.add_parser("report")
    handoff.add_argument("key")
    handoff.add_argument("submission")
    handoff.add_argument("step",choices=("ownership","review","verify"))
    handoff.add_argument("--decision",choices=("local","extend","new"))
    handoff.add_argument("result",choices=("pass","blocked"))
    handoff.add_argument("--owner",required=True)
    handoff.add_argument("--note",required=True)
    modes.add_parser("show").add_argument("key")
    done = modes.add_parser("close")
    done.add_argument("key")
    done.add_argument("--note",required=True)
    done.add_argument("--partial", metavar="SUBMISSION", help="Archive stopped work with gaps in the note")
    note = sub.add_parser("remember")
    note.add_argument("mod")
    note.add_argument("category",choices=("decision","regression","approach","pitfall"))
    for flag in ("title","note","source"):
        note.add_argument("--"+flag,required=True)
    note.add_argument("--replaces")
    read = sub.add_parser("recall")
    read.add_argument("query",nargs="?",default="")
    read.add_argument("--mod")
    read.add_argument("--archived",action="store_true")
    read.add_argument("--offset",type=int,default=0)
    return {"workflow":dispatch,"remember":remember,"recall":recall}


def dispatch(operation,**args):
    return {"start":start,"submit":submit,"report":report,"show":show,"close":close}[operation](**args)
