"""Wake the scheduled Riverside verifier once a successful local main build is published."""

import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

WORKSPACE = Path(__file__).resolve().parents[2]
MAIN = 'refs/heads/main'
REF_CHECK_SECONDS = 15
WAIT_SECONDS = 15 * 60
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
WAKE_TASK = r'''
$ErrorActionPreference = 'Stop'
$task = Get-ScheduledTask -TaskName 'Minecraft Workbench - Riverside gameplay updates' -TaskPath '\' -ErrorAction SilentlyContinue
if (!$task -or $task.State -eq 'Disabled' -or @($task.Actions).Count -ne 1 -or
    $task.Actions[0].WorkingDirectory -ne $env:RIVERSIDE_WAKE_WORKSPACE) { exit 2 }
if ($task.State -ne 'Ready') { exit 1 }
$task | Start-ScheduledTask
'''


def git(checkout, *args):
    return subprocess.check_output(
        ['git', '--no-optional-locks', '-C', str(checkout), *args], timeout=15, creationflags=NO_WINDOW,
        stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        env=dict(os.environ, GIT_TERMINAL_PROMPT='0', GCM_INTERACTIVE='never'),
    ).decode().strip()


def built_main(checkout, key, revision):
    if not re.fullmatch(r'[a-f0-9]{40}', revision):
        return None
    projects = json.loads((WORKSPACE / 'ecosystem.json').read_bytes())['projects']
    project = next((item for item in projects if item['key'] == key), None)
    if not project or (project['kind'] != 'mod' and not project.get('riversidePromotion')) or not project['profiles'] or project['branch'] != 'main':
        return None
    if checkout.resolve() != (WORKSPACE.parent / project['checkout']).resolve():
        return None
    repository = project['repository']
    if not re.fullmatch(r'jeremyepling/[a-z0-9-]+', repository):
        return None
    remote = f'https://github.com/{repository}.git'
    status = git(checkout, 'status', '--porcelain=v2', '--branch', '--untracked-files=normal').splitlines()
    if (f'# branch.oid {revision}' in status and '# branch.head main' in status
            and all(line.startswith('# ') for line in status)
            and git(checkout, 'remote', 'get-url', 'origin') == remote):
        return remote
    return None


def start_task():
    shell = Path(os.environ['SystemRoot']) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
    return subprocess.run(
        [str(shell), '-NoProfile', '-NonInteractive', '-Command', WAKE_TASK],
        timeout=15, creationflags=NO_WINDOW,
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        env=dict(os.environ, RIVERSIDE_WAKE_WORKSPACE=str(WORKSPACE)),
    ).returncode


def wait_for_publication(checkout, remote, revision, home, signal=None):
    deadline = time.monotonic() + WAIT_SECONDS
    expected = f'{revision}\t{MAIN}'
    while time.monotonic() < deadline and not (home / 'Pause.txt').exists():
        try:
            # Check the actual remote every time, including after the scheduler was busy.
            if git(checkout, 'ls-remote', '--exit-code', '--refs', remote, MAIN) == expected:
                if signal and not (signal / 'published').exists():
                    (signal / 'published').touch()
                # The task ignores overlapping starts. A Ready task may start in the
                # meantime, but any such run begins after this revision was visible.
                if start_task() in (0, 2):
                    return
        except (OSError, subprocess.SubprocessError):
            pass  # A temporary GitHub or scheduler problem can clear before the fallback.
        time.sleep(REF_CHECK_SECONDS)


def main():
    checkout, key, revision = sys.argv[1:]
    if not os.environ.get('LOCALAPPDATA'):
        return
    try:
        remote = built_main(Path(checkout), key, revision)
        if remote:
            home = Path(os.environ['LOCALAPPDATA']) / 'Riverside'
            signals = home / 'gameplay-updates' / 'publishing'
            signals.mkdir(parents=True, exist_ok=True)
            # A short-lived hint, never evidence of publication or a passing build.
            with tempfile.TemporaryDirectory(dir=signals, prefix=f'{key}.{revision}.{os.getpid()}.') as folder:
                wait_for_publication(Path(checkout), remote, revision, home, Path(folder))
    except (OSError, ValueError, subprocess.SubprocessError):
        pass  # The scheduled watcher will still check the published versions.


if __name__ == '__main__':
    main()
