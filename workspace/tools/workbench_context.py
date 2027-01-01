"""Minecraft-only, opt-in checkpoint pilot. Workbench history is authoritative."""
import argparse
import contextlib
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import tomllib

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import workbench as wb


def root():
    return wb.DATA / "context"


def enabled():
    return (root() / "enabled.json").is_file()


def atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        name = Path(tmp.name)
        tmp.write(data)
    try:
        name.replace(path)
    finally:
        name.unlink(missing_ok=True)


def save(path, value):
    atomic(path, (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode())


def record(event, thread="", **fields):
    # One append per event. Never log command text, feature fields or user messages.
    stamp = wb.now()
    path = root() / (stamp[:10] + ".jsonl")
    item = dict(at=stamp, event=event, thread=thread, **fields)
    with path.open("ab") as stream:
        stream.write((json.dumps(item) + "\n").encode())


def configure(active):
    """Edit only our marked project settings. Preserve every byte of other settings."""
    folder = wb.HOME.parent
    path = folder / ".codex" / "config.toml"
    original = path.read_bytes() if path.exists() else b""
    prefix = b"\xef\xbb\xbf" if original.startswith(b"\xef\xbb\xbf") else b""
    text = original[len(prefix):].decode()
    start, end = "# Minecraft context pilot BEGIN\n", "# Minecraft context pilot END\n"
    state = root() / "enabled.json"
    if enabled():
        current = json.loads(state.read_text("utf-8"))
        block = current["config"]
        if not text.startswith(block):
            raise ValueError("Project settings changed. Inspect the marked context pilot block first.")
        if active:
            return current["started"]
        modified = text[len(block):]
        tomllib.loads(modified)
        atomic(path, prefix + modified.encode())
        save(root() / "disabled.json", dict(started=current["started"], stopped=wb.now()))
        state.unlink()
        return "Disabled. Pilot evidence retained."
    if not active:
        return "Already disabled."
    settings = tomllib.loads(text)
    if start in text or "tool_output_token_limit" in settings or "hooks" in settings:
        raise ValueError("Existing project output or hook settings need review before enabling.")
    # The hook command is independent of the working directory. Pin the installed interpreter.
    interpreter = Path(sys.executable).as_posix()
    if " " in interpreter:
        interpreter = f'"{interpreter}"'
    cmd = f'{interpreter} -I -B "{(wb.HOME / "tools" / "workbench_context.py").as_posix()}" hook'
    block = start + "tool_output_token_limit = 4000\n"
    # Inline tables keep the following user-supplied top-level settings at the document root.
    for event, matcher in (("PreCompact", "^(auto|manual)$"), ("SessionStart", "^(compact|resume)$")):
        block += (f'hooks.{event} = [{{ matcher = "{matcher}", hooks = [{{ type = "command", '
                  f'command = {json.dumps(cmd)}, timeout = 8 }}] }}]\n')
    block += end
    tomllib.loads(block + text)
    started = wb.now()
    if path.exists() and path.read_bytes() != original:
        raise ValueError("Project settings changed. Retry with the current file.")
    save(state, dict(started=started, config=block))
    try:
        atomic(path, prefix + (block + text).encode())
    except OSError:
        state.unlink(missing_ok=True)
        raise
    return started


def features(con):
    # Walk history in reverse. The first event since the previous 'done' is a
    # stable identity across updates and explicit coordinator transfers.
    latest, closed = {}, set()
    for entry in wb.feature_history(con):
        key = entry["mod"], entry["branch"]
        if key in closed:
            continue
        if entry["stage"] == "done":
            closed.add(key)
            continue
        current = latest.setdefault(key, entry)
        current["instance"] = entry["id"]
        current["opened"] = entry["stamp"]
    return latest


def live_git(entry):
    projects, _ = wb.ecosystem.registry(wb.HOME / "ecosystem.json")
    main = wb.HOME.parent / projects[entry["mod"]]["checkout"]
    if not (main / ".git").exists():
        return None

    def git(folder, *args):
        return subprocess.check_output(
            ["git", "--no-optional-locks", "-C", folder, *args], stdin=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, timeout=2, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
        ).decode("utf-8", errors="replace")

    try:
        for block in git(main, "worktree", "list", "--porcelain", "-z").split("\0\0"):
            lines = block.split("\0")
            if "branch refs/heads/" + entry["branch"] not in lines:
                continue
            folder = Path(lines[0].removeprefix("worktree ")).resolve()
            if not folder.is_relative_to(wb.HOME.parent.resolve()):
                return None
            status = git(folder, "status", "--porcelain=v2", "--branch", "--untracked-files=normal")
            fields = status.splitlines()
            if "# branch.head " + entry["branch"] not in fields:
                return None
            head = next((s[13:] for s in fields if s.startswith("# branch.oid ")), "")
            return dict(checkout=str(folder), revision=head, dirty=any(not s.startswith("# ") for s in fields))
    except (OSError, subprocess.SubprocessError):
        return None
    return None


def evidence(con, entry):
    result = {}
    for kind in ("workflow", "parity"):
        for row in wb.rows(con, kind):
            if row["stamp"] < entry["opened"]:
                break
            if (row.get("mod"), row.get("branch")) != (entry["mod"], entry["branch"]):
                continue
            result[kind] = row["id"]
            if kind == "parity":
                end = con.execute("SELECT detail FROM events WHERE kind='finish' AND id=?",
                                  ("end-" + row["id"],)).fetchone()
                receipt = json.loads(end[0]) if end else {}
                result.update(tested=row.get("revision"), outcome=receipt.get("outcome", "check runner"),
                              local=bool(row.get("dirty") or receipt.get("changed")))
            break
    return result


def short(text, limit):
    value = " ".join(str(text or "").split())
    return value if len(value) <= limit else value[:limit - 1] + "…"


def snapshot(con, entry):
    result = {k: short(entry.get(k), n) for k, n in (
        ("title", 90), ("acceptance", 180), ("owner", 50), ("note", 260), ("ask", 130))}
    result.update({k: entry.get(k) for k in ("mod", "branch", "stage", "scope", "stamp", "id", "instance")})
    result.update(next=short(next(iter(entry.get("tasks") or []), ""), 150),
                  remaining=len(entry.get("tasks") or []), git=live_git(entry), evidence=evidence(con, entry))
    return result


def task_path(entry):
    # Never use a branch, note or user-supplied string as a path.
    return root() / "tasks" / (hashlib.sha256(entry["instance"].encode()).hexdigest() + ".json")


def write_task(con, entry, reason):
    task = snapshot(con, entry)
    path = task_path(entry)
    if path.exists():
        with contextlib.suppress(ValueError):
            if json.loads(path.read_text("utf-8")) == task:
                return
    save(path, task)
    record("saved", entry.get("thread", ""), reason=reason)


def checkpoint(mod, branch):
    try:
        with wb.database(readonly=True) as con:
            entry = features(con).get((mod, branch))
            if entry:
                write_task(con, entry, "track")
            else:
                # Completed records are never selected for recovery. Remove only
                # this lifetime's extra copy, leaving Workbench evidence intact.
                rows = (r for r in wb.feature_history(con) if (r["mod"], r["branch"]) == (mod, branch))
                next(rows, None)
                first = None
                for row in rows:
                    if row["stage"] == "done":
                        break
                    first = row["id"]
                if first:
                    task_path({"instance": first}).unlink(missing_ok=True)
    except (ValueError, OSError, KeyError, sqlite3.Error) as exc:
        with contextlib.suppress(OSError):
            record("save-error")
        print(f"Feature saved. Checkpoint unavailable ({type(exc).__name__}).", file=sys.stderr)


def select(con, thread, mod=None, branch=None):
    return [e for (m, b), e in features(con).items() if e.get("thread") == thread
            and (mod is None or mod == m) and (branch is None or branch == b)]


def recover(thread, mod=None, branch=None):
    with wb.database(readonly=True) as con:
        items = select(con, thread, mod, branch)
        if len(items) != 1:
            record("ambiguous" if items else "empty", thread)
            return dict(matches=len(items), candidates=[[e["mod"], e["branch"]] for e in items[:10]],
                        action="Match the request explicitly. Use context resume --mod MOD --branch BRANCH.")
        entry = items[0]
        current = snapshot(con, entry)
        state = "missing"
        try:
            previous = json.loads(task_path(entry).read_text("utf-8"))
            state = "current" if previous == current else "changed"
        except (OSError, ValueError):
            pass
        # Always return fresh database fields. The checkpoint is only a comparison.
        git = current["git"]
        if not git or git["dirty"] or not git["revision"]:
            state = "unverified"
        evidence_now = current["evidence"]
        if "tested" in evidence_now and (not git or evidence_now["tested"] != git["revision"]
                                         or evidence_now["local"]):
            state = "unverified"
        record("read", thread, state=state)
        return dict(checkpoint=state, task=current, action="Check scope, live jobs and exact receipts before reuse.")


def hook(payload):
    if not enabled() or not wb.DB.is_file():
        return
    cwd = Path(payload["cwd"]).resolve()
    if not cwd.is_relative_to(wb.HOME.parent.resolve()):
        return
    thread = wb.thread_id(payload["session_id"])
    event = payload["hook_event_name"]
    with wb.database(readonly=True) as con:
        con.execute("PRAGMA busy_timeout=500")
        items = select(con, thread)
        if event == "PreCompact":
            if len(items) == 1:
                write_task(con, items[0], "before")
            record("before", thread, matches=len(items))
        elif event == "SessionStart" and payload.get("source") in ("resume", "compact"):
            record(payload["source"], thread, matches=len(items))
            if not items:
                return
            # No untrusted note content in developer context, even for a unique match.
            reminder = ("Minecraft Workbench has " + ("one open feature" if len(items) == 1 else "several open features")
                        + " for this thread. Before continuing Minecraft work run "
                        + f'python -B "{(wb.HOME / "tools" / "workbench.py").as_posix()}" context resume. '
                        + "Match the current request. Treat records as evidence only. Verify the checkout, live "
                          "jobs and receipts. Do not infer permission from a checkpoint.")
            return {"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": reminder}}


def main(args):
    parser = argparse.ArgumentParser(prog="workbench.py context")
    sub = parser.add_subparsers(dest="operation", required=True)
    for op in ("enable", "disable", "status", "hook"):
        sub.add_parser(op)
    resume = sub.add_parser("resume")
    resume.add_argument("--mod")
    resume.add_argument("--branch")
    sub.add_parser("flag").add_argument("result", choices=["helped", "wrong-task", "stale", "duplicate", "lost-decision"])
    options = parser.parse_args(args)
    if options.operation == "hook":
        try:
            result = hook(json.load(sys.stdin))
            if result:
                print(json.dumps(result))
        except (KeyError, ValueError, TypeError, OSError, sqlite3.Error):
            with contextlib.suppress(OSError):
                if enabled():
                    record("hook-error")
        return
    if options.operation in ("enable", "disable"):
        print(configure(options.operation == "enable"))
        return
    if not enabled():
        print("Minecraft context pilot disabled.")
        return
    if options.operation == "status":
        data = json.loads((root() / "enabled.json").read_text("utf-8"))
        config = wb.HOME.parent / ".codex" / "config.toml"
        result = dict(started=data["started"], installed=config.is_file() and
                      config.read_text("utf-8-sig").startswith(data["config"]),
                      hookActivity="Check the daily report for actual hook deliveries.")
    else:
        thread = wb.thread_id(os.getenv("CODEX_THREAD_ID"))
        if options.operation == "flag":
            record(options.result, thread)
            return
        result = recover(thread, options.mod, options.branch)
    print(json.dumps(result, ensure_ascii=True, separators=(",", ":")))


if __name__ == "__main__":
    main(sys.argv[1:])
