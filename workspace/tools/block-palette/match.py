"""Rank Java block textures from an image, with one reusable index and no network."""
import argparse
import fnmatch
import hashlib
import json
from pathlib import Path
import tempfile

import numpy as np
from PIL import Image, ImageDraw, ImageOps


Y = np.array([0.2126, 0.7152, 0.0722])
FEATURE_VERSION = "surface-3"
RES = 16


def linear(rgb):
    return np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)


def srgb(rgb):
    return np.where(rgb <= 0.0031308, rgb * 12.92, 1.055 * np.maximum(rgb, 0) ** (1/2.4) - 0.055)


def rect(box, size):
    x,y,r,b = map(int,box)
    if not (0 <= x < r <= size[0] and 0 <= y < b <= size[1]):
        raise ValueError(f"Rectangle {box} outside image {size}")
    return x,y,r,b


def tiles(x0,y0,x1,y1,size):
    """Use multiple phase offsets and include both ends of a narrow feature."""
    w, h = min(size,x1-x0), min(size,y1-y0)
    nx = min(9,1+int(np.ceil((x1-x0-w)/max(w*.7,1))))
    ny = min(9,1+int(np.ceil((y1-y0-h)/max(h*.7,1))))
    for y in np.linspace(y0,y1-h,ny).round().astype(int):
        for x in np.linspace(x0,x1-w,nx).round().astype(int):
            yield x,y,x+w,y+h


def cast_estimate(img, anchors, roi):
    """Neutral-patch white balance in linear RGB. Each anchor gets one vote."""
    candidates = anchors or list(tiles(*roi,max(12,min(roi[2]-roi[0],roi[3]-roi[1])//8)))
    samples = []
    for bounds in candidates:
        a = np.asarray(img.crop(rect(bounds,img.size)).resize((24,24),Image.Resampling.BOX))/255.
        lum = a@Y
        spread = a.max(2)-a.min(2)
        mask = (lum > (0.17 if anchors else .53)) & (a.max(2)<.98) & (spread < .14)
        if mask.mean() < .40:
            continue
        pixels=linear(a[mask])
        log=np.log(np.maximum(pixels,.002))
        v=np.median(log-log[:,1,None],axis=0)
        samples.append((list(map(int,bounds)),v, float(lum[mask].mean())))
    if not samples:
        return np.ones(3), {"method":"identity; insufficient neutral pixels","support":0,"confidence":"low"}
    values=np.array([s[1] for s in samples])
    med=np.median(values,axis=0)
    dev=np.max(np.abs(values-med),axis=1)
    keep=dev<=max(.055,2.5*float(np.median(dev)))
    med=np.median(values[keep],axis=0)
    # Preserve neutral luminance; limit extreme corrections from uncertain anchors.
    light=np.exp(med)
    gains=np.clip((light@Y)/light,.78,1.28)
    dispersion=float(np.median(dev[keep]))
    stats={"method":"linear RGB neutral anchors" if anchors else "automatic bright low-chroma patches",
           "support":int(keep.sum()),"candidates":len(samples),"dispersion_log_rgb":round(dispersion,4),
           "confidence":"moderate" if keep.sum()>=3 and dispersion<.065 else "low",
           "illuminant_rgb_relative_to_green":light.round(4).tolist(),
           "anchors_used":[s[0] for s,ok in zip(samples,keep) if ok]}
    return gains,stats


def correct(img,gains):
    rgb=np.asarray(img,dtype=np.float32)/255.
    return Image.fromarray(np.rint(np.clip(srgb(linear(rgb)*gains),0,1)*255).astype('uint8'))


def descriptor(im):
    """Color, relative texture amplitude and directional differences at two scales."""
    a=np.asarray(im.convert("RGB").resize((RES,RES),Image.Resampling.BOX))/255.
    lum=a@Y
    mean=float(lum.mean())
    denom=max(.09,mean)
    dx=np.abs(lum[:,1:]-lum[:,:-1]).mean()/denom
    dy=np.abs(lum[1:]-lum[:-1]).mean()/denom
    coarse=lum.reshape(4,4,4,4).mean(axis=(1,3))
    quant=np.percentile(lum,[10,90])
    return np.r_[a.mean(axis=(0,1)),dx,dy,coarse.std()/denom,(quant[1]-quant[0])/denom]


def descriptors_for_sprite(tile):
    # Try two neutral backings for holes in grates and transparent faces.
    rgba=tile.convert("RGBA").resize((RES,RES),Image.Resampling.BOX)
    views=[]
    for background in (35,120):
        backdrop=Image.new("RGBA",(RES,RES),(background,background,background,255))
        backdrop.alpha_composite(rgba)
        sharp=backdrop.convert("RGB")
        views.extend([descriptor(sharp),descriptor(sharp.resize((8,8),Image.Resampling.BOX).resize((16,16),Image.Resampling.BILINEAR))])
    return views


def load_atlas(index_path):
    raw=index_path.read_bytes()
    index=json.loads(raw)
    png=index_path.parent/index["atlas"]
    image_hash=hashlib.sha256(png.read_bytes()).hexdigest()
    if image_hash!=index["atlas_sha256"]:
        raise ValueError("Atlas image and index differ; rebuild the pair with atlas.py")
    key=hashlib.sha256(raw+image_hash.encode()+FEATURE_VERSION.encode()).hexdigest()[:16]
    cache=index_path.parent/f"features-{key}.npz"
    if cache.exists():
        with np.load(cache,allow_pickle=False) as data:
            return index,data["features"]
    atlas=Image.open(png).convert("RGBA")
    features=[]
    for t in index["textures"]:
        x,y,w,h=t["rect"]
        features.append(descriptors_for_sprite(atlas.crop((x,y,x+w,y+h))))
    data=np.asarray(features)
    with tempfile.NamedTemporaryFile(dir=cache.parent,suffix=".npz",delete=False) as tmp:
        temp_path=Path(tmp.name)
    try:
        np.savez_compressed(temp_path,features=data)
        temp_path.replace(cache)
    finally:
        temp_path.unlink(missing_ok=True)
    return index,data


def score(view,features,light):
    """Smaller is better. Marginalize bounded exposure, mip blur and alpha backing."""
    rgb=features[:,:,:3]
    observed=view[:3]
    mean=rgb@Y
    ratio=(observed@Y+.003)/(mean+.003)
    lo,typical,hi=light
    fit=np.clip(ratio,lo,hi)
    color=np.sqrt(np.mean(((rgb*fit[:,:,None]-observed)*[1,1.25,.9])**2,axis=2))
    # Excess freedom in exposure would make charcoal and white equally plausible.
    exposure=.072*np.abs(np.log(np.maximum(fit,.01)/typical))
    tex=features[:,:,3:]
    deviation=np.abs(np.log1p(6*tex)-np.log1p(6*view[3:]))
    texture=deviation@np.array([.060,.060,.065,.048])
    return (color+exposure+texture).min(axis=1)


def auto_regions(bounds):
    x,y,r,b=bounds
    regions=[]
    for row in range(4):
        for col in range(5):
            box=[x+(r-x)*col//5,y+(b-y)*row//4,x+(r-x)*(col+1)//5,y+(b-y)*(row+1)//4]
            if box[2]>box[0] and box[3]>box[1]:
                regions.append({"name":f"tile-{row+1}-{col+1}","box":box})
    return regions


def rank_region(img,region,index,features,groups):
    box=rect(region["box"],img.size)
    size=int(region.get("block_px",16))
    if size < 2:
        raise ValueError("block_px must be at least two")
    light=region.get("light",[.43,.79,1.06])
    if not (len(light)==3 and 0<light[0]<=light[1]<=light[2]):
        raise ValueError("light must contain positive min, typical and max multipliers")
    positions=list(tiles(*box,size))
    observed=np.array([descriptor(img.crop(p)) for p in positions])
    scores=np.array([score(v,features,light) for v in observed])
    # A trimmed mean tolerates a trim joint or small shadow entering the crop.
    sorted_scores=np.sort(scores,axis=0)
    avg=sorted_scores[:max(1,int(np.ceil(len(scores)*.85)))].mean(axis=0)
    items=index["textures"]
    # Particle sprites and biome-tinted-only faces do not establish a visible
    # surface color. Keep them in the atlas, omit them from color-based proposals.
    faces=[sorted(set(t["face_blocks"])-set(t.get("tinted_blocks",[]))) for t in items]
    eligible=np.array([i for i,ids in enumerate(faces) if ids],dtype=int)
    patterns=groups[region["group"]] if region.get("group") else ["*"]
    subset=np.array([i for i in eligible if any(fnmatch.fnmatchcase(items[i]["id"].split("/")[-1],p) for p in patterns)],dtype=int)
    if not len(subset):
        raise ValueError(f"No mapped texture matches {patterns}")
    order=subset[np.argsort(avg[subset],kind="stable")]
    wins=subset[np.argmin(scores[:,subset],axis=1)]
    margin=float((avg[order[1]]-avg[order[0]])/max(.025,avg[order[0]])) if len(order)>1 else 0.
    agreement=float((wins==order[0]).mean())
    # These labels express stability in this candidate set; they are not probabilities.
    confidence="low"
    if len(positions)>=3 and len(order)>=3 and avg[order[0]]<.16 and agreement>=.40 and margin>=.065:
        confidence="moderate"
    if len(positions)>=6 and len(order)>=5 and avg[order[0]]<.075 and agreement>=.75 and margin>=.28:
        confidence="high"
    def entry(i):
        t=items[i]
        return {"texture":t["id"],"blocks":faces[i],"score":round(float(avg[i]),5),
                "tile_wins":int((wins==i).sum()),"atlas_rect":t["rect"]}
    unrestricted=eligible[np.argsort(avg[eligible],kind="stable")[:3]]
    vote_order=sorted(set(map(int,wins)),key=lambda i:(-int((wins==i).sum()),float(avg[i]),i))
    return {"name":region["name"],"box":list(box),"block_px":size,"samples":len(positions),
            "group":region.get("group"),"eligible_count":len(order),"light":light,
            "agreement":round(agreement,3),"relative_margin":round(margin,3),"confidence":confidence,
            "candidates":[entry(i) for i in order[:5]],"local_winners":[entry(i) for i in vote_order[:5]],
            "unrestricted_top3":[items[i]["id"] for i in unrestricted],
            "tile_choices":[{"box":list(map(int,p)),"texture":items[i]["id"]} for p,i in zip(positions,wins)],
            "normalized_srgb_mean":np.rint(observed[:,:3].mean(axis=0)*255).astype(int).tolist()}


def analyze(image_path,index_path,out,config=None,roi_override=None):
    config=config or {}
    img=ImageOps.exif_transpose(Image.open(image_path)).convert("RGB")
    roi=rect(roi_override or config.get("roi",[0,0,*img.size]),img.size)
    gains,cast=cast_estimate(img,config.get("neutral_anchors",[]),roi)
    normalized=correct(img,gains)
    index,features=load_atlas(index_path)
    regions=config.get("regions") or auto_regions(roi)
    if len({r["name"] for r in regions})!=len(regions):
        raise ValueError("Region names must be unique")
    results=[rank_region(normalized,r,index,features,config.get("groups",{})) for r in regions]
    out.mkdir(parents=True,exist_ok=True)
    normalized.save(out/"normalized.png")
    overlay=img.copy()
    d=ImageDraw.Draw(overlay)
    for r in results:
        x,y,right,bottom=r["box"]
        d.rectangle((x,y,right-1,bottom-1),outline="#ffbc41",width=2)
        d.text((x,y-13 if y>=13 else y),r["name"],fill="white",stroke_width=2,stroke_fill="#262626")
    overlay.save(out/"samples.png")
    report={"image":image_path.name,"image_size":img.size,"version":index["version"],
            "image_sha256":hashlib.sha256(image_path.read_bytes()).hexdigest(),
            "index_sha256":hashlib.sha256(index_path.read_bytes()).hexdigest(),
            "normalization":{**cast,"linear_rgb_gains":gains.round(4).tolist(),
                             "exposure":"retained; physical albedo and directional lighting are unknown"},
            "ranking":"Lower scores fit better. Confidence reflects agreement and separation within the specified pool.",
            "groups":config.get("groups",{}),"regions":results}
    (out/"matches.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    short={"version":index["version"],"linear_rgb_gains":gains.round(4).tolist(),
           "cast_support":cast["support"],"regions":[
               {"region":r["name"],"samples":r["samples"],"confidence":r["confidence"],
                "top3":[c["texture"].split("/")[-1] for c in r["candidates"][:3]]}
               for r in results]}
    (out/"shortlist.json").write_text(json.dumps(short,indent=2)+"\n",encoding="utf-8")
    return report


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image",type=Path)
    parser.add_argument("--atlas",type=Path,required=True,help="atlas.json created by atlas.py")
    parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("--config",type=Path,help="optional neutral anchors, named patches and material groups")
    parser.add_argument("--roi",nargs=4,type=int,metavar=("X","Y","RIGHT","BOTTOM"))
    args=parser.parse_args()
    settings=json.loads(args.config.read_text(encoding="utf-8")) if args.config else {}
    report=analyze(args.image,args.atlas,args.out,settings,args.roi)
    print("Linear RGB gains",report["normalization"]["linear_rgb_gains"])
    for r in report["regions"]:
        print(r["name"],r["candidates"][0]["texture"],r["confidence"])
