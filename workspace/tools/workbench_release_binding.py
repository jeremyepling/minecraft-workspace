"""Canonical public production tag record. Shared by Workbench and the pinned publisher."""
import hashlib
import json
import re
import subprocess


GATES = {"dependencies", "artifacts", "watch", "marketing", "marketingPlan", "builds",
         "gameplay", "alerts", "compatibility", "editorial"}
RUNNERS = ("Invoke-MinecraftCheck.ps1", "Invoke-MinecraftParity.ps1", "Invoke-WorkbenchProviders.ps1",
           "Invoke-SharedWheels.ps1", "tools/WorkbenchMemory.ps1", "tools/workbench_java.py",
           "tools/workbench_integrations.py", "tools/workbench_private_checkouts.py",
           "tools/workbench_storage.py", "tools/workbench_release.py", "tools/workbench_release_binding.py")


def canonical(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def digest(data):
    return hashlib.sha256(canonical(data)).hexdigest()


def config(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def production_pin(source):
    workflow = (source / ".github/workflows/production.yml").read_text(encoding="utf-8-sig")
    pins = re.findall(r"(?m)^[ \t]*uses:[ \t]*jeremyepling/minecraft-workspace/"
                      r"\.github/workflows/production\.yml@([0-9a-f]{40})[ \t]*(?:#.*)?$", workflow)
    if len(pins) != 1:
        raise ValueError("Pin one shared production workflow by full revision")
    return pins[0]


def record(workspace, source, repository, revision, version, jars, *, workflow=None):
    """Whitelist public fields and reconstruct them independently on the hosted runner."""
    registry = config(workspace / "ecosystem.json")
    project, = (p for p in registry["projects"] if p["kind"] == "mod" and p["repository"] == repository)
    mod_id = project["modId"]
    if not re.fullmatch("[0-9a-f]{40}", revision) or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise ValueError("Expected a release revision and stable version")
    pin = production_pin(source)
    if workflow is not None and pin != workflow:
        raise ValueError("Production caller and checked-out workflow revisions differ")
    ci = config(source / ".github/mod-ci.json")
    publishing = config(source / ".github/mod-publishing.json")
    targets = [t["id"] for t in ci["targets"]]
    if (ci["mod_id"] != mod_id or publishing["modId"] != mod_id or not targets
            or len(targets) != len(set(targets)) or set(targets) != set(jars)):
        raise ValueError("Reviewed packages must match the complete production target matrix")
    files = {}
    for entry in ci["targets"]:
        target = entry["id"]
        jar = jars[target]
        if (target != entry["minecraft"] + "-" + entry["loader"]
                or not re.fullmatch(r"\d+\.\d+(?:\.\d+)?-(?:fabric|neoforge)", target)
                or jar["name"] != f"{mod_id}-{target}-{version}.jar"
                or not re.fullmatch("[0-9a-f]{128}", jar["sha512"])):
            raise ValueError("Invalid production JAR identity or SHA-512")
        files[target] = dict(name=jar["name"], sha512=jar["sha512"])
    inputs = {name: hashlib.sha256((workspace / name).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
              for name in RUNNERS}
    policy = {k: registry[k] for k in ("officialProviders", "providerTargets", "integrations", "contracts")}
    checks = GATES | ({"packagedServers"} if project.get("packagedServer") else set())
    return dict(schema=1, repository=repository, revision=revision, version=version,
                workflow=pin, providerPolicy=digest(policy), runners=digest(inputs),
                configuration=digest([ci, publishing]), jars=files, status="READY",
                gates={name: "PASS" for name in checks}, blocked=[], pending=[])


def verify_tag(source, expected):
    """Require a direct annotated tag with exactly the public record. Return the tag object ID."""
    tag = "v" + expected["version"]
    git = ["git", "-C", str(source), "--no-replace-objects"]
    oid = subprocess.check_output([*git, "rev-parse", "--verify", "refs/tags/" + tag]).decode().strip()
    if subprocess.check_output([*git, "cat-file", "-t", oid]).strip() != b"tag":
        raise ValueError("A protected annotated Workbench release tag is required")
    raw = subprocess.check_output([*git, "cat-file", "tag", oid])
    header, _, body = raw.partition(b"\n\n")
    prefix = f"object {expected['revision']}\ntype commit\ntag {tag}\n".encode("ascii")
    if not header.startswith(prefix) or body != canonical(expected) + b"\n":
        raise ValueError("Tag, readiness decision, runner inputs or reviewed JARs differ from the release plan")
    return oid
