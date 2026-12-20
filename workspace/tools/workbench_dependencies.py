"""Read primary Gradle pins locally. Only an explicit refresh requests release metadata."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from http.client import HTTPException
import json
from pathlib import Path
import re
import subprocess
import tempfile
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET

import ecosystem
import workbench as wb

LOADER = "https://meta.fabricmc.net/v2/versions/loader/"
API = "https://maven.fabricmc.net/net/fabricmc/fabric-api/fabric-api/maven-metadata.xml"
NEO = "https://maven.neoforged.net/releases/net/neoforged/neoforge/maven-metadata.xml"
FORGE = "https://maven.minecraftforge.net/net/minecraftforge/forge/maven-metadata.xml"
MODRINTH = "https://api.modrinth.com/v2/project/"
WATCH = "NeoForge stable for Wands"
ERRORS = (ValueError, KeyError, IndexError, TypeError, AttributeError, OSError)


def provider(name, coordinate, scope):
    parts = coordinate.split(":")
    project = parts[1]
    source = None
    if parts[0] == "maven.modrinth" and re.fullmatch(r"[\w-]+", project):
        source = MODRINTH + project + "/version"
    elif parts[0] == "curse.maven":
        source = "https://www.curseforge.com/minecraft/mc-mods/" + project.rsplit("-", 1)[0] + "/files"
    return dict(dependency=name, installed=parts[2], source=source, coordinate=coordinate, scope=scope)


def inventory(mod, folder):
    wands = mod == "wands"
    if wands:
        build = (folder / "build.gradle.kts").read_text(encoding="utf8")
        loader_pin = re.search(r'(?m)^\s*fabricLoaderVersion\s*=\s*if \(minecraft == "([^"]+)"\) "([^"]+)" else "([^"]+)"\s*$', build)
    matrix = folder / "gradle/providers.json"
    if matrix.exists() or mod == "frenchies":
        providers = json.loads(matrix.read_text(encoding="utf-8-sig"))
        if providers["schemaVersion"] != 1:
            raise ValueError("Unknown provider schema")
    else:
        providers = None
    for target in ecosystem.declared_targets(folder):
        game, loader = target.rsplit("-", 1)
        path = f"versions/{target}/gradle.properties"
        props = {k.strip(): v.strip() for k, v in ecosystem.properties(folder / path).items()}
        if not re.fullmatch(r"\d+\.\d+(\.\d+)?", game) or props.get(
                "deps.minecraft" if wands else "minecraft_version") != game:
            raise ValueError("Invalid game pin for " + target)

        def pin(name, value, source, file=path):
            return dict(target=target, dependency=name, installed=value, source=source, file=file)

        if loader == "fabric":
            if wands:
                version = loader_pin[2 if game == loader_pin[1] else 3] if loader_pin else None
                yield pin("Fabric Loader", version, LOADER + game, "build.gradle.kts")
            elif "fabric_loader_version" in props:
                yield pin("Fabric Loader", props["fabric_loader_version"], LOADER + game)
            else:
                script = "gradle/fabric.gradle" if (folder / "gradle/fabric.gradle").exists() else "fabric.gradle"
                text = (folder / script).read_text(encoding="utf8")
                default = re.search(r"findProperty\('fabric_loader_version'\)\s*\?:\s*'([^']+)'", text)
                yield pin("Fabric Loader", default[1] if default else None, LOADER + game, script)
            yield pin("Fabric API", props.get("deps.fabric-api" if wands else "fabric_api_version"), API)
        elif loader == "neoforge":
            version = props.get("deps.neoforge" if wands else "neo_version")
            yield pin("NeoForge", version, NEO)
            if wands and game == "26.4":
                yield pin(WATCH, version, NEO)
        elif loader == "forge":
            yield pin("Forge", props.get("deps.forge"), FORGE)
        else:
            raise ValueError("Unknown loader " + loader)

        if wands:
            for key, value in props.items():
                if not value or key.startswith("deps.") or key.endswith("_min"):
                    continue
                if key in ("modmenu_version", "cloth_config_version"):
                    if key == "modmenu_version" and loader != "fabric":
                        continue
                    project = "modmenu" if key == "modmenu_version" else "cloth-config"
                    yield pin(project, value, MODRINTH + project + "/version")
                elif key == "rtree_version":
                    yield pin(key, value, None)
                elif ":" in value:
                    for coord in value.split(","):
                        yield dict(provider(key, coord.strip(), "optional"), target=target, file=path)

        if providers:
            versions = providers["versions"]
            rows = versions[providers["aliases"].get(game, game)]
            for name, row in rows.items():
                groups = {"runtime": row.get(loader) or row.get("both", []), "compile": row.get("api", [])}
                if loader == "neoforge" and "compileFrom" in row:
                    other = row["compileFrom"]
                    groups["compile from " + other] = versions[other][name][loader]
                for scope, coords in groups.items():
                    for coord in coords:
                        yield dict(provider(name, coord, scope), target=target, file="gradle/providers.json")


def fetch(url):
    request = Request(url, headers={"User-Agent": "jeremyepling/minecraft-workspace/1.0"})
    try:
        with urlopen(request, timeout=10) as response:
            body = response.read(12_000_001)
        if len(body) > 12_000_000:
            return "Oversize metadata"
        if url.endswith(".xml"):
            return [e.text for e in ET.fromstring(body).findall("versioning/versions/version")]
        return json.loads(body)
    except (*ERRORS, HTTPException, ET.ParseError) as error:
        return "Metadata request failed (" + type(error).__name__ + ")"


def numeric(version):
    return tuple(map(int, re.findall(r"\d+", version)))


def select(pin, metadata):
    """Return candidate pin, display version and comparison note."""
    game, loader = pin["target"].rsplit("-", 1)
    url = pin["source"]
    if url.startswith(MODRINTH):
        releases = [v for v in metadata if game in v["game_versions"] and loader in v["loaders"]]
        if not releases:
            return None, None, "No exact game and loader match"
        best = max(releases, key=lambda v: (v["version_type"] == "release", v["date_published"]))
        identifier = best["id"] if "coordinate" in pin else best["version_number"]
        return identifier, best["version_number"], "Modrinth " + best["version_type"]
    if url.startswith(LOADER):
        versions = [v["loader"]["version"] for v in metadata if v["loader"]["stable"] is True]
    elif url == API:
        versions = [v for v in metadata if re.fullmatch(r"[\d.]+\+" + re.escape(game), v)]
    elif url == FORGE:
        versions = [v for v in metadata if re.fullmatch(re.escape(game) + r"-[\d.]+", v)]
    else:
        prefix = game[2:] if game.startswith("1.") else game + (".0" if game.count(".") == 1 else "")
        pattern = re.escape(prefix) + r"\.\d+"
        versions = [v for v in metadata if re.fullmatch(pattern, v)]
        if pin["dependency"] == WATCH:
            versions = sorted(versions, key=numeric)
            if versions:
                return versions[0], versions[0], ("First stable available. Check nicguzzo/wands main and "
                                                  "https://github.com/nicguzzo/wands/pull/165")
            return None, None, "Waiting for first stable NeoForge 26.4.0 build"
        if not versions:
            versions = [v for v in metadata if re.fullmatch(pattern + "-beta", v)]
    best = max(versions, key=numeric, default=None)
    return best, best, "Exact game candidate" if best else "No matching release"


def compare(pin, sources):
    def row(status, reason, candidate=None, display=None):
        return dict(pin, candidate=candidate, candidate_version=display, status=status, reason=reason)

    if not pin["installed"]:
        return row("BLOCKED", "Missing or unrecognized pin")
    url = pin["source"]
    if url not in sources:
        return row("REVIEW", "Check file or Maven coordinate manually")
    data = sources[url]
    if not isinstance(data, list) or not data:
        return row("BLOCKED", data if isinstance(data, str) else "Missing metadata")
    try:
        candidate, display, note = select(pin, data)
    except ERRORS:
        return row("BLOCKED", "Malformed release metadata")
    if pin["dependency"] == WATCH:
        return row("REVIEW" if candidate else "PASS", note, candidate, display)
    if not candidate:
        return row("REVIEW" if url.startswith(MODRINTH) else "BLOCKED", note)
    same = pin["installed"] == candidate and not pin.get("scope", "").startswith("compile from")
    return row("PASS" if same else "REVIEW", note, candidate, display)


def cache(mod):
    return wb.HOME / ".workbench" / "dependencies" / (mod + ".json")


def projects():
    registry, _ = ecosystem.registry(wb.HOME / "ecosystem.json")
    return {k: p for k, p in registry.items() if p["kind"] == "mod" or k == "wands"}


def local(mod, revision=None):
    result = dict(mod=mod, revision=revision, status="BLOCKED", items=[], checked_at=None)
    try:
        registry = projects()
        folder = wb.HOME.parent / registry[mod]["checkout"]
        if not (folder / ".git").exists():
            return dict(result, reason="Missing checkout")
        if revision is None:
            revision = ecosystem.snapshot(wb.HOME.parent, registry, [mod])[mod]
            result["revision"] = revision
        pins = list(inventory(mod, folder))
        if not pins:
            return dict(result, reason="No targets")
        result["items"] = [dict(pin, status="UNKNOWN", reason="Refresh required",
                                candidate=None, candidate_version=None) for pin in pins]
        if revision.endswith("+dirty"):
            return dict(result, reason="Dirty checkout")
        return dict(result, status="UNKNOWN", reason="Refresh required")
    except (*ERRORS, subprocess.SubprocessError) as error:
        return dict(result, reason=f"Cannot read checkout pins ({error})")


def summary(result, rows, stamp):
    status = next(s for s in ("BLOCKED", "REVIEW", "PASS") if any(i["status"] == s for i in rows))
    reason = ", ".join(f"{sum(i['status'] == s for i in rows)} {s}" for s in ("BLOCKED", "REVIEW", "PASS"))
    return dict(result, items=rows, checked_at=stamp, status=status,
                reason=reason + ". Build pins and release metadata only. Runtime compatibility unverified.")


def report(mod, revision=None):
    result = local(mod, revision)
    if result["status"] == "BLOCKED":
        return result
    try:
        saved = json.loads(cache(mod).read_text(encoding="utf8"))
        rows = saved["items"]
        age = datetime.fromisoformat(wb.now()) - datetime.fromisoformat(saved["checked_at"])
        if (saved["revision"] != result["revision"] or saved["mod"] != mod or
                not timedelta() <= age < timedelta(hours=24)):
            return dict(result, reason="Stale dependency metadata. Refresh required.")
        for pin, row in zip(result["items"], rows, strict=True):
            if (row["status"] not in ("BLOCKED", "PASS", "REVIEW") or not row["reason"]
                    or "candidate" not in row or any(row[k] != value for k, value in pin.items()
                        if k not in ("status", "reason", "candidate", "candidate_version"))):
                raise ValueError("Mismatched metadata")
        return summary(result, rows, saved["checked_at"])
    except FileNotFoundError:
        return result
    except ERRORS:
        return dict(result, reason="Unreadable dependency cache. Refresh required.")


def save(result):
    file = cache(result["mod"])
    file.parent.mkdir(parents=True, exist_ok=True)
    temp = tempfile.NamedTemporaryFile("w", encoding="utf8", dir=file.parent, delete=False)
    path = Path(temp.name)
    try:
        with temp:
            json.dump(result, temp)
        path.replace(file)
    finally:
        path.unlink(missing_ok=True)


def dependencies(mod=None, refresh=False):
    names = [mod] if mod else projects()
    if not refresh:
        return [report(name) for name in names]
    results = [local(name) for name in names]
    urls = sorted({pin["source"] for result in results if result["status"] != "BLOCKED"
                   for pin in result["items"] if (pin["source"] or "").startswith(
                       (LOADER, API, NEO, FORGE, MODRINTH))})
    with ThreadPoolExecutor(max_workers=5) as pool:
        sources = dict(zip(urls, pool.map(fetch, urls)))
    for index, result in enumerate(results):
        if result["status"] == "BLOCKED":
            continue
        current = local(result["mod"])
        if current != result:
            results[index] = dict(current, status="BLOCKED", reason="Checkout changed during refresh")
            continue
        rows = [compare(pin, sources) for pin in result["items"]]
        updated = summary(result, rows, wb.now())
        try:
            save(updated)
            results[index] = updated
        except OSError:
            results[index] = dict(updated, status="BLOCKED", reason="Cannot save dependency cache")
    return results


def register(sub, extra):
    parser = sub.add_parser("dependencies", help="Compare Gradle pins with cached public releases")
    parser.add_argument("--mod")
    parser.add_argument("--refresh", action="store_true", help="Fetch public release metadata")
    extra["dependencies"] = dependencies
