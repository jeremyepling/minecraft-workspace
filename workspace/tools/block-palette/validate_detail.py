"""Compare spatial and mean-color matching on independently labelled Minecraft F2 faces."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

import numpy as np
from PIL import Image

from detail import Bank, MIN_LEAD, MIN_SCORE, review_shapes, sample, search, transform


def counts(truth, predictions, accepted, names):
    stats = {}
    for label in sorted(set(truth)):
        actual = truth == label
        got = predictions == label
        stats[label] = {
            'actual': int(actual.sum()), 'first': int((actual & got).sum()),
            'predicted': int(got.sum()), 'accepted_correct': int((accepted & actual & got).sum()),
            'accepted_predictions': int((accepted & got).sum()),
            'mistaken_for': dict(Counter(names[i] for i in predictions[actual & ~got]).most_common(4)),
        }
    correct = predictions == truth
    return {'count':len(truth),'correct':int(correct.sum()),'accepted':int(accepted.sum()),
            'accepted_correct':int((accepted & correct).sum()),
            'classes':{names[k]:v for k,v in stats.items()}}


def scan_pier(image, bank, faces, bounds, targets, shapes=None):
    x0,x1=bounds['x']
    y0,y1=bounds['y']
    subset={(x,y):r for r in faces for x,y,_ in [r['world_xyz']] if x0<=x<=x1 and y0<=y<=y1}
    quad=[subset[key]['quad'][k] for k,key in enumerate([(x0,y1),(x1,y1),(x1,y0),(x0,y0)])]
    surface={'name':'saved garage pier','quad':quad,'grid':bounds['estimated_grid']}
    hits,trials=search(image,surface,bank)
    if shapes is not None:
        review_shapes(image,bank,shapes,hits)
    found={}
    # Assign each proposed center to its true cell in the facade plane. If two
    # compete for one actual block, keep the higher-scoring proposal.
    for r in sorted(hits,key=lambda t:-t['score']):
        u,v,w,h=r['box']
        key=(x0+int((u+w/2)*(x1-x0+1)),y1-int((v+h/2)*(y1-y0+1)))
        if key in subset:
            found.setdefault(key,r)
    truth={key:r['block_id'].removeprefix('minecraft:') for key,r in subset.items()}
    accepted={k:v['texture'] for k,v in found.items() if v['accepted']}
    return {'actual_faces':len(truth),'estimated_grid':surface['grid'],'true_grid':[x1-x0+1,y1-y0+1],
            'alignments':trials,'accepted_distinct_faces':len(accepted),
            'accepted_correct':sum(label==truth[k] for k,label in accepted.items()),
            'targets':{target:{'actual':sum(v==target for v in truth.values()),
                              'accepted_predictions':sum(v==target for v in accepted.values()),
                              'accepted_correct':sum(v==target==truth[k] for k,v in accepted.items())}
                       for target in targets}}


def evaluate(atlas, config, screenshot, fixture, output):
    settings=json.loads(config.read_text(encoding='utf8'))
    spec=settings['detail']
    bank=Bank(atlas,settings['groups'][spec['group']]+spec.get('include',[]))
    data=json.loads(fixture.read_text(encoding='utf8'))
    if hashlib.sha256(screenshot.read_bytes()).hexdigest()!=data['source_screenshot_sha256']:
        raise ValueError('Screenshot does not match the labelled fixture')
    rgb=np.asarray(Image.open(screenshot).convert('RGB'))
    patches, labels=[], []
    aliases={'smooth_quartz':'quartz_block_bottom', 'polished_basalt':'polished_basalt_side'}
    for face in data['samples']:
        block=face['block_id'].removeprefix('minecraft:')
        labels.append(bank.names.index(aliases.get(block,block)))
        patches.append(sample(rgb,transform(face['quad']),[[0,0,1,1]])[0])
    truth=np.array(labels)
    patches=np.stack(patches)
    # Permute RGB triplets together in the sampled interior. Mean, spread and
    # histogram are preserved within each face; only positions are destroyed.
    shuffled=patches.copy()
    rng=np.random.default_rng(4519)
    for face in shuffled:
        area=face[2:14,2:14].copy().reshape(144,3)
        face[2:14,2:14]=area[rng.permutation(144)].reshape(12,12,3)
    result={'screenshot_sha256':data['source_screenshot_sha256'],'candidates':len(bank.names),
            'face_alignment':'saved-world projection, one fixed pose per face',
            'score_floor':MIN_SCORE,'lead_floor':MIN_LEAD,'class_key':'atlas texture on the rendered side'}
    for name, views in [('f2',patches),('shuffled_f2',shuffled)]:
        patterns, colors=zip(*(bank.scores(views[i:i+128]) for i in range(0,len(views),128)))
        patterns=np.vstack(patterns)
        colors=np.vstack(colors)
        ranked=np.argsort(-patterns,axis=1,kind='stable')
        first,second=ranked[:,0],ranked[:,1]
        rows=np.arange(len(truth))
        lead=patterns[rows,first]-patterns[rows,second]
        accepted=(patterns[rows,first]>=MIN_SCORE) & (lead>=MIN_LEAD)
        result[name]={
            'spatial':counts(truth,first,accepted,bank.names),
            'mean_color':counts(truth,colors.argmin(axis=1),np.ones(len(truth),bool),bank.names),
        }
    if 'validation_pier' in spec:
        result['approximate_grid_f2']=scan_pier(rgb,bank,data['samples'],spec['validation_pier'],spec['report_textures'])
    output.parent.mkdir(parents=True,exist_ok=True)
    output.write_text(json.dumps(result,indent=2)+'\n',encoding='utf8')
    for method, stats in result['f2'].items():
        print(method, stats['correct'], '/', stats['count'], {n:stats['classes'][n]['first'] for n in spec.get('report_textures',[]) if n in stats['classes']})


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for arg in ['atlas','config','screenshot','fixture','out']:
        parser.add_argument('--'+arg,required=True,type=Path)
    args=parser.parse_args()
    evaluate(args.atlas,args.config,args.screenshot,args.fixture,args.out)
