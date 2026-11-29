# Minecraft workspace configuration

This repository versions the shared guides, PowerShell commands, agent definitions, skills, and palette tooling used across Jeremy's Minecraft checkouts. Keep the Codex project open at the parent Minecraft folder so a single chat can coordinate changes across repositories.

## Set up or restore the workspace

From the Minecraft folder, clone the configuration repository next to `workspace` and the mod directories. Run the installer after cloning, pulling a configuration update, or editing the tracked configuration.

```powershell
git clone https://github.com/jeremyepling/minecraft-workspace.git workspace-config
./workspace-config/Install-MinecraftWorkspace.ps1 -InstallCodex
./workspace-config/Install-MinecraftWorkspace.ps1 -Check -InstallCodex
```

## Where to edit

- **Shared Minecraft instructions** live in `root-AGENTS.md`. Shared workspace instructions live in `workspace/AGENTS.md`.
- **Shared agent definitions and skills** live in `workspace/agents/` and `workspace/skills/`. The worktree instruction template is `workspace/checkout-guide.txt`.
- **Shared scripts and utilities** live under `workspace/`.
- **Project-specific guides, skills and agents** live in the owning repository. For example, Image Reconstruction keeps its guide, `.agents/skills` and `.codex/agents` with its own code.

For shared changes, edit this checkout and stage any new files before installing. Run the install and check commands above, then commit and push the source changes to GitHub. If a live copy already has an intentional edit, carry that edit into the tracked source before reinstalling. Open a new Codex session to pick up updated startup instructions.

## What the installer copies

| Tracked source in this repo | Installed destination |
| --- | --- |
| `root-AGENTS.md` | `<Minecraft folder>/AGENTS.md` |
| Files under `workspace/` | The same paths under the live `workspace/` folder |
| `workspace/agents/` and `workspace/skills/` with `-InstallCodex` | Also installed under `<Codex home>/agents/` and `<Codex home>/skills/` |

Codex home defaults to `CODEX_HOME` when set and otherwise to `~/.codex`. Pass `-CodexHome <path>` to install into a different Codex home. If installing from a feature worktree, pass `-MinecraftRoot <path>` explicitly.

- `-List -InstallCodex` lists every managed source and destination.
- `-WhatIf -InstallCodex` previews which copies would change.
- `-Check -InstallCodex` reports missing or different managed files and exits with an error when it finds drift.

The installer manages tracked paths and leaves other local files alone. Global personal Codex preferences, credentials, generated builds, caches, saves, and evidence stay outside this repository.
