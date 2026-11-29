"""Draw the passing stone candidates on the source and compare their atlas patches."""
import argparse
import csv
import hashlib
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps

from detail import Bank, font, sample, transform
from match import cast_estimate, correct


COLORS=['#f4cb74','#69d8cc','#a3bfff','#e397e8','#ffb390','#75baff','#e0d8a0','#b9dc7b','#d8baff','#f58b98']


def build(args):
    out=args.out
    report=json.loads((out/'face-matches.json').read_text())
    cfg=json.loads((out/'selected-config.json').read_text())
    spec=cfg['detail']
    original=ImageOps.exif_transpose(Image.open(args.image)).convert('RGB')
    gains,_=cast_estimate(original,cfg['neutral_anchors'],cfg['roi'])
    rgb=np.asarray(correct(original,gains))
    bank=Bank(args.atlas,cfg['groups'][spec['group']]+spec['include'],spec['method'])
    names=spec['report_textures']
    best={}
    for name in names:
        matches=[r for r in report['distinct_patches'] if r['texture']==name and r['accepted']]
        if matches:
            best[name]=max(matches,key=lambda r:(r['accepted'],r['score']))
    sheet=Image.new('RGB',(1460,900),'#182028')
    draw=ImageDraw.Draw(sheet)
    draw.text((26,16),'Stone matches on the reference',font=font(31),fill='white')
    draw.text((26,61),'Outlines show passing patches. Numbers locate the examples at right.',font=font(17),fill='#cad6df')
    source=original.copy()
    painter=ImageDraw.Draw(source)
    for r in report['distinct_patches']:
        if r['accepted'] and r['texture'] in names:
            points=[tuple(v) for v in r['quad']]
            painter.line(points+points[:1],fill=COLORS[names.index(r['texture'])],width=2)
    crop=source.crop((115,76,960,830)).resize((845,754))
    sheet.paste(crop,(26,98))
    # Stagger labels around clustered samples; leaders terminate at the true center.
    occupied=[]
    for idx,name in enumerate(names):
        if name not in best:
            continue
        q=np.asarray(best[name]['quad']).mean(axis=0)
        x,y=q[0]-115+26,q[1]-76+98
        for radius in (20,42,65,95):
            choices=[(x+radius*np.cos(a),y+radius*np.sin(a)) for a in np.arange(0,6.28,.55)]
            pos=next((p for p in choices if 41<p[0]<856 and 115<p[1]<837 and all(np.hypot(p[0]-a,p[1]-b)>31 for a,b in occupied)),None)
            if pos: break
        if pos is None: pos=(x,y)
        occupied.append(pos)
        a,b=pos
        draw.line((x,y,a,b),fill=COLORS[idx],width=2)
        draw.ellipse((a-13,b-13,a+13,b+13),fill='#182028',outline=COLORS[idx],width=2)
        draw.text((a,b),str(idx+1),anchor='mm',font=font(14),fill='white')
    draw.text((902,69),'Texture',font=font(16),fill='#cad6df')
    draw.text((1190,69),'Sample     Atlas      Passing patches',font=font(16),fill='#cad6df')
    for idx,name in enumerate(names):
        r=best.get(name)
        y=99+idx*76
        draw.line((901,y-2,1439,y-2),fill='#39444c')
        label='Smooth stone slab side' if name=='smooth_stone_slab_side' else name.replace('_',' ').capitalize()
        draw.text((905,y+7),f'{idx+1}   {label}',font=font(18),fill=COLORS[idx])
        if r is None:
            draw.text((905,y+36),'Unresolved',font=font(15),fill='#b9c2c9')
            draw.text((1340,y+17),'0',font=font(24),fill='white')
            continue
        draw.text((905,y+36),r['surface'],font=font(15),fill='#b9c2c9')
        patch=sample(rgb,transform(r['quad']),[[0,0,1,1]])
        i=bank.names.index(name)
        k=int(bank.scores(patch,variants=True)[0,i].argmax())
        tile=Image.fromarray(np.rot90(np.asarray(bank.images[i]),k//2))
        if k%2: tile=tile.filter(ImageFilter.GaussianBlur(.85))
        for x,im in [(1193,Image.fromarray(np.uint8(patch[0]))),(1261,tile)]:
            sheet.paste(im.resize((55,55),Image.Resampling.NEAREST),(x,y+7))
        draw.text((1340,y+17),str(report['targets'][name]['accepted']),font=font(24),fill='white')
    caption='Only patches meeting both thresholds are shown beside atlas textures.'
    review_path=out/'reviewed-example.json'
    if review_path.exists():
        review=json.loads(review_path.read_text())
        if hashlib.sha256(args.image.read_bytes()).hexdigest()!=review['reference_sha256']:
            raise ValueError('Reviewed example belongs to another reference image')
        xy=np.asarray(review['quad']).mean(axis=0)+[-115+26,-76+98]
        x,y=xy
        draw.line((x,y,x-42,y-16),fill='white',width=2)
        draw.ellipse((x-55,y-29,x-29,y-3),fill='#182028',outline='white',width=2)
        draw.text((x-42,y-16),'R',anchor='mm',font=font(14),fill='white')
        caption=f"R   {review['texture'].capitalize()} · your identification at the original marker 3"
    draw.text((26,864),caption,font=font(16),fill='#cad6df')
    sheet.save(out/'stone-map.png')
    if not (out/'ranking.json').exists():
        return
    ranking=json.loads((out/'ranking.json').read_text())
    with (out/'per-stone-benchmark.csv').open('w',newline='',encoding='utf8') as f:
        writer=csv.writer(f)
        writer.writerow(['method','texture','aligned_correct','aligned_actual','aligned_predicted','pier_accepted_correct','pier_actual','pier_accepted_predictions'])
        for run in ranking['ranked']:
            for name in names:
                a=run['aligned']['targets'][name]
                b=run['pier']['targets'][name]
                writer.writerow([run['name'],name,a['correct'],a['actual'],a['predicted'],b['accepted_correct'],b['actual'],b['accepted_predictions']])


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for arg in ['image','out','atlas']:
        parser.add_argument('--'+arg,type=Path,required=True)
    build(parser.parse_args())
