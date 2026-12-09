"""Conservative source-derived tone rejection for two verified Plus still-life setups."""


def _main_mask(core, min_count):
    import numpy as np
    from scipy.ndimage import binary_closing,binary_fill_holes,label
    labs,n=label(binary_closing(core,iterations=2))
    sizes=np.bincount(labs.ravel(),minlength=n+1)
    which=np.flatnonzero(sizes[1:]>=min_count)+1
    if len(which)!=1:
        return None
    return binary_fill_holes(labs==which[0])


def separate_cast_lines(source, ink, scene):
    """Return unchanged ink unless the two expected chromatic objects are separable."""
    import numpy as np
    from PIL import Image,ImageDraw
    from scipy.ndimage import binary_dilation, distance_transform_edt, gaussian_filter
    if scene not in ("mug","teapot") or source.size!=ink.size or min(source.size)<160:
        return ink,None
    ww,hh=source.size
    scale=min(1,768/max(ww,hh))
    w,h=max(3,round(ww*scale)),max(3,round(hh*scale))
    a=np.asarray(source.convert("RGB").resize((w,h),Image.Resampling.BOX),dtype=np.int16)
    r,g,b=np.moveaxis(a,-1,0)
    if scene=="mug":
        vessel=(g-r>26)&(b-r>20)&(g>45)
        fruit=(r-g>45)&(r-b>38)&(r>100)
    else:
        vessel=(b-r>31)&(b-g>17)&(b>54)
        fruit=(g-b>35)&(g-r>10)&(g>65)
    masks=[_main_mask(sel,round(rate*w*h)) for sel,rate in ((vessel,.009),(fruit,.004))]
    if any(m is None for m in masks):
        return ink,None

    # Keep the whole colored shape and interior. The outer buffer protects
    # pen antialias, narrow ceramic parts, stem and contact edges.
    radii=[max(6,round(.021*w)),max(8,round(.024*w))]
    protected=np.zeros((h,w),bool)
    near=np.zeros((h,w),bool)
    for m,rad in zip(masks,radii):
        yy,xx=np.where(m)
        if not (w*.01<xx.min()<xx.max()<w*.99 and h*.05<yy.min()<yy.max()<h*.94):
            return ink,None
        if m.mean()>.33:
            return ink,None
        dist=distance_transform_edt(~m)
        protected |= dist<=rad
        # Only inspect ghosts near validated objects in the middle band.
        # Leave the foreground table and the actual contact shadows alone.
        y=np.arange(h)[:,None]
        near |= (dist<=max(18,.135*w)) & (y<yy.max()-round(.035*h))

    if np.any(masks[0]&masks[1]):
        return ink,None

    # Preserve an independently visible straight table boundary. Confirm it
    # with many neutral columns not belonging to either object.
    light=gaussian_filter(a.astype(np.float32)@[.21,.72,.07],1.5)
    dy=np.abs(np.gradient(light,axis=0))
    table=(dy>1.9)&(~binary_dilation(protected,iterations=4))
    support=np.convolve(table.sum(axis=1),np.ones(5),mode="same")
    rows=np.flatnonzero(support>.55*w)
    for y in rows:
        if np.count_nonzero(table[max(0,y-3):y+4].any(axis=0))>.43*w:
            protected[max(0,y-5):y+6]=True

    sides=[]
    for x0,x1 in ((.07,.18),(.84,.94)):
        slab=dy[:,round(x0*w):round(x1*w)]
        values=np.median(slab,axis=1)
        k=round(.35*h)
        y=k+int(values[k:round(.76*h)].argmax())
        if values[y]>=2.4:
            sides.append(y)
    guard=max(8,round(.022*h))
    if len(sides)==2 and abs(sides[0]-sides[1])<.037*h:
        protected[min(sides)-guard:max(sides)+guard+1]=True
    neutral=(r>=g-7)&(g>=b-7)&(r-b<103)

    # Real tabletops may recede diagonally. Keep long, shallow boundaries
    # in the source ink if they extend past the local ghost search zone.
    from skimage.transform import probabilistic_hough_line
    old_gray=np.asarray(ink.convert("L").resize((w,h),Image.Resampling.BOX))
    from skimage.morphology import skeletonize
    seeds=skeletonize((old_gray<241)&neutral&~protected)
    # A fixed seed makes the canvas and recorded retrace agree.
    import inspect
    param={"rng":0} if "rng" in inspect.signature(probabilistic_hough_line).parameters else {"seed":0}
    edges=probabilistic_hough_line(seeds,threshold=11,line_length=max(45,round(.12*w)),
                                  line_gap=max(8,round(.02*w)),**param)
    plane=Image.new("1",(w,h))
    draw=ImageDraw.Draw(plane)
    for (x,y),(u,v) in edges:
        if abs(y-v)>.43*abs(x-u) or abs(x-u)<.105*w:
            continue
        if min(y,v)<.36*h or max(y,v)>.81*h:
            continue
        xx=np.linspace(x,u,41).round().astype(int)
        yy=np.linspace(y,v,41).round().astype(int)
        if not (neutral[yy,xx].mean()>.90 and (~near[yy,xx]).mean()>.16):
            continue
        draw.line((x,y,u,v),fill=1,width=max(7,round(.02*w)))
    protected |= np.asarray(plane)
    erase=(near&neutral&~protected)
    proof=np.asarray(Image.fromarray(erase).resize((ww,hh),Image.Resampling.NEAREST),dtype=bool)
    old=np.asarray(ink.convert("RGB"))
    # This filter only adjusts the line preview and paths. Output color
    # remains the inspected source, and any darker non-neutral line is kept.
    gray=np.asarray(ink.convert("L"))
    if np.count_nonzero(proof&(gray<239))<24:
        return ink,None
    new=old.copy()
    new[proof]=np.maximum(new[proof],254)
    return Image.fromarray(new),proof
