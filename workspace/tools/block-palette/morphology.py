"""Compare phase-independent stone shapes against rendered variants of each atlas tile."""
import numpy as np
from PIL import Image

from check_atlas_controls import control
from detail import Y


def descriptors(rgb):
    # Relative luminance preserves the difference between rough cobble and quiet
    # stone when the whole face is in shadow. Remove broad directional shading.
    lum=np.log(np.maximum(rgb @ Y, 5))
    yy,xx=np.mgrid[-7.5:8.5,-7.5:8.5]
    for axis in (xx,yy):
        slope=(lum*axis).sum((1,2))/np.square(axis).sum()
        lum-=slope[:,None,None]*axis
    flat=lum.reshape(len(lum),-1)
    span=np.percentile(flat,90,axis=1)-np.percentile(flat,10,axis=1)
    cols=[np.log(np.maximum(span,.01))]
    shape=lum/np.maximum(span,.025)[:,None,None]
    for radius in (1,2,3):
        center=shape[:,3:13,3:13]
        def neighbor(dx,dy):
            return shape[:,3+dy:13+dy,3+dx:13+dx]
        # Bidirectional curvature along four axes. A ridge or straight mortar
        # seam can respond along one axis. A rounded island responds across axes.
        diag=max(1,round(radius/np.sqrt(2)))
        bends=np.stack([center-(neighbor(dx,dy)+neighbor(-dx,-dy))*.5
                        for dx,dy in ((radius,0),(0,radius),(diag,diag),(diag,-diag))])
        bright=np.maximum(bends.min(0),0)
        dark=np.maximum((-bends).min(0),0)
        gradients=[np.abs(center-neighbor(dx,dy)).mean((1,2)) for dx,dy in ((radius,0),(0,radius))]
        cols.extend([bright.mean((1,2)),dark.mean((1,2)),(bright>.12).mean((1,2)),
                     (dark>.12).mean((1,2)),np.minimum(*gradients),np.maximum(*gradients)])
    chroma=(rgb[:,:,:,1]-(rgb[:,:,:,0]+rgb[:,:,:,2])*.5)/np.maximum(rgb.mean(3),10)
    cols.append(chroma.std((1,2)))
    return np.stack(cols,axis=1).astype('f')


class ShapeBank:
    def __init__(self,bank):
        rng=np.random.default_rng(6387)
        examples=[]
        for tile,name in zip(bank.images,bank.names):
            views=[]
            for _ in range(48):
                offset=rng.integers(-5,6,size=2)
                shifted=Image.fromarray(np.roll(np.asarray(tile),offset,(0,1)))
                views.append(control(shifted,name,rng))
            examples.append(descriptors(np.asarray(views,dtype=float)))
        features=np.stack(examples)
        flat=features.reshape(-1,features.shape[-1])
        scale=np.maximum(np.percentile(flat,85,axis=0)-np.percentile(flat,15,axis=0),.02)
        # Contrast is one independent measurement; the remaining features
        # describe multiple correlated aspects of size, shape and direction.
        scale[0]/=2.5
        self.scale=scale.astype('f')
        self.examples=features/self.scale

    def distances(self,patches):
        flat=self.examples.reshape(-1,self.examples.shape[-1])
        query=descriptors(np.asarray(patches,dtype=float))/self.scale
        d=np.maximum(0,(query**2).sum(1)[:,None]+(flat**2).sum(1)-2*query@flat.T)
        d=d.reshape(len(query),*self.examples.shape[:2])
        return np.sqrt(np.partition(d,2,axis=2)[:,:,:3].mean(2)/flat.shape[1])

    def combine(self,spatial,dist):
        # Keep a strong atlas registration. For weaker registrations let the
        # typical shape of the material penalize implausible positional matches.
        return spatial-np.clip(1-spatial,0,1)*np.minimum(dist,3)

    def review(self,spatial,dist,score_floor,lead_floor):
        top=np.partition(spatial,-2,axis=1)[:,-2:]
        confident=(top[:,1]>=score_floor)&(top[:,1]-top[:,0]>=lead_floor)
        return np.where(confident[:,None],spatial,self.combine(spatial,dist))
