"""Check the chosen matcher on distorted atlas tiles, including rare slab and slate faces."""
import argparse
import io
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

from detail import Bank


def control(tile, name, rng):
    # Side faces of upright slabs keep their horizontal seam.
    quarter_turns=rng.choice([0,2]) if name=='smooth_stone_slab_side' else rng.integers(4)
    tf=Image.fromarray(np.rot90(np.asarray(tile),quarter_turns))
    w,h=rng.integers(9,22,size=2)
    tf=tf.resize((w,h),Image.Resampling.BILINEAR).filter(ImageFilter.GaussianBlur(rng.uniform(.15,.8)))
    a=np.asarray(tf).astype(float)
    slope=np.linspace(-1,1,h)[:,None,None]*rng.uniform(-12,12)
    rgb=(a*rng.uniform(.5,1.03)*rng.uniform(.92,1.1,3)+slope+rng.normal(0,1.7,a.shape))
    im=Image.fromarray(np.uint8(np.clip(rgb,0,255)))
    stream=io.BytesIO()
    im.save(stream,'JPEG',quality=int(rng.integers(55,87)))
    stream.seek(0)
    with Image.open(stream) as jpeg:
        rect=(rng.uniform(-.6,.6),rng.uniform(-.6,.6),w+rng.uniform(-.6,.6),h+rng.uniform(-.6,.6))
        return np.asarray(jpeg.transform((16,16),Image.Transform.EXTENT,rect,Image.Resampling.BILINEAR))


def run(args):
    cfg=json.loads((args.out/'selected-config.json').read_text())
    spec=cfg['detail']
    bank=Bank(args.atlas,cfg['groups'][spec['group']]+spec['include'],spec['method'])
    rng=np.random.default_rng(237198)
    patches=np.stack([control(tile,name,rng) for name,tile in zip(bank.names,bank.images) for _ in range(24)])
    scores=np.vstack([bank.scores(patches[i:i+128])[0] for i in range(0,len(patches),128)])
    predicted=np.array(bank.names)[scores.argmax(1)]
    truth=np.repeat(bank.names,24)
    rows={}
    for n in spec['report_textures']:
        rows[n]=dict(correct=int(((truth==n)&(predicted==n)).sum()),actual=24,predictions=int((predicted==n).sum()))
    report=dict(method=spec['method'],seed=237198,source='Synthetic distorted atlas positives and distractors',total=len(patches),targets=rows)
    (args.out/'atlas-controls.json').write_text(json.dumps(report,indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--atlas',type=Path,required=True)
    parser.add_argument('--out',type=Path,required=True)
    run(parser.parse_args())
