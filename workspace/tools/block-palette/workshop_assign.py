"""Translate workshop façade evidence to build cells while retaining unresolved finishes."""
import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from geometry import project, transform

MASONRY=set("""stone smooth_stone cobblestone mossy_cobblestone stone_bricks cracked_stone_bricks
mossy_stone_bricks tuff polished_tuff tuff_bricks andesite polished_andesite diorite polished_diorite
calcite cobbled_deepslate deepslate polished_deepslate deepslate_bricks deepslate_tiles smooth_basalt
white_concrete light_gray_concrete gray_concrete iron_block quartz_block_bottom quartz_bricks""".split())
METAL_PANEL={'smooth_stone','iron_block','polished_andesite','light_gray_concrete','gray_concrete'}
LIGHT_WALL=MASONRY|{'white_concrete_powder'}
STATE={'quartz_block_bottom':'quartz_block'}


def select_material(palette, atlas_accepted, atlas_first, atlas_second, rendered_first, margin):
    if atlas_accepted and atlas_first in palette:
        return atlas_first,'accepted atlas/profile'
    if rendered_first in palette and (margin>=.10 or rendered_first in (atlas_first,atlas_second)):
        return rendered_first,'rendered appearance within facade palette'
    return None,'retain prior finish'


def assign(root, geometry, layout):
    load=lambda p:json.loads(p.read_text())
    geo=load(geometry)
    rect={p['name']:np.linalg.inv(transform(p['outline'])) for p in load(layout)['planes']}
    coord={(p['name'],tuple(c['ij'])):c for p in geo['planes'] for c in p['cells']}
    atlas=load(root/'grid-matches.json')['cells']
    rendered=load(root/'rendered-rankings.json')['cells']
    by_id={(c['plane'],tuple(c['ij'])):c for c in rendered}
    zones=defaultdict(list)
    counts=Counter()
    decisions=[]
    for a in atlas:
        plane=a['plane']
        key=(plane,tuple(a['ij']))
        r=by_id[key]
        palette=METAL_PANEL if 'shutter' in plane else LIGHT_WALL if plane in ('tower','upper wall') else MASONRY
        choice,why=select_material(palette,a['accepted'],a['texture'],a['runner_up'],
                                   r['candidates'][0],r['relative_margin'])
        counts[why]+=1
        decisions.append(dict(plane=plane,ij=a['ij'],choice=choice,basis=why))
        if not choice:
            continue
        uv=project(rect[plane],np.mean(coord[key]['quad'],axis=0))
        zones[plane].append(dict(ij=a['ij'],uv=uv.tolist(),state=STATE.get(choice,choice),basis=why))
    return dict(zones=zones,decisions=counts,cell_decisions=decisions)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for arg in ('root','geometry','layout'):
        parser.add_argument('--'+arg,required=True,type=Path)
    args=parser.parse_args()
    result=assign(args.root,args.geometry,args.layout)
    (args.root/'material-assignments.json').write_text(json.dumps(result,indent=1))
    print(result['decisions'])
