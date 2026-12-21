"""Bounded exploration of deterministic mod logic. CLI execution only."""
import argparse
import hashlib
import json
from pathlib import Path
import random
import re
import sqlite3
import subprocess
import sys
import tempfile
import uuid

import workbench as wb
import workbench_queue as queue
import workbench_cases as cases
from workbench_cases import ACTIONS, ADAPTERS, MAX_STEPS, florafauna

MOD = "builders-workshop"
OLD_BRUSH = "799aae34662d103d0732408bda23219b6530cb96"
PACKAGE = "net.j40climb.mallet.client"
MAX_PROBES = 2048


def corpus_hash(scenario):
    corpus = cases.selected(scenario)
    return cases.digest(corpus) if corpus else None


def run_cases(run, meta, fixture):
    corpus = cases.selected(meta["scenario"])
    if corpus:
        meta["corpusHash"] = cases.digest(corpus)
    for case in corpus:
        name = cases.case_name(case)
        if case["fixtureSha256"] != meta["sourceSha256"][fixture]:
            raise ValueError(f"Review changed assertion fixture for {name}")
        result = explore(run, case["actions"], shrink=False)
        record = dict(meta, case=name, signature=case["signature"], **result)
        key = uuid.uuid4().hex
        with wb.database() as con:
            wb.append(con, "sequence-case", wb.now(), record, key)
        print(json.dumps(dict(id=key, **record)), file=sys.stderr, flush=True)
        if result["outcome"] != "PASS":
            return False
    return True


def brush_actions(seed, steps):
    """Choose legal inputs from an independent model. A close can outlive the next use."""
    rng = random.Random(seed)
    actions = []
    state, replies = "idle", 0
    choices = {"idle": ["USE"] * 4, "waiting": ["ACCEPT"] * 3 + ["DENY"], "selected": ["ESCAPE"] * 4}
    for _ in range(steps):
        options = choices[state] + ["RESET"]
        if replies:
            options += ["ACK"] * 2
        action = rng.choice(options)
        actions.append(action)
        if action == "RESET":
            state, replies = "idle", 0
        elif action == "ACK":
            replies -= 1
        elif action == "ESCAPE":
            state, replies = "idle", replies + 1
        else:
            state = {"USE": "waiting", "ACCEPT": "selected", "DENY": "idle"}[action]
    return actions


def evaluate(run, candidates):
    """Only a named invariant can fail. Infrastructure errors must stop the search."""
    results = run(candidates)
    if len(results) != len(candidates) or any(not re.fullmatch(r"PASS|INVALID|FAIL:[a-z][a-z0-9-]{0,79}", value)
                                              for value in results):
        raise ValueError("Unexpected replay output. Check the scenario adapter.")
    return results


def minimize(run, actions, signature, budget=MAX_PROBES):
    """Try ordered chunk deletions, then single deletions. Never switch failure signatures."""
    current = actions[:]
    granularity, probes = 2, 0
    while len(current) > 1:
        width = (len(current) + granularity - 1) // granularity
        candidates = [current[:i] + current[i+width:] for i in range(0, len(current), width)]
        if probes + len(candidates) > budget:
            return current, probes, False
        results = evaluate(run, candidates)
        probes += len(candidates)
        if signature in results:
            current = candidates[results.index(signature)]
            granularity = max(2, granularity - 1)
        elif width == 1:
            break
        else:
            granularity = min(len(current), granularity * 2)
    return current, probes, True


def explore(run, actions, shrink=True):
    original = evaluate(run, [actions])[0]
    result = dict(actions=actions, outcome=original, probes=0)
    if original == "PASS":
        return result
    if original == "INVALID":
        raise ValueError("Scenario rejected its input. Check the generator and fixture preconditions.")
    confirmation = evaluate(run, [actions])[0]
    if confirmation != original:
        return dict(result, outcome="UNSTABLE", observations=[original, confirmation])
    if shrink:
        reduced, probes, complete = minimize(run, actions, original)
        # Validate independently in fresh processes. A batch may mask state leaking between candidates.
        checks = [evaluate(run, [reduced])[0] for _ in range(2)]
        result.update(probes=probes, reduced=reduced, reductionComplete=complete)
        if checks != [original, original]:
            return dict(result, outcome="UNSTABLE", observations=[original, confirmation, *checks],
                        reductionComplete=False)
    return result


def inputs(spec, historical):
    root = Path(spec["checkout"])
    package = PACKAGE.replace(".", "/")
    sources = {}
    for name in ("BrushRequests", "PreviewRequests", "BrushSequence"):
        test = name == "BrushSequence"
        path = f"src/{'test' if test else 'main'}/java/{package}/{name}.java"
        if historical and not test:
            raw = subprocess.check_output(["git", "-C", str(root), "show", OLD_BRUSH + ":" + path])
        else:
            raw = (root / path).read_bytes()
        sources[name + ".java"] = raw.replace(b"\r\n", b"\n")
    queue.assert_pinned(spec)
    return sources


def compile_brush(folder, sources, historical=False):
    for name, raw in sources.items():
        if historical and name == "BrushSequence.java":
            # At this one revision BrushClient sent Escape using beginRequest, before close existed.
            if raw.count(b"requests.close(") != 1:
                raise ValueError("Check the historical Escape adapter against the current test source")
            raw = raw.replace(b"requests.close(", b"requests.begin(")
        (folder / name).write_bytes(raw)
    return compile_batch(folder, sources, PACKAGE + ".BrushSequence")


def compile_batch(folder, sources, main):
    subprocess.run(["javac", "--release", "21", "-encoding", "UTF-8", "-proc:none",
                    "-classpath", ".", "-d", ".", *sources], cwd=folder, check=True, timeout=40)

    def run(candidates):
        batch = "".join(",".join(seq) + "\n" for seq in candidates)
        result = subprocess.run(["java", "-cp", ".", main], input=batch,
                                cwd=folder, text=True, stdout=subprocess.PIPE, timeout=20, check=True)
        return result.stdout.splitlines()
    return run


def adapter_inputs(spec, adapter):
    root = Path(spec["checkout"])
    fixture = Path(adapter.__file__).with_name(adapter.MAIN.split(".")[-1] + ".java")
    paths = [root / relative for relative in adapter.SOURCES] + [fixture]
    sources = {p.name: p.read_bytes().replace(b"\r\n", b"\n") for p in paths}
    if len(sources) != len(paths):
        raise ValueError("Duplicate Java filenames in scenario")
    queue.assert_pinned(spec)
    return sources, fixture.name


def previous(key):
    with wb.database(readonly=True) as con:
        row = con.execute("SELECT detail FROM events WHERE kind='exploration' AND id=?", (key,)).fetchone()
    if not row:
        raise ValueError("Unknown exploration ID")
    record = json.loads(row["detail"])
    scenario = record["scenario"]
    if (scenario == "brush" and record["mod"] != MOD or
            scenario != "brush" and (scenario not in ADAPTERS or record["mod"] != scenario or record["historical"])):
        raise ValueError("Unexpected scenario")
    return record


def execute(args):
    if args.action == "promote":
        try:
            case = cases.confirmed(args.id, previous(args.id), previous(args.replay), previous(args.control))
        except (KeyError, TypeError) as exc:
            raise ValueError("Incomplete exploration evidence") from exc
        added = cases.promote(args.checkout, case)
        print(json.dumps(dict(case=cases.case_name(case), added=added, **case)))
        return 0
    replay = args.action == "replay"
    parent = previous(args.id) if replay else None
    scenario = parent["scenario"] if replay else args.action
    adapter = ADAPTERS.get(scenario)
    allowed = adapter.ACTIONS if adapter else ACTIONS
    if replay:
        sequence = parent["actions"] if args.full or parent["outcome"] == "UNSTABLE" else parent.get("reduced", parent["actions"])
        seed, runs = parent["seed"], 1
        if not 1 <= len(sequence) <= MAX_STEPS or any(a not in allowed for a in sequence):
            raise ValueError("Invalid stored action sequence")
        historical = parent["historical"] and not args.control
    else:
        seed, runs, historical = args.seed, args.runs, getattr(args, "historical", False)
        if not 1 <= args.steps <= MAX_STEPS or not 1 <= runs <= 32 or not 0 <= seed <= 2**63 - runs:
            raise ValueError("Choose 1..256 steps, 1..32 runs and non-negative signed 64-bit seeds")
    mod = scenario if adapter else MOD
    spec = queue.build_spec(mod, args.branch, "Full" if adapter is florafauna else "Iterate", False)
    if adapter:
        sources, fixture = adapter_inputs(spec, adapter)
    else:
        sources, fixture = inputs(spec, historical), "BrushSequence.java"
    hashes = {name: hashlib.sha256(raw).hexdigest() for name, raw in sources.items()}
    if replay:
        if parent["sourceSha256"].get(fixture) != hashes[fixture]:
            raise ValueError("The scenario fixture changed. Restore its recorded revision for comparison.")
        if not args.control and parent["sourceSha256"] != hashes:
            raise ValueError("Replay inputs changed. Restore matching sources or use --control for a comparison.")
    meta = dict(mod=mod, scenario=scenario, branch=args.branch, historical=historical,
                revision=OLD_BRUSH if historical else spec["revision"],
                dirty=spec["dirty"], sourceSha256=hashes, scope=adapter.SCOPE if adapter else "shared Java request state",
                java=subprocess.check_output(["java", "--version"], text=True, timeout=10).splitlines()[0])
    if adapter:
        raw = Path(adapter.__file__).read_bytes().replace(b"\r\n", b"\n")
        meta.update(generatorSha256=hashlib.sha256(raw).hexdigest(), sources=adapter.SOURCES,
                    fixtureRevision=hashes[fixture], fixture=fixture)
    else:
        meta.update(escapeMethod="begin" if historical else "close", fixtureRevision=spec["revision"])
    if replay:
        meta.update(replayOf=args.id, control=args.control)
    with tempfile.TemporaryDirectory(prefix="workbench-" + scenario + "-") as directory:
        folder = Path(directory)
        if adapter:
            for name, raw in sources.items():
                (folder / name).write_bytes(raw)
            run = compile_batch(folder, sources, adapter.MAIN)
        else:
            run = compile_brush(folder, sources, historical)
        if not replay and not historical and not run_cases(run, meta, fixture):
            return 1
        generate = adapter.generate if adapter else brush_actions
        for value in range(seed, seed + runs):
            actions = sequence if replay else generate(value, args.steps)
            if not replay and (len(actions) != args.steps or any(a not in allowed for a in actions)):
                raise ValueError("Generator returned an invalid action list")
            result = explore(run, actions, shrink=not replay)
            record = dict(meta, seed=value, **result)
            if replay:
                record["sameOutcome"] = result["outcome"] == parent["outcome"]
            key = uuid.uuid4().hex
            with wb.database() as con:
                wb.append(con, "exploration", wb.now(), record, key)
            print(json.dumps(dict(id=key, **record)), flush=True)
            if result["outcome"] != "PASS":
                return 1
    return 0


def main(argv):
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="action", required=True)
    brush = sub.add_parser("brush", help="Explore Block & Brush Paintbrush requests")
    brush.add_argument("--historical", action="store_true", help="Use the known pre-fix request classes")
    scenarios = [brush] + [sub.add_parser(name, help=adapter.SCOPE) for name, adapter in ADAPTERS.items()]
    for command in scenarios:
        command.add_argument("--seed", type=int, default=20261220)
        command.add_argument("--steps", type=int, default=64)
        command.add_argument("--runs", type=int, default=1, help="Consecutive seeds, stop at first failure")
    promote = sub.add_parser("promote", help="Add a confirmed regression to a workspace-config checkout")
    promote.add_argument("id")
    promote.add_argument("--replay", required=True)
    promote.add_argument("--control", required=True)
    promote.add_argument("--checkout", required=True, type=Path)
    replay = sub.add_parser("replay", help="Replay a saved sequence, using its reduction when available")
    replay.add_argument("id")
    replay.add_argument("--full", action="store_true", help="Replay the original sequence")
    replay.add_argument("--control", action="store_true", help="Compare against the selected checkout's current code")
    for parser in [*scenarios, replay]:
        parser.add_argument("--branch", default="main")
    try:
        return execute(cli.parse_args(argv))
    except (OSError, sqlite3.Error, subprocess.SubprocessError, ValueError) as exc:
        cli.error(str(exc))
