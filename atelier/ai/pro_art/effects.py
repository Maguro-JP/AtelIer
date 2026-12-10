"""Optional atmosphere overlay; subject and painted layers remain immutable."""
from __future__ import annotations
import numpy as np
from PIL import Image
from scipy.ndimage import binary_fill_holes
from atelier.ai import draw_tools

def atmosphere(image, figure, *, enabled=False, strength=.63, origin=(.07,.12)):
    w,h=image.size
    figure=np.asarray(figure,bool)
    if figure.shape!=(h,w):raise ValueError("effect outline and canvas size differ")
    if not np.isfinite(strength) or not 0<=strength<=1:raise ValueError("invalid effect strength")
    x0,y0=map(float,origin)
    if not (0<=x0<=1 and 0<=y0<=1):raise ValueError("light center must be on the canvas")
    empty=Image.new("RGBA",image.size)
    if not enabled or not strength:
        return image.copy(),empty
    # Holes in paint inside the subject stay protected, not reclassified
    # as background.
    protected=binary_fill_holes(figure)
    # The backdrop reaches the silhouette; a wide feather would leave
    # an artificial white outline around the foreground.
    fade=(~protected).astype(float)
    y,x=np.ogrid[:h,:w]
    y=y/max(1,h-1)
    x=x/max(1,w-1)
    ray=(x-x0)*.68+(y-y0)*.56
    across=(x-x0)*.56-(y-y0)*.68
    light=np.exp(-((ray/.53)**2+(across/.30)**2))
    neutral=np.array([213,219,223],dtype=float)
    lit=np.array([248,239,217],dtype=float)
    pixels=np.round(neutral+light[...,None]*(lit-neutral)).clip(0,255).astype(np.uint8)
    alpha=np.rint(strength*fade*255).astype(np.uint8)
    overlay=Image.fromarray(np.dstack((pixels,alpha)),"RGBA")
    out=draw_tools.paint_field(image,Image.fromarray(alpha),pixels)
    return out,overlay
