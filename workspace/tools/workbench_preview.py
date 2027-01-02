"""Compare installed profile bytes with clean, revision-bound builds on this PC."""
import json
from pathlib import Path
import re
import subprocess

TARGET = "1.21.1-neoforge"
REV = re.compile("[0-9a-f]{40}")
DIGEST = re.compile("[0-9a-f]{128}")
GIT_ERRORS = (OSError, ValueError, subprocess.SubprocessError)


def git(path, *args):
    return subprocess.check_output(["git", "--no-optional-locks", *args], cwd=path, timeout=5,
                                   stderr=subprocess.DEVNULL,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).decode()


def heads(path, local):
    """Re-read registered tips and cleanliness. Saved dashboard branch rows may be obsolete."""
    try:
        blocks = git(path, "worktree", "list", "--porcelain", "-z").split("\0\0")
    except GIT_ERRORS:
        return {}
    result = {}
    for block in blocks:
        fields = dict(line.split(" ", 1) for line in block.split("\0") if " " in line)
        branch = fields.get("branch", "").removeprefix("refs/heads/")
        if branch != "main" and not (local and branch.startswith("feature/")):
            continue
        row = result[branch] = dict(branch=branch, state="unknown")
        revision = fields.get("HEAD", "")
        folder = Path(fields["worktree"])
        try:
            if not REV.fullmatch(revision) or (branch == "main" and folder.resolve() != path.resolve()):
                continue
            status = git(folder, "status", "--porcelain=v2", "--branch", "--untracked-files=normal").splitlines()
            if f"# branch.oid {revision}" not in status or f"# branch.head {branch}" not in status:
                continue
            row.update(revision=revision, state="dirty" if any(not s.startswith("# ") for s in status) else "unbuilt")
            if path.name == "brine":
                versions = [git(folder, "show", revision + ":pack-client/version.txt").strip()]
            else:
                properties = git(folder, "show", revision + ":gradle.properties")
                versions = re.findall(r"(?m)^mod_version[ \t]*=[ \t]*([^\s]+)[ \t]*\r?$", properties)
            if len(versions) == 1 and re.fullmatch(r"\d+(?:\.\d+){1,4}(?:[-+][a-zA-Z0-9.]+)?", versions[0]):
                row["version"] = versions[0]
        except GIT_ERRORS:
            continue
    return result


def receipts(home, project, evidence):
    mod, mod_id = project["key"], project["modId"]
    queued = {j["id"]: j for j in evidence["queue"]
              if j.get("id") and j["kind"] == "parity" and j["mod"] == mod}
    seen = set()
    for run in evidence["jobs"]:  # Newest attempt first for a retried queue entry.
        key = run.get("queueId")
        if run["mod"] != mod or (key and key in seen):
            continue
        if key:
            seen.add(key)
        targets, counts = run.get("targets", []), run.get("counts", {})
        if (run.get("outcome") != "PASS" or run.get("local", True) or run.get("dirty", True)
                or run.get("scope") not in ("Full", "Iterate") or TARGET not in targets
                or set(counts) != set(targets) or any(type(n) is not int or n <= 0 for n in counts.values())):
            continue
        if key:
            job = queued.get(key, {})
            spec = job.get("spec", {})
            if (job.get("state") != "PASS" or spec.get("dirty", True) or spec.get("modId") != mod_id
                    or any(spec.get(k) != run.get(k) for k in ("branch", "revision", "scope", "targets"))):
                continue
            artifacts = job.get("artifacts", {})
        else:
            artifacts = evidence["directJars"].get(run["id"], {})
        if isinstance(artifacts, dict) and set(artifacts) == set(targets) and isinstance(artifacts[TARGET], dict):
            yield run, artifacts[TARGET].get("sha512"), "Parity"

    # Legacy profile markers contain only a digest and cannot identify a commit.
    for path in (home / "preview-builds" / mod_id).glob("*.json"):
        try:
            item = json.loads(path.read_text(encoding="utf8"))
            if isinstance(item, dict) and item.get("target") == TARGET and item.get("modId") == mod_id:
                yield item, item.get("sha512"), "Gradle build"
        except (ValueError, OSError):
            continue


def compare_profiles(home, project, profiles, evidence, *, local):
    """Resolve both installations against one observation of Git and the same build receipts."""
    tips = heads(home.parent.parent / project["checkout"], local)
    builds, sources = {}, {}
    for item, digest, source in receipts(home, project, evidence):
        rev, name = item.get("revision"), item.get("branch")
        if not (isinstance(rev, str) and REV.fullmatch(rev) and isinstance(digest, str)
                and DIGEST.fullmatch(digest) and isinstance(name, str)):
            continue
        builds.setdefault(rev, set()).add(digest)
        if local:
            sources.setdefault(digest, {}).setdefault((name, rev), source)
    return {key: comparison(jar, tips, builds, sources, local=local) for key, jar in profiles.items()}


def comparison(installed, tips, builds, sources, *, local):
    branches = {name: dict(tip) for name, tip in tips.items()}
    main = branches.pop("main", dict(state="unknown"))
    checksum = installed.get("sha512")
    for row in [main, *branches.values()]:
        hashes = builds.get(row.get("revision"), set())
        if row["state"] == "unbuilt" and hashes:
            if not checksum:
                row["state"] = "unknown"
            elif len(hashes) > 1:
                row["state"] = "multiple"
            else:
                row["state"] = "match" if checksum in hashes else "different"
        if local and hashes:
            row["hashes"] = sorted(hashes)
    # No feature names, receipts, paths, private revisions or digests in the hosted comparison.
    result = dict(state=installed.get("issue") or main["state"],
                  main={k: main[k] for k in ("revision", "version") if k in main})
    if main.get("state") == "dirty":
        result["main"]["dirty"] = True
    if local:
        matches = sources.get(checksum, {})
        result.update(main=main, sha512=checksum, branches=list(branches.values()),
                      matches=[dict(branch=name, revision=rev, source=source) for (name, rev), source in matches.items()])
    return result
