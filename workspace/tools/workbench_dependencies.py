"""Read primary Gradle pins locally. Only an explicit refresh requests release metadata."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import hashlib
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
MODRINTH = "https://api.modrinth.com/v2/project/"
LIGHTS = "dev.lambdaurora.lambdynamiclights:lambdynamiclights-api"
CARDINAL = "org.ladysnake.cardinal-components-api"
TWELVE = "net.blay09.mods"
MAVEN = {
    LIGHTS: "https://maven.gegy.dev",
    "top.theillusivec4.curios:curios-neoforge": "https://maven.theillusivec4.top",
    **{CARDINAL + ":cardinal-components-" + module: "https://maven.ladysnake.org/releases"
       for module in ("base", "entity")},
    **{TWELVE + ":" + module: "https://maven.twelveiterations.com/repository/maven-public"
       for module in ("waystones-common", "balm-common", "shogi-api")},
}
ERRORS = (ValueError, KeyError, IndexError, TypeError, AttributeError, OSError)


def provider(name, coordinate, scope):
    parts = coordinate.split(":")
    project = parts[1]
    source = None
    module = ":".join(parts[:2])
    if module in MAVEN:
        source = f"{MAVEN[module]}/{parts[0].replace('.', '/')}/{project}/maven-metadata.xml"
    if parts[0] == "maven.modrinth" and re.fullmatch(r"[\w-]+", project):
        source = MODRINTH + project + "/version"
    elif parts[0] == "curse.maven":
        source = "https://www.curseforge.com/minecraft/mc-mods/" + project.rsplit("-", 1)[0] + "/files"
    return dict(dependency=name, installed=parts[2], source=source, coordinate=coordinate, scope=scope)


def inventory(mod, folder):
    if mod == "frenchies":
        script = (folder / "gradle/shared.gradle").read_text(encoding="utf8")
        legacy = re.search(re.escape(LIGHTS) + r":([\d.]+\+1\.21\.1:mojmap)", script)
        mapping = re.search(r"def dynamicLightsVersion\s*=\s*\[([^]]+)\]", script)
        lights = dict(re.findall(r"'([\d.]+)'\s*:\s*'([^']+)'", mapping[1])) if mapping else {}
        if legacy:
            lights["1.21.1"] = legacy[1]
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
        if not re.fullmatch(r"\d+\.\d+(\.\d+)?", game) or props.get("minecraft_version") != game:
            raise ValueError("Invalid game pin for " + target)

        def pin(name, value, source, minimum_key, file=path):
            if minimum_key == "neo_version_range":
                supported = props.get(minimum_key)
                lower = re.match(r"^\[\s*([^,\]\s]+)\s*[,\]]", supported or "")
                minimum = lower[1] if lower else None
            else:
                # Legacy Fabric manifests substitute the development pin in their >= constraint.
                minimum = props.get(minimum_key, value)
                supported = ">=" + minimum if minimum else None
            return dict(target=target, dependency=name, installed=value, development=value,
                        minimum=minimum, supported=supported, source=source, file=file,
                        minimum_source=path + "#" + minimum_key if minimum_key in props else
                        ("development" if loader == "fabric" else None))

        if loader == "fabric":
            if "fabric_loader_version" in props:
                yield pin("Fabric Loader", props["fabric_loader_version"], LOADER + game, "fabric_loader_min_version")
            else:
                script = "gradle/fabric.gradle" if (folder / "gradle/fabric.gradle").exists() else "fabric.gradle"
                text = (folder / script).read_text(encoding="utf8")
                default = re.search(r"findProperty\('fabric_loader_version'\)\s*\?:\s*'([^']+)'", text)
                yield pin("Fabric Loader", default[1] if default else None, LOADER + game,
                          "fabric_loader_min_version", script)
            yield pin("Fabric API", props.get("fabric_api_version"), API, "fabric_api_min_version")
        elif loader == "neoforge":
            version = props.get("neo_version")
            yield pin("NeoForge", version, NEO, "neo_version_range")
        else:
            raise ValueError("Unknown loader " + loader)

        if mod == "frenchies":
            coordinate = LIGHTS + ":" + lights.get(game, "")
            yield dict(provider("lambdynamiclights", coordinate, "compile"), target=target, file="gradle/shared.gradle")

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


def maven_candidate(pin, metadata, game):
    """Prefer the target game. Fall back only to the already pinned artifact line."""
    current = pin["installed"]
    group = pin["coordinate"].split(":", 1)[0]
    if group == CARDINAL:
        # The game is absent from these versions. Never cross a minor boundary.
        prefix = current.rsplit(".", 1)[0]
        patterns = [re.escape(prefix) + r"\.\d+"]
    elif group == TWELVE:
        prefix = game + (".0" if game.count(".") == 1 else "")
        patterns = [re.escape(label) + r"\.\d+" for label in (prefix, current.rsplit(".", 1)[0])]
    else:
        patterns = [r"\d+\.\d+\.\d+(-beta(\.\d+)?)?\+" + re.escape(label)
                    for label in (game, current.split("+")[1])]
    for index, pattern in enumerate(patterns):
        matches = [v for v in metadata if re.fullmatch(pattern, v)]
        if matches:
            best = max(matches, key=lambda v: ("-beta" not in v, numeric(v.split("+")[0])))
            note = "Pinned Maven line only. Confirm game compatibility." if index or group == CARDINAL else "Maven game label"
            return best, best, note
    return None, None, "No matching Maven line"


def select(pin, metadata):
    """Return candidate pin, display version and comparison note."""
    game, loader = pin["target"].rsplit("-", 1)
    url = pin["source"]
    if url.startswith(tuple(MAVEN.values())):
        return maven_candidate(pin, metadata, game)
    if url.startswith(MODRINTH):
        releases = [v for v in metadata if game in v["game_versions"] and loader in v["loaders"]]
        if not releases:
            return None, None, "No exact game and loader match"
        best = max(releases, key=lambda v: (v["version_type"] == "release", v["date_published"]))
        return best["id"], best["version_number"], "Modrinth " + best["version_type"]
    if url.startswith(LOADER):
        versions = [v["loader"]["version"] for v in metadata if v["loader"]["stable"] is True]
    elif url == API:
        versions = [v for v in metadata if re.fullmatch(r"[\d.]+\+" + re.escape(game), v)]
    else:
        prefix = game[2:] if game.startswith("1.") else game + (".0" if game.count(".") == 1 else "")
        pattern = re.escape(prefix) + r"\.\d+"
        versions = [v for v in metadata if re.fullmatch(pattern, v)]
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
    if not candidate:
        return row("REVIEW" if "coordinate" in pin else "BLOCKED", note)
    same = pin["installed"] == candidate and not pin.get("scope", "").startswith("compile from")
    return row("PASS" if same else "REVIEW", note, candidate, display)


def cache(mod):
    return wb.HOME / ".workbench" / "dependencies" / (mod + ".json")


def projects():
    registry, _ = ecosystem.registry(wb.HOME / "ecosystem.json")
    return {k: p for k, p in registry.items() if p["kind"] == "mod"}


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
                reason=reason + ". Status compares development pins with upstream releases.")


def cached(mod, revision=None):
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
            # Earlier caches have the same revision and pin identity, without support fields.
            if "development" in pin and "development" not in row:
                for field in ("development", "minimum", "supported", "minimum_source"):
                    row[field] = pin[field]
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


def runtime_versions(text, target, mod_id, success_marker=None):
    """Read a single completed runtime log. Never substitute configured pins."""
    game, platform = target.rsplit("-", 1)

    def one(pattern):
        matches = re.findall(pattern, text, re.MULTILINE)
        if len(matches) != 1:
            raise ValueError("Expected one complete log with the selected mod and runtime")
        return matches[0]

    if platform == "fabric":
        actual, loader = one(r"Loading Minecraft (\S+) with Fabric Loader (\S+)")
        api = one(r"^\s*- fabric-api (\S+)\s*$")
        one(r"^\s*- " + re.escape(mod_id) + r" \S+\s*$")
        versions = {"Fabric Loader": loader, "Fabric API": api}
    elif platform == "neoforge":
        loader, actual = one(r"NeoForge mod loading, version ([^,\s]+), for MC (\S+)")
        one(r"^[^\n]* \(" + re.escape(mod_id) + r"\)\s*$")
        versions = {"NeoForge": loader}
    else:
        raise ValueError("Unknown loader")
    if actual != game:
        raise ValueError("Game version differs from the selected target")
    if re.search(r"required tests? failed|Encountered an unexpected exception", text):
        raise ValueError("Conflicting server outcomes")
    if success_marker is not None:
        if not success_marker.strip() or text.count(success_marker) != 1:
            raise ValueError("Expected a unique pack check completion marker")
        return versions, None
    tests = one(r"\[Server thread/INFO\].*?All ([1-9]\d*) required tests passed")
    return versions, int(tests)


def record_runtime(mod, target, revision, check, evidence, passed, loader=None, api=None, success_marker=None):
    project = projects().get(mod)
    if not project or not passed or not check.strip() or not re.fullmatch("[a-f0-9]{40}", revision):
        raise ValueError("Confirm a passed check on a committed standalone revision")
    folder = wb.HOME.parent / project["checkout"]
    if target not in ecosystem.declared_targets(folder):
        raise ValueError("Expected an active target for this mod")
    # Feature worktrees share the primary checkout's object database.
    commit = ecosystem.git(folder, "show", "-s", "--format=%H %ct", revision).split()
    if commit[0] != revision:
        raise ValueError("Expected a commit ID")
    ecosystem.git(folder, "cat-file", "-e", f"{revision}:versions/{target}/gradle.properties")
    path = Path(evidence).resolve(strict=True)
    stamp = path.stat().st_mtime
    raw = path.read_bytes()
    if stamp < int(commit[1]) or stamp != path.stat().st_mtime or stamp > datetime.now(timezone.utc).timestamp():
        raise ValueError("Expected a closed log created after the tested commit")
    versions, tests = runtime_versions(raw.decode("utf8", errors="replace"), target, project["modId"], success_marker)
    if ((loader is not None and loader != versions.get("Fabric Loader", versions.get("NeoForge")))
            or (api is not None and api != versions.get("Fabric API"))):
        raise ValueError("Supplied versions differ from the observed runtime")
    digest = hashlib.sha256(raw).hexdigest()
    tested_at = datetime.fromtimestamp(stamp, timezone.utc).isoformat()
    entry = dict(mod=mod, target=target, revision=revision, check=check.strip(), outcome="PASS",
                 success_marker=success_marker, tested_at=tested_at,
                 versions=versions, tests=tests, evidence=str(path), sha256=digest, recorded_at=wb.now())
    key = f"dependency-tested:{mod}:{digest}"
    with wb.database() as con:
        wb.append(con, "dependency-tested", tested_at, entry, key)
        saved = next(r for r in wb.rows(con, "dependency-tested") if r["id"] == key)
        if saved["revision"] != revision or saved["target"] != target:
            raise ValueError("This log already belongs to a different revision or target")
    return saved


def runtime_history(mod, target=None):
    if not wb.DB.is_file():
        return []
    with wb.database(readonly=True) as con:
        return [row for row in wb.rows(con, "dependency-tested")
                if row["mod"] == mod and row["outcome"] == "PASS" and
                (target is None or target == row["target"])]


def with_runtime(result):
    # Keep volatile runtime evidence out of the upstream cache, even on a refresh.
    latest = {}
    for row in runtime_history(result["mod"]):
        latest.setdefault(row["target"], row)
    for pin in result["items"]:
        if "development" not in pin:
            continue
        row = latest.get(pin["target"])
        pin["tested"] = None
        if row:
            pin["tested"] = dict(row, version=row["versions"][pin["dependency"]],
                                 current=row["revision"] == result["revision"])
    return result


def report(mod, revision=None):
    return with_runtime(cached(mod, revision))


def dependencies(mod=None, refresh=False):
    if mod is not None and mod not in projects():
        raise ValueError("Expected a registered standalone mod")
    names = [mod] if mod else projects()
    if not refresh:
        return [report(name) for name in names]
    results = [local(name) for name in names]
    urls = sorted({pin["source"] for result in results if result["status"] != "BLOCKED"
                   for pin in result["items"] if (pin["source"] or "").startswith(
                       (LOADER, API, NEO, MODRINTH, *MAVEN.values()))})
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
    return [with_runtime(result) for result in results]


def register(sub, extra):
    parser = sub.add_parser("dependencies", help="Compare Gradle pins with cached public releases")
    parser.add_argument("--mod")
    parser.add_argument("--refresh", action="store_true", help="Fetch public release metadata")
    extra["dependencies"] = dependencies
    record = sub.add_parser("dependency-tested", help="Record observed versions from a passed runtime log")
    for field in ("mod", "target", "revision", "check", "evidence"):
        record.add_argument("--" + field, required=True)
    record.add_argument("--passed", action="store_true", required=True,
                        help="Confirm this log belongs to the named successful check on the clean revision")
    record.add_argument("--loader", help="Optional assertion on the loaded Fabric Loader or NeoForge version")
    record.add_argument("--api", help="Optional assertion on the loaded Fabric API version")
    record.add_argument("--success-marker", help="Exact unique pack check success text instead of GameTest completion")
    extra["dependency-tested"] = record_runtime
    history = sub.add_parser("dependency-history", help="List successful runtime receipts, newest check first")
    history.add_argument("--mod", required=True)
    history.add_argument("--target")
    extra["dependency-history"] = runtime_history
