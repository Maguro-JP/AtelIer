"""Trace fruit edges from the generated guide, not the threshold contour."""
import numpy as np
from scipy.ndimage import gaussian_filter, gaussian_filter1d, map_coordinates


def _normal_samples(path, rgb, scene, *, sigma, search):
    h, w = rgb.shape[:2]
    xy = np.asarray(path, dtype=float) * (w-1,h-1)
    if np.linalg.norm(xy[0]-xy[-1]) > 2:
        return None
    if scene=="mug":
        # Use rays from the fruit interior: a kink in a coarse shadow
        # boundary must not steer search directions along that shadow.
        center=(xy.min(axis=0)+xy.max(axis=0))*.5
        radial=xy[:-1]-center
        az=np.arctan2(radial[:,1],radial[:,0])
        theta=np.linspace(-np.pi,np.pi,256,endpoint=False)
        r0=np.interp(theta,az,np.linalg.norm(radial,axis=1),period=2*np.pi)
        r0=gaussian_filter1d(r0,2.4,mode="wrap")
        n=np.column_stack((np.cos(theta),np.sin(theta)))
        points=center+n*r0[:,None]
        search=19. if sigma>1 else 17.
    else:
        lengths = np.r_[0.,np.cumsum(np.linalg.norm(np.diff(xy,axis=0),axis=1))]
        if lengths[-1] < 55:
            return None
        count = max(40,round(lengths[-1]/1.25))
        along = np.linspace(0,lengths[-1],count,endpoint=False)
        points = np.column_stack([np.interp(along,lengths,xy[:,i]) for i in range(2)])
        points = gaussian_filter1d(points,1.6,axis=0,mode="wrap")
        t = np.roll(points,-2,axis=0)-np.roll(points,2,axis=0)
        n = np.column_stack((t[:,1],-t[:,0]))
        n /= np.maximum(np.linalg.norm(n,axis=1)[:,None],1e-5)
        if np.median(np.sum(n*(points-points.mean(axis=0)),axis=1)) < 0:
            n = -n
    offsets = np.arange(-search,search+.25,.5)
    grid=points[:,None,:]+n[:,None,:]*offsets[None,:,None]
    r,g,b=np.moveaxis(rgb.astype(float),2,0)
    signal=r-(g+b)*.5 if scene=="mug" else g-b
    sampled=map_coordinates(gaussian_filter(signal,sigma),[grid[:,:,1],grid[:,:,0]],order=1,mode="nearest")
    luma=.21*r+.72*g+.07*b
    lum=map_coordinates(gaussian_filter(luma,sigma),[grid[:,:,1],grid[:,:,0]],order=1,mode="nearest")
    edge_luma=np.gradient(lum,.5,axis=1)
    score=-np.gradient(sampled,.5,axis=1)
    if scene=="mug":
        # Red skin is darker than this pale tabletop. Include that
        # transition where red alone disappears into reflected color.
        score=score+.95*edge_luma
    return points,n,offsets,score


def edge_points(path,rgb,scene,*, refine):
    """Measure signed transitions in pixels near a coarse closed outline."""
    data=_normal_samples(path,rgb,scene,sigma=1.55 if refine else 1.,
                         search=11. if refine else 10.)
    if data is None:
        return None
    points,n,offsets,score=data
    indices=np.argmax(score-(.006 if scene=="mug" else .028)*offsets[None,:]**2,axis=1)
    confidence=score[np.arange(len(points)),indices]
    ok=(confidence>1.1)&(indices>0)&(indices<len(offsets)-1)
    if ok.mean()<.66:
        return None
    shifts=offsets[indices]
    if not refine:
        return points[ok]+n[ok]*shifts[ok,None]
    idx=np.arange(len(points))
    shifts=np.interp(idx,idx[ok],shifts[ok],period=len(points))
    shifted=points+n*gaussian_filter1d(shifts,2.5,mode="wrap")[:,None]
    # Keep the slight lobes at the crown but suppress narrow dents that
    # are not supported by a sustained visual transition.
    wide=gaussian_filter1d(shifted,5.2,axis=0,mode="wrap")
    crown=(shifted[:,1] < np.min(shifted[:,1])+.20*np.ptp(shifted[:,1]))
    shifted=np.where(crown[:,None],gaussian_filter1d(shifted,2.0,axis=0,mode="wrap"),wide)
    h,w=rgb.shape[:2]
    shifted=shifted[::2]/(w-1,h-1)
    if np.any(shifted<0) or np.any(shifted>1):
        return None
    return tuple((round(float(x),6),round(float(y),6)) for x,y in np.vstack((shifted,shifted[:1])))
