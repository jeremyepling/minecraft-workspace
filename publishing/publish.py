"""Validate the same-run CI artifacts and publish the approved release plan."""

import hashlib
import json
import os
import re
import runpy
import subprocess
import sys
import uuid
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

MODRINTH = "https://api.modrinth.com/v2"
CURSEFORGE = "https://minecraft.curseforge.com/api"
USER_AGENT = "jeremyepling/minecraft-workspace (https://github.com/jeremyepling/minecraft-workspace)"
MODRINTH_ID = r"[0-9A-Za-z]{8}"
TOKEN = r"[A-Za-z0-9][A-Za-z0-9_.+-]*"
MODRINTH_TYPES = {"required", "optional", "embedded", "incompatible"}
CURSEFORGE_TYPES = {"requiredDependency", "optionalDependency", "embeddedLibrary", "incompatible", "tool"}


class ReleaseError(Exception):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, url):
        return None


def require(condition, message):
    if not condition:
        raise ReleaseError(message)


def matches(pattern, value):
    return isinstance(value, str) and re.fullmatch(pattern, value) is not None


def request_json(url, *, token=None, token_header="Authorization", body=None, content_type=None, missing=False):
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json", "Cache-Control": "no-cache"}
    if token:
        headers[token_header] = token
    if content_type:
        headers["Content-Type"] = content_type
    request = Request(url, data=body, headers=headers)
    endpoint = re.sub(r"/version/[0-9A-Za-z]{8}$", "/version/{id}", url)
    try:
        with build_opener(NoRedirect()).open(request, timeout=120) as response:
            return json.load(response)
    except HTTPError as error:
        if error.code == 404 and missing:
            return None
        raise ReleaseError(f"{request.get_method()} {endpoint} returned HTTP {error.code}") from None
    except URLError:
        raise ReleaseError(f"{request.get_method()} {endpoint} could not reach the registry") from None


def upload(url, field, metadata, jar, *, token, token_header="Authorization", file_field="file"):
    boundary = uuid.uuid4().hex
    payload = (
        f'--{boundary}\r\nContent-Disposition: form-data; name="{field}"\r\n'
        "Content-Type: application/json\r\n\r\n"
        f"{json.dumps(metadata)}\r\n"
        f'--{boundary}\r\nContent-Disposition: form-data; name="{file_field}"; filename="{jar.name}"\r\n'
        "Content-Type: application/java-archive\r\n\r\n"
    ).encode()
    payload += jar.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
    return request_json(
        url, token=token, token_header=token_header, body=payload,
        content_type=f"multipart/form-data; boundary={boundary}",
    )


def source_path(source, path, *, missing=False):
    require(isinstance(path, str) and path, "Expected a repository-relative file path")
    full_path = (source / path).resolve()
    require(full_path.is_relative_to(source.resolve()), f"Repository file {path} resolves outside the checkout")
    require(missing or full_path.is_file(), f"Missing repository file {path}")
    return full_path


def git(source, *arguments):
    return subprocess.check_output(["git", "-C", str(source), *arguments], text=True).strip()


def changelog_section(path, version, staging):
    if not path.is_file():
        return None
    headings = {version, f"v{version}"}
    if staging:
        headings.add("Unreleased")
    sections = {}
    current = None
    in_fence = False
    for line in path.read_text(encoding="utf-8").splitlines():
        if re.match(r"^\s*(?:`{3,}|~{3,})", line):
            in_fence = not in_fence
        match = re.match(r"^##\s+(?:\[([^\]]+)\]|([^\s]+))(?:\s|$)", line)
        if match and not in_fence:
            current = match[1] or match[2]
            if current in headings:
                require(current not in sections, f"Duplicate changelog heading for {current}")
                sections[current] = []
        elif current in sections:
            sections[current].append(line)
    for heading in (version, f"v{version}", "Unreleased"):
        if heading in sections:
            notes = "\n".join(sections[heading]).strip()
            require(len(notes) <= 65_536, f"Changelog section {heading} is too long")
            if notes:
                return notes
    return None


def generated_changelog(source, version):
    tags = git(source, "tag", "--merged", "HEAD", "--sort=-version:refname", "--list", "v*").splitlines()
    previous = next((tag for tag in tags if tag != f"v{version}" and matches(r"v[0-9]+\.[0-9]+\.[0-9]+", tag)), None)
    revision_range = f"{previous}..HEAD" if previous else "HEAD"
    commits = git(source, "log", "--format=- %s (%h)", revision_range, "--")
    notes = (
        (f"Changes since {previous}." if previous else "Changes in the initial release.")
        + "\n\n"
        + (commits or "No new commits in this release range.")
    )
    require(len(notes) <= 65_536, "Generated changelog is too long. Add a curated version section.")
    return notes


def validate_dependencies(target, dependencies):
    require(isinstance(dependencies, dict), f"Missing dependency declarations for {target}")
    modrinth = dependencies.get("modrinth")
    curseforge = dependencies.get("curseforge")
    require(isinstance(modrinth, list) and isinstance(curseforge, list), f"Declare both dependency arrays for {target}")
    for dep in modrinth:
        require(
            isinstance(dep, dict) and matches(MODRINTH_ID, dep.get("project_id"))
            and dep.get("dependency_type") in MODRINTH_TYPES
            and set(dep) <= {"project_id", "version_id", "dependency_type"}
            and (not dep.get("version_id") or matches(MODRINTH_ID, dep["version_id"])),
            f"Invalid Modrinth dependency for {target}",
        )
    for dep in curseforge:
        require(
            isinstance(dep, dict) and matches(r"[a-z0-9]+(?:-[a-z0-9]+)*", dep.get("slug"))
            and dep.get("type") in CURSEFORGE_TYPES
            and set(dep) <= {"slug", "type", "projectID"}
            and ("projectID" not in dep or matches(r"[1-9][0-9]*", dep["projectID"])),
            f"Invalid CurseForge dependency for {target}",
        )
    return dependencies


def load_plan(source, artifact_root, config_path, version, commit, staging):
    config = json.loads(source_path(source, config_path).read_text(encoding="utf-8"))
    require(matches(r"[a-z][a-z0-9_]*", config.get("modId")), "Set the packaged mod ID in modId")
    require(matches(r"[A-Za-z0-9][A-Za-z0-9 &_-]{0,30}", config.get("name")), "Set the mod display name in name")
    ci = json.loads(source_path(source, ".github/mod-ci.json").read_text(encoding="utf-8"))
    require(ci["mod_id"] == config["modId"], "CI and publishing configuration disagree on the mod ID")
    expected_targets = {target["id"]: target for target in ci["targets"]}
    dependencies = config.get("dependencies")
    require(isinstance(dependencies, dict), "Missing per-target dependencies")
    notes_path = source_path(source, config["changelog"], missing=True)
    notes = changelog_section(notes_path, version, staging) or generated_changelog(source, version)
    artifacts = []
    require(artifact_root.is_dir(), "No build artifacts downloaded")
    for directory in sorted(artifact_root.iterdir()):
        require(directory.is_dir() and directory.name.startswith("mod-"), "Malformed build artifact directory")
        metadata = json.loads((directory / "metadata.json").read_text(encoding="utf-8"))
        target, loader, minecraft = (metadata[key] for key in ("target", "loader", "minecraft"))
        expected_target = expected_targets.get(target, {})
        require(
            matches(TOKEN, target) and loader in {"fabric", "neoforge"} and matches(TOKEN, minecraft)
            and loader == expected_target.get("loader") and minecraft == expected_target.get("minecraft")
            and directory.name == f"mod-{target}",
            f"Build target and artifact disagree in {directory.name}",
        )
        require(metadata["version"] == version and metadata["commit"] == commit, f"Unexpected version or commit for {target}")
        require(metadata["mod_id"] == config["modId"], f"Unexpected packaged mod ID for {target}")
        game_versions = metadata["game_versions"]
        require(
            isinstance(game_versions, list) and all(matches(TOKEN, item) for item in game_versions)
            and minecraft in game_versions and len(game_versions) == len(set(game_versions))
            and game_versions == expected_target.get("game_versions", [minecraft]),
            f"Invalid supported Minecraft versions for {target}",
        )
        file_name = metadata["jar"]
        require(matches(r"[A-Za-z0-9][A-Za-z0-9_.+-]*\.jar", file_name), f"Invalid jar name for {target}")
        jar = directory / file_name
        require(
            jar.is_file() and not jar.is_symlink() and {item.name for item in directory.iterdir()} == {file_name, "metadata.json"},
            f"Expected exactly the CI jar and metadata in {directory.name}",
        )
        with jar.open("rb") as stream:
            sha256 = hashlib.file_digest(stream, "sha256").hexdigest()
        require(sha256 == metadata["sha256"], f"SHA-256 mismatch for {jar.name}")
        number = f"{version}+{target}"
        artifacts.append(
            metadata | {"path": jar, "number": number, "dependencies": validate_dependencies(target, dependencies.get(target))}
        )

    require(
        artifacts and {item["target"] for item in artifacts} == set(expected_targets),
        "A publishable build artifact is required for every configured CI target",
    )
    require(len({item["jar"] for item in artifacts}) == len(artifacts), "Build artifacts must have unique jar names")
    return config, notes, artifacts


def report(text):
    print(text, flush=True)
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(summary).open("a", encoding="utf-8") as output:
            output.write(text + "\n")


def staging_project(project, token):
    url = f"{MODRINTH}/project/{project}"
    found = request_json(url, token=token)
    status = found.get("status")
    require(
        found.get("id") == project and status in {"draft", "private", "unlisted"}
        and found.get("requested_status") in {None, "draft", "private", "unlisted"},
        "The testing project is publicly listed, pending public listing, or has an unexpected identity or status",
    )
    anonymous = request_json(url, missing=True)
    if status == "unlisted":
        require(
            anonymous is not None and anonymous.get("id") == project and anonymous.get("status") == "unlisted",
            "The anonymous Modrinth view does not confirm the testing project is unlisted",
        )
    else:
        require(anonymous is None, "The testing project's anonymous API endpoint is visible")
    return status


def modrinth_metadata(project, artifact, config, notes, staging, status):
    channel = "release"
    if staging:
        channel = "alpha" if "-alpha." in artifact["version"] else "beta"
    return {
        "project_id": project,
        "version_number": artifact["number"],
        "name": f'{config["name"]} {artifact["version"]} ({artifact["target"]})',
        "changelog": notes,
        "dependencies": artifact["dependencies"]["modrinth"],
        "game_versions": artifact["game_versions"],
        "loaders": [artifact["loader"]],
        "version_type": channel,
        "featured": False,
        "status": status,
        "file_parts": ["file"],
        "primary_file": "file",
    }


def verify_modrinth_version(response, metadata, jar):
    version_id = response.get("id")
    require(matches(MODRINTH_ID, version_id), "Modrinth did not return a valid version ID")
    version_label = metadata["version_number"]
    require(
        all(response.get(field) == metadata[field] for field in
            ("status", "project_id", "version_number", "version_type", "loaders"))
        and sorted(response.get("game_versions", [])) == sorted(metadata["game_versions"])
        and response.get("requested_status") in {None, metadata["status"]},
        f"Modrinth version {version_label} has unexpected visibility or release metadata",
    )
    dependency_fields = ("project_id", "version_id", "dependency_type")
    dependencies = {
        tuple(dependency.get(field) for field in dependency_fields)
        for dependency in response.get("dependencies", [])
    }
    expected_dependencies = {
        tuple(dependency.get(field) for field in dependency_fields)
        for dependency in metadata["dependencies"]
    }
    require(dependencies == expected_dependencies and response.get("changelog") == metadata["changelog"],
            f"Modrinth version {version_label} has unexpected dependencies or changelog")
    files = response.get("files", [])
    with jar.open("rb") as stream:
        sha512 = hashlib.file_digest(stream, "sha512").hexdigest()
    require(
        len(files) == 1 and files[0].get("filename") == jar.name
        and files[0].get("hashes", {}).get("sha512") == sha512,
        f"Modrinth version {version_label} has a different file or hash",
    )
    return version_id


def existing_versions(project, token=None):
    return request_json(f"{MODRINTH}/project/{project}/version", token=token)


def preflight_modrinth(project, artifacts, token, staging, status):
    if staging:
        project_status = staging_project(project, token)
        require(status == "draft" or project_status == "unlisted", "An unlisted test version requires an unlisted test project")
    else:
        found = request_json(f"{MODRINTH}/project/{project}")
        require(found.get("id") == project and found.get("status") == "approved", "Production Modrinth project must be public")
    numbers = {artifact["number"] for artifact in artifacts}
    require(
        not any(version.get("version_number") in numbers for version in existing_versions(project, token)),
        "A requested Modrinth version already exists. Reconcile it before a new run.",
    )


def publish_modrinth(project, artifact, config, notes, token, staging, status):
    if staging:
        project_status = staging_project(project, token)
        require(status == "draft" or project_status == "unlisted", "An unlisted test version requires an unlisted test project")
    metadata = modrinth_metadata(project, artifact, config, notes, staging, status)
    require(
        metadata["status"] in ({"draft", "unlisted"} if staging else {"listed"}) and "requested_status" not in metadata,
        "Unsafe outgoing Modrinth version visibility",
    )
    response = upload(f"{MODRINTH}/version", "data", metadata, artifact["path"], token=token)
    if staging:
        report(f'Modrinth accepted the test upload for {artifact["target"]}.')
    else:
        report(f'Modrinth returned version {response.get("id")} for {artifact["target"]}.')
    version_id = verify_modrinth_version(response, metadata, artifact["path"])
    url = f"{MODRINTH}/version/{version_id}"
    verify_modrinth_version(request_json(url, token=token), metadata, artifact["path"])
    if staging:
        project_status = staging_project(project, token)
        public = request_json(url, missing=True)
        if status == "unlisted":
            require(project_status == "unlisted" and public is not None, "The unlisted test link is unavailable")
            verify_modrinth_version(public, metadata, artifact["path"])
        else:
            require(public is None, "An anonymous request can see the draft testing version")
        if project_status == "unlisted":
            require(
                not any(version.get("id") == version_id for version in existing_versions(project)),
                "The testing version appeared in the anonymous project version list",
            )
    else:
        verify_modrinth_version(request_json(url), metadata, artifact["path"])
    report(f'Modrinth {status} version verified for {artifact["target"]}.')


def curseforge_version_ids(artifacts, token):
    versions = request_json(f"{CURSEFORGE}/game/versions", token=token, token_header="X-Api-Token")
    for artifact in artifacts:
        loader = {"fabric": "Fabric", "neoforge": "NeoForge"}[artifact["loader"]]
        ids = []
        for name in [*artifact["game_versions"], loader]:
            candidates = [item["id"] for item in versions if item.get("name", "").casefold() == name.casefold()]
            require(
                len(candidates) == 1 and isinstance(candidates[0], int),
                f"CurseForge version or loader {name} has no unique ID for {artifact['target']}",
            )
            ids.extend(candidates)
        artifact["curseforgeVersions"] = ids


def publish_curseforge(project, artifact, config, notes, token):
    metadata = {
        "changelog": notes,
        "changelogType": "markdown",
        "displayName": f'{config["name"]} {artifact["version"]} ({artifact["target"]})',
        "gameVersions": artifact["curseforgeVersions"],
        "releaseType": "release",
        "relations": {"projects": artifact["dependencies"]["curseforge"]},
    }
    response = upload(
        f"{CURSEFORGE}/projects/{project}/upload-file", "metadata", metadata, artifact["path"],
        token=token, token_header="X-Api-Token",
    )
    require(isinstance(response.get("id"), int) and response["id"] > 0, "CurseForge did not return a file ID")
    report(f'CurseForge accepted file {response["id"]} for {artifact["target"]}.')


def github_release(tag, repo, artifacts, config, notes_path):
    subprocess.run(
        [
            "gh", "release", "create", tag, *(str(artifact["path"]) for artifact in artifacts),
            "--repo", repo, "--verify-tag", "--draft", "--title", f'{config["name"]} {tag}',
            "--notes-file", str(notes_path),
        ],
        check=True,
    )
    report(f"Created GitHub draft release {tag}.")
    verify_github_assets(tag, repo, artifacts, draft=True)


def verify_github_assets(tag, repo, artifacts, draft):
    release = json.loads(subprocess.check_output(
        ["gh", "release", "view", tag, "--repo", repo, "--json", "assets,isDraft,isPrerelease"],
        text=True,
    ))
    stored = {asset["name"]: asset.get("digest") for asset in release["assets"]}
    expected = {artifact["jar"]: f'sha256:{artifact["sha256"]}' for artifact in artifacts}
    require(release["isDraft"] is draft and not release["isPrerelease"] and stored == expected,
            f"GitHub release {tag} has an unexpected state or set of asset hashes")


def verify_production_ref(source, tag, repo, commit, tag_object):
    require(git(source, "rev-parse", f"refs/tags/{tag}^{{commit}}") == commit, "The release tag points to another commit")
    require(
        subprocess.run(["git", "-C", str(source), "merge-base", "--is-ancestor", commit, "refs/remotes/origin/main"])
        .returncode == 0,
        "The release tag must point to a commit on main",
    )
    # Compare the current remote tag as well as the checked-out copy before public writes.
    remote = git(source, "ls-remote", f"https://github.com/{repo}.git", f"refs/tags/{tag}", f"refs/tags/{tag}^{{}}")
    remote_refs = {ref: revision for revision, ref in map(str.split, remote.splitlines())}
    require(
        remote_refs.get(f"refs/tags/{tag}") == tag_object
        and remote_refs.get(f"refs/tags/{tag}^{{}}") == commit,
        "The remote release tag moved or is missing",
    )


def production_binding(shared, source, repo, commit, version, artifacts, *, approved=None):
    # Load only the pinned workflow's implementation. Never execute code from the mod checkout.
    production = runpy.run_path(str(shared / "workspace/tools/workbench_release_binding.py"))
    jars = {}
    for artifact in artifacts:
        with artifact["path"].open("rb") as stream:
            sha512 = hashlib.file_digest(stream, "sha512").hexdigest()
        jars[artifact["target"]] = dict(name=artifact["jar"], sha512=sha512)
    workflow = git(shared, "rev-parse", "HEAD")
    expected = production["record"](shared / "workspace", source, repo, commit, version, jars,
                                    workflow=workflow)
    tag_object = production["verify_tag"](source, expected)
    if approved is not None:
        require(approved == tag_object, "Protected tag object changed after the release plan")
    verify_production_ref(source, "v" + version, repo, commit, tag_object)
    return tag_object


def main():
    staging = os.environ["CHANNEL"] == "prerelease"
    version, commit = os.environ["MOD_VERSION"], os.environ["GITHUB_SHA"]
    repo = os.environ["GITHUB_REPOSITORY"]
    tag = f"v{version}"
    source = Path("source")
    require(git(source, "rev-parse", "HEAD") == commit, "Checkout and workflow commit differ")

    config, notes, artifacts = load_plan(
        source, Path("mod-artifacts"), os.environ["CONFIG_PATH"], version, commit, staging,
    )
    if not staging:
        require(os.environ["CONFIG_PATH"] == ".github/mod-publishing.json",
                "Production requires the reviewed repository publishing configuration")
        publishing = os.environ["PUBLISH"] == "true"
        binding = production_binding(Path(__file__).resolve().parents[1], source, repo, commit, version, artifacts,
                                     approved=os.environ.get("PLANNED_TAG", "") if publishing else None)
        if not publishing:
            with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
                output.write(f"tag_object={binding}\n")
        report(f"Verified Workbench READY record and all SHA-512 digests for tag object {binding}.")
    modrinth = config["modrinth"]
    production_project = modrinth.get("productionProject")
    staging_project_id = modrinth.get("stagingProject")
    require(
        (production_project is None or matches(MODRINTH_ID, production_project))
        and (staging_project_id is None or matches(MODRINTH_ID, staging_project_id))
        and (staging_project_id is None or staging_project_id != production_project),
        "Use distinct canonical Modrinth project IDs",
    )
    project = staging_project_id if staging else production_project
    curseforge_id = config["curseforge"].get("project")
    status = modrinth.get("stagingVersionStatus", "draft") if staging else "listed"
    require(not staging or status in {"draft", "unlisted"}, "Testing version visibility must be draft or unlisted")
    report(f"## {config['name']} {version}")
    report(f"\nSource commit: `{commit}`\n")
    report(f"Modrinth project: `{project or 'unconfigured'}` with `{status}` versions.")
    if not staging:
        report(f"CurseForge project: `{curseforge_id or 'unconfigured'}`. GitHub tag: `{tag}`.\n")
    for artifact in artifacts:
        require(len(artifact["number"]) <= 32, f'Modrinth version number {artifact["number"]} exceeds the 32-character limit')
        games = ", ".join(artifact["game_versions"])
        report(f'- `{artifact["jar"]}` for Minecraft {games} on {artifact["loader"]}, SHA-256 `{artifact["sha256"]}`')
        report(f'  - Dependencies: `{json.dumps(artifact["dependencies"], sort_keys=True)}`')
    report(f"\n### Changelog\n\n{notes}\n")

    require(matches(MODRINTH_ID, project), "Configure the destination Modrinth project ID in the mod repository")
    require(staging or (type(curseforge_id) is int and curseforge_id > 0), "Configure the CurseForge production project ID")
    if os.environ["PUBLISH"] != "true":
        return
    mr_token = os.environ.get("MODRINTH_TOKEN")
    cf_token = os.environ.get("CURSEFORGE_TOKEN")
    require(mr_token and (staging or cf_token), "Required registry credentials are missing from the publishing environment")
    preflight_modrinth(project, artifacts, mr_token, staging, status)
    if not staging:
        curseforge_version_ids(artifacts, cf_token)
        notes_path = Path("release-notes.md")
        notes_path.write_text(notes + "\n", encoding="utf-8")
        github_release(tag, repo, artifacts, config, notes_path)

    for artifact in artifacts:
        publish_modrinth(project, artifact, config, notes, mr_token, staging, status)
        if not staging:
            publish_curseforge(curseforge_id, artifact, config, notes, cf_token)
    if not staging:
        subprocess.run(["gh", "release", "edit", tag, "--repo", repo, "--draft=false"], check=True)
        verify_github_assets(tag, repo, artifacts, draft=False)
        report(f"Published and verified GitHub release {tag}.")


if __name__ == "__main__":
    try:
        main()
    except (ReleaseError, KeyError, TypeError, ValueError, OSError, subprocess.CalledProcessError) as error:
        print(f"Publishing stopped: {error}", file=sys.stderr)
        sys.exit(1)
