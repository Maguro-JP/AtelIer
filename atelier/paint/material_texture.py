"""Procedural texture overlays. No geometry, lighting or image generation."""
from __future__ import annotations
from numbers import Integral

import numpy as np
from PIL import Image

PRESETS = {
    "linen": "麻の平織り", "twill": "綾織り・デニム", "knit": "ニット",
    "satin": "サテン", "velvet": "ベルベット", "leather": "革のシボ",
    "suede": "スエード", "wood": "木目", "bark": "樹皮",
    "brushed_metal": "ヘアライン金属", "hammered_metal": "槌目金属",
    "glazed_ceramic": "陶器の釉薬", "bisque": "素焼き",
    "stone": "石肌", "frosted_glass": "すりガラス", "paper": "紙の繊維",
}
DEFAULT_COUNTS = {"satin": 9, "wood": 9, "bark": 12, "glazed_ceramic": 11, "brushed_metal": 24}
DEFAULT_COUNT = 16


def _valid(value, low, high, label):
    if isinstance(value, (bool, np.bool_)) or not isinstance(value, Integral) or not low <= value <= high:
        raise ValueError(f"{label} must be an integer between {low} and {high}")


def _hash(x, y, seed):
    z = np.sin(np.remainder(x*127.1 + y*311.7 + seed*17.921, 65536.0)) * 43758.5453
    return z - np.floor(z)


def _grain(u, v, seed):
    ix, iy = np.floor(u), np.floor(v)
    x, y = u-ix, v-iy
    x, y = x*x*(3-2*x), y*y*(3-2*y)
    a, b = _hash(ix, iy, seed), _hash(ix+1, iy, seed)
    c, d = _hash(ix, iy+1, seed), _hash(ix+1, iy+1, seed)
    return ((a*(1-x)+b*x)*(1-y)+(c*(1-x)+d*x)*y)*2-1


def relief(kind, x, y, *, count=16, angle=0, seed=7):
    """Single signed field; count is motif frequency per 256 canvas pixels."""
    if kind not in PRESETS:
        raise ValueError(f"unknown material: {kind}")
    _valid(count, 1, 128, "count")
    _valid(angle, -180, 180, "angle")
    _valid(seed, 0, 2147483647, "seed")
    a = np.deg2rad(angle)
    f = count / 256.0
    u, v = f*(x*np.cos(a)+y*np.sin(a)), f*(-x*np.sin(a)+y*np.cos(a))
    tau = 2*np.pi
    wave = lambda t: np.sin(tau*t)
    noise = lambda a,b,offset=0: _grain(a,b,seed+offset)
    if kind == "linen":
        z = .65*wave(u)*wave(v)+.22*noise(2*u,2*v)
    elif kind == "twill":
        z = .71*wave(v-u*.67)+.24*wave(u)*wave(v)
    elif kind == "knit":
        z = .76*wave(u+np.abs(wave(v))*.23)*(.51+.49*wave(v))
    elif kind == "satin":
        z = .72*wave(v*.54+.26*noise(u*.32,v*.45))+.12*wave(v*6)
    elif kind == "velvet":
        z = .50*noise(u*3,v*3)+.34*noise(u*.48,v*2.2,1)
    elif kind == "leather":
        z0 = noise(u,v)
        z = 1.3*np.abs(z0+.32*noise(u*3,v*3,1))-.48
    elif kind == "suede":
        z = .69*noise(u*3.7,v*5.1)+.22*noise(u*.7,v*2,2)
    elif kind == "wood":
        z = .69*wave(v+.7*noise(u*.08,v*.24))+.23*wave(2.45*v+.7*noise(u*.18,v*.32,9))
    elif kind == "bark":
        z = .84*np.tanh(2.8*noise(u*1.65,v*.16))+.13*noise(u*3,v*1.1)
    elif kind == "brushed_metal":
        z = .72*noise(u*.09,v*4.5)+.18*wave(v*1.7)
    elif kind == "hammered_metal":
        s = noise(u,v)
        z = .83*noise(u-.24,v+.16)-.65*s+.27*wave(u)*wave(v)
    elif kind == "glazed_ceramic":
        z0 = noise(u*.35,v*.35)
        z = .63*z0+.28*np.maximum(noise(u*1.7,v*1.7,8),0)
    elif kind == "bisque":
        z = .63*noise(u*2.8,v*2.8)+.32*noise(u*.51,v*.51,7)
    elif kind == "stone":
        z = .51*noise(u,v)+.31*noise(u*3,v*3,2)+.16*noise(u*7,v*7,5)
    elif kind == "frosted_glass":
        z = .32*np.tanh(4*noise(u*3,v*3))+.39*noise(u*.65,v*.65,6)
    else:
        z = .42*noise(u*2.65,v*.32)+.35*noise(u*4.2,v*2.4,3)+.19*noise(u*.8,v*.8,9)
    return np.clip(z,-1,1)


def layer(image, mask, *, material, count=16, density=35, angle=0, seed=7, protect_ink=True):
    """Return editable overlay and keep the input selection/canvas unchanged."""
    if mask is None or image.size != mask.size:
        raise ValueError("select an area matching the canvas before applying texture")
    _valid(density, 0, 100, "density")
    _valid(count, 1, 128, "count")
    _valid(angle, -180, 180, "angle")
    _valid(seed, 0, 2147483647, "seed")
    if material not in PRESETS:
        raise ValueError(f"unknown material: {material}")
    selection = mask.convert("L")
    box = selection.getbbox()
    out = Image.new("RGBA", image.size, (0,0,0,0))
    if not box or not density:
        return out
    x0,y0,x1,y1 = box
    # Generate with absolute canvas coordinates, in small strips, so the
    # texture origin is stable when the selection moves or becomes larger.
    xx = np.arange(x0,x1,dtype=float)[None,:]
    for ys in range(y0,y1,64):
        ye = min(y1,ys+64)
        part = (x0,ys,x1,ye)
        yy = np.arange(ys,ye,dtype=float)[:,None]
        z = relief(material,xx,yy,count=count,angle=angle,seed=seed)
        base = image.crop(part).convert("RGBA")
        alpha = np.asarray(base.getchannel("A")) == 255
        mask_a = np.asarray(selection.crop(part),dtype=float)/255*alpha
        if protect_ink:
            mask_a *= np.asarray(base.convert("L")) >= 72
        # Density scales opacity only. It cannot add or remove motifs.
        # Preserve the local hue by darkening/lightening mostly neutrally.
        opacity = np.rint(np.abs(z)*density*.78*mask_a).astype(np.uint8)
        shade = np.where(z>=0,238,16).astype(np.uint8)
        patch = np.stack((shade,shade,shade,opacity),axis=-1)
        out.paste(Image.fromarray(patch,"RGBA"),(x0,ys))
    return out


def apply(image, mask, **kwargs):
    result = Image.alpha_composite(image.convert("RGBA"), layer(image, mask, **kwargs))
    return result if image.mode == "RGBA" else result.convert("RGB")
