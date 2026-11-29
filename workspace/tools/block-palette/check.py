"""One same-camera check of the rendered regional palette against the reference."""
import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps, ImageFilter

from match import Y, linear, rect


TOLERANCE = {"mean_delta_e76":9.0,"fine_contrast_difference":.04}


def lab(rgb):
    xyz=linear(rgb)@np.array([[.4124564,.3575761,.1804375],
                              [.2126729,.7151522,.0721750],[.0193339,.1191920,.9503041]]).T
    xyz=xyz/[.95047,1,1.08883]
    f=np.where(xyz>(6/29)**3,np.cbrt(xyz),xyz/(3*(6/29)**2)+4/29)
    return np.array([116*f[1]-16,500*(f[0]-f[1]),200*(f[1]-f[2])])


def summary(im,box):
    crop=im.crop(rect(box,im.size)).resize((64,32),Image.Resampling.BOX)
    rgb=np.asarray(crop,dtype=float)/255
    y=rgb@Y
    blurred=np.asarray(Image.fromarray(np.rint(y*255).astype("uint8")).filter(ImageFilter.GaussianBlur(1.2)))/255.
    return lab(rgb.mean(axis=(0,1))),float(np.abs(y-blurred).mean()/max(.08,y.mean()))


def evaluate(reference,screen,regions):
    scores={}
    for r in regions:
        truth,grain=summary(reference,r["box"])
        actual,texture=summary(screen,r["build_box"])
        color=float(np.linalg.norm(truth-actual))
        rough=abs(grain-texture)
        scores[r["name"]]={"mean_delta_e76":round(color,3),"fine_contrast_difference":round(rough,4),
                           "within_tolerance":bool(color<=TOLERANCE["mean_delta_e76"] and rough<=TOLERANCE["fine_contrast_difference"])}
    return scores


def rgb_image(path):
    return ImageOps.exif_transpose(Image.open(path)).convert("RGB")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--normalized",required=True,type=Path)
    p.add_argument("--screen",required=True,type=Path)
    p.add_argument("--before",type=Path)
    p.add_argument("--config",required=True,type=Path)
    p.add_argument("--out",required=True,type=Path)
    args=p.parse_args()
    settings=json.loads(args.config.read_text(encoding="utf-8"))
    regions=settings["regions"]
    ref=rgb_image(args.normalized)
    screen=rgb_image(args.screen)
    if settings.get("build_size") and list(screen.size)!=settings["build_size"]:
        p.error("Screenshot dimensions differ from the configured camera fixture")
    report={"target":args.normalized.name,"screenshot":args.screen.name,"tolerances":TOLERANCE,
            "regions":evaluate(ref,screen,regions)}
    if args.before:
        before=rgb_image(args.before)
        if before.size!=screen.size:
            p.error("Before and after cameras need matching image dimensions")
        report["before"]=evaluate(ref,before,regions)
    args.out.parent.mkdir(parents=True,exist_ok=True)
    args.out.write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    print(sum(v["within_tolerance"] for v in report["regions"].values()),"/",len(regions),"regions within screening tolerances")
