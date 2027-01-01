"""Read workspace policy here. Read build facts from the owning checkouts."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tomllib
from zipfile import ZipFile

WORKSPACE = Path(__file__).resolve().parents[1]


def integration_policy():
    return json.loads((WORKSPACE / "ecosystem.json").read_text(encoding="utf-8-sig"))


ITERATION_TARGET = integration_policy()["iterationTarget"]
ITERATION_GAME, ITERATION_LOADER = ITERATION_TARGET.rsplit("-", 1)


def scoped_targets(targets, scope):
    if scope != "Iterate":
        return targets
    if ITERATION_TARGET not in targets:
        raise ValueError(f"Missing iteration target {ITERATION_TARGET}")
    return [ITERATION_TARGET]


def supported_providers(policy, target):
    game, loader = target.rsplit("-", 1)
    if loader not in ("fabric", "neoforge"):
        raise ValueError("Unknown integration loader " + loader)
    return {name for name, versions in policy["providerTargets"].items()
            if game in versions.get(loader, ()) or game in versions.get("both", ())}


def expected_providers(policy, suite, target):
    available = supported_providers(policy, target)
    selected = {suite["renderer"]} if "renderer" in suite else set(suite["providers"])
    return {name for name in available & selected
            if suite.get("requiresProvider", {}).get(name, name) in available}


def validate_runtime_pin(policy, target, name, pin):
    if name not in supported_providers(policy, target):
        raise ValueError(f"No official {name} integration on {target}")
    if not isinstance(pin, str) or pin.rpartition(":")[0] not in policy["officialProviders"].get(name, ()):
        raise ValueError(f"Unrecognized distribution for {name}: {pin}")
    version = pin.rpartition(":")[2]
    if not version or version.endswith("+") or version.startswith(("latest.", "[", "(")):
        raise ValueError(f"Expected a fixed version for {name}: {pin}")


def validate_profile(manifest):
    policy = integration_policy()
    game = manifest["minecraft"]
    if game == "1.21.11":  # Pre-split archive.
        return
    target = game + "-" + manifest["loader"]
    available = supported_providers(policy, target)
    aliases = {"baubles-2": "baubles", "sophisticated-backpacks": "sophisticatedbackpacks",
               "refined-storage": "refinedstorage", "farmers-delight": "farmersdelight",
               "sophisticated-core": "sophisticatedbackpacks", "guideme": "ae2",
               "balm": "waystones", "shogi": "waystones"}
    excluded = {"lambdynamiclights", "lambdynlights", "farmers-delight-neoforged",
                "farmers-delight-refabricated", "trinkets-updated", "create-fabric"}
    for addon in manifest.get("modrinth", []) + manifest.get("bundledMods", []):
        if addon.get("disabledReason"):
            continue
        project = addon["project"]
        name = aliases.get(project, project)
        if project in excluded or (name in policy["providerTargets"] and name not in available):
            raise ValueError(f"Remove unsupported addon {project} from {target}. Keep the standalone mod.")
        if name in available:
            locations = policy["officialProviders"][name]
            projects = {c.split(":")[1] for c in locations if c.startswith("maven.modrinth:")}
            if not any(addon.get("url", "").startswith(f"https://cdn.modrinth.com/data/{key}/")
                       for key in projects):
                raise ValueError(f"Unverified distribution of {project} in the {target} profile")


def verify_package(path, mod_id, target, version):
    if mod_id != "brine":
        return validate_standalone_jar(path, mod_id, target)
    game, loader = target.split("-")
    with ZipFile(path) as jar:
        props = dict(line.split("=", 1) for line in jar.read("brine.properties").decode().splitlines() if "=" in line)
        if props != dict(minecraft=game, loader=loader, version=version):
            raise ValueError(f"Wrong brine build metadata for {target}")
        if loader == "fabric":
            meta = json.loads(jar.read("fabric.mod.json"))
            valid = (meta["id"] == mod_id and meta["version"] == version and meta["environment"] == "client"
                     and meta["depends"]["minecraft"] == game and "dev/brine/pack/BrineFabric.class" in jar.namelist())
        else:
            meta = tomllib.loads(jar.read("META-INF/neoforge.mods.toml").decode("utf-8-sig"))
            valid = ([(m["modId"], m["version"]) for m in meta["mods"]] == [(mod_id, version)]
                     and "dev/brine/pack/BrineNeoForge.class" in jar.namelist()
                     and any(d["modId"] == "minecraft" and d["versionRange"] == f"[{game}]" and d["side"] == "CLIENT"
                             for d in meta["dependencies"][mod_id]))
        if not valid:
            raise ValueError(f"Wrong brine client manifest or entry point for {target}")


def validate_standalone_jar(path, mod_id, target):
    """Check packaged visibility and optionality independently of the provider GameTests."""
    policy = integration_policy()
    available = supported_providers(policy, target)
    optional = set(policy["providerTargets"]) | {"sophisticatedcore", "balm", "guideme", "shogi"}
    optional.update(p["modId"] for p in policy["projects"] if p["kind"] == "mod")
    with ZipFile(path) as jar:
        if target.endswith("-fabric"):
            meta = json.loads(jar.read("fabric.mod.json"))
            required = set(meta.get("depends", {}))
            declared = required | set(meta.get("recommends", {})) | set(meta.get("suggests", {}))
        else:
            meta = tomllib.loads(jar.read("META-INF/neoforge.mods.toml").decode("utf-8-sig"))
            deps = meta.get("dependencies", {}).get(mod_id, [])
            required = {d["modId"] for d in deps if d.get("type", "required") == "required"}
            declared = {d["modId"] for d in deps if d.get("type") in (None, "required", "optional")}
        invalid = (required & optional) | (declared & (set(policy["providerTargets"]) - available))
        invalid |= declared & {"lambdynlights", "lambdynamiclights"}
        if invalid:
            raise ValueError(f"{mod_id} on {target} declares unavailable or required integrations {sorted(invalid)}")
        if mod_id != "frenchies":
            return
        for name in ("curios", "trinkets", "baubles"):
            if name not in available and any(p.endswith(".json") and
                                             p.startswith((f"data/{name}/", f"data/frenchies/{name}/"))
                                             for p in jar.namelist()):
                raise ValueError(f"Unexpected {name} slots on {target}")
        for provider, recipes in {"create": ["exercise_wheel"], "farmersdelight": [
                "chicken_training_treat", "hearty_dog_stew", "homemade_dog_biscuit"]}.items():
            for recipe in recipes:
                resource = f"data/frenchies/recipe/{recipe}.json"
                if resource not in jar.namelist():
                    if provider in available:
                        raise ValueError(f"Missing {recipe} on {target}")
                    continue
                conditions = json.loads(jar.read(resource)).get("neoforge:conditions", [])
                if provider not in available or not any(c.get("type") == "neoforge:mod_loaded"
                                                        and c.get("modid") == provider for c in conditions):
                    raise ValueError(f"Unexpected or unconditional recipe {recipe} on {target}")


def registry(path):
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if data["schemaVersion"] != 1:
        raise ValueError("Unsupported ecosystem schema")
    projects = data["projects"]
    for field in ("key", "modId", "checkout"):
        values = [p[field] for p in projects if field in p]
        if any(not v for v in values) or len(set(values)) != len(values):
            raise ValueError(f"Duplicate or empty {field}")
    by_key = {p["key"]: p for p in projects}
    for p in projects:
        folder = Path(p["checkout"])
        if folder.anchor or ".." in folder.parts or not re.fullmatch("[a-z0-9-]+", p["key"]):
            raise ValueError(f"Invalid project {p['key']}")
        if p["kind"] == "mod" and not (p.get("modId") and p.get("toolkitProperties")):
            raise ValueError(f"Incomplete standalone mod {p['key']}")
        if p["profiles"] and not p.get("modId"):
            raise ValueError(f"Missing profile mod ID for {p['key']}")
    seen = set()
    for c in data["contracts"]:
        if c["id"] in seen or not c["projects"] or len(set(c["projects"])) != len(c["projects"]):
            raise ValueError(f"Duplicate or incomplete contract {c['id']}")
        seen.add(c["id"])
        if set(c["projects"]) - by_key.keys():
            raise ValueError(f"Unknown participant in {c['id']}")
    return by_key, data["contracts"]


def properties(path):
    return dict(line.strip().split("=", 1) for line in path.read_text(encoding="utf-8-sig").splitlines()
                if "=" in line and not line.lstrip().startswith("#"))


def pack_client(directory):
    return (directory / "pack-client/shared.gradle").is_file()


def mod_metadata(directory):
    if not pack_client(directory):
        return properties(directory / "gradle.properties")
    root = directory / "pack-client"
    manifest = json.loads((root / "src/fabric/resources/fabric.mod.json").read_text(encoding="utf-8"))
    return {"mod_id": manifest["id"], "mod_version": (root / "version.txt").read_text().strip()}


def build_path(directory, target):
    if pack_client(directory):
        return directory / "pack-client/build" / target
    return directory / "versions" / target / "build"


def package_path(directory, target, name):
    build = build_path(directory, target)
    return (build.parent if pack_client(directory) else build) / "libs" / name


def declared_targets(directory):
    if pack_client(directory):
        # Read the real loader pins. The shared workspace contract supplies the expected matrix.
        pins = (directory / "pack-client/shared.gradle").read_text(encoding="utf-8")
        rows = re.findall(r"(?m)^\s*'([0-9.]+)'\s*:\s*\[([^\]\n]+)\]", pins)
        return sorted(f"{game}-{loader}" for game, row in rows
                      for loader, key in (("fabric", "fabric"), ("neoforge", "neo"))
                      if re.search(rf"\b{key}\s*:\s*'[^']+'", row))

    return sorted(f.parent.name for f in directory.glob("versions/*/gradle.properties"))


def parity_issues(directory, targets, games):
    """Check the family support contract even when checking only one local target."""
    issues = []
    expected = {f"{game}-{loader}" for game in games for loader in ("fabric", "neoforge")}
    actual = set(targets)
    lines = {}
    for game in games:
        match = re.fullmatch(r"(\d+\.\d+)(?:\.\d+)?", game)
        if match and match[1] in lines:
            issues.append(f"multiple stable patches for {match[1]}: {lines[match[1]]}, {game}")
        if match:
            lines[match[1]] = game
    for target in sorted(expected - actual):
        issues.append(f"missing {target}")
    for target in sorted(actual - expected):
        issues.append(f"missing Field Day target for {target}")
    if pack_client(directory):
        if len(actual) != len(targets):
            issues.append("duplicate pack-client pins")
        for name in ("scripts/Build-PackClient.ps1", "pack-client/src/neoforge/resources/META-INF/neoforge.mods.toml",
                     "pack-client/src/fabric/resources/fabric.mod.json", "pack-client/version.txt"):
            if not (directory / name).is_file():
                issues.append(f"missing {name}")
        return issues
    for target in targets:
        props = properties(directory / "versions" / target / "gradle.properties")
        if props.get("minecraft_version") != target.rsplit("-", 1)[0]:
            issues.append(f"wrong minecraft_version in {target}")
        for field in ("shared_target", "shared_target_version", "loader_target_version"):
            if field in props and (directory / "retired-targets" / props[field].split("-")[0] / "retirement.json").is_file():
                issues.append(f"{target} still references retired {field}={props[field]}")
    for name in ("mod-ci", "mod-publishing"):
        manifest = directory / ".github" / f"{name}.json"
        if not manifest.exists():
            continue  # Block & Brush discovers its CI jobs from the target directories.
        data = json.loads(manifest.read_text(encoding="utf-8-sig"))
        ids = [t["id"] for t in data["targets"]] if name == "mod-ci" else list(data["dependencies"])
        if len(ids) != len(set(ids)):
            issues.append(f"{name} contains duplicate targets")
        for target in sorted(set(ids) ^ actual):
            issues.append(f"{name} disagrees with Gradle about {target}")
    return issues


def supported_games():
    source = json.loads((WORKSPACE / "ecosystem.json").read_text(encoding="utf-8-sig"))["testWorld"]
    return json.loads((WORKSPACE / source).read_text(encoding="utf-8-sig"))["targets"].keys()


def describe(projects, contracts, root):
    for key, p in projects.items():
        folder = root / p["checkout"]
        p["contracts"] = [c for c in contracts if key in c["projects"]]
        p["targets"] = declared_targets(folder)
        p["modules"] = []
        if "toolkitProperties" in p:
            pin = folder / p["toolkitProperties"]
            if pin.is_file():
                props = properties(pin)
                p.update(modules=props["modules"].split(","), revision=props["revision"],
                         namespace=props["namespace"])


def impact(projects, contracts, mod, module):
    if module:
        direct = [k for k, p in projects.items() if module in p["modules"]]
        if not direct:
            raise ValueError(f"No consumers for {module}. Check the module name and local pins.")
        direct.insert(0, "minecraft-toolkit")
    elif mod in projects:
        direct = [mod]
        if mod in ("minecraft-toolkit", "minecraft-workspace"):
            direct += [k for k, p in projects.items() if k != mod and (mod == "minecraft-workspace" or p["modules"])]
    else:
        raise ValueError("Supply a registered project or toolkit module")
    touched = [c for c in contracts if set(c["projects"]).intersection(direct)]
    return dict(direct=direct, partners=sorted({k for c in touched for k in c["projects"]} - set(direct)),
                scenarios=sorted({c["scenario"] for c in touched}), contracts=[c["id"] for c in touched],
                profiles=[projects[k]["modId"] for k in direct if projects[k]["profiles"]],
                targets={k: projects[k]["targets"] for k in direct if projects[k]["targets"]})


def git(folder, *args):
    return subprocess.check_output(["git", "-C", str(folder), *args], text=True,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).strip()


def snapshot(root, projects, keys):
    state = {}
    for k in keys:
        directory = root / projects[k]["checkout"]
        state[k] = git(directory, "rev-parse", "HEAD")
        if git(directory, "status", "--porcelain"):
            state[k] += "+dirty"
    return state


def check_layout(root, p, target):
    directory = root / p["checkout"]
    problems = []
    if not (directory / ".git").exists():
        return ["missing checkout"]
    if git(directory, "branch", "--show-current") != p["branch"]:
        problems.append("unexpected branch")
    if p["kind"] in ("mod", "library"):
        for name in ("ARCHITECTURE.md", "INTEGRATIONS.md", "AGENTS.md", "docs/testing.md"):
            if not (directory / name).is_file():
                problems.append(f"missing {name}")
    if p["kind"] == "client":
        problems.extend(parity_issues(directory, p["targets"], supported_games()))
        if not problems and mod_metadata(directory)["mod_id"] != p["modId"]:
            problems.append("wrong client mod ID")
    if p["kind"] == "mod":
        if properties(directory / "gradle.properties").get("mod_id") != p["modId"]:
            problems.append("wrong mod ID")
        if not p["modules"]:
            problems.append("missing toolkit pin")
        problems.extend(parity_issues(directory, p["targets"], supported_games()))
        if target not in p["targets"]:
            problems.append("missing target")
    return problems


def installed(folder, projects, root, loader, target="26.1.2"):
    from playtest.sync_jar import digest, mod_ids
    if target != "26.1.2" and (target, loader) not in {("26.3", "fabric"), ("1.21.1", "neoforge")}:
        raise ValueError(f"No managed profile for {target} {loader}")
    profile = folder / (target + " " + ("Fabric" if loader == "fabric" else "NeoForge"))
    index = {jar: mod_ids(jar, loader) for jar in (profile / "mods").glob("*.jar")}
    for p in projects.values():
        if not p["profiles"] or (target == "26.3" and p["kind"] not in {"mod", "client"}):
            continue
        mod = p["modId"]
        hits = [j for j, ids in index.items() if mod in ids]
        status = "FAIL"
        if len(hits) == 1:
            build_dir = ("pack-client/build/libs" if p["kind"] == "client"
                         else f"versions/{target}-{loader}/build/libs")
            source = root / p["checkout"] / build_dir / hits[0].name
            receipt = profile / ".playtest-builds" / (mod + ".sha512")
            if source.is_file() and receipt.is_file():
                status = "PASS" if digest(hits[0]) == digest(source) == receipt.read_text().strip() else "STALE"
            else:
                status = "UNTESTED"
        yield dict(check="installed/" + mod, status=status, files=[j.name for j in hits])


def evidence_status(record, revisions, definition):
    if not record:
        return "UNTESTED"
    if (record["revisions"] != revisions or record["definition"] != definition
            or any(v.endswith("+dirty") for v in revisions.values())):
        return "STALE"
    return record["status"]


def parity_tasks(targets, client=False):
    if client:
        return ["node --experimental-strip-types --test scripts/*.test.mjs packages/geometry/*.test.mjs"] + [
            f"scripts/Build-PackClient.ps1 -Target {game} -Loader {loader}"
            for game, loader in (t.rsplit("-", 1) for t in targets)]
    return [f":{target}:{task}" for target in targets for task in ("test", "assemble", "compilePlaytestJava")]


def scenario_inputs(contracts, name):
    selected = [c for c in contracts if c["scenario"] == name]
    keys = sorted({k for c in selected for k in c["projects"]}) or [name.removeprefix("build-")]
    return keys, hashlib.sha256(json.dumps(selected, sort_keys=True).encode()).hexdigest()


def checks(args, projects, contracts):
    target = args.target + "-" + args.loader
    for p in projects.values():
        issues = check_layout(args.root, p, target)
        yield dict(check="layout/" + p["key"], status="FAIL" if issues else "PASS", issues=issues)
    if any(not (args.root / p["checkout"] / ".git").exists() for p in projects.values()):
        return
    state = snapshot(args.root, projects, projects.keys())
    groups = {c["scenario"] for c in contracts if c["type"] != "pack"} | {"build-" + p["key"] for p in projects.values() if p["kind"] == "mod"}
    for name in sorted(groups):
        if args.scenario and args.scenario != name:
            continue
        keys, definition = scenario_inputs(contracts, name)
        revisions = {k: state[k] for k in keys}
        file = WORKSPACE / ".tmp/ecosystem" / target / (name + ".json")
        if args.action == "snapshot":
            if any(v.endswith("+dirty") for v in revisions.values()):
                raise ValueError("Commit the participating worktrees before recording evidence")
            yield dict(check=name, definition=definition, revisions=revisions)
            return
        record = json.loads(file.read_text()) if file.is_file() else None
        if args.action == "record":
            before = json.loads(args.before.read_text(encoding="utf-8-sig"))
            if (before["check"], before["revisions"], before["definition"]) != (name, revisions, definition):
                raise ValueError("Inputs changed during verification")
            record = dict(**before, status=args.status, completed=datetime.now(timezone.utc).isoformat())
            file.parent.mkdir(parents=True, exist_ok=True)
            temp = file.with_suffix(f".{os.getpid()}.tmp")
            temp.write_text(json.dumps(record))
            temp.replace(file)
            try:
                from workbench import record_check
                record_check(target, record)
            except Exception as exc:
                print(f"Workbench history unavailable. Receipt saved at {file}: {exc}", file=sys.stderr)
        yield dict(check=name, status=evidence_status(record, revisions, definition),
                   completed=record and record["completed"])
    if args.scenario and args.scenario not in groups:
        raise ValueError("Unknown check " + args.scenario)
    if args.profiles:
        yield from installed(args.profiles, projects, args.root, args.loader, args.target)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["matrix", "targets", "relationships", "impact", "health", "snapshot", "record", "profile"])
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--verify-jars", action="store_true")
    parser.add_argument("--root", type=Path, default=WORKSPACE.parent)
    parser.add_argument("--checkout", type=Path)
    parser.add_argument("--scope", choices=["Iterate", "Full"])
    parser.add_argument("--mod")
    parser.add_argument("--module")
    parser.add_argument("--target", default=ITERATION_GAME)
    parser.add_argument("--loader", choices=["fabric", "neoforge"], default=ITERATION_LOADER)
    parser.add_argument("--scenario")
    parser.add_argument("--before", type=Path)
    parser.add_argument("--status", choices=["PASS", "FAIL"])
    parser.add_argument("--profiles", type=Path)
    args = parser.parse_args()
    if args.action == "profile":
        if not args.manifest:
            parser.error("Specify the profile manifest")
        validate_profile(json.loads(args.manifest.read_text(encoding="utf-8-sig")))
        return
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]+){1,2}", args.target):
        parser.error("Invalid Minecraft target")
    projects, contracts = registry(WORKSPACE / "ecosystem.json")
    if args.action == "targets":
        if not args.checkout:
            parser.error("Specify a checkout")
        print(json.dumps(declared_targets(args.checkout)))
        return
    if args.action == "matrix":
        if not args.checkout:
            parser.error("Specify a standalone mod checkout")
        client = pack_client(args.checkout)
        metadata = mod_metadata(args.checkout)
        mod_id = metadata.get("mod_id")
        if not any(p["kind"] == ("client" if client else "mod") and p["modId"] == mod_id for p in projects.values()):
            parser.error("Expected a standalone mod checkout")
        targets = declared_targets(args.checkout)
        issues = parity_issues(args.checkout, targets, supported_games())
        if issues:
            parser.error(", ".join(issues))
        targets = scoped_targets(targets, args.scope)
        if args.verify_jars:
            version = metadata["mod_version"]
            for target in targets:
                path = package_path(args.checkout, target, f"{mod_id}-{target}-{version}.jar")
                verify_package(path, mod_id, target, version)
            return
        plan = dict(targets=targets, tasks=parity_tasks(targets, client))
        if client:
            plan["adapter"] = "pack-client"
        print(json.dumps(plan if args.scope else targets))
        return
    describe(projects, contracts, args.root)
    if args.action in ("snapshot", "record") and not args.scenario:
        parser.error("Specify a scenario")
    if args.action == "relationships":
        result = projects[args.mod] if args.mod else list(projects.values())
    elif args.action == "impact":
        result = impact(projects, contracts, args.mod, args.module)
    else:
        result = list(checks(args, projects, contracts))
        if args.action in ("snapshot", "record"):
            if result[-1]["check"] != args.scenario:
                raise ValueError("Missing registered checkout")
            result = result[-1]
    print(json.dumps(result))


if __name__ == "__main__":
    main()
