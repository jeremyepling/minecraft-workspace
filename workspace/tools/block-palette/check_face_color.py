"""Calibrate and independently check whole-face color rejection on atlas and saved F2 faces."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
from PIL import Image

from check_atlas_controls import control
from detail import Bank,MIN_SCORE,MIN_LEAD,sample,transform
from face_color import BASE_LIMIT,FaceColor
from match import cast_estimate,correct
from morphology import ShapeBank


def simulated(bank,gate,seed,count):
    rng=np.random.default_rng(seed)
    errors=[]
    for i,(tile,name) in enumerate(zip(bank.images,bank.names)):
        batch=np.stack([control(tile,name,rng) for _ in range(count)])
        distances,_,usable=gate.compare(batch,BASE_LIMIT)
        errors.extend(distances[usable,i].tolist())
    return np.array(errors)


def summarize(scores,truth,allowed):
    ranked=np.argsort(-np.where(allowed,scores,-np.inf),axis=1,kind='stable')
    rows=np.arange(len(truth))
    a,b=ranked[:,0],ranked[:,1]
    correct=(a==truth)&allowed[rows,a]
    accepts=(allowed.sum(1)>=2)&(scores[rows,a]>=MIN_SCORE)&(scores[rows,a]-scores[rows,b]>=MIN_LEAD)
    return dict(first_correct=int(correct.sum()),accepted=int(accepts.sum()),accepted_correct=int((correct&accepts).sum()))


def check(data,out):
    config=json.loads((data/'stone-survey/selected-config.json').read_text())
    spec=config['detail']
    bank=Bank(data/'26.3/atlas.json',config['groups'][spec['group']]+spec['include'],spec['method'])
    gate=FaceColor(bank.images)
    calibration=simulated(bank,gate,6731,32)
    heldout=simulated(bank,gate,29853,24)
    # Use independent true world labels, including dark and shaded faces.
    fixture=json.loads((data/'texture-test/saved-faces.json').read_text())
    shot=data/'workshop/in-game.png'
    assert hashlib.sha256(shot.read_bytes()).hexdigest()==fixture['source_screenshot_sha256']
    image=Image.open(shot).convert('RGB')
    gains,wb=cast_estimate(image,[],[0,0,*image.size])
    rgb=np.asarray(image)
    quads=[f['quad'] for f in fixture['samples']]
    raw=np.stack([np.rint(sample(rgb,transform(q),[[0,0,1,1]])[0]).astype('uint8') for q in quads])
    fixed=np.asarray(correct(Image.fromarray(raw.reshape(-1,16,3)),gains)).reshape(raw.shape)
    aliases={'smooth_quartz':'quartz_block_bottom','polished_basalt':'polished_basalt_side'}
    labels=[f['block_id'].split(':')[-1] for f in fixture['samples']]
    truth=np.array([bank.names.index(aliases.get(s,s)) for s in labels])
    limit=BASE_LIMIT if wb['confidence']=='moderate' else BASE_LIMIT*1.5
    _,allowed,usable=gate.compare(fixed,limit)
    shapes=ShapeBank(bank)
    scores=np.vstack([shapes.review(bank.scores(fixed[i:i+128])[0],shapes.distances(fixed[i:i+128]),MIN_SCORE,MIN_LEAD)
                      for i in range(0,len(fixed),128)])
    kept=int(allowed[np.arange(len(truth)),truth].sum())
    report=dict(limit=BASE_LIMIT,calibration=dict(seed=6731,total=32*len(bank.names),usable=len(calibration),
                    p99_5=float(np.percentile(calibration,99.5))),
                heldout=dict(seed=29853,total=24*len(bank.names),usable=len(heldout),
                    true_color_rejected=int((heldout>BASE_LIMIT).sum())),
                saved_f2=dict(total=len(truth),usable=int(usable.sum()),limit=limit,
                    true_texture_survived=kept,before=summarize(scores,truth,np.ones_like(allowed)),
                    after=summarize(scores,truth,allowed)))
    assert BASE_LIMIT==np.ceil(report['calibration']['p99_5'])
    # User-reviewed negative examples. These names are evaluation labels only.
    run=data/'front-grid'
    reviewed=json.loads((run/'review-cells.json').read_text())
    results=json.loads((run/'grid-matches.json').read_text())
    assert hashlib.sha256((run/'geometry.json').read_bytes()).hexdigest()==results['geometry_sha256']
    geometry=json.loads((run/'geometry.json').read_text())
    rectangles={(p['name'],*c['ij']):c['tile_rect'] for p in geometry['planes'] for c in p['cells'] if 'tile_rect' in c}
    face_sheet=correct(Image.open(run/geometry['crops']).convert('RGB'),np.array(results['color_check']['linear_gains']))
    by_key={(c['plane'],*c['ij']):c for c in results['cells']}
    expected={'F2':{'pink_glazed_terracotta'},'F9':{'mud_bricks','end_stone_bricks'}}
    report['material_feedback']={}
    for r in reviewed:
        if r['id'] in expected:
            key=r['plane'],*r['ij']
            cell=by_key[key]
            tile=np.asarray(face_sheet.crop(rectangles[key]))[None]
            distance,allowed,_=gate.compare(tile,results['color_check']['limit'])
            removed={}
            for name in sorted(expected[r['id']]):
                i=bank.names.index(name)
                assert not allowed[0,i]
                removed[name]=round(float(distance[0,i]),2)
            assert expected[r['id']].isdisjoint((cell['texture'],cell['runner_up']))
            report['material_feedback'][r['id']]=dict(excluded=removed,remaining=[cell['texture'],cell['runner_up']])
    # Dark or clipped crops cannot support a hard color verdict.
    for v in (0,255):
        _,eligible,reliable=gate.compare(np.full((1,16,16,3),v),BASE_LIMIT)
        assert eligible.all() and not reliable.any()
    out.write_text(json.dumps(report,indent=2))
    print(json.dumps(report))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data',type=Path,required=True)
    parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args()
    check(args.data,args.out)
