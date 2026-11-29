"""Score the fixed crops exported by geometry.py. Grid coordinates are read-only."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

from detail import Bank, MIN_LEAD, MIN_SCORE
from match import cast_estimate, correct
from morphology import ShapeBank
from face_color import BASE_LIMIT,FaceColor


def classify(image_path,geometry_path,atlas,config_path,output,profile_path=None):
    model=json.loads(geometry_path.read_text())
    rgb_path=geometry_path.parent/model['crops']
    for path,key in ((image_path,'image_sha256'),(rgb_path,'crops_sha256')):
        if hashlib.sha256(path.read_bytes()).hexdigest()!=model[key]:
            raise ValueError(f'Input differs from geometry export: {path}')
    tools_dir=Path(__file__).resolve().parent
    config=json.loads((config_path or tools_dir/'workshop-regions.json').read_text())
    spec=config['detail']
    if config_path is None:
        spec['include']+=['smooth_stone_slab_side']
        reference=json.loads((tools_dir/'front-planes.json').read_text())['image_sha256']
        if model['image_sha256']!=reference:
            config.pop('neutral_anchors',None)
            config.pop('roi',None)
    methods=spec.get('method',{'filter':'sharp','step':.1})
    bank=Bank(atlas,config['groups'][spec['group']]+spec.get('include',[]),methods)
    shapes=ShapeBank(bank)
    color=FaceColor(bank.images)
    profile=None
    if profile_path:
        from render_profile import RenderProfile
        profile=RenderProfile.load(profile_path)
    original=ImageOps.exif_transpose(Image.open(image_path)).convert('RGB')
    gains,cast=cast_estimate(original,config.get('neutral_anchors',[]),config.get('roi',[0,0,*original.size]))
    limit=BASE_LIMIT if cast['confidence']=='moderate' else BASE_LIMIT*1.5
    sheet=correct(Image.open(rgb_path).convert('RGB'),gains)
    cells=[(p['name'],c) for p in model['planes'] for c in p['cells'] if 'tile_rect' in c]
    records=[]
    for i in range(0,len(cells),128):
        group=cells[i:i+128]
        tiles=np.stack([np.asarray(sheet.crop(c['tile_rect'])) for _,c in group])
        scores=shapes.review(bank.scores(tiles)[0],shapes.distances(tiles),MIN_SCORE,MIN_LEAD)
        distances,allowed,reliable=color.compare(tiles,limit)
        if profile is not None:
            scores=profile.score(bank,tiles,scores,allowed)
        for (name,cell),row,dist,mask,usable in zip(group,scores,distances,allowed,reliable):
            order=np.argsort(-row,kind='stable')
            eligible=order[mask[order]]
            a=int(eligible[0]) if len(eligible) else None
            b=int(eligible[1]) if len(eligible)>1 else None
            lead=float(row[a]-row[b]) if b is not None else None
            prior=[dict(texture=bank.names[k],distance=round(float(dist[k]),2),excluded=not bool(mask[k]))
                   for k in order[:2]]
            records.append(dict(plane=name,ij=cell['ij'],texture=bank.names[a] if a is not None else None,
                                runner_up=bank.names[b] if b is not None else None,score=float(row[a]) if a is not None else None,
                                lead=lead,accepted=bool(lead is not None and lead>=MIN_LEAD and row[a]>=MIN_SCORE),
                                color_usable=bool(usable),color_excluded=int((~mask).sum()),before_color=prior))
    output.parent.mkdir(parents=True,exist_ok=True)
    output.write_text(json.dumps(dict(geometry_sha256=hashlib.sha256(geometry_path.read_bytes()).hexdigest(),
                                      render_profile=dict(method=profile.variant,sha256=hashlib.sha256(profile_path.read_bytes()).hexdigest()) if profile else None,
                                      candidates=len(bank.names),score_floor=MIN_SCORE,lead_floor=MIN_LEAD,
                                      color_check=dict(metric='Euclidean a*b* distance at common linear Y=0.20',
                                                       limit=limit,white_balance=cast,linear_gains=gains.tolist()),
                                      cells=records),indent=1))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for arg in ['image','geometry','atlas','out']: parser.add_argument('--'+arg,type=Path,required=True)
    parser.add_argument('--config',type=Path)
    parser.add_argument('--profile',type=Path,help='Clear-noon rendered-example calibration for comparable lighting')
    args=parser.parse_args()
    classify(args.image,args.geometry,args.atlas,args.config,args.out,args.profile)
