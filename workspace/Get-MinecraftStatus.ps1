#Requires -Version 7

<#
.SYNOPSIS
Inventory registered Minecraft worktrees, local changes and open pull requests.
.DESCRIPTION
Returns one object per worktree. MinecraftTargets comes from checkout Gradle
properties or tracked version directories. LocalOnlyCommits lists commits unreachable from
any cached remote-tracking ref. It is unknown ($null) without remote refs. No
fetch is performed. DirtyFiles uses Git's two status columns for index and
working tree, including untracked files. Open PR lookup uses the GitHub remotes
and, for an origin-only fork, its GitHub parent. PR bases are reported by GitHub.
.EXAMPLE
.\Get-MinecraftStatus.ps1 -Mod wands | Format-List
.EXAMPLE
.\Get-MinecraftStatus.ps1 -Offline | ConvertTo-Json -Depth 5
#>
[CmdletBinding()]
param(
    [ValidateSet('florafauna','hammer','builders-workshop','frenchies','minecraft-toolkit','wands','powah','ironfurnaces','brine','riverside','factory-field-guide','modpack-toolkit','workbench-private-site','minecraft-workspace')]
    [string[]]$Mod = @('florafauna','hammer','builders-workshop','frenchies','minecraft-toolkit','wands','powah','ironfurnaces','brine','riverside','factory-field-guide','modpack-toolkit','workbench-private-site','minecraft-workspace'),
    [switch]$Offline
)
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
$root = Split-Path $PSScriptRoot -Parent

function Read-Git([string]$dir) {
    $lines = & git --no-optional-locks -c core.quotepath=false -C $dir @args
    if ($LASTEXITCODE) { throw "git $($args[0]) failed in $dir" }
    $lines
}

function Get-MinecraftTargets([string]$dir) {
    if (Test-Path -LiteralPath "$dir/pack-client/shared.gradle") {
        $result = & python -B "$PSScriptRoot/tools/ecosystem.py" targets --checkout $dir
        if ($LASTEXITCODE) { throw "Failed to inspect pack targets in $dir" }
        return ($result | ConvertFrom-Json)
    }
    $properties = Join-Path $dir 'gradle.properties'
    if (Test-Path -LiteralPath $properties) {
        $value = Select-String -LiteralPath $properties -Pattern '^\s*(?:minecraft_version|mc_version)\s*=\s*([^\s#]+)' | Select-Object -First 1
        if ($value) { return $value.Matches[0].Groups[1].Value }
    }
    # Both Stonecutter and the older Architectury layout keep per-target properties.
    foreach ($file in (Read-Git $dir ls-files -- 'versions/*/gradle.properties' 'mc*/gradle.properties')) {
        if ($file -match '^versions/([^/]+)/gradle\.properties$' -or $file -match '^mc(\d[\d.]+)/gradle\.properties$') {
            $Matches[1]
        }
    }
}

function Get-GitHubName([string]$url) {
    if ($url -match '(?:^git@github\.com:|^(?:https?|ssh)://(?:git@)?github\.com/)([^/]+/[^/]+?)(?:\.git)?/?$') {
        return $Matches[1]
    }
}

function Get-OpenPulls($remotes) {
    $pulls = @()
    $errors = @()
    $repositories = @($remotes.Values | Sort-Object -Unique)
    if ($Offline) { return @{ State = 'Offline'; Pulls = @() } }
    if (!$repositories.Count) { return @{ State = 'No GitHub remote'; Pulls = @() } }
    if (!(Get-Command gh -ErrorAction SilentlyContinue)) { return @{ State = 'GitHub CLI unavailable'; Pulls = @() } }

    if ($remotes['origin'] -and !$remotes['upstream']) {
        $parent = & gh api "repos/$($remotes['origin'])" --jq '.parent.full_name // empty' 2>$null
        if ($LASTEXITCODE) { $errors += "parent of $($remotes['origin'])" }
        elseif ($parent -and $parent -notin $repositories) { $repositories += $parent }
    }
    foreach ($repo in $repositories) {
        $rows = & gh api "repos/$repo/pulls?state=open&per_page=100" --paginate --jq '.[] | [.html_url, .base.ref, .head.repo.full_name, .head.ref, .head.sha] | @tsv' 2>$null
        if ($LASTEXITCODE) { $errors += $repo; continue }
        foreach ($row in $rows) {
            $url, $base, $headRepo, $headBranch, $headSha = $row -split "`t"
            $pulls += [pscustomobject]@{ Url = $url; BaseRepository = $repo; Base = $base; HeadRepository = $headRepo; Head = $headBranch; HeadCommit = $headSha }
        }
    }
    $state = if ($errors.Count) { "Incomplete: lookup failed for $($errors -join ', ')" } else { "Checked: $($repositories -join ', ')" }
    @{ State = $state; Pulls = $pulls }
}

foreach ($name in $Mod) {
    $project = Join-Path $root $name
    $seed = if ($name -eq 'minecraft-workspace') { Join-Path $root 'workspace-config' }
            elseif ($name -in 'brine','riverside','factory-field-guide','modpack-toolkit','workbench-private-site') { $project } else { Join-Path $project 'main' }
    if (!(Test-Path -LiteralPath "$seed/.git")) {
        $seed = Get-ChildItem -LiteralPath "$project/worktrees" -Directory -ErrorAction SilentlyContinue |
            Where-Object { Test-Path -LiteralPath "$($_.FullName)/.git" } | Select-Object -First 1 -ExpandProperty FullName
    }
    if (!$seed) { Write-Warning "No checkout found for $name"; continue }

    $remotes = @{}
    foreach ($remote in (Read-Git $seed remote)) {
        $repo = Get-GitHubName (Read-Git $seed remote get-url $remote)
        if ($repo) { $remotes[$remote] = $repo }
    }
    $lookup = Get-OpenPulls $remotes
    $hasRemoteRefs = Read-Git $seed for-each-ref --count=1 '--format=%(refname)' refs/remotes
    $branches = [Collections.Generic.Dictionary[string,object]]::new([StringComparer]::Ordinal)
    foreach ($line in (Read-Git $seed for-each-ref '--format=%(refname:lstrip=2)%09%(upstream:remotename)%09%(upstream:remoteref)%09%(push:remotename)%09%(push:remoteref)' refs/heads)) {
        $local, $remote, $mergeRef, $pushRemote, $pushRef = $line -split "`t"
        $branches[$local] = @{ Remote = $remote; Merge = $mergeRef -creplace '^refs/heads/'; PushRemote = $pushRemote; Push = $pushRef -creplace '^refs/heads/' }
    }
    $records = ((Read-Git $seed worktree list --porcelain) -join "`n") -split "`n`n"
    foreach ($record in $records) {
        $fields = @{}
        foreach ($line in $record -split "`n") {
            if ($line) { $key, $value = $line -split ' ', 2; $fields[$key] = $value }
        }
        if (!$fields.worktree -or $fields.ContainsKey('bare')) { continue }
        $path = $fields.worktree
        $head = $fields.HEAD
        $branch = $fields.branch -creplace '^refs/heads/'
        $localOnly = $null
        if ($hasRemoteRefs) { $localOnly = @(Read-Git $seed log --oneline $head --not --remotes) }

        $pulls = @()
        if ($branch -and $branches.ContainsKey($branch)) {
            $tracking = $branches[$branch]
            foreach ($pr in $lookup.Pulls) {
                $tracked = $tracking.Remote -and $pr.HeadRepository -eq $remotes[$tracking.Remote] -and $pr.Head -ceq $tracking.Merge
                $pushMatch = $tracking.PushRemote -and $pr.HeadRepository -eq $remotes[$tracking.PushRemote] -and $pr.Head -ceq ($tracking.Push ? $tracking.Push : $branch)
                $fromOrigin = !$tracking.PushRemote -and !$tracking.Remote -and $remotes['origin'] -and $pr.HeadRepository -eq $remotes['origin'] -and $pr.Head -ceq $branch
                # A contribution may be pushed through a fork that has no local remote.
                $exactTip = $pr.Head -ceq $branch -and $pr.HeadCommit -eq $head
                if ($tracked -or $pushMatch -or $fromOrigin -or $exactTip) { $pulls += $pr }
            }
        }
        $targets = @()
        $dirty = $null
        $worktreeState = if (Test-Path -LiteralPath "$path/.git") { 'Present' } else { 'Unavailable' }
        if ($worktreeState -eq 'Present') {
            $targets = @(Get-MinecraftTargets $path)
            $dirty = @(Read-Git $path status --porcelain=v1 --untracked-files=all)
        }
        [pscustomobject]@{
            Mod = $name; Worktree = $path; WorktreeState = $worktreeState
            Branch = $branch ? $branch : '(detached)'; Commit = $head
            MinecraftTargets = $name -eq 'minecraft-toolkit' ? 'Independent' : ($targets.Count ? $targets : 'Unknown')
            LocalOnlyCommits = $localOnly; DirtyFiles = $dirty
            PullRequestLookup = $lookup.State; OpenPullRequests = $pulls
        }
    }
}
