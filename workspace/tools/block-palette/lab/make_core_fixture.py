"""Build three independently shuffled displays of the live 26.3 vanilla block registry."""
import argparse
import json
import os
import random
import subprocess
import sys
from functools import lru_cache
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

from make_fixture import create_world, GROUND, PACK
HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'lab-capture'))
from launch_capture import classpath

DIRECTIONS = dict(north=(0,0,-1),south=(0,0,1),up=(0,1,0),down=(0,-1,0),east=(1,0,0),west=(-1,0,0))
INVISIBLE = {'air','cave_air','void_air','barrier','light','structure_void','moving_piston'}


class Models:
    def __init__(self, jar):
        self.jar = jar

    @lru_cache(None)
    def model(self, name):
        try:
            raw = json.loads(self.jar.read('assets/minecraft/models/'+name.removeprefix('minecraft:')+'.json'))
        except KeyError:
            return {}, []
        textures,elements=self.model(raw['parent']) if 'parent' in raw else ({},[])
        return {**textures,**raw.get('textures',{})},raw.get('elements',elements)

    def front(self, block, properties):
        """Only label an unambiguous full, untinted front of one cube model."""
        try:
            state=json.loads(self.jar.read('assets/minecraft/blockstates/'+block+'.json'))
        except KeyError:
            return None
        for key, variants in state.get('variants',{}).items():
            if key and any(properties.get(k)!=v for k,v in (p.split('=') for p in key.split(','))):
                continue
            textures=set()
            for variant in variants if isinstance(variants,list) else [variants]:
                mapping,elements=self.model(variant['model'])
                if len(elements)!=1:
                    return None
                elem=elements[0]
                if elem['from']!=[0,0,0] or elem['to']!=[16,16,16] or 'rotation' in elem:
                    return None
                for side,(x,y,z) in DIRECTIONS.items():
                    for _ in range((variant.get('x',0)//90)%4):
                        y,z=z,-y
                    for _ in range((variant.get('y',0)//90)%4):
                        x,z=-z,x
                    if (x,y,z)!=(0,0,1):
                        continue
                    face=elem['faces'].get(side,{})
                    texture=face.get('texture')
                    u0,v0,u1,v1=face.get('uv',[0,0,16,16])
                    if face.get('tintindex',-1)>=0 or {u0,u1}!={0,16} or {v0,v1}!={0,16}:
                        return None
                    while isinstance(texture,str) and texture.startswith('#'):
                        texture=mapping.get(texture[1:])
                    if isinstance(texture,dict):
                        texture=texture.get('sprite')
                    if not texture:
                        return None
                    textures.add(texture.split('/')[-1])
            return next(iter(textures)) if len(textures)==1 else None
        return None


def main(out):
    out=out.resolve()
    world=out/'fixture/saves/Palette Lab'
    if world.exists():
        raise FileExistsError(world)
    out.mkdir(exist_ok=True,parents=True)
    jars=classpath()[0]
    registry_path=out/'registry.json'
    subprocess.run(['java','--enable-native-access=ALL-UNNAMED','--add-exports=java.base/jdk.internal.misc=ALL-UNNAMED',
                    '-cp',os.pathsep.join(map(str,jars)),str(HERE/'CoreRegistry.java'),str(registry_path)],cwd=out,check=True,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    registry=json.loads(registry_path.read_text())
    create_world(world, {'minecraft:random_tick_speed':0})
    pack=world/'datapacks'/PACK
    pack.parent.mkdir()
    views=[]; cells=[]
    page=0
    with ZipFile(pack,'w',ZIP_DEFLATED) as z, ZipFile(jars[0]) as jar:
        models=Models(jar)
        z.writestr('pack.mcmeta',json.dumps({'pack':{'description':'Core material calibration displays','min_format':[121,0],'max_format':[121,0]}}))
        for seed,split,offset,raise_eye,distance in [(176,'train',0,0,32),(581,'validation',7,3,34),(911,'test',-9,6,37)]:
            ids=sorted(registry)
            random.Random(seed).shuffle(ids)
            for i in range(0,len(ids),240):
                start=page*64
                cmds=[f'fill {start-1} 65 -1 {start+39} 89 -1 minecraft:gray_concrete']
                labels=ids[i:i+240]
                for j,b in enumerate(labels):
                    x=start+2*(j%20); y=66+2*(j//20)
                    cmds.append(f'setblock {x} {y-1} 0 minecraft:gray_concrete strict')
                    # Contain fluids in individual wells so they cannot obscure other labels.
                    if b in {'water','lava','bubble_column'}:
                        for dx,dy,dz in [(-1,0,0),(1,0,0),(0,0,1)]:
                            cmds.append(f'setblock {x+dx} {y+dy} {dz} minecraft:barrier strict')
                    if b in {'cave_air','void_air'}:
                        cmds.append(f'setblock {x} {y} 0 minecraft:gray_concrete strict')
                    cmds.append(f'setblock {x} {y} 0 minecraft:{b} strict')
                    cells.append(dict(x=x,y=y,z=0,block_id=b,state=b,structure=f'panel_{page}',page=page,split=split,
                                      side_texture=models.front(b,registry[b]),invisible=b in INVISIBLE))
                z.writestr(f'data/palette_lab/function/page_{page}.mcfunction','\n'.join(cmds)+'\n')
                tx=start+19.5; ty=77.5
                views.append(dict(id=f'{split}-{page:02d}',page=page,split=split,x=tx+offset,feetY=ty+raise_eye-1.62,z=distance,target=[tx,ty,1]))
                page+=1
    assert all({c['block_id'] for c in cells if c['split']==s}==set(registry) for s in ('train','validation','test'))
    assert len(cells)==len(set((c['x'],c['y'],c['z']) for c in cells))==len(registry)*3
    (out/'layout.json').write_text(json.dumps(dict(version='26.3',ground_y=GROUND,time=6000,weather='clear',front='south',blocks=cells)))
    (out/'views.json').write_text(json.dumps(views,indent=1))
    print(len(registry),'registered blocks;',len(cells),'placements;',page,'views')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out',required=True,type=Path)
    main(parser.parse_args().out)
