#Requires -Version 7.0
param(
    [string]$Workspace,
    [System.Collections.IDictionary]$Overrides,
    [switch]$RequireIntegrations,
    [switch]$Development
)

$ErrorActionPreference = 'Stop'
$registry = Get-Content -Raw -LiteralPath (Join-Path $PSScriptRoot '../../../ecosystem.json') | ConvertFrom-Json
if ($registry.schemaVersion -ne 1) { throw 'Unsupported Minecraft ecosystem registry.' }
$root = Split-Path -Parent $Workspace
$checkouts = [ordered]@{}
foreach ($project in $registry.projects) {
    if ($Development ? ($project.kind -ne 'mod') : (!$project.exports)) { continue }
    # Keep the existing -CoreDir and --core-dir aliases for FloraFauna.
    $key = if ($project.key -eq 'florafauna') { 'core' } else { $project.key }
    $checkout = $Overrides[($key.Replace('-', '') + 'Dir')]
    if (!$checkout) {
        $checkout = Join-Path $root $project.checkout
        if ($key -eq 'frenchies' -and $RequireIntegrations -and
            !(Test-Path -LiteralPath (Join-Path $checkout 'docs/optional-integrations.md'))) {
            $checkout = Join-Path $root 'frenchies/worktrees/playtest-optional-integrations'
            if (!(Test-Path -LiteralPath (Join-Path $checkout 'docs/optional-integrations.md'))) {
                throw 'Use -FrenchiesDir with a checkout that includes the optional integrations.'
            }
        }
    }
    $checkouts.Add($key, (Resolve-Path -LiteralPath $checkout).Path)
}
return $checkouts
