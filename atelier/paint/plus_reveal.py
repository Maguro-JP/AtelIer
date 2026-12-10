"""Brush-path presentation of the accepted Plus raster (not new painting)."""
import math

from PIL import Image, ImageChops, ImageDraw, ImageFilter


class _PathReplay:
    def __init__(self, before, after):
        from atelier.app.window.image_convert import qimage_from_pil
        self.before = before.convert("RGB")
        self.after = after.convert("RGB")
        self.paper = qimage_from_pil(self.before)
        difference = ImageChops.difference(self.before, self.after)
        r, g, b = difference.split()
        self.remaining = ImageChops.lighter(ImageChops.lighter(r, g), b)
        self.current = self.before.copy()
        self.steps = iter(())

    def _dab(self, start, end, radius):
        """Copy accepted pixels only inside the swept, round brush footprint."""
        x, y = end
        left = max(0, int(min(start[0], x) - radius))
        top = max(0, int(min(start[1], y) - radius))
        right = min(self.after.width, math.ceil(max(start[0], x) + radius + 1))
        bottom = min(self.after.height, math.ceil(max(start[1], y) + radius + 1))
        box = left, top, right, bottom
        if right <= left or bottom <= top or not self.remaining.crop(box).getbbox():
            return False
        mask = Image.new("L", (right-left, bottom-top))
        draw = ImageDraw.Draw(mask)
        a = start[0]-left, start[1]-top
        b = x-left, y-top
        draw.line((a, b), fill=255, width=2*radius+1)
        for px, py in (a,b):
            draw.ellipse((px-radius,py-radius,px+radius,py+radius), fill=255)
        if not ImageChops.multiply(mask, self.remaining.crop(box)).getbbox():
            return False
        self.current.paste(self.after.crop(box), (left, top), mask)
        self.remaining.paste(0, box, mask)
        return True

    def _remaining_lines(self, radius):
        """Recover missed curves from the changed ink, not from scan rows."""
        import numpy as np
        from scipy import ndimage as ndi
        from skimage.morphology import skeletonize
        from atelier.ai.figure_ink import _chains

        mask=np.asarray(self.remaining)>0
        if not mask.any():
            return
        spine=skeletonize(np.ascontiguousarray(mask))
        for chain in _chains(spine):
            last=None
            for i,(y,x) in enumerate(chain):
                if i % max(2,radius) and i!=len(chain)-1:
                    continue
                point=(int(x),int(y))
                if self._dab(last or point,point,radius):
                    yield *point,radius
                last=point
        # Wide dabs/edges can leave isolated remnants. Visit the remnants as
        # components, never sweep through unrelated parts of the picture.
        residual=np.asarray(self.remaining)>0
        lab,_=ndi.label(residual,np.ones((3,3),bool))
        for k,box in enumerate(ndi.find_objects(lab),1):
            if box is None:
                continue
            sy,sx=box
            yy,xx=np.nonzero(lab[box]==k)
            for y,x in zip(yy+sy.start,xx+sx.start):
                point=(int(x),int(y))
                if self._dab(point,point,radius):
                    yield *point,radius

    def frame(self):
        from atelier.app.window.image_convert import qimage_from_pil
        tip = next(self.steps)
        return qimage_from_pil(self.current), tip


class ColorReplay(_PathReplay):
    """Follow adjacent patches of the same pigment, not parallel image rows."""

    def __init__(self, before, after, *, repaired=False):
        super().__init__(before,after)
        self.radius=max(2,round(min(self.after.size)/15))
        # Two adjacent brush dabs per UI tick; the replay API still applies
        # only one local footprint on each frame.
        self.visual_rate=2
        self.steps=self._local_repair() if repaired else self._paint_regions()

    def _local_repair(self):
        import numpy as np
        from scipy import ndimage as ndi
        from skimage.measure import find_contours

        support=np.asarray(self.remaining)>0
        ids,_=ndi.label(support,np.ones((3,3),bool))
        for k,box in enumerate(ndi.find_objects(ids),1):
            if box is None:
                continue
            yy,xx=box
            measured=ids[box]==k
            r=max(2,min(self.radius//2,round(min(measured.shape)/4)))
            for edge in find_contours(np.pad(measured,1),.5):
                prev=None
                for y,x in edge[::max(2,r//2)]:
                    point=(round(x+xx.start-1),round(y+yy.start-1))
                    if self._dab(prev or point,point,r):
                        yield *point,r
                    prev=point
        # Cover only remaining holes inside the already corrected patches.
        yield from self._paint_regions()

    def _paint_regions(self):
        import numpy as np
        from scipy import ndimage as ndi
        from collections import deque

        w,h=self.after.size
        r=self.radius
        pitch=max(1,round(r*1.25))
        xs=sorted({*range(0,w,pitch),w-1})
        ys=sorted({*range(0,h,pitch),h-1})
        guide=np.asarray(self.after.filter(ImageFilter.BoxBlur(max(1,r//3))))
        colors=guide[np.ix_(ys,xs)]//42
        ids=(colors[...,0].astype(int)*49+colors[...,1].astype(int)*7+colors[...,2])
        regions=[]
        for color in np.unique(ids):
            lab,n=ndi.label(ids==color,np.ones((3,3),bool))
            for k in range(1,n+1):
                points={tuple(x) for x in np.argwhere(lab==k)}
                if not points:
                    continue
                mean=np.mean(tuple(points),axis=0)
                center=min(points,key=lambda p: ((p[0]-mean[0])**2+(p[1]-mean[1])**2,p))
                y,x=center
                sat=int(guide[ys[y],xs[x]].max())-int(guide[ys[y],xs[x]].min())
                regions.append((sat,len(points),center,points))
        # Paint the material patches first; leave the neutral field until
        # there is a visible drawing to work around.
        for _sat,_n,center,points in sorted(regions,key=lambda a:(-(a[0]*a[1]**.45),-a[1],a[2])):
            front=deque([center])
            points.remove(center)
            while front:
                y,x=front.popleft()
                point=xs[x],ys[y]
                if self._dab(point,point,r):
                    yield *point,r
                for dy,dx in ((0,-1),(-1,0),(0,1),(1,0),(-1,-1),(-1,1),(1,1),(1,-1)):
                    other=y+dy,x+dx
                    if other in points:
                        points.remove(other)
                        front.append(other)


class InkTraceReplay(_PathReplay):
    """Follow trace paths before covering any remaining accepted marks locally."""

    def __init__(self, before, after, strokes, source_size, frames=45):
        super().__init__(before, after)
        self.frames = frames
        total = sum(math.dist(a[:2],b[:2]) for op in strokes
                    for a,b in zip(op["points"],op["points"][1:]))
        scale=max(after.width/source_size[0],after.height/source_size[1])
        # Keep a complex source responsive without dropping the later
        # contours. UI ticks can advance consecutive brush footprints.
        self.visual_rate=min(12,max(1,math.ceil((total*scale/14+len(strokes))/160)))
        self.steps = self._trace(strokes, source_size, frames)

    def _trace(self, strokes, source_size, frames):
        w, h = self.after.size
        sw, sh = source_size
        paths = [[(round(x*w/sw), round(y*h/sh)) for x, y, _ in op["points"]]
                 for op in strokes if op["points"]]
        distance = sum(math.dist(a, b) for path in paths for a, b in zip(path, path[1:]))
        step = max(2, min(14, distance / max(1, frames - len(paths))))
        radius = max(3, round(max(w,h)/260))
        count=0
        # Even late paths are traced. The duration changes with the path;
        # there is no scene-wide print pass when the budget is reached.
        for path in paths:
            start=path[0]
            travel=0.
            changed=self._dab(start,start,radius)
            for a,b in zip(path,path[1:]):
                n=max(1,math.ceil(math.dist(a,b)/step))
                for i in range(1,n+1):
                    end=tuple(round(p+(q-p)*i/n) for p,q in zip(a,b))
                    changed=self._dab(start,end,radius) or changed
                    travel+=math.dist(start,end)
                    start=end
                    if travel>=step and changed:
                        count+=1
                        yield *end,radius
                        travel,changed=0.,False
            if changed:
                count+=1
                yield *start,radius
        for point in self._remaining_lines(radius):
            count+=1
            yield point
        for _ in range(max(0,frames-count)):
            yield None
