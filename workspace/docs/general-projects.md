# Local projects

Open `.workbench/index.html` on the PC. The page toolbar next to the project filter lets you switch workspaces. **All** combines decisions, reviews and suggested work across projects. **Minecraft** and **General** limit the scope. In Overview, select a specific General project to see its branch and conversation card below its work. The switch remembers your choice in the browser when local storage is available. Append `?area=minecraft`, `?area=general` or `?area=all` to bookmark a view.

Select a project name to filter, its branch to inspect a checkout, or its conversation to open Codex. “Earlier chat” marks a historical discussion. Give new tasks their own conversation in that project. Links open chats without sending messages. Use either coordinator for its own priorities. Keep evidence, files and detailed decisions with the project that owns the work.

## Register a project

Keep the optional file `~/.workbench-general/projects.json` in your user profile. For example, a local project with a checkout and one without Git could use this file.

```json
{
  "thread": "11111111-1111-1111-1111-111111111111",
  "projects": [
    {"key": "lab", "name": "Lab", "root": "C:/example/lab", "base": "main"},
    {"key": "field", "name": "Field", "thread": "22222222-2222-2222-2222-222222222222"}
  ]
}
```

Replace the example UUIDs with the General coordinator and project thread IDs or omit them. Use `"historyOnly": true` on a project to keep its chat link off new items. Use stable lowercase keys with digits or hyphens. Each checkout needs its absolute path. Git reads existing local refs, cached origin refs and worktrees at each dashboard refresh. It never fetches, switches or merges branches. The base defaults to main. Run `python -B tools/workbench.py refresh` from the installed workspace after configuration changes.

## Update the board

From the installed workspace, use the General board for cross-project planning. In a specialist thread use the specific project key. Running the script by its absolute path with `board --project .` from a registered project selects just that folder's project. A missing or ambiguous match stops the command.

```powershell
python -B tools/workbench_general.py board
python -B tools/workbench_general.py board --project lab
python -B tools/workbench_general.py track lab trial --title "Check bracket fit" --ref main --stage planned --lane ready --acceptance "Arm moves freely"
python -B tools/workbench_general.py track lab trial --stage review --ask "Does the arm move freely?"
python -B tools/workbench_general.py track lab trial --stage done --note "Confirmed fit"
```

Use the same item key for updates. A branch is optional. Use `--thread` for the owning conversation, repeat `--task` to replace remaining tasks or pass `--clear-tasks`. Use `--ask ""` to clear a request when returning to active work. Done clears tasks and the request. A write refreshes the local dashboard. Tracking never starts work.

Items live under `~/.workbench-general/items/<project>/`. Keep notes brief and store no secrets. The register is separate from Minecraft history and the hosted sync removes the local section before constructing its payloads. **Treat the generated local HTML as private.** The filters control display. Anyone with the local file can read all its data. Keep the register, task files and generated page outside source control.
