"""Extract a known-world diagnostic crop and a T1 seam-fitted crop from real captures."""
import hashlib
import json
from collections import defaultdict
from pathlib import Path
import sys

import numpy as np
from PIL import Image

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from geometry import UNIT,face,fit_plane,project,transform
from match import cast_estimate,correct


def camera_project(xyz,pose):
    yaw,pitch=np.radians(pose['yaw_pitch_deg'])
    forward=np.array([-np.sin(yaw)*np.cos(pitch),-np.sin(pitch),np.cos(yaw)*np.cos(pitch)])
    right=np.array([-np.cos(yaw),0,-np.sin(yaw)])
    up=np.cross(right,forward)
    rel=np.asarray(xyz)-pose['eye_world']
    w,h=pose['image_size']
    focal=h/(2*np.tan(np.radians(pose['vertical_fov_deg'])/2))
    return np.stack([w/2+focal*(rel@right)/(rel@forward),h/2-focal*(rel@up)/(rel@forward)],axis=-1)


def south_quad(x,y,z):
    return np.array([[x,y+1,z+1],[x+1,y+1,z+1],[x+1,y,z+1],[x,y,z+1]],dtype=float)


def north_quad(x,y,z):
    return np.array([[x+1,y+1,z],[x,y+1,z],[x,y,z],[x+1,y,z]],dtype=float)


def clear_rays(blocks,eye,starts):
    """Voxel traversal from face toward eye. Exclude even partially hidden test patches."""
    low=blocks.min(0)
    high=blocks.max(0)
    solid=np.zeros(high-low+1,bool)
    solid[tuple((blocks-low).T)]=True
    direction=eye-starts
    sign=np.sign(direction).astype(int)
    xyz=np.floor(starts).astype(int)
    delta=np.full(direction.shape,np.inf)
    np.divide(1.,np.abs(direction),out=delta,where=direction!=0)
    boundary=xyz+(sign>0)
    distance=np.full(direction.shape,np.inf)
    np.divide(boundary-starts,direction,out=distance,where=direction!=0)
    visible=np.ones(len(starts),bool)
    active=np.arange(len(starts))
    while len(active):
        inside=((xyz[active]>=low)&(xyz[active]<=high)).all(1)
        active=active[inside]
        occupied=solid[tuple((xyz[active]-low).T)]
        visible[active[occupied]]=False
        active=active[~occupied]
        axes=distance[active].argmin(1)
        before_eye=distance[active,axes]<1
        active,axes=active[before_eye],axes[before_eye]
        xyz[active,axes]+=sign[active,axes]
        distance[active,axes]+=delta[active,axes]
    return visible


def partition(block):
    # The same physical block is always in the same split, even across viewpoints.
    key=','.join(str(block[k]) for k in ('x','y','z'))
    bucket=int.from_bytes(hashlib.sha256(key.encode()).digest()[:4],'big')%4
    return ('train','train','validation','test')[bucket]


def extract(root,view):
    layout=json.loads((root/'layout.json').read_text())
    pose=json.loads((root/'captures'/f'{view}.json').read_text())
    image=Image.open(root/'captures'/f'{view}.png').convert('RGB')
    assert image.size==tuple(pose['image_size'])
    sources=layout['blocks']
    coords=np.array([[b[k] for k in ('x','y','z')] for b in sources])
    occupied={tuple(p) for p in coords}
    eye=np.array(pose['eye_world'])
    north=eye[2]<coords[:,2].min()
    dz=-1 if north else 1
    active=[]; rays=[]
    sample_grid=np.linspace(.035,.965,5)
    u,v=np.meshgrid(sample_grid,sample_grid)
    for b,(x,y,z) in zip(sources,coords):
        plane_z=z if north else z+1
        if (x,y,z+dz) in occupied or dz*(eye[2]-plane_z)<=0: continue
        q=camera_project((north_quad if north else south_quad)(x,y,z),pose)
        if np.any(q<1) or np.any(q>=np.array(image.size)-1): continue
        if np.linalg.norm(q-np.roll(q,1,axis=0),axis=1).min()<8: continue
        active.append((b,q))
        rays.append(np.column_stack((x+u.ravel(),y+v.ravel(),np.full(u.size,plane_z+dz*.00001))))
    if not active: raise ValueError(f'No visible wall faces: {view}')
    visible=clear_rays(coords,eye,np.concatenate(rays)).reshape(len(active),-1).all(1)
    groups=defaultdict(list)
    for (b,q),ok in zip(active,visible):
        if ok: groups[b['structure'],b['z']].append((b,q))
    rgb=np.asarray(image)
    gains,wb=cast_estimate(image,[],[0,0,*image.size])
    fitted=[]; exact=[]; rows=[]
    for (_,z),observed in groups.items():
        xs=[b['x'] for b,q in observed]; ys=[b['y'] for b,q in observed]
        nx=max(xs)-min(xs)+1; ny=max(ys)-min(ys)+1
        if min(nx,ny)<3 or len(observed)<12: continue
        x=max(xs)+1 if north else min(xs)
        y=max(ys)+1
        plane_z=z if north else z+1
        outline=camera_project([[x,y,plane_z],[x+dz*nx,y,plane_z],
                                [x+dz*nx,y-ny,plane_z],[x,y-ny,plane_z]],pose)
        coarse=transform(outline)@np.array([[1/(1.06*nx),0,.31/nx],[0,1/(.94*ny),-.28/ny],[0,0,1]])
        plane=fit_plane(rgb,{'name':'north' if north else 'south','outline':outline},coarse)
        h=np.array(plane['grid_to_image'])
        inv=np.linalg.inv(h)
        for b,q in observed:
            cell=np.floor(project(inv,q.mean(0)))
            predicted=project(h,UNIT+cell)
            exact.append(face(rgb,q,16)); fitted.append(face(rgb,predicted,16))
            rows.append(dict(x=b['x'],y=b['y'],z=z,structure=b['structure'],label=b['side_texture'],
                             split=partition(b),quad=q.round(2).tolist(),fitted_quad=predicted.round(2).tolist(),
                             corner_px=float(np.linalg.norm(predicted-q,axis=1).mean())))
    if not rows: raise ValueError(f'No planes large enough to fit: {view}')
    out=root/'measurements'; out.mkdir(exist_ok=True)
    def normalized(tiles):
        merged=Image.fromarray(np.stack(tiles).reshape(-1,16,3))
        return np.asarray(correct(merged,gains)).reshape(-1,16,16,3)
    np.savez_compressed(out/f'{view}.npz',fitted=normalized(fitted),exact=normalized(exact))
    (out/f'{view}.json').write_text(json.dumps(dict(white_balance=wb,rows=rows),indent=1))
    return rows
