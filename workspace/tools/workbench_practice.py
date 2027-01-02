"""Prepare, plan and verify local Practice Worlds. Rendering never calls the updater."""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import re
import secrets
import tempfile

import ecosystem
import practice_build as builds
import practice_plan as plans
import practice_profiles as profiles
import practice_riverside as riverside
from playtest import sync_jar, world_recipe
import workbench as wb
import workbench_playtest as pt
import workbench_queue as queue

TARGET = pt.TARGET
require = pt.require
WAIT = plans.WAIT
REFRESH = "World inputs changed. Run Practice Worlds upkeep after closing Minecraft."


latest = plans.latest


def jobs(mod, branch, revision, target=TARGET):
    with wb.database(True) as con:
        if branch == "main":
            return plans.main_attempt(wb.parity_data(con), mod, revision, target)
        return next((j for j in wb.queue_rows(con) if j["kind"] == "parity" and j["mod"] == mod
                     and j["spec"]["branch"] == branch and j["spec"]["revision"] == revision
                     and not j["spec"]["dirty"] and target in j["spec"]["targets"]
                     and j["state"] != "CANCELLED"), None)


def checked(job, target=TARGET):
    require(job and job["state"] == "PASS" and job.get("artifacts", {}).get(target), WAIT)
    spec = job["spec"]
    require(spec["mod"] in plans.MODS and plans.MODS[spec["mod"]] == spec["modId"]
            and not spec["dirty"] and job["kind"] == "parity", WAIT)
    revision = spec["revision"]
    if spec["branch"] == "main":
        root = Path(spec["checkout"])
        revision = ecosystem.git(root, "rev-parse", "origin/main")
    # Recheck the clean published checkout and all original build inputs. The source
    # job below must be the nearest attempt for this target, even after prose edits.
    queue.assert_pinned(dict(spec, revision=revision))
    if target == TARGET and spec["branch"].startswith("feature/"):
        if job.get("buildPin"):
            import workbench_pilot as pilot
            require(pilot.identity(pilot.pins(spec)) == job["buildPin"], WAIT)
        with wb.database(True) as con:
            row = dict(spec, source=job["id"], digest=job["artifacts"][target]["sha512"])
            require(plans.current_build(list(wb.queue_rows(con)), wb.history(con), row), WAIT)
    else:
        current = jobs(spec["mod"], spec["branch"], revision, target)
        require(current and current["id"] == job["id"] and current["state"] == "PASS", WAIT)
    return job


def context(row):
    mod = row["mod"]
    with wb.database(True) as con:
        job = queue.lookup(con, row["source"])
    checked(job)
    spec = job["spec"]
    artifact = job["artifacts"][TARGET]
    require((spec["mod"], spec["branch"], spec["revision"], artifact["name"], artifact["sha512"]) ==
            (mod, row["branch"], row["revision"], row["jar"], row["digest"]), pt.STALE)
    if row["branch"] != "main":
        feature = pt.tracked(mod, row["branch"])
        require(feature and feature["id"] == row["feature"] and feature["stage"] in ("active", "review", "decision"),
                pt.EXPIRED)
    adapter = Path(spec["checkout"]) if mod == "frenchies" else None
    require(row["generator"] == builds.generator(spec["modId"], adapter) and pt.instance()[1] == row["loader"], REFRESH)
    return spec["modId"]


def visit(row, *, launch=False, archive=None):
    if row.get("pack"):
        return riverside.visit(row, launch=launch)
    mod_id = context(row)
    with profiles.db() as con:
        profile, key = profiles.instance(con, row)
        profiles.check_options(con, key)
    with sync_jar.profile_lock(profile), ExitStack() as held:
        pending = profiles.idle(profile)
        profiles.check_jars(profile, {row["jar"]: row["digest"]}, "sha512", held)
        world = profile / "saves" / f"Workbench-{mod_id}-{row['identity'][:16]}"
        if archive and not world.exists():
            require(not launch, pt.EXPIRED)
            with tempfile.TemporaryDirectory(dir=pending.parent) as stage:
                copy = Path(stage) / "world"
                world_recipe.copy_world(archive, copy, pt.GAME, pt.LOADER, [mod_id])
                profiles.world_files(copy)
                require(pt.fingerprint(json.loads((copy / "world-recipe.json").read_bytes())) == row["recipe"]
                        and profiles.packs(copy) == row["packs"], pt.SAVE)
                with (copy / ".workbench").open("x") as marker:
                    marker.write(row["identity"])
                copy.rename(world)
        profiles.world_files(world)
        require((world / ".workbench").read_text() == row["identity"]
                and pt.fingerprint(json.loads((world / "world-recipe.json").read_bytes())) == row["recipe"]
                and profiles.packs(world) == row["packs"], pt.SAVE)
        with profiles.db() as con:
            require(profiles.instance(con, row) == (profile, key), pt.STALE)
        if launch:
            context(row)
            require(lookup(row["id"]) == row, pt.EXPIRED)
        return profiles.quick_play(key, world, pending, launch)


def lookup(token):
    require(re.fullmatch("[a-f0-9]{32}", token), pt.EXPIRED)
    with wb.database(True) as con:
        rows = [*latest(con, "practice").values(), *wb.playtest_reviews(con).values()]
        row = next((r for r in rows if r["id"] == token and r.get("isolated")), None)
        if row and row["branch"] == "main":
            require(latest(con, "practice-status").get(row["mod"], {}).get("state") != "Blocked", REFRESH)
        elif row:
            require(not any(r["review"] == token for r in wb.rows(con, "practice-review-blocked")), pt.EXPIRED)
    require(row, pt.EXPIRED)
    return row


def enroll(row, *, replacing=None):
    kind = "practice" if row["branch"] == "main" else "playtest"
    row = dict(row, isolated=True)
    with wb.receipt_write() as con:
        previous = (latest(con, kind).get(row["mod"]) if kind == "practice" else
                    wb.playtest_reviews(con).get(row["feature"]))
        if replacing:
            require(previous and previous["id"] == replacing, pt.EXPIRED)
        blocked = previous and kind == "playtest" and any(
            r["review"] == previous["id"] for r in wb.rows(con, "practice-review-blocked"))
        if previous and not blocked and {k: v for k, v in previous.items() if k not in ("id", "stamp")} == row:
            return previous
        stamp = wb.now()
        key = wb.append(con, kind, stamp, row, key=secrets.token_hex(16))
        return dict(row, id=key, stamp=stamp)


def prepare(job, *, ask=None, exercise=None, archive=None, runtime=None, required=False, replacing=None):
    checked(job)
    spec, artifact = job["spec"], job["artifacts"][TARGET]
    mod, branch, revision = spec["mod"], spec["branch"], spec["revision"]
    feature = branch != "main"
    previous = pt.tracked(mod, branch) if feature else None
    if feature:
        require(ask and ask.strip() and previous and previous["stage"] in ("active", "review", "decision"),
                pt.EXPIRED)
        require(not replacing or previous["id"] == replacing["feature"], pt.EXPIRED)
        if required:
            require(previous["stage"] != "decision", "Resolve the outstanding decision before requesting approval.")
    exercise = plans.choose(mod, ask or "", (previous or {}).get("title", ""), exercise)
    mod_id, checkout = spec["modId"], Path(spec["checkout"])
    gen = builds.generator(mod_id, checkout if mod == "frenchies" else None)
    _, version = pt.instance()
    jar = builds.verified_jar(artifact, mod_id, TARGET)
    archive = archive or builds.archive(job, TARGET, version, exercise, runtime)
    recipe = builds.check(archive, mod_id, artifact, TARGET, version, exercise)
    if mod == "frenchies":
        require(json.loads((checkout / "scripts/field_day/stations.json").read_bytes())["checks"] == recipe["checks"],
                REFRESH)
    station = next(s for s in recipe["practice"]["stations"] if s["id"] == exercise)
    with tempfile.TemporaryDirectory() as scratch:
        copy = Path(scratch) / "world"
        world_recipe.copy_world(archive, copy, pt.GAME, pt.LOADER, [mod_id])
        profiles.world_files(copy)
        packs = profiles.packs(copy)
    row = dict(mod=mod, branch=branch, revision=revision, source=job["id"], name=recipe["name"],
               loader=version, jar=artifact["name"], digest=artifact["sha512"], recipe=pt.fingerprint(recipe),
               exercise=exercise, station=station["title"], spawn=recipe["spawn"], packs=packs,
               generator=gen, barrel=None)
    if not feature and archive.parent.parent == wb.DATA / "baselines" / mod_id:
        row["cacheKey"] = archive.parent.name
    row["identity"] = pt.fingerprint([profiles.identity(row), revision, row["recipe"], packs, gen])
    title = profiles.display_name(row)
    checked(job)
    require(pt.instance()[1] == version, REFRESH)
    row["instance"] = profiles.register(row, jar, title)
    if feature:
        require((pt.tracked(mod, branch) or {}).get("id") == previous["id"], pt.EXPIRED)
        # Invitations belong to the enrollment. Never manufacture a request while preparing a world.
        if required:
            if (previous["stage"], previous.get("ask"), previous.get("tip")) != ("review", ask, revision):
                previous = wb.track(mod, branch, stage="review", ask=ask, tip=revision, expected_event=previous["id"],
                                    defer_notice=True)
        row.update(feature=previous["id"], goal=ask, intent="required" if required else "optional")
    visit(row, archive=archive)
    return enroll(row, replacing=replacing and replacing["id"])


def handoff(source, ask, archive=None, runtime=None, exercise=None, *, required=False):
    with wb.database(True) as con:
        job = queue.lookup(con, source)
    require(job["spec"]["branch"].startswith("feature/") and ask.strip(), pt.EXPIRED)
    pt.register()
    row = prepare(job, ask=ask, archive=archive, runtime=runtime, exercise=exercise, required=required)
    uri = pt.SCHEME + "://playtest/" + row["id"]
    try:
        world = pt.open_review(uri, launch=False)
        result = wb.dashboard()
        require(f'"key": "{row["id"]}"' in Path(result["path"]).read_text(encoding="utf-8"),
                "The Playtest button is missing. Check the current review and refresh the handoff.")
    except Exception as error:
        if not busy(error):
            block_review(row, error)
        raise
    wb.notify("playtest", review=row)
    return uri, world


def block_review(review, error):
    with wb.receipt_write() as con:
        wb.append(con, "practice-review-blocked", wb.now(), dict(review=review["id"], reason=describe(error)))


def status(mod, state, reason="", **updates):
    with wb.receipt_write() as con:
        wb.append(con, "practice-status", wb.now(), dict(mod=mod, state=state, reason=reason, **updates))


def describe(error):
    if isinstance(error, pt.Refused):
        return str(error)
    if isinstance(error, PermissionError):
        return "The world or profile is busy. Close Minecraft, then retry."
    return f"Preparation failed ({type(error).__name__}). Check the local practice log and retry."


def matrix():
    targets = json.loads(builds.field_day.LAYOUT.read_bytes())["targets"]
    rows = {}
    for game, config in targets.items():
        for loader in ("neoforge", "fabric"):
            target = game + "-" + loader
            version = config[loader]
            if target == TARGET:
                version = pt.instance()[1]
            if target == builds.FABRIC:
                base = wb.HOME / "manual-playtests/frenchies-field-day/fabric/libraries/net/fabricmc/fabric-loader"
                jars = list(base.glob("*/fabric-loader-*.jar"))
                if len(jars) == 1:
                    version = jars[0].parent.name
            rows[target] = dict(version=version, configured=bool(builds.runtime(target, version)))
    return rows


def upkeep(mod, targets, allow_build=False):
    if mod == "riverside":
        row = enroll(riverside.visit(prepare=True))
        visit(row)
        status(mod, "Ready")
        return row
    spec = queue.build_spec(mod, "main", "Full", True)
    require(not spec["dirty"] and ecosystem.git(Path(spec["checkout"]), "rev-parse", "origin/main")
            == spec["revision"], WAIT)
    job = jobs(mod, "main", spec["revision"])
    # A clean Iterate build can cover the launcher but leave other configured servers without
    # artifacts. Fill missing targets once. Never mask a failed or still-running attempt.
    if allow_build and (not job or job["state"] == "PASS"):
        extras = [jobs(mod, "main", spec["revision"], target) for target, info in targets.items()
                  if info["configured"] and target in spec["targets"] and target != TARGET
                  and (not job or target not in job["spec"]["targets"])]
        if (not job or None in extras) and all(not j or j["state"] == "PASS" for j in extras):
            queue.run(build=spec)
            job = jobs(mod, "main", spec["revision"])
    checked(job)
    builds.trusted_adapter(job["spec"])
    row = prepare(job)
    coverage = {TARGET: "Ready"}
    status(mod, "Ready", targets=coverage)
    for target, info in targets.items():
        if target == TARGET or not info["configured"]:
            continue
        try:
            source = checked(jobs(mod, "main", spec["revision"], target), target)
            builds.archive(source, target, info["version"], plans.choose(mod, ""))
            coverage[target] = "Ready"
        except Exception as error:
            print(mod, target, repr(error), flush=True)
            coverage[target] = describe(error)
    status(mod, "Ready", targets=coverage)
    return row


def busy(error):
    return isinstance(error, PermissionError) or isinstance(error, pt.Refused) and str(error) == pt.BUSY


def refresh_review(review, feature):
    # A verified feature adapter can differ from main. Recheck the enrolled world without
    # running that adapter. Only a rebuild needs permission to execute generator code.
    try:
        visit(lookup(review["id"]))
        return
    except pt.Refused as error:
        if busy(error):
            raise
    job = checked(jobs(review["mod"], review["branch"], review["revision"]))
    builds.trusted_adapter(job["spec"])
    prepare(job, ask=review.get("goal") or feature.get("legacyGoal") or feature.get("ask"), exercise=review["exercise"],
            replacing=review, required=review.get("intent") == "required")


def catch_up(selection, *, scheduled=False):
    # Serialize the updater, but keep all independent dashboard reads and URI checks available.
    with queue.exclusive(wb.DATA / "practice.lock") as owner:
        if not owner:
            return
        pt.register()
        targets = matrix()
        with wb.receipt_write() as con:
            wb.append(con, "practice-runtimes", wb.now(), dict(targets=targets))
            previous = latest(con, "practice-status")
            reviews = list(wb.playtest_reviews(con).values())
        if scheduled:
            selection = sorted(selection, key=lambda m: previous.get(m, {}).get("stamp", ""))[:1]
        errors = []
        for mod in selection:
            last = previous.get(mod, {})
            blocked = last.get("state") == "Blocked"
            if not blocked:
                status(mod, "Updating", "Checking the installed build and world.", targets=last.get("targets", {}))
            try:
                row = upkeep(mod, targets, allow_build=True)
                print(mod, row["revision"], pt.SCHEME + "://practice/" + row["id"], flush=True)
            except Exception as error:
                if busy(error) and not blocked:
                    status(mod, "Deferred", describe(error), targets=last.get("targets", {}))
                else:
                    status(mod, "Blocked", describe(error))
                print(mod, repr(error), flush=True)
                errors.append(mod)
        # Only already authorized, enrolled review requests can be refreshed automatically.
        # Never evaluate feature checkout scripts in the background.
        for review in reviews:
            mod = review["mod"]
            if mod not in selection or not review.get("isolated"):
                continue
            feature = pt.tracked(mod, review["branch"])
            if not feature or feature["id"] != review["feature"] or feature["stage"] not in ("active", "review", "decision"):
                continue
            try:
                refresh_review(review, feature)
            except Exception as error:
                print("Review", mod, describe(error), flush=True)
                if busy(error):
                    continue
                block_review(review, error)
        wb.dashboard()
        if errors and not scheduled:
            raise SystemExit("Blocked practice environments: " + ", ".join(errors))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="action", required=True)
    refresh = commands.add_parser("refresh")
    refresh.add_argument("--mod", choices=[*plans.MODS, "riverside"])
    refresh.add_argument("--scheduled", action="store_true")
    commands.add_parser("plan")
    draft = commands.add_parser("draft")
    draft.add_argument("mod", choices=plans.MODS)
    draft.add_argument("branch")
    record = commands.add_parser("record")
    record.add_argument("mod", choices=plans.MODS)
    record.add_argument("station")
    record.add_argument("result", choices=("pass", "fail"))
    record.add_argument("--revision", required=True)
    record.add_argument("--note", required=True)
    record.add_argument("--world", required=True, help="World identity shown with the station")
    args = cli.parse_args()
    if args.action == "refresh":
        catch_up([args.mod] if args.mod else [*plans.MODS, "riverside"], scheduled=args.scheduled)
    elif args.action == "record":
        with wb.database(True) as con:
            row = latest(con, "practice")[args.mod]
        require(row["revision"] == args.revision and row["identity"] == args.world and args.note.strip(), pt.EXPIRED)
        plans.choose(args.mod, "", exercise=args.station)
        visit(row)
        with wb.receipt_write() as con:
            require(latest(con, "practice")[args.mod] == row and row["identity"] == args.world, pt.EXPIRED)
            wb.append(con, "practice-manual", wb.now(), dict(mod=args.mod, station=args.station, result=args.result,
                      note=args.note, revision=args.revision, world=row["identity"]))
        wb.dashboard()
    else:
        data = wb.snapshot()
        with wb.database(True) as con:
            output = plans.snapshot(data, con) if args.action == "plan" else plans.draft(data, args.mod, args.branch)
        print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
