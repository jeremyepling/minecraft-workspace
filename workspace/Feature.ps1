#Requires -Version 7
[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidateSet('Start','Retire')][string]$Action,
    [Parameter(Mandatory)][ValidateSet('florafauna','hammer','builders-workshop','frenchies','minecraft-toolkit','wands','powah','brine','riverside','quest-atlas','modpack-toolkit','minecraft-workspace')][string]$Mod,
    [Parameter(Mandatory)][ValidatePattern('^[a-z0-9][a-z0-9.-]*$')][string]$Name,
    [string]$Base, [string]$Branch
)
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
function Write-FeatureHistory([string]$Stage) {
    if ($Mod -notin @('hammer','builders-workshop','frenchies','florafauna','brine','riverside','quest-atlas','modpack-toolkit','minecraft-toolkit','wands','minecraft-workspace')) { return }
    $previousExit = $LASTEXITCODE
    try {
        $tracking = @('--base', $Base)
        if ($Stage -eq 'done') { $tracking += @('--tip', $tip, '--landed', $landed) }
        & python -B "$PSScriptRoot/tools/workbench.py" track $Mod $Branch --stage $Stage @tracking | Out-Null
        if ($LASTEXITCODE) { throw "Could not record $Stage" }
    } catch { Write-Warning "Workbench unavailable. $_" }
    finally { $global:LASTEXITCODE = $previousExit }
}
$root = Split-Path $PSScriptRoot -Parent
$project = Join-Path $root $Mod
$main = Join-Path $project 'main'
$worktrees = Join-Path $project 'worktrees'
$flat = $Mod -in @('brine','riverside','quest-atlas','modpack-toolkit')
if ($flat) {
    $main = $project
    $worktrees = $project = Join-Path $root "$Mod-worktrees"
}
if ($Mod -eq 'minecraft-workspace') {
    $flat = $true
    $main = Join-Path $root 'workspace-config'
    $worktrees = $project = Join-Path $main 'workspace-config-worktrees'
}
$folder = [IO.Path]::GetFullPath((Join-Path $worktrees $Name))
if ([IO.Path]::GetDirectoryName($folder) -ne $worktrees) { throw 'Unexpected feature directory.' }
function GitAt([string]$repo) {
    $result = git -C $repo @args
    if ($LASTEXITCODE) { throw "git $args failed in $repo" }
    $result
}
if (!$Base) { $Base = GitAt $main symbolic-ref --short HEAD }
GitAt $main check-ref-format --branch $Base | Out-Null
$baseRef = "refs/heads/$Base"
GitAt $main show-ref --verify $baseRef | Out-Null
if ($Action -eq 'Start') {
    if (!$Branch) { $Branch = "feature/$Name" }
    GitAt $main check-ref-format --branch $Branch | Out-Null
    if (Test-Path -LiteralPath $folder) { throw "$folder already exists." }
    [IO.Directory]::CreateDirectory((Split-Path $folder -Parent)) | Out-Null
    GitAt $main worktree add --no-track -b $Branch $folder $baseRef
    if (!$flat -and !(Test-Path -LiteralPath "$folder/AGENTS.override.md")) {
        Copy-Item -LiteralPath "$PSScriptRoot/checkout-guide.txt" -Destination "$folder/AGENTS.override.md"
    }
    Write-FeatureHistory active
    Write-Output $folder
    return
}
# Capture the source tip before touching its worktree or either branch ref.
$hasCheckout = Test-Path -LiteralPath $folder
if ($hasCheckout) {
    if (!(Test-Path -LiteralPath "$folder/.git" -PathType Leaf)) { throw 'Select a registered linked feature checkout.' }
    $top = GitAt $folder rev-parse --show-toplevel
    if ([IO.Path]::GetFullPath($top) -ne $folder) { throw "Unexpected checkout $top" }
    $common = GitAt $folder rev-parse --path-format=absolute --git-common-dir
    if ($common -ne (GitAt $main rev-parse --path-format=absolute --git-common-dir)) { throw 'Checkout belongs to a different repository.' }
    $checkedOut = GitAt $folder symbolic-ref --short HEAD
    if ($Branch -and $Branch -cne $checkedOut) { throw "Checkout is on $checkedOut, expected $Branch" }
    $Branch = $checkedOut
    if (@(GitAt $folder status --porcelain).Count) { throw "Local edits in $folder" }
    $admin = GitAt $folder rev-parse --absolute-git-dir
    if (Test-Path -LiteralPath "$admin/locked") { throw 'This checkout is locked.' }
} elseif (!$Branch) {
    $Branch = "feature/$Name"
}

GitAt $main check-ref-format --branch $Branch | Out-Null
if ($Mod -eq 'wands' -and $Branch -eq 'playtest') {
    throw 'Keep the long-lived Building Wands playtest branch for installed profiles.'
}
if ($Branch -in @($Base, 'main', 'master', (GitAt $main symbolic-ref --short HEAD)) -or $Branch -match '^\d+(\.\d+)*$') {
    throw "Select a work branch for retirement: $Branch is a base or version branch."
}
$sourceRef = "refs/heads/$Branch"
$tip = GitAt $main rev-parse --verify $sourceRef
$otherCheckout = GitAt $main for-each-ref '--format=%(worktreepath)' $sourceRef |
    Where-Object { $_ -and [IO.Path]::GetFullPath($_) -ne $folder }
if ($otherCheckout) { throw "$Branch is in use in $otherCheckout" }

$landed = $tip
$pushUrl = $null
if ('origin' -in @(GitAt $main remote)) {
    $urls = @(GitAt $main remote get-url --all --push origin)
    if ($urls.Count -eq 1 -and $urls[0] -match '^(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)jeremyepling/([\w.-]+?)(?:\.git)?$') {
        $ownedRepo = "jeremyepling/$($Matches[1])"
        $pushUrl = $urls[0]
    }
}
git -C $main merge-base --is-ancestor $tip $baseRef
if ($LASTEXITCODE -eq 1 -and $Mod -eq 'minecraft-toolkit') {
    throw "Keep toolkit commits reachable for pinned consumers. Merge $tip into $Base without squashing or rebasing before retirement."
}
if ($LASTEXITCODE -eq 1 -and $pushUrl) {
    # Squash/rebase merges need the merged PR for this exact head and base.
    $prs = & gh pr list --repo $ownedRepo --state merged --base $Base --head $Branch --limit 100 --json headRefOid,headRepository,headRepositoryOwner,mergeCommit
    if ($LASTEXITCODE) { throw "Could not verify merged PRs for $Branch" }
    $pr = $prs | ConvertFrom-Json | Where-Object {
        $_.headRefOid -eq $tip -and $_.mergeCommit.oid -and
        "$($_.headRepositoryOwner.login)/$($_.headRepository.name)" -eq $ownedRepo
    } | Select-Object -First 1
    if (!$pr) { throw "$Branch has work outside $Base" }
    $landed = $pr.mergeCommit.oid
}
GitAt $main merge-base --is-ancestor $landed $baseRef

if ($pushUrl) {
    $published = @{}
    foreach ($row in (GitAt $main ls-remote --heads $pushUrl $baseRef $sourceRef)) {
        $sha, $ref = $row -split '\s+', 2
        $published[$ref] = $sha
    }
    if ($published.ContainsKey($sourceRef)) {
        if (!$published.ContainsKey($baseRef)) { throw "$Base has not been published" }
        $remoteTip = $published[$sourceRef]
        GitAt $main merge-base --is-ancestor $remoteTip $tip
        $publishedBase = $published[$baseRef]
        git -C $main cat-file -e "${publishedBase}^{commit}" 2>$null
        if ($LASTEXITCODE) { GitAt $main fetch --no-tags $pushUrl $baseRef | Out-Null }
        GitAt $main merge-base --is-ancestor $landed $publishedBase
        GitAt $main push "--force-with-lease=${sourceRef}:$remoteTip" origin ":$sourceRef"
    }
}

if ($hasCheckout) {
    if ((GitAt $folder symbolic-ref --short HEAD) -cne $Branch -or (GitAt $folder rev-parse HEAD) -ne $tip -or @(GitAt $folder status --porcelain).Count) {
        throw "Checkout changed during retirement: $folder"
    }
    $saved = @(GitAt $folder ls-files --others --ignored --exclude-standard --directory | Where-Object { $_ -ne 'AGENTS.override.md' })
    if (!$saved.Count) {
        GitAt $main worktree remove $folder
    } else {
        $archive = [IO.Path]::GetFullPath((Join-Path $project "archive/$Name"))
        if (Test-Path -LiteralPath $archive) { $archive += '-' + [guid]::NewGuid().ToString('N') }
        if ([IO.Path]::GetDirectoryName($archive) -ne (Join-Path $project 'archive')) { throw "Unexpected archive: $archive" }
        [IO.Directory]::CreateDirectory((Split-Path $archive -Parent)) | Out-Null
        [IO.Directory]::Move($folder,$archive)
        try { GitAt $main worktree remove $folder } catch { [IO.Directory]::Move($archive,$folder); throw }
        Rename-Item -LiteralPath "$archive/.git" -NewName '.retired-worktree-pointer'
        Write-Output "Preserved checkout files in $archive"
    }
}
if (GitAt $main for-each-ref '--format=%(worktreepath)' $sourceRef | Where-Object { $_ }) { throw "$Branch is checked out" }
GitAt $main update-ref -d $sourceRef $tip
if (git -C $main config --local --name-only --get-regexp ('^branch\.' + [regex]::Escape($Branch) + '\.')) {
    GitAt $main config --local --remove-section "branch.$Branch"
}
Write-FeatureHistory done
Write-Output "Retired merged branch $Branch"

# A retirement is the only automatic trigger. Keep the publishing path independent of disk scans.
if ($IsWindows -and $hasCheckout -and !(Test-Path -LiteralPath "$PSScriptRoot/.workbench/pause-disk-cleanup")) {
    try {
        $receipt = Join-Path $PSScriptRoot '.workbench/disk-cleanup.json'
        if (!(Test-Path -LiteralPath $receipt) -or
                (Get-Item -LiteralPath $receipt).LastWriteTimeUtc -le [DateTime]::UtcNow.AddDays(-7)) {
            # Do not allocate a visible console before PowerShell can hide it.
            $start = [Diagnostics.ProcessStartInfo]::new()
            $start.FileName = (Get-Command python.exe -CommandType Application | Select-Object -First 1).Source
            $start.WorkingDirectory = $PSScriptRoot
            $start.UseShellExecute = $false
            $start.CreateNoWindow = $true
            $start.RedirectStandardInput = $true
            $start.Environment['GIT_TERMINAL_PROMPT'] = '0'
            $start.Environment['GCM_INTERACTIVE'] = 'never'
            foreach ($arg in '-B','tools/workbench.py','disk','--due') { $start.ArgumentList.Add($arg) }
            $process = [Diagnostics.Process]::Start($start)
            try { $process.StandardInput.Close() } finally { $process.Dispose() }
        }
    } catch { Write-Warning "Workbench storage cleanup could not start. $_" }
}
