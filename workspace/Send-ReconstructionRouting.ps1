#Requires -Version 7

$eventData = [Console]::In.ReadToEnd() | ConvertFrom-Json
if ($eventData.hook_event_name -ne 'UserPromptSubmit' -or !$eventData.cwd) {
    return
}

$minecraftRoot = [IO.Path]::GetFullPath((Split-Path -Parent $PSScriptRoot))
$reconstructionRoot = Join-Path $minecraftRoot 'minecraft-image-reconstruction'
$guide = Join-Path $reconstructionRoot 'AGENTS.md'
if (!(Test-Path -LiteralPath $guide -PathType Leaf)) {
    return
}

$workingDirectory = [IO.Path]::TrimEndingDirectorySeparator([IO.Path]::GetFullPath($eventData.cwd))
if ($workingDirectory -ne $minecraftRoot) {
    # Linked worktrees, including Codex-created ones outside the workspace, share this Git directory.
    $commonGitDirectory = git -C $workingDirectory rev-parse --path-format=absolute --git-common-dir 2>$null
    if ($LASTEXITCODE -ne 0 -or !$commonGitDirectory -or
        [IO.Path]::GetFullPath($commonGitDirectory) -ne (Join-Path $reconstructionRoot '.git')) {
        return
    }
}

$guidance = @"
For Image Reconstruction work, use $guide for current workflow and delegation decisions, including in existing chats and pinned worktrees. The requested checkout and revision still govern the code, fixtures, and evidence. Use the selected checkout's guide for branch-specific build and reproduction details.
"@

$routing = [regex]::Match([string](Get-Content -LiteralPath $guide -Raw), '(?ms)^## Choose the workflow from the request\s*\r?\n.*?(?=^## |\z)')
if ($routing.Success) {
    $guidance += "`n`nCurrent routing from the main checkout:`n" + $routing.Value.TrimEnd()
} else {
    $guidance += "`nRead the current guide before choosing the workflow."
}

@{
    hookSpecificOutput = @{
        hookEventName = 'UserPromptSubmit'
        additionalContext = $guidance
    }
} | ConvertTo-Json -Compress
