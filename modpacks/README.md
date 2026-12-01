# Development test packs

Use Java 25 and create a separate launcher instance for each profile and target you test. In Prism, pass the instance's game directory, usually its `.minecraft` folder. In Modrinth App, use the instance's **Open folder** command. For the server side, pass the directory where you installed the matching dedicated server and loader. Close the game or stop the server before updating its mods.

| Definition | Minecraft | Loader | Required library |
| --- | --- | --- | --- |
| [26.3 NeoForge](26.3-neoforge.json) (default) | 26.3 | NeoForge 26.3.0.101 | |
| [26.1 NeoForge](26.1-neoforge.json) | 26.1 | NeoForge 26.1.0.19-beta | |
| [26.1 Fabric](26.1-fabric.json) | 26.1 | Fabric Loader 0.19.5 | [Fabric API 0.145.1+26.1](https://modrinth.com/mod/fabric-api/version/ddqzOW93) |
| [26.3 Fabric](26.3-fabric.json) | 26.3 | Fabric Loader 0.19.5 | [Fabric API 0.165.2+26.3](https://modrinth.com/mod/fabric-api/version/nJlcvFfj) |

Every target defines the three baseline profiles and the multiplayer profile. The 26.3 NeoForge definition also includes the optional-provider and related-mod profiles.

| Profile | Sides | Case to exercise |
| --- | --- | --- |
| `baseline-florafauna` | Client | Create a disposable world and exercise FloraFauna content with its development build and any required library. |
| `baseline-frenchies` | Client | Check the chest-slot carrier and regular Frenchie behavior without an accessory provider. |
| `baseline-hammer` | Client | Check Hammer breaking and placement in a disposable world. |
| `optional-frenchies-dynamic-lights` | Client | In a dark cave, check that the hard-hat lamp lights nearby terrain. Compare with the Frenchies baseline. |
| `optional-frenchies-curios` | Client and server | Wear the regular pack in the Curios Body slot, then remove it with clear ground nearby. |
| `optional-frenchies-trinkets` | Client and server | Wear the regular pack in the Trinkets Cape slot, then remove it with clear ground nearby. |
| `related-mods` | Client | Exercise the three companion mods together with Building Wands and its Cloth Config dependency. Compare any issue with the relevant baseline. |
| `multiplayer` | Client and server | Join a disposable dedicated server from two test clients. Exercise a shared interaction and confirm that both clients and the server see the expected result after rejoining. |

The optional-provider profiles isolate Curios and Trinkets so the same slot behavior is observable independently. Their pins match the existing Frenchies compatibility fixtures. The existing 26.3 playtest profile supplies the LambDynamicLights, Cloth Config and Building Wands pins.

## Install or refresh

Requirements are Python 3.12+ and, for GitHub downloads, an authorized `gh` session. From the workspace configuration checkout, select the trusted branch that receives the development builds. The installer resolves the latest successful push of `build.yml` on that branch separately for each repo required by the profile.

```powershell
python modpacks/install.py baseline-hammer --branch main --instance 'C:\test-packs\hammer-baseline'
python modpacks/install.py baseline-hammer --definition modpacks/26.1-fabric.json --branch main --instance 'C:\test-packs\hammer-baseline-26.1-fabric'
```

Use `--run MOD_ID=RUN_ID` to freeze a specific successful push or manual dispatch in the owning repository. A successful Actions run must belong to the expected repo and workflow and contain the unexpired artifact for the selected target, such as `mod-26.1-fabric`. When a branch is also supplied, it constrains exact run IDs and provides the default source for the other mods. Use `--workflow` with the workflow filename if your designated CI has a different filename. The installer checks each artifact's commit against its Actions run, then verifies target, mod ID, version and SHA-256 before changing the instance. The instance's `.minecraft-test-pack.json` records the resolved build URLs, commits, versions and installed hashes. [GitHub Actions artifact downloads](https://docs.github.com/actions/managing-workflow-runs/downloading-workflow-artifacts)

For multiplayer, freeze the same three runs across both client instances and the server. Replace the sample IDs with the designated Actions runs.

```powershell
$builds = @('--run', 'florafauna=123', '--run', 'frenchies=456', '--run', 'hammer=789')
python modpacks/install.py multiplayer @builds --instance 'C:\test-packs\player-one' --instance 'C:\test-packs\player-two'
python modpacks/install.py multiplayer @builds --side server --instance 'C:\test-packs\server'
```

Only the pack's recorded files under `mods` are managed on a refresh. A changed managed jar, a disabled managed jar or a separately installed duplicate stops the update. Keep a dedicated instance with the profile's intended set of mods. Read the installed mod list in Minecraft or the server log when recording gameplay results. The manifest records the installed bytes.

### Local artifact fallback

To build an installable artifact locally, run the helper from the shared pipeline checkout. It uses the mod's wrapper and the same per-target prepare, build, and packaging steps as CI. It prints the exact `--artifact` argument for the installer. The output directory includes a UTC build identifier and the Git revision. Builds from modified source carry a `.dirty` suffix.

```powershell
python ci/local.py 26.3-neoforge --checkout C:\code\minecraft\hammer\worktrees\shared-mod-ci
```

Download and extract the Actions artifact once, or use the same output directory from a local CI build. Pass the directory containing the distribution jar and its `metadata.json` to `--artifact`. Use the exact same directories on each multiplayer side. This also works without a GitHub session or a Modrinth project.

```powershell
python modpacks/install.py baseline-hammer --offline --artifact 'hammer=C:\exports\mod-26.3-neoforge' --instance 'C:\test-packs\hammer-baseline'
```

For Fabric, optional-provider or related-mod packs, add `--cache DIRECTORY` for already downloaded pinned jars, repeating it as needed. When online, the installer fetches missing pins from their versioned URLs. When offline, all first-party artifact directories and the pinned jars must be available locally.

## Unlisted Modrinth import probe

A Modrinth pack index records a file's direct HTTPS download location, hashes and destination. Direct project and version lookup can provide those values without Modrinth search. The project status and the individual version's status are independent. [Modrinth pack format](https://support.modrinth.com/en/articles/8802351-modrinth-modpack-format-mrpack) · [Modrinth version API](https://docs.modrinth.com/api/operations/getprojectversions/)

Verified with the publicly linked Noisium project `KuNKN7d2`, which returned `unlisted` to an anonymous project lookup, and its Fabric version `V9mMIy0f`, which returned `listed`. The anonymous CDN response matched the version's size, SHA-1 and SHA-512. `mrpack-install` 0.23.1 independently imported the generated pack into a fresh server directory and installed the same jar bytes. Desktop launcher import remains unverified. Modrinth App 0.23.6 opened the exact archive and requested confirmation for the locally generated, unpublished pack. The test stopped at that prompt. A command-line import in Prism 11.1.1 also produced no confirmed installed instance. The probe did not launch Minecraft. [Noisium on Modrinth](https://modrinth.com/mod/noisium) · [Modrinth's supported pack installers](https://support.modrinth.com/en/articles/8802250-modpacks-on-modrinth)

To repeat the probe or use a development project once its exact version exists, run the following without Modrinth credentials. The probe checks visibility and compatibility, verifies the exact CDN bytes, and writes a local manifest-only archive.

```powershell
python modpacks/probe_modrinth.py KuNKN7d2 V9mMIy0f --minecraft 1.21.6 --loader fabric --loader-version 0.16.14 --output unlisted-noisium.mrpack
mrpack-install unlisted-noisium.mrpack --server-dir C:\test-packs\noisium-probe
```

For a desktop readback, import the archive into a fresh instance in Modrinth App or Prism and compare the installed jar with the probe's printed SHA-512 using `Get-FileHash -Algorithm SHA512`. Record the launcher version, the project and version statuses and whether the installation needed a Modrinth account. Direct file imports, hosted pack listing and private projects each have their own access behavior. Keep the artifact fallback available while evaluating a development build on the intended launcher. [Prism local pack imports](https://prismlauncher.org/wiki/help-pages/Zip-import/)

Run the installer regression checks with `python -m unittest discover -s modpacks`.
