"""Finish-stage glints, separate from broad light, cast shade, and ink."""
import math
import numpy as np
from PIL import Image
from scipy import ndimage as ndi
from skimage.morphology import skeletonize
from atelier.ai import draw_tools, figure_ink, stroke_shapes as sh
from atelier.paint import stroke_render

def accents(lit, reference, flat, ink, owners, highlights, diffuse, cast, strength=1.):
    w,h=lit.size
    if any(im.size!=lit.size for im in (reference,flat,ink)) or owners.shape!=(h,w):
        raise ValueError("matching accepted material layers are required")
    if not np.isfinite(strength) or not 0<=strength<=1:
        raise ValueError("invalid specular strength")
    src=np.asarray(reference.convert("L"),float)
    col=np.asarray(lit.convert("RGB"),dtype=float)
    flat_alpha=np.asarray(flat.convert("RGBA"))[...,3]>0
    black=np.asarray(ink.convert("RGBA"))[...,3]>=97
    safe=flat_alpha & ~black & (cast<.10)
    detail=ndi.gaussian_filter(src,1.75)-ndi.gaussian_filter(src,8.6)
    core=ndi.gaussian_filter(src,2.0)
    glow=np.zeros((h,w),float)
    strokes=[]
    hair_ok=np.zeros((h,w),bool)
    target=col.copy()
    for key,kind in highlights:
        m=(owners==key)&flat_alpha
        if m.sum()<75:continue
        d=ndi.distance_transform_edt(m)
        limit=m & (d>=4) & safe & (diffuse>=.022)
        if not limit.any():continue
        if kind=="hair":
            eligible=limit & (core>=np.percentile(core[m],84)) & (detail>=1.4)
            max_alpha=.32
            light=np.array([177,174,201])
        elif kind=="matte":
            eligible=limit & (core>=np.percentile(core[m],94)) & (detail>=2.1)
            max_alpha=.10
            light=np.array([244,221,209])
        else:
            continue
        eligible=ndi.binary_opening(eligible,iterations=1)
        parts,n=ndi.label(eligible)
        sizes=np.bincount(parts.ravel());sizes[0]=0
        keep=np.flatnonzero(sizes>=12)
        keep=sorted(keep,key=lambda x:-sizes[x])[:(5 if kind=="hair" else 4)]
        chosen=np.isin(parts,keep)
        if not chosen.any():continue
        # A soft transition occupies only a small neighborhood of a
        # detected reflection, not the whole already-lit surface.
        mask=ndi.gaussian_filter(chosen.astype(float),1.20)*limit
        glow=np.maximum(glow,mask*max_alpha*strength)
        target[m]=np.maximum(col[m],light)
        if kind!="hair":continue
        hair_ok|=limit & ndi.binary_dilation(chosen,iterations=2)
        for chain in sorted(figure_ink._chains(skeletonize(chosen)),key=len,reverse=True)[:8]:
            if len(chain)<11:continue
            chain=np.asarray(chain)
            pts=sh.rdp(list(map(tuple,chain[:,::-1])),.75)
            if len(pts)<2:continue
            pts=sh.chaikin(pts,closed=False,times=1)
            if math.dist(pts[0],pts[-1])<5:continue
            # Hair receives an actual tapered, subdued brush glint. Cloth
            # stays matte, and uncertain eyelights are not invented.
            strokes.append(sh.stroke("pen",(144,142,170),1.35,pts,"毛束の反射",w,h,low=.17,high=.44))
    painted=draw_tools.paint_field(lit,Image.fromarray(np.rint(glow*255).astype(np.uint8)),target.round().astype(np.uint8))
    brush_field=Image.new("RGBA",(w,h))
    if strokes and strength:
        out=stroke_render.render(strokes,lit.size,paper=painted)
        brush_field=out.convert("RGBA")
        arr=np.asarray(brush_field).copy()
        arr[...,3]=np.where(hair_ok,np.rint(130*strength),0)
        painted=Image.alpha_composite(painted.convert("RGBA"),Image.fromarray(arr)).convert("RGB")
    return painted,glow,hair_ok,len(strokes) if strength else 0
