"""Select a matcher before looking at the reference, using a labelled Minecraft F2."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
from PIL import Image

from detail import Bank, sample, transform
from validate_detail import scan_pier


METHODS={
    'Previous spatial matcher':{},
    'Dense spatial':{'step':.1},
    'Dense with contrast':{'step':.1,'filter':'contrast'},
    'Dense with clarity':{'step':.1,'filter':'clarity'},
    'Dense with sharpening':{'step':.1,'filter':'sharp'},
    'Dense with 384 pairs':{'step':.1,'pairs':384},
    'Dense correlation':{'step':.1,'descriptor':'correlation'},
}


def evaluate(args):
    data=json.loads(args.fixture.read_text())
    if hashlib.sha256(args.screenshot.read_bytes()).hexdigest()!=data['source_screenshot_sha256']:
        raise ValueError('Wrong screenshot for fixture')
    survey=json.loads(args.config.read_text())
    cfg=json.loads((args.config.parent/survey['base']).read_text())
    spec=cfg['detail']
    spec['surfaces']+=survey['additional_surfaces']
    spec['include']+=survey['include']
    spec['report_textures']=survey['targets']
    targets=spec['report_textures']
    raw=np.asarray(Image.open(args.screenshot).convert('RGB'))
    patches=np.stack([sample(raw,transform(r['quad']),[[0,0,1,1]])[0] for r in data['samples']])
    aliases={'smooth_quartz':'quartz_block_bottom','polished_basalt':'polished_basalt_side'}
    ids=[r['block_id'].split(':')[-1] for r in data['samples']]
    truth=np.array([aliases.get(n,n) for n in ids])
    def exact(pred):
        return dict(correct=int((truth==pred).sum()),total=len(truth),targets={
            n:dict(correct=int(((truth==n)&(pred==n)).sum()),actual=int((truth==n).sum()),
                   predicted=int((pred==n).sum())) for n in targets})
    ranked=[]
    for name,method in METHODS.items():
        bank=Bank(args.atlas,cfg['groups'][spec['group']]+spec['include'],method)
        scores,dist=zip(*(bank.scores(patches[i:i+128]) for i in range(0,len(truth),128)))
        names=np.array(bank.names)
        known=exact(names[np.vstack(scores).argmax(1)])
        if not ranked:
            mean=exact(names[np.vstack(dist).argmin(1)])
        scan=scan_pier(raw,bank,data['samples'],spec['validation_pier'],targets)
        counts=list(scan['targets'].values())
        f1=2*sum(r['accepted_correct'] for r in counts)/sum(r['actual']+r['accepted_predictions'] for r in counts)
        ranked.append(dict(name=name,method=method,stone_f1=f1,aligned=known,pier=scan))
        print(name,round(f1,3),known['correct'],flush=True)
    ranked.sort(key=lambda r:(-r['stone_f1'],-r['aligned']['correct']))
    winner=ranked[0]
    args.out.mkdir(parents=True,exist_ok=True)
    report=dict(selection='Micro F1 on requested textures on the approximate-grid pier; ties by full F2 aligned correct count.',
                atlas_candidates=len(names),source_sha256=data['source_screenshot_sha256'],ranked=ranked,aligned_mean_color=mean)
    (args.out/'ranking.json').write_text(json.dumps(report,indent=2))
    spec['method']=winner['method']
    (args.out/'selected-config.json').write_text(json.dumps(cfg,indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ['atlas','config','fixture','screenshot','out']:
        p.add_argument('--'+arg,type=Path,required=True)
    evaluate(p.parse_args())
