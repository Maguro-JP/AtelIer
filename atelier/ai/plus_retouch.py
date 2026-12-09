"""Repair a verified dark blemish in a small, flat, generated background."""
from PIL import Image


def _crop(image, box):
    import numpy as np
    if image.mode!="RGB" or box is None or len(box)!=4:
        return None
    x,y,r,b=box
    w,h=image.size
    if not (3<=x<r<=w-3 and 3<=y<b<=h and r-x>=8 and b-y>=6
            and (r-x)*(b-y)<=.012*w*h):
        return None
    return np.asarray(image.crop(box),dtype=np.float32)


def _signal(rgb):
    from scipy.ndimage import grey_closing
    light=rgb@ [0.2126,0.7152,0.0722]
    return grey_closing(light,size=(7,7),mode="reflect")-light


def dark_mark_pixels(image,box):
    tile=_crop(image,box)
    return 0 if tile is None else int((_signal(tile)>9).sum())


def repair_dark_mark(image,box):
    """Never discover or edit text automatically. This requires a reviewed box."""
    import numpy as np
    from scipy.ndimage import binary_dilation
    tile=_crop(image,box)
    if tile is None:
        return image,None
    # Confine deterministic fill to low-contrast background crops; a box
    # crossing an object outline is not a supported local repair.
    x,y,r,b=box
    light=tile@ [0.2126,0.7152,0.0722]
    marked=_signal(tile)>9
    count=int(marked.sum())
    if not 4<=count<=.20*marked.size:
        return image,None
    mask=binary_dilation(marked,iterations=3)
    if mask[0].any() or mask[:,0].any() or mask[:,-1].any() or (b<image.height and mask[-1].any()) or mask.mean()>.48:
        return image,None
    if np.percentile(light[~mask],95)-np.percentile(light[~mask],5)>32:
        return image,None
    if np.percentile(np.max(np.abs(np.diff(tile,axis=1)),axis=2),99)>45:
        return image,None
    # Harmonic interpolation from nearby unmodified pixels. At the
    # bottom of the canvas use an edge extension rather than wrapping.
    fixed=_fill(tile,mask)
    remaining=int((_signal(fixed)>9).sum())
    if remaining>.15*count:
        return image,None
    out=image.copy()
    out.paste(Image.fromarray(fixed),(x,y))
    return out,{"box":box,"mask_pixels":int(mask.sum()),"marked_before":count,
                "marked_after":remaining}


def _fill(tile,mask):
    import numpy as np
    value=tile.copy()
    value[mask]=np.median(tile[~mask],axis=0)
    for _ in range(240):
        p=np.pad(value,((1,1),(1,1),(0,0)),mode="edge")
        value[mask]=((p[:-2,1:-1]+p[2:,1:-1]+p[1:-1,:-2]+p[1:-1,2:])*.25)[mask]
    return np.rint(value).astype(np.uint8)


def wants_matte_fruit(prompt,fruit):
    """Only honor an unambiguous matte instruction for the reviewed fruit."""
    import re
    jp={"apple":"(?:リンゴ|りんご|林檎)","pear":"(?:洋梨|洋ナシ)"}.get(fruit)
    if jp is None:
        return False
    en=lambda name: re.search(rf"\b(?:{name})\s+(?:(?:red|green|yellow)\s+)?{fruit}\b",prompt,re.I)
    ja=lambda name: re.search(rf"(?:{name})(?:赤い|緑の|黄色い)?\s*{jp}",prompt)
    return bool((en("matte") or ja("つや消しの?|艶消しの?|マットな")) and not
                (en("glossy|shiny|not matte") or ja("つやのある|艶のある|光沢のある")))


def _spark(tile):
    import numpy as np
    from scipy.ndimage import grey_opening
    # Compact achromatic reflection raises the weaker color channels;
    # diffuse shading is much broader and should remain in the image.
    dim=np.min(tile,axis=2)
    return dim-grey_opening(dim,size=(17,17),mode="reflect")


def matte_peak(image,box):
    import numpy as np
    tile=_crop(image,box)
    return 0. if tile is None else float(np.percentile(_spark(tile),99))


def soften_fruit_glint(image,box,prompt,*,fruit):
    """Local, verified glint correction; preserve the diffuse form and boundaries."""
    import numpy as np
    from scipy.ndimage import binary_dilation,binary_fill_holes,gaussian_filter,label
    if not wants_matte_fruit(prompt,fruit):
        return image,None
    tile=_crop(image,box)
    if tile is None or min(tile.shape[:2])<24:
        return image,None
    score=_spark(tile)
    peak=float(np.percentile(score,99))
    if peak<10:
        return image,None
    high=(score>max(6,.48*peak))
    labels,count=label(high)
    # One compact reflection only. Do not rewrite multiple marks or a rim.
    components=np.bincount(labels.ravel(),minlength=count+1)[1:]
    if not len(components) or components.max()<6 or components.max()<.76*high.sum():
        return image,None
    mask=binary_dilation(binary_fill_holes(labels==(components.argmax()+1)),iterations=3)
    if mask.mean()>.28 or mask[0].any() or mask[-1].any() or mask[:,0].any() or mask[:,-1].any():
        return image,None
    # Surrounding pixels must agree on the fruit's chromatic family. A
    # silhouette, stem, fabric or sky crossing the repair has no safe fill.
    samples=tile[~mask]
    red=(samples[:,0]-samples[:,1]>24)&(samples[:,0]-samples[:,2]>22)
    green=(samples[:,1]-samples[:,2]>25)&(samples[:,1]-samples[:,0]>8)
    if max(red.mean(),green.mean())<.95:
        return image,None
    fill=_fill(tile,mask)
    weight=(.92*gaussian_filter(mask.astype(np.float32),.9)*mask)[...,None]
    candidate=np.rint(tile+(fill.astype(np.float32)-tile)*weight).astype(np.uint8)
    remaining=float(np.percentile(_spark(candidate.astype(np.float32)),99))
    if remaining>.53*peak:
        return image,None
    out=image.copy()
    out.paste(Image.fromarray(candidate),box[:2])
    return out,{"box":box,"glint_before":round(peak,2),"glint_after":round(remaining,2),
                "mask_pixels":int(mask.sum())}
