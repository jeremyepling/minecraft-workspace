# Minecraft workspace configuration

This repository versions the shared guides, PowerShell commands, agent definitions, skills, and palette tooling used across Jeremy's Minecraft checkouts. Keep the Codex project open at the parent Minecraft folder so a single chat can coordinate changes across repositories.

Clone this repo as `workspace-config` under the Minecraft folder, beside `workspace` and the mod directories. The Minecraft folder itself is a plain directory.

```powershell
git clone https://github.com/jeremyepling/minecraft-workspace.git workspace-config
./workspace-config/Install-MinecraftWorkspace.ps1
```

Edit `root-AGENTS.md` or the appropriate file under the source `workspace/` directory here. The installer copies tracked files to `AGENTS.md` at the Minecraft root and to their existing paths under the runtime `workspace/` directory. Use `-Check` to detect drift and `-WhatIf` to preview the install. Copy any intentional edits from the installed files back to their tracked source before reinstalling.

The runtime workspace also holds build outputs, caches, temporary checkouts, saves, and evidence. Keep those files outside this Git checkout. The installer only writes tracked workspace paths and never prunes the runtime folders.

For a specific mod or tool, read the branch's project guide from its actual checkout. Each mod and tool retains its own Git history, builds, and release process.
