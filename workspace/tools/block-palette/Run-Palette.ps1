[CmdletBinding()]
param(
    [Parameter(Mandatory, Position=0)][string] $Image,
    [string] $Version = '26.3',
    [string] $Jar,
    [string] $Config,
    [int[]] $Roi,
    [string] $Output,
    [string] $Cache,
    [string] $Python,
    [string] $Layout,
    [switch] $GeometryOnly,
    [string] $Geometry,
    [string] $RenderProfile,
    [string] $RenderedLibrary,
    [switch] $LegacySearch,
    [switch] $DimensionsOnly,
    [switch] $MaterialsOnly
)
$ErrorActionPreference = 'Stop'
$Image = (Resolve-Path -LiteralPath $Image).Path
$builds = Join-Path $PSScriptRoot '../../builds/block-palette'
if (!$Cache) { $Cache = Join-Path $builds $Version }
if (!$Output) {
    $label = [IO.Path]::GetFileNameWithoutExtension($Image)
    $fingerprint = (Get-FileHash -LiteralPath $Image).Hash.Substring(0, 10).ToLowerInvariant()
    $Output = Join-Path $builds "$label-$fingerprint"
}
if (!$Python) {
    $bundled = Join-Path $env:USERPROFILE '.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe'
    $Python = if (Test-Path -LiteralPath $bundled) { $bundled } else { 'python' }
}
if ($Roi -and $Roi.Count -ne 4) { throw 'Roi requires left, top, right and bottom in source pixels.' }
if (($DimensionsOnly -or $MaterialsOnly) -and ($GeometryOnly -or $LegacySearch -or $Roi)) { throw 'Choose a single fixed-grid pipeline.' }
if ($DimensionsOnly -and ($MaterialsOnly -or $RenderedLibrary -or $RenderProfile)) { throw 'Dimension measurement only consumes a grid and scene landmarks.' }
if ($Geometry -and ($Layout -or $GeometryOnly -or $LegacySearch)) { throw 'Use -Geometry on its own to reuse fixed crops.' }
if ($RenderProfile -and ($GeometryOnly -or $LegacySearch -or $Roi)) { throw 'A render profile applies to fixed-grid material matching. Supply a grid or wall layout.' }
if ($RenderedLibrary -and ($GeometryOnly -or $LegacySearch -or $Roi)) { throw 'Rendered exemplars require fixed-grid material matching.' }
if ($LegacySearch -and ($GeometryOnly -or $Layout)) { throw 'Legacy search does not use a wall layout.' }
if (!$Geometry -and !$Layout -and !$GeometryOnly -and !$LegacySearch -and !$Roi) {
    $reviewFile = Join-Path $Output 'alignment-feedback.json'
    if (Test-Path -LiteralPath $reviewFile) {
        $review = Get-Content -Raw -LiteralPath $reviewFile | ConvertFrom-Json
        if ($review.image_sha256 -eq (Get-FileHash -LiteralPath $Image).Hash) {
            $Geometry = Join-Path $Output 'geometry.json'
            if ($review.geometry_sha256 -ne (Get-FileHash -LiteralPath $Geometry).Hash) {
                throw 'The saved geometry differs from the review record. Select the intended revision with -Geometry or generate a new revision with -Layout.'
            }
        }
    }
}
if (!$Layout -and !$Geometry -and !$LegacySearch -and !$Roi) {
    $frontLayout = Join-Path $PSScriptRoot 'front-planes.json'
    $front = Get-Content -Raw -LiteralPath $frontLayout | ConvertFrom-Json
    if ((Get-FileHash -LiteralPath $Image).Hash -eq $front.image_sha256) { $Layout = $frontLayout }
    else {
        $sidecar = [IO.Path]::ChangeExtension($Image, '.planes.json')
        if (Test-Path -LiteralPath $sidecar) { $Layout = $sidecar }
    }
}
if ($GeometryOnly -and !$Layout) { throw 'Supply -Layout with the wall planes for this image.' }
if (!$Geometry -and !$Layout -and !$LegacySearch -and !$Roi) {
    throw 'Block-face analysis needs a wall layout (-Layout or an image.planes.json sidecar) or saved crops (-Geometry). Use -LegacySearch for a coarse survey.'
}
if ($Roi -and ($Layout -or $Geometry)) { throw 'A coarse ROI cannot override the fitted wall cells. Use the geometry for this image or use -Roi alone.' }
if ($Layout) {
    & $Python (Join-Path $PSScriptRoot 'geometry.py') --image $Image --layout $Layout --out $Output
    if ($LASTEXITCODE) { throw 'Geometry extraction failed.' }
    $geometry = Join-Path $Output 'geometry.json'
}
if ($Geometry -and !$MaterialsOnly -and !$GeometryOnly) {
    $dimensionLayout = $Layout
    if (!$dimensionLayout) {
        $front = Join-Path $PSScriptRoot 'front-planes.json'
        if ((Get-FileHash -LiteralPath $Image).Hash -eq (Get-Content -Raw $front | ConvertFrom-Json).image_sha256) { $dimensionLayout = $front }
        else {
            $sidecar = [IO.Path]::ChangeExtension($Image, '.planes.json')
            if (Test-Path -LiteralPath $sidecar) { $dimensionLayout = $sidecar }
        }
    }
    if ($dimensionLayout -and (Get-Content -LiteralPath $dimensionLayout -Raw | ConvertFrom-Json).dimensions) {
        if (!(Test-Path -LiteralPath $Output)) { New-Item -ItemType Directory -Path $Output | Out-Null }
        $dims = Join-Path $Output 'dimensions.json'
        & $Python (Join-Path $PSScriptRoot 'dimensions.py') --image $Image --geometry $geometry --layout $dimensionLayout --out $dims
        if ($LASTEXITCODE) { throw 'Façade dimension measurement failed.' }
        if ($DimensionsOnly) { Get-Item -LiteralPath $dims | Select-Object -ExpandProperty FullName; return }
    }
    elseif ($DimensionsOnly) { throw 'Supply a plane layout with dimension landmarks.' }
}
if ($GeometryOnly) { Get-Item -LiteralPath $geometry | Select-Object -ExpandProperty FullName; return }
$atlasArgs = @('--version', $Version, '--out', $Cache)
if ($Jar) { $atlasArgs += @('--jar', $Jar) }
& $Python (Join-Path $PSScriptRoot 'atlas.py') @atlasArgs
if ($LASTEXITCODE) { throw 'Atlas generation failed.' }
if ($Geometry) {
    $result = Join-Path $Output 'grid-matches.json'
    $fixedArgs = @('--image', $Image, '--geometry', $Geometry, '--atlas', (Join-Path $Cache 'atlas.json'), '--out', $result)
    if ($Config) { $fixedArgs += @('--config', $Config) }
    if ($RenderProfile) { $fixedArgs += @('--profile', $RenderProfile) }
    & $Python (Join-Path $PSScriptRoot 'match_grid.py') @fixedArgs
    if ($LASTEXITCODE) { throw 'Fixed-grid material matching failed.' }
    if ($RenderedLibrary) {
        $ranking = Join-Path $Output 'rendered-rankings.json'
        & $Python (Join-Path $PSScriptRoot 'lab/rendered_retrieval.py') $RenderedLibrary --geometry $Geometry --out $ranking
        if ($LASTEXITCODE) { throw 'Rendered exemplar comparison failed.' }
        Get-Item -LiteralPath $ranking | Select-Object -ExpandProperty FullName
    }
    Get-Item -LiteralPath $result | Select-Object -ExpandProperty FullName
    return
}
$matchArgs = @($Image, '--atlas', (Join-Path $Cache 'atlas.json'), '--out', $Output)
if ($Config) { $matchArgs += @('--config', $Config) }
if ($Roi) { $matchArgs += '--roi'; $matchArgs += $Roi }
& $Python (Join-Path $PSScriptRoot 'match.py') @matchArgs
if ($LASTEXITCODE) { throw 'Texture analysis failed.' }
if ($Config -and (Get-Content -Raw -LiteralPath $Config | ConvertFrom-Json).detail) {
    & $Python (Join-Path $PSScriptRoot 'detail.py') $Image --atlas (Join-Path $Cache 'atlas.json') --out $Output --config $Config
    if ($LASTEXITCODE) { throw 'Face matching failed.' }
}
Get-Item -LiteralPath (Join-Path $Output 'matches.json') | Select-Object -ExpandProperty FullName
