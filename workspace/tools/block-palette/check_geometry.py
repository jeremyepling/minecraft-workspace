"""Measure seam localization against projected face corners on the labelled F2 pier."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
from PIL import Image

from geometry import UNIT, fit_plane, project, transform


def evaluate(data):
    fixture=json.loads((data/'texture-test/saved-faces.json').read_text())
    screenshot=data/'workshop/in-game.png'
    assert hashlib.sha256(screenshot.read_bytes()).hexdigest()==fixture['source_screenshot_sha256']
    image=np.asarray(Image.open(screenshot).convert('RGB'))
    faces={(x,y):np.array(r['quad']) for r in fixture['samples'] for x,y,_ in [r['world_xyz']]
           if -24<=x<=-18 and 65<=y<=80}
    outline=[faces[key][k] for k,key in enumerate([(-24,80),(-18,80),(-18,65),(-24,65)])]
    base=transform(outline)
    spec={'name':'pier','outline':outline}
    report=[]
    for estimate,origin in [((7.35,15.2),(.32,.33)),((6.5,17.1),(-.34,.26)),((7.8,14.8),(.15,-.45))]:
        nx,ny=estimate
        h=base@np.array([[1/nx,0,origin[0]/nx],[0,1/ny,origin[1]/ny],[0,0,1]])
        fit=fit_plane(image,spec,h)
        metrics={}
        for name,model in [('seed',h),('seam_fit',np.array(fit['grid_to_image']))]:
            errors=[]
            for quad in faces.values():
                ij=np.floor(project(np.linalg.inv(model),quad.mean(0)))
                pred=project(model,UNIT+ij)
                errors.extend(np.linalg.norm(pred-quad,axis=1).tolist())
            metrics[name]={'median_corner_px':float(np.median(errors)),'p95_corner_px':float(np.percentile(errors,95))}
        report.append(dict(estimated_grid=estimate,initial_offset=origin,**metrics))
    return dict(faces=len(faces),input='Pier outer quadrilateral, approximate pitch and shifted origin; per-face corners used only for scoring.',runs=report)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data',type=Path,required=True)
    parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args()
    report=evaluate(args.data)
    args.out.write_text(json.dumps(report,indent=2))
    print(json.dumps(report))
