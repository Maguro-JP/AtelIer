"""Runtime Pro stage mapping. Base pigments, geometry, and lighting stay separate."""
from __future__ import annotations

import re
import numpy as np
from PIL import Image, ImageChops
from scipy import ndimage as ndi
from atelier.ai.pro_art import effects, flat_shapes, highlight, light, propagate_owners, shade

PAPER = 0

def no_shadow(text):
    return bool(re.search(r'\b(?:no shadows?|flat colou?r)\b|影(?:なし|無し|不要)|明暗(?:なし|無し|不要)',text,re.I))

def effects_requested(text):
    return bool(re.search(r'background glow|background atmosphere|背景(?:に|だけ)(?:淡い)?光|背景エフェクト', text, re.I)
                and not re.search(r'no effects|エフェクト(?:なし|無し|不要)',text,re.I))

def gloss_allowed(text):
    return not re.search(r'no highlights|matte finish|ハイライト(?:なし|無し|不要)|マット',text,re.I)

def owner_ids(labels, shape):
    result=np.asarray(labels,dtype=np.uint8).copy()
    if result.shape!=shape:
        raise ValueError("material observations do not match drawing")
    # Assign independent paint colors to skin/clothing/hair; labels
    # that only distinguish sides of one material do not add a seam.
    for old,new in ((1,2),(3,2),(6,4),(7,4),(8,4),(12,11),(13,11),(14,11),(15,11),(16,4)):
        result[result==old]=new
    return result

def paint_flats(reference, cleaned, labels, retry=0):
    vals=owner_ids(labels,(cleaned.height,cleaned.width))
    allowed=vals!=PAPER
    if not allowed.any():
        return None
    owners=propagate_owners.propose(cleaned,reference,vals,allowed)
    if retry:
        owners=propagate_owners.mend_enclosed_slivers(
            owners,allowed,size_limit=120 if retry>=2 else 90,min_vote=.93 if retry==1 else .87)
    palette=flat_shapes.solid_palette(reference,vals)
    flat,shown,ink=flat_shapes.flat_fill(cleaned,owners,palette)
    return {
       "ink":ink, "flat":flat, "owners":Image.fromarray(owners.astype("uint8")),
       "expected":Image.fromarray(allowed.astype("uint8")*255),
       "clean":cleaned.copy(), "image":shown.convert("RGB"),
    }

def _matching(staged, cleaned):
    # A red-pen or resume edit invalidates every downstream operation
    # associated with previous ink. Never reuse old paint on a new shape.
    before=staged.get("clean")
    return before is not None and cleaned is not None and ImageChops.difference(
        before.convert("RGB"),cleaned.convert("RGB")).getbbox() is None

def direction(measured):
    if not measured or not measured.get("readable"):
        return None
    dx,dy=map(float,(measured.get("dx",0),measured.get("dy",0)))
    size=float(np.hypot(dx,dy))
    if not np.isfinite(size) or size<1e-6:return None
    # phase_tools.light describes the direction toward the light;
    # cast shadows are moved in the opposite direction.
    return -dx/size,-dy/size

def shadow(reference, staged, direction, prompt):
    if no_shadow(prompt):
        return staged["image"],None
    if direction is None:return None,None
    ids=np.asarray(staged["owners"])
    relations=tuple((a,b,r) for a,b,r in ((2,11,8),(2,17,10),(17,4,11))
                    if np.any(ids==a) and np.any(ids==b))
    _,_,out,masks=shade.native_shadow(staged["flat"],reference,ids,staged["ink"],direction,relations)
    return out,{k:Image.fromarray(np.rint(v*255).astype(np.uint8)) for k,v in masks.items()}

def shine(img, reference, staged, vector, prompt, *, use_specular):
    if vector is None or no_shadow(prompt):
        return img,{},{},0
    ids=np.asarray(staged["owners"])
    saved=staged.get("shadow_masks")
    if saved is None:return img,{},{},0
    masks={k:np.asarray(v,dtype=float)/255 for k,v in saved.items()}
    lit,diff=light.diffuse(img,staged["flat"],reference,ids,staged["ink"],masks,vector)
    final=lit; n=0
    if use_specular and gloss_allowed(prompt):
        final,_g,_s,n=highlight.accents(lit,reference,staged["flat"],staged["ink"],ids,
                                      ((2,"hair"),(17,"matte"),(4,"matte")),diff,masks["cast"])
    return final,{"光の面":Image.fromarray(np.rint(diff*255).astype(np.uint8))},{"面の光":lit},n

def atmosphere(img, staged, prompt):
    if not effects_requested(prompt):return img,None
    figure=np.asarray(staged["expected"])!=0
    out,overlay=effects.atmosphere(img,figure,enabled=True)
    return out,overlay

def cleanup_preview(ink, tone):
    """Show the accepted tone without treating it as ink or painting it again."""
    if tone is None or tone.mode != "RGBA" or tone.size != ink.size:
        return ink
    from atelier.ai import draw_tools
    return draw_tools.paint_field(ink, tone.getchannel("A"), np.asarray(tone.convert("RGB")))


def cleanup_tone(ref, ink, labels, prompt, profile):
    if no_shadow(prompt):
        return None
    from atelier.ai.pro_art import tones
    chosen=next((x for x in sorted(tones.ALL,key=len,reverse=True) if x in prompt),None)
    if chosen is None and profile!="neutral":
        return None
    vals=owner_ids(labels,(ink.height,ink.width))
    lum=np.asarray(ref.convert("L"),float)
    level=np.zeros(vals.shape,float)
    for k in (2,4,5,9,10,17):
        area=vals==k
        if area.sum()<80:continue
        den=ndi.gaussian_filter(area.astype(float),2.8)
        gray=ndi.gaussian_filter(lum*area,2.8)/np.maximum(den,1e-5)
        low,mid,hi=np.percentile(gray[area],[10,53,77])
        if hi-low<17:continue
        level[area]=np.clip((mid-gray[area])/max(18,mid-low),0,1)
    shown,alpha=tones.screen(ink,level,chosen or "グラデーション網点")
    if not alpha.any():
        return None
    layer=Image.new("RGBA",ink.size,(38,38,38,0))
    layer.putalpha(Image.fromarray(alpha))
    return shown,layer
