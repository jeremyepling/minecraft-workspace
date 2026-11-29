"""Verify palette ground truth in the saved Java 26.3 world, including empty apertures."""
import argparse
from functools import lru_cache
import gzip
import io
import json
from pathlib import Path
import struct
import zlib


def read_nbt(blob):
    stream=io.BytesIO(blob)
    def number(fmt):
        return struct.unpack('>'+fmt, stream.read(struct.calcsize('>'+fmt)))[0]
    def string():
        return stream.read(number('H')).decode('utf8',errors='replace')
    def tag(kind):
        if 1<=kind<=6: return number('bhiqfd'[kind-1])
        if kind==7: return stream.read(number('i'))
        if kind==8: return string()
        if kind==9:
            subtype=number('B')
            return [tag(subtype) for _ in range(number('i'))]
        if kind==10:
            result={}
            while subtype:=number('B'):
                name=string()
                result[name]=tag(subtype)
            return result
        if kind in (11,12): return [number('i' if kind==11 else 'q') for _ in range(number('i'))]
        raise ValueError(f'Unexpected NBT type {kind}')
    root=number('B')
    string()
    return tag(root)


def region_reader(world):
    region=world/'dimensions/minecraft/overworld/region'
    @lru_cache(maxsize=None)
    def chunk(cx,cz):
        with (region/f'r.{cx//32}.{cz//32}.mca').open('rb') as file:
            file.seek(4*((cz%32)*32+cx%32))
            sector=int.from_bytes(file.read(3),'big')
            if not sector: raise ValueError(f'Missing chunk {cx},{cz}')
            file.seek(sector*4096)
            size=int.from_bytes(file.read(4),'big')
            kind=file.read(1)
            if kind!=b'\2': raise ValueError(f'Unexpected region compression {kind!r}')
            nbt=read_nbt(zlib.decompress(file.read(size-1)))
        assert (nbt['xPos'],nbt['zPos'])==(cx,cz) and nbt['DataVersion']==5023
        return {s['Y']:s['block_states'] for s in nbt['sections'] if 'block_states' in s}
    def get(x,y,z):
        section=chunk(x//16,z//16).get(y//16)
        if section is None: return 'air',{}
        palette=section['palette']
        idx=0
        if len(palette)>1:
            bits=max(4,(len(palette)-1).bit_length())
            entries=64//bits
            position=(x%16)+16*(z%16)+256*(y%16)
            idx=(section['data'][position//entries]>>(bits*(position%entries)))&((1<<bits)-1)
        value=palette[idx]
        if isinstance(value,str): return value.removeprefix('minecraft:'),{}
        return value.get('id',value.get('')).removeprefix('minecraft:'),value.get('properties',{})
    return get


def verify(layout,world):
    spec=json.loads(layout.read_text())
    cells={(b['x'],b['y'],b['z']):b for b in spec['blocks']}
    ground=spec['ground_y']
    at=region_reader(world)
    # 26.3 omits default properties in its saved block palettes.
    defaults={'smooth_stone_slab':{'waterlogged':'false','type':'bottom'},
              'polished_basalt':{'axis':'y'},'pink_glazed_terracotta':{'facing':'north'}}
    checked_air=checked_ground=0
    x_values,y_values,z_values=zip(*cells)
    for x in range(min(x_values)-1,max(x_values)+2):
        for z in range(min(z_values)-1,max(z_values)+2):
            assert at(x,ground,z)[0]=='smooth_stone',(x,ground,z)
            checked_ground+=1
            for y in range(ground+1,max(y_values)+2):
                pos=(x,y,z)
                block,props=at(*pos)
                if pos not in cells:
                    assert block=='air',(pos,block)
                    checked_air+=1
                    continue
                expected=cells[pos]
                assert block==expected['block_id'],(pos,expected,block)
                if '[' in expected['state']:
                    want=dict(p.split('=') for p in expected['state'].split('[')[1][:-1].split(','))
                    state=defaults.get(block,{})|{k:str(v).lower() for k,v in props.items()}
                    assert all(state.get(k)==v for k,v in want.items()),(pos,state,want)
    def saved(name):
        return read_nbt(gzip.decompress((world/f'data/minecraft/{name}.dat').read_bytes()))['data']
    clock=saved('world_clocks')['minecraft:overworld']['total_ticks']
    weather=saved('weather')
    rules=saved('game_rules')
    assert clock%24000==6000 and not weather['raining'] and not weather['thundering']
    assert not rules['minecraft:advance_time'] and not rules['minecraft:advance_weather']
    gen=saved('world_gen_settings')['dimensions']['minecraft:overworld']['generator']
    assert gen['type']=='minecraft:flat' and gen['settings']['layers'][-1]['block']=='minecraft:smooth_stone'
    return dict(blocks=len(cells),expected_air=checked_air,ground=checked_ground,structures=spec['counts'],
                time=clock%24000,weather='clear',advance_time=False,advance_weather=False,flat_surface='smooth_stone')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ['layout','world','out']: parser.add_argument('--'+key,type=Path,required=True)
    args=parser.parse_args()
    report=verify(args.layout,args.world)
    args.out.write_text(json.dumps(report,indent=2))
    print(report)
