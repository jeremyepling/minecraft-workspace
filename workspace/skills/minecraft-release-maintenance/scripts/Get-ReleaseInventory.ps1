#Requires -Version 7
[CmdletBinding()]
param([string]$Root = 'C:\code\minecraft')
$ErrorActionPreference = 'Stop'
$manifest = Invoke-RestMethod 'https://piston-meta.mojang.com/mc/game/version_manifest_v2.json'
$fabric = ([xml](Invoke-WebRequest 'https://maven.fabricmc.net/net/fabricmc/fabric-api/fabric-api/maven-metadata.xml').Content).metadata.versioning.versions.version
$neo = ([xml](Invoke-WebRequest 'https://maven.neoforged.net/releases/net/neoforged/neoforge/maven-metadata.xml').Content).metadata.versioning.versions.version
$registry = Get-Content (Join-Path $Root 'workspace/ecosystem.json') -Raw | ConvertFrom-Json
$repos = foreach ($project in $registry.projects | Where-Object kind -eq 'mod') {
    $mod = $project.key
    $repo = Join-Path $Root $project.checkout
    $branches = @(git -C $repo for-each-ref '--format=%(refname:short)' refs/heads | Where-Object { $_ -match '^\d+\.\d+$' })
    if ($LASTEXITCODE) { throw "Cannot read branches in $repo" }
    $targets = @(Get-ChildItem "$repo/versions" -Filter '*-*' -Directory | Where-Object { Test-Path "$($_.FullName)/gradle.properties" } | ForEach-Object Name)
    [pscustomobject]@{ mod=$mod; branches=$branches; mainTargets=$targets }
}
$lines = @($repos.branches) + @($repos.mainTargets | ForEach-Object { ($_ -split '-')[0] -replace '^(\d+\.\d+).*','$1' })
$newest = @($manifest.versions | Where-Object { $_.id -match '^\d+\.\d+' } | Select-Object -First 1)[0].id
$latestLine = [regex]::Match($newest,'^\d+\.\d+').Value
$highestManaged = $lines | Sort-Object { [version]$_ } | Select-Object -Last 1
$discovered = $manifest.versions | ForEach-Object {
    if ($_.id -match '^(\d+\.\d+)' -and [version]$Matches[1] -gt [version]$highestManaged) { $Matches[1] }
}
$inventory = foreach ($line in (@($lines) + @($discovered) + @($latestLine) | Sort-Object -Unique)) {
    $versions = @($manifest.versions | Where-Object { $_.id -match ('^'+[regex]::Escape($line)+'(?:$|[.-])') })
    $selected = @($versions | Where-Object type -eq 'release')
    if ($versions.Count -and $versions[0].type -ne 'release') { $selected = @($versions[0]) + $selected }
    foreach ($entry in $selected) {
        $game = $entry.id
        $number = ($game -split '-')[0]
        $neoPrefix = if ($number -eq $line) { "$line.0." } else { "$number." }
        [pscustomobject]@{
            game=$game; type=$entry.type; released=$entry.releaseTime
            loader=(Invoke-RestMethod "https://meta.fabricmc.net/v2/versions/loader/$game")[0].loader.version
            apiCandidate=$fabric.Where({ $_.EndsWith("+$number") }) | Select-Object -Last 1
            neoCandidate=$neo.Where({ $_.StartsWith($neoPrefix) }) | Select-Object -Last 1
        }
    }
}
[pscustomobject]@{ repositories=@($repos); releases=@($inventory) } | ConvertTo-Json -Depth 5
