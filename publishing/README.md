# Publish the Minecraft mods

The shared [testing workflow](../.github/workflows/prerelease.yml) sends approved-ref prerelease builds only to a separate Modrinth testing project. The [production workflow](../.github/workflows/production.yml) puts one tested jar per CI target on GitHub, Modrinth, and CurseForge after a recorded GitHub environment review. Both workflows require manual dispatch. Normal CI builds and tests still produce Actions artifacts without registry credentials.

## One-time setup in each mod repository

1. Pin the caller workflows to a full commit SHA of this repository. Restrict changes to the caller workflows, .github/mod-ci.json, and .github/mod-publishing.json through the repository's review rules.
2. Protect main and any numbered branch used for testing. Add an active tag ruleset for v* that restricts tag creation to release maintainers and prevents tag updates and deletion. The public workflow checks the tag points to the dispatched commit and that the commit is reachable from main. GitHub's [tag ruleset documentation](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/creating-rulesets-for-a-repository) covers the ref restrictions.
3. Create the prerelease environment. Allow only main and the protected numbered branches used for testing. Add a dedicated MODRINTH_TOKEN as an environment secret. Choose whether staging requires a reviewer. Use a Modrinth account that has upload access only to the testing project where possible.
4. Create the production environment. Restrict deployments to matching v* tags, require a reviewer, and disable bypass of protection rules. Enable self-review prevention if another reviewer is available. Add a separate MODRINTH_TOKEN and the CurseForge author CURSEFORGE_TOKEN as environment secrets. The production caller needs actions: read and contents: write. Its build and plan jobs have read-only access. The public upload job looks up the run's recorded approval before invoking the publisher. [GitHub environments](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments), [Modrinth token scopes](https://docs.modrinth.com/api/#authentication), [CurseForge author upload token](https://support.curseforge.com/support/solutions/articles/9000197321-curseforge-upload-api).
5. Set the canonical project IDs and dependencies in .github/mod-publishing.json. Create the separate Modrinth project as a draft or private project for invited testers, or use an already unlisted testing project. Keep its public production project separate. Give Modrinth tokens project read, version read, and version create. Set reviewer rules and secrets directly on the caller repository's environments.

For the first Modrinth project, complete the author checklist and choose the intended visibility in the dashboard. Keep early builds on a separate draft project while access is limited to the project team. For an unlisted project that needs moderation, request unlisted visibility during submission and wait until the API reports `unlisted` before dispatch. A pending submission fails the preflight. Before the first public distribution, complete the production projects' platform setup and moderation requirements. The production preflight expects an approved Modrinth project and a CurseForge project ID eligible for author uploads. [Modrinth project review](https://support.modrinth.com/en/articles/8793355-project-review-times) · [CurseForge author uploads](https://support.curseforge.com/support/solutions/articles/9000197321-curseforge-upload-api)

| Configuration key | Value |
| --- | --- |
| name, modId | Display name and the mod ID packaged in the jars |
| changelog | Repository-relative Markdown path, usually CHANGELOG.md |
| modrinth.stagingProject | Canonical eight-character ID of the draft, private, or unlisted testing project |
| modrinth.productionProject | Different canonical eight-character ID of the public Modrinth project |
| modrinth.stagingVersionStatus | Optional draft (default) or unlisted. Direct-link uploads require an unlisted testing project. |
| curseforge.project | Numeric CurseForge production project ID |
| dependencies | Map of CI target IDs to modrinth and curseforge dependency arrays. Use explicit empty arrays for a target with no dependencies. |

For example, a target requiring Fabric API uses these arrays.

```json
{
  "modrinth": [{"project_id": "P7dR8mSH", "dependency_type": "required"}],
  "curseforge": [{"slug": "fabric-api", "projectID": "306612", "type": "requiredDependency"}]
}
```

Missing destination IDs stop the workflow before it reaches the upload job. Keep registry mapping entries aligned with the packaged mod dependencies. CI supplies the exact loader and supported Minecraft versions for each jar. Use a versioned changelog heading such as `## [0.0.3]` for production. Staging prefers the exact prerelease heading and then `## [Unreleased]`. When the matching curated section is unavailable, the workflow generates notes from commit subjects since the previous reachable stable version tag, or from reachable history for the first release. The publish plan shows the selected changelog, each jar's SHA-256 digest, supported Minecraft versions, dependencies, and destinations.

## Run a testing upload

Dispatch the mod's testing workflow on protected main or a protected numbered branch such as 26.3, with a unique version like 0.0.3-rc.1. Alpha builds use the Modrinth alpha channel. Beta and release candidate builds use beta.

The publisher verifies the project ID and current and requested visibility using the authenticated API. It then verifies the anonymous outcome and validates the outgoing version status before sending the jar. Modrinth creates the version and receives its bytes in one multipart request. The workflow reads the version back by ID, verifies its status and digest, and checks that an unlisted project's anonymous versions list does not include it. If a response differs from the allowed values, the job fails and stops uploads. The authenticated project team can review draft versions. An unlisted version is accessible to anyone with its link. Modrinth stores jar bytes on its CDN, and Actions artifacts in a public GitHub repository are accessible to signed-in repository readers. [Modrinth create version](https://docs.modrinth.com/api/operations/createversion/), [Modrinth version visibility](https://github.com/modrinth/code/blob/main/apps/labrinth/src/models/v3/projects.rs#L1248-L1274), [Modrinth file storage](https://github.com/modrinth/code/blob/main/apps/labrinth/src/routes/v3/version_creation.rs#L1084-L1091), [GitHub artifact downloads](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/download-workflow-artifacts).

## Run a public release

1. Merge the release changelog and verified release configuration to main. Follow the [protected tag procedure](../workspace/docs/release-binding.md) to export a current READY record and annotate the corresponding protected tag. Only the minimized production tag file may leave the PC. Dispatch the production workflow on that tag and enter the version.
2. Review the workflow plan and exact artifact hashes. Compare the tag object with a fresh Workbench verification before approving the production environment. Both production jobs check the protected annotation, policy, runner inputs and every JAR's SHA-512. A missing or changed tag, workflow mismatch or modified package stops publication.
3. Check the job summary and the platform pages. GitHub receives an asset-verified draft first. The workflow then publishes listed Modrinth versions, verifies their metadata and file hashes, and submits the CurseForge files. It publishes the GitHub draft after successful submissions. CurseForge returns an acceptance ID while moderation is pending, so confirm public availability after moderation. [GitHub CLI release creation](https://cli.github.com/manual/gh_release_create), [CurseForge upload API](https://support.curseforge.com/support/solutions/articles/9000197321-curseforge-upload-api).

Publishing crosses three services. If a request fails or times out, check each platform for the build and recover from the original run's artifacts and SHA-256 values. Match jars against the recorded releases before completing any missing uploads or the GitHub draft. A GitHub Actions re-run cannot reuse an earlier approval to publish. Reconcile versions already sent to a platform before dispatching again. Use a new prerelease version for another testing build.

## Tool choice and offline checks

[mc-publish](https://github.com/Kira-NT/mc-publish) can upload to all three services and map loader dependencies. [Minotaur](https://docs.modrinth.com/docs/tutorials/minotaur/) covers Modrinth through Gradle. The shared pipeline uses GitHub CLI plus the documented registry upload APIs to check Modrinth project and version visibility around the upload, and to send the exact same artifact files to all destinations. Run `python -m unittest discover -s publishing -v` for offline validation of the release plan, jar integrity, multipart payload, and visibility rules.
