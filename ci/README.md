# Minecraft mod development and distribution

FloraFauna, Frenchies and Hammer build from their Gradle wrappers. Each default-branch Stonecutter configuration defines Minecraft 26.1 and 26.3 on both Fabric and NeoForge, with Java 25. Frenchies also exercises its 26.1 JARs on 26.1.1 and 26.1.2 dedicated servers. World Studio packages its locally built menu inside a creative studio installer. Reconstruction and dataset repositories use Minecraft for capture or analysis. The three standalone gameplay mods are the distribution units for this pipeline.

## Existing builds

The original GitHub workflows built the same four targets separately in each repository. Their push filters covered main, numbered branches and tags. Draft pull requests ran Gradle checks, and ready builds uploaded jars. The shared workflow expands packaging to every branch push and pull request, retaining these repository-specific steps.

| Repository | Build and verification details |
| --- | --- |
| FloraFauna | Generate target data before packaging. Preserve the dedicated-server GameTest results as XML. |
| Frenchies | Use the repository's loader-specific archive names. Exercise the packaged 26.1 build on the additional patch servers. |
| Hammer | Preserve unit and GameTest diagnostics. Verify the split-mod version boundary when installing with FloraFauna. |

The descriptors follow each mod's `main` checkout. A separately maintained preview or historical branch needs its own descriptor based on that branch's Gradle targets.

## Start a mod or adopt the shared build

1. Start with a working mod checkout. Commit the Gradle wrapper, source, loader metadata and tests. Make the build read the mod version from a Gradle property and expand it into the JAR's loader metadata.
2. Copy the three small caller workflows and the two JSON files in `.github` from an adopted mod. Pin the shared workflow references to the same reviewed 40-character commit in this repository. Keep the existing repository-specific tests alongside the shared call. Run the wrapper's `projects` and `tasks --all` commands to check the declared targets.
3. In `.github/mod-ci.json`, set `mod_id` and add a row for each supported loader and game target. The single-target example below uses the mod's own build layout. Set `jar` to its distributable output. CI opens it and verifies the embedded ID and version.

```json
{
  "mod_id": "example",
  "targets": [{
    "id": "26.3-neoforge",
    "minecraft": "26.3",
    "loader": "neoforge",
    "java": 25,
    "tasks": [":26.3-neoforge:build"],
    "server_tasks": [":26.3-neoforge:runGameTestServer"],
    "server_report": "versions/26.3-neoforge/run/gameTestServer/gametest.xml",
    "client_start_task": ":26.3-neoforge:runClient",
    "jar": "versions/26.3-neoforge/build/libs/example-26.3-neoforge-{version}.jar"
  }]
}
```

4. Set `prepare_tasks` for data generation that must finish before the consuming build. Use `game_versions` for validated patch compatibility. Optional `workdir`, `gradle_args`, `version_property`, `client_tasks` and `diagnostics` accommodate existing build layouts and self-terminating scenarios. The defaults read `mod_version` from root `gradle.properties`; an explicit `base_version` overrides that source. Configure registry dependencies in `.github/mod-publishing.json`. Leave destination IDs empty until account setup.
5. Push the branch and inspect the Build run. It uploads one `mod-<target>` archive containing the JAR and `metadata.json`. The latter records the commit, supported versions, loader, and SHA-256. Development versions advance the base patch and include the run ID, attempt and short commit. Pull requests identify the merge commit actually built.

## Develop and test locally

Use the target wrapper from the mod checkout. For example, run `./gradlew :26.3-neoforge:build :26.3-neoforge:runGameTestServer`. On Windows use `.\gradlew.bat`. FloraFauna runs the target's `runData` in a separate invocation first. On Jeremy's shared PC, use the checkout locks and launchers documented in the [workspace guide](../workspace/AGENTS.md).

Push and pull-request builds run compilation, unit tests and packaging. Ready pull requests and pushes also run the configured dedicated-server tests and client smoke. The Linux client runs on Xvfb with software rendering. It must load its GUI texture atlas and stay alive for ten seconds. A missing readiness marker, an early exit or a timeout fails the check. This tests client initialization. Use the integration pack and the mod's gameplay scenarios for player actions, saved worlds and multiplayer.

Install a successful development run in a disposable test instance using the [modpack guide](../modpacks/README.md). Select an explicit run for a reproducible bug report. Record the game, loader, pack profile, run and JAR hash with the observed result.

On GitHub's virtual display, the 26.3 client tried OpenGL first and could not create its window. The runner installs Mesa's Lavapipe driver so Minecraft can start using its own Vulkan fallback on the CPU. Minecraft 26.4 skips CPU devices by default. The hosted client step sets `-Drenderpearl.vulkan.allowcpudevice=true` so RenderPearl can select Lavapipe. This setting applies only to that step and leaves the game's graphics preference at its default. It reads a startup log marker, takes zero screenshots, and exits before joining a world. Each loader job tests one mod with its required dependencies. Combined-mod and optional-provider checks use the separate pack profiles. [Verified Hammer startup run](https://github.com/jeremyepling/hammer/actions/runs/46575845756)

## Distribute a test build

Configure a separate Modrinth testing project and the prerelease environment. Dispatch the testing workflow with a version such as `0.1.0-alpha.1`, `0.1.0-beta.2` or `0.1.0-rc.1`. Use the approved direct link or the verified Actions artifact for the pack. The [publishing guide](../publishing/README.md) covers scopes, project approval, visibility checks and setup.

## Ship a public release

Prepare destination metadata and release notes on the reviewed main commit. Follow the protected tag, manual dispatch and environment approval sequence in the [production runbook](../publishing/README.md). The release run builds its matrix once. All three destinations receive those same JAR bytes. A CI push, pull request, or tag alone only builds and tests.
