"""Chroma-separated Pro still life, for an explicit mug-and-apple brief."""
import re


def supports(prompt):
    # Narrow routing: do not apply the red/teal material assumptions to
    # unrelated scenes or plural objects.
    table=r"(?:a )?(?:pale )?(?:wooden|wood) table"
    subjects=r"(?:still life of )?(?:one|1) glossy (?:teal|turquoise) ceramic mug and (?:one|1) matte red apple"
    scene=rf"{subjects}(?: on {table})?"
    context=rf"still life|gouache painting|{table}|off-white background|soft afternoon window light(?: from (?:the )?(?:left|right))?"
    clauses=[c.strip() for c in prompt.casefold().split(",")]
    return (sum(bool(re.fullmatch(scene,c)) for c in clauses)==1
            and any(re.search(rf"(?:^| on ){table}$",c) for c in clauses)
            and all(re.fullmatch(rf"(?:{scene}|{context})",c) for c in clauses))


def composition(image, prompt):
    """Return editable paths; neither the source raster nor the cast shadows
    are part of the composition, graphite strokes, or pen strokes."""
    if not supports(prompt):
        return None
    import numpy as np
    from scipy.ndimage import binary_closing,binary_fill_holes,gaussian_filter,label
    from skimage.measure import find_contours
    from skimage.measure import approximate_polygon
    kind="mug"
    if image is None or min(image.size)<192:
        return None
    from PIL import Image
    ratio=min(1,768/max(image.size))
    w,h=(round(k*ratio) for k in image.size)
    rgb=np.asarray(image.convert("RGB").resize((w,h),Image.Resampling.BOX),dtype=np.int16)
    r,g,b=np.moveaxis(rgb,2,0)
    vessel=(g-r>24)&(b-r>18)&(g>37)
    fruit=(r-g>39)&(r-b>33)&(r>91)
    def singles(raw, min_size):
        ids,n=label(binary_closing(raw,iterations=2))
        sizes=np.bincount(ids.ravel(),minlength=n+1)
        keep=np.flatnonzero(sizes[1:]>min_size*w*h)+1
        if len(keep)!=1:
            return None
        return ids==keep[0]
    v=singles(vessel,.009); f=singles(fruit,.005)
    if v is None or f is None or np.any(v&f):
        return None
    ys,xs=np.where(v); yf,xf=np.where(f)
    if not (min(xs.min(),xf.min())>=3 and max(xs.max(),xf.max())<w-3
            and min(ys.min(),yf.min())>=3 and max(ys.max(),yf.max())<h-3):
        return None  # crop / unknown count is not an acceptable guide
    def polygon(mask, *, smooth=1.35, simplify=1.25):
        cs=find_contours(gaussian_filter(mask.astype(float),smooth),.50)
        if not cs:
            return ()
        seq=approximate_polygon(max(cs,key=len),tolerance=simplify)
        if len(seq)>5 and np.linalg.norm(seq[0]-seq[-1])<3:
            seq=seq[:-1]
            for _ in range(2):
                nxt=np.roll(seq,-1,axis=0)
                seq=np.stack((.80*seq+.20*nxt,.20*seq+.80*nxt),axis=1).reshape(-1,2)
            seq=np.concatenate((seq,seq[:1]))
        return tuple((round(float(x/(w-1)),6),round(float(y/(h-1)),6)) for y,x in seq)
    outer=binary_fill_holes(v); filled_f=binary_fill_holes(f)
    opening=singles(outer&~v,.0011)
    if opening is None:
        return None  # don't invent a hole when this mug's handle isn't visible
    from atelier.ai.pro_mug_rim import opening as fit_rim
    fit=fit_rim(rgb,v)
    if fit is None:
        return None
    rim,_=fit
    ygrid,xgrid=np.indices((h,w))
    # Observe dark brown apple/pear stem around the upper inner third.
    cx=(xf.max()+xf.min())/2
    cap=(abs(xgrid-cx)<.23*(xf.max()-xf.min()))&(abs(ygrid-yf.min())<.15*(yf.max()-yf.min()))
    stems=cap&(r>g+14)&(g>b+8)&(r<145)&(g>32)&(g<102)
    ids,n=label(stems); nn=np.bincount(ids.ravel(),minlength=n+1)
    stem=()
    if len(nn)>1 and max(nn[1:])>=6:
        stm=ids==(int(np.argmax(nn[1:]))+1); sy,sx=np.where(stm)
        if sy.max()-sy.min()>=4:
            stem=tuple((round(float(sx[sy==q].mean()/(w-1)),6), round(float(q/(h-1)),6))
                       for q in sorted(set(sy)) if (sy==q).any())
    from atelier.ai.pro_fruit_outline import edge_points
    outline=polygon(filled_f)
    precise=edge_points(outline,rgb,kind,refine=True) if outline else None
    shapes=[polygon(outer),polygon(opening),precise or (),rim]
    if min(map(len,shapes))<5:
        return None
    # The two closed silhouette masses determine the layout. At the rough
    # stage omit the stem; the color-pencil and ink stages can use it.
    scale=(image.width-1,image.height-1)
    def pixels(path):
        return [(x*scale[0],y*scale[1]) for x,y in path]
    masks=[pixels(path) for path in shapes]
    masses=[(min(x for x,y in path),min(y for x,y in path),
             max(x for x,y in path),max(y for x,y in path)) for path in (masks[0],masks[2])]
    full=masks+([pixels(stem)] if len(stem)>1 else [])
    return masks,masses,0,full
