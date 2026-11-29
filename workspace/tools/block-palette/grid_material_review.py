"""Compare fixed face crops with their atlas candidates for a geometry review set."""
import argparse
import hashlib
import json
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw

from grid_review import PAPER, INK, MUTED, font


def read(path):
    return json.loads(path.read_text(encoding='utf8'))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def render(run,atlas_path):
    model=read(run/'geometry.json')
    results=read(run/'grid-matches.json')
    feedback=read(run/'alignment-feedback.json')
    review=read(run/'review-cells.json')
    signature=digest(run/'geometry.json')
    if any(obj['geometry_sha256']!=signature for obj in (results,feedback)):
        raise ValueError('Material results or feedback refer to a different geometry revision')
    if feedback['image_sha256']!=model['image_sha256'] or digest(run/model['crops'])!=model['crops_sha256']:
        raise ValueError('Image or crop fingerprint differs from the reviewed geometry')
    atlas=read(atlas_path)
    atlas_image=Image.open(atlas_path.parent/atlas['atlas']).convert('RGB')
    textures={t['id'].split('/')[-1]:t for t in atlas['textures']}
    sheet=Image.open(run/model['crops']).convert('RGB')
    faces={(p['name'],*c['ij']):c for p in model['planes'] for c in p['cells'] if 'tile_rect' in c}
    predictions={(r['plane'],*r['ij']):r for r in results['cells']}
    approvals={r['id']:r for r in feedback['feedback'] if r['stage']=='geometry' and r['status']=='approved'}
    board=Image.new('RGB',(1340,130+285*((len(review)+2)//3)),PAPER)
    draw=ImageDraw.Draw(board)
    draw.text((25,17),'Front façade  /  material review',font=font(35,True),fill=INK,anchor='lt')
    draw.text((26,74),'T1 fixed crop at left. A and B are the first two atlas candidates. Each card gives the material verdict.',font=font(21),fill=MUTED,anchor='lt')
    for k,r in enumerate(review):
        key=r['plane'],*r['ij']
        face=faces[key]
        pred=predictions[key]
        approval=approvals.get(r['id'])
        if face['quad']!=r['new'] or (approval and (approval['quad']!=face['quad'] or
                (approval['plane'],*approval['ij'])!=key)):
            raise ValueError(f"Outdated review coordinates for {r['id']}")
        x=20+440*(k%3)
        y=115+285*(k//3)
        draw.rounded_rectangle((x,y,x+426,y+272),10,fill='white',outline='#cbd1cb')
        draw.text((x+14,y+13),f"{r['id']}   {r['location']}",font=font(20,True),fill=INK,anchor='lt')
        verdict='Pass' if pred['accepted'] else 'Unresolved'
        status='Outline approved' if approval else 'Outline proposed'
        draw.text((x+14,y+45),f'{status}   ·   Material {verdict.lower()}',font=font(17),fill=MUTED,anchor='lt')
        images=[sheet.crop(face['tile_rect'])]
        labels=['Fixed crop']
        for letter,name in [('A',pred['texture']),('B',pred['runner_up'])]:
            if name is None:
                images.append(None)
                labels.append(f'{letter}  No eligible tile')
                continue
            u,v,w,h=textures[name]['rect']
            images.append(atlas_image.crop((u,v,u+w,v+h)))
            labels.append(f"{letter}  {name.replace('_',' ')}")
        for j,(im,label) in enumerate(zip(images,labels)):
            xx=x+14+138*j
            if im is not None:
                board.paste(im.resize((96,96),Image.Resampling.NEAREST),(xx,y+78))
            lines=['']
            for word in label.split():
                trial=(lines[-1]+' '+word).strip()
                if lines[-1] and draw.textlength(trial,font=font(16,True))>126: lines.append(word)
                else: lines[-1]=trial
            draw.multiline_text((xx,y+180),'\n'.join(lines),font=font(16,True),fill=INK,spacing=1)
        values=[f"{key.capitalize()} {pred[key]:.2f}" for key in ('score','lead') if pred[key] is not None]
        draw.text((x+14,y+244),'    '.join(values),font=font(15),fill=MUTED,anchor='lt')
    board.save(run/'material-review.png')
    changed=[]
    for r in review:
        key=r['plane'],*r['ij']
        pred=predictions[key]
        removed=[v for v in pred.get('before_color',[]) if v['excluded']]
        if removed:
            changed.append((r,faces[key],pred,removed))
    if changed:
        limit=results['color_check']['limit']
        board=Image.new('RGB',(1010,117+238*len(changed)),PAPER)
        draw=ImageDraw.Draw(board)
        draw.text((22,16),'Which tiles failed the color check?',font=font(32,True),fill=INK)
        draw.text((22,69),f'Color distances above {limit:g} are excluded. The two remaining guesses are ranked by texture.',font=font(19),fill=MUTED)
        for i,(r,face,pred,removed) in enumerate(changed):
            y=108+238*i
            draw.rounded_rectangle((16,y,993,y+222),9,fill='white',outline='#cbd1cb')
            draw.text((30,y+8),f"{r['id']}   {r['location']}",font=font(22,True),fill=INK)
            cols=[(30,'Fixed crop',None,sheet.crop(face['tile_rect']))]
            for j,item in enumerate(removed):
                cols.append((215+j*177,f"Excluded · {item['distance']:.1f}",item['texture'],None))
            for j,name in enumerate([pred['texture'],pred['runner_up']]):
                if name: cols.append((598+j*190,'First guess' if j==0 else 'Second guess',name,None))
            for x,title,name,tile in cols:
                draw.text((x,y+46),title,font=font(17,True),fill=MUTED)
                if name:
                    u,v,w,h=textures[name]['rect']
                    tile=atlas_image.crop((u,v,u+w,v+h))
                board.paste(tile.resize((90,90),Image.Resampling.NEAREST),(x,y+77))
                if name:
                    draw.multiline_text((x,y+171),'\n'.join(textwrap.wrap(name.replace('_',' '),19)),font=font(16),fill=INK)
        board.save(run/'color-review.png')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run',type=Path,required=True)
    parser.add_argument('--atlas',type=Path,required=True)
    args=parser.parse_args()
    render(args.run,args.atlas)
