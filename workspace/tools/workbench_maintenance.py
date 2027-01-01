"""Rank actionable gaps from the current primary revisions without dispatching work."""
from datetime import datetime, timezone
import hashlib
import io
import json
import zipfile
import re
import tomllib

import workbench as wb
from workbench_queue import parity_attempts, PENDING

SCENARIOS = {"builders-workshop": "brush", "hammer": "hammer", "frenchies": "frenchies",
             "florafauna": "florafauna"}
CLI = "python -B tools/workbench.py "
TARGET = "26.3-fabric"


def check_manifest(raw, fabric, mod_id, version):
    raw_meta = raw.decode("utf-8-sig")
    if fabric:
        meta = json.loads(raw_meta)
        identity = meta["id"]
    else:
        meta, = tomllib.loads(raw_meta)["mods"]
        identity = meta["modId"]
    if identity != mod_id or meta["version"] != version:
        raise ValueError("Packaged identity or version mismatch")


def patch_pair(before, after, mod_id, target):
    """Compare archived jar contents, allowing only the declared mod version to change."""
    from workbench_queue import artifact_path
    fabric = target.endswith("-fabric")
    manifest = "fabric.mod.json" if fabric else "META-INF/neoforge.mods.toml"

    def contents(artifact):
        name = re.fullmatch(re.escape(f"{mod_id}-{target}-") + r"(\d+\.\d+\.\d+)\.jar", artifact["name"])
        if not name:
            raise ValueError("Unexpected artifact name")
        version = name[1].encode()
        raw = artifact_path(artifact["sha512"]).read_bytes()
        if hashlib.sha512(raw).hexdigest() != artifact["sha512"]:
            raise ValueError("Archive digest mismatch")
        with zipfile.ZipFile(io.BytesIO(raw)) as jar:
            names = jar.namelist()
            if len(set(names)) != len(names):
                raise ValueError("Duplicate entry")
            entries = {key: jar.read(key) for key in names}
        check_manifest(entries[manifest], fabric, mod_id, name[1])
        field = (b'"version": "' if fabric else b'version="') + version + b'"'
        if entries[manifest].count(field) != 1:
            raise ValueError("Unrecognized version field")
        entries[manifest] = entries[manifest].replace(field, b'<version>')
        return name[1], entries

    old, left = contents(before)
    new, right = contents(after)
    if old != new and left == right:
        return old, new


def restart_context(data, mod, source):
    previous = next((r for r in data["restarts"] if r["mod"] == mod and r.get("target") == TARGET
                     and r["players"] >= 2 and not r.get("dirty") and not r.get("local")), None)
    if not previous or previous["outcome"] != "PASS" or not previous.get("source"):
        return ""
    jobs = {j["id"]: j for j in data["queue"] if j["kind"] == "parity" and j["mod"] == mod
            and j["state"] == "PASS" and not j["spec"]["dirty"]}
    try:
        prior = jobs[previous["source"]]
        old = prior["artifacts"][TARGET]
        if (prior["spec"]["revision"] != previous["revision"]
                or previous["jars"].get(old["name"]) != old["sha512"]):
            return ""
        versions = patch_pair(old, jobs[source]["artifacts"][TARGET], previous["modId"], TARGET)
        if versions:
            return (f" {previous['id']} passed on {previous['revision'][:12]}. Verified {TARGET} jar"
                    f" entries differ only in declared version ({versions[0]} to {versions[1]})."
                    " Exact-version check remains due.")
    except (KeyError, TypeError, OSError, ValueError, zipfile.BadZipFile, RuntimeError):
        pass
    return ""


def suggestions(data, projects=None):
    for coverage in data["coverage"]:
        mod, revision = coverage["mod"], coverage["revision"]
        if mod not in SCENARIOS:
            continue

        def issue(priority, title, reason, command=None, source=None):
            return dict(mod=mod, revision=revision, priority=priority, title=title, reason=reason,
                        command=command, source=source)

        if not revision or revision.endswith("+dirty"):
            yield issue(0, "Check the primary checkout", "No clean revision to verify.")
            continue

        for path in (wb.HOME.parent / mod / "main/retired-targets").glob("*/retirement.json"):
            try:
                info = json.loads(path.read_text(encoding="utf8"))
                due = datetime.fromisoformat(info["removeAfter"])
                if due <= datetime.now(timezone.utc):
                    yield issue(2, "Remove retired Minecraft "+path.parent.name,
                                "The replacement has been released for a calendar month.",
                                "./skills/minecraft-release-maintenance/scripts/Get-ReleaseInventory.ps1 -PolicyOnly")
            except (ValueError, TypeError, KeyError, OSError):
                yield issue(0, "Inspect patch retirement record", str(path.relative_to(wb.HOME.parent)))

        def current(kind):
            return [r for r in data[kind] if r["mod"] == mod and r.get("revision") == revision
                    and not r.get("dirty") and not r.get("historical")]

        builds = coverage["builds"]
        jobs = parity_attempts(data, mod, revision)
        pending = jobs[0] if jobs and jobs[0]["state"] in PENDING else None
        source = None
        full_archive = False
        for job in jobs:
            if job["state"] != "PASS":
                break
            if job["spec"].get("scope") == "Full":
                full_archive = True
                from workbench_release import artifacts
                project = (projects or wb.catalog()[0])[mod]
                try:
                    version = wb.ecosystem.mod_metadata(wb.HOME.parent / project["checkout"])["mod_version"]
                    result = artifacts(data, project, mod, revision, version)
                    if result["status"] == "PASS":
                        source = result["source"]
                except (ValueError, KeyError, OSError):
                    pass
                break
            if TARGET in job.get("artifacts", {}) and re.fullmatch("[0-9a-f]{32}", job["id"]):
                source = job["id"]
                break
        missing = [t for t in coverage["targets"] if builds.get(t) != "PASS"]
        if pending:
            yield issue(1, "Parity already scheduled", pending["state"], CLI+"queue list", pending["id"])
        elif "FAIL" in builds.values() or (jobs and jobs[0]["state"] != "PASS"):
            yield issue(0, "Inspect failed parity", "Review the latest attempt before retrying.",
                        CLI+"triage --mod "+mod, jobs[0]["id"] if jobs else None)
        elif missing or not source:
            scope = "Full" if missing or full_archive or TARGET != wb.ecosystem.ITERATION_TARGET else "Iterate"
            yield issue(2, "Prepare a pinned build", f"{len(missing)} targets lack a pass." if missing
                        else "Full archive verification failed." if full_archive else "No pinned 26.3 Fabric artifact.",
                        CLI+f"queue add {mod} --scope {scope}")

        latest_cases = {}
        for row in data.get("sequenceCases", []):
            if row["mod"] == mod and row["revision"] == revision and not row.get("dirty"):
                latest_cases.setdefault(row["case"], row)
        for row in latest_cases.values():
            if row["outcome"] != "PASS":
                yield issue(0, "Inspect permanent regression", row["case"] + " " + row["outcome"],
                            CLI+f"explore {SCENARIOS[mod]} --steps 1", row["id"])
        samples = [r for r in data["explorations"] if r["mod"] == mod]
        if any(r.get("replayOf") for r in samples):
            import workbench_cases
            for match in workbench_cases.candidates(samples):
                ids = [match[k] for k in ("failure", "replay", "control")]
                if all(re.fullmatch("[0-9a-f]{32}", key) for key in ids):
                    yield issue(3, "Save confirmed regression", match["case"],
                                CLI+f"explore promote {ids[0]} --replay {ids[1]} --control {ids[2]} "
                                    "--checkout ../workspace-config", ids[0])
        cases = [r for r in current("explorations") if not r.get("replayOf")]
        cleared = {r["replayOf"] for r in current("explorations") if r.get("control")
                   and r.get("replayOf") and r["outcome"] == "PASS"}
        failed = next((r for r in cases if r["outcome"] != "PASS" and r["id"] not in cleared), None)
        if failed:
                key = failed["id"]
                replay = CLI+"explore replay "+key if re.fullmatch("[0-9a-f]{32}", key) else None
                yield issue(0, "Replay the failing sequence", failed["outcome"], replay, key)
        elif not cases:
            yield issue(4, "Explore generated actions", "No generated sequences for this revision.",
                        CLI+f"explore {SCENARIOS[mod]} --seed 20261220 --steps 128 --runs 16")

        frenchies = mod == "frenchies"
        if not frenchies and coverage["twoPlayerGameTest"] != "PASS":
            if coverage["twoPlayerGameTest"] == "FAIL":
                yield issue(0, "Inspect multiplayer failure", "Check selection and server log.",
                            CLI+"triage --mod "+mod, coverage["twoPlayerIds"][0])
            else:
                yield issue(4, "Exercise two players", "No current single-session GameTest.",
                            "./Invoke-WorkbenchMultiplayer.ps1 -Mod "+mod)
        restarts = current("restarts")
        latest = {}
        for row in restarts:
            latest.setdefault(row["scenario"], row)
        for row in latest.values():
            if row["outcome"] == "FAIL":
                yield issue(0, "Inspect failed restart", row["failure"], CLI+"triage --mod "+mod, row["id"])
        if not any(r["players"] >= 2 for r in latest.values()):
            if frenchies:
                yield issue(3, "Verify two-player restart", "Check both teams and cargo.",
                            "./Invoke-WorkbenchEndurance.ps1 -Ticks 1600")
            elif source:
                reason = "Check ownership in a reopened world." + restart_context(data, mod, source)
                yield issue(3, "Verify two-player restart", reason,
                            f"./Invoke-WorkbenchPersistence.ps1 -SourceId {source} -TwoPlayers", source)
        if not frenchies and "field-day-station" not in latest and source:
            yield issue(5, "Verify station persistence", "Check the independent zero-player case.",
                        f"./Invoke-WorkbenchPersistence.ps1 -SourceId {source}", source)

        measurements = current("benchmarks")
        if source and not measurements:
            yield issue(5, "Measure station performance", "No benchmark for this revision.",
                        f"./Invoke-WorkbenchBenchmark.ps1 -SourceId {source}", source)
        for kind, name in [("capture", "visual"), ("benchmark", "performance")]:
            refs = [r for r in data["baselines"] if r["mod"] == mod and r["group"][0] == kind]
            if not refs:
                if kind == "capture" or measurements:
                    yield issue(6, "Select a "+name+" reference", "Review the input before approving it.",
                                source=measurements[0]["id"] if kind == "benchmark" else None)
            for ref in refs:
                result = next((r for r in current("regressions") if r["baseline"] == ref["id"]), None)
                if result and result["status"] != "PASS":
                    reason = result.get("reason", result["status"])
                    if result.get("metrics"):
                        exceeded = [k for k,v in result["metrics"].items() if v["exceeded"]]
                        reason = ", ".join(exceeded) + " exceeded budget."
                        if result.get("sameJar") and result.get("sameWorld"):
                            reason += " Same jar and world. Check run variability."
                    yield issue(0, "Review "+name+" comparison", reason, source=result["id"])
                elif not result and kind == "capture":
                    yield issue(5, "Capture "+ref["group"][3], "Repeat setup " + ref["group"][4],
                                source=ref["id"])
                elif not result and measurements:
                    key = measurements[0]["id"]
                    if key == ref["source"] and source:
                        yield issue(5, "Repeat the reference workload", "Use an independent server process.",
                                    f"./Invoke-WorkbenchBenchmark.ps1 -SourceId {source}", source)
                    elif key != ref["source"]:
                        yield issue(5, "Compare performance", "Check the current measurement.",
                                    CLI+"baseline check "+key, key)


def rank(data, projects=None):
    return sorted(suggestions(data, projects), key=lambda r: (r["priority"], r["mod"], r["title"]))


def plan(mod=None):
    if mod and mod not in SCENARIOS:
        raise ValueError("Unknown standalone mod")
    import workbench_release as release
    data = wb.snapshot()
    items = [r for r in data["maintenance"] if mod is None or r["mod"] == mod]
    projects, _ = wb.catalog()
    comparisons = {}
    for coverage in data["coverage"]:
        key = coverage["mod"]
        if key not in SCENARIOS or (mod and mod != key):
            continue
        project = projects[key]
        comparison = release.compare_patch(data, project, coverage)
        if comparison:
            comparisons[key] = comparison
    return dict(next=items[0] if items else None, items=items, patchEvidence=comparisons)
