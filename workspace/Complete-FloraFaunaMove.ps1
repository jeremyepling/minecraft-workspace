#Requires -Version 7
# Finish moving the physical checkout once Windows releases its directory handle.
$ErrorActionPreference = 'Stop'
$old = 'C:\code\florafauna-workspace\florafauna'
$project = 'C:\code\minecraft\florafauna'
$main = Join-Path $project 'main'
$stage = Join-Path $project '.main-relocation'
$link = Get-Item -LiteralPath $main -Force
if (!$link.LinkType -and (Get-Item -LiteralPath $old).Target -eq $main) { Write-Output 'Move already complete.'; return }
if ($link.LinkType -ne 'Junction' -or $link.Target -ne $old -or (Get-Item -LiteralPath $old).LinkType -or (Test-Path -LiteralPath $stage)) { throw 'Unexpected directory layout.' }
if ((Resolve-Path -LiteralPath $old).Path -ne $old -or [IO.Path]::GetDirectoryName($stage) -ne $project -or [IO.Path]::GetDirectoryName($main) -ne $project) { throw 'Unexpected paths.' }
# A sharing violation leaves the original directory and both entry points intact.
[IO.Directory]::Move($old,$stage)
try {
    [IO.Directory]::Delete($main)
    [IO.Directory]::Move($stage,$main)
} catch {
    [IO.Directory]::Move($stage,$old)
    if (!(Test-Path -LiteralPath $main)) { New-Item -ItemType Junction -Path $main -Target $old | Out-Null }
    throw
}
New-Item -ItemType Junction -Path $old -Target $main | Out-Null
git -C $main worktree repair
if ($LASTEXITCODE) { throw 'Git worktree repair failed.' }
git -C $main worktree list
if ($LASTEXITCODE) { throw 'Cannot read the relocated checkouts.' }
