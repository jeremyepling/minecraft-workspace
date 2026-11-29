"""Optional material evidence calibrated on labelled in-game views in matching lighting."""
import numpy as np

from detail import features,MIN_SCORE,MIN_LEAD
from match import Y


def mean_rgb(tiles):
    return np.asarray(tiles,dtype=np.float32)[:,2:-2,2:-2].mean(axis=(1,2))/255.


class RenderProfile:
    def __init__(self,names,tiles,labels,gain,variant,atlas_sha256):
        self.names=list(names)
        self.tiles=np.asarray(tiles,dtype=np.uint8)
        self.labels=np.asarray(labels,dtype=str)
        self.gain=float(gain)
        self.variant=variant
        self.atlas_sha256=atlas_sha256
        self.indices={name:np.flatnonzero(self.labels==name) for name in set(self.labels)}
        self.appearance=mean_rgb(self.tiles)
        self.luma,self.pairs,*_=features(self.tiles)

    @classmethod
    def fit(cls,bank,tiles,labels):
        atlas=mean_rgb([np.asarray(tile) for tile in bank.images])
        truth=np.array([bank.names.index(label) for label in labels])
        # One common exposure for the same face direction and weather. Use a
        # median so a few shadowed blocks do not set exposure for the entire wall.
        gain=np.median((mean_rgb(tiles)@Y+.012)/(atlas[truth]@Y+.012))
        examples=[]
        for label in sorted(set(labels)):
            ids=np.flatnonzero(np.array(labels)==label)
            examples.extend(ids[np.linspace(0,len(ids)-1,min(32,len(ids))).astype(int)])
        return cls(bank.names,tiles[examples],np.array(labels)[examples],gain,'combined',bank.atlas_sha256)

    def evidence(self,bank,tiles):
        colors=mean_rgb(tiles)
        atlas=mean_rgb([np.asarray(tile) for tile in bank.images])
        expected=np.clip(atlas*self.gain,0,1)
        for i,name in enumerate(bank.names):
            if name in self.indices:
                expected[i]=np.median(self.appearance[self.indices[name]],axis=0)
        penalty=np.abs(np.log((colors@Y+.025)[:,None]/(expected@Y+.025)[None,:]))
        penalty=np.minimum(penalty,1.4)*.52
        luma,pairs,*_=features(tiles)
        similarity=.68*(luma@self.luma.T)+.32*(pairs@self.pairs.T)
        color_error=np.abs(colors[:,None]-self.appearance).mean(axis=2)
        similarity=.97*similarity-.8*color_error
        rendered=np.full((len(tiles),len(bank.names)),-np.inf)
        for i,name in enumerate(bank.names):
            if name in self.indices:
                rendered[:,i]=similarity[:,self.indices[name]].max(1)
        return penalty,rendered

    @staticmethod
    def adjust(base,penalty,rendered,variant,allowed=None):
        if variant=='atlas': return base
        if variant=='brightness': return base-penalty
        if variant=='examples': return np.maximum(base,rendered)
        if variant=='combined': return np.maximum(base,rendered)-penalty
        if variant=='guarded':
            eligible=np.where(allowed,base,-3.) if allowed is not None else base
            top=np.partition(eligible,-2,axis=1)[:,-2:]
            locked=(top[:,1]>=MIN_SCORE)&(top[:,1]-top[:,0]>=MIN_LEAD)
            # A noon exposure can veto a proposed boost from a training example.
            # It cannot demote an atlas match or change an already accepted call.
            return np.where(locked[:,None],base,np.maximum(base,rendered-penalty))
        raise ValueError(f'Unknown render profile method {variant}')

    def score(self,bank,tiles,base,allowed=None):
        if bank.atlas_sha256!=self.atlas_sha256:
            raise ValueError('Render profile and active atlas use different assets')
        return self.adjust(base,*self.evidence(bank,tiles),self.variant,allowed)

    def save(self,path):
        np.savez_compressed(path,names=self.names,tiles=self.tiles,labels=self.labels,gain=self.gain,
                            variant=self.variant,atlas_sha256=self.atlas_sha256)

    @classmethod
    def load(cls,path):
        with np.load(path,allow_pickle=False) as f:
            return cls(f['names'].tolist(),f['tiles'],f['labels'],float(f['gain']),str(f['variant']),str(f['atlas_sha256']))
