"""Standalone pre-release task. Release reports only read the plan receipt."""
import json
from pathlib import Path
import re
import uuid

import workbench as wb


def plan_status(mod, revision):
    """Local metadata only. Neither a read nor an export starts production."""
    root = wb.DATA / "marketing" / mod
    action = f"python -B tools/workbench.py marketing prepare {mod}"
    for file in sorted(root.glob("*/plan.json"), reverse=True):
        try:
            plan = json.loads(file.read_text(encoding="utf-8"))
            text = (file.parent / "Launch-plan.md").read_text(encoding="utf-8").strip()
            if (plan["mod"] != mod or plan["revision"] != revision or not text
                    or not re.fullmatch(r"[a-f0-9]{40}", revision or "")):
                continue
            return dict(status="PASS", revision=revision, path=file.parent.relative_to(wb.DATA).as_posix(),
                        media=plan["media"], reason="Plan present for this revision. Review copy and footage separately.",
                        command=action)
        except (KeyError, OSError, ValueError, TypeError):
            continue
    return dict(status="REVIEW", revision=revision, reason="No current marketing plan. Prepare one before launch.",
                command=action)


def launch_copy(brief, revision, version, recipe=None):
    title = brief["title"]
    shots = brief["shots"]
    hook = shots[0]['caption']
    opener = f"Lead with **{hook}**. {shots[0]['action']}\nFollow with **{shots[1]['caption']}**."
    if recipe:
        labels = list(dict.fromkeys(recipe["captions"][cut["caption"]]["text"]
                                    for film in recipe["films"] for cut in film["cuts"]
                                    if cut["caption"] not in (None, "title")))
        if labels:
            hook = labels[0]
            opener = "Lead with the opening of the selected edit. Its key moments include " + ", ".join(labels[:4]) + "."
        opener += f"\nReview footage from {recipe['revision'][:8]} against the candidate before reusing the edit."
    return f"""# {title} launch plan

Working draft for {version} at {revision}. Confirm the public version and links before posting.

## Audience and hook

{opener}
{brief['direction']}

## Before release

- Confirm the candidate, loaders, dependencies, multiplayer evidence and supported integrations against the release report.
- Invite a few independent players to try the first interaction without coaching. Capture confusing steps and retest fixes.
- Use the shot list to review the quick cut and full trailer, thumbnail, transcript, original audio and subtitles.
- Check the channel's upload features and preview the trailer unlisted. Prepare listing copy, support links, issue tracker and optional Discord announcements.
- Review the private pack and creator tracker. Confirm current versions, submission rules and any server adjustments.

## Launch

1. After publication approval, verify the live downloads on clean clients and a server. Check both listing pages.
2. Make the trailer public when its description links work. Post an announcement and answer installation questions.
3. Approach relevant reviewers and pack authors individually where permitted. Include the public file, trailer, precise test scope and integration guide. Record outreach privately.
4. Review issues, retention and downloads after a week. Use {shots[2]['caption'].lower()} for a follow-up clip. Reframe for vertical distribution if needed.

## Suggested trailer title

{title} | {hook} in Minecraft

## Creator pitch draft

I'm sharing {title}, a Minecraft mod. One scene I'd love to see you cover is “{shots[0]['caption']}”. Would you be interested in trying it? I can send a short trailer, setup notes and the versions I've tested.

Personalize the opening and add the verified links and compatibility details before requesting approval to send.
"""


def prepare(mod, checkout=None, base=None, library_root=None, ffmpeg=None, plan_only=False):
    import workbench_marketing as marketing
    import workbench_production as production

    info, _, files, read = marketing.load(mod, checkout)
    if not read or not info.get("showcase") or marketing.git(info["checkout"], "status", "--porcelain").strip():
        raise ValueError("Choose a clean registered checkout with a marketing profile")
    revision = info["revision"]
    brief = info["showcase"]["production"]
    run = wb.now().replace(":", "-").replace("+", "_") + "-" + uuid.uuid4().hex[:8]
    folder = wb.DATA / "marketing" / mod / run
    folder.mkdir(parents=True)
    packet = marketing.packet(mod, base=base, output=folder / "Listing-and-shots.md", checkout=checkout)
    if packet["revision"] != revision:
        raise ValueError("Checkout changed while preparing the marketing draft")
    recipe = None
    (folder / "Outreach.csv").write_text(
        "Type,Name,Route,Tested version,Restrictions,Pitch,Status,Sent,Follow-up,Outcome\n", encoding="utf-8")
    result = dict(mod=mod, revision=revision, media="Capture and edit required")
    if "docs/marketing/production.json" in files:
        recipe = json.loads(read("docs/marketing/production.json"))
        production.validate(recipe, mod)
        (folder / "production.json").write_text(read("docs/marketing/production.json"), encoding="utf-8")
        (folder / "Script.txt").write_text(read("docs/marketing/Script.txt"), encoding="utf-8")
        result.update(sourceRevision=recipe["revision"], edition=recipe["edition"], media="Plan only")
        if not plan_only:
            options = dict(library_root=library_root, ffmpeg=ffmpeg, output=folder / "Media")
            rendered = production.production("render", mod, read, **options)
            if rendered["approved"]:
                rendered = production.production("package", mod, read, **options)
                result.update(media="Verified reference package", package=Path(rendered["zip"]).name)
            else:
                result.update(media="Draft render for review")
            (folder / "verification.json").write_text(json.dumps(rendered, indent=2), encoding="utf-8")
    else:
        starter = brief["starter"]
        (folder / "draft.json").write_text(json.dumps(starter["recipe"], indent=2), encoding="utf-8")
        (folder / "Script.txt").write_text(starter["script"], encoding="utf-8")
    (folder / "Launch-plan.md").write_text(launch_copy(brief, revision, info.get("sourceVersion"), recipe), encoding="utf-8")
    if marketing.git(info["checkout"], "rev-parse", "HEAD").strip() != revision:
        raise ValueError("Checkout changed during production")
    (folder / "plan.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return dict(result, folder=str(folder), review="Review the plan and actual recording revisions before publication.")
