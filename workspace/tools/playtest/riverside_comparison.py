"""Diagnostic evidence only. A matching control never approves a release."""
import hashlib
import json
import re


def failure(log):
    """Compare the failing probe phase, deepest reported cause and relevant call sites."""
    events = re.findall(r"RIC-PROBE \d+s (.+)", log)
    phases = [event for event in events if event.startswith("phase ")]
    if not phases or not events or not events[-1].startswith("FAIL "):
        return None
    trace = log.rsplit("RIC-PROBE ", 1)[1]
    cause = trace.rsplit("Caused by: ", 1)[-1]
    frames = re.findall(r"\bat TRANSFORMER/([^\s(]+)\(", cause)
    if not frames:
        return None
    message = cause.splitlines()[0].split(" FAIL ")[-1]
    if message.endswith("InvocationTargetException"):
        return None
    return phases[-1].strip(), message, frames[:6]


def compare(candidate, control, pack, updates, profile, validate_control):
    """Both fresh trials must have the same guarded launch and unchanged pack inputs."""
    def trial(path):
        data = json.loads((path / "manifest.json").read_bytes())
        data.pop("version")  # The unique disposable trial name, not a release version.
        content = data.pop("content")
        raw = (path / "test.log").read_bytes()
        log = raw.decode("utf8", "replace")
        if not all(marker in log for marker in ("mouse capture blocked, window hidden",
                                                 "Minecraft playtest: all sound muted", "RIC-PROBE ")):
            raise ValueError("Missing protected Survival evidence")
        if (path / "guard.stop").exists() or "saves/Riverside/level.dat" not in content:
            raise ValueError("Stopped or missing Survival bootstrap")
        # Fresh world creation timestamps differ. Compare all other stage inputs.
        files = {k: v for k, v in content.items() if not k.startswith("saves/")}
        return data, files, log, hashlib.sha256(raw).hexdigest()

    new, changed, test, test_hash = trial(candidate)
    old, original, baseline, control_hash = trial(control)
    expected = {"mods/" + entry["name"]: entry["sha256"] for entry in pack["mods"]}
    if (new != old or not new.get("clientProbe") or test_hash == control_hash
            or new["minecraft"]["version"] != pack["game"]
            or new["minecraft"]["modLoaders"] != [dict(id=pack["loader"], primary=True)]
            or {k: v for k, v in original.items() if k.startswith("mods/")} != expected):
        raise ValueError("Control or probe differs from the installed pack")
    installed = {f"mods/{p.name}": p for p in (profile / "mods").glob("*.jar")}
    if installed.keys() != expected.keys():
        raise ValueError("Installed mod list differs from baseline")
    for name, path in installed.items():
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != expected[name]:
                raise ValueError("Installed bytes differ from baseline")
    for mod, item in updates.items():
        prefix = f"mods/{mod}-{pack['game']}-neoforge-"
        original.pop(prefix + item["previous"] + ".jar")
        jar = prefix + item["version"] + ".jar"
        with (candidate / jar).open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != changed.pop(jar):
                raise ValueError("Candidate jar differs from tested manifest")
    if changed != original:
        raise ValueError("Unexpected differences between the two trials")
    suspect, existing = failure(test), failure(baseline)
    result = "unproven"
    def seed(log):
        match = re.search(r"RIC-PROBE \d+s joined phase=2 seed=(-?\d+)", log)
        return match[1] if match else None

    if (not seed(test) or seed(test) != seed(baseline)
            or any("recipes captured=" not in log for log in (test, baseline))):
        return dict(diagnosis=result, candidateSha256=test_hash, baselineSha256=control_hash)
    if suspect and existing:
        result = "baseline-match" if suspect == existing else "baseline-different"
    elif (suspect and "s FAIL " not in baseline and all(marker in baseline for marker in (
            "PASS new world + survival bootstrap + save + reopen + save", "s phase 9", "Stopping!",
            "Profile: MEDIUM", "Distant Horizons, Version: 3.5.0", "Using shaderpack: ComplementaryReimagined_r5.10.zip"))
            and validate_control(control)):
        result = "candidate-only"
    evidence = dict(diagnosis=result, candidateSha256=test_hash, baselineSha256=control_hash)
    if (suspect and suspect[0] == "phase 7" and any(
            frame.startswith("create_submarine@") and ".HullStrengthConfig." in frame for frame in suspect[2])):
        evidence["failure"] = "create-submarine-disconnect"
    return evidence
