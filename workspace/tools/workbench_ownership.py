"""Read-only ownership hints. The ecosystem reviewer decides whether behavior matches."""
from pathlib import Path
import hashlib
import re

import workbench as wb

# Hints name behavior, never an instruction to edit a consumer's generated snapshot.
MODULES = {
    "radial": r"radial|wheel|wedge|sector|annular",
    "input": r"gesture|double.?tap|tap.?hold|key.?binding|wheel.?input",
    "inventory": r"inventory|stack.?transfer|stack.?insert|slot.?allocat|accepted.?count",
}
CANDIDATE = r"geometry|selection|surface.?finder|extrusion|outline.?edges|measure|point.?hash|flood.?fill|shared algorithm"


def review(mod, checkout, paths=(), intent=""):
    sources = [p for p in paths if p.endswith(".java") and "/test/" not in p and "/playtest/" not in p]
    snapshots = [p for p in paths if p.startswith("gradle/toolkit/")]
    hints = [Path(p).stem for p in sources] + [intent]
    modules = {name for name, pattern in MODULES.items() if any(re.search(pattern, h, re.I) for h in hints)}
    candidates = [h for h in hints if re.search(CANDIDATE, h, re.I)]
    # The branch may add a consumer that does not appear in the primary checkouts yet.
    projects, _ = wb.ecosystem.registry(wb.HOME / "ecosystem.json")
    pins, missing, sources_by_module = {}, [], {}
    for key, project in projects.items():
        if project["kind"] != "mod":
            continue
        root = Path(checkout) if key == mod else wb.HOME.parent / project["checkout"]
        path = root / project["toolkitProperties"]
        props = wb.ecosystem.properties(path) if path.is_file() else {}
        if not props.get("modules") or not props.get("revision"):
            missing.append(key)
            continue
        pins[key] = dict(modules=props["modules"].split(","), revision=props["revision"])
        for module in pins[key]["modules"]:
            if not re.fullmatch("[a-z0-9_-]+", module):
                continue
            folder = path.parent / "sources" / module
            files = sorted(folder.glob("*.java"))
            digest = hashlib.sha256()
            for source in files:
                digest.update(source.name.encode() + b"\0")
                digest.update(hashlib.sha256(source.read_bytes().replace(b"\r\n", b"\n")).digest())
            sources_by_module.setdefault(module, {})[key] = digest.hexdigest() if files else None
    for path in snapshots:
        if path.startswith("gradle/toolkit/sources/") and len(path.split("/")) >= 5:
            modules.add(path.split("/")[3])
        else:
            modules.update(pins.get(mod, {}).get("modules", []))
    consumers = {name: sorted(key for key, pin in pins.items() if name in pin["modules"])
                 for name in sorted(modules)}
    comparisons = {}
    for name, hashes in sources_by_module.items():
        if len(hashes) < 2:
            continue
        state = "UNKNOWN" if None in hashes.values() else "MATCH" if len(set(hashes.values())) == 1 else "DIFFERENT"
        comparisons[name] = dict(status=state, consumers=hashes)
    return dict(mod=mod, moduleSources=comparisons, required=False, advisory=bool(modules or candidates or snapshots),
                recommendation="inspect-toolkit" if modules or snapshots else "local",
                modules=consumers, pins=pins, missingPins=sorted(missing), snapshots=snapshots,
                candidates=candidates, reviewer="minecraft_ecosystem_reviewer",
                guidance="Compare actual consumers. Keep game policy, rendering and state local. "
                         "Share pure Java only for matching behavior in multiple mods. "
                         "Edit Toolkit first, sync committed sources, check pins, private jars and affected consumers.")
