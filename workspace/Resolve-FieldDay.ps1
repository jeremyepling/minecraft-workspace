#Requires -Version 7
# Resolve an existing closed folder or extract a matching baseline into a private directory.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Target,
    [Parameter(Mandatory)][ValidateSet('fabric','neoforge')][string]$Loader,
    [Parameter(Mandatory)][string[]]$Mods,
    [string]$SourceWorld,
    [Parameter(Mandatory)][string]$Destination
)
$ErrorActionPreference = 'Stop'
$ids = @($Mods | Sort-Object -Unique)
if ($Target -notmatch '^\d+(\.\d+){1,2}$' -or ($ids | Where-Object { $_ -cnotmatch '^[a-z0-9_]+$' })) {
    throw 'Expected a Minecraft version and lowercase mod IDs.'
}
if (!$SourceWorld) {
    $SourceWorld = Join-Path $PSScriptRoot "manual-playtests/frenchies-field-day/Base-$Target-$Loader-$($ids -join '+').zip"
    if (!(Test-Path -LiteralPath $SourceWorld -PathType Leaf)) { return }
}
$source = Get-Item -LiteralPath $SourceWorld
if ($source.PSIsContainer) {
    if (!(Test-Path -LiteralPath (Join-Path $source.FullName 'level.dat') -PathType Leaf)) {
        throw "Missing level.dat in $SourceWorld"
    }
    return $source.FullName
}
$copy = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Destination)
python -B "$PSScriptRoot/tools/playtest/world_recipe.py" $source.FullName $copy --minecraft $Target --loader $Loader --mods @ids
if ($LASTEXITCODE) { throw "Cannot use $SourceWorld with $Target $Loader and $ids" }
return $copy
