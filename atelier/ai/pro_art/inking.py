"""Reference-derived shape candidates. Rendering stays in the native pen."""
import math
import numpy as np
from scipy import ndimage as nd
from skimage import color, feature, morphology
from atelier.ai import figure_ink, stroke_shapes as sh
def plan(img,sigma=1.45, lo=.057, hi=.120):
    w,h=img.size
    arr=color.rgb2lab(np.asarray(img.convert('RGB')))
    l,a,b=arr.transpose(2,0,1)
    mask=feature.canny(l/100,sigma=sigma,low_threshold=lo,high_threshold=hi)
    dist=nd.distance_transform_edt(~mask)
    for channel in (a,b):
        c=feature.canny(channel/100,sigma=sigma,low_threshold=lo*.90,high_threshold=hi*.90)
        new=c & (dist>1.45)
        mask |= new
        dist=nd.distance_transform_edt(~mask)
    main=morphology.remove_small_objects(mask,min_size=7,connectivity=2)
    # Narrow dark marks missed when paired color transitions cancel each other.
    hat=(nd.grey_closing(l,size=(7,7))-l)>11
    near=nd.distance_transform_edt(~main)
    thin=morphology.skeletonize(morphology.remove_small_objects(hat & (near>2),min_size=12,connectivity=2))
    main=morphology.skeletonize(main|thin)
    d=np.hypot(nd.sobel(nd.gaussian_filter(l,1),axis=0),nd.sobel(nd.gaussian_filter(l,1),axis=1))/8
    ranked=[]
    for chain in figure_ink._chains(main):
        if len(chain)<5: continue
        yy,xx=np.array(chain).T
        points=sh.rdp(list(zip(xx.astype(float),yy.astype(float))),.55)
        if len(points)<2: continue
        strength=float(np.percentile(d[yy,xx],65))
        ranked.append((strength, len(chain), points))
    ranked.sort(key=lambda r:(-r[0],-r[1]))
    return [r[2] for r in ranked], sum(r[0]>=7 for r in ranked)

def edge_evidence(img):
    l,a,b=color.rgb2lab(np.asarray(img)).transpose(2,0,1)
    def grad(x,s):
        t=nd.gaussian_filter(x,s)
        return np.hypot(nd.sobel(t,axis=0),nd.sobel(t,axis=1))/8
    fine=grad(l,.65)
    coarse=grad(l,2.6)
    chroma=np.hypot(grad(a,.75),grad(b,.75))
    ridge=nd.grey_closing(l,size=(9,9))-l
    # Hard occlusions and ink strokes remain even in monochrome. Gradual,
    # almost neutral transitions produce no line of their own.
    allow=((fine>4.1)&(fine>1.47*coarse)|(chroma>3.9)&(fine>1.6)|(ridge>11))
    strong=(fine>8.5)|(chroma>7.5)
    return nd.maximum_filter(allow,3),fine,chroma,strong,nd.maximum_filter(ridge>13,3)

def split_structural(img, labels, paths):
    """Keep an exterior, pigment boundary or dark stroke, not a shadow step."""
    lab=color.rgb2lab(np.asarray(img))
    h,w=labels.shape
    def sample(a,q,order=1):
        return nd.map_coordinates(a,(q[:,1],q[:,0]),order=order,mode='nearest',prefilter=False)
    sm=nd.gaussian_filter(lab,(.65,.65,0))
    lum=sm[...,0]
    small_dark=(lum<48)&(nd.maximum_filter(lum,21)-lum>29)
    cc,_=nd.label(small_dark)
    ink_islands=np.zeros_like(small_dark)
    for j,box in enumerate(nd.find_objects(cc),1):
        if box is None: continue
        y,x=box
        height,width=y.stop-y.start,x.stop-x.start
        comp=cc[box]==j
        if min(height,width)>=5 and max(height,width)<=27 and comp.sum()>=21 and comp.mean()>=.32:
            if y.start and x.start and y.stop<h and x.stop<w:
                ink_islands[box]|=comp
    keep_comp=nd.binary_dilation(ink_islands,iterations=2)
    approved=[]
    decisions=(0,0)
    for path in paths:
        xy=np.asarray(sh.densify(path,.8),float)
        if len(xy)<5:continue
        tangent=np.gradient(nd.gaussian_filter1d(xy,1.8,axis=0),axis=0)
        norm=np.c_[tangent[:,1],-tangent[:,0]]/np.maximum(.01,np.linalg.norm(tangent,axis=1,keepdims=True))
        a,b=xy-4.0*norm,xy+4.0*norm
        ma,mb=sample(labels,a,0),sample(labels,b,0)
        la,lb=sample(sm[...,0],a),sample(sm[...,0],b)
        here=np.min(np.array([sample(sm[...,0],xy+j*norm) for j in (-1.5,0,1.5)]),axis=0)
        aa,ab=sample(sm[...,1],a),sample(sm[...,1],b)
        ba,bb=sample(sm[...,2],a),sample(sm[...,2],b)
        # A shading step gets darker on only one side. A true dark line
        # is a valley with brighter pixels on both sides.
        dark_valley=np.minimum(la,lb)-here
        chroma=np.hypot(aa-ab,ba-bb)
        different=(ma!=mb)&((np.abs(la-lb)>7)|(chroma>6))
        pigment=(chroma>8)&(chroma>np.abs(la-lb)*.49)
        ink=(dark_valley>5.7)&(here<69)
        local_material=sample(labels,xy,0)
        # Eyes, brows and mouth can have a thin original stroke with a
        # darker wide feature on the other side. Measure it at both scales.
        local_paper=sample(nd.maximum_filter(sm[...,0],15),xy)
        face_mark=(local_material==11)&(here+28<local_paper)&(here<53)
        # Segmentation merges shirt and jacket. A sharp black/white
        # fabric join is still a physical edge even with no chroma step.
        a_near=sample(sm[...,0],xy-1.7*norm)
        b_near=sample(sm[...,0],xy+1.7*norm)
        pale_cloth_join=(np.isin(local_material,(4,5,6,7,8,9,10,16,17))
                        & (ma==mb) & (ma==local_material)
                        & (np.maximum(la,lb)>70) & (np.minimum(la,lb)<38)
                        & (np.abs(a_near-b_near)>25)
                        & (np.abs(la-lb)>np.hypot(aa-ab,ba-bb)*1.9))
        shape=different|pigment|ink|face_mark|pale_cloth_join|sample(keep_comp.astype(np.uint8),xy,0).astype(bool)
        # Bridge only tiny interruptions without reattaching whole shadows.
        vote=nd.uniform_filter1d(shape.astype(float),size=7,mode='nearest')
        good=(vote>=.53)
        if good.mean()>=.59 and shape.sum()>=5:
            approved.append(path)
        else:
            edges=np.flatnonzero(np.diff(np.r_[False,good,False]))
            for lo,hi in zip(edges[::2],edges[1::2]):
                if hi-lo<13:continue
                approved.append(sh.rdp(list(map(tuple,xy[lo:hi])),.44))
        decisions=(decisions[0]+int(good.sum()),decisions[1]+len(good))
    return approved

def observed_silhouette(reference, labels):
    # Recover a coherent main perimeter without using brightness bands
    # within the subject as separate silhouettes.
    from skimage.measure import find_contours
    subject=np.asarray(labels)>0
    n,_=nd.label(subject)
    cnt=np.bincount(n.ravel());cnt[0]=0
    keep=np.flatnonzero(cnt>=max(50,round(subject.size*.002)))
    area=np.isin(n,keep)
    padded=np.pad(area,3,mode="edge")
    area=nd.binary_fill_holes(nd.binary_closing(padded,iterations=2))[3:-3,3:-3]
    if not area.any():return area,[]
    a=color.rgb2lab(np.asarray(reference.convert("RGB")))
    smooth=np.stack([nd.gaussian_filter(a[...,i],.85) for i in range(3)],axis=-1)
    gy,gx=np.gradient(smooth,axis=(0,1))
    contrast=np.sqrt((gx**2+gy**2).sum(axis=2))
    w,h=reference.size
    paths=[]
    for yx in find_contours(nd.gaussian_filter(area.astype(float),1.2),.5):
        if len(yx)<max(65,min(reference.size)*.21):continue
        xy=yx[:,::-1].copy()
        tx=np.gradient(nd.gaussian_filter1d(xy,2.0,axis=0),axis=0)
        normal=np.c_[-tx[:,1],tx[:,0]]/np.maximum(.01,np.linalg.norm(tx,axis=1,keepdims=True))
        offsets=np.arange(-4,5,dtype=float)
        candidate=xy[None,:,:]+offsets[:,None,None]*normal[None,:,:]
        xx,yy=np.rint(candidate).astype(int).transpose(2,0,1)
        xx=xx.clip(0,w-1);yy=yy.clip(0,h-1)
        rank=contrast[yy,xx]-(np.abs(offsets)*.7)[:,None]
        best=offsets[np.argmax(rank,axis=0)]
        best=np.where(rank.max(axis=0)>2.3,best,0)
        xy+=normal*nd.median_filter(best,size=9)[:,None]
        # The outer hair may be reconstructed as a continuous stroke, but
        # the crop frame or an incomplete collar is not a silhouette.
        look=nd.maximum_filter(np.isin(labels,(1,2)),size=17)
        ix,iy=np.rint(xy).astype(int).T
        ix=ix.clip(0,w-1);iy=iy.clip(0,h-1)
        segment=look[iy,ix] & (iy>2) & (iy<h-4) & (ix>2) & (ix<w-4)
        ends=np.flatnonzero(np.diff(np.r_[False,segment,False]))
        for start,end in zip(ends[::2],ends[1::2]):
            if end-start<24:continue
            path=sh.rdp(list(map(tuple,xy[start:end])),1.45)
            if len(path)<3:continue
            paths.append(sh.chaikin(path,closed=False,times=1))
    return area,paths

def select(reference, labels):
    candidates,_=plan(reference,1.15,.055,.105)
    structural=split_structural(reference,labels,candidates)
    area,perimeter=observed_silhouette(reference,labels)
    if perimeter:
        # Don't duplicate the main outside line or turn adjacent tone into
        # a second border. Keep the full original scene off subject.
        w,h=reference.size
        hair=nd.maximum_filter(np.isin(labels,(1,2)),size=19)
        near=((nd.distance_transform_edt(area)+nd.distance_transform_edt(~area))<5.6)&hair
        at=[]
        for path in structural:
            q=np.rint(sh.densify(path,1.5)).astype(int)
            if len(q)<4:continue
            x,y=q.T
            x=x.clip(0,w-1);y=y.clip(0,h-1)
            if near[y,x].mean()<.57:at.append(path)
        structural=at
    # Use the actual fallback-pigment edges as support, not a blind dilation
    # that could unite separate fingers, eyes, or folds across white paper.
    evidence=edge_evidence(reference)[0]
    structural=join_supported(structural,evidence,max_gap=min(8.,min(reference.size)*.021))
    raw=nd.gaussian_filter(np.asarray(reference.convert("L"),float),1.1)
    gy,gx=np.gradient(raw)
    g=np.hypot(gy,gx)
    def prominence(p):
        q=np.rint(sh.densify(p,1.8)).astype(int)
        x,y=q.T
        x=x.clip(0,reference.width-1);y=y.clip(0,reference.height-1)
        return float(np.percentile(g[y,x],70))
    ordered=sorted(((prominence(p),p) for p in structural if len(p)>=2),key=lambda x:-x[0])
    return perimeter+[p for _,p in ordered],len(perimeter)+sum(a>=7 for a,_ in ordered)

def cleanup(reference, paths, major_count):
    good,*_=edge_evidence(reference)
    out=[]
    count=0
    for j,path in enumerate(paths):
        p=np.rint(sh.densify(path,1.2)).astype(int)
        if len(p)<4:continue
        x,y=p.T
        x=x.clip(0,reference.width-1);y=y.clip(0,reference.height-1)
        if j>=major_count and good[y,x].mean()<.52 and len(p)<38:
            continue
        out.append(path)
        count+=int(j<major_count)
    return out,count


def accepted_paths(before, after, paths, major_count):
    """Keep accepted pen centers; only measure the ink that the edit added.

    Re-reading an entire corrected raster as color edges doubles line rims,
    picks up the erased hatching, and loses fine face strokes.
    """
    if before.size != after.size:
        return [], 0
    old = np.asarray(before.convert("L"), dtype=np.int16)
    ink = np.asarray(after.convert("L"), dtype=np.int16)
    if np.array_equal(old, ink):
        return paths, major_count
    h, w = ink.shape
    actual = nd.maximum_filter(ink < 220, size=3)
    kept = []
    main = 0
    for j, path in enumerate(paths):
        points = sh.densify(path, .75)
        if not points:
            continue
        x, y = np.rint(points).astype(int).T
        x, y = x.clip(0, w-1), y.clip(0, h-1)
        survives = actual[y, x]
        # Never remove untouched vector strokes just because a very thin
        # antialiased endpoint has few dark pixels.
        erased = nd.maximum_filter((old < 220) & (ink - old > 26), size=5)[y, x]
        survives |= ~erased
        if survives.all():
            segments = [path]
        else:
            changes = np.flatnonzero(np.diff(np.r_[False, survives, False]))
            segments = [sh.rdp(points[a:b], .4) for a, b in zip(changes[::2], changes[1::2]) if b-a >= 3]
        kept.extend(segments)
        if j < major_count:
            main += len(segments)
    add = (ink < 170) & (old - ink > 45)
    add = morphology.skeletonize(np.ascontiguousarray(add))
    near_old = nd.maximum_filter(old < 200, size=3)
    for chain in figure_ink._chains(add):
        if len(chain) < 5:
            continue
        y, x = np.array(chain).T
        if (near_old[y, x]).mean() > .8:
            continue
        kept.append(sh.rdp([(float(px), float(py)) for px, py in zip(x, y)], .6))
    return kept, main


def join_supported(paths, evidence, *, max_gap=7.0):
    """Join two stroke tips only when both point into the same observed line."""
    h,w=evidence.shape
    tips=[]
    for k,path in enumerate(paths):
        if len(path)<2 or path[0]==path[-1]:
            continue
        q=np.asarray(sh.densify(path,1.0),float)
        if len(q)<5:
            continue
        for side, tail in enumerate((q,q[::-1])):
            vec=tail[0]-tail[min(5,len(tail)-1)]
            norm=float(np.linalg.norm(vec))
            if norm>0:
                tips.append((k,side,tail[0],vec/norm))
    if len(tips)<2:
        return paths
    from scipy.spatial import cKDTree
    positions=np.array([t[2] for t in tips])
    matches={}
    for a,b in sorted(cKDTree(positions).query_pairs(max_gap)):
        i,_,p,u=tips[a]
        j,_,q,v=tips[b]
        d=float(np.linalg.norm(q-p))
        if i==j or d<1.4:
            continue
        step=(q-p)/d
        if u@step<.80 or v@(-step)<.80:
            continue
        xy=np.rint(np.linspace(p,q,max(5,round(d*2)))[1:-1]).astype(int)
        x,y=xy.T
        hits=evidence[y.clip(0,h-1),x.clip(0,w-1)]
        if hits.mean()<.76:
            continue
        cost=d*(3-u@step+v@step)
        for source,target in ((a,b),(b,a)):
            matches.setdefault(source,[]).append((cost,target))
    choices={}
    for a, options in matches.items():
        options.sort()
        if len(options)==1 or options[0][0]*1.24<options[1][0]:
            choices[a]=options[0][1]
    # A stroke may have a trusted neighbour at *both* tips. The old
    # one-join-per-path guard left A–B and C separate even when B–C was
    # independently supported. Walk the matched tips instead, so each
    # connected chain is rendered in one pen-down. Never add new matches
    # during this walk, or merge merely because destinations are close.
    links = {}
    for a, b in choices.items():
        if choices.get(b) == a:
            links[tips[a][:2]] = tips[b][:2]
    seen = set()
    output = []

    def walk(i, entered_at):
        stroke = []
        while i not in seen:
            seen.add(i)
            points = paths[i] if entered_at == 0 else paths[i][::-1]
            stroke.extend(points)
            nxt = links.get((i, 1 - entered_at))
            if nxt is None:
                break
            i, entered_at = nxt
        return stroke

    for i, path in enumerate(paths):
        if i in seen:
            continue
        free = [side for side in (0, 1) if (i, side) not in links]
        if len(free) == 2:
            seen.add(i)
            output.append(path)
        elif free:
            output.append(walk(i, free[0]))
    # For a closed match graph, keep a single continuous traversal, but
    # don't invent a closing mark or draw two strokes over the same path.
    for i in range(len(paths)):
        if i not in seen:
            output.append(walk(i, 0))
    return output
