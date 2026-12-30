"""Isolate clean Gradle inputs for direct four-mod checks, preserving in-progress edits."""
import argparse
import json
from pathlib import Path
import subprocess
import uuid

import ecosystem
import workbench as wb
from workbench_integrations import archive_combined
from workbench_private_checkouts import private_checkouts


PARAMETERS = {"florafauna": "-CoreDir", "builders-workshop": "-WorkshopDir",
              "hammer": "-HammerDir", "frenchies": "-FrenchiesDir"}


def clean_revision(path):
    revision = ecosystem.git(path, "rev-parse", "HEAD")
    if not ecosystem.git(path, "status", "--porcelain", "--untracked-files=normal"):
        return revision
    return None


def launch(paths, task, target, loader, options):
    # A developer's runClient save and GameTest outputs stay in the requested core.
    # The scripted runner owns disposable saves, so it can also isolate a clean core.
    scripted = task == "testIntegrations"
    revisions = {}
    for mod, source in paths.items():
        if mod != "florafauna" or scripted:
            if revision := clean_revision(source):
                revisions[mod] = revision
    attempt = uuid.uuid4().hex
    originals = {m: paths[m] for m in revisions}
    with private_checkouts(originals, revisions, attempt) as staged:
        selected = paths | staged
        def verify():
            for mod, source in originals.items():
                if clean_revision(source) != revisions[mod]:
                    raise ValueError(f"{mod} changed during staging or gameplay. Repeat the check.")

        verify()
        if scripted:
            work = wb.DATA / "integrations" / attempt
            work.mkdir(parents=True)
            evidence = work / "result.json"
            print(f"Scripted integration evidence directory: {work}", flush=True)
            runner = selected["florafauna"] / "scripts/test_integrations.ps1"
            arguments = ["-Workspace", str(wb.HOME), "-EvidencePath", str(evidence)]
        else:
            runner = wb.HOME / "Invoke-ModSet.ps1"
            arguments = ["-Task", task, "-UseSourceCheckouts"]
        for key, path in selected.items():
            arguments.extend([PARAMETERS[key], str(path)])
        subprocess.run(["pwsh", "-NoProfile", "-NonInteractive", "-File", str(runner),
                        "-Target", target, "-Loader", loader, *arguments, *options], check=True)
        verify()
        if scripted:
            receipt = json.loads(evidence.read_text(encoding="utf-8-sig"))
            if receipt["status"] != "passed" or (receipt["minecraft"], receipt["loader"]) != (target, loader):
                raise ValueError("Expected passing evidence from the requested target")
            receipt["stagedRevisions"] = revisions
            print("Scripted integration logs:", archive_combined(evidence, receipt, selected))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", choices=["runClient", "runGameTestServer", "testIntegrations"])
    parser.add_argument("target")
    parser.add_argument("loader")
    for key in PARAMETERS:
        parser.add_argument(key, type=Path)
    parser.add_argument("options", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    launch({k: vars(args)[k] for k in PARAMETERS}, args.task, args.target, args.loader, args.options)
