"""Plan stable Minecraft targets from Mojang releaseTime, or apply to a clean feature checkout."""
import argparse
import calendar
from collections import defaultdict
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import subprocess
import sys

VERSION = re.compile(r"(\d+\.\d+)(?:\.(\d+))?")
LOADERS = ("fabric", "neoforge")
PINNED = {"1.21": "1.21.1"}


def instant(value):
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.tzinfo is None:
        raise ValueError("Missing time zone in Mojang releaseTime")
    return result.astimezone(timezone.utc)


def next_month(stamp):
    month = stamp.month % 12 + 1
    year = stamp.year + (month == 1)
    return stamp.replace(year=year, month=month, day=min(stamp.day, calendar.monthrange(year, month)[1]))


def policy(entries, lines, now):
    """A bare major.minor is patch zero. Never compare different release families."""
    stable, previews = defaultdict(dict), defaultdict(list)
    for entry in entries:
        game = entry["id"]
        match = VERSION.fullmatch(game)
        if match and entry["type"] == "release":
            line, patch = match.groups()
            when = instant(entry["releaseTime"])
            if when <= now:
                n = int(patch or "0")
                if n in stable[line]:
                    raise ValueError(f"Ambiguous patch number for {game}")
                stable[line][n] = (game, when)
        elif entry["type"] == "snapshot" and (match := re.fullmatch(r"(\d+\.\d+)(?:\.\d+)?-[\w.-]+", game)):
            when = instant(entry["releaseTime"])
            if when <= now:
                previews[match[1]].append((when, game))
    if not lines:
        raise ValueError("No maintained lines found")
    highest = max(tuple(map(int, line.split("."))) for line in lines)
    lines = set(lines) | {line for line in stable.keys() | previews.keys()
                          if tuple(map(int, line.split("."))) > highest and line != "26.2"}
    selected, retired = [], {}
    for line in sorted(lines, key=lambda v: tuple(map(int, v.split(".")))):
        versions = sorted(stable[line].items())
        if line in PINNED:
            versions = [item for item in versions if item[1][0] == PINNED[line]]
        if not versions and not previews[line]:
            raise ValueError(f"Manifest contains no releases for {line}")
        if versions:
            _, (latest, released) = versions[-1]
            selected.append(dict(game=latest, type="release", released=released.isoformat()))
            for i, (_, (old, old_date)) in enumerate(versions[:-1]):
                successor, since = versions[i+1][1]
                if since < old_date:
                    raise ValueError(f"Invalid release ordering for {old}")
                due = next_month(since)
                retired[old] = dict(game=old, replacement=successor, released=since.isoformat(),
                                    removeAfter=due.isoformat(), latest=latest,
                                    state="remove" if now >= due else "retain")
        if line not in PINNED and previews[line]:
            when, game = max(previews[line])
            if not versions or when > released:
                selected.append(dict(game=game, type="snapshot", released=when.isoformat()))
    return selected, retired


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True, encoding="utf8").strip()


def targets(repo):
    return sorted(p.parent.name for p in (repo / "versions").glob("*/gradle.properties"))


def inventory(root, entries, now):
    projects = json.loads((root / "workspace/ecosystem.json").read_text(encoding="utf-8-sig"))["projects"]
    repos, lines = [], set()
    for project in projects:
        if project["kind"] != "mod":
            continue
        repo = root / project["checkout"]
        branches = [b for b in git(repo, "for-each-ref", "--format=%(refname:short)", "refs/heads").splitlines()
                    if re.fullmatch(r"\d+\.\d+", b)]
        active = targets(repo)
        lines.update(branches)
        lines.update(match[1] for t in active if (match := VERSION.fullmatch(t.rsplit("-", 1)[0])))
        kept = sorted(p.parent.name for p in (repo / "retired-targets").glob("*/retirement.json")
                      if VERSION.fullmatch(p.parent.name))
        lines.update(VERSION.fullmatch(game)[1] for game in kept)
        repos.append(dict(mod=project["key"], branches=branches, mainTargets=active, retained=kept))
    releases, retired = policy(entries, lines, now)
    for repo in repos:
        games = {t.rsplit("-", 1)[0] for t in repo["mainTargets"]}
        allowed = {r["game"] for r in releases if r["type"] == "release"}
        repo["buildTargets"] = [t for t in repo["mainTargets"] if t.rsplit("-", 1)[0] in allowed]
        repo["unrecognized"] = sorted(games - allowed - retired.keys())
        repo["patchActions"] = [dict(retired[g], active=g in games) for g in sorted(games | set(repo["retained"]))
                                if g in retired]
    return dict(repositories=repos, releases=releases), retired


def apply(repo, retired):
    """Move only tracked target inputs. Never touch outputs, installed profiles or world saves."""
    if (Path(git(repo, "rev-parse", "--show-toplevel")).resolve() != repo.resolve()
            or not git(repo, "branch", "--show-current").startswith("feature/")
            or git(repo, "status", "--porcelain")):
        raise ValueError("Use a clean feature worktree for patch maintenance")
    active = set(targets(repo))
    files = set(git(repo, "ls-files", "-z").split("\0"))
    writes, moves, deletes, inactive = {}, {}, [], set()
    for old, item in retired.items():
        prefix = f"retired-targets/{old}/"
        archived = {p for p in files if p.startswith(prefix)}
        ids = {f"{old}-{loader}" for loader in LOADERS}
        if not (ids & active or archived):
            continue
        if archived and (ids & active):
            raise ValueError(f"Duplicate archive and active targets for {old}")
        if archived:
            receipt = prefix + "retirement.json"
            if receipt not in archived or any(name != receipt and not any(
                    name.startswith(prefix + key + "/") for key in ids) for name in archived):
                raise ValueError(f"Unexpected contents in {prefix}")
            saved = json.loads((repo / receipt).read_text(encoding="utf8"))
            if any(saved.get(k) != item[k] for k in ("game","replacement","released","removeAfter")):
                raise ValueError(f"Release dates or successor changed for {old}. Inspect the archived evidence.")
            if item["state"] == "remove":
                deletes.extend(archived)
            continue
        if not all(f"{item['latest']}-{loader}" in active for loader in LOADERS):
            raise ValueError(f"Port both loaders to {item['latest']} before retiring {old}")
        inactive.update(ids)
        for name in sorted(files):
            if not any(name.startswith(f"versions/{key}/") for key in ids):
                continue
            if item["state"] == "remove":
                deletes.append(name)
            else:
                moves[name] = prefix + name.removeprefix("versions/")
        if item["state"] == "retain":
            writes[prefix+"retirement.json"] = {k:item[k] for k in ("game","replacement","released","removeAfter")}
    for name in (".github/mod-ci.json", ".github/mod-publishing.json"):
        if inactive and name in files:
            data = json.loads((repo / name).read_text(encoding="utf-8-sig"))
            if name.endswith("mod-ci.json"):
                data["targets"] = [r for r in data["targets"] if r["id"] not in inactive]
            else:
                data["dependencies"] = {k:v for k,v in data["dependencies"].items() if k not in inactive}
            writes[name] = data
    for name in [*moves, *moves.values(), *writes, *deletes]:
        path = repo / name
        if path.resolve() != path.absolute() or not path.resolve().is_relative_to(repo.resolve()):
            raise ValueError(f"Unsafe path {name}")
        if name not in files and path.exists():
            raise ValueError(f"Would overwrite {name}")
    for src, dst in moves.items():
        (repo / dst).parent.mkdir(exist_ok=True, parents=True)
        (repo / src).rename(repo / dst)
    for path, data in writes.items():
        target = repo / path
        target.parent.mkdir(exist_ok=True, parents=True)
        target.write_text(json.dumps(data, indent=2, ensure_ascii=False)+"\n", encoding="utf8")
    for path in deletes:
        (repo / path).unlink()
    return dict(disabled=sorted(inactive), retainedFiles=len(moves), removedFiles=len(deletes))


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("root", type=Path)
    cli.add_argument("--apply-checkout", type=Path)
    args = cli.parse_args()
    now = datetime.now(timezone.utc)
    entries = json.load(sys.stdin)["versions"]
    result, retired = inventory(args.root, entries, now)
    if args.apply_checkout:
        checkout = args.apply_checkout.resolve(strict=True)
        projects = json.loads((args.root / "workspace/ecosystem.json").read_text(encoding="utf-8-sig"))["projects"]
        if not any(p["kind"] == "mod" and git(args.root / p["checkout"], "rev-parse", "--path-format=absolute",
                  "--git-common-dir") == git(checkout, "rev-parse", "--path-format=absolute", "--git-common-dir")
                   for p in projects):
            raise ValueError("Choose a registered standalone mod worktree")
        result["applied"] = apply(checkout, retired)
    print(json.dumps(result))


if __name__ == "__main__":
    main()
