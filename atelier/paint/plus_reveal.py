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
        self.last_capsule = None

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
        self.last_capsule = (start, end, radius)
        return True

    def _remaining_lines(self, radius, *, group_connected=False):
        """Recover missed curves from the changed ink, not from scan rows."""
        import numpy as np
        from scipy import ndimage as ndi
        from skimage.morphology import skeletonize
        from atelier.ai.figure_ink import _chains

        mask=np.asarray(self.remaining)>0
        if not mask.any():
            return
        spine=skeletonize(np.ascontiguousarray(mask))
        cursor = None
        for chain in _chains(spine):
            last = None
            pending = None
            travel = 0.
            dabs = 0
            for i,(y,x) in enumerate(chain):
                if i % max(2,radius) and i!=len(chain)-1:
                    continue
                point=(int(x),int(y))
                start = last or point
                if cursor is not None and math.dist(cursor, start) > radius * 2:
                    if pending is not None:
                        yield pending
                        pending, travel, dabs = None, 0., 0
                    yield None
                    cursor = None
                span = math.dist(cursor or start, start) + math.dist(start, point)
                # Group nearby accepted dabs within this skeleton chain only.
                # Flush before touching the next segment if it would overshoot.
                if pending is not None and travel + span > max(10, radius * 3):
                    yield pending
                    pending, travel, dabs = None, 0., 0
                if self._dab(start,point,radius):
                    cursor = point
                    if group_connected:
                        pending = (*point, radius)
                        travel += span
                        dabs += 1
                        if dabs == 3:
                            yield pending
                            pending, travel, dabs = None, 0., 0
                    else:
                        yield *point,radius
                last=point
            if pending is not None:
                yield pending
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
                if not self.remaining.getpixel(point):
                    continue
                if cursor is not None and math.dist(cursor, point) > radius * 2:
                    yield None
                    cursor = None
                if self._dab(point,point,radius):
                    yield *point,radius
                    cursor = point

    def frame(self):
        from atelier.app.window.image_convert import qimage_from_pil
        tip = next(self.steps)
        return qimage_from_pil(self.current), tip


class ColorReplay(_PathReplay):
    """Follow adjacent patches of the same pigment, not parallel image rows."""

    def __init__(self, before, after, *, repaired=False):
        super().__init__(before,after)
        self.radius=max(2,round(min(self.after.size)/15))
        # Each displayed frame advances only one continuous brush segment.
        self.visual_rate=1
        self.steps=self._local_repair() if repaired else self._lay_color_then_finish()
        self._last_color_tip = None

    def _lift(self):
        if self._last_color_tip is not None:
            self._last_color_tip = None
            yield None

    def _paint_dab(self, start, end, radius):
        # A skipped dab changes neither the canvas nor the onscreen tip.
        # Travel is measured from the tip the viewer actually saw, not
        # from the end of an invisible, already-painted branch.
        tip = self._last_color_tip
        if tip is not None and math.dist(tip, end) > 2 * self.radius:
            yield from self._lift()
        if self._dab(start, end, radius):
            self._last_color_tip = end
            yield *end, radius

    def _lay_color_then_finish(self):
        # Lay broad pigment before revealing any of the accepted texture.
        # Copying ready-made eyelashes, shadows and cloth highlights through
        # a round mask made the brush look like a hole in a white overlay.
        import numpy as np
        final=self.after
        low=final.filter(ImageFilter.GaussianBlur(max(1.,self.radius*.33)))
        flats=low.quantize(colors=16,method=Image.Quantize.MEDIANCUT,dither=Image.Dither.NONE).convert("RGB")
        dry=np.asarray(self.before.convert("L")) < 145
        if dry.any():
            flats.paste(self.before,(0,0),Image.fromarray(dry))
        self.after=flats
        self._update_remaining()
        try:
            yield from self._paint_regions(brisk=True)
        finally:
            self.after=final
        self._update_remaining()
        if self.remaining.getbbox():
            yield from self._lift()
            yield from self._paint_regions(radius=max(3, round(self.radius*.57)), brisk=True)

    def _update_remaining(self):
        r,g,b=ImageChops.difference(self.current,self.after).split()
        self.remaining=ImageChops.lighter(ImageChops.lighter(r,g),b)

    @staticmethod
    def pressure_radius(radius, phase):
        # Ease in and out, and keep a full-width cover pass in the middle.
        return max(2, round(radius * (.73 + .27 * math.sin(math.pi * phase))))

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
                    yield from self._paint_dab(prev or point, point, r)
                    prev=point
        # Cover only remaining holes inside the already corrected patches.
        yield from self._paint_regions()

    def _paint_regions(self, *, radius=None, brisk=False):
        import numpy as np
        from scipy import ndimage as ndi

        w,h=self.after.size
        r=radius or self.radius
        pitch=max(1,round(r*.87))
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
        cursor = None
        for _sat,_n,center,points in sorted(regions,key=lambda a:(-(a[0]*a[1]**.45),-a[1],a[2])):
            points.remove(center)
            cy,cx=center
            point=xs[cx],ys[cy]
            if cursor is not None and math.dist(cursor,point) > r*2:
                yield from self._lift()
            light=self.pressure_radius(r,0.)
            yield from self._paint_dab(point, point, light)
            cursor=point
            # Traverse a physical adjacency tree. Walking back along an
            # already painted branch lifts the brush; it never paints a
            # line across a white or unrelated gap to reach another patch.
            stack=[center]
            while stack:
                y,x=stack[-1]
                other=next(((y+dy,x+dx) for dy,dx in ((0,1),(1,0),(0,-1),(-1,0),
                           (1,1),(-1,1),(1,-1),(-1,-1)) if (y+dy,x+dx) in points),None)
                if other is None:
                    stack.pop()
                    continue
                points.remove(other)
                yy,xx=other
                a,b=(xs[x],ys[y]),(xs[xx],ys[yy])
                if math.dist(cursor,a) > r*.5:
                    yield from self._lift()
                # Advance along one adjacent capsule per frame. The ordinary
                # passes need not take three tiny hops per grid edge, but
                # inspected local repairs retain their deliberate short steps.
                stride = max(3, r * (.65 if brisk else .50))
                hops = max(1 if brisk else 3, math.ceil(math.dist(a,b) / stride))
                last=a
                for n in range(1,hops+1):
                    tip=tuple(round(p+(q-p)*n/hops) for p,q in zip(a,b))
                    pressure=self.pressure_radius(r,n/(hops+1))
                    yield from self._paint_dab(last, tip, pressure)
                    last=tip
                cursor=b
                stack.append(other)
        # Small seams left by a light touch use a smaller pen before the
        # final frame. The broad brush never jumps across them.
        if self.remaining.getbbox():
            yield from self._lift()
            yield from self._remaining_lines(max(2, r//3))


class InkTraceReplay(_PathReplay):
    """Follow trace paths before covering any remaining accepted marks locally."""

    def __init__(self, before, after, strokes, source_size, frames=45):
        super().__init__(before, after)
        self.frames = frames
        # Multiple raw steps per frame used to cross pen lifts and light
        # up separated contours on the same tick.
        self.visual_rate = 1
        self.steps = self._trace(strokes, source_size, frames)

    def _remaining_lines(self, radius):
        return super()._remaining_lines(radius, group_connected=True)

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
        for index,path in enumerate(paths):
            if index:
                yield None  # Pen lift: do not reveal the next line yet.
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
        if self.remaining.getbbox():
            # Fallback paths may start far from the last supplied stroke.
            yield None
        for point in self._remaining_lines(radius):
            count+=1
            yield point
        for _ in range(max(0,frames-count)):
            yield None
