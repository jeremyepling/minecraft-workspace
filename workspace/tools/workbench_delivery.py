"""Read-only Delivery projection. Snapshot refresh never contacts GitHub or runs checks."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import uuid

from playtest import riverside_delivery as pack
import workbench_preview as builds


def instant(value):
    try:
        stamp = datetime.fromisoformat(value)
        if stamp.tzinfo:
            return stamp.astimezone(timezone.utc)
    except (TypeError, ValueError, OverflowError):
        pass


def observe_releases(workspace):
    """Explicit, bounded GitHub observation. No Actions, draft releases or inferred tags."""
    projects = json.loads((workspace / "ecosystem.json").read_text(encoding="utf-8-sig"))["projects"]
    repositories = [p["repository"] for p in projects if p.get("modId") in pack.IDS]
    queries = []
    for i, repo in enumerate(repositories):
        if not re.fullmatch(r"jeremyepling/[\w.-]+", repo):
            raise ValueError("Unexpected repository")
        queries.append(f'r{i}:repository(owner:"jeremyepling",name:"{repo.split("/")[1]}")'
                       '{latestRelease{tagName publishedAt isDraft isPrerelease tagCommit{oid}}}')
    raw = subprocess.check_output(["gh", "api", "graphql", "-f", "query=query {" + " ".join(queries) + "}"],
                                  timeout=30, stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                  env=dict(os.environ, GH_PROMPT_DISABLED="1"))
    data = json.loads(raw)["data"]
    result = {repo: data[f"r{i}"]["latestRelease"] for i, repo in enumerate(repositories)}
    path = workspace / ".workbench/official-releases.json"
    temp = path.with_suffix("." + uuid.uuid4().hex + ".tmp")
    temp.write_text(json.dumps(dict(at=datetime.now(timezone.utc).isoformat(), releases=result)), encoding="utf8")
    temp.replace(path)
    print(f"Observed {len(result)} repositories, {sum(bool(r) for r in result.values())} published releases")


def publication(home, repo):
    try:
        record = json.loads((home / "official-releases.json").read_bytes())
        release = record["releases"][repo]
        observed = instant(record["at"]).isoformat()
        if release is None:
            return dict(observed=observed)
        if (release["isDraft"] is False and release["isPrerelease"] is False
                and builds.REV.fullmatch(release["tagCommit"]["oid"])
                and re.fullmatch(r"v?\d+(?:\.\d+){1,4}", release["tagName"])):
            return dict(observed=observed, tag=release["tagName"], revision=release["tagCommit"]["oid"],
                        published=instant(release["publishedAt"]).isoformat())
    except (AttributeError, KeyError, TypeError, OSError, ValueError):
        pass
    return {}


def batch(folder, name, checkout, jobs):
    """Bind an approval to the exact committed manifest and the named passing pack check."""
    try:
        with (folder / (name + ".json")).open("rb") as stream:
            record = json.load(stream)
            written = datetime.fromtimestamp(os.fstat(stream.fileno()).st_mtime, timezone.utc)
        rev = record["revision"]
        if not builds.REV.fullmatch(rev):
            return {}
        job = jobs[record["job"]]
        spec = job["spec"]
        if (job["mod"] != "riverside" or job["kind"] != "project" or job["state"] != "PASS"
                or spec["scope"] != "Full" or spec["dirty"] or spec["revision"] != rev
                or not job["projectChecks"] or job["projectChecks"] != spec["targets"]
                or instant(job["completed"]) > written):
            return {}
        manifest = builds.git(checkout, "show", rev + ":riverside/pack.json")
        if hashlib.sha256(manifest.encode()).hexdigest() != spec["pack"]["manifestSha256"]:
            return {}
        pins = pack.pins(json.loads(manifest))
        source = builds.git(checkout, "show", rev + ":riverside/pack.py")
        version, = re.findall(r"""(?m)^VERSION\s*=\s*['"](\d+\.\d+\.\d+)['"]""", source)
        if (version != record["version"] or not record["changes"]
                or any(pin["new"] != pins[key] for key, pin in record["changes"].items())):
            return {}
        return dict(version=version, pins=pins, revision=rev, written=written,
                    sources={k: record["sources"][k] for k in record["changes"]})
    except (KeyError, AttributeError, TypeError, OverflowError, *builds.GIT_ERRORS):
        return {}


def nightly(report, revisions, mod):
    """Keep unavailable provider coverage and stale inputs visible alongside the last run."""
    when = instant(report.get("finished"))
    if not when or report.get("preview") is not False:
        return {}
    result = dict(at=when.isoformat())
    if mod == "brine":
        return dict(result, state="outside")
    section = "riverside" if mod == "riverside" else "standalone"
    part = report.get(section, {})
    rows = [part] if section == "riverside" else [r for r in part.get("items", []) if r.get("mod") == mod]
    if not rows:
        return dict(result, state="blocked" if part.get("status") == "BLOCKED" else "unknown")
    if len(rows) != 1:
        return dict(result, state="unknown")
    row = rows[0]
    target = row.get("requestedRevision") or row.get("revision")
    integrations = report.get("integrations", {})
    cases = [r for r in integrations.get("items", []) if mod in r.get("mods", [])]
    unavailable = sum(r.get("status") == "UNAVAILABLE" for r in cases)
    if not target:
        state = "blocked" if row.get("status") == "BLOCKED" else "unknown"
    elif target != revisions.get(mod):
        state = "superseded"
    elif row.get("status") not in ("PASS", "REVIEW") or (
            section == "standalone" and integrations.get("status") == "BLOCKED"):
        state = "blocked"
    elif any(not r.get("revisions") or any(not revisions.get(m) or r["revisions"].get(m) != revisions[m]
                                           for m in r["mods"]) for r in cases):
        state = "superseded"
    elif any(r.get("status") not in ("PASS", "UNAVAILABLE") for r in cases):
        state = "blocked"
    elif section == "standalone" and (not row.get("verified") or "items" not in integrations):
        state = "unknown"
    else:
        state = "review" if row["status"] == "REVIEW" or unavailable else "pass"
    return dict(result, state=state, unavailable=unavailable, reused=bool(row.get("reused")))


def elapsed(start, end):
    if start and end and start <= end:
        return int((end - start).total_seconds())


def milestones(branch, revision, evidence, receipts, jobs, mod):
    """One clock per branch and commit. A Gradle marker is not a passing parity receipt."""
    def same(spec):
        return (spec.get("mod") == mod and spec.get("revision") == revision and spec.get("branch") == branch
                and spec.get("dirty") is False and builds.TARGET in spec.get("targets", []))

    starts = [instant(j.get("queued")) for j in jobs.values()
              if j["kind"] == "parity" and j["state"] != "CANCELLED" and same(j["spec"])]
    starts += [instant(r.get("stamp")) for r in evidence["jobs"] if same(r)
               and jobs.get(r.get("queueId"), {}).get("state") != "CANCELLED"]
    start = min(filter(None, starts), default=None)
    completed = {}
    hashes = set()
    for run, digest, source in receipts:
        if run.get("revision") != revision or not isinstance(digest, str) or not builds.DIGEST.fullmatch(digest):
            continue
        hashes.add(digest)
        if source != "Parity" or not same(run):
            continue
        job = jobs.get(run.get("queueId"), run)
        end = instant(job.get("completed"))
        began = instant(run.get("stamp"))
        if end and start and began and start <= began <= end:
            for key in (("playable", "full") if run["scope"] == "Full" else ("playable",)):
                completed[key] = min(completed.get(key, end), end)
    return start, hashes, {key: elapsed(start, end) for key, end in completed.items()}


def enrich(home, projects, nodes, jars, evidence, local):
    jobs = {j["id"]: j for j in evidence["queue"] if j.get("id")}
    revisions = {n["mod"]: n.get("revision") for n in nodes if not n.get("dirty")}
    registry = {p["key"]: p for p in projects}
    pending = installed = {}
    invalid_pending = False
    if (root := os.environ.get("LOCALAPPDATA")) and "riverside" in registry:
        folder = Path(root) / "Riverside/gameplay-updates"
        checkout = home.parent.parent / registry["riverside"]["checkout"]
        installed = batch(folder, "installed", checkout, jobs)
        pending = batch(folder, "pending", checkout, jobs)
        invalid_pending = not pending and (folder / "pending.json").exists()
    approved = {} if invalid_pending else pending or installed
    report = evidence.get("nightly", {})
    for node in nodes:
        mod = node["mod"]
        if mod == "riverside" or "promotion" in node:
            node["night"] = nightly(report, revisions, mod)
        if "promotion" not in node:
            continue
        project = registry[mod]
        key = project["modId"]
        jar = jars.get(key, {})
        revision = node["promotion"]["comparison"]["main"].get("revision")
        flow = node["pipeline"] = dict(publication=publication(home, project["repository"]))
        if invalid_pending:
            flow["unmatched"] = True
        if approved:
            pin = approved["pins"][key]
            flow.update(approved=approved["version"], pin=pin["version"],
                        pinState="unknown" if not jar.get("sha256") else
                        "match" if pin["sha256"] == jar["sha256"] else "different",
                        pending=bool(pending and key in pending["sources"]))
            if pending and pending["revision"] != revisions.get("riverside"):
                flow["superseded"] = True
            if local:
                flow.update(pinHash=pin["sha256"], approvedRevision=approved["revision"])
        if installed:
            flow["lastInstall"] = installed["version"]
            if local:
                flow["jarHash"] = jar.get("sha256")
        receipts = list(builds.receipts(home, project, evidence))
        if local:
            for branch in node["promotion"]["comparison"]["branches"]:
                if branch.get("revision") and branch["state"] != "dirty":
                    _, hashes, times = milestones(branch["branch"], branch["revision"], evidence,
                                                  receipts, jobs, mod)
                    if len(hashes) == 1 and "playable" in times:
                        branch["playable"] = times["playable"]
        if not revision or node["dirty"]:
            continue
        start, hashes, times = milestones("main", revision, evidence, receipts, jobs, mod)
        if len(hashes) > 1:
            flow["ambiguous"] = True
        if len(hashes) != 1 or not start:
            continue
        flow["times"] = times
        if local:
            flow["start"] = start.isoformat()
        source = installed.get("sources", {}).get(key) or {}
        # A cumulative pack receipt only dates changed inputs. Check both digest families, including
        # legacy receipts that have a source job but no explicit SHA-512.
        if (isinstance(source, dict) and source.get("revision") == revision
                and installed["pins"][key]["sha256"] == jar.get("sha256") and jar.get("sha512") in hashes
                and source.get("sha512", jar["sha512"]) == jar["sha512"]
                and any(r.get("queueId") and r["queueId"] == source.get("job") and r["revision"] == revision
                        and r["branch"] == "main" and digest == jar["sha512"] and kind == "Parity"
                        for r, digest, kind in receipts)):
            duration = elapsed(start, installed["written"])
            submitted = instant(jobs[source["job"]].get("completed"))
            if (duration is not None and duration >= times.get("playable", float("inf"))
                    and submitted and submitted <= installed["written"]):
                times["installed"] = duration
                if local:
                    flow["written"] = installed["written"].isoformat()


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--observe-releases", required=True, action="store_true")
    parser.parse_args()
    observe_releases(Path(__file__).resolve().parents[1])
