"""First-line proof: read the visible figure before deciding which paths to ink."""
import math
import numpy as np
from PIL import Image
from scipy import ndimage
from skimage.measure import find_contours
from atelier.ai import figure_ink, phase_tools as pt, stroke_shapes as sh
from atelier.paint import stroke_render


def paths(reference, *, figure=True):
    w,h=reference.size
    u=min(w,h)
    if not figure:
        return figure_ink.paths(reference,reference)
    labels=pt.parts(reference)
    if labels is None or np.count_nonzero(labels)<w*h*.01:
        return figure_ink.paths(reference,reference,ink_only=True)
    person=np.asarray(labels)>0
    labels_count,_=ndimage.label(person)
    counts=np.bincount(labels_count.ravel())
    counts[0]=0
    person=np.isin(labels_count,np.flatnonzero(counts>=max(40,w*h*.002)))
    silhouette=ndimage.gaussian_filter(person.astype(float),max(1.0,u*.004))
    outline=[]
    for yx in find_contours(silhouette,.5):
        if len(yx)<u*.17:continue
        p=[(float(x),float(y)) for y,x in yx]
        cl=math.dist(p[0],p[-1])<2
        simplified=sh.rdp(p,max(1.0,u*.004))
        if len(simplified)<3:continue
        fitted=sh.chaikin(simplified[:-1] if cl else simplified,closed=cl,times=2)
        outline.append(fitted+[fitted[0]] if cl else fitted)
    if not outline:return [],0
    # Draw a separate observation scaffold to find supported fine marks.
    # No pixels from the reference are applied to the final ink layer.
    native,_=figure_ink.paths(reference,reference,ink_only=True)
    depth=ndimage.distance_transform_edt(person)
    detail=[]
    for path in native:
        p=np.rint(sh.densify(path,2.0)).astype(int)
        p[:,0]=p[:,0].clip(0,w-1);p[:,1]=p[:,1].clip(0,h-1)
        yy,xx=p[:,1],p[:,0]
        local=labels[yy,xx]
        expression=(local==11).mean()>.8
        width=max(2.0,u*.005) if expression else max(3,u*.008)
        if len(p)<4 or (depth[yy,xx]>=width).mean()<.77:continue
        length=sum(math.dist(a,b) for a,b in zip(path,path[1:]))
        if length>max(6,u*(.012 if expression else .028)):
            detail.append((expression,length,path))
    detail.sort(reverse=True,key=lambda q:(q[0],q[1]))
    return outline+[p for _,_,p in detail[:140]],len(outline)
