"""Screentone suggestions isolated from the Pro shape and pen layers."""
import numpy as np
from PIL import Image
from scipy import ndimage as ndi
from atelier.ai import draw_tools

STYLES=("網点", "グラデーション網点", "砂目", "細斜線", "クロス", "ベタ")
EXTRA=("薄墨ぼかし", "フェザー", "織り目", "流線", "短い筆目", "濃淡二段")
ALL=STYLES+EXTRA

def screen(ink, strength, kind, *, enabled=True, pitch=6., seed=7, angle=30.):
    strength=np.asarray(strength,dtype=np.float32)
    w,h=ink.size
    if strength.shape!=(h,w) or not np.isfinite(strength).all():
        raise ValueError("invalid shade field")
    if kind not in ALL:
        raise ValueError(kind)
    if not enabled:
        return ink.copy(),np.zeros((h,w),np.uint8)
    if not np.isfinite(pitch) or not np.isfinite(angle) or pitch<3:
        raise ValueError("invalid pattern spacing or angle")
    strength=np.clip(strength,0,1)
    y,x=np.ogrid[:h,:w]
    theta=np.deg2rad(angle)
    u=x*np.cos(theta)+y*np.sin(theta)
    v=-x*np.sin(theta)+y*np.cos(theta)
    wrap=lambda p:(p+pitch*.5)%pitch-pitch*.5
    if kind in STYLES[:2]:
        local=np.full_like(strength,.48) if kind=="網点" else strength
        radius=pitch*(.095+.26*np.sqrt(local))
        coverage=np.clip(radius+.5-np.hypot(wrap(u),wrap(v)),0,1)
    elif kind=="砂目":
        rng=np.random.default_rng(seed)
        field=rng.random(strength.shape)
        sub=ndi.maximum_filter((field < (.08+.21*strength)).astype(float), size=2)
        coverage=np.where(field < (.055+.20*strength),.64,.18*sub)
    elif kind in ("細斜線","クロス"):
        thickness=.42+.50*strength
        coverage=np.clip(thickness+.48-np.abs(wrap(v)),0,1)
        if kind=="クロス":
            crossing=np.clip(thickness+.48-np.abs(wrap(u)),0,1)*(strength>=.63)
            coverage=np.maximum(coverage,crossing)
    elif kind=="ベタ":
        coverage=np.where(strength>=.86,1.,0.)
    else:
        # Fade within the chosen area. Never draw an outer border around it.
        distance=ndi.distance_transform_edt(strength>=.12)
        fade=np.clip(distance/5.5,0,1)
        if kind=="薄墨ぼかし":
            coverage=fade*.49*strength**.88
        elif kind=="フェザー":
            drift=pitch*.12*np.sin(u/(pitch*2))
            stroke=np.clip(1.24-np.abs(wrap(v+drift)),0,1)
            coverage=stroke*fade*np.clip(.15+strength*.73,0,1)
        elif kind=="織り目":
            warp=np.clip(1.15-np.abs(wrap(v)),0,1)
            weft=np.clip(.98-np.abs(wrap(u)),0,1)
            bias=(np.floor(u/pitch)+np.floor(v/pitch))%2
            coverage=np.maximum(warp*(.35+.42*bias),weft*(.77-.36*bias))*fade*(.25+.54*strength)
        elif kind=="流線":
            bend=pitch*.54*np.sin(u/(pitch*3.5))
            coverage=np.clip(1.12-np.abs(wrap(v+bend)),0,1)*fade*(.18+.65*strength)
        elif kind=="短い筆目":
            row=np.floor(v/pitch)
            jump=1.55*pitch*np.sin(row*18.83+seed)
            body=np.clip(1.28-np.abs(wrap(v)),0,1)
            cap=np.clip((pitch*.53-np.abs(((u+jump)%(pitch*2.65))-pitch*1.325))/1.15,0,1)
            coverage=body*cap*fade*(.20+.75*strength)
        else:
            coverage=fade*np.where(strength>.71,.61,np.where(strength>.30,.25,.06))
    # No tonal boundary line, no masking actual ink, and no marks outside
    # a shadow shape selected by the drawing stage.
    safe=ndi.distance_transform_edt(np.asarray(ink.convert("L"))>=200)>2
    coverage=np.where((strength>=.12)&safe,coverage,0.)
    m=(np.clip(coverage,0,1)*255).round().astype(np.uint8)
    pixels=np.full((h,w,3),38,np.uint8)
    out=draw_tools.paint_field(ink,Image.fromarray(m),pixels)
    return out,m

def masked_mix(ink, strength, material, recipe, *, enabled=True):
    """Compose disjoint masks; a material never overwrites a neighbor's ink."""
    label=np.asarray(material)
    strength=np.asarray(strength,dtype=float)
    if label.shape!=strength.shape: raise ValueError("invalid material field")
    layers=[]
    combined=np.zeros(strength.shape,np.uint8)
    for key,kind,angle,pitch in recipe:
        if any(key==previous for previous,_,_ in layers): raise ValueError("one tone per area")
        _,mask=screen(ink,np.where(label==key,strength,0),kind,enabled=enabled,angle=angle,pitch=pitch)
        if np.any((combined>0)&(mask>0)): raise AssertionError("overlapping material masks")
        combined=np.maximum(combined,mask)
        layers.append((key,kind,int(np.count_nonzero(mask))))
    h,w=combined.shape
    result=draw_tools.paint_field(ink,Image.fromarray(combined),np.full((h,w,3),38,np.uint8))
    return result, combined, layers
