"""Diffuse light on the accepted materials. Highlights/FX are separate."""
from __future__ import annotations
import numpy as np
from PIL import Image
from scipy import ndimage as ndi
from atelier.ai import draw_tools

def diffuse(shaded, flat, reference, owner_map, ink, shadow_masks, light_vector, strength=.30):
    w,h=flat.size
    if any(im.size!=flat.size for im in (shaded,reference,ink)) or owner_map.shape!=(h,w):
        raise ValueError("diffuse light requires one accepted canvas geometry")
    if not np.isfinite(strength) or not 0<=strength<=1:raise ValueError("invalid light strength")
    dx,dy=light_vector
    n=float(np.hypot(dx,dy))
    if not np.isfinite(n) or n<.01:raise ValueError("invalid light direction")
    fy,fx=np.ogrid[:h,:w]
    sample=np.asarray(reference.convert("L"),float)
    valid=np.asarray(flat.convert("RGBA"))[...,3]>0
    owners=np.where(valid,owner_map,0)
    field=np.zeros((h,w),float)
    seen_ink=np.asarray(ink.convert("RGBA"))[...,3]>=128
    shadow=np.maximum(shadow_masks["cast"],shadow_masks["contact"]*1.8)
    coord=-(dx*fx+dy*fy)/n
    for k in sorted(set(np.unique(owners))-{0}):
        area=owners==k
        if area.sum()<60:continue
        # Use material-relative lightness, not a global brightness
        # threshold that would confuse white clothing with illumination.
        den=ndi.gaussian_filter(area.astype(float),4.8)
        value=ndi.gaussian_filter(area*sample,4.8)/np.maximum(den,1e-5)
        v0,v1,v2=np.percentile(value[area],[52,70,91])
        pos0,pos1=np.percentile(coord[area],[12,89])
        if v2-v0<5 or pos1-pos0<5:continue
        strength_from_ref=np.clip((value-v0)/max(14,v2-v0),0,1)
        face_to_source=np.clip((coord-pos0)/(pos1-pos0),0,1)
        broad=ndi.gaussian_filter((strength_from_ref*(.18+.82*face_to_source))*area,5.3)/np.maximum(den,1e-5)
        transitions=ndi.distance_transform_edt(area)
        field[area]=(broad*np.minimum(1,transitions/3.1))[area]*strength
    # Keep cast shadow, diffuse shadow edge core, original gaps and ink.
    field*=np.clip(1-5.5*shadow,0,1)*np.clip(1-2.1*shadow_masks["form"],0,1)
    field[~valid | seen_ink]=0
    rgb=np.asarray(shaded.convert("RGB"),float)
    # Brighten the local pigment with slightly warm light, not a flat white
    # shape and not specular gloss. The source RGB never enters the layer.
    light_pigment=rgb+(np.array([250.,237.,221.])-rgb)*.64
    light_pigment=np.maximum(light_pigment,rgb)
    coverage=Image.fromarray(np.rint(np.clip(field,0,1)*255).astype(np.uint8))
    out=draw_tools.paint_field(shaded,coverage,light_pigment.round().astype(np.uint8))
    return out,field
