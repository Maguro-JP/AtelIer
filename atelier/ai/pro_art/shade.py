"""Independent shape shading and occlusion shadow for fixed illustration material masks."""
from __future__ import annotations
import numpy as np
from PIL import Image
from scipy import ndimage as ndi
from atelier.ai import draw_tools

def _over(base, field, rgb):
    return draw_tools.paint_field(base,Image.fromarray(np.rint(np.clip(field,0,1)*255).astype(np.uint8)),
                                  np.round(np.clip(rgb,0,255)).astype(np.uint8))

def native_shadow(flat, reference, owners, ink, light_vector, occlusions=()):
    w,h=flat.size
    if reference.size!=flat.size or ink.size!=flat.size or owners.shape!=(h,w):
        raise ValueError("shadow layers and drawing must align")
    col=np.asarray(flat.convert("RGB"),dtype=float)
    filled=np.asarray(flat.convert("RGBA"))[...,3] > 0
    owners=np.where(filled,owners,0)
    gray=np.asarray(reference.convert("L"),dtype=float)
    # Compute a broad value plane independently in each material. A dark
    # pigment is not in shadow merely because it is darker than its neighbor.
    form=np.zeros((h,w),float)
    cast=np.zeros_like(form)
    contact=np.zeros_like(form)
    potential={}
    for k in np.unique(owners):
        if k<=0:continue
        owned=owners==k
        if owned.sum()<32:continue
        # Slightly darker buttons, lashes, or markings are different
        # pigments at this scale, not round floating cast shadows.
        close=ndi.grey_closing(gray,size=(19,19))
        speck=(close-gray>18)&owned
        ids,_=ndi.label(speck)
        cnt=np.bincount(ids.ravel())
        cnt[0]=0
        small=np.isin(ids,np.flatnonzero((cnt>4)&(cnt<560)))
        sample=np.where(small,close,gray)
        den=ndi.gaussian_filter(owned.astype(float),3.3)
        smooth=ndi.gaussian_filter(sample*owned,3.3)/np.maximum(den,1e-5)
        lo,mid,upper=np.percentile(smooth[owned],(12,48,77))
        if upper-lo<4:continue
        weight=np.clip((upper-smooth)/max(24.,upper-lo),0,1)
        potential[k]=weight
        z=np.clip((weight-.19)/.72,0,1)
        z=z*z*(3-2*z)
        radius=ndi.distance_transform_edt(owned)
        # Feather only inward: never lay a line around the shadow itself.
        form[owned]=(z*np.minimum(radius/2.3,1))[owned]*.34
    dx,dy=light_vector
    for front,receiver,reach in occlusions:
        src=owners==front
        dst=owners==receiver
        if not src.any() or receiver not in potential:continue
        positive=np.zeros_like(src)
        for a in (.25,.50,.75,1.):
            positive |= ndi.shift(src.astype(np.uint8),(int(round(dy*reach*a)),int(round(dx*reach*a))),
                                  order=0,prefilter=False).astype(bool)
        subject=positive & dst
        evidence=np.clip((potential[receiver]-.31)/.52,0,1)
        support=ndi.gaussian_filter(subject.astype(float),1.)
        cast=np.maximum(cast,np.where(dst,.34*support*evidence,0))
        touch=ndi.distance_transform_edt(~src)
        contact=np.maximum(contact,np.where(subject&(touch<4.3),.16*np.clip(1-touch/4.3,0,1)*evidence,0))
    cast[~filled]=form[~filled]=contact[~filled]=0
    on_white=Image.alpha_composite(Image.new("RGBA",flat.size,"white"),flat).convert("RGB")
    tone1=col*.53+np.array([3.,7.,15.])
    tone2=col*.43+np.array([1.,4.,12.])
    form_only=_over(on_white,form,tone1)
    both=_over(form_only,cast,tone2)
    combined=_over(both,contact,tone2)
    overlay=lambda im:Image.alpha_composite(im.convert("RGBA"),ink.convert("RGBA")).convert("RGB")
    return overlay(on_white),overlay(form_only),overlay(combined),{"form":form,"cast":cast,"contact":contact}
