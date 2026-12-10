"""Bounded color-area authoring from ink and interior samples.
No paint operation edits, extends, or recreates linework."""
import numpy as np
from scipy import ndimage as ndi
from skimage import color, graph

def propose(ink, reference, hints, allowed):
    hints=np.asarray(hints); allowed=np.asarray(allowed,bool)
    if ink.size!=reference.size or hints.shape!=allowed.shape or hints.shape!=(ink.height,ink.width):
        raise ValueError("the approved shape and reference must use the same coordinates")
    darkness=np.asarray(ink.convert("L"))<149
    lab=ndi.gaussian_filter(color.rgb2lab(np.asarray(reference.convert("RGB"))),(.9,.9,0))
    chroma=lab[...,1:]
    # Chroma provides evidence for an unclosed seam. A luminance shadow
    # within one material does not add a new region or change flat pigment.
    gy, gx = np.gradient(chroma,axis=(0,1))
    border_wait=np.hypot(np.linalg.norm(gy,axis=2),np.linalg.norm(gx,axis=2))
    base=1.+np.minimum(8,border_wait*.72)
    base[darkness]=np.inf
    base[~allowed]=np.inf
    proposals=[]
    hint_cores={}
    for k in sorted(set(map(int,np.unique(hints)))-{0}):
        m=(hints==k)&allowed
        core=ndi.distance_transform_edt(m)>6
        if core.sum()<60:
            core=ndi.distance_transform_edt(m)>2
        if core.sum()<15:
            continue
        coords=np.argwhere(core & ~darkness)
        if not len(coords):
            continue
        centers=chroma[core]
        c=np.median(centers,axis=0)
        spread=np.median(np.linalg.norm(centers-c,axis=-1))
        # Soft material evidence: a dark fold of the same garment is
        # still allowed to have exactly the same solid color.
        drift=np.linalg.norm(chroma-c,axis=-1)
        # Use only interior seed points. The entire label field is never
        # transferred to the result.
        ss=coords[(coords[:,0]%4==0)&(coords[:,1]%4==0)]
        if not len(ss):ss=coords[::max(1,len(coords)//16)]
        costs=(base+np.clip((drift-spread-4)/9,0,5))*1.0
        d,_=graph.MCP_Geometric(costs,fully_connected=False).find_costs([tuple(i) for i in ss])
        proposals.append((k,d,drift,spread))
        hint_cores[k]=core
    out=np.zeros(hints.shape,np.int16)
    if not proposals:return out
    vals=np.stack([p[1] for p in proposals],axis=0)
    rank=vals.argsort(axis=0)
    a=np.take_along_axis(vals,rank[:1],axis=0)[0]
    b=np.take_along_axis(vals,rank[1:2],axis=0)[0] if len(vals)>1 else np.full(a.shape,np.inf)
    finite=np.isfinite(a)
    advantage=np.zeros(a.shape)
    advantage[finite]=b[finite]-a[finite]
    inkdist=ndi.distance_transform_edt(~darkness)
    for i,(k,_d,drift,spread) in enumerate(proposals):
        passable=finite&(rank[0]==i)&((advantage>np.maximum(2.2,a*.10))|(inkdist<2.2))
        owner=(drift<max(17,spread*2+11))|(a<17)
        out[passable&owner&(a<145)&allowed]=k
    # Backfill only subpixel-width ink after owners agree around it. This
    # does not touch the actual pen vector or the visible contour.
    free=out==0
    nearest=ndi.distance_transform_edt(free,return_distances=False,return_indices=True)
    refill=darkness&allowed&free
    near=out[tuple(nearest)]
    out[refill]=near[refill]
    # Do not invent isolated little colored islands such as a false lock
    # in the middle of a face. Require an interior anchor or supported ink.
    for k,_d,_c,_v in proposals:
        cc,_=ndi.label((out==k)&~darkness)
        for i,box in enumerate(ndi.find_objects(cc),1):
            if box is None:continue
            comp=cc[box]==i
            mass=int(comp.sum())
            if mass<7 or mass>230:continue
            y,x=box
            scope=(slice(max(0,y.start-3),min(out.shape[0],y.stop+3)),
                   slice(max(0,x.start-3),min(out.shape[1],x.stop+3)))
            region=cc[scope]==i
            anchors=(hint_cores[k][scope]&region).any()
            rim=ndi.binary_dilation(region,iterations=2)&~region
            votes=out[scope][rim]
            vote=np.bincount(votes)
            dest=int(vote[1:].argmax()+1) if len(vote)>1 else 0
            if (not anchors and dest and dest!=k and
                    vote[dest]>=.78*int(rim.sum()) and not (darkness[scope]&rim).any()):
                out[scope][region]=dest
    return mend_enclosed_slivers(out, allowed)


def mend_enclosed_slivers(owners, allowed, size_limit=72, min_vote=.91):
    """Fill only small internal misses with one overwhelmingly-supported
    owner. Open breaks and disputed seams remain explicitly unpainted."""
    x=np.asarray(owners).copy()
    labels,_=ndi.label((x==0)&allowed)
    for k,box in enumerate(ndi.find_objects(labels),1):
        if box is None:continue
        if (labels[box]==k).sum()>size_limit:continue
        y,z=box
        crop=(slice(max(0,y.start-2),min(x.shape[0],y.stop+2)),
              slice(max(0,z.start-2),min(x.shape[1],z.stop+2)))
        region=labels[crop]==k
        rim=ndi.binary_dilation(region,iterations=2)&~region
        votes=x[crop][rim]
        if not len(votes) or (votes==0).any() or not allowed[crop][rim].all():continue
        counts=np.bincount(votes)
        owner=int(counts.argmax())
        if owner>0 and counts[owner]>=min_vote*len(votes):
            x[crop][region]=owner
    return x
