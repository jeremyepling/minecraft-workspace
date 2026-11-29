"""Compare rendered block exemplars on independent labeled views and placements."""
import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image

from project_faces import camera_project, face, south_quad

METHODS = ('color', 'aligned', 'mottling', 'combined', 'multiscale')


def features(tiles):
    # Trim the outer pixel where neighboring cells bleed through interpolation.
    rgb = tiles[:, 1:-1, 1:-1].astype(np.float32) / 255
    mean = rgb.mean(axis=(1, 2))
    light = rgb @ np.array([.213, .715, .072], np.float32)
    patches = (rgb - mean[:, None, None]).reshape(len(rgb), -1)
    patches /= np.maximum(.025, np.sqrt((patches**2).mean(1, keepdims=True)))
    increments = []
    for lag in (1, 2, 4):
        for dy, dx in ((lag, 0), (0, lag), (lag, lag), (lag, -lag)):
            y, x = light.shape[1:]
            a = light[:, :y-dy, max(0, -dx):min(x, x-dx)]
            b = light[:, dy:, max(0, dx):min(x, x+dx)]
            diff = np.abs(a-b)
            increments.extend([diff.mean((1, 2)), np.sqrt((diff**2).mean((1, 2)))])
    coarse=light.reshape(len(light),7,2,7,2).mean(axis=(2,4)).reshape(len(light),49)
    coarse-=coarse.mean(axis=1,keepdims=True)
    coarse/=np.maximum(.025,coarse.std(axis=1,keepdims=True))
    return mean, patches, np.log1p(40*np.stack(increments, axis=1)), coarse


def mse(a, b):
    return np.maximum(0, (a*a).mean(1)[:, None] + (b*b).mean(1) - 2*(a @ b.T)/a.shape[1])


def distances(query, reference):
    color, spatial, shape, coarse = (mse(a, b) for a,b in zip(query,reference))
    # Use common-exposure color plus complementary descriptors. All weights
    # are fixed before validation. Each column denotes one training exemplar.
    aligned = 12*color + .16*spatial
    mottling = 12*color + shape
    return dict(color=color, aligned=aligned, mottling=mottling, combined=aligned+.7*shape,
                multiscale=12*color+.08*spatial+.08*coarse+.7*shape)


def rank(query, train, labels, method):
    """Rank distinct block IDs. Multiple exemplars of one ID get one vote."""
    order = np.argsort(labels, kind='stable')
    names, starts = np.unique(np.asarray(labels)[order], return_index=True)
    if len(names) < 2:
        raise ValueError('Need at least two labeled classes')
    for start in range(0, len(query), 96):
        d = distances(features(query[start:start+96]), train)[method]
        per_class = np.minimum.reduceat(d[:, order], starts, axis=1)
        best = np.argsort(per_class, axis=1, kind='stable')[:, :5]
        for idx, row in zip(best, per_class):
            gap = (row[idx[1]]-row[idx[0]]) / max(row[idx[1]], 1e-6)
            yield names[idx].tolist(), row[idx].tolist(), float(gap)


def measure(train, query, methods, out_predictions=False):
    refs, labels = train
    queries, truth = query
    samples = []
    for batch in range(0,len(queries),96):
        ds = distances(features(queries[batch:batch+96]), refs)
        for method in methods:
            # Nearest exemplar wins. Stable sorting makes ties reproducible.
            # Resolve an exact tie by class name, as in rank().
            order = np.argsort(labels,kind='stable')
            samples.extend((method,str(actual),str(labels[order[i]])) for actual,i in
                           zip(truth[batch:batch+96], ds[method][:,order].argmin(1)))
    report = {}
    for method in methods:
        rows = [(t,p) for m,t,p in samples if m==method]
        totals = Counter(t for t,p in rows)
        correct = Counter(t for t,p in rows if t==p)
        report[method] = dict(n=len(rows), correct=sum(correct.values()),
            macro=float(np.mean([correct[k]/n for k,n in totals.items()])),
            by_block={k:[correct[k],n] for k,n in sorted(totals.items())})
        if out_predictions:
            report[method]['predictions']=rows
    return report


def degrade(tiles,size,gains):
    images=[]
    for tile in tiles:
        small=Image.fromarray(tile).resize((size,size),Image.Resampling.BOX)
        soft=np.asarray(small.resize((16,16),Image.Resampling.BILINEAR))
        images.append(np.uint8(np.clip(soft*np.array(gains),0,255)))
    return np.stack(images)


def soft_library(root, train, valid, test):
    tiles,labels=train
    expanded=np.concatenate([tiles]+[degrade(tiles,s,(1,1,1)) for s in (6,10,13)])
    ids=np.tile(labels,4)
    bank=(features(expanded),ids)
    def diagnostic(data,size,gains):
        return degrade(data[0],size,gains),data[1]
    soft_valid=diagnostic(valid,9,(1.06,.98,.90))
    candidates=('aligned','combined','multiscale')
    clean=measure(bank,valid,candidates)
    soft=measure(bank,soft_valid,candidates)
    winner=max(candidates,key=lambda m:(clean[m]['macro']+soft[m]['macro'])/2)
    # This perturbation differs from the development run's eight-pixel example
    # in resolution, exposure and color direction.
    challenge=diagnostic(test,7,(.87,.94,1.01))
    plain=(features(tiles),np.array(labels))
    result=dict(selected=winner,validation_clean=clean,validation_soft=soft,
                test_clean=measure(bank,test,[winner]),
                test_cool7=measure(bank,challenge,[winner]),
                unaugmented_cool7=measure(plain,challenge,[winner]),
                test_warm8=measure(bank,diagnostic(test,8,(1.03,.96,.88)),[winner]))
    np.savez_compressed(root/'softened-library.npz',tiles=expanded,labels=ids,method=winner)
    (root/'softened-comparison.json').write_text(json.dumps(result,indent=1))


def run(root, dataset):
    train, valid, test = (dataset[s] for s in ('train','validation','test'))
    library_tiles=train[0]
    train = (features(library_tiles),np.array(train[1]))
    dev = measure(train, valid, METHODS)
    winner=max(METHODS,key=lambda m:dev[m]['macro'])
    def ranked(data):
        return [(truth, names, gap) for truth,(names,_,gap) in
                zip(data[1],rank(data[0],*train,winner))]
    validation=ranked(valid)
    def precision(rows,threshold):
        calls=[t==names[0] for t,names,gap in rows if gap>threshold]
        return dict(calls=len(calls),correct=sum(calls))
    # First threshold with 95% validation precision and at least 20 calls.
    threshold=1.
    for cut in np.arange(0,1,.02):
        p=precision(validation,cut)
        if p['calls']>=20 and p['correct']>=.95*p['calls']:
            threshold=float(cut)
            break
    np.savez_compressed(root/'rendered-library.npz',tiles=library_tiles,labels=train[1],
                        method=winner,threshold=threshold)
    held=measure(train,test,list(dict.fromkeys(('color','aligned',winner))), True)
    check=ranked(test)
    # Fixed stress check for small, warm-toned screenshot faces. Select the
    # method above on real validation images before touching these samples.
    def stress(tile):
        small=Image.fromarray(tile).resize((8,8),Image.Resampling.BOX)
        soft=np.asarray(small.resize((16,16),Image.Resampling.BILINEAR))
        return np.uint8(np.clip(soft*np.array([1.03,.96,.88]),0,255))
    stressed=(np.stack([stress(t) for t in test[0]]),test[1])
    stress_result=measure(train,stressed,list(held))
    result=dict(selected=winner, validation=dev, test=held,margin_threshold=threshold,
                test_top5=sum(t in ns for t,ns,_ in check),test_gated=precision(check,threshold),
                synthetic_blur_and_warmth=stress_result,
                classes_by_split={s:len(set(labels)) for s,(_,labels) in dataset.items()})
    (root/'rendered-retrieval.json').write_text(json.dumps(result,indent=1))
    print(winner,[(m,r['correct'],r['n'],round(r['macro'],4)) for m,r in held.items()])


def core_data(root):
    blocks=json.loads((root/'layout.json').read_text())['blocks']
    datasets={task:{s:([],[]) for s in ('train','validation','test')}
              for task in ('block_ids','face_textures')}
    skips=Counter()
    for v in json.loads((root/'views.json').read_text()):
        stem=root/'captures'/v['id']
        pose=json.loads(stem.with_suffix('.json').read_text())
        actual=json.loads(stem.with_name(stem.name+'-blocks.json').read_text())
        ids={(b['x'],b['y'],b['z']):b['block_id'].split(':')[-1] for b in actual}
        rgb=np.asarray(Image.open(stem.with_suffix('.png')).convert('RGB'))
        for b in blocks:
            if (b['page'],b['split'])!=(v['page'],v['split']): continue
            xyz=tuple(b[k] for k in ('x','y','z'))
            name=b['block_id'].split(':')[-1]
            if ids[xyz]!=name:
                skips['state_changed']+=1
                continue
            if b.get('invisible'):
                skips['invisible']+=1
                continue
            q=camera_project(south_quad(*xyz),pose)
            if q.min()<0 or (q>=np.array(pose['image_size'])-1).any():
                skips['clipped']+=1
                continue
            # Whole-cell appearance for irregular props includes the mounting
            # board. Keep its task separate from identifying full-face textures.
            tile=face(rgb,q,16)
            for task,label in [('block_ids',name),('face_textures',b.get('side_texture'))]:
                if label:
                    tiles,labels=datasets[task][v['split']]
                    tiles.append(tile); labels.append(label)
    (root/'retrieval-exclusions.json').write_text(json.dumps(skips))
    return {task:{s:(np.stack(ts),ls) for s,(ts,ls) in data.items()}
            for task,data in datasets.items()}


def masonry_data(root):
    dataset={}
    for split,views in [('train',['front','left']),('validation',['right']),('test',['rear'])]:
        tiles=[]; labels=[]
        for v in views:
            rows=json.loads((root/'measurements'/f'{v}.json').read_text())['rows']
            use=[i for i,r in enumerate(rows) if r['split']==split]
            with np.load(root/'measurements'/f'{v}.npz') as f:
                tiles.extend(f['exact' if split=='train' else 'fitted'][use])
            labels.extend(rows[i]['label'] for i in use)
        dataset[split]=np.stack(tiles),labels
    return dataset


def match_geometry(root, geometry, output):
    """Apply the real-frame library to stage one's fixed, rectified RGB cells."""
    model=json.loads(geometry.read_text())
    sheet_path=geometry.parent/model['crops']
    if hashlib.sha256(sheet_path.read_bytes()).hexdigest()!=model['crops_sha256']:
        raise ValueError('Rectified crop sheet does not match its geometry')
    sheet=Image.open(sheet_path).convert('RGB')
    cells=[(p['name'],c) for p in model['planes'] for c in p['cells'] if 'tile_rect' in c]
    tiles=np.stack([np.asarray(sheet.crop(c['tile_rect']).resize((16,16),Image.Resampling.BOX))
                    for _,c in cells])
    library_path=root if root.is_file() else root/'rendered-library.npz'
    with np.load(library_path,allow_pickle=False) as library:
        method=str(library['method'])
        guesses=rank(tiles,features(library['tiles']),library['labels'],method)
        rows=[dict(plane=plane,ij=c['ij'],candidates=names,distances=ds,relative_margin=gap)
              for (plane,c),(names,ds,gap) in zip(cells,guesses)]
    output.write_text(json.dumps(dict(method=method,geometry_sha256=hashlib.sha256(
        geometry.read_bytes()).hexdigest(),cells=rows),indent=1))


def compare_atlas(root,data,atlas):
    """Same test frames and same candidates for both stage-two algorithms."""
    from detail import Bank, MIN_SCORE, MIN_LEAD
    from face_color import FaceColor, BASE_LIMIT
    from morphology import ShapeBank
    bank=Bank(atlas,sorted(set(data['train'][1])),{'filter':'sharp','step':.1})
    shapes=ShapeBank(bank)
    gate=FaceColor(bank.images)
    def covered(split):
        tiles,labels=data[split]
        idx=[i for i,n in enumerate(labels) if n in bank.names]
        return tiles[idx],np.array(labels)[idx]
    train,labels=covered('train')
    tiles,truth=covered('test')
    method=json.loads((root/'rendered-retrieval.json').read_text())['selected']
    predictions=[]
    for i in range(0,len(tiles),48):
        batch=tiles[i:i+48]
        score=shapes.review(bank.scores(batch)[0],shapes.distances(batch),MIN_SCORE,MIN_LEAD)
        mask=gate.compare(batch,BASE_LIMIT*1.5)[1]
        winner=np.where(mask,score,-np.inf).argmax(axis=1)
        predictions.extend(n if ok else None for n,ok in zip(np.array(bank.names)[winner],mask.any(1)))
    new=[names[0] for names,_,_ in rank(tiles,features(train),labels,method)]
    with np.load(root/'softened-library.npz',allow_pickle=False) as lib:
        include=np.isin(lib['labels'],bank.names)
        soft=[ns[0] for ns,_,_ in rank(tiles,features(lib['tiles'][include]),lib['labels'][include],str(lib['method']))]
    rows=[dict(actual=t,atlas=a,rendered=b,softened=s) for t,a,b,s in zip(truth,predictions,new,soft)]
    result=dict(candidates=len(bank.names),samples=len(rows),atlas_correct=int(np.sum(truth==predictions)),
                rendered_correct=int(np.sum(truth==new)),softened_correct=int(np.sum(truth==soft)),selected=method,cases=rows)
    (root/'atlas-comparison.json').write_text(json.dumps(result,indent=1))
    print({k:v for k,v in result.items() if k!='cases'})


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('root',type=Path)
    p.add_argument('--masonry',action='store_true')
    p.add_argument('--geometry',type=Path,help='Rank existing fixed cells using the calibrated block library')
    p.add_argument('--out',type=Path,help='Output ranking file for --geometry')
    p.add_argument('--atlas',type=Path,help='Compare with the atlas matcher on shared opaque classes')
    args=p.parse_args()
    if args.geometry:
        if not args.out: p.error('--geometry requires --out')
        match_geometry(args.root,args.geometry,args.out)
    elif args.masonry:
        run(args.root,masonry_data(args.root))
    else:
        for task,data in core_data(args.root).items():
            out=args.root/task
            out.mkdir(exist_ok=True)
            print(task)
            run(out,data)
            soft_library(out,data['train'],data['validation'],data['test'])
            if task=='face_textures' and args.atlas:
                compare_atlas(out,data,args.atlas)
