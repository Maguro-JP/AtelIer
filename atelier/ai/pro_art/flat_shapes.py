"""An isolated native underpaint experiment: color can fill a reviewed shape,
but cannot introduce one or change the reviewed line layer."""
import numpy as np
from PIL import Image
from scipy import ndimage as ndi
from atelier.ai.draw_tools import fill_region


def flat_fill(ink, regions, palette):
    w,h=ink.size
    regions=np.asarray(regions)
    if regions.shape!=(h,w):
        raise ValueError("owner map must match approved ink")
    rgb=np.full((h,w,3),255,dtype=np.uint8)
    image=Image.fromarray(rgb)
    all_mask=np.zeros((h,w),dtype=np.uint8)
    for owner, pigment in sorted(palette.items()):
        if owner<=0: raise ValueError("unassigned region cannot be painted")
        mask=regions==owner
        if not mask.any(): continue
        all_mask[mask]=255
        # A single opaque pigment per previously accepted owner.
        image=fill_region(image,Image.fromarray(mask.astype(np.uint8)*255),pigment)
    rgb=np.asarray(image).copy()
    layer=Image.fromarray(np.dstack((rgb,all_mask)),"RGBA")
    gray=np.asarray(ink.convert("L"),dtype=float)
    # Display ink separately over the flats. Do not touch the actual ink
    # layer or reinterpret its dark shapes as color's boundaries.
    alpha=np.rint(np.clip((255-gray)/255,0,1)*255).astype(np.uint8)
    line_rgb=np.zeros((h,w,3),dtype=np.uint8)
    overlay=Image.fromarray(np.dstack((line_rgb,alpha)),"RGBA")
    shown=Image.alpha_composite(image.convert("RGBA"),overlay)
    return layer,shown,overlay


def shapes_from_closed_ink(ink, material, purity=.87, close_radius=1):
    """Conservative suggestion, not geometry approval. No fill if the
    connected compartment reaches multiple materials or the exterior."""
    material=np.asarray(material)
    gray=np.asarray(ink.convert("L"))
    if material.shape!=gray.shape:
        raise ValueError("observations do not match reviewed drawing bounds")
    barrier=gray<160
    if close_radius:
        barrier |= ndi.binary_closing(barrier,iterations=close_radius)
    stencil,n=ndi.label(~barrier)
    owner=np.zeros_like(stencil,dtype=np.int16)
    uncertain=[]
    for ident,box in enumerate(ndi.find_objects(stencil),1):
        if box is None: continue
        region=stencil[box]==ident
        count=int(region.sum())
        if count<32: continue
        values=material[box][region]
        counts=np.bincount(values)
        k=int(counts.argmax()); score=float(counts[k]/count)
        if not k or score<purity:
            if (values>0).sum()>32: uncertain.append((count,score))
            continue
        owner[box][region]=k
    return owner,uncertain


def solid_palette(reference, material):
    a=np.asarray(reference.convert("RGB"))
    palette={}
    for k in sorted(set(map(int,np.unique(material)))-{0}):
        region=a[np.asarray(material)==k]
        if len(region)<20: continue
        l=region@np.array([.2126,.7152,.0722])
        # Take a stable lit midtone. The brightest wash and darkest shadow
        # are excluded from sampling, not transferred as new regions.
        lo,hi=np.percentile(l,[53,77])
        palette[k]=tuple(np.median(region[(l>=lo)&(l<=hi)],axis=0).astype(int))
    return palette
