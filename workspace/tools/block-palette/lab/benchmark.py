"""Choose one stage-2 method on a validation view, then score a separate holdout once."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np

from project_faces import extract
from detail import Bank,MIN_SCORE,MIN_LEAD
from face_color import FaceColor,BASE_LIMIT
from morphology import ShapeBank
from render_profile import RenderProfile
from geometry import face
from match import cast_estimate,correct
from PIL import Image


VARIANTS=('atlas','brightness','examples','combined')


def data(root,view,split):
    rows=extract(root,view)
    mask=np.array([r['split']==split for r in rows])
    with np.load(root/'measurements'/f'{view}.npz') as f:
        tiles=f['fitted'][mask]
        exact=f['exact'][mask]
    selected=[r for r in rows if r['split']==split]
    return tiles,exact,selected


def setup(root,atlas):
    tools=Path(__file__).resolve().parents[1]
    cfg=json.loads((tools/'workshop-regions.json').read_text())
    layout=json.loads((root/'layout.json').read_text())
    # Preserve the original competing materials, even if absent from this save.
    names=sorted({b['side_texture'] for b in layout['blocks']}|{'smooth_stone_slab_side'})
    cfg['detail']['include']=sorted(set(cfg['detail']['include']+names))
    cfg.pop('roi',None); cfg.pop('neutral_anchors',None)
    bank=Bank(atlas,cfg['groups']['masonry']+cfg['detail']['include'],{'filter':'sharp','step':.1})
    if not set(names)<=set(bank.names):
        raise ValueError(f'Unmapped lab faces: {set(names)-set(bank.names)}')
    return cfg,bank,ShapeBank(bank),FaceColor(bank.images)


def metrics(scores,allowed,rows,names):
    actual=np.array([r['label'] for r in rows])
    masked=np.where(allowed,scores,-np.inf)
    order=np.argsort(-masked,axis=1,kind='stable')
    first,second=order[:,0],order[:,1]
    ix=np.arange(len(rows))
    pred=np.array(names)[first]
    correct=allowed[ix,first]&(pred==actual)
    accept=(allowed.sum(1)>=2)&(scores[ix,first]>=MIN_SCORE)&(scores[ix,first]-scores[ix,second]>=MIN_LEAD)
    classes={}
    for name in sorted(set(actual)):
        matches=actual==name
        classes[name]=dict(n=int(matches.sum()),correct=int(correct[matches].sum()),
                           accepted=int(accept[matches].sum()),accepted_correct=int((correct[matches]&accept[matches]).sum()))
    corner=[r['corner_px'] for r in rows]
    return dict(n=len(rows),correct=int(correct.sum()),macro=float(np.mean([c['correct']/c['n'] for c in classes.values()])),
                accepted=int(accept.sum()),accepted_correct=int((accept&correct).sum()),classes=classes,
                median_corner_px=float(np.median(corner)),p95_corner_px=float(np.percentile(corner,95)))


def compare(bank,shapes,color,prof,tiles,rows,limit,methods,case_predictions=None):
    scored={m:[] for m in methods}
    masks=[]
    for start in range(0,len(tiles),96):
        batch=tiles[start:start+96]
        base=shapes.review(bank.scores(batch)[0],shapes.distances(batch),MIN_SCORE,MIN_LEAD)
        brightness,examples=prof.evidence(bank,batch)
        mask=color.compare(batch,limit)[1]
        masks.append(mask)
        for method in methods:
            scored[method].append(prof.adjust(base,brightness,examples,method,mask))
    mask=np.vstack(masks)
    reports={}
    for m,ss in scored.items():
        scores=np.vstack(ss)
        reports[m]=metrics(scores,mask,rows,bank.names)
        if case_predictions is not None:
            winners=np.where(mask,scores,-np.inf).argmax(axis=1)
            case_predictions[m]=[bank.names[k] if valid else None for k,valid in zip(winners,mask.any(1))]
    return reports


def color_limit(root,view):
    wb=json.loads((root/'measurements'/f'{view}.json').read_text())['white_balance']
    return BASE_LIMIT if wb['confidence']=='moderate' else BASE_LIMIT*1.5


def calibrate(root,atlas):
    cfg,bank,shapes,color=setup(root,atlas)
    train_tiles=[]; train_rows=[]
    for view in ('front','left'):
        _,exact,rows=data(root,view,'train')
        train_tiles.extend(exact); train_rows.extend(rows)
    prof=RenderProfile.fit(bank,np.stack(train_tiles),[r['label'] for r in train_rows])
    tiles,_,rows=data(root,'right','validation')
    validation=compare(bank,shapes,color,prof,tiles,rows,color_limit(root,'right'),VARIANTS)
    # Choose by equal-weight per-material accuracy. Break ties with fewer
    # wrong accepted calls, then more correct accepted calls, then simpler method.
    def rank(m):
        r=validation[m]
        return (r['macro'],r['accepted_correct']-r['accepted'],r['accepted_correct'])
    prof.variant=max(VARIANTS,key=rank)
    prof.save(root/'clear-noon-south.npz')
    (root/'lab-materials.json').write_text(json.dumps(cfg,indent=2))
    report=dict(method=prof.variant,candidates=len(bank.names),training_samples=len(train_rows),
                training_coordinates=len({(r['x'],r['y'],r['z']) for r in train_rows}),
                training_views=['front','left'],validation_view='right',holdout_view='elevated',
                gain=prof.gain,model_sha256=hashlib.sha256((root/'clear-noon-south.npz').read_bytes()).hexdigest(),
                validation=validation)
    (root/'selection.json').write_text(json.dumps(report,indent=2))
    print({k:(v['correct'],v['n'],round(v['macro'],3)) for k,v in validation.items()},'selected',prof.variant)


def test(root,atlas):
    selection=json.loads((root/'selection.json').read_text())
    assert hashlib.sha256((root/'clear-noon-south.npz').read_bytes()).hexdigest()==selection['model_sha256']
    prof=RenderProfile.load(root/'clear-noon-south.npz')
    _,bank,shapes,color=setup(root,atlas)
    assert prof.names==bank.names
    tiles,exact,rows=data(root,'elevated','test')
    methods=tuple(dict.fromkeys(('atlas',prof.variant)))
    report={}
    for key,inputs in [('t1_grid',tiles),('known_corners',exact)]:
        report[key]=compare(bank,shapes,color,prof,inputs,rows,color_limit(root,'elevated'),methods)
    (root/'holdout.json').write_text(json.dumps(report,indent=2))
    print('holdout', {k:(v['correct'],v['n'],round(v['macro'],3)) for k,v in report['t1_grid'].items()})


def transfer(root,atlas,methods=None):
    """An additional, different construction in vanilla lighting with known face corners."""
    dataset=atlas.parent.parent
    f=json.loads((dataset/'texture-test/saved-faces.json').read_text())
    shot=dataset/'workshop/in-game.png'
    assert hashlib.sha256(shot.read_bytes()).hexdigest()==f['source_screenshot_sha256']
    im=Image.open(shot).convert('RGB')
    gains,wb=cast_estimate(im,[],[0,0,*im.size])
    rgb=np.asarray(im)
    tiles=np.stack([face(rgb,r['quad'],16) for r in f['samples']])
    tiles=np.asarray(correct(Image.fromarray(tiles.reshape(-1,16,3)),gains)).reshape(tiles.shape)
    aliases={'smooth_quartz':'quartz_block_bottom','polished_basalt':'polished_basalt_side'}
    ids=[r['block_id'].split(':')[-1] for r in f['samples']]
    rows=[dict(label=aliases.get(n,n),corner_px=0) for n in ids]
    prof=RenderProfile.load(root/'clear-noon-south.npz')
    _,bank,shapes,color=setup(root,atlas)
    report=compare(bank,shapes,color,prof,tiles,rows,
                   BASE_LIMIT if wb['confidence']=='moderate' else BASE_LIMIT*1.5,
                   methods or tuple(dict.fromkeys(('atlas',prof.variant))))
    if methods is None:
        (root/'transfer.json').write_text(json.dumps(report,indent=2))
    print('transfer', {k:(v['correct'],v['n'],round(v['macro'],3)) for k,v in report.items()})
    return report


def refine(root,atlas):
    prof=RenderProfile.load(root/'clear-noon-south.npz')
    _,bank,shapes,color=setup(root,atlas)
    tiles,_,rows=data(root,'right','validation')
    methods=('atlas','guarded')
    dev=compare(bank,shapes,color,prof,tiles,rows,color_limit(root,'right'),methods)
    other=transfer(root,atlas,methods)
    def safe(r):
        a,b=r['atlas'],r['guarded']
        return b['correct']>=a['correct'] and b['accepted']-b['accepted_correct']<=a['accepted']-a['accepted_correct']
    # Fix the choice before accessing the fifth, opposite-facing capture.
    prof.variant='guarded' if safe(dev) and safe(other) else 'atlas'
    prof.save(root/'tested-profile.npz')
    (root/'refinement.json').write_text(json.dumps(dict(selected=prof.variant,validation=dev,workshop=other,
        model_sha256=hashlib.sha256((root/'tested-profile.npz').read_bytes()).hexdigest()),indent=2))
    print('refinement selected',prof.variant,'right',[(m,s['correct'],s['n']) for m,s in dev.items()])


def rear(root,atlas):
    decision=json.loads((root/'refinement.json').read_text())
    assert decision['model_sha256']==hashlib.sha256((root/'tested-profile.npz').read_bytes()).hexdigest()
    prof=RenderProfile.load(root/'tested-profile.npz')
    _,bank,shapes,color=setup(root,atlas)
    tiles,exact,rows=data(root,'rear','test')
    # Include the predeclared guarded challenger even when validation kept the baseline.
    methods=('atlas','guarded')
    cases={}
    result={k:compare(bank,shapes,color,prof,inputs,rows,color_limit(root,'rear'),methods,cases if k=='t1_grid' else None)
            for k,inputs in [('t1_grid',tiles),('known_corners',exact)]}
    audit=[dict(**r,predictions={m:v[i] for m,v in cases.items()}) for i,r in enumerate(rows)]
    (root/'rear-predictions.json').write_text(json.dumps(audit,indent=2))
    (root/'rear-test.json').write_text(json.dumps(result,indent=2))
    print('rear',[(k,s['correct'],s['n']) for k,s in result['t1_grid'].items()])


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('action',choices=['calibrate','test','transfer','refine','rear'])
    for arg in ['root','atlas']:p.add_argument('--'+arg,type=Path,required=True)
    args=p.parse_args()
    {'calibrate':calibrate,'test':test,'transfer':transfer,'refine':refine,'rear':rear}[args.action](args.root,args.atlas)
