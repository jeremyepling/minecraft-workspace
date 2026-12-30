"""Match a running Windows client to a profile without exposing launch arguments."""
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import subprocess


# Keep tokens, user properties and the rest of the launch command in the probe.
# An unreadable Java process or an unrecognized javaw remains a possible client.
_PROBE = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
Get-CimInstance Win32_Process -Filter "Name='javaw.exe' OR Name='java.exe'" | ForEach-Object {
    $line = $_.CommandLine
    $directory = $null
    if ($line -match '(?:^|\s)"?--gameDir"?(?:=|\s+)(?:"([^"]+)"|(\S+))') {
        $directory = $Matches[1] + $Matches[2]
    } elseif ($line -match 'org\.gradle\.|GradleWrapperMain|net\.minecraft\.server\.Main|fabricmc\.loader\.\S*server|--launchTarget[ =]+[\w.-]*server|server\.jar(?:\s|"|$)') {
        return
    } elseif ($line -and $_.Name -eq 'java.exe' -and $line -notmatch 'minecraft|fabricmc|neoforge|modlauncher|bootstraplauncher|quiltmc|@') {
        return
    }
    [PSCustomObject]@{
        pid = $_.ProcessId
        started = ([DateTimeOffset]$_.CreationDate).ToUnixTimeSeconds()
        directory = $directory
    } | ConvertTo-Json -Compress
}
"""


def clients():
    exe = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    result = subprocess.run([exe, "-NoProfile", "-NonInteractive", "-Command", _PROBE],
                            creationflags=subprocess.CREATE_NO_WINDOW, timeout=15,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True)
    return [json.loads(line) for line in result.stdout.decode("utf-8-sig").splitlines() if line]


def launcher_sessions(profile):
    # Modrinth's profiles directory can be a junction. Its DB stays in AppData.
    roots = [profile.parent, Path.home() / "AppData/Roaming/ModrinthApp/profiles"]
    if os.environ.get("MODRINTH_HOME"):
        roots.insert(0, Path(os.environ["MODRINTH_HOME"]) / "profiles")
    if os.environ.get("APPDATA"):
        roots.append(Path(os.environ["APPDATA"]) / "ModrinthApp/profiles")
    for root in roots:
        database = root.parent / "app.db"
        if root.name != "profiles" or not database.is_file() or root.resolve() != profile.parent.resolve():
            continue
        with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
            for pid, start, name in db.execute("""SELECT p.pid, p.start_time, i.path
                    FROM processes p JOIN instances i ON p.instance_id=i.id"""):
                if not name or Path(name).name != name:
                    continue
                start = int(start)
                yield int(pid), start // 1000 if start >= 10**12 else start, (root / name).resolve()
        return


def busy(profile):
    """Only known other clients can be ignored. Unknown identity means defer."""
    if os.name != "nt":
        return False
    try:
        return matches(Path(profile), clients())
    except (OSError, subprocess.SubprocessError, sqlite3.Error, KeyError, ValueError, TypeError, RuntimeError):
        return True


def matches(profile, processes):
    target = profile.resolve()
    sessions = None
    for process in processes:
        directory = process["directory"]
        if directory and Path(directory).is_absolute():
            if Path(directory).resolve() == target:
                return True
            continue
        if sessions is None:
            sessions = list(launcher_sessions(profile))
        paths = {path for pid, start, path in sessions
                 if pid == process["pid"] and abs(start - process["started"]) <= 1}
        if len(paths) != 1 or target in paths:
            return True
    return False
