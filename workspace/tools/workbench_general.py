"""PC-only project register and work items. No transcript access, publishing or dispatch."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import uuid

import workbench_coordinator as planning

ROOT = Path.home() / ".workbench-general"
STAGES = ("active", "planned", "decision", "review", "done")


def slug(name):
    if not isinstance(name, str) or not re.fullmatch("[a-z][a-z0-9-]{0,63}", name):
        raise ValueError("Use a short lowercase project or item key")
    return name


def git(root, *args):
    return subprocess.check_output(
        ["git", "--no-optional-locks", "-C", str(root), *args], text=True, encoding="utf8",
        errors="replace", timeout=4, stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).strip()


def inventory(project):
    """Inspect explicitly registered checkouts. Never fetch or change a checkout."""
    folder = Path(project["root"])
    if not folder.is_absolute() or not (folder / ".git").exists():
        raise ValueError("Missing checkout")
    base = project["base"]
    refs = {}
    lines = git(folder, "for-each-ref", "--format=%(refname)%09%(objectname)%09%(worktreepath)",
                "refs/heads/", "refs/remotes/origin/")
    for line in lines.splitlines():
        ref, sha, *worktree = line.split("\t", 2)
        local = ref.startswith("refs/heads/")
        name = ref.removeprefix("refs/heads/" if local else "refs/remotes/origin/")
        if name == "HEAD":
            continue
        row = refs.setdefault(name, {})
        row["local" if local else "origin"] = sha
        if local and worktree and worktree[0]:
            row["checkout"] = worktree[0]
            try:
                row["dirty"] = bool(git(worktree[0], "status", "--porcelain"))
            except (OSError, subprocess.SubprocessError):
                row["dirty"] = None
    target = refs.get(base, {}).get("local")
    reachable = set()
    if target and len(refs) > 1:
        reachable.update(git(folder, "for-each-ref", "--merged=" + target, "--format=%(objectname)",
                             "refs/heads/", "refs/remotes/origin/").splitlines())
    result = []
    for name, row in sorted(refs.items()):
        tip = row.get("local") or row.get("origin")
        status = ("Unknown" if not target else "At base" if tip == target else
                  "Merged" if tip in reachable else "Not merged")
        result.append(dict(mod=project["mod"], branch=name, base=base, target=target,
                           tip=tip, status=status, **row))
    return result


def settings(root, only=None):
    config = json.loads((root / "projects.json").read_text(encoding="utf-8-sig"))
    projects = {}
    if only is not None:
        slug(only)
    for item in config["projects"]:
        if only is not None and item["key"] != only:
            continue
        key = slug(item["key"])
        if key in projects or not isinstance(item["name"], str) or not item["name"].strip():
            raise ValueError("Duplicate project or missing name")
        projects[key] = dict(mod="general-" + key, name=item["name"], thread=item.get("thread", ""),
                             root=item.get("root", ""), base=item.get("base", "main"),
                             historyOnly=bool(item.get("historyOnly")))
    if only is not None and not projects:
        raise ValueError("Unknown project")
    return config.get("thread", ""), projects


def current_project(root, cwd):
    """Resolve the closest registered root without loading work items or inspecting Git."""
    _, projects = settings(root)
    matches = [(len(folder.parts), key) for key, project in projects.items()
               if project["root"] and (folder := Path(project["root"])).is_absolute()
               and cwd.is_relative_to(folder)]
    matches.sort(reverse=True)
    if not matches or (len(matches) > 1 and matches[0][0] == matches[1][0]):
        raise ValueError("No unique local project for this folder")
    return matches[0][1]


def check(item, projects):
    slug(item["key"])
    if item["project"] not in projects or item["stage"] not in STAGES:
        raise ValueError("Check project, item key and stage")
    for name in ("title", "thread", "ask", "ref", "acceptance", "note", "stamp"):
        if not isinstance(item.get(name, ""), str):
            raise ValueError("Expected text for " + name)
    tasks = item.get("tasks", [])
    if not item["title"].strip() or not isinstance(tasks, list) or not all(isinstance(t, str) for t in tasks):
        raise ValueError("Provide a title and a list of tasks")
    if item.get("thread"):
        uuid.UUID(item["thread"])
    if item.get("priority", "normal") not in planning.PRIORITIES or item.get("lane", "idea") not in planning.LANES:
        raise ValueError("Invalid priority or lane")
    if item.get("lane") == "ready" and not item.get("acceptance"):
        raise ValueError("Ready items need a goal")


def snapshot(root=ROOT, only=None):
    if not (root / "projects.json").exists():
        return None
    try:
        thread, projects = settings(root, only)
        rows, branches = [], []
        # A specialist should never open another project's notes or inspect its checkout.
        files = (root / "items" / only).glob("*.json") if only else (root / "items").glob("*/*.json")
        for file in sorted(files):
            item = json.loads(file.read_text(encoding="utf-8-sig"))
            check(item, projects)
            if file.parent.name != item["project"] or file.stem != item["key"]:
                raise ValueError("Item path and identifier disagree")
            project = projects[item["project"]]
            # Planning uses the stable item key. A Git branch is optional and can be shared.
            row = {k: item[k] for k in ("title", "tasks", "ask", "acceptance", "note", "stamp", "stage",
                                        "priority", "lane", "ref", "monitoring") if k in item}
            row.update(mod=project["mod"], branch=item["key"], general=True,
                       id=project["mod"] + ":" + item["key"], thread=item.get("thread", "" if project["historyOnly"] else project["thread"]))
            rows.append(row)
        for project in projects.values():
            if not project["root"]:
                continue
            try:
                branches.extend(inventory(project))
            except (OSError, ValueError, subprocess.SubprocessError):
                project["unavailable"] = True
        rows.sort(key=lambda r: r.get("stamp", ""), reverse=True)
        return dict(projects=list(projects.values()), features=rows, branches=branches,
                    coordinator=planning.board(rows, {"thread": thread}))
    except (KeyError, TypeError, ValueError, AttributeError, OSError):
        # A bad personal file cannot interrupt Minecraft updates or enter the sync log.
        return {"error": "General is unavailable. Check the local project register and item files."}


def track(root, project, key, changes):
    _, projects = settings(root, only=project)
    path = root / "items" / slug(project) / (slug(key) + ".json")
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = path.with_suffix(".lock")
    lock.touch(exist_ok=False)
    temp = path.with_suffix(".tmp")
    try:
        item = json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else dict(
            project=project, key=key, stage="planned", title="")
        item.update(changes, stamp=datetime.now(timezone.utc).isoformat())
        if item["stage"] == "done":
            item.update(ask="", tasks=[])
        check(item, projects)
        temp.write_text(json.dumps(item, indent=2, ensure_ascii=False) + "\n", encoding="utf8")
        os.replace(temp, path)
        return item
    finally:
        temp.unlink(missing_ok=True)
        lock.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    board = sub.add_parser("board")
    board.add_argument("--project", help="Use . to select only the project containing the current folder")
    edit = sub.add_parser("track", argument_default=argparse.SUPPRESS)
    edit.add_argument("project")
    edit.add_argument("key")
    for field in ("title", "thread", "ref", "ask", "note", "acceptance"):
        edit.add_argument("--" + field)
    edit.add_argument("--stage", choices=STAGES)
    edit.add_argument("--lane", choices=planning.LANES)
    edit.add_argument("--priority", choices=planning.PRIORITIES)
    edit.add_argument("--monitoring", action=argparse.BooleanOptionalAction)
    tasks = edit.add_mutually_exclusive_group()
    tasks.add_argument("--task", dest="tasks", action="append")
    tasks.add_argument("--clear-tasks", dest="tasks", action="store_const", const=[])
    args = vars(parser.parse_args())
    if args.get("project") == ".":
        try:
            args["project"] = current_project(ROOT, Path.cwd())
        except (ValueError, OSError) as error:
            parser.error(str(error))
    if args.pop("action") == "track":
        item = track(ROOT, args.pop("project"), args.pop("key"), args)
        print(json.dumps(item, indent=2))
        import workbench
        workbench.dashboard()
    else:
        result = snapshot(only=args["project"])
        if not result or result.get("error"):
            parser.error("Check the General register under " + str(ROOT))
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
