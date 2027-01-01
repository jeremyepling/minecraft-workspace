"""Inspect standalone Field Day inputs without starting Java, extracting saves or writing history."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import subprocess
import zipfile

import ecosystem
from playtest import field_day
from playtest.sync_jar import digest, mod_ids
import workbench as wb
import workbench_queue as queue

ERRORS = (OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile, RuntimeError)
FAST = "26.3-fabric"


def read_archive(path):
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        manifests = [n for n in names if n.endswith("/world-recipe.json")]
        if len(manifests) != 1 or len(names) != len(set(names)):
            raise ValueError("Expected a single world recipe and unique archive entries")
        recipe = json.loads(archive.read(manifests[0]))
        if not isinstance(recipe, dict) or not isinstance(recipe.get("name"), str):
            raise ValueError("Invalid world recipe")
        root = recipe["name"] + "/"
        if any(not n.startswith(root) or "\\" in n or ":" in n
               or any(part in ("", ".", "..") for part in n.split("/")) for n in names):
            raise ValueError("Unsafe world archive paths")
        if root + "level.dat" not in names or manifests[0] != root + "world-recipe.json":
            raise ValueError("Expected a closed world with level.dat beside its recipe")
        return recipe


def differences(recipe, target, mod_id, jar=None, loader_version=None, api=None):
    game, loader = target.rsplit("-", 1)
    spec = recipe.get("practice", {})
    if not isinstance(spec, dict):
        yield "Invalid practice specification"
        return
    expected = field_day.resolve(game, loader, {mod_id}, exercise=spec.get("exercise"))
    actual = set(recipe.get("mods", []))
    policy = ecosystem.integration_policy()
    unavailable = actual & (set(policy["providerTargets"]) - ecosystem.supported_providers(policy, target))
    if unavailable:
        yield "Unavailable providers on this target: " + ", ".join(sorted(unavailable))
    required = {mod_id, "fabric-api"} if loader == "fabric" else {mod_id}
    if actual != required:
        yield "Expected only " + ", ".join(sorted(required))
    for key in ("schemaVersion", "id", "minecraft", "loader", "format", "java", "seed", "spawn",
                "stations", "providers", "create", "kits", "practice", "name"):
        if recipe.get(key) != expected[key]:
            yield f"Recipe differs in {key}"
    checks = recipe.get("checks", {})
    if mod_id == "frenchies":
        if not checks or recipe.get("functions") != ["fieldday:build", "fieldday:tour"]:
            yield "Missing Frenchies tour or station checks"
    elif (not isinstance(checks, dict) or not checks.get(mod_id) or recipe.get("name") != expected["name"]
          or recipe.get("functions") != ["practice:kits"]):
        yield "Missing practice area or station checks"
    loader_version = loader_version or expected["loaderVersion"]
    if recipe.get("loaderVersion") != loader_version:
        yield f"Expected {loader} {loader_version}, found {recipe.get('loaderVersion')}"
    hashes = recipe.get("jarSha512")
    if (not isinstance(hashes, dict) or len(hashes) != len(required)
            or sorted(hashes) != sorted(recipe.get("installedJars", []))
            or any(not isinstance(v, str) or not re.fullmatch("[0-9a-f]{128}", v) for v in hashes.values())):
        yield "Missing or incomplete JAR hashes"
        return
    if jar and hashes.get(jar["name"]) != jar["sha512"]:
        yield "Baseline mod JAR differs from the pinned build"
    if api and hashes.get(api["name"]) != api["sha512"]:
        yield "Fabric API JAR differs from the configured server"


def template(mod_id, jar, source):
    """Resolve the same private 26.3 runtime as the persistence and benchmark runners."""
    runtime = wb.HOME / "manual-playtests/frenchies-field-day/fabric"
    if not runtime.is_dir():
        return None, None, None
    import workbench_persistence as persistence
    name = field_day.inventory(runtime, "fabric")["fabric-api"]
    api = dict(name=name, sha512=digest(runtime / "mods" / name))
    loaded = persistence.expected_runtime(runtime, mod_id, jar, name)
    cached = None
    if jar:
        checkout = Path(source["spec"]["checkout"]) if mod_id == "frenchies" else None
        if not checkout or (checkout / "scripts/field_day/stations.json").is_file():
            cached = persistence.cache_path(runtime, mod_id, loaded,
                                            {name: api["sha512"], jar["name"]: jar["sha512"]}, checkout)
    return loaded["fabricloader"], api, cached


def inspect(spec, source=None):
    mod, mod_id, target = spec["mod"], spec["modId"], spec["target"]
    manual = queue.baseline(dict(target=target, modId=mod_id))
    row = dict(mod=mod, target=target, archive=str(manual), status="MISSING", issues=[],
               next=f"Build a separate {target} Practice Worlds archive for --mods {mod_id}. Preserve existing saves.")
    jar = None
    try:
        if source:
            row.update(source=source["id"], revision=source["spec"]["revision"])
            if source["state"] == "PASS":
                jar = source["artifacts"][target]
                file = queue.artifact_path(jar["sha512"])
                if digest(file) != jar["sha512"] or mod_ids(file, target.rsplit("-", 1)[1]) != {mod_id}:
                    raise ValueError("Pinned JAR identity or digest mismatch")
                row["jarSha512"] = jar["sha512"]
                if target == FAST and mod_id != "frenchies" and not source["spec"].get("dirty"):
                    row["next"] = "./Invoke-WorkbenchPersistence.ps1 -SourceId " + source["id"]
        loader, api, cached = template(mod_id, jar, source) if target == FAST else (None, None, None)
        if target == "1.21.1-neoforge" and jar and wb.DB.is_file():
            with wb.database(True) as con:
                enrolled = next((r for r in wb.rows(con, "practice") if r["mod"] == mod), {})
            if enrolled.get("cacheKey") and enrolled.get("source") == source.get("id"):
                import practice_build
                adapter = Path(source["spec"]["checkout"]) if mod_id == "frenchies" else None
                if practice_build.generator(mod_id, adapter) == enrolled["generator"]:
                    cached = queue.baseline(dict(spec, cacheKey=enrolled["cacheKey"]))
                    loader = enrolled["loader"]
        selected = manual
        if cached and cached.is_file():
            selected = cached
            row.update(archive=str(selected), cacheKey=selected.parent.name)
        if not selected.is_file():
            row["issues"].append("No matching standalone baseline")
            return row
        row["archiveSha512"] = digest(selected)
        if selected == cached and row["archiveSha512"] != (selected.parent / "sha512").read_text():
            raise ValueError("Cached Field Day baseline was modified")
        recipe = read_archive(selected)
        row["loaderVersion"] = recipe.get("loaderVersion")
        row["providers"] = recipe.get("providers", [])
        row["issues"] = list(differences(recipe, target, mod_id, jar, loader, api))
        if mod_id == "frenchies":
            primary = ecosystem.registry(wb.HOME / "ecosystem.json")[0][mod]["checkout"]
            checkout = Path(source["spec"]["checkout"]) if source else wb.HOME.parent / primary
            stations = json.loads((checkout / "scripts/field_day/stations.json").read_bytes())
            if stations["checks"] != recipe.get("checks"):
                row["issues"].append("Frenchies station assertions changed")
        if row["issues"]:
            row["status"] = "STALE"
        elif jar:
            row.update(status="READY", next=None)
        else:
            row.update(status="UNVERIFIED", next="Supply a passing parity queue ID with --source.")
    except ERRORS as error:
        row.update(status="INVALID", issues=[str(error)], next="Inspect the damaged or unavailable input before retrying.")
    return row


def report(mod=None, target=None, source=None):
    projects, _ = wb.catalog()
    jobs = []
    if wb.DB.is_file():
        with wb.database(readonly=True) as con:
            jobs = [queue.build_source(con, source)] if source else list(wb.queue_rows(con))
    if source:
        if not jobs or jobs[0]["state"] != "PASS" or jobs[0]["kind"] != "parity" or jobs[0]["spec"]["dirty"]:
            raise ValueError("Supply a clean passing standalone parity job")
        mod = mod or jobs[0]["mod"]
        if mod != jobs[0]["mod"]:
            raise ValueError("Source belongs to a different mod")
    items = []
    for key, project in projects.items():
        if project["kind"] != "mod" or mod and mod != key:
            continue
        if not source:
            try:
                head = ecosystem.snapshot(wb.HOME.parent, projects, [key])[key]
            except (OSError, subprocess.SubprocessError):
                head = None
        for name in project["targets"]:
            if target and name != target:
                continue
            if source and name not in jobs[0]["spec"]["targets"]:
                continue
            latest = next((job for job in jobs if job["kind"] == "parity" and job["mod"] == key
                           and name in job["spec"]["targets"] and not job["spec"]["dirty"]
                           and (source or job["spec"]["revision"] == head) and job["state"] != "CANCELLED"), None)
            spec = dict(mod=key, modId=project["modId"], target=name)
            items.append(inspect(spec, latest if latest and latest["state"] == "PASS" else None))
    if not items:
        raise ValueError("Select a registered standalone mod and an applicable target")
    counts = Counter(row["status"] for row in items)
    return dict(ready=counts["READY"] == len(items), counts=dict(counts), items=items)


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--mod")
    cli.add_argument("--target")
    cli.add_argument("--source", help="Clean passing parity queue ID")
    cli.add_argument("--strict", action="store_true", help="Fail if a selected fixture is unavailable or stale")
    args = cli.parse_args(argv)
    try:
        data = report(args.mod, args.target, args.source)
    except ERRORS as exc:
        cli.error(str(exc))
    print(json.dumps(data, indent=2))
    if args.strict and not data["ready"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
