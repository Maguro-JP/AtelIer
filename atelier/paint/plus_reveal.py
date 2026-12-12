"""Brush-path presentation of the accepted Plus raster (not new painting)."""
import math
import threading

from PIL import Image, ImageChops, ImageDraw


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


class ColorReplay:
    """Plus の塗りの工程を、人の塗り方で 1 色ずつ塗って見せる。

    前は筆の丸い跡を窓にして、仕上がった絵をそのまま透かして出していた（筆が通った所に、その下の全部の色が一度に現れる）。
    塗っているようには見えず、透かしているのが分かった。いまは次の決まりで塗る。
    - 変わる画素を、色の近い画素ごとに 1 色にまとめる（stroke_marks._fill_keys。Pro の塗りの fill_ops と同じ物差しで、
      1 色の画素は芯の色から TOL_MEASURED 以内）。1 回の筆が置くのは、その 1 色の画素だけ
    - 色は広い面（画素の多い色）から細かい所（少ない色）の順に塗る。1 色を全部塗り終えてから次の色に移り、前の色に戻らない
    - 1 色の中は形（近いかけらをまとめた塊）ごとに、今の筆の位置から近い順。形ごとに、まず縁をなぞり、そのあと中を
      縁から内への輪に沿って筆の幅で埋める。筆の幅で届かなかった隙間は、同じ色のうちに細い筆で同じ順に埋める
    - 最後のコマは、採用した絵と 1 画素も違わない（Plus の確定は、見せた絵と採用した絵が同じことを確かめてから置く）
    使うのは numpy と Pillow だけ（配る版に scipy と scikit-image は入っていない）。
    """

    def __init__(self, before, after, *, repaired=False):
        import numpy as np
        from atelier.app.window.image_convert import qimage_from_pil
        self.before = before.convert("RGB")
        self.after = after.convert("RGB")
        self.paper = qimage_from_pil(self.before)
        self._now = np.array(self.before, dtype=np.uint8)
        self._goal = np.asarray(self.after, dtype=np.uint8)
        self._left = (self._now != self._goal).any(axis=2)
        # 直しの回（repaired）も同じ塗り方。変わった所だけが塗る所になるので、直していない所はもう一度出ない
        self.repaired = repaired
        self.radius = max(2, round(min(self.after.size) / 15))
        # 1 コマで進むのは、続いた筆の 1 区切りだけ
        self.visual_rate = 1
        self.color = None    # いま塗っている色（芯の色）。筆が画素を置いたコマで変わる
        self.stage = None    # いまの筆の役目（edge: 形の縁をなぞる、fill: 中を埋める、gap: 細い筆で隙間を埋める）
        self._tip = None     # 見えている筆先の位置（上げているときは None）
        self._glide = None   # 画素を置かずに運んでいる筆の、まだ見せていない位置
        self.last_capsule = None   # 最後に画素を置いた筆の区切り (始め, 終わり, 半径)
        # 色のまとめ（_groups）は大きな絵で十数秒かかる（1024×499 の絵で 69 色、13.6 秒）。画面の糸で計算すると、その間
        # 窓が止まったので、裏の糸で計算し、終わるまでは筆を上げたまま待つ
        self._grouped = {}
        self._ready = threading.Event()
        threading.Thread(target=self._group_in_background, daemon=True).start()
        self.steps = self._paint()

    def _group_in_background(self):
        try:
            self._grouped["value"] = self._groups()
        except Exception as error:   # noqa: BLE001  画面の糸の _paint で、同じ失敗として出し直す
            self._grouped["error"] = error
        finally:
            self._ready.set()

    @property
    def current(self):
        return Image.fromarray(self._now.copy(), "RGB")

    @property
    def remaining(self):
        import numpy as np
        return Image.fromarray(self._left.astype(np.uint8) * 255, "L")

    def frame(self):
        from atelier.app.window.image_convert import qimage_from_pil
        tip = next(self.steps)
        return qimage_from_pil(self.current), tip

    @staticmethod
    def pressure_radius(radius, phase):
        # 入りと抜きは細く、真ん中は筆の幅いっぱい
        return max(2, round(radius * (.73 + .27 * math.sin(math.pi * phase))))

    def _groups(self):
        """変わる画素を 1 色ずつにまとめる。返すのは (画素ごとの色の番号, 芯の色の表, 塗る順)"""
        import numpy as np
        from atelier.paint.stroke_marks import _fill_keys
        key = np.full(self._left.shape, -1, np.int32)
        kinds, colors, seeds = [], [], []
        if self._left.any():
            _fill_keys(self._goal, self._left, key, kinds, colors, seeds)
        sizes = np.bincount(key[key >= 0], minlength=len(kinds))
        order = sorted(range(len(kinds)), key=lambda g: (-int(sizes[g]), g))
        return key, seeds, [g for g in order if sizes[g]]

    def _dab(self, start, end, radius, allow, origin):
        """start から end へ、半径 radius の丸い筆を 1 回運ぶ。置くのは allow（いま塗っている色の画素。origin は allow の
        左上の位置）の中で、まだ塗っていない画素だけ。置いたら True"""
        import numpy as np
        oy, ox = origin
        ah, aw = allow.shape
        x0 = max(ox, int(math.floor(min(start[0], end[0]) - radius)))
        y0 = max(oy, int(math.floor(min(start[1], end[1]) - radius)))
        x1 = min(ox + aw, int(math.ceil(max(start[0], end[0]) + radius)) + 1)
        y1 = min(oy + ah, int(math.ceil(max(start[1], end[1]) + radius)) + 1)
        if x1 <= x0 or y1 <= y0:
            return False
        sub = allow[y0 - oy:y1 - oy, x0 - ox:x1 - ox] & self._left[y0:y1, x0:x1]
        if not sub.any():
            return False
        yy, xx = np.mgrid[y0:y1, x0:x1]
        ax, ay = start
        dx, dy = end[0] - ax, end[1] - ay
        n = dx * dx + dy * dy
        t = np.clip(((xx - ax) * dx + (yy - ay) * dy) / n, 0.0, 1.0) if n else 0.0
        near = (xx - (ax + t * dx)) ** 2 + (yy - (ay + t * dy)) ** 2 <= radius * radius + .5
        put = sub & near
        if not put.any():
            return False
        self._now[y0:y1, x0:x1][put] = self._goal[y0:y1, x0:x1][put]
        self._left[y0:y1, x0:x1][put] = False
        self.last_capsule = (start, end, radius)
        return True

    def _stroke(self, start, end, radius, allow, origin, color, stage):
        """筆の 1 区切り。見えている筆先から遠い所へ移るときは、先に筆を上げる（筆先が飛んで、離れた 2 か所が続けて
        現れないように）。同じ色の形の上は、もう塗った所や形のすき間を通るときも筆を上げずに運ぶ（置く画素が無い区切りで
        筆を上げると、1 本の筆が点のような短い筆に切れた）。画素を置かない運びは、筆の半径ほど進むごとに 1 コマだけ見せる"""
        if self._tip is not None and math.dist(self._tip, end) > 2 * self.radius:
            self._tip = self._glide = None
            yield None
        if self._dab(start, end, radius, allow, origin):
            self._tip, self._glide = end, None
            self.color, self.stage = color, stage
            yield (*end, radius)
        elif self._tip is not None and self.color == color:
            self._glide = end
            if math.dist(self._tip, end) >= self.radius:
                self._tip, self._glide = end, None
                self.stage = stage
                yield (*end, radius)

    def _shape_path(self, region, origin, rr, at, real=None):
        """形（region。origin は左上の位置）を塗る筆の通り道。形を筆の幅ほどの升に分け、外の升の輪（縁）から内の輪へ、
        輪の中は今の位置から近い升へたどる。縁の輪は形の縁の画素を、内の輪は升の真ん中に近い画素を通る。
        返すのは [(輪の番号, [(x, y), ...]), ...]（輪の番号 0 が縁）"""
        import numpy as np
        from atelier.paint.stroke_marks import erode
        oy, ox = origin
        pitch = max(1, int(round(rr * 1.2)))
        # erode は絵の外を形の続きとみるので、外に 1 升の空きを足してから細らせる（形が枠に触れていても縁を取る）
        # 升の並び（輪と道のつながり）は、近いかけらをまとめた塊（region）で作り、筆の通る点は本当の画素（real）から選ぶ。
        # 太らせた塊の縁をなぞると、筆が形の外を回り、形の縁に届かなかった
        real = region if real is None else real & region
        rim = real & ~erode(np.pad(real, 1), 1)[1:-1, 1:-1]
        ys, xs = np.nonzero(region)
        by, bx = ys // pitch, xs // pitch
        gh, gw = int(by.max()) + 1, int(bx.max()) + 1
        grid = np.zeros((gh, gw), bool)
        grid[by, bx] = True
        depth = np.zeros((gh, gw), np.int32)
        inner = np.pad(grid, 1)
        while True:
            inner = erode(inner, 1)
            if not inner.any():
                break
            depth += inner[1:-1, 1:-1]
        on_rim = rim[ys, xs]
        # 形の縁の画素を持つ升は、升の並びの上で内側にあっても縁の輪にする（斜めの縁では、縁の画素の升が升の並びの
        # 内側に入り、縁の一部がなぞられずに残った）
        has_rim = np.zeros((gh, gw), bool)
        has_rim[by[on_rim], bx[on_rim]] = True
        ring_of = np.where(has_rim[by, bx], 0, np.maximum(1, depth[by, bx]))
        # 縁の輪の升では縁の画素を、ほかの升では升の真ん中に近い画素を、その升の通り道の点にする
        far = (ys - (by * pitch + pitch / 2.0)) ** 2 + (xs - (bx * pitch + pitch / 2.0)) ** 2
        far = far + np.where(real[ys, xs], 0.0, 1e9) + np.where((ring_of == 0) & ~on_rim, 1e8, 0.0)
        cell = by * gw + bx
        pick = np.lexsort((far, cell))
        _, first = np.unique(cell[pick], return_index=True)
        chosen = pick[first]
        px, py, pr = xs[chosen] + ox, ys[chosen] + oy, ring_of[chosen]
        out = []
        for k in sorted(set(pr.tolist())):
            sel = pr == k
            out.append((k, _walk_nearest(px[sel], py[sel], at)))
            at = out[-1][1][-1]
        return out

    def _paint_shape(self, region, allow, origin, rr, color, gap, real=None):
        stride = max(1.0, rr * .4)
        at = self._tip
        for ring, points in self._shape_path(region, origin, rr, at, real):
            stage = "gap" if gap else ("edge" if ring == 0 else "fill")
            if ring == 0 and len(points) > 2 and math.dist(points[-1], points[0]) <= 4 * max(1, rr):
                # 縁は一周して始めの所まで戻る（戻らないと、始めと終わりの間の縁だけがなぞられずに残った）
                points = points + [points[0]]
            runs = [[points[0]]]
            for p in points[1:]:
                if math.dist(runs[-1][-1], p) > 2 * rr + 1:
                    runs.append([])
                runs[-1].append(p)
            for run in runs:
                if len(run) == 1 and rr >= 2:
                    run = _stroke_across(run[0], region, origin, rr)
                last = run[0]
                for n, p in enumerate(run):
                    ease = min(.5, min(n + 1, len(run) - n) / 6)
                    size = self.pressure_radius(rr, ease) if rr >= 2 else rr
                    hops = max(1, math.ceil(math.dist(last, p) / stride))
                    for q in range(1, hops + 1):
                        tip = tuple(round(a + (b - a) * q / hops) for a, b in zip(last, p))
                        yield from self._stroke(last, tip, size, allow, origin, color, stage)
                        last = tip

    def _shapes(self, mask, join):
        """mask の近いかけらを、筆の 4 分の 1 ほどの間で 1 つの形にまとめる（散った細かい点を 1 つずつ別に塗らない）"""
        import numpy as np
        from atelier.paint.stroke_marks import dilate, label
        lab, n = label(dilate(mask, join) if join else mask)
        out = []
        for k in range(1, n + 1):
            ys, xs = np.nonzero(lab == k)
            out.append((lab == k, (float(xs.mean()), float(ys.mean()))))
        return out

    def _paint(self):
        import numpy as np
        # 初めのコマだけは少し待つ（小さな絵はこの間に終わり、初めのコマから塗り始める）。そのあとは 1 コマごとに短く待つ
        wait = 1.0
        while not self._ready.wait(wait):
            wait = .03
            yield None
        if "error" in self._grouped:
            raise self._grouped["error"]
        key, seeds, order = self._grouped["value"]
        r = self.radius
        for g in order:
            ys, xs = np.nonzero(key == g)
            y0, y1, x0, x1 = int(ys.min()), int(ys.max()) + 1, int(xs.min()), int(xs.max()) + 1
            mine = key[y0:y1, x0:x1] == g
            color = tuple(int(v) for v in seeds[g])
            rr, gap = r, False
            while True:
                todo = mine & self._left[y0:y1, x0:x1]
                if not todo.any():
                    break
                shapes = self._shapes(todo, rr)
                while shapes:
                    here = self._tip
                    j = 0 if here is None else min(range(len(shapes)), key=lambda i: math.dist(
                        here, (shapes[i][1][0] + x0, shapes[i][1][1] + y0)))
                    region, _ = shapes.pop(j)
                    yield from self._paint_shape(region, mine, (y0, x0), rr, color, gap, todo)
                # 筆の幅で届かなかった隙間は、同じ色のうちに細い筆で埋める（次の色へ移る前に、この色を塗り終える）
                rr, gap = (max(0, rr // 3) if rr > 1 else 0), True
        if self._tip is not None:
            self._tip = self._glide = None
            yield None


def _stroke_across(point, region, origin, rr):
    """離れた 1 点だけの筆を、その所の形の長い向きに沿った、筆の幅の 2 倍ほどの 1 本にする（形の中の、ほかの筆から
    離れた小さな袋（脚の間など）に筆を 1 回だけ置くと、点を打つように見えた。置く画素は形の中だけなので、はみ出さない）"""
    import numpy as np
    oy, ox = origin
    x, y = point[0] - ox, point[1] - oy
    win = region[max(0, y - 2 * rr):y + 2 * rr + 1, max(0, x - 2 * rr):x + 2 * rr + 1]
    yy, xx = np.nonzero(win)
    if len(xx) < 3:
        return [point]
    pts = np.stack([xx, yy], 1).astype(float)
    d = pts - pts.mean(0)
    axis = np.linalg.eigh(d.T @ d)[1][:, 1]
    reach = 2.0 * rr
    a = (round(point[0] - axis[0] * reach), round(point[1] - axis[1] * reach))
    b = (round(point[0] + axis[0] * reach), round(point[1] + axis[1] * reach))
    return [a, tuple(point), b]


def _walk_nearest(xs, ys, start):
    """点の表を、start（無ければ最初の点）から、まだ通っていない一番近い点へ順にたどる並びにする"""
    import numpy as np
    pts = np.stack([np.asarray(xs, np.float64), np.asarray(ys, np.float64)], 1)
    left = np.ones(len(pts), bool)
    out = []
    at = None if start is None else np.asarray(start[:2], np.float64)
    for _ in range(len(pts)):
        idx = np.flatnonzero(left)
        j = idx[0] if at is None else idx[int(np.argmin(((pts[idx] - at) ** 2).sum(1)))]
        left[j] = False
        at = pts[j]
        out.append((int(at[0]), int(at[1])))
    return out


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
