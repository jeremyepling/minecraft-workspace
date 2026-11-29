"""Exposure-normalized whole-face color check for the fixed-grid material stage."""
import numpy as np

from match import linear


# D65 sRGB primaries, columns X, Y, Z. A common Y removes the exposure term.
RGB_XYZ=np.array([[.4124564,.2126729,.0193339],
                  [.3575761,.7151522,.1191920],
                  [.1804375,.0721750,.9503041]])
REFERENCE_WHITE=np.array([.95047,1.,1.08883])
# Rounded-up 99.5th percentile on usable seeded distorted-atlas controls.
BASE_LIMIT=18.


def describe(tiles):
    # Omit the outer pixel, which can contain a seam or a neighboring face.
    interior=np.asarray(tiles,dtype=float)[:,1:-1,1:-1,:]/255
    means=linear(interior).mean(axis=(1,2))
    xyz=means@RGB_XYZ
    relative=xyz*(.20/np.maximum(xyz[:,1:2],1e-8))/REFERENCE_WHITE
    f=np.where(relative>(6/29)**3,np.cbrt(relative),relative/(3*(6/29)**2)+4/29)
    ab=np.column_stack((500*(f[:,0]-f[:,1]),200*(f[:,1]-f[:,2])))
    # Heavy highlight clipping and deep shadow provide little reliable color.
    clipped=(interior.max(axis=3)>=.99).mean(axis=(1,2))
    reliable=(xyz[:,1]>=.012)&(clipped<.50)
    return ab,reliable


class FaceColor:
    def __init__(self,images):
        self.ab,_=describe(np.stack([np.asarray(tile) for tile in images]))

    def compare(self,tiles,limit):
        ab,reliable=describe(tiles)
        distance=np.linalg.norm(ab[:,None,:]-self.ab[None,:,:],axis=2)
        allowed=(distance<=limit)|(~reliable[:,None])
        return distance,allowed,reliable
