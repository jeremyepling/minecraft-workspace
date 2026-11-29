"""Create the isolated Java 26.3 palette-lab world, command pack, and ground truth."""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path
import struct
from zipfile import ZipFile, ZIP_DEFLATED


DATA_VERSION = 5023
GROUND = 64
PACK = 'palette_lab.zip'
ALIASES = {
    'smooth_stone_slab': ('smooth_stone_slab_side', 'smooth_stone', 'smooth_stone'),
    'sandstone': ('sandstone', 'sandstone_top', 'sandstone_bottom'),
    'polished_basalt': ('polished_basalt_side', 'polished_basalt_top', 'polished_basalt_top'),
}
PALE = ['calcite','diorite','polished_diorite','smooth_stone','andesite','white_concrete','stone','smooth_stone_slab']
COOL = ['tuff','andesite','cobblestone','mossy_cobblestone','stone_bricks','mossy_stone_bricks','cobbled_deepslate','deepslate_tiles']
WARM = ['sandstone','end_stone_bricks','mud_bricks','terracotta','light_gray_concrete','pink_glazed_terracotta','stone_bricks','smooth_stone_slab']


def build_layout():
    cells = {}
    def put(owner, x, y, z, material):
        state = {'smooth_stone_slab':'smooth_stone_slab[type=double,waterlogged=false]',
                 'polished_basalt':'polished_basalt[axis=y]',
                 'pink_glazed_terracotta':'pink_glazed_terracotta[facing=south]'}.get(material,material)
        side,top,bottom = ALIASES.get(material,(material,)*3)
        cells[x,y,z] = dict(x=x,y=y,z=z,structure=owner,block_id=material,state=state,
                            side_texture=side,top_texture=top,bottom_texture=bottom)

    # Each facade has repeated clusters, real air apertures, corner piers, and a roof.
    for owner, x0, width, front, height, palette, trim in [
        ('pump_house',-23,13,4,7,PALE,'polished_diorite'),
        ('repair_hall',-7,15,5,8,COOL,'polished_basalt'),
        ('signal_house',11,13,3,6,WARM,'mud_bricks')]:
        back = front-8
        for col in range(width):
            for row in range(height):
                for z in range(back,front+1):
                    if col not in (0,width-1) and z not in (back,front):
                        continue
                    # Doorway centered on ground and two high-set front windows.
                    if z==front and ((col in (width//2-1,width//2) and row<3) or
                                    (col in (2,3,width-4,width-3) and row==height-2)):
                        continue
                    along = col if z in (front,back) else z-back+width
                    band = row//2
                    material = palette[(along//2+3*band+(2 if z==back else 0)) % len(palette)]
                    if col in (0,width-1) and z in (front,back):
                        material = trim
                    put(owner,x0+col,GROUND+1+row,z,material)
        roof_y=GROUND+height+1
        for col in range(-1,width+1):
            for z in range(back-1,front+2):
                edge = col in (-1,width) or z in (back-1,front+1)
                put(owner,x0+col,roof_y,z,trim if edge else palette[(col//2+(z-back)//2)%len(palette)])
        if owner=='pump_house':
            for x in range(x0+2,x0+5):
                for z in range(back+1,back+4):
                    for y in range(roof_y+1,roof_y+4):
                        put(owner,x,y,z,'stone_bricks' if y==roof_y+3 else 'andesite')
        elif owner=='repair_hall':
            for x in range(x0+3,x0+width-3):
                for z in range(back+2,front-1):
                    for y in range(roof_y+1,roof_y+3):
                        put(owner,x,y,z,'deepslate_tiles' if y==roof_y+2 else 'polished_basalt')
        else:
            for x in range(x0+width-6,x0+width-1):
                for z in range(back+1,front-2):
                    for y in range(roof_y+1,roof_y+5):
                        put(owner,x,y,z,'mud_bricks' if y==roof_y+4 else
                            ('pink_glazed_terracotta' if (x+y+z)%5==0 else 'sandstone'))
    return sorted(cells.values(),key=lambda c:(c['y'],c['z'],c['x']))


def nbt_string(value):
    data=value.encode('utf-8')
    return struct.pack('>H',len(data))+data


def tag(value):
    if isinstance(value,bool): return 1,struct.pack('>b',value)
    if isinstance(value,int): return 3,struct.pack('>i',value)
    if isinstance(value,str): return 8,nbt_string(value)
    if isinstance(value,tuple):
        kind,val=value
        if kind==11: return kind,struct.pack('>i',len(val))+b''.join(struct.pack('>i',i) for i in val)
        return kind,struct.pack({4:'>q',5:'>f'}[kind],val)
    if isinstance(value,list):
        entries=[tag(v) for v in value]
        kind=entries[0][0] if entries else 0
        assert all(k==kind for k,_ in entries)
        return 9,bytes([kind])+struct.pack('>i',len(entries))+b''.join(blob for _,blob in entries)
    out=bytearray()
    for key,val in value.items():
        kind,blob=tag(val)
        out.extend(bytes([kind])+nbt_string(key)+blob)
    return 10,bytes(out)+b'\0'


def save_nbt(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_bytes(gzip.compress(b'\x0a\x00\x00'+tag(value)[1],mtime=0))


def create_world(world, extra_rules=None, level_name='Palette Lab'):
    over,nether,end=['minecraft:'+s for s in ('overworld','the_nether','the_end')]
    spawn=dict(pos=(11,[0,GROUND+1,29]),pitch=(5,0.),dimension=over,yaw=(5,180.))
    level=dict(difficulty_settings=dict(difficulty='peaceful',hardcore=False,locked=False),
               Time=(4,6000),version_history=[DATA_VERSION],GameType=1,ServerBrands=['vanilla'],
               version=19133,spawn=spawn,Version=dict(Snapshot=False,Series='main',Id=DATA_VERSION,Name='26.3'),
               LevelName=level_name,initialized=True,WasModded=False,DataVersion=DATA_VERSION,
               allowCommands=True,DataPacks=dict(Enabled=['vanilla','file/'+PACK],Disabled=[]))
    save_nbt(world/'level.dat',{'Data':level})
    flat=dict(features=False,biome='minecraft:plains',structure_overrides=[],lakes=False,layers=[
        dict(block='minecraft:bedrock',height=1),dict(block='minecraft:stone',height=127),
        dict(block='minecraft:smooth_stone',height=1)])
    dims={over:dict(type=over,generator=dict(type='minecraft:flat',settings=flat)),
          nether:dict(type=nether,generator=dict(type='minecraft:noise',settings='minecraft:nether',
                                                 biome_source=dict(type='minecraft:multi_noise',preset='minecraft:nether'))),
          end:dict(type=end,generator=dict(type='minecraft:noise',settings='minecraft:end',biome_source=dict(type=end)))}
    for file,data in [('world_gen_settings',dict(bonus_chest=False,seed=(4,732431),generate_structures=False,dimensions=dims)),
                      ('world_clocks',{over:{'total_ticks':(4,6000)},end:{'total_ticks':(4,6000)}}),
                      ('weather',dict(raining=False,thundering=False,rain_time=0,thunder_time=0,clear_weather_time=1000000)),
                      ('game_rules',{'minecraft:advance_time':False,'minecraft:advance_weather':False,
                                     'minecraft:spawn_mobs':False,'minecraft:respawn_radius':0,**(extra_rules or {})})]:
        save_nbt(world/f'data/minecraft/{file}.dat',dict(data=data,DataVersion=DATA_VERSION))


def main(out):
    world=out/'fixture/saves/Palette Lab'
    if world.exists(): raise FileExistsError(f'Use a fresh output for a fresh fixture: {world}')
    blocks=build_layout()
    assert set(PALE+COOL+WARM)<=set(c['block_id'] for c in blocks)
    create_world(world)
    pack_path=world/'datapacks'/PACK
    pack_path.parent.mkdir(parents=True)
    commands=[]; checks=[]
    for c in blocks:
        at=f"{c['x']} {c['y']} {c['z']} minecraft:{c['state']}"
        commands.append('setblock '+at)
        checks.append(f'execute unless block {at} run return fail')
    commands.append('execute if function palette_lab:verify run data modify storage palette_lab:state ready set value 1b')
    checks.append('return 1')
    with ZipFile(pack_path,'w',ZIP_DEFLATED) as z:
        z.writestr('pack.mcmeta',json.dumps({'pack':{'description':'Palette Lab | clear noon material reference structures',
                                                   'min_format':[121,0],'max_format':[121,0]}}))
        z.writestr('data/minecraft/tags/function/tick.json','{"values":["palette_lab:wait"]}')
        z.writestr('data/palette_lab/function/wait.mcfunction',
            'execute unless data storage palette_lab:state ready if entity @a if loaded -24 65 -6 if loaded 24 65 6 run function palette_lab:build\n')
        for name,lines in [('build',commands),('verify',checks)]:
            z.writestr(f'data/palette_lab/function/{name}.mcfunction','\n'.join(lines)+'\n')
    manifest=dict(version='26.3',ground_y=GROUND,seed=732431,time=6000,weather='clear',front='south',
                  blocks=blocks,counts=dict(Counter(c['structure'] for c in blocks)))
    (out/'layout.json').write_text(json.dumps(manifest,separators=(',',':')),encoding='utf8')
    print(world, len(blocks),'blocks',manifest['counts'])


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out',type=Path,required=True)
    main(parser.parse_args().out)
