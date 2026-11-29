"""Audit a reported example against known faces. The supplied label is evaluation-only."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from detail import Bank, MIN_LEAD, MIN_SCORE, sample, transform, font, review_shapes
from match import cast_estimate,correct
from morphology import ShapeBank
from validate_detail import scan_pier
from survey_sheet import build
from types import SimpleNamespace


OFFSETS=[(x/16,y/16,1,1) for x in (0,-2,2,-4,4) for y in (0,-2,2,-4,4)]


def classify(image,quads,offsets,bank,shapes):
    outputs={}
    for start in range(0,len(quads),12):
        tiles=[]
        for quad,(dx,dy) in zip(quads[start:start+12],offsets[start:start+12]):
            boxes=[(x+dx,y+dy,w,h) for x,y,w,h in OFFSETS]
            tiles.append(sample(image,transform(quad),boxes))
        patches=np.stack(tiles)
        base=bank.scores(patches.reshape(-1,16,16,3))[0].reshape(len(tiles),len(OFFSETS),-1)
        spatial=base[:,0]
        registered=base.max(1)
        dist=shapes.distances(patches[:,0])
        for method,scores in [('original',spatial),('shape_only',-dist),('shape_and_original',shapes.review(spatial,dist,MIN_SCORE,MIN_LEAD)),
                              ('registration',registered),('shape_and_registration',shapes.combine(registered,dist))]:
            outputs.setdefault(method,[]).append(scores)
    return {name:np.vstack(parts) for name,parts in outputs.items()}


def stats(scores,truth,names):
    order=np.argsort(-scores,axis=1)
    ix=np.arange(len(scores))
    pred=names[order[:,0]]
    accepted=(scores[ix,order[:,0]]>=MIN_SCORE)&(scores[ix,order[:,0]]-scores[ix,order[:,1]]>=MIN_LEAD)
    return dict(correct=int((pred==truth).sum()),total=len(pred),accepted=int(accepted.sum()),
                accepted_correct=int((accepted&(pred==truth)).sum()),classes={
                    n:{'correct':int(((truth==n)&(pred==n)).sum()),'actual':int((truth==n).sum()),
                       'predictions':int((pred==n).sum())} for n in ('stone','cobblestone','mossy_cobblestone')})


def run(args):
    d=args.data
    survey=d/'stone-survey'
    config=json.loads((survey/'selected-config.json').read_text())
    spec=config['detail']
    bank=Bank(d/'26.3/atlas.json',config['groups'][spec['group']]+spec['include'],spec['method'])
    names=np.array(bank.names)
    shapes=ShapeBank(bank)
    fixture=json.loads((d/'texture-test/saved-faces.json').read_text())
    shot=d/'workshop/in-game.png'
    assert hashlib.sha256(shot.read_bytes()).hexdigest()==fixture['source_screenshot_sha256']
    image=np.asarray(Image.open(shot).convert('RGB'))
    faces=fixture['samples']
    alias={'smooth_quartz':'quartz_block_bottom','polished_basalt':'polished_basalt_side'}
    ids=[f['block_id'].split(':')[-1] for f in faces]
    truth=np.array([alias.get(n,n) for n in ids])
    assert set(truth)<=set(names)
    rng=np.random.default_rng(8341)
    result={}
    for setting,offsets in [('aligned',np.zeros((len(faces),2))),('displaced',rng.choice([-3,3],(len(faces),2))/16)]:
        scores=classify(image,[f['quad'] for f in faces],offsets,bank,shapes)
        result[setting]={method:stats(s,truth,names) for method,s in scores.items()}
    original=Image.open(survey/'reference.jpg').convert('RGB')
    gains,_=cast_estimate(original,config['neutral_anchors'],config['roi'])
    rgb=np.asarray(correct(original,gains))
    scan=json.loads((survey/'face-matches.json').read_text())
    hits=scan['distinct_patches']
    # This is the original user-reviewed patch, even if later passes pick a different example.
    marker=next(r.copy() for r in hits if r['quad']==[[344.39,680.08],[361.85,681.17],[360.98,700.0],[343.46,699.02]])
    marker.update(marker.get('positional',{}))
    out=classify(rgb,[marker['quad']],[(0,0)],bank,shapes)
    result['marker']={'historical':marker.copy(),'user_label':'cobblestone','methods':{}}
    for method,s in out.items():
        order=np.argsort(-s[0])
        result['marker']['methods'][method]={n:{'rank':int(np.where(order==i)[0][0]+1),'score':round(float(s[0,i]),4)}
            for i,n in enumerate(names) if i in order[:3] or n in ('stone','cobblestone','mossy_cobblestone')}
    args.out.mkdir(parents=True,exist_ok=True)
    result['estimated_grid']={name:scan_pier(image,bank,faces,spec['validation_pier'],spec['report_textures'],model)
                              for name,model in [('original',None),('shape_review',shapes)]}
    review={'reference_sha256':hashlib.sha256((survey/'reference.jpg').read_bytes()).hexdigest(),
            'quad':marker['quad'],'texture':'cobblestone','source':'user feedback'}
    revised=args.out/'revised-survey'
    revised.mkdir(exist_ok=True)
    (revised/'reviewed-example.json').write_text(json.dumps(review,indent=2))
    review_shapes(rgb,bank,shapes,hits)
    scan['review_shapes']=True
    for name in scan['targets']:
        matches=[r for r in hits if r['texture']==name]
        scan['targets'][name]={'wins':len(matches),'accepted':sum(r['accepted'] for r in matches)}
    (revised/'face-matches.json').write_text(json.dumps(scan,indent=2))
    (revised/'selected-config.json').write_text(json.dumps(config,indent=2))
    build(SimpleNamespace(out=revised,image=survey/'reference.jpg',atlas=d/'26.3/atlas.json'))
    (args.out/'marker-check.json').write_text(json.dumps(result,indent=2))
    patch=sample(rgb,transform(marker['quad']),[[0,0,1,1]])[0]
    board=Image.new('RGB',(750,260),'#17232a')
    dr=ImageDraw.Draw(board)
    dr.text((18,14),'Garage front pier · marker 3',font=font(24),fill='white')
    for i,(im,label) in enumerate([(Image.fromarray(np.uint8(patch)),'Reference patch'),
            (bank.images[bank.names.index('cobblestone')],'Cobblestone'),
            (bank.images[bank.names.index('stone')],'Stone'),
            (bank.images[bank.names.index('mossy_cobblestone')],'Mossy cobblestone')]):
        x=18+184*i
        board.paste(im.resize((150,150),Image.Resampling.NEAREST),(x,62))
        dr.text((x,221),label,font=font(17),fill='white')
    board.save(args.out/'marker-3.png')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--data',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True)
    run(p.parse_args())
