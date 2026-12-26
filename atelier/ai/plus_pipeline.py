"""Plus is an edit/finish workflow, not a repeat of Pro's drawing stages."""
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
import os
import re

from PIL import Image,ImageDraw,ImageFilter


@dataclass(frozen=True)
class Defect:
    kind: str
    note: str
    box: tuple[int,int,int,int] | None = None


@dataclass(frozen=True)
class HandObservation:
    box: tuple[int,int,int,int]
    readable: bool
    bad: tuple[str,...] = ()
    visible_non_thumb_fingers: int | None = None


@dataclass(frozen=True)
class Inspection:
    defects: tuple[Defect,...] = ()
    unknown: tuple[str,...] = ()
    hands: tuple[HandObservation,...] = ()


def expect_right_or_left(prompt):
    m=re.search(r"\braised (right|left) palm\b",prompt,re.I)
    if m:
        return m[1].lower()
    if "右手を開いて上げる" in prompt:
        return "right"
    if "左手を開いて上げる" in prompt:
        return "left"
    return None


def relative_head_tilt(prompt):
    low=prompt.lower()
    if "head tilted toward the raised hand" in low or "上げた手の方へ首を傾ける" in prompt:
        return 1
    if "head tilted away from the raised hand" in low or "上げた手と反対へ首を傾ける" in prompt:
        return -1
    return 0


def head_tilt_evidence(points, side, direction):
    """Measure the tilt toward a visibly present raised wrist, never guess its side."""
    if not direction:
        return None
    left,right,wrist=points.get("left_eye"),points.get("right_eye"),points.get(side+"_wrist")
    if left is None or right is None or wrist is None:
        return None
    a,b=sorted((left,right))
    width=b[0]-a[0]
    if width<6 or abs(wrist[0]-(a[0]+b[0])/2)<.65*width:
        return None
    slope=(b[1]-a[1])/width
    toward=-1 if wrist[0] < (a[0]+b[0])/2 else 1
    if abs(slope)<.07:
        return "顔の傾きが十分には見えません"
    if slope*toward*direction<0:
        return "顔を傾けた方向が指示と逆です"
    return True


def raised_arm_evidence(points, side, height):
    def lift(side):
        w,e=points.get(side+"_wrist"),points.get(side+"_elbow")
        return (e[1]-w[1])/height if w is not None and e is not None else None
    front=lift(side)
    other=lift("left" if side=="right" else "right")
    if other is not None and other>.08:
        return "反対側の手も上がっています"
    if front is not None and front<.04:
        return "指示した側の手が上がっていません"
    if front is None or abs(front-.06)<.02:
        return None
    return True


def still_life_model_prompt(prompt):
    """Keep recognized still-life foregrounds independent of room keywords."""
    from atelier.ai.plus_style import layout_for
    if layout_for(prompt) not in ("teapot","mug"):
        return prompt
    parts=[p.strip() for p in prompt.split(",")]
    subject_index=next((i for i,p in enumerate(parts) if re.search(r"\b(?:mug|teapot) and\b",p,re.I)),None)
    if subject_index is None:
        return prompt
    subject=parts[subject_index]
    table_pattern=r"(?:a )?(pale )?(?:wooden|wood) (?:kitchen )?table"
    match=re.search(rf" on {table_pattern}$",subject,re.I)
    table_index=subject_index if match else None
    if match:
        subject=subject[:match.start()]
    else:
        for i,p in enumerate(parts):
            match=re.fullmatch(table_pattern,p,re.I)
            if match:
                table_index=i
                break
    if match is None:
        return prompt
    shade="pale " if match[1] else ""
    subject=re.sub(r"^still life of ","",subject,flags=re.I)
    subject=re.sub(r"\b(?:one|1)\s+","a single ",subject,flags=re.I)
    subject=re.sub(r"\s+and\s+"," beside ",subject,flags=re.I)
    context=[p for i,p in enumerate(parts) if i not in (subject_index,table_index)]
    return ", ".join([subject,"simple close-up still life, just two objects",
                      f"bare {shade}wood tabletop",*context])


def blue_object_evidence(image):
    """A cautious count proxy: large and separated blue masses, not a class detector."""
    import numpy as np
    from scipy.ndimage import binary_closing, binary_fill_holes, label
    w,h=image.size
    ratio=min(1,384/max(w,h))
    size=(max(3,round(w*ratio)),max(3,round(h*ratio)))
    rgb=np.asarray(image.convert("RGB").resize(size,Image.Resampling.BOX),dtype=np.int16)
    r,g,b=np.moveaxis(rgb,2,0)
    blue=(b-r>=28)&(b-g>=13)&(b>48)&(r<200)
    close_rounds=max(1,round(max(size)/192))
    labels,n=label(binary_fill_holes(binary_closing(blue,iterations=close_rounds)))
    boxes=[]
    hits=np.bincount(labels.ravel(),minlength=n+1)
    for k in range(1,n+1):
        if hits[k] < .0075*size[0]*size[1]:
            continue
        yy,xx=np.where(labels==k)
        x0,x1,y0,y1=xx.min(),xx.max()+1,yy.min(),yy.max()+1
        if not (.12*size[1] < yy.mean() < .87*size[1]):
            continue  # avoid mistaking border or floor blue trim for a vessel
        if min(x1-x0,y1-y0)<.065*size[0]:
            continue
        boxes.append(tuple(round(int(v)/ratio) for v in (x0,y0,x1,y1)))
    return boxes


def inspect(image, prompt, *, tags=None, stop=lambda: None):
    """Do not infer pass from an unavailable detector. stop() is called
    between detectors so a stopped drawing does not keep the review running."""
    from atelier.qc import request_check
    defects=[]
    unknown=[]
    observed=[]
    try:
        check=request_check.check(image,tags or prompt,fetch=False,model=None)
    except Exception:
        check={}
    stop()
    if check.get("readable"):
        for thing in check.get("missing") or ():
            defects.append(Defect("missing",f"指示にある物が確認できません: {thing}"))
        for thing in check.get("duplicates") or ():
            defects.append(Defect("duplicate",f"重複の可能性: {thing}"))
        for thing in check.get("unknown_unverified") or ():
            unknown.append(f"指示を確認できません: {thing}")
    else:
        unknown.append("指示と生成結果を照合する検品が使えません")
    side=expect_right_or_left(prompt)
    if side:
        try:
            from atelier.ai.two_stage import keypoints
            pts=keypoints(image,threshold=.40)
        except Exception:
            pts={}
        stop()
        pose=raised_arm_evidence(pts,side,image.height)
        direction=relative_head_tilt(prompt)
        if direction:
            measured=head_tilt_evidence(pts,side,direction)
            if isinstance(measured,str):
                defects.append(Defect("head_tilt",measured))
            elif measured is None:
                unknown.append("手に対する顔の傾きを確認できません")
        if isinstance(pose,str):
            defects.append(Defect("pose",pose))
        elif pose is None:
            unknown.append("指定側の手が上がっているか確認できません")
        # A wrist is pose evidence, not evidence of five digits or an open palm.
        try:
            from atelier.person import hand_check
            res=hand_check.check(image,fetch=False,asked=prompt)
            hands=res.get("hands") or ()
            for hand in hands:
                if not hand.get("box"):
                    continue
                box=tuple(map(int,hand["box"]))
                bad=tuple(hand.get("bad") or ())
                measure=hand.get("measure")
                readable=bool(hand.get("seen") and measure and
                              not hand.get("unreadable") and not hand.get("missed"))
                finger_scan=measure.get("fingers") if isinstance(measure,dict) else None
                count=finger_scan.get("count") if readable and isinstance(finger_scan,dict) else None
                observed.append(HandObservation(box,readable,bad,count if type(count) is int else None))
                if bad:
                    defects.append(Defect("hand","手の崩れ: "+"、".join(bad),box))
                elif not readable:
                    unknown.append("手の検出枠はありますが形を確認できません")
            if not hands or not res.get("readable"):
                unknown.append("手の形と指を検品できません")
        except Exception:
            unknown.append("手の形と指を検品できません")
    from atelier.ai.plus_style import layout_for
    from atelier.ai.plus_style import plan_for
    medium=plan_for(prompt)
    scene=medium[0] if medium else layout_for(prompt)
    if scene:
        # Color masses cannot establish exact identity, so do not repair
        # them automatically or claim the requested pair has been confirmed.
        if scene=="teapot":
            blue=blue_object_evidence(image)
            if len(blue)>1:
                defects.append(Defect("duplicate","青い大きな色面が複数。急須は1つの指定なので目視で照合してください"))
        unknown.append("器と果物の種類・数は目視確認が必要です")
    return Inspection(tuple(defects),tuple(unknown),tuple(observed))


def _local_candidate(before, painter, box, prompt, seed):
    w,h=before.size
    if len(box)!=4:
        return None
    x0,y0,x1,y1=map(int,box)
    x0,y0,x1,y1=max(0,x0),max(0,y0),min(w,x1),min(h,y1)
    if x1-x0<14 or y1-y0<14 or (x1-x0)*(y1-y0)>.18*w*h:
        return None
    mask=Image.new("L",(w,h))
    ImageDraw.Draw(mask).rectangle((x0,y0,x1-1,y1-1),fill=255)
    got=painter.redraw(prompt,seed,before,mask,strength=.58)
    if got is None or got.size!=before.size:
        return None
    edge=min(5,max(1,min(x1-x0,y1-y0)//12))
    inner=Image.new("L",(w,h))
    ImageDraw.Draw(inner).rectangle((x0+edge,y0+edge,x1-1-edge,y1-1-edge),fill=255)
    soft=Image.composite(inner.filter(ImageFilter.GaussianBlur(edge*.7)),Image.new("L",(w,h)),mask)
    return Image.composite(got.convert("RGB"),before,soft)


def _hand_match(region, observation):
    """Require appreciable overlap *and* little drift. A nearby hand is not evidence."""
    a,b,c,d=region
    x,y,u,v=observation.box
    overlap=max(0,min(c,u)-max(a,x))*max(0,min(d,v)-max(b,y))
    area=(c-a)*(d-b)+(u-x)*(v-y)-overlap
    return (area>0 and overlap/area>=.30 and
            abs((a+c)-(x+u))<=.75*(c-a) and abs((b+d)-(y+v))<=.75*(d-b))


def _improves(before, after, target):
    """Reading fewer defects because the checker stopped working isn't improvement."""
    old=Counter((d.kind,d.note) for d in before.defects)
    new=Counter((d.kind,d.note) for d in after.defects)
    if new-old or Counter(after.unknown)-Counter(before.unknown):
        return False
    if sum(d.kind==target.kind for d in after.defects)>=sum(d.kind==target.kind for d in before.defects):
        return False
    if target.kind!="hand":
        return True
    # Recheck the actual repaired hand, not just the image's global readability.
    # Two matches are ambiguous, so do not accept the candidate.
    match=[h for h in after.hands if _hand_match(target.box,h)]
    if len(match)!=1 or not match[0].readable or match[0].bad:
        return False
    # A warning can disappear when merged fingers are misread as bent.
    # Keep the count if all four non-thumb fingers were already visible.
    if (match[0].visible_non_thumb_fingers != 4
            and any(h.readable and h.visible_non_thumb_fingers == 4
                    and _hand_match(target.box,h) for h in before.hands)):
        return False
    for other in before.hands:
        if _hand_match(target.box,other) or not other.readable or other.bad:
            continue
        same=[h for h in after.hands if _hand_match(other.box,h)]
        if len(same)!=1 or same[0] is match[0] or not same[0].readable or same[0].bad:
            return False
    return True


def garment_repair(image, requested, *, parts=None):
    """One independently measurable color edit, limited to verified fabric."""
    import numpy as np
    from atelier.ai import phase_tools
    from atelier.garment import garment_finish
    if not garment_finish.requested(requested):
        return image,None
    if parts is None:
        parts=phase_tools.parts(image)
    mask,why=garment_finish.resolve(image,image,parts,allow_scarf_anchor=False)
    if mask is None or not mask.any():
        return image,None
    candidate=garment_finish.correct(image,mask)
    before=np.asarray(image,dtype=np.int16)
    after=np.asarray(candidate,dtype=np.int16)
    def fraction(a):
        r,g,b=np.moveaxis(a[mask],-1,0)
        return float(((b-r>=9)&(g-r>=4)&(r<125)).mean())
    old,new=fraction(before),fraction(after)
    if new<.83 or new-old<.25 or np.any(before[~mask]!=after[~mask]):
        return image,None
    return candidate,{"method":why,"pixels":int(mask.sum()),"navy_before":round(old,3),"navy_after":round(new,3)}


def polish(image,prompt):
    """Small depth/color adjustments only where palette and local signal support them."""
    import numpy as np
    from scipy.ndimage import distance_transform_edt, gaussian_filter, label
    from atelier.ai.draw_tools import paint_field
    from atelier.ai.plus_style import style_for

    style=style_for(prompt)
    if style in ("ink","graphite") or re.search(r"\b(?:flat colors?|no highlights?|no shading)\b|影なし|ハイライトなし",prompt,re.I):
        return image,None
    a=np.asarray(image,dtype=float)
    h,w=a.shape[:2]
    paper=np.median(np.concatenate((a[:3].reshape(-1,3),a[-3:].reshape(-1,3),a[:,:3].reshape(-1,3),a[:,-3:].reshape(-1,3))),axis=0)
    luma=a@np.array([.299,.587,.114])
    # Keep high-contrast contours and edges intact, including those between
    # light and dark paint. Don't re-grade all of the background.
    chroma=a.max(axis=2)-a.min(axis=2)
    body=(np.linalg.norm(a-paper,axis=2)>32) & (chroma>19)
    groups,n=label(body)
    if not n:
        return image,None
    sizes=np.bincount(groups.ravel())
    sizes[0]=0
    use=sizes[groups]>=max(96,.008*w*h)
    depth=distance_transform_edt(use)
    sigma=max(1,min(w,h)/240)
    light=gaussian_filter(luma,sigma*6)
    dy,dx=np.gradient(gaussian_filter(luma,sigma))
    edge=np.hypot(dy,dx)
    mask=np.clip((depth-3*sigma)/(7*sigma),0,1)*np.clip((4.5-edge)/3.5,0,1)
    # Local pigment adjustment is deliberately modest and hue-preserving.
    detail=np.clip(luma-light,-12,12)
    lift=0.95 if style=="watercolor" else 1.35
    d=np.clip(detail*.23+lift,-3.8,4.1)
    m=np.uint8(np.round(mask*190))
    if not m.any():
        return image,None
    c=np.uint8(np.round(np.clip(a+d[...,None]*np.array([.96,1,1.02]),0,255)))
    out=paint_field(image,Image.fromarray(m),c)
    return out,Image.fromarray(m)


def face_trace(reference, points):
    """Extract measured boundaries of actual facial features, rather than ideal ones."""
    import math
    import numpy as np
    from skimage.feature import canny
    from atelier.ai.figure_ink import _chains
    from atelier.ai.stroke_shapes import rdp

    a,b=points.get("left_eye"),points.get("right_eye")
    if a is None or b is None:
        return []
    w,h=reference.size
    gap=math.dist(a,b)
    if not .035*w<gap<.32*w or abs(a[1]-b[1])>.45*gap:
        return []
    cx,cy=(a[0]+b[0])/2,(a[1]+b[1])/2
    nose=points.get("nose") or (cx,cy+.51*gap)
    lip_x=(cx+nose[0])/2
    boxes=[(x-.34*gap,y-.23*gap,x+.34*gap,y+.23*gap) for x,y in (a,b)]
    boxes.append((nose[0]-.29*gap,nose[1]-.23*gap,nose[0]+.40*gap,nose[1]+.35*gap))
    boxes.append((lip_x-.49*gap,nose[1]+.24*gap,lip_x+.49*gap,nose[1]+.77*gap))
    out=[]
    gray=np.asarray(reference.convert("L"),dtype=np.float32)/255.
    for box in boxes:
        x0,y0,x1,y1=(round(v) for v in box)
        if not (0<=x0<x1<w and 0<=y0<y1<h and min(x1-x0,y1-y0)>8):
            continue
        tile=gray[y0:y1,x0:x1]
        if np.percentile(tile,90)-np.percentile(tile,10)<.085:
            continue
        edges=canny(tile,sigma=max(.7,min(1.4,gap/65)),low_threshold=.04,high_threshold=.09)
        traces=[]
        for chain in _chains(edges):
            plen=sum(math.dist(u,v) for u,v in zip(chain,chain[1:]))
            if not .13*gap<plen<2.15*gap:
                continue
            path=rdp([(float(x+x0),float(y+y0)) for y,x in chain],max(.65,gap/90))
            if len(path)>1 and len(set(path))>1:
                traces.append((plen,path))
        traces.sort(key=lambda x:-x[0])
        out.extend(p for _,p in traces[:5])
    return out


def clean_face_overdraw(paths, points):
    """Clip large region boundaries out of the face interior before adding feature ink."""
    import math
    from atelier.ai.stroke_shapes import densify
    a,b=points.get("left_eye"),points.get("right_eye")
    if a is None or b is None:
        return paths
    radius=math.dist(a,b)
    if radius<8:
        return paths
    cx=(a[0]+b[0])/2
    cy=(a[1]+b[1])/2+.43*radius
    out=[]
    for path in paths:
        seg=[]
        for p in densify(path,2):
            # Retain the visible cheek/jaw outline, not tone-region borders
            # through the eyes, nose and lips.
            in_face=((p[0]-cx)/(.74*radius))**2+((p[1]-cy)/(1.04*radius))**2<1
            if in_face:
                if len(seg)>2:
                    out.append(seg)
                seg=[]
            else:
                seg.append(p)
        if len(seg)>2:
            out.append(seg)
    return out


def legacy_trace(reference, tool="pen", *, scene=None):
    """Recover the existing illustration-to-ink conversion and trace its actual strokes."""
    from atelier.ai import phase_tools

    ink=phase_tools.lines_from(reference,solid=True).convert("RGB")
    if scene is not None:
        from atelier.ai.plus_ink import separate_cast_lines
        ink,_=separate_cast_lines(reference,ink,scene)
    ops=_legacy_trace_ops(ink,tool)
    if tool=="pen":
        ink=ink.point(lambda v: int(round(252-(252-v)*.74)) if v<252 else v)
    return ink,ops


TRACE_SIDE=520   # _legacy_trace_ops: 線をなぞる道を測る絵の長い辺（画素）


def _legacy_trace_ops(ink,tool):
    import math
    import numpy as np
    from skimage.morphology import skeletonize
    from atelier.ai import stroke_shapes
    from atelier.ai.figure_ink import _chains

    w,h=ink.size
    sc=min(1,TRACE_SIDE/max(w,h))
    w1,h1=max(2,round(w*sc)),max(2,round(h*sc))
    pixels=np.asarray(ink.convert("L").resize((w1,h1),Image.Resampling.BOX))
    skeleton=skeletonize(pixels<217)
    by_span=[]
    for chain in _chains(skeleton):
        span=sum(math.dist(a,b) for a,b in zip(chain,chain[1:]))
        if span<max(2.5,.008*min(w1,h1)):
            continue
        # 縮めた絵の升は左上の角で元の座標に写す。升の真ん中に写すと、border_lines が色の境とみなす線の組が変わり、
        # 濃く残っていたボタン・瞳・手の輪郭の墨が薄い線に置き換わった（B-275 の 2 回目の直し）
        pts=stroke_shapes.rdp([(float(x)/sc,float(y)/sc) for y,x in chain],max(.65,.55/sc))
        if len(set(pts))<2:
            continue
        by_span.append((span,pts))
    by_span.sort(key=lambda obj:-obj[0])
    ops=[]
    for _,pts in by_span[:440]:
        ops.append(stroke_shapes.stroke(tool,(46,40,41),max(1.0,min(w,h)*.0027),
                          pts,"既存の線画をなぞる",w,h,low=.36,high=.84))
    return ops


INK_REACH=6/256   # _beyond_ink: 描かれた線からこの距離（長い辺に対する割合）の内を通る面の境は、同じ線とみる。composition は長い辺
# 256 画素の絵で面を分け、境が線から 5 画素ほどまで離れるため（幅 4 画素の枠で測って、短い辺の 0.024 倍まで。私の推測）
REST_LEAST=.075   # _beyond_ink: 残す面の境の長さの下限（短い辺に対する割合。composition が線を選ぶ下限と同じ）


def _beyond_ink(paths,ink,stop=lambda:None):
    """面の境の線（paths）のうち、描かれた線（ink の暗い画素）から離れた所だけを残す。
    隣り合う 2 つの面の境は、composition が両側へ離れた 2 本で返すので、先に残した線の近く（両側の分で距離の 2 倍）の線も捨てる"""
    import math
    import numpy as np
    from scipy import ndimage

    w,h=ink.size
    reach=INK_REACH*max(w,h)
    far=ndimage.distance_transform_edt(np.asarray(ink.convert("L"))>=217)>reach
    out=[]
    for path in paths:
        stop()
        runs,run=[],[]
        for (x0,y0),(x1,y1) in zip(path,path[1:]):
            n=max(1,math.ceil(math.hypot(x1-x0,y1-y0)))
            for i in range(n+1):
                x,y=x0+(x1-x0)*i/n,y0+(y1-y0)*i/n
                if far[min(h-1,max(0,round(y))),min(w-1,max(0,round(x)))]:
                    # 残す線は元の折れ点と、切れた端だけで持つ（刻みの点は端の 1 点だけを動かす）
                    if len(run)>1 and i not in (0,1):
                        run[-1]=(x,y)
                    elif not run or run[-1]!=(x,y):
                        run.append((x,y))
                elif run:
                    runs.append(run)
                    run=[]
        runs.append(run)
        runs=[r for r in runs if sum(math.dist(a,b) for a,b in zip(r,r[1:]))>=REST_LEAST*min(w,h)]
        out+=runs
        if runs:
            # 距離は、残した線の囲みを 2*reach だけ広げた所の中だけで測る（外は必ず 2*reach より遠い。絵全体で測ると線の数だけ遅くなった）
            xs,ys=zip(*(p for r in runs for p in r))
            pad=math.ceil(2*reach)+1
            x0,y0=max(0,math.floor(min(xs))-pad),max(0,math.floor(min(ys))-pad)
            x1,y1=min(w,math.ceil(max(xs))+pad+1),min(h,math.ceil(max(ys))+pad+1)
            sheet=Image.new("L",(x1-x0,y1-y0),255)
            for r in runs:
                ImageDraw.Draw(sheet).line([(x-x0,y-y0) for x,y in r],fill=0)
            far[y0:y1,x0:x1]&=ndimage.distance_transform_edt(np.asarray(sheet))>2*reach
    return out


DRAWN_VALLEY=10   # _drawn_lines: 両脇よりこれ（Lab の L）以上暗い細い所を、描かれた線とみる（色のむらを拾わないよう BORDER_VALLEY の 6 より深くする。私の推測）
DRAWN_HUE=12      # _drawn_lines: 色が両脇の色の間からこれ（Lab の距離）以上外れた細い所も、描かれた線とみる（DRAWN_VALLEY より少し大きくする。私の推測）
DRAWN_DARK=54     # _drawn_lines: これ（Lab の L）より明るい細い所は線とみない。淡い影の筋や服のしわの影は、色の境のまま細く薄く引く
# （塗りの手本が線とみる明るさの上限 pro_layers.LINE_DARK の 128 と同じ明るさ）
DRAWN_LEAST=.02   # _drawn_lines: これより小さい塊（囲みの長い辺の、短い辺に対する割合）は線とみない（塗りのむらと点。私の推測）


def _drawn_lines(reference):
    """元の絵に描かれている線（両脇のどちらより暗い細い所と、両脇のどちらの色とも違う暗い細い所）の画素（bool）を、なぞる線のずれの分だけ広げた物。
    border_lines が線の両脇を見る決まり（BORDER_SIDE）と同じ幅で、なぞる線の上ではなく画素ごとに測る。なぞる線の上で測ると、
    ずれた所で線の真ん中を外し、描かれた線を色の境と読む"""
    import math
    import numpy as np
    from scipy import ndimage
    from skimage.color import rgb2lab
    from atelier.ai import border_lines

    lab=rgb2lab(np.asarray(reference.convert("RGB")))
    lab=np.stack([ndimage.gaussian_filter(lab[...,c],.5) for c in range(3)],-1).astype(np.float32)
    L=lab[...,0]
    side=2*round(border_lines.BORDER_SIDE)+1
    line=ndimage.grey_closing(L,size=(side,side))-L>=DRAWN_VALLEY
    # 明るさが隣の面と近い線（青緑の面の茶色の枠など）は、明るさの谷では見えない。両脇のどちらよりも暗く、色が両脇の間（にじんだ
    # 面の境の色）から外れている所も線とみる
    reach=round(border_lines.BORDER_SIDE)
    h,w=L.shape
    padded=np.pad(lab,((reach,reach),(reach,reach),(0,0)),mode="edge")
    for dy,dx in ((0,reach),(reach,0),(round(reach*.7),round(reach*.7)),(round(reach*.7),-round(reach*.7))):
        a=padded[reach+dy:reach+dy+h,reach+dx:reach+dx+w]
        b=padded[reach-dy:reach-dy+h,reach-dx:reach-dx+w]
        ab,ac=b-a,lab-a
        t=np.clip((ab*ac).sum(-1)/np.maximum((ab*ab).sum(-1),1e-6),0,1)[...,None]
        line|=(L<=np.minimum(a[...,0],b[...,0]))&(((ac-t*ab)**2).sum(-1)>=DRAWN_HUE**2)
    line&=L<DRAWN_DARK
    labels,count=ndimage.label(line,structure=np.ones((3,3)))
    least=DRAWN_LEAST*min(reference.size)
    long=np.array([False]+[max(s.stop-s.start for s in box)>=least for box in ndimage.find_objects(labels)])
    # _legacy_trace_ops は長い辺 TRACE_SIDE 画素の絵で細線化し、升の左上を元の座標に写して折れ線を間引くので、線の真ん中からずれる。
    # 囲みは縮めた絵の 1.1 画素分と、抜いた線の帯が描かれた線の片側へ太る分の 1 画素（幅 1〜8 画素の枠の線で測って足りた広さ。私の推測）
    grow=1.1*max(1,max(reference.size)/TRACE_SIDE)+1
    return ndimage.distance_transform_edt(~long[labels])<=math.ceil(grow)


def _clean_legacy_ink(ink):
    """Remove tiny detached weak marks; don't darken or redraw structural lines."""
    import numpy as np
    from scipy import ndimage

    luma=np.asarray(ink.convert("L"))
    labels,count=ndimage.label(luma<=247,structure=np.ones((3,3),dtype=np.uint8))
    if not count:
        return ink
    areas=np.bincount(labels.ravel())
    darkest=ndimage.minimum(luma,labels,index=np.arange(count+1))
    candidates=(areas<=max(14,round(max(ink.size)*.032))) & (darkest>=184)
    candidates[0]=False
    # Protect even weak components near a solid line (fingertips, lashes and joins).
    margin=max(1,round(max(ink.size)/192))
    near=ndimage.maximum_filter(luma<184,size=2*margin+1)
    candidates[np.unique(labels[near])]=False
    remove=candidates[labels]
    if not remove.any():
        return ink
    cleaned=ink.copy()
    mask=Image.fromarray(remove)
    cleaned.paste("white",(0,0,*ink.size),mask)
    return cleaned


def figure_seen(reference) -> bool:
    """絵に人物が写っているか。顔の肌の中に目の対が読めたときだけ True（eye_strokes.find。模型は呼ばない）。
    頼みの言葉や題材の決め打ちで人物とみなさない（風景・無機物・動物・空想・文字・記号の絵で、人物の骨組みの線を引かない）"""
    try:
        from atelier.person import eye_strokes
        return eye_strokes.find(reference) is not None
    except Exception:   # noqa: BLE001  読めなければ人物とみなさない
        return False


def sketch_progress(reference, stop=lambda:None, *, person=None):
    """Plus の構図ラフ（鉛筆）・アタリ（色鉛筆）・描き込みラフ（鉛筆）の段。Pro と同じ部品（rough_strokes.pencil_plan、atari_strokes.strokes）で、
    生成した絵から線を起こす。模型は呼ばない（体の点の模型も部位分けの模型も読まない。部位分けは読んだ物があるときだけ使い、
    体の点の代わりに主役の塊の目印 body_frame.measure(絵, {}) と、人物なら顔の肌と主役の形の見当 body_frame.with_guess で骨組みを引く）。Plus は Pro より速い決まりなので、
    Pro のように構図ラフとアタリを検品して描き直すことはしない。線が作れない段は、ストロークを空にして返す（呼ぶ側が工程の数から外す）。
    工程はどの題材にも同じ（人物を前提にしない）。アタリの人物の骨組みの線は、person が True のときだけ引く。
    person が None なら、絵に人物が写っているか（figure_seen）で決める
    鉛筆のスケッチは Pro の d_thumbs と同じく、細部と調子の線（phases.ROUGH_DETAIL_ONLY）を構図ラフから外し、アタリの後の
    描き込みラフで描く（Issue #453。構図ラフと同じ線を名前だけ変えて繰り返さない）。
    返すのは (絵, ストローク, レイヤー, 画材) を 構図ラフ → アタリ → 描き込みラフ の順に"""
    from atelier.ai import phase_tools, pro_design
    from atelier.paint.stroke_render import render

    stop()
    # 構図ラフの線が出来たら、細部と調子の線を待たずに渡す。前は描き込みラフの線まで作り終えてから最初の筆が動いた（B-782）
    parts = None
    composition, detail = [], []
    try:
        from atelier.ai import rough_strokes
        parts = rough_strokes.pencil_parts(reference)
        lines, _info = next(parts)
        composition = [line for name in ("当たり", "形", "探り", "背景") for line in lines[name]]
    except Exception:   # noqa: BLE001  線が作れない絵は、色の塊の境目から鉛筆の線を起こす（Pro の d_thumbs と同じ落とし方）
        parts, composition = None, []

    def detail_lines():
        """描き込みラフの線（細部と調子）。作れなければ空（その段を飛ばす）"""
        try:
            lines, _info = next(parts)
            return lines["細部"] + lines["調子"]
        except Exception:   # noqa: BLE001
            return []
    if parts is not None and not composition:   # 大きい形の線が 1 本も無い絵は、細部の線を構図ラフにする
        composition, parts = detail_lines(), None
    if not composition:
        rough = []
        try:
            from atelier.ai import scene_strokes
            paths, _masses, ground = scene_strokes.composition(reference)
            rough = scene_strokes.pencil(reference, paths, ground)
        except Exception:   # noqa: BLE001
            rough = []
        from atelier.ai.phases import ROUGH_DETAIL_ONLY
        detail = [line for line in rough if line.get("what") in ROUGH_DETAIL_ONLY]
        composition = [line for line in rough if line.get("what") not in ROUGH_DETAIL_ONLY]
        if not composition:
            composition, detail = rough, []
    rough = composition
    tool = pro_design.medium_of("構図ラフ")
    yield (render(rough, reference.size) if rough else None), rough, "構図ラフ", tool
    stop()
    atari = []
    try:
        from atelier.ai import atari_strokes
        from atelier.person import body_frame
        if person is None:
            person = figure_seen(reference)
        frame = body_frame.measure(reference, {})
        labels = phase_tools.parts_known(reference)
        if person and labels is None and frame.get("kind") == "mass":
            # 部位分けの無い人物の絵は、Pro の模型の無い回と同じく、顔の肌と主役の形の見当（figure_guess）から骨組みを測る。
            # 塊の目印のままだと、腕をたどる所を通らず、Plus のアタリには肘と手首の印と腕の棒が 1 本も無かった
            frame = body_frame.with_guess(reference, frame)
        atari, _rec = atari_strokes.strokes(reference, frame, labels=labels, person=person)
    except Exception:   # noqa: BLE001  測れる物が無い絵（人物でなく、地平線も消失点も読めない）では、アタリの線は無い
        atari = []
    tool = pro_design.medium_of("アタリ")
    yield (render(atari, reference.size) if atari else None), atari, "アタリ", tool
    stop()
    if parts is not None:
        detail = detail_lines()
        stop()
    tool = pro_design.medium_of("描き込みラフ")
    yield (render(detail, reference.size) if detail else None), detail, "描き込みラフ", tool


class NoLines(list):
    """線の段のストロークの代わりに返す、空の印。線を起こすのに失敗したのではなく、絵のどこにも線にする所が無い
    （真っ白・1 色・霧のようになだらかな絵）。描く側は、この段を飛ばして塗りへ進んでよい"""


def trace_progress(reference, stop=lambda:None, *, portrait=False, scene=None):
    """Replay real pen paths on blank paper, labeled as generated-guide tracing."""
    from atelier.ai import scene_strokes
    from atelier.paint.stroke_render import render

    stop()
    paths, _, _ = scene_strokes.composition(reference, detail=True)
    # The coarse scene pass can miss sparse fine lines. Examine the same
    # already-supported line extractor before skipping both ink stages.
    old_ink,old_ops=legacy_trace(reference,"gpen",scene=scene)
    if not paths and not old_ops:
        # 面の境も描かれた線も、2 つの測り方のどちらにも 1 本も無い。前は何も渡さずに終えたので、線を起こし損ねた絵と
        # 見分けられず、真っ白な絵や霧の絵が線画の前で未完了になった
        for layer,tool in (("線画","pen"),("清書","gpen")):
            yield None,NoLines(),layer,tool
        return
    # Major contours first. Keep tracing a short visual pass, not a second
    # drawing pipeline. Longer paths tend to carry the silhouette.
    import math
    paths.sort(key=lambda p:-sum(math.dist(a,b) for a,b in zip(p,p[1:])))
    paths=paths[:100]
    restored=len(old_ops)>=5 or not paths
    if not restored and old_ops:
        # 絵に描かれている線があれば、本数が少なくてもその線をなぞる。面の境の粗い線（composition）は、線の外と内へ離れた所を通るので、
        # 線の近くを通る所は捨て、線の無い面の境だけを足す。前は線が 5 本より少ない絵で面の境だけをなぞり、枠の線が清書に
        # 1 画素も入らず、その両側に別の 2 本の線が出た（B-275。832×1216 の幅 3 画素の枠の線で、清書が覆うのは 7,172 画素のうち 0）
        from atelier.ai.figure_ink import ink_paths
        drawn,_=ink_paths(old_ink,reference=reference if scene is None else None)
        if drawn:
            rest=_beyond_ink(paths,old_ink,stop)
            paths=drawn+rest
            restored=not rest
    details=[]
    cleaned=paths
    if portrait and not restored:
        try:
            from atelier.ai.two_stage import keypoints
            points=keypoints(reference,threshold=.5)
            details=face_trace(reference,points)
            if len(details)>=5:
                cleaned=clean_face_overdraw(paths,points)
        except Exception:
            pass  # No imaginary eyes drawn on an unconfirmed location.
    # 線画と清書には影も陰影の斜線も描かない。影は塗りのあとの「影」の段（light_steps.split）が、影のレイヤーにだけ描く
    # 人物の絵では、髪の線を根元から毛先へ払い、毛先を尖らせる（hair_strokes。読めなければ None で前と同じ引き方）
    from atelier.person import hair_strokes
    hair=hair_strokes.mask(reference) if portrait else None
    # 人物の絵では、目を上まぶた（太い）・まつ毛の束・下まぶた（細い）・瞳の線で引く（eye_strokes。読めなければ None で前と同じ）
    from atelier.person import eye_strokes
    eyes=eye_strokes.find(reference) if portrait else None
    # 線画と清書の線は、人が描く順（部位ごとに顔・髪・胴・腕・脚、部位の中は今のペン先に近い線から。ink_order.order）で渡す。
    # 前は長い順のまま渡し、なぞる再生（InkTraceReplay）が絵の端から端へ飛んで、線があちこちから現れた（B-361）
    from atelier.ai import ink_order, phase_tools
    labels=phase_tools.parts_known(reference) if portrait else None
    def human_order(ops):
        return ink_order.order(ops,reference.size,labels)
    # 同じ物の中の色の境（服の柄・色の切り替え・影の境）の線は輪郭ではないので、短い物は引かず、長い物は細く薄く引く（border_lines）
    # 絵に描かれている線の上は、色の境とみなさずに輪郭のまま引く。なぞる線が描かれた線の真ん中からずれた所と、隣の面との明るさの差が
    # 小さい所で、細い枠の線が色の境として細く薄くなった（B-275。1024×1536 の幅 2 画素の右と下の辺）
    from atelier.ai import border_lines
    drawn_lines=_drawn_lines(reference)
    for layer,tool,lines in (
        ("線画","pen",cleaned+details),
        ("清書","gpen",cleaned+details),
    ):
        stop()
        if layer in ("線画","清書") and restored:
            if layer=="清書":
                ink=_clean_legacy_ink(old_ink)
                ops=_legacy_trace_ops(ink,tool) if ink is not old_ink else old_ops
                if not ops:  # Do not erase all traceable marks from a very sparse guide.
                    ink,ops=old_ink,old_ops
            else:
                # 線画は清書の元になる、つながった輪郭の線だけにする。線の絵の細線化をそのまま
                # なぞると、毛羽・かけら・点・縁の 2 本取りが糸くずとナメクジになった
                from atelier.ai.figure_ink import ink_paths

                pen_lines,major=ink_paths(old_ink,reference=reference if scene is None else None)  # 顔と手の小さな形の線も残す
                if pen_lines:
                    ops=scene_strokes.ink(reference,pen_lines,tool,major_count=major,hair=hair,eyes=eyes)
                    ink=render(ops,reference.size)
                else:
                    ink=old_ink.point(lambda v: int(round(252-(252-v)*.74)) if v<252 else v)
                    ops=[dict(op,tool=tool) for op in old_ops]
            parts={}
            # 線画は前と同じく、色の境に掛かる短い切れ端を引かない（清書は、写した線の絵の墨を消さないよう短い線も残す）
            soft=border_lines.soften(reference,ops,reference.size,parts=parts,keep=drawn_lines,
                                     keep_from=border_lines.BORDER_DROP*min(reference.size) if layer=="線画" else 0.0)
            yield border_lines.repaint(ink,parts,reference.size),human_order(soft),layer,tool
            continue
        ops=scene_strokes.ink(reference,lines,tool,major_count=min(12,len(cleaned) if layer in ("線画","清書") else len(lines)),hair=hair,eyes=eyes)
        ops=human_order(border_lines.soften(reference,ops,reference.size,keep=drawn_lines))
        yield render(ops,reference.size),ops,layer,tool


# Plus の工程。名前・順番・画材・レイヤーは Pro の設計の表（pro_design.PHASES）をそのまま使う（書き写さない）。
# 細部は下塗りの次・影の前に、下塗りでまとめた小さな別の色の物を塗り分ける（light_steps.split の「細部」、#453・#493）。
# 塗り分ける所の無い題材は、その回だけ細部の段を描かずに数から外す（drop）。PLUS_NOT_YET は今は空（設計の工程を全部描く）
from atelier.ai import pro_design  # noqa: E402
PLUS_STAGE = "下絵なぞり・"   # 生成した絵（下絵）をなぞって描く段の印。Pro で道具から描いた絵と取り違えないための名前
PLUS_NOT_YET: tuple[str, ...] = ()
# 利用者に見せる段の名前。内部の名前（PLUS_STAGE、「生成した下敷き」「修正後なぞり・補修」）は窓・記録・試験が段の見分けに
# 使うので変えず、見せるときだけ人の絵描きの工程の言葉に直す（元の絵を写しているように読める言葉を出さない）
SHOWN_NAMES = {"生成した下敷き": "構想", "修正後なぞり・補修": "補修"}


def stage_label(name) -> str:
    """段の名前を、進み具合の欄・状態の帯・会話に出す名前にする。「下絵なぞり・線画」は「線画」"""
    name = str(name or "")
    if name in SHOWN_NAMES:
        return SHOWN_NAMES[name]
    if name.startswith(PLUS_STAGE):
        return name[len(PLUS_STAGE):]
    return name


PLUS_PHASES = tuple(name for name in pro_design.NAMES if name not in PLUS_NOT_YET)
PLUS_LINES = tuple(p.layer for p in pro_design.LINES if p.name not in PLUS_NOT_YET)
PLUS_COLORS = tuple(p.layer for p in pro_design.COLORS if p.name not in PLUS_NOT_YET)
LEAK_DARK = 0.005    # stage_check: 塗りで、手本の暗い所（L < 30）が明るく（L > 50）なった画素の割合の上限（液漏れ。私の推測）
LEAK_LIGHT = 0.0005  # stage_check: 塗りで、手本の明るい所（L > 85）が暗く（L < 50）なった画素の割合の上限（私の推測）
SHADE_WORDS = ("影", "斜線", "ハッチ")   # 線の段に入ってはいけないストロークの what（影は影の段だけが描く）


def stage_check(layer, frame, ops, reference, *, previous=None):
    """描いた段を、その段の役目で確かめる。返すのは {"problems": [...], 数字...}。problems が空なら通った。
    - 線の段（構図ラフ・アタリ・描き込みラフ・線画・清書）: 線が 1 本以上あり、白紙でないこと。鉛筆のラフ（構図ラフ・描き込みラフ）の
      ほかの線の段には影・斜線のストロークが無いこと
    - 塗り: 固有色の塗りが隣の物へ流れていないこと（手本の暗い物が明るく、明るい物が暗くなった画素の割合。0.1.324 の液漏れ）
    - 影・明暗・ハイライト: 前の色の段より手本（生成した絵）に近づくこと（遠ざかる段は描き足しになっていない）
    - 仕上げ: 生成した絵と画素が全部同じこと（Plus は生成の絵を変えない）"""
    import numpy as np
    problems=[]
    got={}
    if layer in PLUS_LINES:
        lines=[op for op in ops or () if op.get("points")]
        got["strokes"]=len(lines)
        ink=int((np.asarray(frame.convert("L"))<250).sum())
        got["ink_px"]=ink
        if not lines or not ink:
            problems.append("線がありません")
        if layer not in ("構図ラフ","描き込みラフ"):
            shade=sum(1 for op in lines if any(w in str(op.get("what","")) for w in SHADE_WORDS))
            got["shade_strokes"]=shade
            if shade:
                problems.append(f"影か斜線の線が {shade} 本あります")
        return dict(got,problems=problems)
    a=np.asarray(frame.convert("RGB").resize(reference.size),dtype=np.int16)
    r=np.asarray(reference.convert("RGB"),dtype=np.int16)
    got["diff_px"]=int((a!=r).any(axis=2).sum())
    if layer=="塗り":
        from skimage.color import rgb2lab
        fl=rgb2lab(a.astype(np.uint8)/255.0)[...,0]
        rl=rgb2lab(r.astype(np.uint8)/255.0)[...,0]
        n=max(1,fl.size)
        dark=int(((rl<30)&(fl>50)).sum())
        light=int(((rl>85)&(fl<50)).sum())
        got.update(dark_to_light=dark,light_to_dark=light)
        if dark>LEAK_DARK*n or light>LEAK_LIGHT*n:
            problems.append(f"塗りの色が隣の物へ流れています（暗→明 {dark} 画素、明→暗 {light} 画素）")
    elif previous is not None:
        p=np.asarray(previous.convert("RGB").resize(reference.size),dtype=np.int16)
        before=float(np.abs(p-r).mean())
        after=float(np.abs(a-r).mean())
        got.update(mean_diff_before=round(before,3),mean_diff_after=round(after,3))
        if after>before:
            problems.append("前の段より生成した絵から遠ざかりました")
    if layer=="仕上げ" and got["diff_px"]:
        problems.append(f"仕上げが生成した絵と {got['diff_px']} 画素違います")
    return dict(got,problems=problems)


def mend_fill(steps, reference):
    """塗りの確かめ（stage_check）で落ちた画素だけを直す。返すのは (直した段の dict, 直した画素の数)。
    手本の暗い所（L < 30）が明るく、明るい所（L > 85）が暗くなった画素（隣の物へ流れた色）を、
    塗りと、塗りに重ねて描く影・明暗・ハイライトの段で、生成した絵の色に戻す。ほかの画素は 1 つも変えない。
    塗りだけを直すと、影から先の段に流れた色が残り、影の段で流れが見えてしまうので、色の段をそろえて直す"""
    import numpy as np
    from skimage.color import rgb2lab
    r=np.asarray(reference.convert("RGB"))
    fill=np.asarray(steps["塗り"].convert("RGB").resize(reference.size))
    rl=rgb2lab(r/255.0)[...,0]
    fl=rgb2lab(fill/255.0)[...,0]
    bad=((rl<30)&(fl>50))|((rl>85)&(fl<50))
    count=int(bad.sum())
    if not count:
        return steps,0
    out=dict(steps)
    for layer in PLUS_COLORS:
        if layer=="仕上げ" or layer not in steps:
            continue   # 仕上げは生成した絵そのもの
        a=np.asarray(steps[layer].convert("RGB").resize(reference.size)).copy()
        a[bad]=r[bad]
        out[layer]=Image.fromarray(a)
    return out,count


def mend_lines(layer, ops, reference):
    """確かめ（stage_check）に落ちた線の段を、線のストロークだけから描き直す。返すのは (絵, ストローク, 確かめ)。
    影・斜線のストロークは除く（影は影の段だけが描く）。描ける線が 1 本も無ければ None"""
    from atelier.paint.stroke_render import render
    lines=[op for op in ops if op.get("points") and not any(w in str(op.get("what","")) for w in SHADE_WORDS)]
    if not lines:
        return None
    frame=render(lines,reference.size)
    return frame,lines,stage_check(layer,frame,lines,reference)


def one_color(image):
    """絵が 1 色だけか（各成分の開きが 2 以内。圧縮の揺れを除く。私の推測）"""
    return all(high-low<=2 for low,high in image.convert("RGB").getextrema())


class PlusReplayIncomplete(RuntimeError):
    """The worker did not receive a successful presentation receipt."""
    def __init__(self, layer, why, partial=None):
        super().__init__(f"Plusの{layer}は未完了です（{why}）")
        self.partial = partial


class Ahead:
    """窓の筆が今の段を描いている間に、次の段のなぞる線と塗り分けを裏で作っておく。
    どの段も生成した絵 1 枚だけから決まるので、答えは段ごとに作るのと同じ。前は筆が段を描き終えてから次の段を作り始めたので、
    768×1152 の絵の線画の前で 24 秒、下塗りの前で 6 秒（どちらも空いた機械の計算の秒）、筆が止まっていた（B-782）。
    settled() は、裏の検品が済んだか。線を引く順は検品が読んだ部位分けで決まるので、線の段は検品のあとか、筆が下描きを
    描き終えて線の段を求めたときに作り始める（前と同じ部位分けを使う）"""

    def __init__(self, parts, last, stop, settled):
        import queue
        import threading
        self.parts,self.last,self.stop,self.settled=parts,last,stop,settled
        self.made=queue.SimpleQueue()
        self.asked=threading.Event()
        self.quit=threading.Event()

    def _check(self):
        self.stop()
        if self.quit.is_set():
            raise InterruptedError("先の段はもう使いません")

    def _work(self, source):
        try:
            for k,part in enumerate(self.parts):
                while k and not self.settled() and not self.asked.wait(.05):
                    self._check()
                for item in part(source,self._check):
                    self.made.put(("段",item))
                self.made.put(("組",None))
            self._check()
            self.made.put(("塗り",self.last(source)))
        except BaseException as error:   # noqa: BLE001  描く側の糸で、その段を求めた所で投げ直す
            self.made.put(("落ちた",error))

    def _next(self):
        import queue
        while True:
            self.stop()
            try:
                kind,value=self.made.get(timeout=.05)
            except queue.Empty:
                continue
            if kind=="落ちた":
                raise value
            return kind,value

    def read(self, source):
        """段を順に渡す（trace と同じ形）。途中でやめたら、裏の計算も次の区切りでやめる"""
        import threading
        threading.Thread(target=self._work,args=(source,),name="plus-ahead",daemon=True).start()
        done=False
        try:
            for _part in self.parts:
                while True:
                    kind,item=self._next()
                    if kind=="組":
                        self.asked.set()
                        break
                    yield item
            done=True
        finally:
            if not done:
                self.quit.set()

    def steps(self):
        """塗りの段の絵（light_steps.split_finish の答え）"""
        return self._next()[1]


def run(painter,prompt,seed,size,keep: Path,*, be_inspected=inspect,say=lambda _m:None,on_stage=None,stop=lambda:None,inspection_prompt=None,trace=None):
    """Trace the generation as-is. Inspection cannot edit Plus's source."""
    return _run(painter,prompt,seed,size,keep,be_inspected=be_inspected,say=say,on_stage=on_stage,stop=stop,
                inspection_prompt=inspection_prompt,trace=trace,processing=False)


def run_processing(painter,prompt,seed,size,keep: Path,*, be_inspected=inspect,say=lambda _m:None,on_stage=None,stop=lambda:None,inspection_prompt=None,trace=None):
    """Explicit processing trial for the isolated repair workflow, never called by Plus."""
    return _run(painter,prompt,seed,size,keep,be_inspected=be_inspected,say=say,on_stage=on_stage,stop=stop,
                inspection_prompt=inspection_prompt,trace=trace,processing=True)


def _run(painter,prompt,seed,size,keep: Path,*, be_inspected,say,on_stage,stop,inspection_prompt,trace,processing):
    size=size or (832,1216)
    keep.mkdir(parents=True,exist_ok=True)
    from atelier import figure
    if figure.in_parts():   # Plus は拡張が無くても描けるので、無いことは知らせない
        say(figure.summary())
    import json
    import time
    t_stage=time.perf_counter()
    parts_of=None   # 既定のなぞりの 2 つの組（下描きの段、線の段）。渡された trace では None
    if trace is None:
        text=inspection_prompt or prompt
        portrait=bool(re.search(r"\bportrait\b|人物|肖像",text,re.I))
        scene=None
        if os.environ.get("ATELIER_EXPERIMENT_PLUS_SEPARATE_INK")=="1":
            from atelier.ai.plus_style import layout_for
            scene=layout_for(re.sub(r"\bmatte green pear\b","green pear",text,flags=re.I))
        parts_of=(lambda image,stop: sketch_progress(image,stop,person=None),
                  lambda image,stop: trace_progress(image,stop,portrait=portrait,scene=scene))
        def trace(image,stop):
            for part in parts_of:
                yield from part(image,stop)
    rows=[]
    from atelier.ai.phases import count_note
    # 進み具合の欄の 1 行「工程 i/N 名前　累計 m 工程」。見せる段に入ったその時に知らせる。前は段の絵を窓に渡して筆の再生を
    # 待ち終えてから名前だけを知らせたので、再生の間ずっと前の段の名前が出ていた。N は、これから必ず来る段（下の always）と、
    # ここまでに見せた段の数。なぞる下絵のレイヤーの数と、確かめの途中の段は前もって分からないので、来た時に N を足す
    # 工程は Pro と同じ人の描き方の順（pro_design.PHASES の 構図ラフ → アタリ → 描き込みラフ → 線画 → 清書 → 下塗り → 細部 → 影 → 明暗 → ハイライト → 仕上げ）に
    # 分け、工程ごとに別のレイヤーに描いて、描いた段ごとに確かめる（stage_check）。前は線画・清書と、塗りから後の 4 枚だけで、
    # 下描き（ラフ画・アタリ）と仕上げが無く、N も段が来るたびに 4 → 9 と増えていた。今は初めに全部の段を数えて N を出し、
    # 線を起こせなかった段だけを外す（drop）
    always=["生成した下敷き",*(PLUS_STAGE+pro_design.layer_of(name) for name in PLUS_PHASES),"指示と崩れの確認","仕上がりの確認"]   # 段の名前はレイヤーの名前（下塗りの段は「塗り」。窓と記録が段をこの名前で見分ける）
    shown=[0]
    def announce(name):
        shown[0]+=1
        if name in always:
            always.remove(name)
        n=shown[0]+len(always)
        say(f"工程 {shown[0]}/{n}「{stage_label(name)}」")
        say(count_note(shown[0],n,shown[0]))   # Plus は描き直さないので、累計は見せた段の数と同じ

    def drop(name):
        """来なかった段（線を起こせなかったラフ画・アタリなど）を、これから来る段の数から外す"""
        if name in always:
            always.remove(name)

    def stage(name, image, *, uninspected=False, announced=False, **facts):
        nonlocal t_stage
        if not announced:
            announce(name)
        path=keep/f"{len(rows)+1:02d}-{name}.png"
        image.save(path)
        ops=facts.pop("drawing_strokes",[])
        now=time.perf_counter()
        row={"phase":name,"image":str(path),"numbers":facts,"seconds":round(now-t_stage,2),
             "fixed":name in ("局所修正を採用","衣服の固有色だけ修正","確認済みの背景の汚れだけ修正","果物の強い反射だけ調整"),"found":list(facts.get("defects",())),
             "after":list(facts.get("left",())),"unread":list(facts.get("unknown",())),
             "presentation_only":name.startswith(("下絵なぞり","修正後なぞり"))}
        if uninspected:
            row["uninspected"]=True
        if "left" in facts:
            row["found"]=list(facts["left"])
        if facts.get("check",{}).get("problems"):
            row["found"]=list(facts["check"]["problems"])
        t_stage=now
        rows.append(row)
        if on_stage:
            on_stage(image.copy(),dict(row,drawing_strokes=ops))
    stop()
    generation_prompt=(still_life_model_prompt(prompt)
                       if os.environ.get("ATELIER_EXPERIMENT_PLUS_STILL_MODEL_CUES")=="1" else prompt)
    announce("生成した下敷き")   # 模型が描いている間も、今の段を出す（描き終わってから出すと、描いている間は前の知らせのまま）
    image=painter.paint(generation_prompt,seed,size=size)
    if image is None:
        raise RuntimeError("Plusモードの生成に失敗しました")
    out=image.convert("RGB")
    stage("生成した下敷き",out,uninspected=True,announced=True,**({"model_prompt":generation_prompt}
                                if generation_prompt!=prompt else {}))
    stop()
    asked = inspection_prompt or prompt
    from concurrent.futures import ThreadPoolExecutor, wait
    from threading import Event
    cancelled=Event()
    import inspect as signature_reader
    try:   # 止める旗を受け取れる検品には渡し、検品の区切りごとに止める（受け取れない試験の偽物はそのまま呼ぶ）
        takes_stop="stop" in signature_reader.signature(be_inspected).parameters
    except (TypeError,ValueError):
        takes_stop=False

    def review_in_background(base):
        output=base
        log=[]
        def note(name,image,**fields):
            log.append((name,image.copy(),dict(fields,background=True)))
        begin=time.perf_counter()
        def check_stop():
            stop()
            if cancelled.is_set():
                raise RuntimeError("Plusの描画を中止しました")
        def checked_image(image):
            # A failed optional checker must not discard a successful
            # generation, admit an unverified edit, or swallow Stop.
            check_stop()
            try:
                result=(be_inspected(image.copy(),asked,stop=check_stop) if takes_stop
                        else be_inspected(image.copy(),asked))
            except Exception as error:
                from atelier.ai.engine import Stopped
                if isinstance(error,Stopped):
                    raise
                result=None
            check_stop()
            return result if isinstance(result,Inspection) else None
        review=checked_image(output)
        if review is None:
            review=Inspection(unknown=("指示と崩れの検品ができなかったため、元の画像をそのまま残しました",))
            note("指示と崩れの確認",output,defects=[],unknown=review.unknown)
            return output,review,log,time.perf_counter()-begin
        note("指示と崩れの確認",output,defects=[d.note for d in review.defects],unknown=review.unknown)
        if not processing:
            return output,review,log,time.perf_counter()-begin
        check_stop()
        try:
            tinted, evidence=garment_repair(output,asked)
        except Exception:
            tinted,evidence=output,None  # No trusted mask, keep the original.
        if evidence is not None:
            checked=checked_image(tinted)
            current={(d.kind,d.note) for d in review.defects}
            if checked is not None and ({(d.kind,d.note) for d in checked.defects}<=current
                                        and set(checked.unknown)<=set(review.unknown)):
                output,review=tinted,checked
                note("衣服の固有色だけ修正",output,**evidence)
        attempts=0  # 種をずらす数え。直す崩れの数には上限を置かない（前は 2 件で打ち切り、3 件目からの崩れを直さずに残した）
        for d in review.defects:
            check_stop()
            if d not in review.defects or d.box is None:
                continue
            if d.kind in ("reviewed_background_mark","reviewed_apple_glint","reviewed_pear_glint"):
                from atelier.ai.plus_retouch import repair_dark_mark,soften_fruit_glint
                attempts+=1
                if d.kind=="reviewed_background_mark":
                    candidate,evidence=repair_dark_mark(output,d.box)
                    name="確認済みの背景の汚れだけ修正"
                else:
                    candidate,evidence=soften_fruit_glint(output,d.box,asked,fruit=d.kind.split("_")[1])
                    name="果物の強い反射だけ調整"
                checked=checked_image(candidate) if evidence else None
                if checked is not None and _improves(review,checked,d):
                    output,review=candidate,checked
                    note(name,output,**evidence)
                else:
                    note("局所修正を見送り",output,region=d.box,reason="周囲を保った改善を確認できない")
                continue
            if not callable(getattr(painter,"redraw",None)):
                continue
            attempts+=1
            from atelier.person.hand_check import FIX_WORDS
            try:
                candidate=_local_candidate(output,painter,d.box,f"{prompt}, {FIX_WORDS.get(d.kind,d.note)}",seed+101*attempts)
            except Exception as e:
                check_stop()
                note("局所修正を見送り",output,region=d.box,reason=f"候補を作れません: {type(e).__name__}")
                continue
            check_stop()
            checked=checked_image(candidate) if candidate is not None and candidate.tobytes()!=output.tobytes() else None
            if checked is not None and _improves(review,checked,d):
                output,review=candidate,checked
                note("局所修正を採用",output,region=d.box)
            else:
                note("局所修正を見送り",output,region=d.box,reason="改善を確認できない、または別の崩れが増えた")
        check_stop()
        # A color treatment does not hide an unknown or missing subject.
        if not review.defects and not review.unknown:
            candidate, mask=polish(output,asked)
            if mask is not None and candidate.tobytes()!=output.tobytes():
                checked=checked_image(candidate)
                if checked is not None and not checked.defects and not checked.unknown:
                    output,review=candidate,checked
                    note("光と色の仕上げ",output)
        return output,review,log,time.perf_counter()-begin

    ahead=None
    if parts_of is not None and on_stage is not None:
        def paint_steps(image):
            from atelier.ai import light_steps
            return light_steps.split_finish(image)
        ahead=Ahead(parts_of,paint_steps,stop,lambda: work.done() or cancelled.is_set())
    trace_marks={}
    checked_stages=[]
    last_frame=[None]   # 確かめを通った線の段の最後の絵（線画・清書で止めるときに、作業途中として残す）
    lineless=set()      # 線にする所が無いので飛ばした線の段
    def replay_initial(source):
        seen=set()
        for frame,ops,layer,tool in (ahead.read(source) if ahead is not None else trace(source,stop)):
            seen.add(layer)
            if not ops or frame is None:
                if isinstance(ops,NoLines):
                    lineless.add(layer)
                drop(PLUS_STAGE+layer)
                continue
            check=stage_check(layer,frame,ops,source)
            if layer in ("線画","清書") and check["problems"]:
                # 落ちた線画・清書のまま次の工程へ進まない（#627）。線のストロークから描き直して確かめ直す
                first=check["problems"]
                mended=mend_lines(layer,ops,source)
                if mended is not None and not mended[2]["problems"]:
                    frame,ops,check=mended
                    check["mended_before"]=first
                elif not processing:
                    why="確かめを通りません: "+"、".join(first[:2])
                    say(f"Plus の{layer}が確かめを通らなかったので、次の工程へ進まずに止めました（{'、'.join(first[:2])}）")
                    raise PlusReplayIncomplete(layer,why,partial=last_frame[0])
            trace_marks[layer]=ops
            last_frame[0]=frame
            checked_stages.append((layer,check))
            stage(PLUS_STAGE+layer,frame,strokes=len(ops),source="generated_guide",
                  preview_only=True,display_layer=layer,tool=tool,drawing_strokes=ops,
                  follow_ink=layer in ("線画","清書"),check=check)
        for layer in PLUS_LINES:
            if layer not in seen:   # 渡された trace が出さなかった線の段（試験の trace など）
                drop(PLUS_STAGE+layer)
        # 線画と清書は、塗りの前に必ず描く工程（docs/knowledge/plus-stage-boundaries.md）。描けなかったら、欠けた工程の名前と
        # 理由を知らせて止め、下塗りへ進まない。前は欠けた工程を数から外すだけで下塗りから仕上がりの確認まで進み、
        # 欠けたことがどこにも残らなかった（#401）。描いたところまでの絵は、作業途中として残す（engine が別のファイルに置く）
        # 線にする所が無い絵（NoLines）は、描く線が無いだけなので止めずに塗りへ進み、飛ばしたことを確かめの記録に残す
        if not processing and not {"線画","清書"}<=lineless:
            for layer in ("線画","清書"):
                if layer not in trace_marks:
                    why="線を起こせませんでした" if layer in seen else "線の工程が出ませんでした"
                    say(f"Plus の{layer}を描けなかったので、下塗りへ進まずに止めました（{why}）")
                    raise PlusReplayIncomplete(layer,why,partial=last_frame[0])
        # Preview the generated pigment while inspection still runs. The
        # corrected image is a local delta over this result, not a new pass
        # beginning on the white canvas.
        # 塗り（下塗り）は陰影を抜いた固有色にし、影・明暗・ハイライト・仕上げはそれぞれ別のレイヤーに筆で描く（塗りに混ぜない）。
        # 仕上げは生成の絵そのものなので、重ねた見え方は前と同じ
        from atelier.ai import light_steps
        steps=ahead.steps() if ahead is not None else light_steps.split_finish(source)
        # 色の段を人物の形の外の縁まで届かせる（固有色の絵は外の線を紙にまとめ、外の縁の内側に紙の白が残った）。
        # 埋めるのは塗りの段で、ほかの色の段は埋めた所を塗りと同じ色にする（影・明暗・ハイライトは外の縁に何も足さない）。
        # 塗りだけを届かせると、次の段が塗りより生成した絵から遠ざかった。段ごとに埋め方を決めると、影の段で外の縁に沿う
        # 細い影の色の筋ができ、影の筆がその筋の上を筆を上げずに跳んだ。仕上げは生成した絵そのものなので触らない
        import numpy as np
        from atelier.paint import pro_layers
        base=steps["塗り"].convert("RGB")
        filled=np.asarray(pro_layers.reach_rim(base,source))
        # 外の縁で紙のまま残した画素（pro_layers._rim_closer）も、ほかの色の段を塗りの段と同じ色にそろえる（pro_layers.rim_band）
        rim=(filled!=np.asarray(base)).any(axis=2)|pro_layers.rim_band(base,source)
        if rim.any():
            def reach(v):
                a=np.asarray(v.convert("RGB").resize(base.size)).copy()
                a[rim]=filled[rim]
                return Image.fromarray(a)
            steps={k:(v if k=="仕上げ" else reach(v)) for k,v in steps.items()}
        previous=None
        for layer in PLUS_COLORS:
            if layer=="細部" and not light_steps.has_detail(steps):
                drop(PLUS_STAGE+layer)   # 塗り分ける細部の無い題材は、細部の段に時間をかけずに影へ進む
                continue
            check=stage_check(layer,steps[layer],None,source,previous=previous)
            if layer=="塗り" and check["problems"]:
                # 塗りが落ちたまま影・明暗へ進まない（#450）。落ちた画素だけを直して確かめ直す
                first=check["problems"]
                steps,mended=mend_fill(steps,source)
                if mended:
                    check=stage_check(layer,steps[layer],None,source,previous=previous)
                    check.update(mended_px=mended,mended_before=first)
            checked_stages.append((layer,check))
            stage(PLUS_STAGE+layer,steps[layer],source="generated_guide",preview_only=True,
                  display_layer=layer,tool=pro_design.medium_of(layer),keep_ink=True,check=check)
            if layer=="塗り" and check["problems"]:
                # 直しても通らない塗り。塗りまでは見せたまま、影から先を描かずに未完了として止める（窓は途中の絵を残す）
                raise PlusReplayIncomplete(layer,"塗りが確かめを通らないため、影・明暗へ進みません: "
                                           +"、".join(check["problems"][:2]),steps[layer].copy())
            previous=steps[layer]

    initial=out
    pool=ThreadPoolExecutor(max_workers=1,thread_name_prefix="plus-review")
    work=pool.submit(review_in_background,initial)
    try:
        replay_initial(initial)
        # 検品の終わりを待つ間も止める旗を見る。前は結果を待ち続け、止めても検品が終わるまで描く仕事が残った
        while not wait((work,),timeout=.05).done:
            stop()
        stop()
        out,review,edit_log,review_seconds=work.result()
    except BaseException:
        # 止めた・見せ方が途中で切れた回は、検品の終わりを待たずに抜ける。検品は cancelled を見て次の区切りで止まり、
        # その結果は使わない（古い検品で途中の絵を完成にしない）
        cancelled.set()
        work.cancel()
        pool.shutdown(wait=False,cancel_futures=True)
        raise
    pool.shutdown(wait=True)
    stop()
    for name,frame,facts in edit_log:
        stage(name,frame,**facts)
    from PIL import ImageChops
    repair=ImageChops.difference(initial,out).getbbox()
    if repair is not None:
        # 直した所は一番上の「仕上げ」に置く（影・明暗・ハイライトのレイヤーの下の塗りへ戻さない）
        stage("修正後なぞり・補修",out,source="checked_edit",preview_only=True,
              display_layer="仕上げ",tool="brush",keep_ink=True,repair_bounds=repair)
    defects = [d.note for d in review.defects]
    defects += [f"工程の確かめ（{name}）: {problem}" for name,check in checked_stages for problem in check["problems"]]
    unknown = list(review.unknown)
    if one_color(out):
        # 描く模型が何も描かなかった絵かもしれない。最後まで描くが、できあがりとして黙って渡さない
        defects.append("生成した絵が 1 色だけです。描く物が出ていないときは、もう一度描いてください")
    if lineless:
        unknown.append("線にする所の無い絵なので、線画と清書は描いていません")
    if not defects and not unknown:
        unknown = ["仕上がりの目視確認は未実施"]
    notes = defects + unknown
    if trace_marks:
        # Geometry from image measurements may use NumPy scalar coordinates.
        # Convert numeric scalars, not strings, so replay can read the vectors.
        import numpy as np
        def scalar(value):
            if isinstance(value,np.generic):
                return value.item()
            raise TypeError(f"Invalid trace value: {type(value).__name__}")
        (keep/"plus-trace-strokes.json").write_text(
            json.dumps(trace_marks,ensure_ascii=False,default=scalar),encoding="utf-8")
    stage("仕上がりの確認",out,left=defects,unknown=unknown,background_review_s=round(review_seconds,3))
    return {"image":out,"phases":rows,"left":notes,"complete":False,
            "review":{"defects":defects,"unknown":unknown}}
