"""A short, area-by-area color reveal for an already edited Plus image."""
from PIL import Image
import numpy as np


class ColorReplay:
    def __init__(self,before,after):
        from atelier.app.window.image_convert import qimage_from_pil
        self.before=before.convert("RGB")
        self.after=after.convert("RGB")
        self.paper=qimage_from_pil(self.before)
        # Identify broad colors on a small sample; all actual displayed
        # pixels still come from the accepted, full-size color image.
        sampled=self.after.resize((128,192),Image.Resampling.BOX)
        pal=sampled.quantize(colors=7,dither=Image.Dither.NONE)
        groups=np.array(pal)
        counts=np.bincount(groups.ravel(),minlength=7)
        ordering=np.argsort(-counts,kind="stable")
        part=np.zeros_like(groups,dtype=np.uint8)
        for i,k in enumerate(ordering):
            ys,xs=np.where(groups==k)
            if not len(ys):
                continue
            rank=np.argsort(ys+xs/400,kind="stable")
            step=np.minimum(4,np.arange(len(rank))*5//len(rank))
            part[ys[rank],xs[rank]]=i*5+step+1
        self.reveal=Image.fromarray(part).resize(self.after.size,Image.Resampling.NEAREST)
        self.thresholds=list(np.unique(part))
        self.frame_no=0

    def frame(self):
        from atelier.app.window.image_convert import qimage_from_pil
        # Hold each region briefly so the transition reads on a normal display.
        point=self.frame_no//3
        if point>=len(self.thresholds):
            raise StopIteration
        k=self.thresholds[point]
        self.frame_no+=1
        area=self.reveal.point(lambda v:255 if v<=k else 0)
        out=Image.composite(self.after,self.before,area)
        # The position shown is the actual patch being uncovered, not an
        # invented moving pen when no pixels are changing.
        selected=self.reveal.point(lambda v:255 if v==k else 0)
        bbox=selected.getbbox()
        tip=None if bbox is None else ((bbox[0]+bbox[2])/2,(bbox[1]+bbox[3])/2,12)
        return qimage_from_pil(out),tip


class InkTraceReplay:
    """Follow real measured ink paths without replacing the converted lines."""
    def __init__(self,before,after,strokes,source_size,frames=45):
        from atelier.app.window.image_convert import qimage_from_pil
        from scipy.ndimage import distance_transform_edt
        self.before=before.convert("RGB")
        self.after=after.convert("RGB")
        self.paper=qimage_from_pil(self.before)
        w,h=self.after.size
        scale=min(1.,520/max(w,h))
        ws,hs=max(2,round(w*scale)),max(2,round(h*scale))
        source_w,source_h=source_size
        n=len(strokes)
        starts=np.zeros((hs,ws),dtype=np.int32)
        # Seed each path in drawing order. Between seeds, the original ink
        # reveals beside the closest sampled path, not over the whole frame.
        timing=[]
        for op in strokes:
            for x,y,p in op["points"]:
                px,py=min(ws-1,max(0,round(x*ws/source_w))),min(hs-1,max(0,round(y*hs/source_h)))
                if starts[py,px]==0:
                    timing.append((px,py))
                    starts[py,px]=len(timing)
        if timing:
            where=distance_transform_edt(starts==0,return_distances=False,return_indices=True)
            order=starts[tuple(where)]
        else:
            order=np.arange(ws*hs,dtype=np.int32).reshape(hs,ws)+1
        self.order=np.uint8(np.clip(order*(frames-1)//max(1,order.max())+1,1,frames))
        self.order=Image.fromarray(self.order).resize((w,h),Image.Resampling.NEAREST)
        self.timing=timing
        self.frames=frames
        self.index=0
        self.scale=w/ws,h/hs

    def frame(self):
        from atelier.app.window.image_convert import qimage_from_pil
        if self.index>=self.frames:
            raise StopIteration
        self.index+=1
        target=self.order.point(lambda v:255 if v<=self.index else 0)
        out=Image.composite(self.after,self.before,target)
        tip=None
        if self.timing:
            x,y=self.timing[min(len(self.timing)-1,len(self.timing)*self.index//self.frames)]
            tip=(x*self.scale[0],y*self.scale[1],2)
        return qimage_from_pil(out),tip
