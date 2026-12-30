"""Combined client checkouts. Provider checks run in their own pinned source checkout."""
from contextlib import contextmanager, ExitStack
import shutil
import subprocess

import ecosystem
import workbench as wb


@contextmanager
def private_checkouts(paths, revisions, attempt):
    """Detached git worktrees give each combined launch its own Gradle and client outputs."""
    local = {}
    with ExitStack() as stack:
        for mod, source in paths.items():
            root = wb.HOME.parent / mod / "worktrees"
            target = root / ("wb-" + attempt[:12])
            root.mkdir(parents=True, exist_ok=True)
            # Loom's generated Maven paths exceed MAX_PATH on Windows. Without this
            # Git can unregister the worktree while leaving its entire directory behind.
            git = ["git", "-c", "core.longpaths=true", "-C", str(source), "worktree"]
            subprocess.run([*git, "add", "--quiet", "--detach", str(target), revisions[mod]],
                           check=True, capture_output=True)
            # Git refuses dirty worktrees. Never force removal or touch a pre-existing path.
            stack.callback(subprocess.run, [*git, "remove", str(target)], check=True, capture_output=True)
            if ecosystem.git(target, "rev-parse", "HEAD") != revisions[mod]:
                raise ValueError("Unexpected integration revision for " + mod)
            local[mod] = target
        try:
            yield local
        except Exception:
            # The outer launch log contains paths inside disposable checkouts. Preserve the
            # underlying failed phase logs as well, even when the runner produced no JSON.
            for mod, root in local.items():
                for pattern in (".tmp/world-playtests/*/*/*.log", "versions/*/.tmp/world-playtests/*/*/*.log"):
                    for source in root.glob(pattern):
                        if source.is_file() and source.resolve().is_relative_to(root.resolve()):
                            saved = wb.DATA / "integrations" / attempt / "failure" / mod / source.relative_to(root)
                            saved.parent.mkdir(parents=True, exist_ok=True)
                            shutil.copyfile(source, saved)
            raise
