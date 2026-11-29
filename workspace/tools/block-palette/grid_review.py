"""Render old and fitted cell outlines using identical image windows for comparison."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from geometry import UNIT,bilinear,face,project


PAPER='#f4f3ee'
INK='#203133'
MUTED='#516364'
OLD='#ffb54a'
NEW='#00dfbc'


def font(size,bold=False):
    return ImageFont.truetype('segoeuib.ttf' if bold else 'segoeui.ttf',size)


def line(draw,points,color,width=2):
    verts=[tuple(p) for p in points]
    draw.line(verts+verts[:1],fill=color,width=width)


def tag(draw,xy,text):
    x,y=xy
    draw.rounded_rectangle((x-19,y-13,x+19,y+13),4,fill=INK)
    draw.text((x,y-1),text,font=font(16,True),fill='white',anchor='mm')


def draw_card(board,origin,r,photo,src,plane):
    x,y=origin
    d=ImageDraw.Draw(board)
    d.rounded_rectangle((x,y,x+613,y+408),9,fill='white',outline='#cbd1cb')
    tag(d,(x+35,y+26),r['id'])
    d.text((x+66,y+14),r['location'],font=font(22,True),fill=INK,anchor='lt')
    old,new=np.array(r['old']),np.array(r['new'])
    mid=(old.mean(0)+new.mean(0))/2
    w,h=78,46
    left,top=np.round(mid-[w/2,h/2]).astype(int)
    cut=photo.crop((left,top,left+w,top+h)).resize((281,166),Image.Resampling.NEAREST)
    for n,(quad,color,title) in enumerate([(old,OLD,'Previous sample'),(new,NEW,'Fitted block')]):
        bx=x+17+299*n
        d.text((bx,y+54),title,font=font(16,True),fill=MUTED,anchor='lt')
        im=cut.copy()
        pts=(quad-[left,top])*[281/w,166/h]
        line(ImageDraw.Draw(im),pts,color,2)
        board.paste(im,(bx,y+79))
    d.text((x+17,y+262),'Neighboring cells on the flattened plane',font=font(16,True),fill=MUTED,anchor='lt')
    d.text((x+474,y+262),'Block face',font=font(16,True),fill=MUTED,anchor='lt')
    i,j=r['ij']
    width,height,ppu=438,101,48
    lo=np.array([i+.5-width/(2*ppu),j+.5-height/(2*ppu)])
    grid=np.stack(np.meshgrid(np.arange(width)+.5,np.arange(height)+.5),axis=-1)/ppu+lo
    hmat=np.array(plane['grid_to_image'])
    strip=Image.fromarray(np.uint8(bilinear(src,project(hmat,grid)).round()))
    dr=ImageDraw.Draw(strip,'RGBA')
    for c in plane['cells']:
        ci,cj=c['ij']
        if abs(ci-i)>5 or abs(cj-j)>2 or c['visible_fraction']<.60: continue
        line(dr,(UNIT+[ci,cj]-lo)*ppu,(255,255,255,145),1)
    line(dr,(UNIT+[i,j]-lo)*ppu,NEW,2)
    board.paste(strip,(x+17,y+291))
    tile=Image.fromarray(face(src,new,16)).resize((101,101),Image.Resampling.NEAREST)
    board.paste(tile,(x+474,y+291))


def main(args):
    photo=Image.open(args.image).convert('RGB')
    src=np.asarray(photo)
    info=json.loads((args.out/'geometry.json').read_text())
    old=json.loads(args.samples.read_text())
    assert info['image_sha256']==old['source_sha256']==hashlib.sha256(args.image.read_bytes()).hexdigest()
    layout=json.loads(args.layout.read_text())
    planes={p['name']:p for p in info['planes']}
    rows=[]
    for item in old['samples']:
        name=layout['samples'][item['id']]
        p=planes[name]
        h=np.array(p['grid_to_image'])
        q=np.array(item['quad'])
        coords=project(np.linalg.inv(h),q.mean(0))
        ij=np.floor(coords).astype(int).tolist()
        fitted=next(c for c in p['cells'] if c['ij']==ij)
        rows.append(dict(id=item['id'],location=item['location'],plane=name,old=item['quad'],new=fitted['quad'],
                         ij=ij,visible_fraction=fitted['visible_fraction'],center_shift_px=(np.mean(fitted['quad'],axis=0)-q.mean(0)).round(2).tolist()))
    (args.out/'review-cells.json').write_text(json.dumps(rows,indent=2))
    for filename,which,cols in [('alignment-review.png',('F1','F2','F4','F9'),2),
                                ('all-nine.png',tuple(r['id'] for r in rows),3)]:
        board=Image.new('RGB',(36+cols*628,120+((len(which)+cols-1)//cols)*425),PAPER)
        d=ImageDraw.Draw(board)
        d.text((24,20),'Front façade  /  block boundary review',font=font(35,True),fill=INK,anchor='lt')
        d.text((25,74),'Orange shows the earlier sample. Teal follows the fitted wall grid. Both close-ups show the same pixels.',font=font(21),fill=MUTED,anchor='lt')
        for k,fid in enumerate(which):
            r=next(r for r in rows if r['id']==fid)
            draw_card(board,(21+k%cols*628,113+k//cols*425),r,photo,src,planes[r['plane']])
        board.save(args.out/filename,optimize=True)
    locator=photo.crop((320,76,963,821)).resize((965,1118),Image.Resampling.LANCZOS)
    d=ImageDraw.Draw(locator,'RGBA')
    def pos(q): return (np.asarray(q)-[320,76])*[965/643,1118/745]
    for plane in planes.values():
        for c in plane['cells']:
            if 'tile_rect' in c:
                line(d,pos(c['quad']),(62,245,210,130),1)
    for r in rows:
        pts=pos(r['new'])
        line(d,pts,OLD,3)
        x,y=pts.mean(0)
        tag(d,(x+30,y-14),r['id'])
    locator.save(args.out/'facade-grid.png',optimize=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for arg in ['image','samples','layout','out']:parser.add_argument('--'+arg,type=Path,required=True)
    main(parser.parse_args())
