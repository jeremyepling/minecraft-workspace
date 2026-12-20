"""Reuse only a full, successful PR run of the caller on the tree now on main."""
import json
import os
from pathlib import Path
import re
import subprocess

SHA = re.compile("[a-f0-9]{40}")


def get(path):
    result = subprocess.run(["gh", "api", path], check=True, capture_output=True, timeout=12)
    return json.loads(result.stdout)


def verified_run(event, repo, workflow_ref, api=get):
    if (event.get("ref") != "refs/heads/main" or event.get("created")
            or event.get("deleted") or event.get("forced")):
        return None
    before, after = event["before"], event["after"]
    if not all(SHA.fullmatch(x) for x in (before, after)):
        return None
    workflow = re.fullmatch(re.escape(repo) + r"/\.github/workflows/([-\w.]+\.ya?ml)@refs/heads/main",
                            workflow_ref)
    if not workflow:
        return None
    path = f"repos/{repo}"
    for pr in api(f"{path}/commits/{after}/pulls"):
        if not (pr.get("merged_at") and pr["base"]["ref"] == "main"
                and pr["merge_commit_sha"] == after and pr["head"]["repo"]["full_name"] == repo):
            continue
        head = pr["head"]["sha"]
        if not SHA.fullmatch(head):
            continue
        # Workflow runs for pull_request are indexed by the source head. Their title
        # records github.sha, the synthetic merge commit that checkout actually used.
        runs = api(f"{path}/actions/workflows/{workflow[1]}/runs?event=pull_request&head_sha={head}")
        for run in sorted(runs["workflow_runs"], key=lambda r: r["id"], reverse=True):
            if not (run["event"] == "pull_request" and run["head_sha"] == head
                    and run["head_repository"]["full_name"] == repo):
                continue
            title = re.fullmatch(rf"Full PR #{pr['number']} ([0-9a-f]{{40}})", run["display_title"])
            if not title or run["status"] != "completed" or run["conclusion"] != "success":
                return None
            tested = api(f"{path}/git/commits/{title[1]}")
            if [parent["sha"] for parent in tested["parents"]] != [before, head]:
                return None
            landed = api(f"{path}/git/commits/{after}")
            tree = tested["tree"]["sha"]
            if SHA.fullmatch(tree) and tree == landed["tree"]["sha"]:
                return run["id"]
            return None
    return None


def main():
    verified = None
    try:
        if os.environ["GITHUB_EVENT_NAME"] == "push" and os.environ["GITHUB_RUN_ATTEMPT"] == "1":
            event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_bytes())
            if event["after"] == os.environ["GITHUB_SHA"]:
                verified = verified_run(event, os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_WORKFLOW_REF"])
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        print(f"::notice::Cannot verify earlier checks ({type(exc).__name__}). Running the matrix.")
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf8") as output:
        print("verified=" + ("true" if verified else "false"), file=output)
    if verified:
        url = f"{os.environ['GITHUB_SERVER_URL']}/{os.environ['GITHUB_REPOSITORY']}/actions/runs/{verified}"
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf8") as summary:
            print(f"[Full PR checks passed]({url}) on the identical Git tree. Artifacts belong to that run.", file=summary)
    else:
        print("Running checks for this push.")


if __name__ == "__main__":
    main()
