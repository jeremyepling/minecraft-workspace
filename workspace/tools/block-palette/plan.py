"""Translate ranked textures to one guarded Java function for a supplied layout."""
import argparse
import json
import re
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED


def block(s):
    if not re.fullmatch(r"(?:minecraft:)?[a-z0-9_]+(?:\[[a-z0-9_]+=[a-z0-9_]+(?:,[a-z0-9_]+=[a-z0-9_]+)*\])?",s):
        raise ValueError(f"Invalid vanilla block state {s!r}")
    return s.removeprefix("minecraft:")


def plan(matches,baseline,layout,out):
    rows={r["name"]:r for r in matches["regions"]}
    changes=[]
    decisions={}
    seen=set()
    for name,r in rows.items():
        zone=layout["zones"].get(name)
        if baseline["regions"][name]["within_tolerance"]:
            decisions[name]="keep: baseline within tolerance"
            continue
        if r["confidence"]=="low" or not zone:
            decisions[name]="keep: ambiguous ranking or no editable surface"
            continue
        usable={}
        for candidate in r["candidates"]:
            tex=candidate["texture"].split("/")[-1]
            state=zone["placements"].get(tex)
            if state and "minecraft:"+block(state).split("[")[0] in candidate["blocks"]:
                usable[candidate["texture"]]=block(state)
        best=r["candidates"][0]["texture"]
        if best not in usable:
            decisions[name]="keep: best sprite has no compatible placement"
            continue
        # Optionally transfer the sampled run of finishes along one axis of a beam.
        cells=zone["cells"]
        by_column={}
        axis=zone.get("sample_axis")
        if axis is not None:
            for t in r["tile_choices"]:
                x,_,right,_=t["box"]
                by_column.setdefault((x+right)/2,[]).append(t["texture"])
            keys=sorted(by_column)
            lo=min(p[axis] for p in cells)
            hi=max(p[axis] for p in cells)
        count=len(changes)
        for x,y,z,prior in cells:
            pos=(x,y,z)
            if not all(type(n) is int for n in pos) or pos in seen:
                raise ValueError(f"Duplicate or invalid position {pos}")
            seen.add(pos)
            tex=best
            if axis is not None:
                key=keys[round((pos[axis]-lo)/max(hi-lo,1)*(len(keys)-1))]
                votes=by_column[key]
                tex=min(votes,key=lambda v:(-votes.count(v),v))
            after=usable.get(tex,usable[best])
            before=block(prior)
            if before!=after and (before.split("[")[0]!=after.split("[")[0] or "[" in after):
                changes.append([x,y,z,before,after])
        decisions[name]=f"apply: {len(changes)-count} guarded replacements"
    out.mkdir(parents=True,exist_ok=True)
    commands=[]
    for x,y,z,old,new in changes:
        pos=f"{x} {y} {z}"
        # A block predicate with NBT evaluates false for an ordinary block.
        # A direct /data query on that same block throws before setblock can run.
        source=f"minecraft:{old}"
        commands.append(f"execute if block {pos} {source} unless block {pos} {source}{{Items:[{{}}]}} unless block {pos} {source}{{items:[{{}}]}} run setblock {pos} minecraft:{new}")
    version=layout["data_pack_format"]
    with ZipFile(out/"one-pass.zip","w",ZIP_DEFLATED) as pack:
        pack.writestr("pack.mcmeta",json.dumps({"pack":{"description":"Single palette application","min_format":version,"max_format":version}}))
        pack.writestr("data/palette_pass/function/apply.mcfunction","\n".join(commands+[f"say Palette pass complete ({len(changes)} planned positions)."])+"\n")
    result={"minecraft":matches["version"],"decisions":decisions,"world_changes":changes}
    (out/"plan.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
    print(len(changes),"planned replacements",decisions)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for key in ("matches","baseline","layout","out"):
        p.add_argument("--"+key,required=True,type=Path)
    args=p.parse_args()
    def read(path):
        return json.loads(path.read_text(encoding="utf-8"))
    plan(read(args.matches),read(args.baseline),read(args.layout),args.out)
