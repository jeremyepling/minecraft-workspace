"""Resample the saved 26.3 workshop into a newly measured facade and flat-world fixture."""
import argparse
import json
import math
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from make_fixture import create_world, GROUND, PACK
from verify_world import region_reader

# Bounds in the earlier reconstruction, expressed as grid edges [left,right,bottom,top].
# Front-depth differences distinguish recessed garage shutters from the piers.
ZONES = {
    'tower': (-24,-11,93,122,12), 'upper wall': (-11,7,100,116,12),
    'gallery ledge': (-11,14,89,94,12), 'window base': (-24,-11,86,93,12),
    'parapet': (14,34,85,88,13), 'beam': (-24,14,83,86,13),
    'garage pier': (-24,-16,64,83,12), 'garage masonry': (-16,14,64,83,12),
    'wide shutter': (-15,-1,64,76,10), 'narrow shutter': (3,10,64,80,10)
}


def interpolate(value, points):
    for (a, lo), (b, hi) in zip(points, points[1:]):
        if value <= b:
            return lo+(value-a)*(hi-lo)/(b-a)
    raise ValueError(value)


def rebuild(source, out, heights, zones):
    h = heights['visible_height']
    ground = GROUND+1
    # Pin story transitions to separately measured courses. The last source course
    # is roof detail and stays exactly one course above the plane of the main roof.
    planes=heights['planes']
    levels=[(64,ground)]
    running=0
    for old_top,band in zip([83,86,93,122],heights['bands_bottom_to_top']):
        running+=planes[band]['rows']
        levels.append((old_top,ground+round(running)))
    levels.append((123,ground+h+heights['roof_detail_allowance']))
    origin=-18
    tower=round(planes['tower']['columns'])
    beam=round(planes['beam']['columns'])
    parapet=round(planes['parapet']['columns'])
    x_edges=[(-30,origin-4),(-24,origin),(-11,origin+tower),(14,origin+beam),(34,origin+beam+parapet)]
    def coords(x,y,z):
        return interpolate(x,x_edges),interpolate(y,levels),z*.75
    def at(x,y,z):
        return tuple(math.floor(round(n,8)) for n in coords(x+.5,y+.5,z+.5))
    read=region_reader(source)
    cells={}
    priorities={}
    for x in range(-29,34):
        for y in range(64,123):
            for z in range(-11,16):
                block,prop=read(x,y,z)
                if block=='air': continue
                center=coords(x+.5,y+.5,z+.5)
                pos=at(x,y,z)
                d=sum((a-b-.5)**2 for a,b in zip(center,pos))
                if pos in priorities and priorities[pos]<=d: continue
                prop=','.join(f'{k}={v}' for k,v in sorted(prop.items()))
                cells[pos]=block+(f'[{prop}]' if prop else '')
                priorities[pos]=d
    replaced=[]
    skipped=[]
    for name,rows in zones.items():
        left,right,low,high,depth=ZONES[name]
        for row in rows:
            u,v=row['uv']
            sx=left+min(right-left-1,math.floor(max(0,u)*(right-left)))
            sy=high-1-min(high-low-1,math.floor(max(0,v)*(high-low)))
            x,y,z=at(sx,sy,depth)
            # Apply only where the same wall plane actually has a full masonry face.
            # Preserve the recess at a window and the glass, railwork, vents or stairs.
            key=(x,y,z)
            before=cells.get(key,'air')
            special=('glass','trapdoor','stairs','chain','shelf','bars','ladder','lantern','button',
                     'wall[','rod','barrel','carpet','scaffolding','door','spruce_slab')
            if before=='air' or any(s in before for s in special) or ('slab' in before and 'type=double' not in before):
                skipped.append(dict(plane=name,ij=row.get('ij'),position=key,original=before))
                continue
            state=row['state'].removeprefix('minecraft:')
            cells[key]=state
            replaced.append(dict(plane=name,ij=row.get('ij'),position=key,before=before,after=state))
    assert min(p[1] for p in cells)==ground and max(p[1] for p in cells)==ground+h
    world=out/'fixture/saves/Palette Lab'
    create_world(world,{'minecraft:random_tick_speed':0},level_name='Stone Workshop Rebuild')
    pack=world/'datapacks'/PACK
    pack.parent.mkdir(exist_ok=True,parents=True)
    rows=[dict(x=x,y=y,z=z,block_id=s.partition('[')[0],state=s,page=0)
          for (x,y,z),s in sorted(cells.items(),key=lambda t:(t[0][1],t[0][2],t[0][0]))]
    cmds=[f"setblock {c['x']} {c['y']} {c['z']} minecraft:{c['state']} strict" for c in rows]
    with ZipFile(pack,'w',ZIP_DEFLATED) as zipf:
        zipf.writestr('pack.mcmeta',json.dumps({'pack':{'description':'Workshop reconstruction','min_format':[121,0],'max_format':[121,0]}}))
        zipf.writestr('data/palette_lab/function/page_0.mcfunction','\n'.join(cmds)+'\n')
    manifest=dict(ground_y=GROUND,roof_blocks=h,total_blocks_high=h+1,blocks=rows)
    (out/'layout.json').write_text(json.dumps(manifest,separators=(',',':')))
    (out/'placements.json').write_text(json.dumps(dict(applied=replaced,skipped=skipped),indent=1))
    print(len(rows), 'occupied cells;',len(replaced),'material assignments;',len(skipped),'protected cells')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('source',type=Path)
    p.add_argument('output',type=Path)
    args=p.parse_args()
    load=lambda f:json.loads((args.output/f).read_text())
    rebuild(args.source,args.output,load('dimensions.json'),load('material-assignments.json')['zones'])
