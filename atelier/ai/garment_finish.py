"""Bounded local-color correction; never use a uniform canvas tint."""
from __future__ import annotations

from atelier.figure import part as figure_part

import re

_WORDS = r"(?<![\w-])(?:navy(?: blue)?|dark blue)\s+(?:wool\s+)?(?:coat|jacket)(?!\w)|(?:紺色|濃紺|ネイビー)の?(?:コート|ジャケット)"
_PALETTE = (24, 39, 65)


def requested(prompt):
    for match in re.finditer(_WORDS, prompt, re.I):
        if re.search(r"(?:\bno|\bnot|\bwithout)\s+(?:(?:a|the|any)\s+)?$", prompt[:match.start()], re.I):
            continue
        if re.match(r"(?:は|を)?\s*(?:不要|なし|無し|使わない)", prompt[match.end():]):
            continue
        return True
    return False


@figure_part("garment_finish.resolve")
def resolve(image, source, labels=None, *, allow_scarf_anchor=False):
    import numpy as np
    from PIL import Image
    from scipy.ndimage import binary_erosion, binary_dilation, binary_fill_holes, binary_propagation, label

    w,h = image.size
    ref = np.asarray(source.convert("RGB").resize((w,h),Image.Resampling.BILINEAR), dtype=np.float32)
    src = np.asarray(image.convert("RGB"), dtype=np.float32)
    def red(a):
        return (a[...,0]-a[...,1]>37)&(a[...,0]-a[...,2]>33)&(a[...,1]<.69*a[...,0])
    def dark_blue(a):
        return (a[...,2]-a[...,0]>5)&(a[...,1]>a[...,0]+2)&(a[...,0]<125)
    red_ink = red(ref)|red(src)
    red_guard = binary_dilation(red_ink, iterations=max(1, min(w,h)//170))
    method = "衣服ラベル"
    r,g,b=np.moveaxis(ref,-1,0)
    beige=(r-g>=5)&(r-b>=11)&(r-b<62)&(g>=74)&(r<=244)&(g-b>=-3)
    eligible_border = None
    if labels is not None:
        seg=np.asarray(Image.fromarray(np.asarray(labels,dtype=np.uint8)).resize((w,h),Image.Resampling.NEAREST))
        garment=seg==4  # upper-clothes. Never tint scarf, skin or hair labels.
        if allow_scarf_anchor and garment.any():
            # In a waist-up drawing folded sleeves can be misread as pants.
            # Extend only over touching, matching fabric; never jump gaps or
            # relabel faces/arms. Keep actual lower garments in full-body art.
            yy,xx=np.indices((h,w))
            scarf=(seg==17)&red(ref)
            if scarf.sum()>.01*h*w:
                below=yy>np.quantile(np.where(scarf)[0],.51)
                fabric=beige & ~(red_guard)
                side=(abs(xx-np.median(np.where(garment)[1]))>.12*w)
                matching=np.isin(seg,(5,6,8))&below&fabric&(side|(yy<.89*h)|(seg==8))
                joined=binary_propagation(garment,mask=garment|matching)
                if (joined&~garment).sum()<.20*garment.sum():
                    garment=joined
                    method="衣服ラベル＋つながった同系色の布"
                    # Muted highlights on folds are weaker variants of the same
                    # fabric. Fill enclosed specks only in garment labels, not
                    # cutout background or neighboring skin and accessories.
                    sr,sg,sb=np.moveaxis(src,-1,0)
                    muted=(r-g>=3)&(r-b>=5)&(r-b<58)&(g>=67)
                    muted &= (sr-sg>=2)&(sr-sb>=4)&(sr-sb<65)
                    seams=np.isin(seg,(5,6,8))&below&muted&~red_ink
                    inner_holes=binary_fill_holes(garment)&~garment
                    near_seam=binary_dilation(garment,iterations=max(1,min(w,h)//150))
                    additions=seams & (inner_holes|near_seam)
                    garment |= additions
        # A neutral cloth highlight next to a red scarf is still cloth when
        # the label and both canvases agree. Eroding these pixels leaves halos.
        sr,sg,sb=np.moveaxis(src,-1,0)
        eligible_border=garment & ~red_ink & beige & (sr-sg>=4)&(sr-sb>=8)&(sr-sb<62)
    else:
        method = "赤いマフラーとベージュ系の服の分離"
        if not allow_scarf_anchor:
            return None, None
        # A narrowly scoped fallback for a front-facing scarf/coat portrait
        # on neutral plain paper. It is not person parsing.
        yy,xx=np.indices((h,w))
        borders=np.concatenate((ref[:3].reshape(-1,3), ref[:,:3].reshape(-1,3), ref[:,-3:].reshape(-1,3)))
        paper=np.median(borders,axis=0)
        if np.ptp(paper)>12 or paper.mean()<176:
            return None, None
        anchor=red(ref)&(yy>.23*h)&(yy<.66*h)&(xx>.20*w)&(xx<.76*w)
        if anchor.sum()<.015*h*w:
            return None, None
        garment=beige & (yy > np.quantile(np.where(anchor)[0],.53)) & (np.linalg.norm(ref-paper,axis=-1)>29)
        # Require a coherent swath of fabric, not isolated warm guesses.
        lab,n=label(garment)
        sizes=np.bincount(lab.ravel()); sizes[0]=0
        if not n or sizes.max()<.038*h*w:
            return None, None
        garment=garment & (sizes[lab] >= max(24,.002*h*w))
    garment &= ~red_guard
    if garment.sum()<.026*h*w or garment.sum()>.62*h*w:
        return None, None
    if dark_blue(src)[garment].mean()>.72:
        return None, None
    garment &= (src.max(axis=-1)>47)  # keep near-black ink at full strength.
    # Erode only the hard mask boundary: no feather spill onto scarf/skin.
    interior=binary_erosion(garment,iterations=max(1,min(w,h)//330))
    if eligible_border is not None:
        interior |= eligible_border & (src.max(axis=-1)>47)
    return interior, method


@figure_part("garment_finish.correct")
def correct(image, mask):
    import numpy as np
    from PIL import Image
    from scipy.ndimage import gaussian_filter

    src=np.asarray(image.convert("RGB"),dtype=np.float32)
    lum=src @ np.array([.299,.587,.114],np.float32)
    # A bounded tone curve preserves the order of folds, stitching and light.
    t=np.clip((lum-28)/207,0,1)
    palette=np.array(_PALETTE,np.float32)+t[...,None]*[69,79,91]
    alpha=(.75 + .25*gaussian_filter(mask.astype(np.float32),1.1))*mask
    return Image.fromarray(np.rint(src+(palette-src)*alpha[...,None]).astype("uint8"))
