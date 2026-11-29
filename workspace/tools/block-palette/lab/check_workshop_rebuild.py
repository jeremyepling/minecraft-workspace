"""Measure the complete saved workshop from its region files and package the inspected save."""
import argparse
from collections import Counter
import hashlib
import gzip
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from PIL import Image,ImageDraw,ImageFont,ImageOps

from verify_world import region_reader,read_nbt

def read(path):
    return json.loads(path.read_text())

def measured(root):
    spec=read(root/'layout.json')
    world=root/'client/saves/Palette Lab'
    block_at=region_reader(world)
    wanted={(b['x'],b['y'],b['z']):b['block_id'].removeprefix('minecraft:') for b in spec['blocks']}
    xs,ys,zs=zip(*wanted)
    # Ground contact, peak and every aperture are observed from the world.
    # Scan above the predicted top and around the proposed bounding rectangle.
    by_y=Counter()
    occupied=[]
    differences=[]
    ground=int(spec.get('ground_y',64))
    for x in range(min(xs)-2,max(xs)+3):
        for z in range(min(zs)-2,max(zs)+3):
            if block_at(x,ground,z)[0]!='smooth_stone':
                raise AssertionError(('ground',x,ground,z))
            for y in range(ground+1,max(ys)+8):
                xyz=x,y,z
                actual=block_at(*xyz)[0]
                if actual!='air':
                    by_y[y]+=1
                    occupied.append(xyz)
                expected=wanted.get(xyz,'air')
                if actual!=expected:
                    differences.append(dict(pos=xyz,expected=expected,actual=actual))
    roof=sorted(by_y,reverse=True)
    bounds=[[min(axis),max(axis)] for axis in zip(*occupied)]
    evidence=dict(checked_id_count=len(wanted),ground_block_y=ground,lowest_occupied_y=min(by_y),
        highest_occupied_y=max(by_y),occupied_height_above_ground=max(by_y)-ground,
        occupied_counts_by_y=sorted(by_y.items()),top_layers=[[y,by_y[y]] for y in roof[:5]],
        differences=differences,observed_blocks=sum(by_y.values()),
        occupied_bounds_xyz_inclusive=bounds,occupied_size_xyz=[hi-lo+1 for lo,hi in bounds])
    for label,pos in {'roof':(-17,105,8),'cap':(-16,106,0),'F8':(-15,75,9)}.items():
        evidence[label]=dict(xyz=pos,id=block_at(*pos)[0])
    evidence['views']={}
    for view in read(root/'views.json'):
        name=view['id']
        meta=read(root/'captures'/f'{name}.json')
        states=read(root/'captures'/f'{name}-blocks.json')
        correct=sum(wanted[(b['x'],b['y'],b['z'])]==b['block_id'] for b in states)
        assert len(states)==len(wanted)
        evidence['views'][name]=dict(matches=correct,samples=len(states),time=meta['clock_ticks'],
            clear=not meta['raining'] and not meta['thundering'],hud_hidden=meta['hud_hidden'])
    return evidence

def comparison(root,original):
    shots=[Image.open(original).convert('RGB'),Image.open(root/'captures/reference-view.png').convert('RGB')]
    # Frame the captured building at the reference scale; retain the original
    # unmodified Minecraft framebuffer separately alongside its camera metadata.
    w,h=shots[1].size
    shots[1]=shots[1].crop((round(w*.17),round(h*.09),round(w*.81),round(h*.79)))
    canvas=Image.new('RGB',(1472,536),'#18212a')
    pen=ImageDraw.Draw(canvas);font=ImageFont.truetype('C:/Windows/Fonts/segoeuib.ttf',21)
    for i,(im,label) in enumerate(zip(shots,['Original reference','Minecraft Java 26.3 rebuild'])):
        im=ImageOps.contain(im,(720,476),Image.Resampling.LANCZOS)
        x=12+732*i
        canvas.paste(im,(x+(720-im.width)//2,46+(476-im.height)//2))
        pen.text((x,6),label,font=font,fill='white')
    canvas.save(root/'reference-and-rebuild.jpg',quality=93)

def package(root):
    world=root/'client/saves/Palette Lab'
    archive=root/'Stone Workshop Rebuild - Java 26.3.zip'
    with ZipFile(archive,'w',ZIP_DEFLATED,compresslevel=4) as z:
        for p in sorted(world.rglob('*')):
            if p.is_file() and p.name not in {'session.lock','level.dat_old'}:
                name=Path('Stone Workshop Rebuild')/p.relative_to(world)
                if p==world/'level.dat':
                    raw=gzip.decompress(p.read_bytes())
                    title=read_nbt(raw)['Data']['LevelName'].encode()
                    tag=b'\x08\x00\x09LevelName'
                    old=tag+len(title).to_bytes(2,'big')+title
                    assert raw.count(old)==1
                    new=b'Stone Workshop Rebuild'
                    raw=raw.replace(old,tag+len(new).to_bytes(2,'big')+new)
                    assert read_nbt(raw)['Data']['LevelName']==new.decode()
                    z.writestr(str(name).replace('\\','/'),gzip.compress(raw))
                else:
                    z.write(p,name)
    with ZipFile(archive) as z:
        assert z.testzip() is None and 'Stone Workshop Rebuild/level.dat' in z.namelist()
    return {'file':archive.name,'sha256':hashlib.sha256(archive.read_bytes()).hexdigest()}

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('root',type=Path);p.add_argument('reference',type=Path)
    args=p.parse_args()
    result=measured(args.root)
    comparison(args.root,args.reference)
    if not result['differences']:
        result['archive']=package(args.root)
    (args.root/'saved-world-measurement.json').write_text(json.dumps(result,indent=2))
    print('height',result['occupied_height_above_ground'],'blocks',result['observed_blocks'],'differences',len(result['differences']))
    if result['differences']: raise SystemExit(1)
