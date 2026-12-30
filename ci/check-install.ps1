#Requires -Version 7
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$repo = Split-Path $PSScriptRoot
$root = Join-Path ([IO.Path]::GetTempPath()) ("workbench-install-" + [guid]::NewGuid().ToString('N'))
$options = @{MinecraftRoot=$root; CodexHome="$root/codex"; InstallCodex=$true}
& "$repo/Install-MinecraftWorkspace.ps1" @options
& "$repo/Install-MinecraftWorkspace.ps1" @options -Check
Push-Location "$root/workspace"
try {
    python -B tools/workbench.py --help | Out-Null
    @'
from pathlib import Path
import json, subprocess, sys
sys.path.insert(0, "tools")
import workbench as wb
with wb.database():
    pass
page = wb.publish_dashboard(Path("tools/workbench.html").read_text(encoding="utf8"),
                            {"asOf":wb.now(), "features":[]})
assert "/*DATA*/" not in page.read_text(encoding="utf8")
requests = [dict(id=1,method="initialize",params={"protocolVersion":"2025-06-18"}),
            dict(method="notifications/initialized"), dict(id=2,method="tools/list")]
lines = "".join(json.dumps(dict(r,jsonrpc="2.0"))+"\n" for r in requests)
p = subprocess.run([sys.executable,"-B","tools/workbench.py","mcp"], input=lines, text=True,
                   capture_output=True, timeout=20, check=True)
hello, listing = map(json.loads,p.stdout.splitlines())
assert hello["result"]["protocolVersion"]
assert any(t["name"]=="minecraft_features" for t in listing["result"]["tools"])
'@ | python -B -
} finally { Pop-Location }
Write-Host "Verified clean installation in $root"
