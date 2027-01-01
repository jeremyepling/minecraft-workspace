"""Local release evidence for the registered standalone mods. Never publishes or starts a build."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import uuid
import zipfile

import ecosystem
import workbench as wb
from workbench_queue import artifact_path, parity_attempts


def register(sub, extra):
    from workbench_network import observe_ci
    ci = sub.add_parser("observe-ci", help="Cache a single GitHub Actions observation for the pushed SHA")
    ci.add_argument("mod")
    ci.add_argument("revision")
    extra["observe-ci"] = observe_ci
    release = sub.add_parser("release", help="Check evidence and plan presence. Use marketing prepare separately for production.")
    release.add_argument("--mod")
    release.add_argument("--export", action="store_true")
    release.add_argument("--base", help="Previous shipped revision for a single mod export")
    release.add_argument("--strict", action="store_true", help="Exit nonzero unless all selected projects are ready")
    release.add_argument("--verify-tag", action="store_true",
                         help="Compare a local annotated production tag with fresh READY evidence")
    review = sub.add_parser("release-review", help="Record a review for an exact clean revision")
    review.add_argument("mod")
    review.add_argument("revision")
    review.add_argument("decision", choices=("approved", "changes"))
    review.add_argument("--area", choices=("editorial","dependencies","watch"), default="editorial")
    review.add_argument("--evidence", help="Review key from the dependency or watch report")
    for field in ("reviewer", "note"):
        review.add_argument("--"+field, required=True)
    servers = sub.add_parser("server-record", help="Import packaged-server restart receipts for a pinned build")
    servers.add_argument("mod")
    servers.add_argument("files", nargs="+", type=Path)
    extra.update({"release": report, "release-review": editorial, "server-record": server_record})


def standalone(projects, mod=None):
    mods = {k: p for k, p in projects.items() if p["kind"] == "mod"}
    if mod is not None:
        if mod not in mods:
            raise ValueError("Expected a registered standalone mod")
        return {mod: mods[mod]}
    return mods


def require_clean(project, mod, revision):
    root = wb.HOME.parent / project["checkout"]
    if (not re.fullmatch("[a-f0-9]{40}", revision or "")
            or ecosystem.git(root, "branch", "--show-current") != project["branch"]
            or ecosystem.snapshot(wb.HOME.parent, {mod: project}, [mod])[mod] != revision):
        raise ValueError("Select the current clean primary revision")


def editorial(mod, revision, decision, reviewer, note, area="editorial", evidence=None):
    project = standalone(wb.catalog()[0], mod)[mod]
    if decision not in ("approved", "changes") or not reviewer.strip() or not note.strip():
        raise ValueError("Record the reviewer and the reason for the editorial decision")
    require_clean(project, mod, revision)
    record = dict(mod=mod, revision=revision, decision=decision, reviewer=reviewer.strip(), note=note.strip())
    if area != "editorial":
        gate = report(mod)["items"][0]["gates"].get(area, {})
        if area not in ("dependencies","watch") or not evidence or gate.get("reviewKey") != evidence:
            raise ValueError("Review the current findings and supply the matching review key")
        record.update(area=area, evidence=evidence)
        require_clean(project, mod, revision)
    with wb.database() as con:
        wb.append(con, "editorial" if area == "editorial" else "release-review", wb.now(), record)
    return record


def reviewed_gate(area, gate, reviews):
    if gate.get("status") != "REVIEW" or (area == "watch" and not gate.get("verified")):
        return gate
    # A new candidate or a different attempt needs a new assessment. A cache renewal alone does not.
    payload = {k:v for k,v in gate.items() if k != "checked_at"}
    if area == "dependencies" and "items" in payload:
        # Runtime observations accompany the candidate comparison but have a separate lifecycle.
        payload["items"] = [{k:v for k,v in row.items() if k != "tested"} for row in gate["items"]]
    key = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    decision = next((r for r in reviews if r.get("area") == area and r["evidence"] == key
                     and r["revision"] == gate["revision"] and r["mod"] == gate["mod"]), None)
    return dict(gate, reviewKey=key, review=decision, auditStatus="REVIEW",
                status="PASS" if decision and decision["decision"] == "approved" else "REVIEW")


def artifacts(data, project, mod, revision, version):
    """Check the latest full attempt. Never fall back to a pass behind a newer failed job."""
    from playtest.sync_jar import digest, mod_ids
    from workbench_maintenance import check_manifest
    jobs = parity_attempts(data, mod, revision)
    for job in jobs:
        if job["state"] != "PASS":
            return dict(status="BLOCKED", reason="Latest parity attempt is "+job["state"], source=job["id"])
        if job["spec"]["scope"] == "Full":
            break
    else:
        return dict(status="BLOCKED", reason="No complete set of pinned jars for this revision")
    if set(job["spec"].get("targets", project["targets"])) != set(project["targets"]):
        return dict(status="BLOCKED", reason="Parity archive inputs differ", source=job["id"])
    jars = job.get("artifacts", {})
    bad = []
    for target in project["targets"]:
        try:
            jar = jars[target]
            file = artifact_path(jar["sha512"])
            ecosystem.validate_standalone_jar(file, project["modId"], target)
            fabric = target.endswith("-fabric")
            with zipfile.ZipFile(file) as archive:
                if len(archive.namelist()) != len(set(archive.namelist())):
                    raise ValueError("Duplicate JAR entry")
                check_manifest(archive.read("fabric.mod.json" if fabric else "META-INF/neoforge.mods.toml"),
                               fabric, project["modId"], version)
            if (jar["name"] != f"{project['modId']}-{target}-{version}.jar"
                    or digest(file) != jar["sha512"]
                    or mod_ids(file, target.rsplit("-", 1)[1]) != {project["modId"]}):
                bad.append(target)
        except (KeyError, ValueError, OSError, TypeError, zipfile.BadZipFile):
            bad.append(target)
    if bad or set(jars) != set(project["targets"]):
        return dict(status="BLOCKED", reason="Missing, damaged or mismatched jars", targets=bad, source=job["id"])
    return dict(status="PASS", source=job["id"], jars=jars)


def validate_server(row, root, revision, jars):
    target = row.get("target")
    if not isinstance(target, str) or target not in jars or row.get("revision") != revision:
        raise ValueError("Expected a current packaged-server target and revision")
    game, loader = target.rsplit("-", 1)
    props = ecosystem.properties(root / "versions" / target / "gradle.properties")
    jar = jars[target]
    expected = dict(status="PASS", minecraft=game, loader=loader, jar=jar["name"], sha512=jar["sha512"],
                    version=props["fabric_loader_version" if loader == "fabric" else "neo_version"],
                    api=props["fabric_api_version"] if loader == "fabric" else None)
    dog = row.get("summoned")
    if (any(row.get(k) != value for k, value in expected.items())
            or not isinstance(dog, list) or len(dog) != 4
            or not all(type(x) is int and -(2**31) <= x < 2**31 for x in dog)
            or not any(dog) or dog != row.get("reopened")
            or not all(type(x) is int for x in row["reopened"])):
        raise ValueError(f"{target} needs the pinned jar, matching loader and same Frenchie after restart")
    return dict(expected, target=target, revision=revision, summoned=dog, reopened=dog)


def server_record(mod, files):
    project = standalone(wb.catalog()[0], mod)[mod]
    if not project.get("packagedServer"):
        raise ValueError("This mod has no registered packaged-server check")
    root = wb.HOME.parent / project["checkout"]
    revision = ecosystem.git(root, "rev-parse", "HEAD")
    require_clean(project, mod, revision)
    pinned = artifacts(wb.snapshot(), project, mod, revision, ecosystem.properties(root / "gradle.properties")["mod_version"])
    if pinned["status"] != "PASS":
        raise ValueError(pinned["reason"])
    records = {}
    for path in files:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(raw, dict):
            raise ValueError("Expected a packaged-server JSON object")
        row = validate_server(raw, root, revision, pinned["jars"])
        if row["target"] in records:
            raise ValueError("Duplicate packaged-server target")
        records[row["target"]] = dict(row, mod=mod)
    require_clean(project, mod, revision)
    with wb.database() as con:
        for row in records.values():
            key = hashlib.sha256(json.dumps(row, sort_keys=True).encode()).hexdigest()
            wb.append(con, "packaged-server", wb.now(), row, "server-" + key)
    return dict(mod=mod, revision=revision, recorded=sorted(records))


def server_summary(mod, revision, project, pinned):
    root = wb.HOME.parent / project["checkout"]
    passed = {}
    if pinned["status"] == "PASS":
        with wb.database(readonly=True) as con:
            for row in wb.rows(con, "packaged-server"):
                if row.get("mod") != mod or row.get("revision") != revision:
                    continue
                try:
                    valid = validate_server(row, root, revision, pinned["jars"])
                except ValueError:
                    continue
                passed.setdefault(valid["target"], row["id"])
    missing = sorted(set(project["targets"]) - set(passed))
    reason = f"{len(passed)}/{len(project['targets'])} packaged servers retained the same Frenchie after restart."
    if missing:
        reason += " Missing current evidence for " + ", ".join(missing)
    return dict(status="REVIEW" if missing else "PASS", reason=reason, missing=missing, evidence=passed)


def evaluate(data, coverage, gates, review):
    """Summarize actual observations separately from the automatic scheduler's chosen scope."""
    mod, rev = coverage["mod"], coverage["revision"]
    targets = coverage["targets"]
    state = {}
    for target in targets:
        state[target] = coverage["builds"].get(target, "UNTESTED")
    gates["builds"] = dict(status="PASS" if state and set(state.values()) == {"PASS"} else "BLOCKED",
                           targets=state)
    latest = {}
    for row in data["restarts"]:
        if row["mod"] == mod and row["revision"] == rev and not row.get("dirty"):
            latest.setdefault((row["target"], row["scenario"]), row)
    failures = [r["id"] for r in latest.values() if r["outcome"] != "PASS"]
    restart = [r["id"] for r in latest.values() if r["players"] >= 2 and r["outcome"] == "PASS"]
    live = coverage["twoPlayerGameTest"] if mod != "frenchies" else None
    if live == "FAIL":
        failures.extend(coverage["twoPlayerIds"][:1])
    gaps = []
    if not restart:
        gaps.append("Two-player save and restart")
    if live not in ("PASS", None):
        gaps.append("Live two-player GameTest")
    if not coverage["explorationRuns"]:
        gaps.append("Generated actions")
    alerts = [r for r in data["maintenance"] if r["mod"] == mod and r["priority"] == 0]
    gates["gameplay"] = dict(status="BLOCKED" if failures else "REVIEW" if gaps else "PASS",
                             gaps=gaps, failures=failures, restarts=restart, live=live,
                             liveTarget=coverage["twoPlayerTarget"], liveEvidence=coverage["twoPlayerIds"][:1],
                             explorations=coverage["explorationRuns"])
    gates["alerts"] = dict(status="BLOCKED" if alerts else "PASS", items=alerts)
    related = [r for r in data["matrix"] if mod in r["mods"] and "wands" not in r["mods"]
               and not r["check"].startswith("build-")
               and r["target"] in targets]
    # Provider runs and combined controls must cover every applicable loader and version.
    integrations = [r for r in data.get("integrations", []) if mod in r["mods"]]
    related.extend(dict(check=r["suite"], target=r["target"], status=r["status"])
                   for r in integrations if r["status"] != "UNAVAILABLE")
    missing = sorted({r["check"] + "/" + r["target"] for r in related if r["status"] != "PASS"})
    failed = any(r["status"] in ("FAIL", "BLOCKED") for r in related)
    gates["compatibility"] = dict(status="BLOCKED" if failed else "REVIEW" if missing or not related else "PASS",
                                  withoutCurrentPass=missing, matrix=related,
                                  scope="Current results on each applicable version and loader.")
    approved = bool(review and review["decision"] == "approved" and review["revision"] == rev
                    and review["mod"] == mod)
    gates["editorial"] = dict(status="PASS" if approved else "REVIEW",
                              review=review)
    for key in ("dependencies", "marketing", "watch"):
        item = gates[key]
        if not rev or item.get("revision") != rev:
            gates[key] = dict(status="UNKNOWN", reason="No matching evidence", observedRevision=item.get("revision"))
    if approved and gates["marketing"]["status"] == "REVIEW":
        gates["marketing"] = dict(gates["marketing"], status="PASS", auditStatus="REVIEW", reviewed=True)
    blocked = [k for k, g in gates.items() if g["status"] in ("BLOCKED", "FAIL")]
    pending = [k for k, g in gates.items() if k not in blocked and g["status"] != "PASS"]
    return dict(mod=mod, revision=rev, status="BLOCKED" if blocked else "REVIEW" if pending else "READY",
                blocked=blocked, pending=pending, gates=gates)


def patch_parent(root, revision):
    """Recognize only a single-parent, regular-file, one-line patch increment."""
    def git(*args):
        return subprocess.check_output(["git", "-C", root, *args], stderr=subprocess.DEVNULL)

    if not re.fullmatch("[a-f0-9]{40}", revision or ""):
        return
    parents = git("show", "-s", "--format=%P", revision).decode().strip().split()
    if len(parents) != 1:
        return
    parent, = parents
    diff = git("diff-tree", "--no-commit-id", "--no-renames", "-r", "--raw", "-z",
               parent, revision, "--")
    if not re.fullmatch(rb":100644 100644 [0-9a-f]+ [0-9a-f]+ M\0gradle\.properties\0", diff):
        return
    old, new = (git("show", ref + ":gradle.properties") for ref in (parent, revision))
    field = rb"(?m)^mod_version=(\d+\.\d+\.)(0|[1-9]\d*)(?=\r?$)"
    matches = list(re.finditer(field, old))
    if len(matches) != 1 or len(re.findall(rb"(?m)^\s*mod_version\b", old)) != 1:
        return
    before = matches[0]
    increment = str(int(before[2]) + 1).encode()
    if old[:before.start(2)] + increment + old[before.end(2):] == new:
        return parent, (before[1] + before[2]).decode(), (before[1] + increment).decode()


def integration_context(mod, parent, data, history, projects, contracts):
    import workbench_integrations as integrations
    suites = integrations.suites()
    states = dict(data["revisions"], **{mod: parent})
    results = []
    for row in data["integrations"]:
        if mod not in row["mods"] or row["status"] == "UNAVAILABLE":
            continue
        name, target = row["suite"], row["target"]
        planned = integrations.plan_row(name, suites[name], target, projects, states, contracts)
        prior = next((r for r in history if r["suite"] == name and r["target"] == target
                      and r["revisions"].get(mod) == parent), None)
        item = dict(suite=name, target=target, delivery=row["status"], source="UNTESTED")
        if prior:
            item.update(source=prior["status"], receipt=prior["id"])
            changed = [k for k in ("pins", "runnerInputs", "revisions") if prior.get(k) != planned.get(k)]
            if changed or not planned.get("key") or planned["key"] != prior["key"]:
                item["stale"] = changed or ["suite inputs"]
            elif prior["status"] == "PASS":
                try:
                    integrations.verify_evidence(prior)
                except integrations.ERRORS:
                    item["stale"] = ["evidence"]
        results.append(item)
    return results


def compare_patch(data, project, coverage, delivered=None):
    """Context only. Never feed comparison results into release or merge decisions."""
    import workbench_maintenance as maintenance
    mod, revision = coverage["mod"], coverage["revision"]
    try:
        pair = patch_parent(wb.HOME.parent / project["checkout"], revision)
    except (ValueError, OSError, subprocess.SubprocessError):
        return
    if not pair:
        return
    parent, old, new = pair
    if delivered is None:
        delivered = artifacts(data, project, mod, revision, new)
    prior, = wb.coverage({mod: project}, {mod: parent}, data["jobs"], [], [], [], [])
    source = artifacts(data, project, mod, parent, old)
    targets = {}
    for target in project["targets"]:
        comparison = "MISSING"
        if target in source.get("targets", []) or target in delivered.get("targets", []):
            comparison = "INVALID"
        elif "targets" in source or "targets" in delivered:
            comparison = "INCOMPLETE SET"
        if source["status"] == delivered["status"] == "PASS":
            try:
                versions = maintenance.patch_pair(source["jars"][target], delivered["jars"][target],
                                                  project["modId"], target)
                comparison = "VERSION_ONLY" if versions == (old, new) else "DIFFERENT"
            except (KeyError, TypeError, ValueError, OSError, RuntimeError, zipfile.BadZipFile):
                comparison = "INVALID"
        targets[target] = dict(source=prior["builds"].get(target, "UNTESTED"),
                               delivery=coverage["builds"].get(target, "UNTESTED"), archive=comparison)
    projects, contracts = wb.catalog()
    with wb.database(readonly=True) as con:
        checks = integration_context(mod, parent, data, list(wb.rows(con, "integration")), projects, contracts)
    def passes(side):
        return sum(t[side] == "PASS" for t in targets.values())
    matches = sum(t["archive"] == "VERSION_ONLY" for t in targets.values())
    valid = sum(c["source"] == "PASS" and "stale" not in c for c in checks)
    historical = sum(c["source"] == "PASS" for c in checks)
    total = len(targets)
    summary = (f"Source {old} ({parent[:8]}) {passes('source')}/{total} builds, "
               f"{historical} prior integration passes ({valid} with current inputs and evidence). "
               f"Delivery {new} ({revision[:8]}) {passes('delivery')}/{total} builds, "
               f"{matches}/{total} JARs verified version-only. Parent results are context only.")
    return dict(source=parent, delivery=revision, sourceArchive=source.get("source"),
                deliveryArchive=delivered.get("source"), targets=targets, integrations=checks, summary=summary)


def hosted_failure(project, revision):
    from workbench_network import github
    repo = project["repository"]
    ci = github(wb.HOME, repo.split("/")[-1], revision)
    if ci and ci["state"] == "Failed":
        return dict(status="BLOCKED", revision=revision, observed=ci["observed"],
                    reason="GitHub Actions failed on this revision.",
                    runs=[f"https://github.com/{repo}/actions/runs/{run}" for run in ci["failedRuns"]])


def inspect(data, project, coverage, reviews, dependency):
    import workbench_marketing as marketing
    import workbench_watch as watch
    mod, rev = coverage["mod"], coverage["revision"]
    root = wb.HOME.parent / project["checkout"]
    review = next((r for r in reviews if "area" not in r and r["mod"] == mod and r["revision"] == rev), None)
    gates = {"dependencies": dependency}
    try:
        require_clean(project, mod, rev)
        if failure := hosted_failure(project, rev):
            gates["github"] = failure
        problems = ecosystem.check_layout(wb.HOME.parent, project, "26.3-fabric")
        if problems:
            raise ValueError(", ".join(problems))
        version = ecosystem.properties(root / "gradle.properties")["mod_version"]
        gates["artifacts"] = artifacts(data, project, mod, rev, version)
        if project.get("packagedServer"):
            gates["packagedServers"] = server_summary(mod, rev, project, gates["artifacts"])
        gates["watch"] = watch.summary(mod, rev)
        gates["marketing"] = marketing.report(mod)
        for area in ("dependencies","watch"):
            gates[area] = reviewed_gate(area, gates[area], reviews)
        require_clean(project, mod, rev)
    except (KeyError, OSError, ValueError, subprocess.CalledProcessError) as exc:
        blocked = {"inputs": dict(status="BLOCKED", reason=str(exc)[:500])}
        if "github" in gates:
            blocked["github"] = gates["github"]
        return dict(mod=mod, revision=rev, status="BLOCKED", blocked=list(blocked), pending=[], gates=blocked)
    from workbench_campaign import plan_status
    gates["marketingPlan"] = plan_status(mod, rev)
    result = evaluate(data, coverage, gates, review)
    try:
        comparison = compare_patch(data, project, coverage, gates["artifacts"])
        if comparison:
            result["patchEvidence"] = comparison
            gates["builds"]["reason"] = comparison["summary"]
    except (KeyError, ValueError, TypeError, OSError, subprocess.SubprocessError):
        gates["builds"]["reason"] = "Patch comparison unavailable. Only exact-revision checks count."
    result.update(version=version, branch=project["branch"], repository=project["repository"],
                  actions=[r for r in data["maintenance"] if r["mod"] == mod])
    return result


def gather(data, projects, mod=None):
    import workbench_dependencies as deps
    selected = standalone(projects, mod)
    dependency = {}
    for name in selected:
        try:
            dependency[name] = deps.report(name, data["revisions"].get(name))
        except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as exc:
            dependency[name] = dict(mod=name, status="UNKNOWN", reason=str(exc)[:500], items=[])
    with wb.database(readonly=True) as con:
        reviews = list(wb.rows(con, "editorial")) + list(wb.rows(con, "release-review"))
    items = [inspect(data, selected[c["mod"]], c, reviews, dependency[c["mod"]])
             for c in data["coverage"] if c["mod"] in selected]
    return dict(asOf=data["asOf"], items=items, dependencies=list(dependency.values()))


def production_record(item, project):
    import workbench_release_binding as production
    mod, revision = item["mod"], item["revision"]
    require_clean(project, mod, revision)
    source = wb.HOME.parent / project["checkout"]
    if item["status"] != "READY" or item["pending"] or item["blocked"]:
        raise ValueError("Release must be READY with no unresolved decisions")
    gates = item["gates"]
    jars = gates["artifacts"]["jars"]
    record = production.record(wb.HOME, source, project["repository"], revision, item["version"], jars)
    if ({k: v["status"] for k, v in gates.items()} != record["gates"]
            or gates["builds"]["targets"] != {k: "PASS" for k in jars}
            or set(project["targets"]) != set(jars)):
        raise ValueError("Readiness gates or targets changed before export")
    review = gates["editorial"]["review"]
    if (not review or review["decision"] != "approved" or review["revision"] != revision
            or review["mod"] != mod):
        raise ValueError("Missing editorial approval on this revision")
    require_clean(project, mod, revision)
    return record


def export_packet(item, project, base=None):
    import workbench_marketing as marketing
    mod, revision = item["mod"], item["revision"]
    require_clean(project, mod, revision)
    directory = wb.DATA / "releases" / mod / revision / uuid.uuid4().hex[:12]
    directory.mkdir(parents=True)
    draft = marketing.packet(mod, base=base, output=directory / "marketing.md")
    if draft["revision"] != revision or not draft.get("output"):
        raise ValueError(f"Could not prepare marketing copy for {mod} at this revision")
    require_clean(project, mod, revision)
    path = directory / "readiness.json"
    tmp = directory / "report.tmp"
    tmp.write_text(json.dumps(dict(item, generated=wb.now()), indent=2)+"\n", encoding="utf8")
    tmp.replace(path)
    if item["status"] == "READY":
        import workbench_release_binding as production
        # Marketing preparation may have overlapped a later test or review. Read all gates again.
        fresh, = report(mod)["items"]
        record = production_record(fresh, project)
        if record != production_record(item, project):
            raise ValueError("Release changed during export. Reassess the candidate.")
        tag = directory / "production-tag.json"
        tag.write_bytes(production.canonical(record) + b"\n")
        item["productionTag"] = str(tag)
    return str(directory)


def report(mod=None, export=False, strict=False, base=None, verify_tag=False):
    if verify_tag and (not mod or export):
        raise ValueError("Select a single mod for --verify-tag without --export")
    if base and not (export and mod):
        raise ValueError("Choose one mod and --export when specifying a release base")
    projects, _ = wb.catalog()
    result = gather(wb.snapshot(), projects, mod)
    if verify_tag:
        import workbench_release_binding as production
        item, = result["items"]
        project = projects[mod]
        item["verifiedTagObject"] = production.verify_tag(
            wb.HOME.parent / project["checkout"], production_record(item, project))
    if export:
        for item in result["items"]:
            if "inputs" not in item["blocked"]:
                item["packet"] = export_packet(item, projects[item["mod"]], base)
    result["ready"] = bool(result["items"]) and all(r["status"] == "READY" for r in result["items"])
    result["strict"] = strict
    # Dependency details are already in the individual gates.
    del result["dependencies"]
    return result
