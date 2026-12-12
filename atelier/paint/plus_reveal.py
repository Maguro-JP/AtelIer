"""Brush-path presentation of the accepted Plus raster (not new painting)."""
import math

from PIL import Image, ImageChops, ImageDraw, ImageFilter


def _spine_path(yy, xx, start, radius):
    """かけら（画素の y, x）を塗る筆の通り道。長い向き（主軸）に沿って、start に近い端から反対の端まで 1 本で通る。
    筆の太さより幅のあるかけらは、主軸に沿った帯を縁から内へ（外側の帯から順に）通る。返すのは通り道の点の表の表"""
    import numpy as np
    pts=np.stack([xx,yy],1).astype(float)
    m=pts.mean(0)
    d=pts-m
    e1=np.linalg.eigh(d.T@d/len(pts))[1][:,1] if len(pts) > 2 else np.array([1.0,0.0])
    e2=np.array([-e1[1],e1[0]])
    u,v=d@e1,d@e2
    lanes=max(1,int(np.ceil((v.max()-v.min()+1)/(2*radius))))
    centers=np.linspace(v.min(),v.max(),lanes) if lanes > 1 else [float(v.mean())]
    order=sorted(range(len(centers)),key=lambda i:-abs(centers[i]-float(v.mean())))   # 縁の帯から内へ
    paths=[]
    at=start
    for i in order:
        sel=np.abs(v-centers[i]) <= radius + 1 if lanes > 1 else np.ones(len(v),bool)
        if not sel.any():
            continue
        a,b=float(u[sel].min()),float(u[sel].max())
        ends=[tuple(int(round(c)) for c in m+a*e1+centers[i]*e2),tuple(int(round(c)) for c in m+b*e1+centers[i]*e2)]
        if at is not None and math.dist(at,ends[1]) < math.dist(at,ends[0]):
            ends.reverse()
        n=max(1,int(math.dist(*ends)/max(2,radius)))
        path=[tuple(int(round(p+(q-p)*k/n)) for p,q in zip(*ends)) for k in range(n+1)]
        paths.append(path)
        at=path[-1]
    return paths


def _rings(points):
    """格子の点の集まり（(y, x) の集合）を、縁から内への輪に分ける（輪の中の順は _walk_near で決める）"""
    import numpy as np
    from scipy import ndimage as ndi
    pts=np.array(sorted(points))
    if len(pts) == 0:
        return []
    y0,x0=pts.min(0)
    grid=np.zeros(tuple(pts.max(0)-pts.min(0)+3),bool)
    grid[pts[:,0]-y0+1,pts[:,1]-x0+1]=True
    depth=ndi.distance_transform_cdt(grid,metric="chessboard")[pts[:,0]-y0+1,pts[:,1]-x0+1]
    cy,cx=pts.mean(0)
    out=[]
    for d in sorted(set(depth.tolist())):
        ring=pts[depth == d]
        ang=np.arctan2(ring[:,0]-cy,ring[:,1]-cx)
        out.append([tuple(map(int,p)) for p in ring[np.argsort(ang,kind="stable")]])
    return out


def _walk_near(cells, start):
    """升の表を、start（無ければ最初の升）から一番近い升へ順にたどる並びにする"""
    left=list(cells)
    out=[]
    at=start
    while left:
        j=0 if at is None else min(range(len(left)),key=lambda k:(left[k][0]-at[0])**2+(left[k][1]-at[1])**2)
        at=left.pop(j)
        out.append(at)
    return out


def _near_chains(chains, start, size):
    """線のかけら（(y, x) の表の表）を描く順にする。線の密集した所（顔・手・髪の束）は、その場所の線を全部描き終えてから、
    近い次の場所へ移る（tool_ops.order_by_place）。場所の中は、今の筆の位置から近い端の線へ順に移り、近い方の端から入る。
    細線化の線は左上の画素から順に取り出されるので、そのまま描くと行ごとに左から右へ描いては左へ戻り、
    プリンターの印字のように見えた"""
    import numpy as np
    from atelier.paint.tool_ops import places
    chains=[c for c in chains if len(c)]
    if len(chains) < 2:
        return chains
    heads=np.array([(c[0][1],c[0][0]) for c in chains],float)
    tails=np.array([(c[-1][1],c[-1][0]) for c in chains],float)
    mids=np.array([(c[len(c)//2][1],c[len(c)//2][0]) for c in chains],float)
    place=places(mids,size)
    left=np.ones(len(chains),bool)
    at=heads[0] if start is None else np.array(start,float)
    out=[]
    while left.any():
        near=np.where(left,np.minimum(np.hypot(*(heads-at).T),np.hypot(*(tails-at).T)),np.inf)
        here=place == place[int(np.argmin(near))]
        while (left & here).any():
            dh=np.where(left & here,np.hypot(*(heads-at).T),np.inf)
            dt=np.where(left & here,np.hypot(*(tails-at).T),np.inf)
            j=int(np.argmin(np.minimum(dh,dt)))
            flip=bool(dt[j] < dh[j])
            left[j]=False
            c=chains[j][::-1] if flip else chains[j]
            out.append(c)
            at=np.array((c[-1][1],c[-1][0]),float)
    return out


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

    def _crumbs_near(self, start, end, radius):
        """筆が今通った所（start と end を角とする箱）のすぐそばに残った、筆の 4 分の 1 にも満たないかけらを、この筆と一緒に埋める。
        前はかけらを全部の線のあとにまとめて埋め、絵じゅうの数画素が筆先から離れた所に 1 コマで出た"""
        import numpy as np
        from scipy import ndimage as ndi
        pad=2*radius+2
        box=(max(0,int(min(start[0],end[0]))-pad),max(0,int(min(start[1],end[1]))-pad),
             min(self.after.width,int(max(start[0],end[0]))+pad+1),min(self.after.height,int(max(start[1],end[1]))+pad+1))
        if box[2] <= box[0] or box[3] <= box[1]:
            return
        left=np.asarray(self.remaining.crop(box))>0
        if not left.any():
            return
        lab,n=ndi.label(left,np.ones((3,3),bool))
        crumb=math.pi*radius*radius/4
        h,w=left.shape
        for k,sl in enumerate(ndi.find_objects(lab),1):
            if sl is None:
                continue
            yy,xx=np.nonzero(lab[sl]==k)
            ys_,xs_=sl
            # 箱の縁に触れるかけらは、箱の外へ続いているかもしれないので埋めない
            if len(yy) >= crumb or ys_.start == 0 or xs_.start == 0 or ys_.stop == h or xs_.stop == w:
                continue
            for y,x in zip((yy+ys_.start).tolist(),(xx+xs_.start).tolist()):
                self._dab((x+box[0],y+box[1]),(x+box[0],y+box[1]),1)
        self.last_capsule=(start,end,radius)

    def _remaining_lines(self, radius, *, group_connected=False, start=None):
        """Recover missed curves from the changed ink, not from scan rows."""
        import numpy as np
        from scipy import ndimage as ndi
        from skimage.morphology import skeletonize
        from atelier.ai.figure_ink import _chains

        mask=np.asarray(self.remaining)>0
        if not mask.any():
            return
        spine=skeletonize(np.ascontiguousarray(mask))
        if start is None:
            start=getattr(self,"_resume",None)   # 前に筆を上げた所（_trace と _paint_regions が置く）
        cursor = None
        for chain in _near_chains(list(_chains(spine)), start, self.after.size):
            last = None
            pending = None
            travel = 0.
            dabs = 0
            drawn = []   # この線で筆が通った所の箱（左上と右下）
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
                    xs_=[start[0],point[0]]+([drawn[0][0],drawn[1][0]] if drawn else [])
                    ys_=[start[1],point[1]]+([drawn[0][1],drawn[1][1]] if drawn else [])
                    drawn=[(min(xs_),min(ys_)),(max(xs_),max(ys_))]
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
            if drawn:
                # 線を引き終えた所のそばに残った小さなかけらを、この線と一緒に埋める（次のコマで筆先のそばに出る）
                self._crumbs_near(drawn[0],drawn[1],radius)
            if pending is not None:
                yield pending
        # 太い筆の縁に残ったかけらは、今の筆の位置から近い順に 1 つずつ、かけらの長い向きに沿った 1 本で塗る。
        # 前はかけらの画素を行ごとに左から右へ 1 画素ずつ置き、プリンターの印字のように見えた
        residual=np.asarray(self.remaining)>0
        lab,_=ndi.label(residual,np.ones((3,3),bool))
        comps=[]
        for k,box in enumerate(ndi.find_objects(lab),1):
            if box is None:
                continue
            sy,sx=box
            yy,xx=np.nonzero(lab[box]==k)
            comps.append((yy+sy.start,xx+sx.start))
        here=cursor
        # 細い筆の 4 分の 1 にも満たない数画素の残りは、筆を上げて 1 回だけ置くと点を打つように見えた。
        # 今の筆の位置から近い順に、筆を上げずに滑らせて（塗った所の上は色を変えずに通る）続けて触れる
        crumb=math.pi*radius*radius/4
        while True:
            small=[c for c in comps if len(c[0]) < crumb and self.remaining.getpixel((int(c[1][0]),int(c[0][0])))]
            if not small:
                break
            j=0 if here is None else min(range(len(small)),key=lambda i:math.dist(here,(small[i][1].mean(),small[i][0].mean())))
            yy,xx=small[j]
            comps=[c for c in comps if c is not small[j]]
            to=(int(round(xx.mean())),int(round(yy.mean())))
            if here is not None:
                hops=max(1,math.ceil(math.dist(here,to)/max(2,radius*1.5)))
                for q in range(1,hops):
                    yield tuple(round(a+(b-a)*q/hops) for a,b in zip(here,to))+(radius,)
            else:
                yield None
            first=(int(xx[0]),int(yy[0]))
            last=(int(xx[-1]),int(yy[-1]))
            if self._dab(first,last,radius):
                yield *last,radius
            for y,x in zip(yy.tolist(),xx.tolist()):
                if self.remaining.getpixel((x,y)) and self._dab((x,y),(x,y),1):   # 筆の幅から外れた画素
                    yield x,y,radius
            here=to
        while comps:
            j=0 if here is None else min(range(len(comps)),key=lambda i:math.dist(here,(comps[i][1].mean(),comps[i][0].mean())))
            yy,xx=comps.pop(j)
            for path in _spine_path(yy,xx,here,radius):
                if here is not None and math.dist(here,path[0]) > radius * 2:
                    yield None
                prev=path[0]
                for point in path:
                    if self._dab(prev,point,radius):
                        yield *point,radius
                    prev=here=point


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
        # Plus reveals the accepted image through the transparent brush mask
        # once. A second, manufactured palette is not part of the source.
        self.steps=self._local_repair() if repaired else self._paint_regions(brisk=True)
        self._last_color_tip = None

    def _lift(self):
        if self._last_color_tip is not None:
            self._last_color_tip = None
            yield None

    def _paint_dab(self, start, end, radius, *, leave_crumbs=False):
        # A skipped dab changes neither the canvas nor the onscreen tip.
        # Travel is measured from the tip the viewer actually saw, not
        # from the end of an invisible, already-painted branch.
        tip = self._last_color_tip
        fresh = tip is None or math.dist(tip, end) > 2 * self.radius
        if fresh and leave_crumbs and self._crumb(end, radius):
            # 塗った所を通り抜けた先の、筆の幅より小さな塗り残しに太い筆を 1 回だけ置くと、点を打つように見えた。
            # 小さな残りは、あとの細い筆が形に沿って続けて塗る
            return
        if tip is not None and math.dist(tip, end) > 2 * self.radius:
            yield from self._lift()
        if self._dab(start, end, radius):
            self._last_color_tip = end
            yield *end, radius

    def _crumb(self, at, radius):
        """True when only a sliver smaller than a fifth of the brush is left under it."""
        x,y=at
        box=(max(0,x-radius),max(0,y-radius),min(self.after.width,x+radius+1),min(self.after.height,y+radius+1))
        if box[2] <= box[0] or box[3] <= box[1]:
            return True
        left=sum(1 for v in self.remaining.crop(box).getdata() if v)
        return left < math.pi*radius*radius/5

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
                regions.append((sat,len(points),center,points,int(color)))
        # Paint the material patches first; leave the neutral field until
        # there is a visible drawing to work around.
        # 色は 1 つずつ塗る。1 色の所を、今の筆の位置から近い順に塗り終えてから次の色へ移る。前は色の所を色の濃さと大きさの順に
        # 並べ、色を替えながら絵の端から端へ跳び回った
        # 色の境目をならした guide には、境目に沿って細く中間の色が出る。この小さな所を 1 色として扱うと、絵じゅうの境目を
        # 1 色ずつ巡って跳び回る。小さな所は色を塗り終えたあとに、近い順にまとめて塗る（多くは隣の色の筆で塗り終えている）
        small=max(3,round(len(xs)*len(ys)*.002))
        regions=[(sat,n,center,points,color if n >= small else -1) for sat,n,center,points,color in regions]
        weight={}
        for sat,n,_c,_p,color in regions:
            w_,m_=weight.get(color,(0.,0))
            weight[color]=(w_+sat*n**.45,m_+n)
        def ordered():
            # 次の所は、塗り終えた今の筆の位置（cursor）から一番近い所。ジェネレーターなので、1 つ塗り終えてから選ぶ
            for color in sorted(weight,key=lambda c:(c == -1,-weight[c][0],-weight[c][1],c)):
                group=[g for g in regions if g[4] == color]
                while group:
                    if cursor is None:
                        j=min(range(len(group)),key=lambda k:(-group[k][1],group[k][2]))
                    else:
                        j=min(range(len(group)),key=lambda k:(xs[group[k][2][1]]-cursor[0])**2+(ys[group[k][2][0]]-cursor[1])**2)
                    yield group.pop(j)
        cursor = None
        for _sat,_n,center,points,_color in ordered():
            # 色の所は、人が塗るように縁から内へ、輪郭に沿って一周ずつ塗る。前は格子を決まった向きの順で深さ優先にたどり、
            # 帯を行き来するプリンターの動きに見えた
            # 外の輪から内の輪へ、輪の中は隣の升へたどる 1 本の道にする（角度の順や決まった向きの順にしない）
            ring=[]
            at=None if cursor is None else (cursor[1],cursor[0])
            for cells in _rings(points):
                ring.extend(_walk_near(cells, at))
                at=ring[-1]
            ring=[(xs[x],ys[y]) for y,x in ring]
            if len(ring) == 1:
                # 1 升だけの所に筆を 1 回置くと点を打つように見えた。来た向きに沿った升の幅ほどの短い 1 本にする
                p0=ring[0]
                way=(p0[0]-cursor[0],p0[1]-cursor[1]) if cursor is not None and cursor != p0 else (1,0)
                k=pitch*.6/max(1e-6,math.hypot(*way))
                ring=[(round(p0[0]-way[0]*k),round(p0[1]-way[1]*k)),p0,(round(p0[0]+way[0]*k),round(p0[1]+way[1]*k))]
            stride=max(3,r*(.65 if brisk else .50))
            # 筆を上げずに続けて運ぶ所を 1 本の筆とし、1 本ごとに入りと抜きを細く、途中は太くする
            # （領域全体で 1 回だけ筆圧を変えると、始めの何コマも同じ太さが続いた）
            runs=[[ring[0]]]
            for point in ring[1:]:
                if math.dist(runs[-1][-1],point) > r*2:
                    runs.append([])
                runs[-1].append(point)
            for run in runs:
                if cursor is not None and math.dist(cursor,run[0]) > r*2:
                    yield from self._lift()
                last=run[0]
                # 短い筆は細かく運ぶ。粗く運ぶと、塗り残しに掛かるのが 1 回だけになり、点を打つように見えた
                step=stride if len(run) > 3 else max(2,r*.2)
                for n,point in enumerate(run):
                    ease=min(.5,min(n+1,len(run)-n)/6)
                    hops=max(1,math.ceil(math.dist(last,point)/step))
                    for q in range(1,hops+1):
                        tip=tuple(round(p_+(q_-p_)*q/hops) for p_,q_ in zip(last,point))
                        yield from self._paint_dab(last,tip,self.pressure_radius(r,ease),leave_crumbs=True)
                        last=tip
                    cursor=point
        # Small seams left by a light touch use a smaller pen before the
        # final frame. The broad brush never jumps across them.
        if self.remaining.getbbox():
            self._resume = cursor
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
        self._resume = paths[-1][-1] if paths else None
        for point in self._remaining_lines(radius):
            count+=1
            yield point
        for _ in range(max(0,frames-count)):
            yield None
