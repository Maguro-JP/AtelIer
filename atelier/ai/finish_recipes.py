"""Selective, executable finishing passes. The base and final QC stay separate."""
from __future__ import annotations

from dataclasses import dataclass
import re

@dataclass(frozen=True)
class Pass:
    key: str
    label: str
    tool: str | None = None

OPS = {
    "garment": Pass("garment","服だけの固有色を整える"),
    "reserve": Pass("reserve","紙の白を確保"),
    "shadows": Pass("shadows","大きな暗部の面","brush"),
    "glaze": Pass("glaze","透ける色を薄く重ねる","watercolor"),
    "edges": Pass("edges","目立ちすぎる境だけをなじませる","brush"),
    "hard": Pass("hard","必要な境にだけ形を置く","paint"),
    "tint": Pass("tint","線を周囲の色になじませる","pen"),
    "dry": Pass("dry","必要な場所に乾いた筆の質感","dry_brush"),
    "light": Pass("light","主役に小さな光","brush"),
    "air": Pass("air","霞の境だけを薄くする","watercolor"),
    "specular": Pass("specular","反射の根拠がある小さな艶","brush"),
    "lift": Pass("lift","明部の紙目を戻す"),
    "hatch": Pass("hatch","面の向きに沿う鉛筆のハッチ","pencil"),
    "review": Pass("review","構図・主役・塗り残しを確認"),
}

PROFILES = {
    "cel": ("shadows","hard","tint","light","review"),
    "watercolor": ("reserve","glaze","edges","dry","review"),
    "gouache": ("shadows","edges","hard","dry","light","review"),
    "oil": ("shadows","edges","glaze","dry","light","review"),
    "graphite": ("reserve","hatch","lift","review"),
    "ink": ("reserve","hatch","review"),
    "neutral": ("shadows","review"),
}

STYLE_TOKENS = {
    "watercolor": r"watercolou?r|水彩",
    "gouache": r"gouache|poster colou?r|ガッシュ|不透明水彩|ポスターカラー",
    "oil": r"oil painting|oil paint|oil portrait|oil on canvas|alla prima|油彩|油絵",
    "graphite": (r"(?:^|[,;])\s*(?:graphite|charcoal)\s*(?=[,;]|$)"
                 r"|\b(?:in|with|using)\s+(?:graphite|charcoal)(?:\s+(?:sticks?|pencils?))?\s*(?=[,;.!?]|$)"
                 r"|\b(?:graphite|charcoal)\s+(?:sketch|study|portrait|drawing|illustration|on paper)\b"
                 r"|pencil drawing|鉛筆画|木炭画|木炭デッサン|木炭で|デッサン"),
    "ink": r"ink drawing|line[- ]?art only|ペン画|線画のみ|線画だけ",
    "cel": r"cell?[- ]?shad(?:e|ed|ing)|anime illustration|anime coloring|アニメ塗り|セル画|セル塗り",
}

def _wants(text, terms):
    for m in re.finditer(terms, text,re.I):
        if not re.search(r"(?:\bno |\bnot |\bwithout )(?:any |a |the )?$",text[max(0,m.start()-22):m.start()],re.I):
            if not re.match(r"(?:は|を)?(?:なし|無し|使わない|不要)",text[m.end():]):
                return True
    return False


def select(prompt, *, line_only=False):
    text = prompt.lower()
    # Specific opaque watercolor words precede generic "watercolor".
    by_medium = next((kind for kind in ("gouache","watercolor","oil","graphite","ink","cel")
                      if _wants(text,STYLE_TOKENS[kind])),None)
    profile = by_medium or ("ink" if line_only else "neutral")
    ids=list(PROFILES[profile])
    if profile == "oil" and not _wants(text,r"glaz(?:e|ing)|グレーズ|グラッシ"):
        ids.remove("glaze")
    if _wants(text,r"flat colou?r|no shadows|影なし|影無し|影不要"):
        if "shadows" in ids: ids.remove("shadows")
    if _wants(text,r"no texture|smooth wash|質感なし|平滑なウォッシュ"):
        if "dry" in ids: ids.remove("dry")
    if _wants(text,r"matte finish|no highlights|ハイライトなし|マット"):
        if "light" in ids: ids.remove("light")
    if _wants(text,r"no line tint|線の色を変えない"):
        if "tint" in ids: ids.remove("tint")
    if _wants(text,r"foggy landscape|misty mountains|misty landscape|霧の風景|霞む山"):
        if "edges" in ids:
            ids[ids.index("edges")]="air"
        if "dry" in ids and not _wants(text,r"foreground texture|手前の質感"):
            ids.remove("dry")  # Do not render high-frequency detail through fog.
    if _wants(text,r"outline only|no hatching|輪郭のみ|ハッチングなし") and "hatch" in ids:
        ids.remove("hatch")
    if "light" in ids and _wants(text,r"chrome|polished metal|(?:glossy|glazed)(?: [\w-]+){0,3} ceramic|光沢のある金属|(?:艶|ツヤ|光沢)のある陶器"):
        ids[ids.index("light")]="specular"
    if not line_only and profile in ("cel","gouache","oil","neutral"):
        from atelier.garment import garment_finish
        if garment_finish.requested(prompt):
            ids.insert(0,"garment")
    return profile, tuple(OPS[key] for key in ids)


def _states(image, source):
    import numpy as np
    from PIL import Image
    from scipy.ndimage import binary_closing, binary_erosion, binary_fill_holes, gaussian_filter, label
    w,h=image.size
    sc=min(1.,480/max(w,h))
    gw,gh=max(2,round(w*sc)),max(2,round(h*sc))
    dst=np.asarray(image.convert("RGB").resize((gw,gh),Image.Resampling.BOX),dtype=np.float32)
    ref=np.asarray(source.convert("RGB").resize((gw,gh),Image.Resampling.BOX),dtype=np.float32)
    border=np.concatenate((ref[:3,:].reshape(-1,3),ref[-3:,:].reshape(-1,3),
                           ref[:,:3].reshape(-1,3),ref[:,-3:].reshape(-1,3)))
    paper=np.median(border,axis=0)
    f=np.linalg.norm(ref-paper,axis=-1) > 28
    group,_=label(binary_closing(f,iterations=1))
    sizes=np.bincount(group.ravel()); sizes[0]=0
    area=int(sizes.max())
    if not .015*gw*gh <= area <= .88*gw*gh:
        return None
    mask=binary_fill_holes(group==np.argmax(sizes))
    inner=binary_erosion(mask,iterations=max(2, round(min(gw,gh)*.015)))
    y_ref=ref @ np.array([.299,.587,.114],dtype=np.float32)
    y_out=dst @ np.array([.299,.587,.114],dtype=np.float32)
    g=gaussian_filter(y_ref,1.5)
    dy,dx=np.gradient(g)
    e=np.hypot(dx,dy)
    return (w,h,gw,gh,dst,ref,mask,inner,y_ref,y_out,dy,dx,e)


def brush_pigment(key, painted_rgb, value_delta):
    """Choose a pigment from existing paint and neutral black or white."""
    import numpy as np

    rgb = np.asarray(painted_rgb, dtype=float)
    delta = float(value_delta)
    if key == "hatch":
        # Graphite is achromatic, even when the reference is colored.
        value = float(rgb @ np.array([.299, .587, .114]))
        return np.full(3, np.clip(value - 45, 48, 142))
    strengths = {"shadows": .36, "tint": .20, "glaze": .23, "edges": .16,
                 "hard": .38, "dry": .24, "light": .42, "air": .20, "specular": .52}
    white = key in ("tint", "light", "air", "specular") or (key != "shadows" and delta > 0)
    strength = strengths[key] * np.clip(abs(delta) / 48., .26, 1.)
    if key == "glaze" and abs(delta) < 3:
        # A difference in reference hue alone never paints over the canvas.
        return rgb
    return rgb * (1. - strength) + (255. if white else 0.) * strength


def render_pass(op, image, source, *, reserve=False, color_target=None, specular_blue=False, conservative=0):
    """Paint proposed tool strokes; output and trace remain separate from QC."""
    import math
    import numpy as np
    from atelier.ai import stroke_shapes
    from atelier.paint import stroke_render

    st=_states(image,source)
    if st is None: return image,[], "主役の面を分離できないため描かない"
    w,h,gw,gh,dst,ref,part,inner,yref,yout,dy,dx,e=st
    # The original provides shape only in the corrected part; using its
    # beige pigment here would gradually undo the explicit navy request.
    if color_target is not None:
        from PIL import Image
        fixed=np.asarray(color_target.resize((gw,gh),Image.Resampling.NEAREST)) > 0
        ref=np.where(fixed[...,None],dst,ref)
        yref=np.where(fixed,yout,yref)
    ux,uy=(w-1)/max(1,gw-1),(h-1)/max(1,gh-1)
    delta=yref-yout
    agreement=np.linalg.norm(ref-dst,axis=2)
    radius=max(1.2,min(3.2, min(w,h)/205))
    # Reserve in input and target lightest values, not the paint over the
    # white areas. Only local brush marks on a usable candidate can enter.
    open_paper=((yref>230)|(yout>247)) if reserve else np.zeros_like(part)
    if op.key=="shadows":
        support=(delta < -7) & (e<8); score=-delta
    elif op.key=="glaze":
        support=(agreement>=10)&(agreement<48)&(e<6); score=agreement
    elif op.key in ("edges","air"):
        support=(e>1)&(e<5)&(agreement>8)&(agreement<42); score=agreement*.45+e
        if op.key=="air":
            support &= np.indices(e.shape)[0] < gh*.52
            support &= yref>126
    elif op.key=="hard":
        support=(e>=5)&(e<=19)&(abs(delta)>11)&(agreement<60); score=abs(delta)+e
    elif op.key=="tint":
        support=(yout<94)&(yref>yout+13)&(e>5); score=delta
    elif op.key=="dry":
        support=(e>4)&(e<14)&(yref<185)&(agreement>12); score=e+agreement*.15
    elif op.key in ("light","specular"):
        support=(delta>12)&(yref>150)&(e<10)&(agreement<66); score=delta
        if op.key=="specular":
            support &= (yref>208)&(delta>18)
            if specular_blue:
                from scipy.ndimage import binary_dilation
                blue=(ref[...,2] > ref[...,0]+24) & (ref[...,2] > ref[...,1]+10)
                support &= binary_dilation(blue,iterations=3)
    elif op.key=="hatch":
        support=(yref<174)&(yref>47)&(e<10); score=185-yref
    else:
        return image,[], "この工程に変更を加えない"
    want=inner&support&~open_paper
    if op.key == "glaze":
        want &= abs(delta) >= 3
    if conservative > 1:
        from scipy.ndimage import binary_erosion
        want &= binary_erosion(inner, iterations=2)
    step=max(4,round(min(gw,gh)/42))
    sites=[]
    for y in range(step,gh-step,step):
        for x in range(step,gw-step,step):
            if want[y,x]: sites.append((float(score[y,x]),y,x))
    sites.sort(key=lambda t:(-t[0],t[1],t[2]))
    limit={"shadows":80,"glaze":120,"edges":64,"hard":64,"tint":48,"dry":98,"light":22,"hatch":150,"air":42,"specular":10}[op.key]
    pressure={"glaze":.42,"edges":.58,"shadows":.56,"hard":.54,"tint":.48,"dry":.65,"light":.52,"hatch":.59,"air":.37,"specular":.50}[op.key]
    if conservative:
        limit=max(1, limit // (2 if conservative == 1 else 4))
    strokes=[]
    for _,y,x in sites[:limit]:
        # The reference can suggest lighting and placement, never pigment.
        # Mix each brush color from the paint already on the canvas.
        rgb = brush_pigment(op.key, dst[y, x], delta[y, x])
        n=math.hypot(dx[y,x],dy[y,x])
        vx,vy=((-dy[y,x]/n,dx[y,x]/n) if n>1.45 else (1.,-.36))
        half=1.6 if op.key in ("light","tint","specular") else 2.5
        ax,ay=round(x-vx*half),round(y-vy*half)
        bx,by=round(x+vx*half),round(y+vy*half)
        if not (inner[ay,ax] and inner[by,bx] and not open_paper[ay,ax] and not open_paper[by,bx]):
            continue
        strokes.append(stroke_shapes.stroke(op.tool or "brush",tuple(round(v) for v in rgb),
                      radius*(1.45 if op.key in ("shadows","glaze") else 1.0),
                      [(ax*ux,ay*uy),(bx*ux,by*uy)],op.label,w,h,flat=pressure))
    if not strokes:
        return image, [], "加筆する局所の根拠が見つからない"
    candidate=stroke_render.render(strokes,image.size,paper=image)
    # Composite the actual strokes only on an eligible layer. In particular,
    # coloring existing ink is not allowed to put a halo outside that ink.
    from PIL import Image
    allow=Image.fromarray(((part & ~open_paper)*255).astype("uint8")).resize((w,h),Image.Resampling.NEAREST)
    permitted=np.asarray(allow,dtype=np.uint8)>0
    if op.key=="tint":
        src=np.asarray(image.convert("RGB"),dtype=np.float32)
        permitted &= (src @ np.array([.299,.587,.114],np.float32)) < 103
    clip=Image.fromarray((permitted*255).astype("uint8"))
    candidate=Image.composite(candidate,image.convert("RGB"),clip)
    if candidate.tobytes()==image.convert("RGB").tobytes():
        return image,[], "筆で有効な差が出なかった"
    return candidate,strokes,None
