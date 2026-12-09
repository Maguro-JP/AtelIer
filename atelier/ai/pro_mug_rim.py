"""Fit a mug's visible opening from the silhouette and both observed edge arcs."""


def opening(rgb, vessel):
    import numpy as np
    from scipy.ndimage import gaussian_filter
    from scipy.optimize import least_squares
    h,w=vessel.shape
    yy,xx=np.where(vessel)
    top=int(yy.min())
    depth=int(yy.max()-top)
    mid=top+round(.14*depth)
    section=np.flatnonzero(vessel[mid])
    if len(section)<.085*w or np.any(np.diff(section)>4):
        return None
    l,r=float(section.min()),float(section.max())
    cx,rx=(l+r)/2,(r-l)/2
    samples=np.linspace(-.77,.77,33)
    x=np.rint(cx+rx*samples).astype(int)
    # The back arc comes from the image-ground/ceramic transition.
    upper=np.argmax(vessel[:,x],axis=0).astype(float)
    if np.max(upper)-np.min(upper)<2.5 or np.median(upper)-top>depth*.11:
        return None
    light=gaussian_filter(rgb.astype(float)@[.17,.75,.08],1.05)
    grad=gaussian_filter(np.gradient(light,axis=0),(.5,.4))
    low=int(top+.095*depth); high=int(top+.28*depth)
    if high<=low or high>=h:
        return None
    lower=low+np.argmax(grad[low:high,x],axis=0)
    weights=grad[lower,x]
    good=weights>2.1
    if good.mean()<.64 or min(good[:11].sum(),good[-11:].sum())<5:
        return None
    factor=np.sqrt(1-samples**2)
    def residual(p):
        cy,ry,slope=p
        base=cy+slope*samples
        return np.r_[base-ry*factor-upper, (base+ry*factor-lower)[good]*1.25]
    guess=(top+.105*depth,.096*depth,0)
    fit=least_squares(residual,guess,bounds=(
        (top+.038*depth,.025*depth,-.06*depth),
        (top+.20*depth,.15*depth,.06*depth)),loss="soft_l1",f_scale=2.1)
    cy,ry,slope=map(float,fit.x)
    error=abs(residual(fit.x))
    if np.median(error)>2.8 or np.percentile(error,83)>5.2:
        return None
    # Separate teal porcelain from a different surface within the opening
    # (e.g., a neutral reflected patch or a visible pool in the cup).
    erx=rx*.91; ery=ry*.83
    cols,rows=np.meshgrid(np.arange(w),np.arange(h))
    rel=(cols-cx)/erx
    inside=(abs(rel)<.75)&((rel**2+((rows-cy-slope*rel)/ery)**2)<.65)
    if inside.sum()<20:
        return None
    red,green,blue=np.moveaxis(rgb,2,0)
    teal=(green-red>24)&(blue-red>17)
    if teal[inside].mean()<.95:
        return None
    def points(angles,dx,dy):
        return tuple((round((cx+dx*float(np.cos(t)))/(w-1),6),
                      round((cy+dy*np.sin(t)+slope*float(np.cos(t)))/(h-1),6)) for t in angles)
    cavity=points(np.linspace(0,2*np.pi,101),erx,ery)
    # Contiguous front arc only, left to right; sorting an entire closed
    # curve by x would interleave points from the front and back.
    front=points(np.linspace(np.pi*.89,np.pi*.11,60),erx,ery)
    return cavity,front
