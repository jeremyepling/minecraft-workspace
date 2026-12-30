"""Conservative local retirement of published, idle linked checkouts. Never remove a branch."""
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import time
from urllib.parse import urlencode

import ecosystem
import workbench as wb
import workbench_disk as disk
from workbench_queue import exclusive, PENDING

QUIET = 3600
PAUSE = "pause-auto-archive"
BLOCKERS = ("locked", "index.lock", "MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD",
            "rebase-apply", "rebase-merge", "BISECT_LOG", "sequencer")
ERRORS = (OSError, RuntimeError, ValueError, sqlite3.Error, subprocess.SubprocessError)


def command(*args, codes=(0,)):
    result = subprocess.run(args, capture_output=True, timeout=35,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                            env=dict(os.environ, GH_PROMPT_DISABLED="1", GIT_TERMINAL_PROMPT="0",
                                     GIT_NO_REPLACE_OBJECTS="1"))
    if result.returncode not in codes:
        raise RuntimeError(f"{args[0]} check failed ({result.returncode})")
    return result


def git(folder, *args):
    return command("git", "--no-optional-locks", "-C", folder, "-c", "core.fsmonitor=false",
                   *args).stdout.decode("utf-8", "replace").strip()


def contains(main, tip, base):
    return command("git", "-C", main, "merge-base", "--is-ancestor", tip, base, codes=(0, 1)).returncode == 0


def projects():
    registry, _ = ecosystem.registry(wb.HOME / "ecosystem.json")
    for key, row in registry.items():
        yield key, row["repository"], "wands/main" if key == "wands" else row["checkout"]
    yield "riverside", "jeremyepling/riverside", "riverside"


def github(repo, endpoint):
    return json.loads(command("gh", "api", f"repos/{repo}/{endpoint}").stdout)


def published(repo, base):
    result = github(repo, "git/ref/heads/" + base)
    sha = result.get("object", {}).get("sha", "")
    if not re.fullmatch("[0-9a-f]{40}", sha):
        raise ValueError("Missing published base")
    return sha


def review(repo, branch, tip):
    # Preserve open reviews even after local integration into Wands playtest.
    repositories = [repo] + (["nicguzzo/wands"] if repo == "jeremyepling/wands" else [])
    landed = None
    for name in repositories:
        query = urlencode(dict(state="all", head="jeremyepling:" + branch, per_page=100))
        pulls = github(name, "pulls?" + query)
        if not isinstance(pulls, list) or len(pulls) >= 100:
            raise ValueError("Incomplete review history")
        for pr in pulls:
            if pr["state"] == "open":
                return True, None
            head = pr["head"]
            if (pr["merged_at"] and pr["base"]["ref"] == "main" and head["sha"] == tip
                    and head["ref"] == branch and (head["repo"] or {}).get("full_name") == repo):
                landed = pr["merge_commit_sha"]
    return False, landed


def history(key, branch, path):
    with wb.database(readonly=True) as con:
        feature = next((f for f in wb.rows(con, "feature")
                        if (f["mod"], f["branch"]) == (key, branch)), {})
        for row in con.execute("SELECT state, detail FROM queue"):
            if row["state"] in PENDING:
                spec = json.loads(row["detail"])["spec"]
                if (Path(spec.get("checkout", "")) == path or
                        (branch and (spec.get("mod"), spec.get("branch")) == (key, branch))):
                    raise ValueError("Queued or running check")
    return feature


def check(key, main, path):
    if path.resolve(strict=True) != path or not disk.directory(path):
        raise ValueError("Linked or missing directory")
    pointer = path / ".git"
    admin = Path(git(path, "rev-parse", "--absolute-git-dir"))
    if (not pointer.is_file() or disk.linked(pointer.lstat()) or admin.resolve() != admin
            or admin.parent != main / ".git/worktrees"
            or Path((admin / "gitdir").read_text(encoding="utf-8").strip()) != pointer):
        raise ValueError("Unexpected Git registration")
    if any(os.path.lexists(admin / flag) for flag in BLOCKERS):
        raise ValueError("Locked or Git operation in progress")
    if any(os.path.lexists(path / flag) for flag in (disk.PIN, disk.POINTER)):
        raise ValueError("Pinned or already archived")
    branch = git(path, "branch", "--show-current")
    tip = git(path, "rev-parse", "HEAD")
    if branch and not re.fullmatch(r"(?:feature|fix|bugfix|hotfix)/[a-zA-Z0-9._/-]+", branch):
        raise ValueError("Protected branch")
    feature = history(key, branch, path)
    # Feature.ps1 Start creates an empty active entry before the first commit.
    started = (feature.get("stage") == "active" and feature.get("title") == branch
               and not any(feature.get(k) for k in ("owner", "acceptance", "ask", "tasks", "note")))
    if feature and feature["stage"] != "done" and not started:
        raise ValueError("Unfinished Workbench feature")
    if feature.get("tip") and feature["tip"] != tip:
        raise ValueError("Feature revision changed")
    # A fresh branch at main and a detached snapshot both pass merge-base.
    # Require evidence of actual work in this checkout or a matching completion receipt.
    last = git(path, "reflog", "show", "-1", "--format=%H%x09%gs", "HEAD")
    if feature.get("tip") != tip and not re.match(tip + r"\t(commit|cherry-pick|rebase|merge |am:)", last):
        raise ValueError("No feature commit in this checkout")
    if git(path, "status", "--porcelain", "--untracked-files=all", "--ignore-submodules=none"):
        raise ValueError("Local changes")
    return dict(branch=branch, tip=tip, admin=str(admin), event=feature.get("id"),
                created=pointer.stat().st_mtime_ns, activity=(admin / "HEAD").stat().st_mtime_ns)


def landing(main, repo, state):
    branch, tip = state["branch"], state["tip"]
    upstream = repo == "jeremyepling/wands"
    if branch:
        opened, merged = review(repo, branch, tip)
    else:
        if upstream:
            raise ValueError("Unidentified upstream snapshot")
        pulls = github(repo, f"commits/{tip}/pulls?per_page=100")
        opened, merged = len(pulls) >= 100 or any(p["state"] == "open" for p in pulls), None
    if opened:
        raise ValueError("Open pull request")
    for base in (("main", "playtest") if upstream else ("main",)):
        ref = "refs/heads/" + base
        landed = tip
        if not contains(main, tip, ref):
            if (base != "main" or repo == "jeremyepling/minecraft-toolkit" or not merged
                    or not re.fullmatch("[0-9a-f]{40}", merged) or not contains(main, merged, ref)):
                continue
            landed = merged
        if contains(main, landed, published(repo, base)):
            return dict(base=base, landed=landed)
    raise ValueError("Merge not verified locally and on GitHub")


def move(main, path, archive, state):
    archive.mkdir(exist_ok=True)
    if archive.resolve() != archive or not disk.directory(archive):
        raise ValueError("Linked archive")
    dest = archive / (path.name + "-" + state["tip"][:10])
    if os.path.lexists(dest):
        raise ValueError("Archive already exists")
    path.rename(dest)
    try:
        (dest / ".git").rename(dest / disk.POINTER)
        if os.path.lexists(path):
            raise ValueError("Original path reused during move")
        # Git forgets only the now-absent worktree. Leave all refs intact.
        git(main, "worktree", "remove", str(path))
    except BaseException:
        if not os.path.lexists(path):
            if (dest / disk.POINTER).exists():
                (dest / disk.POINTER).rename(dest / ".git")
            dest.rename(path)
        raise
    return dest


def inspect(key, main, repo, path, archive, previous, apply, now):
    state = check(key, main, path)
    proof = landing(main, repo, state)
    item = dict(path=str(path), **state, **proof)
    since = previous.get("since") if previous.get("candidate") == item else None
    if since is None or since > now:
        since = now
    wait = max(0, int(QUIET - (now - since)))
    row = dict(candidate=item, since=since, waitSeconds=wait)
    if not apply:
        return row
    key_hash = hashlib.sha256(state["admin"].replace("\\", "/").lower().encode()).hexdigest().upper()
    locks = wb.HOME / ".locks"
    locks.mkdir(exist_ok=True)
    with exclusive(locks / ("checkout-" + key_hash)) as acquired:
        if not acquired:
            raise ValueError("Checkout is busy")
        if now - since < QUIET:
            return row
        if (wb.DATA / PAUSE).exists() or check(key, main, path) != state:
            raise ValueError("Checkout changed or paused")
        if not contains(main, proof["landed"], "refs/heads/" + proof["base"]):
            raise ValueError("Local base changed")
        dest = move(main, path, archive, state)
    row.update(archive=str(dest), stamp=wb.now())
    with (wb.DATA / "archived-checkouts.jsonl").open("a", encoding="utf-8") as log:
        log.write(json.dumps(row) + "\n")
    if state["event"]:
        # Close an otherwise empty Feature.ps1 Start entry only for that same lifetime.
        with wb.database() as con:
            con.execute("BEGIN IMMEDIATE")
            current = next((r for r in wb.rows(con, "feature")
                            if r["mod"] == key and r["branch"] == state["branch"]), None)
            if current and current["id"] == state["event"] and current["stage"] == "active":
                current.pop("id")
                current.pop("stamp")
                wb.append(con, "feature", wb.now(), dict(current, stage="done", tip=state["tip"], **proof))
    return row


def managed(path, trees, main):
    if path.parent == trees:
        return path.name != "archive"
    # Only the exact per-project Codex layout, never other scratch or profile paths.
    codex = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "worktrees"
    name = main.parent.name if main.name == "main" else main.name
    return path.parent.parent == codex and path.name == name


def sweep(apply):
    root = wb.HOME.parent
    now = time.time()
    receipt = wb.DATA / "auto-archive.json"
    previous = {}
    if receipt.exists():
        for row in json.loads(receipt.read_bytes()).get("pending", []):
            previous[row["candidate"]["path"]] = row
    result = dict(mode="apply" if apply else "preview", pending=[], archived=[], skipped=[], errors=[])
    for key, repo, checkout in projects():
        main = root / checkout
        if not disk.directory(main / ".git"):
            continue
        try:
            if (main.resolve() != main or not main.is_relative_to(root)
                    or not re.fullmatch("jeremyepling/[-.a-zA-Z0-9_]+", repo)
                    or git(main, "remote", "get-url", "origin").removesuffix(".git") not in
                    ("https://github.com/" + repo, "git@github.com:" + repo, "ssh://git@github.com/" + repo)):
                raise ValueError("Unexpected checkout or origin")
            if main.name == "main":
                trees, archive = main.parent / "worktrees", main.parent / "archive"
            else:
                trees = root / (main.name + "-worktrees")
                archive = trees / "archive"
            registered = disk.worktrees(main)
            for path in registered[1:]:
                if not managed(path, trees, main):
                    continue
                try:
                    if any(p != path and p.is_relative_to(path) for p in registered):
                        raise ValueError("Nested checkout")
                    row = inspect(key, main, repo, path, archive, previous.get(str(path), {}), apply, now)
                    result["archived" if "archive" in row else "pending"].append(row)
                except ValueError as exc:
                    result["skipped"].append(dict(path=str(path), reason=str(exc)))
                except ERRORS as exc:
                    result["errors"].append(dict(path=str(path), reason=str(exc)))
        except ERRORS as exc:
            result["errors"].append(dict(path=str(main), reason=str(exc)))
    return disk.record("auto-archive", result, now) if apply else result


def run(apply=False):
    if not apply:
        return sweep(False)
    wb.DATA.mkdir(exist_ok=True)
    with exclusive(wb.DATA / "auto-archive.lock") as owner:
        if not owner or (wb.DATA / PAUSE).exists():
            return {"skipped": "Automatic checkout archive paused or busy"}
        return sweep(True)


def register(sub, extra):
    parser = sub.add_parser("archive", help="Review automatically retired feature checkouts")
    parser.add_argument("--apply", action="store_true", help="Record observations and move eligible idle checkouts")
    extra["archive"] = run
