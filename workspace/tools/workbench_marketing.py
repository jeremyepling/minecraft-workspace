"""Offline README and release-marketing review for a pinned standalone mod tree."""
import json
from pathlib import Path, PurePosixPath
import posixpath
import re
import sqlite3
import subprocess
from urllib.parse import quote, unquote, urlsplit

import ecosystem
import workbench as wb
import workbench_showcase as showcase

PROFILES = {
    "hammer": {
        "name": "Hammer",
        "direction": "Use a dark cave with readable ore and preview outlines. Keep the wheel visible only while choosing a shape.",
        "shots": (
            ("Bring me those diamonds", "Throw the Resonant Hammer across a ravine into exposed diamond ore and hold on the returning Hammer and drops.", "find-ore-and-bring-it-home"),
            ("A safer way down", "Show a lava-adjacent preview, change the cut, then commit the staircase.", "pick-a-shape-for-the-job"),
            ("Seismic Scan", "Reveal hidden deposits and hold long enough to read their locations.", "find-ore-and-bring-it-home"),
            ("Underground highway", "Carve a tunnel while automatic torches light the route behind you.", "dig-your-first-tunnel"),
            ("Ground slam", "Frame the Tempest landing and the hostile mobs it sends flying.", "unleash-the-tempest"),
        ),
    },
    "builders-workshop": {
        "name": "Block & Brush",
        "tagline": "An artisan’s toolkit for Minecraft",
        "direction": "Use one village build in daylight. Hold the same framing for previews and completed edits so the geometry change reads immediately.",
        "shots": (
            ("Instant cottage", "Draw the footprint, extrude the walls, add the roof, and match-cut to the textured cottage from the same angle.", "build-your-first-hut"),
            ("Roof transformation", "Cycle two roof styles on one finished house while holding the same view.", "mallet"),
            ("Make the wall weathered", "Sample real blocks, preview a pattern, and show the applied material change.", "paintbrush"),
            ("Shape a branch", "Draw an overhanging branch and show the finished taper and leaves in profile.", "sculptors-chisel"),
            ("Winding trails", "Draw a moss-edged path over uneven terrain from a low angle.", "sculptors-chisel"),
        ),
    },
    "florafauna": {
        "name": "FloraFauna",
        "direction": "Let pollen, Threadroot and the living machinery stand out against a simple Survival base. Keep inputs and results within the same view.",
        "shots": (
            ("The first bond", "Discover a Resonant Bloom, consume pollen, enter the Cocoon Chamber, and match-cut to emerging bonded.", "start-your-first-bond"),
            ("Dash with the symbiote", "Frame a gap in profile, show the takeoff and wait until the landing settles.", "start-your-first-bond"),
            ("Living automation", "Follow one dropped item through linked storage and reveal the delivered stack.", "craft-living-automation"),
            ("Organic mining", "Frame a mining anchor and its pods actively moving resources.", "craft-living-automation"),
            ("Back to the husk", "Show the locator leading to the husk and the recovery of gear and the bond.", "storage-travel-and-death"),
        ),
    },
    "frenchies": {
        "name": "Frenchies",
        "direction": "Use low dog-height framing, readable outfits and warm daylight. Let a facial expression or a paw movement finish each shot.",
        "shots": (
            ("Adventure wardrobe", "At dog height, match-cut between captain, scuba diver, miner, winter explorer, aviator, and astronaut outfits.", "adventure-outfits"),
            ("Bubble trouble", "Show your Frenchie leaping to pop bubbles or balancing one on their nose.", "out-with-your-frenchie"),
            ("One more hurdle", "Follow the dog from the approach through the hurdle and the landing.", "build-an-agility-course"),
            ("Snow day", "Let the snow accumulate on the dog’s back, then hold through the shake.", "adventure-outfits"),
            ("Tiny adversary", "Stay at dog height while a Frenchie playfully challenges a tiny slime.", "out-with-your-frenchie"),
            ("Special delivery", "Keep the parcel and receiving mailbox or player in view through handoff.", "send-a-special-delivery"),
        ),
    },
}
SIBLING_NAMES = {
    "hammer": r"\b(?:Hammer\s+mod|install\s+Hammer|Hammer\s+by\s+Jeremy)\b",
    "builders-workshop": r"\bBlock\s+(?:&|and)\s+Brush\b",
    "frenchies": r"\bFrenchies\b",
    "florafauna": r"\bFloraFauna\b",
}
PROVIDERS = ("Sophisticated Backpacks", "Farmer’s Delight", "Create")
GUIDE = "docs/player-guide.md"
MEDIA = {".apng", ".avif", ".gif", ".jpg", ".jpeg", ".mov", ".mp4", ".png", ".svg", ".webm", ".webp"}
LOOPS = {".apng", ".gif", ".mov", ".mp4", ".webm", ".webp"}
DEST = r"(?:<([^>]+)>|([^\s)]+))"
INLINE = re.compile(r"(!?)\[([^\]\n]*)\]\(\s*" + DEST)
REFERENCE = re.compile(r"^ {0,3}\[([^\]\n]+)\]:\s*" + DEST, re.M)
HTML = re.compile(r"<(img|a|video|source)\b[^>]*?\b(?:src|href)\s*=\s*(['\"])(.*?)\2[^>]*>", re.I)
HEADING = re.compile(r"^ {0,3}#{1,6}\s+(.+?)\s*#*\s*$", re.M)


def git(checkout, *args):
    result = subprocess.run(["git", "-C", str(checkout), *args], capture_output=True, timeout=20)
    if result.returncode:
        raise ValueError(result.stderr.decode("utf-8", errors="replace").strip())
    return result.stdout.decode("utf-8-sig").replace("\r\n", "\n")


def markdown(content):
    """Ignore fenced examples, inline code and comments before checking README markup."""
    content = re.sub(r"<!--.*?-->", lambda m: "\n" * m[0].count("\n"), content, flags=re.S)
    lines = []
    fence = None
    for line in content.splitlines():
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", line)
        if fence:
            if marker and marker[1].startswith(fence) and not marker[2].strip():
                fence = None
            lines.append("")
        elif marker:
            fence = marker[1]
            lines.append("")
        else:
            lines.append(re.sub(r"(`+)(.+?)\1", "", line))
    return "\n".join(lines)


def anchors(content):
    result = set()
    for heading in HEADING.finditer(content):
        label = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", heading[1])
        slug = re.sub(r"[^\w\- ]", "", label.lower()).replace(" ", "-")
        anchor = slug
        number = 0
        while anchor in result:
            number += 1
            anchor = f"{slug}-{number}"
        result.add(anchor)
    result.update(re.findall(r"<(?:a|h[1-6])\b[^>]*\b(?:name|id)=['\"]([^'\"]+)", content, flags=re.I))
    return result


def links(content):
    for match in INLINE.finditer(content):
        yield match.start(), match[3] or match[4], bool(match[1]), match[2]
    definitions = {" ".join(m[1].lower().split()): (m[2] or m[3]) for m in REFERENCE.finditer(content)}
    for match in re.finditer(r"(!?)\[([^\]\n]+)\](?:\[([^\]\n]*)\])?(?!\(|:)", content):
        label = " ".join((match[3] or match[2]).lower().split())
        if label in definitions:
            yield match.start(), definitions[label], bool(match[1]), match[2]
    for match in HTML.finditer(content):
        alt = re.search(r"\balt\s*=\s*(['\"])(.*?)\1", match[0], flags=re.I)
        yield match.start(), match[3], match[1].lower() != "a", alt[2] if alt else ""


def item(identifier, status, detail, evidence=None):
    result = dict(id=identifier, status=status, detail=detail)
    if evidence is not None:
        result["evidence"] = evidence
    return result


def provider_present(text, name):
    return re.search(r"(?<!\w)" + re.escape(name.replace("’", "'")) + r"(?!\w)", text.replace("’", "'"), re.I)


def inspect_readme(readme, files, read, projects, mod):
    content = markdown(readme)
    h1 = re.search(r"^#\s+.+$", content, re.M)
    sections = list(re.finditer(r"^##\s+(.+)$", content, re.M))
    lead_end = sections[0].start() if sections else len(content)
    opening = content[h1.end() if h1 else 0:lead_end]
    bullets = list(re.finditer(r"^[-*+]\s+(\S.*)$", opening, re.M))
    after_bullets = (h1.end() if h1 else 0) + bullets[-1].end() if bullets else lead_end
    before_bullets = re.split(r"^[-*+]\s+", opening, maxsplit=1, flags=re.M)[0]
    intro = any(line.strip() and not line.lstrip().startswith(("![", "<")) for line in before_bullets.splitlines())
    count_ok = bool(bullets)
    items = [item("opening", "PASS" if h1 and intro and count_ok and sections else "REVIEW",
                  f"Found {len(bullets)} opening bullets. Lead with an overview and distinct player benefits. There is no bullet limit.")]
    guides = set()
    problems = []
    media = []
    external = set()
    unknown_links = set()
    heading_cache = {"README.md": anchors(content)}
    for offset, link, embedded, alt in sorted(set(links(content))):
        try:
            parsed = urlsplit(link)
        except ValueError:
            problems.append(f"{link} (malformed destination)")
            continue
        suffix = PurePosixPath(parsed.path).suffix.lower()
        path = None
        if parsed.scheme or parsed.netloc:
            if parsed.scheme in ("http", "https", "") and parsed.netloc:
                external.add(link)
            elif parsed.scheme != "mailto":
                unknown_links.add(link)
        else:
            path = posixpath.normpath(unquote(parsed.path)) if parsed.path else "README.md"
            if path.startswith("/") or path == ".." or path.startswith("../"):
                problems.append(f"{link} (outside the checkout)")
            elif path not in files and not any(f.startswith(path.rstrip("/") + "/") for f in files):
                problems.append(f"{link} (missing at this revision)")
            elif path.endswith(".md") and path in files:
                if path not in heading_cache:
                    heading_cache[path] = anchors(markdown(read(path)))
                if parsed.fragment and unquote(parsed.fragment) not in heading_cache[path]:
                    problems.append(f"{link} (missing heading or anchor)")
                elif path != "README.md" and not embedded:
                    guides.add(link)
        if embedded or suffix in MEDIA:
            if offset >= lead_end:
                placement = "feature section"
            elif offset >= after_bullets:
                placement = "after benefits"
            else:
                placement = "before benefits"
            media.append(dict(source=link, kind="loop candidate" if suffix in LOOPS else "still or unknown",
                              embedded=embedded, alt=alt if embedded else None, placement=placement))
    items.append(item("links", "BLOCKED" if problems else "PASS", "Checked local committed links and Markdown anchors.", sorted(set(problems))))
    items.append(item("player-guide", "PASS" if any(urlsplit(p).path == GUIDE for p in guides) else "REVIEW",
                      "Link to the owning player guide for controls, recipes and detailed progression.", sorted(guides)))
    if external or unknown_links:
        items.append(item("external-links", "REVIEW", "Open destinations and verify rendering on the intended host.", sorted(external | unknown_links)))
    sibling_links = sorted(link for link in external if any(
        re.match(r"^/" + re.escape(project["repository"]) + r"(?:/|$)", urlsplit(link).path, re.I)
        and urlsplit(link).hostname in {"github.com", "raw.githubusercontent.com"}
        for key, project in projects.items() if key != mod and project["kind"] == "mod"))
    sibling_mentions = sorted({match[0] for key, name in SIBLING_NAMES.items() if key != mod
                               for match in re.finditer(name, content)})
    items.append(item("standalone", "REVIEW" if sibling_links or sibling_mentions else "PASS",
                      "Review cross-promotion in the README. Recognized sibling names and links are listed here.",
                      dict(links=sibling_links, mentions=sibling_mentions)))
    end = sections[1].start() if len(sections) > 1 else len(content)
    lead = {link for offset, link, embedded, _ in links(content) if embedded and after_bullets <= offset < end}
    hero = next((m["source"] for m in media if m["source"] in lead), None)
    feature_media = [m for m in media if m["embedded"] and m["placement"] == "feature section" and m["source"] != hero]
    missing_alt = [m["source"] for m in media if m["embedded"] and not (m["alt"] or "").strip()]
    items.append(item("media", "REVIEW", f"Lead visual · {hero or 'missing'}. Found {len(feature_media)} other feature visuals. "
                      "Review the lead still or clip, alt text and playback.",
                      dict(hero=hero, missingAlt=sorted(set(missing_alt)), references=media)))
    if mod == "frenchies":
        missing_intro = [name for name in PROVIDERS if not provider_present(opening, name)]
        optional_section = None
        for index, section in enumerate(sections):
            end = sections[index + 1].start() if index + 1 < len(sections) else len(content)
            body = content[section.end():end]
            if "docs/optional-integrations.md" in body and all(provider_present(body, name) for name in PROVIDERS):
                optional_section = section[1]
        items.append(item("optional-integrations", "REVIEW" if missing_intro or not optional_section else "PASS",
                          "Mention all three providers briefly in the intro and give them a dedicated section near the bottom with the compatibility guide.",
                          dict(missingFromIntro=missing_intro, section=optional_section)))
        items.append(item("gallery", "REVIEW", "Curate distinct toy, outfit, adventure and courier moments. Identify earlier-version footage and verify each host preview."))
    items.append(item("editorial", "REVIEW", "Review player value, accuracy of gameplay claims, placement, and media provenance before approving copy."))
    return items, sorted(guides)


def load(mod, checkout=None):
    projects, _ = ecosystem.registry(wb.HOME / "ecosystem.json")
    if mod not in PROFILES or projects.get(mod, {}).get("kind") != "mod":
        raise ValueError("Choose a registered standalone mod")
    project = projects[mod]
    primary = (wb.HOME.parent / project["checkout"]).resolve()
    folder = Path(checkout).resolve() if checkout else primary
    result = dict(mod=mod, project=project["repository"], checkout=str(folder), revision=None, items=[], guides=[], targets=[])
    items = result["items"]
    try:
        if not (folder / ".git").exists():
            raise ValueError("The checkout is unavailable")
        if folder != primary and (primary / ".git").exists():
            common_dir = ("rev-parse", "--path-format=absolute", "--git-common-dir")
            if git(folder, *common_dir).strip() != git(primary, *common_dir).strip():
                raise ValueError("Choose a worktree registered with this mod’s primary checkout")
        result["revision"] = revision = git(folder, "rev-parse", "--verify", "HEAD^{commit}").strip()
        if git(folder, "--no-optional-locks", "status", "--porcelain").strip():
            items.append(item("worktree", "REVIEW", "The checkout has local changes. This report reads committed files only."))
        files = set(git(folder, "ls-tree", "-r", "--name-only", "-z", revision).split("\0"))
        files.discard("")

        def read(path):
            return git(folder, "show", f"{revision}:{path}")

        if "README.md" not in files:
            items.append(item("readme", "BLOCKED", "README.md is missing from this revision."))
            return result, "", files, None
        readme = read("README.md")
        checks, result["guides"] = inspect_readme(readme, files, read, projects, mod)
        items.extend(checks)
        media = next(c["evidence"] for c in checks if c["id"] == "media")
        result["showcase"] = showcase.inventory(result, media, files, git)
        result["showcase"]["production"] = production_brief(mod, revision, files, read)
        if project.get("marketingPalette"):
            from workbench_production import template
            brief = result["showcase"]["production"]
            brief["starter"] = template(mod, brief, project["marketingPalette"])
        items.append(item("showcase", "REVIEW", result["showcase"]["summary"], result["showcase"]))
        result["targets"] = sorted(match[1] for path in files
                                   if (match := re.fullmatch(r"versions/([^/]+-(?:fabric|neoforge))/gradle\.properties", path)))
        install = re.search(r"^##\s+Installation\s*\n(.*?)(?=^##\s|\Z)", markdown(readme), re.M | re.S | re.I)
        games = set(re.findall(r"\b\d+\.\d+(?:\.\d+)?\b", install[1])) if install else set()
        expected = {target.rsplit("-", 1)[0] for target in result["targets"]}
        loaders = {target.rsplit("-", 1)[1] for target in result["targets"]}
        advertised_loaders = set(re.findall(r"\b(?:fabric|neoforge)\b", install[1].lower())) if install else set()
        matrix_ok = bool(expected) and games == expected and loaders == advertised_loaders
        items.append(item("installation", "PASS" if matrix_ok else "REVIEW",
                          "Compare the README installation section with committed Gradle targets. Review provider-specific support separately.",
                          dict(advertisedGames=sorted(games), advertisedLoaders=sorted(advertised_loaders), gradleTargets=result["targets"])))
        if "gradle.properties" in files:
            version = re.search(r"^\s*mod_version\s*=\s*([^\r\n]+)", read("gradle.properties"), re.M)
            result["sourceVersion"] = version[1].strip() if version else None
        return result, readme, files, read
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        items.append(item("checkout", "UNKNOWN", str(error)))
        return result, "", set(), None


def summarize(result):
    statuses = {entry["status"] for entry in result["items"]}
    result["status"] = next((status for status in ("BLOCKED", "UNKNOWN", "REVIEW") if status in statuses), "PASS")
    return result


def report(mod, checkout=None):
    result, _, _, _ = load(mod, checkout)
    return summarize(result)


def capture_records(mod, revision):
    if not wb.DB.is_file():
        return []
    try:
        with wb.database(readonly=True) as connection:
            return [dict(id=row["id"], scene=row["scene"], target=row["target"], sha256=row["sha256"])
                    for row in wb.rows(connection, "capture")
                    if row.get("mod") == mod and row.get("revision") == revision]
    except (OSError, sqlite3.Error, ValueError, KeyError):
        return None


def draft(result, readme, files, read, base=None):
    mod = result["mod"]
    project = PROFILES[mod]
    folder = result["checkout"]
    revision = result["revision"]
    source = f"https://github.com/{result['project']}/blob/{revision}/"
    lines = [f"# {project['name']} release marketing draft", "",
             *([project["tagline"], ""] if "tagline" in project else []),
             f"Source revision `{revision}`. Source mod version `{result.get('sourceVersion') or 'unknown'}`.", "",
             f"[README]({source}README.md) · [Player guide]({source}{GUIDE})", "",
             "Check the actual release artifact’s version and support before posting.", "", "## Changes and release notes", ""]
    base_revision = None
    change_paths = []
    if base:
        base_revision = git(folder, "rev-parse", "--verify", "--end-of-options", f"{base}^{{commit}}").strip()
        if git(folder, "merge-base", base_revision, revision).strip() != base_revision:
            raise ValueError("The release base must be an ancestor of the audited revision")
        log = git(folder, "log", "--format=%H%x09%s", f"{base_revision}..{revision}", "-n", "20")
        change_paths = git(folder, "diff", "--name-only", "-z", base_revision, revision).strip("\0").split("\0")
        change_paths = [path for path in change_paths if path]
        lines += [f"[Compare the release range](https://github.com/{result['project']}/compare/{base_revision}...{revision}).", ""]
    else:
        log = git(folder, "log", "--format=%H%x09%s", revision, "-n", "8")
        lines += ["Recent commit context. Choose the prior shipped revision with `--base` to scope the release notes.", ""]
    if log.strip():
        for entry in log.splitlines():
            identity, _, subject = entry.partition("\t")
            lines.append(f"- [`{identity[:12]}`](https://github.com/{result['project']}/commit/{identity}) {subject}")
    else:
        lines.append("- The selected revisions have no intervening commits.")
    changelog = next((path for path in sorted(files) if path.lower() == "changelog.md"), None)
    candidate = None
    if changelog:
        lines += ["", f"[Read the committed changelog]({source}{quote(changelog)})."]
        unreleased = re.search(r"^##\s+\[?Unreleased\]?[^\n]*\n(.*?)(?=^##\s|\Z)", read(changelog), re.M | re.S | re.I)
        if unreleased and unreleased[1].strip():
            lines += ["", "Committed unreleased notes to review against the chosen release range.", ""]
            lines.extend(f"> {line}" for line in unreleased[1].strip().splitlines())
            bullets = re.findall(r"^[-*+]\s+(.+)$", unreleased[1], re.M)
            if bullets:
                candidate = bullets[0]
    guide_changes = [path for path in change_paths if path.endswith(".md") and (path.startswith("docs/") or path == "README.md")]
    if guide_changes:
        lines += ["", "Changed guides and overview pages", ""]
        lines.extend(f"- [{path}]({source}{quote(path)})" if path in files else f"- `{path}` (removed)" for path in guide_changes)
    if candidate is None:
        opening_bullet = re.search(r"^[-*+]\s+(.+)$", readme, re.M)
        candidate = opening_bullet[1] if opening_bullet else None
    lines += ["", "Draft release note for review", ""]
    if candidate:
        lines += [f"- {candidate}", "  Verify this existing copy against the release range and capture the observed result."]
    lines += ["- **[Player outcome]** — [What changed, how to try it, and an observed result from this revision.]",
              "- **[Compatibility or progression, where applicable]** — [Name the actual target, optional provider, or prerequisite and link its guide.]",
              "", "## README draft and review", ""]
    opening = re.split(r"^##\s+", readme, maxsplit=1, flags=re.M)[0].strip()
    if opening:
        lines += ["Current opening to revise against the release range.", ""]
        lines.extend(f"> {line}" for line in opening.splitlines())
        lines.append("")
    lines += ["- Describe the first recognizable player experience. Give each distinct benefit a bullet, with no fixed count.",
              "- Replace a benefit bullet only when the release changes what the player can do. Use named tools, actions or moments.",
              "- Lead with a still or clip after the benefits or in the first feature story. Show each action beside its player outcome.",
              "- Link the relevant guide for controls, recipes, prerequisites and technical setup."]
    if mod == "frenchies":
        lines += ["- Mention Sophisticated Backpacks, Farmer’s Delight and Create in the opening. Keep the detailed optional integrations near the bottom and link their loader and version guidance.",
                  "- Curate the gallery around a few different activities and label earlier-version footage."]
    lines += ["", "Local audit findings", ""]
    lines.extend(f"- **{check['status']}** · {check['detail']}" for check in result["items"])
    lines += ["", "## Gameplay shot list", "", project["direction"], "",
              "Capture real gameplay from the stated revision. Target 5–8 seconds per loop. Write alt text describing the action and result.", ""]
    for index, (title, action, anchor) in enumerate(project["shots"]):
        placement = "Possible lead" if index == 0 else "Feature section"
        lines.append(f"- **{placement} · {title}.** {action} [Guide]({source}{GUIDE}#{anchor})")
    if mod == "frenchies":
        lines.append(f"- **Gallery · Optional integrations.** Capture one recognizable outcome per provider on a supported target. [Compatibility guide]({source}docs/optional-integrations.md)")
    lines += ["", "## Evidence and media review", "",
              "- Record the source revision, Minecraft target, loader, providers, scene and local evidence path for each new shot.",
              "- Verify that the setup and result match the copy. Preview each loop through its cut point and check alt text and playback on each intended page.",
              "- Confirm the clip is from the shipped version or label the earlier version. Review each use before posting.", ""]
    inventory = result["showcase"]
    lines += [inventory["summary"], ""]
    for scene in inventory["scenes"]:
        lines.append(f"- {scene['description']} · `{scene['command']}`")
    for asset in inventory["assets"]:
        lines.append(f"- {asset['status']} · `{asset['path']}` · {asset['reason']}")
    for take in inventory["takes"]:
        lines.append(f"- Saved take `{take['take']}` · {take['scene']} · {take['revision'] or 'historical'} · {take['lastMs']} ms")
    lines.append("")
    captures = capture_records(mod, revision)
    if captures:
        lines += ["Workbench captures registered against the selected revision. Review the scene and file before using it.", ""]
        lines.extend(f"- `{capture['id']}` · {capture['scene']} · `{capture['target']}` · SHA-256 `{capture['sha256']}`" for capture in captures)
    else:
        lines.append("No matching Workbench captures were found." if captures == [] else "The local Workbench capture index could not be read.")
    return dict(baseRevision=base_revision, changedPaths=change_paths, captures=captures, markdown="\n".join(lines) + "\n")


def packet(mod, base=None, output=None, checkout=None):
    result, readme, files, read = load(mod, checkout)
    summarize(result)
    if not read:
        return result
    result.update(draft(result, readme, files, read, base))
    if output:
        path = Path(output).resolve()
        if path.suffix.lower() != ".md" or path.is_relative_to(Path(result["checkout"])):
            raise ValueError("Choose a new Markdown path outside the mod checkout")
        with path.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(result["markdown"])
        result["output"] = str(path)
    return result


def production_brief(mod, revision, files, read):
    """Expose public creative choices only. Dashboard refresh never touches OneDrive."""
    profile = PROFILES[mod]
    title = profile["name"]
    brief = dict(title=title, revision=revision, direction=profile["direction"],
                 shots=[dict(caption=c, action=a) for c, a, _ in profile["shots"]])
    if "docs/marketing/production.json" in files:
        try:
            recipe = json.loads(read("docs/marketing/production.json"))
            if recipe["mod"] != mod:
                raise ValueError("Wrong mod")
            brief.update(edition=recipe["edition"], source=recipe["revision"],
                         assets=len(recipe["sources"]), pinned=bool(recipe["approved"]),
                         films=[dict(name=f["name"], seconds=sum(c["frames"] for c in f["cuts"]) / 30)
                                for f in recipe["films"]])
        except (KeyError, ValueError, TypeError):
            brief["error"] = "Check the committed production recipe"
    verb = "Refresh" if brief.get("edition") else "Create"
    brief["request"] = (f"{verb} the {title} pre-release marketing kit using Workbench marketing prepare {mod}. "
                        "Draft the launch plan, listing copy and private outreach tracker. "
                        "Prepare a 14-second cut, 26-second trailer, thumbnail, subtitles and script. "
                        "Preserve private sources in OneDrive. Show me the verified drafts before publication.")
    return brief


def marketing(mode, **args):
    if mode == "prepare":
        from workbench_campaign import prepare
        return prepare(**args)
    if mode in ("backup", "restore"):
        import workbench_media_backup
        return getattr(workbench_media_backup, mode)(**args)
    if mode in ("start", "index"):
        from workbench_production import start, index
        if mode == "index":
            return index(**args)
        info = report(**args)
        if not info.get("showcase"):
            raise ValueError("Choose an available registered mod checkout")
        return start(args["mod"], info["showcase"]["production"])
    if mode == "capture":
        mode = "record"
    if mode == "archive":
        from marketing_library import archive
        return archive(**args)
    if mode == "render":
        if args["take"] in PROFILES:
            args["mod"] = args.pop("take")
            for opt, default in (("start", 0), ("duration", 6), ("still", False), ("width", 640), ("clip", False)):
                if args.pop(opt, default) != default:
                    raise ValueError("Trim options apply only to recorded takes")
        else:
            for opt in ("library_root", "output", "checkout"):
                if args.pop(opt, None) is not None:
                    raise ValueError("Production options require a mod key")
            return showcase.run(mode, **args)
    if mode in ("preserve", "render", "verify", "package"):
        from workbench_production import production
        mod = args.pop("mod")
        info, _, files, read = load(mod, args.pop("checkout", None))
        if not read or "docs/marketing/production.json" not in files:
            raise ValueError("Commit docs/marketing/production.json in a registered checkout first")
        result = production(mode, mod, read, **args)
        return dict(result, recipeRevision=info["revision"])
    if mode in ("scenes", "takes", "record", "import"):
        return showcase.run(mode, **args)
    return (report if mode == "audit" else packet)(**args)


def register(sub, extra):
    family = sub.add_parser("marketing", help="Audit a README and prepare a local marketing draft")
    commands = family.add_subparsers(dest="mode", required=True)
    showcase.register(commands)
    prep = commands.add_parser("prepare", help="Prepare the pre-release launch plan, copy, shot list and available films")
    prep.add_argument("mod", choices=PROFILES)
    prep.add_argument("--checkout")
    prep.add_argument("--base")
    prep.add_argument("--library", dest="library_root", type=Path)
    prep.add_argument("--ffmpeg", type=Path)
    prep.add_argument("--plan-only", action="store_true", help="Skip rendering an existing production")
    for mode in ("backup", "restore"):
        task = commands.add_parser(mode, help=f"{mode.title()} local plans, takes and drafts in a private snapshot")
        task.add_argument("mod", choices=PROFILES)
        task.add_argument("--edition", required=True)
        task.add_argument("--library", dest="library_root", type=Path)
    starter = commands.add_parser("start", help="Create a new local trailer plan with both timelines")
    starter.add_argument("mod", choices=PROFILES)
    starter.add_argument("--checkout")
    index = commands.add_parser("index", help="Pin only the selected sources in an unapproved recipe")
    index.add_argument("mod", choices=PROFILES)
    index.add_argument("--source", type=Path, required=True)
    index.add_argument("--draft", type=Path, required=True)
    index.add_argument("--ffmpeg", type=Path)
    for mode, help_text in (
        ("preserve", "Copy the committed recipe's pinned inputs to OneDrive"),
        ("archive", "Save a curated private folder to a new OneDrive archive edition"),
        ("verify", "Check production inputs and decode the existing films"),
        ("package", "Verify and ZIP only approved public outputs locally"),
    ):
        command = commands.add_parser(mode, help=help_text)
        command.add_argument("mod", choices=PROFILES)
        command.add_argument("--library", dest="library_root", type=Path)
        if mode == "archive":
            command.add_argument("--edition", required=True)
        else:
            command.add_argument("--checkout")
        if mode in ("preserve", "archive"):
            command.add_argument("--source", type=Path, required=True)
        else:
            command.add_argument("--output", type=Path)
            command.add_argument("--ffmpeg", type=Path)
    for mode in ("audit", "packet"):
        command = commands.add_parser(mode)
        command.add_argument("mod", choices=PROFILES)
        command.add_argument("--checkout", help="Read a feature worktree for this mod")
        if mode == "packet":
            command.add_argument("--base", help="Git ref containing the previous shipped revision")
            command.add_argument("--output", help="New local Markdown file outside the mod checkout")
    extra["marketing"] = marketing
