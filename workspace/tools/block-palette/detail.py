"""Locate atlas patterns on perspective-projected masonry, using fixed spatial samples."""
import argparse
import fnmatch
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

from match import Y, cast_estimate, correct
from geometry import transform


GRID = (np.arange(16) + .5) / 16
U, V = np.meshgrid(GRID, GRID)
INTERIOR = (slice(None), slice(2, 14), slice(2, 14))
SLOPES = np.c_[np.ones(144), U[2:14, 2:14].ravel(), V[2:14, 2:14].ravel()]
PLANE_FIT = np.linalg.pinv(SLOPES).astype('f')
SLOPES = SLOPES.astype('f')
CORNERS = np.array([[0, 0], [1, 0], [1, 1], [0, 1]])
MIN_SCORE, MIN_LEAD = .63, .08


def pair_locations(repeats=1):
    rng = np.random.default_rng(741)
    first, second = [], []
    for y in range(0, 12, 3):
        for x in range(0, 12, 3):
            for radius in (2, 2, 3, 3, 5, 5)*repeats:
                a = np.array([y, x]) + rng.integers(0, 3, 2)
                b = a
                while np.array_equal(a, b):
                    b = np.clip(a + rng.integers(-radius, radius + 1, 2), 0, 11)
                first.append(12 * a[0] + a[1])
                second.append(12 * b[0] + b[1])
    return first, second


P, Q = pair_locations()


def unit(a, floor):
    return a / np.maximum(np.linalg.norm(a, axis=1, keepdims=True), floor)


def features(rgb, locations=(P,Q)):
    a = rgb[INTERIOR].reshape(-1, 144, 3).astype('f') / 255
    lum = a @ Y.astype('f')
    residual = lum - (lum @ PLANE_FIT.T) @ SLOPES.T
    green = a[:, :, 1] - (a[:, :, 0] + a[:, :, 2]) * .5
    green -= green.mean(axis=1, keepdims=True)
    # Saturate outliers in pair differences, keeping both sign and relative strength.
    first,second=locations
    scatter = residual[:, first] - residual[:, second]
    scatter = np.tanh(scatter / np.maximum(residual.std(axis=1, keepdims=True), .009))
    return (unit(residual, .095), unit(scatter, 3.0), unit(green, .11),
            np.minimum(green.std(axis=1, keepdims=True) / .018, 1),
            a.mean(axis=1))


def enhance(rgb, mode):
    if mode=='raw':
        return rgb
    a=rgb.astype('f')
    lum=a @ Y.astype('f')
    if mode=='contrast':
        base=lum.mean(axis=(1,2),keepdims=True)
        strength=.5
    else:
        radius,strength={'clarity':(3,.8),'sharp':(1,.8)}[mode]
        width=2*radius+1
        padded=np.pad(lum,((0,0),(radius,radius),(radius,radius)),mode='edge')
        integ=np.pad(padded,((0,0),(1,0),(1,0))).cumsum(1).cumsum(2)
        base=(integ[:,width:,width:]-integ[:,:-width,width:]-integ[:,width:,:-width]+integ[:,:-width,:-width])/(width*width)
    return np.clip(a+(strength*(lum-base))[:,:,:,None],0,255)


class Bank:
    def __init__(self, index_path, patterns, method=None):
        import hashlib
        index = json.loads(index_path.read_text(encoding='utf8'))
        png = index_path.parent / index['atlas']
        if hashlib.sha256(png.read_bytes()).hexdigest() != index['atlas_sha256']:
            raise ValueError('Atlas image and metadata differ')
        self.atlas_sha256=index['atlas_sha256']
        self.method=method or {}
        self.locations=pair_locations(self.method.get('pairs',96)//96)
        self.step=self.method.get('step',.2)
        self.names, self.images, views = [], [], []
        with Image.open(png) as atlas:
            for texture in index['textures']:
                name = texture['id'].split('/')[-1]
                if not any(fnmatch.fnmatchcase(name, p) for p in patterns):
                    continue
                if not set(texture['face_blocks']).difference(texture.get('tinted_blocks', [])):
                    continue
                x, y, w, h = texture['rect']
                tile = atlas.crop((x, y, x+w, y+h)).convert('RGBA').resize((16, 16), Image.Resampling.BOX)
                if tile.getchannel('A').getextrema()[0] < 255:
                    continue
                tile = tile.convert('RGB')
                self.names.append(name)
                self.images.append(tile)
                for k in range(4):
                    turned = Image.fromarray(np.rot90(np.asarray(tile), k))
                    views.extend([np.asarray(turned), np.asarray(turned.filter(ImageFilter.GaussianBlur(.85)))])
        if len(self.names) < 2:
            raise ValueError('Specify at least two opaque mapped texture candidates')
        self.bank = features(np.stack(views),self.locations)

    def scores(self, rgb, variants=False):
        rgb=enhance(rgb,self.method.get('filter','raw'))
        lum, pairs, green, green_strength, colors = features(rgb,self.locations)
        ref_lum, ref_pairs, ref_green, ref_strength, ref_colors = self.bank
        pattern = .64 * (lum @ ref_lum.T) + .36 * (pairs @ ref_pairs.T)
        if self.method.get('descriptor')=='correlation':
            pattern=lum @ ref_lum.T
        # A uniform green cast does not create a moss pattern. Both faces need
        # spatial chroma variation for its alignment to contribute evidence.
        weight = .19 * green_strength * ref_strength.T
        pattern = (1 - weight) * pattern + weight * (green @ ref_green.T)
        mean_lum = colors @ Y.astype('f')
        ref_mean = ref_colors @ Y.astype('f')
        gain = np.clip(mean_lum[:, None] / np.maximum(ref_mean, .02), .30, 1.3)
        delta = np.abs(colors[:, None] - gain[:, :, None] * ref_colors).mean(axis=2)
        score = pattern - .6 * delta
        shape = (len(rgb), len(self.names), 8)
        score=score.reshape(shape)
        if 'smooth_stone_slab_side' in self.names:
            # The slab's seam runs horizontally on an upright wall.
            score[:,self.names.index('smooth_stone_slab_side'),[2,3,6,7]]=-2
        color_only = delta + .072*np.abs(np.log(gain/.8))
        if variants:
            return score.reshape(shape)
        return score.reshape(shape).max(axis=2), color_only.reshape(shape).min(axis=2)


def project(h, u, v):
    d = h[2,0]*u + h[2,1]*v + h[2,2]
    return (h[0,0]*u + h[0,1]*v + h[0,2])/d, (h[1,0]*u + h[1,1]*v + h[1,2])/d


def sample(image, h, boxes):
    left, top, width, height = np.asarray(boxes)[:, :, None, None].transpose(1,0,2,3)
    x, y = project(h, left + U*width, top + V*height)
    x, y = np.clip(x-.5, 0, image.shape[1]-1.001), np.clip(y-.5, 0, image.shape[0]-1.001)
    ix, iy = x.astype(int), y.astype(int)
    dx, dy = (x-ix)[...,None], (y-iy)[...,None]
    return ((1-dy) * ((1-dx)*image[iy,ix] + dx*image[iy,ix+1]) +
            dy * ((1-dx)*image[iy+1,ix] + dx*image[iy+1,ix+1]))


def corners(h, box):
    x, y, w, hgt = box
    px, py = project(h, x + CORNERS[:,0]*w, y + CORNERS[:,1]*hgt)
    return np.array([px, py]).T.round(2).tolist()


def review_shapes(image, bank, shapes, hits):
    """Recheck distinct candidate faces after the fast sliding-window scan."""
    for start in range(0,len(hits),128):
        batch=hits[start:start+128]
        patches=np.stack([sample(image,transform(r['quad']),[[0,0,1,1]])[0] for r in batch])
        spatial=bank.scores(patches)[0]
        distances=shapes.distances(patches)
        scores=shapes.review(spatial,distances,MIN_SCORE,MIN_LEAD)
        for r,row,dist in zip(batch,scores,distances):
            r['positional']={k:r[k] for k in ('texture','runner_up','score','lead','accepted')}
            r['closest_shapes']=[bank.names[i] for i in np.argsort(dist,kind='stable')[:6]]
            a,b=np.argsort(-row,kind='stable')[:2]
            score,lead=float(row[a]),float(row[a]-row[b])
            r.update(texture=bank.names[a],runner_up=bank.names[b],score=round(score,4),
                     lead=round(lead,4),accepted=score>=MIN_SCORE and lead>=MIN_LEAD)


def search(image, surface, bank):
    nx, ny = surface['grid']
    if min(nx, ny) < 1:
        raise ValueError('Grid dimensions must be positive')
    h = transform(surface['quad'])
    # Sample possible face centers a fifth of a block apart to tolerate unknown
    # grid phase. Dimensions are estimated from visible masonry joints.
    boxes = []
    for scale in (.85, 1., 1.15):
        w, ht = scale/nx, scale/ny
        for y in np.arange(0, 1-ht+1e-6, bank.step/ny):
            for x in np.arange(0, 1-w+1e-6, bank.step/nx):
                boxes.append((x,y,w,ht))
    hits = []
    for i in range(0, len(boxes), 192):
        batch = boxes[i:i+192]
        scores, _ = bank.scores(sample(image, h, batch))
        order = np.argsort(-scores, axis=1, kind='stable')[:, :2]
        for box, row, (a,b) in zip(batch, scores, order):
            hits.append((float(row[a]), float(row[a]-row[b]), int(a), int(b), box))
    # Keep distinct physical patches. An overlapping alignment of the same stone
    # is not a second observation, even if it voted for a different texture.
    selected = []
    bins = {}
    for score, lead, a, b, box in sorted(hits, key=lambda row:-row[0]):
        x,y,w,ht = box
        col,row=int((x+w/2)*nx),int((y+ht/2)*ny)
        if any(abs(x+w/2-i-j/2) < .69*(w+j)/2 and abs(y+ht/2-k-l/2) < .69*(ht+l)/2
               for c in range(col-1,col+2) for z in range(row-1,row+2) for i,k,j,l in bins.get((c,z),())):
            continue
        bins.setdefault((col,row),[]).append(box)
        selected.append(dict(surface=surface['name'],texture=bank.names[a],runner_up=bank.names[b],
                             score=round(score,4),lead=round(lead,4),box=box,
                             quad=corners(h,box),accepted=score>=MIN_SCORE and lead>=MIN_LEAD))
    return selected, len(boxes)


def font(size):
    try:
        return ImageFont.truetype('segoeui.ttf', size)
    except OSError:
        return ImageFont.load_default(size=size)


def illustration(original, corrected, bank, hits, surfaces, targets, path):
    selected = []
    for target in targets:
        eligible = [r for r in hits if r['texture']==target]
        preferred = [r for r in eligible if r['accepted']]
        selected.append(max(preferred, key=lambda r:r['score'], default=None))
    vertices = np.concatenate([s['quad'] for s in surfaces])
    x,y = np.maximum(vertices.min(axis=0).astype(int)-10, 0)
    right,bottom = np.minimum(vertices.max(axis=0).astype(int)+10, original.size)
    crop = original.crop((x,y,right,bottom))
    factor = min(570/crop.width, 500/crop.height)
    crop = crop.resize((round(crop.width*factor),round(crop.height*factor)),Image.Resampling.LANCZOS)
    board = Image.new('RGB',(crop.width+505,max(crop.height+84,110+len(targets)*190)),'#19212a')
    board.paste(crop,(14,55))
    d = ImageDraw.Draw(board)
    d.text((14,12),'Your reference',font=font(23),fill='white')
    off = crop.width+32
    d.text((off,12),'Closest texture matches',font=font(23),fill='white')
    raw = np.asarray(corrected)
    for idx,(target,r) in enumerate(zip(targets,selected)):
        yy=60+190*idx
        color=('#ffd36e','#73dddc','#c5b5ff')[idx%3]
        d.text((off,yy),target.replace('_',' ').capitalize(),font=font(21),fill=color)
        if r is None:
            d.text((off,yy+41),'No accepted match',font=font(17),fill='white')
            continue
        poly=[(14+(a-x)*factor,55+(b-y)*factor) for a,b in r['quad']]
        d.line(poly+[poly[0]],fill=color,width=3)
        d.text((poly[0][0],poly[0][1]-20),str(idx+1),font=font(16),fill=color,stroke_width=2,stroke_fill='#161d24')
        patch=sample(raw, transform(r['quad']), [[0,0,1,1]])[0]
        fits=bank.scores(patch[None],variants=True)[0]
        imgs=[Image.fromarray(np.uint8(patch))]
        for name in (target,r['runner_up']):
            i=bank.names.index(name)
            k=int(fits[i].argmax())
            aligned=Image.fromarray(np.rot90(np.asarray(bank.images[i]),k//2))
            imgs.append(aligned.filter(ImageFilter.GaussianBlur(.85)) if k%2 else aligned)
        for j,(im,label) in enumerate(zip(imgs,['Reference patch','Aligned atlas',r['runner_up'].replace('_',' ')])):
            bx = off+j*144
            board.paste(im.resize((76,76),Image.Resampling.NEAREST),(bx,yy+36))
            d.text((bx,yy+114),label,font=font(13),fill='#dae0e8')
        flag='Pattern match' if r['accepted'] else 'Unresolved'
        d.text((off,yy+141),f"{idx+1}   {flag}   ·   score {r['score']:.2f}   ·   lead {r['lead']:.3f}",font=font(17),fill=color)
    board.save(path)


def analyze(image_path, index_path, config, out):
    settings=config['detail']
    original=ImageOps.exif_transpose(Image.open(image_path)).convert('RGB')
    gains, _=cast_estimate(original,config.get('neutral_anchors',[]),config.get('roi',[0,0,*original.size]))
    corrected=correct(original,gains)
    method=settings.get('method',{'filter':'sharp','step':.1})
    bank=Bank(index_path,config['groups'][settings['group']] + settings.get('include',[]),method)
    raw=np.asarray(corrected)
    hits, trials=[], {}
    for surface in settings['surfaces']:
        entries,n=search(raw,surface,bank)
        hits.extend(entries)
        trials[surface['name']]=n
    if settings.get('review_shapes',True):
        from morphology import ShapeBank
        review_shapes(raw,bank,ShapeBank(bank),hits)
    out.mkdir(parents=True,exist_ok=True)
    targets=settings.get('report_textures',[])
    report=dict(image=image_path.name,method=bank.method,review_shapes=settings.get('review_shapes',True),candidates=bank.names,score_floor=MIN_SCORE,lead_floor=MIN_LEAD,
                alignments=trials,targets={t:{'wins':sum(r['texture']==t for r in hits),
                    'accepted':sum(r['texture']==t and r['accepted'] for r in hits)} for t in targets},
                distinct_patches=hits)
    (out/'face-matches.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf8')
    if targets:
        illustration(original,corrected,bank,hits,settings['surfaces'],targets,out/'face-matches.png')
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('image',type=Path)
    parser.add_argument('--atlas',type=Path,required=True)
    parser.add_argument('--config',type=Path,required=True)
    parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args()
    result=analyze(args.image,args.atlas,json.loads(args.config.read_text()),args.out)
    print(json.dumps(result['targets']))
