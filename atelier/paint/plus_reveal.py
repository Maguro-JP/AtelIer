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



def _inside_path(mask, start, end):
    """start から end までの真っすぐな道が、mask（絵全体の大きさ）の中だけを通るか（1 画素ごとに見る）"""
    h, w = mask.shape
    hops = max(1, math.ceil(math.dist(start[:2], end[:2])))
    for q in range(hops + 1):
        x = round(start[0] + (end[0] - start[0]) * q / hops)
        y = round(start[1] + (end[1] - start[1]) * q / hops)
        if not (0 <= y < h and 0 <= x < w) or not mask[y, x]:
            return False
    return True

def _union(box, other):
    """2 つの箱 (左, 上, 右, 下) を囲む箱。box が None なら other"""
    if box is None:
        return tuple(other)
    return min(box[0], other[0]), min(box[1], other[1]), max(box[2], other[2]), max(box[3], other[3])


class _PathReplay:
    # 前のコマから画素を置いた所の箱。画面の糸が、変わった所だけを筆の途中のレイヤーへ写し直すのに使う（take_dirty）
    _dirty = None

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
        self._dirty = _union(self._dirty, box)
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
        # 背骨の筆の幅から外れて残った画素（太い線の縁など）。かけらごとに今の筆の位置から近い順に、筆を付けたまま残りの画素を
        # 続けてなぞる。前はここで終え、570×700 のアタリで 40 画素が残り、描き終わりの絵が採用した絵と合わず確定できなかった
        residual=np.asarray(self.remaining)>0
        if residual.any():
            lab,_=ndi.label(residual,np.ones((3,3),bool))
            left=[]
            for k,box in enumerate(ndi.find_objects(lab),1):
                if box is not None:
                    yy,xx=np.nonzero(lab[box]==k)
                    left.append((yy+box[0].start,xx+box[1].start))
            while left:
                j=0 if here is None else min(range(len(left)),key=lambda i:math.dist(here,(left[i][1].mean(),left[i][0].mean())))
                yy,xx=left.pop(j)
                path=_walk_nearest(xx,yy,here)
                if here is None or math.dist(here,path[0]) > radius * 2:
                    yield None
                    here=path[0]
                for k,point in enumerate(path):
                    if self.remaining.getpixel(point) and self._dab(here,point,1) and (k % max(2,radius) == 0 or k == len(path)-1):
                        yield *point,radius
                    here=point


    def frame(self):
        from atelier.app.window.image_convert import qimage_from_pil
        tip = next(self.steps)
        return qimage_from_pil(self.current), tip

    def take_dirty(self):
        """前に呼んでから画素を置いた所を囲む箱 (左, 上, 右, 下)。置いていなければ None"""
        box, self._dirty = self._dirty, None
        return box

    def region(self, box):
        """今の絵の box の中の RGB（uint8 の配列）"""
        import numpy as np
        return np.asarray(self.current.crop(box))

    # 筆の道のりで進める再生（brush_reveal.Player._paced_step）の口。1 コマに何区切りも進めるとき、区切りごとに絵を変換しない
    pace_px_s = None   # 筆の速さ（絵の画素／秒）。窓が Plus の工程の画材から決めて入れる（無ければ 1 コマに 1 区切り）
    travel_px_s = None   # 筆を上げて次の所へ移る速さ（絵の画素／秒。無ければ描く速さ）

    def step(self):
        return next(self.steps)

    def picture(self):
        from atelier.app.window.image_convert import qimage_from_pil
        return qimage_from_pil(self.current)


class ColorReplay:
    """Plus の塗りの工程を、人の塗り方で 1 色ずつ塗って見せる。

    前は筆の丸い跡を窓にして、仕上がった絵をそのまま透かして出していた（筆が通った所に、その下の全部の色が一度に現れる）。
    塗っているようには見えず、透かしているのが分かった。いまは次の決まりで塗る。
    - 変わる画素を、色の近い画素ごとに 1 色にまとめる（stroke_marks._fill_keys。Pro の塗りの fill_ops と同じ物差しで、
      1 色の画素は芯の色から TOL_MEASURED 以内）。1 回の筆が置くのは、その 1 色の画素だけ
    - 色は広い面（画素の多い色）から細かい所（少ない色）の順に塗る。1 色を全部塗り終えてから次の色に移り、前の色に戻らない
    - 1 色の中は形（近いかけらをまとめた塊）ごとに、今の筆の位置から近い順。形ごとに、まず縁をなぞり、そのあと中を
      縁から内への輪に沿って筆の幅で埋める。筆の幅で届かなかった残り（散った点と細い隙間）は、その形を離れる前に、
      残りのかけらを筆を付けたまま続けてなぞって埋める（1 画素の筆で 1 点ずつ打たない。#433）
    - 1 つの筆が置くのは、その色の画素だけ。色を替えるときは筆を上げる（1 コマに 2 色を出さない。#436）。色と色の境目の
      ぼけの画素（細い筋になった別の色）は、その色の番にその色の筆で塗る。形の縁の画素は、中を埋める筆が縁まで押し付けて置く
    - 同じほどの広さの色と、色の中の形は、今の筆の位置（筆を上げているときは上げた所）から近い順（#448）
    - 最後のコマは、採用した絵と 1 画素も違わない。どの色の筆でも残った画素は、最後の細い筆で埋めてから終える
      （Plus の確定は、見せた絵と採用した絵が同じことを確かめてから置く）
    使うのは numpy と Pillow だけ（配る版に scipy と scikit-image は入っていない）。
    """

    def __init__(self, before, after, *, repaired=False, ahead=False):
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
        # 筆の太さを決める形で、同じ色の画素の間の筆の半径の 3 分の 1 より狭い隙間を埋める（_solid。私の推測）。Pro の塗りのように
        # 太い筆で少ない道のりで塗る。570×700 の剣士で、筆の道のりが塗り 121,964 → 55,035 画素、明暗 49,154 → 37,049、
        # ハイライト 24,675 → 23,890、仕上げ 7,788 → 5,169、影 66,280 → 66,373（最後の絵はどれも同じ）
        self.close_px = max(2, self.radius // 3)
        # Plus だけが使う決め方（Pro の塗りの計画 fill_plan は __init__ を通らないので、クラスの既定の False のまま）
        # 色を替えるときは筆を上げ、同じほどの広さの色と次の形は、今の筆の位置（上げた所）に近い物から塗る（_next_group。#436・#448）
        self.near_group = True
        self.speck_sweep = True    # 太い筆の残りは、点を打たずにかけらを続けてなぞる（#433）
        # 1 コマで進むのは、続いた筆の 1 区切りだけ
        self.visual_rate = 1
        self.color = None    # いま塗っている色（芯の色）。筆が画素を置いたコマで変わる
        self.stage = None    # いまの筆の役目（edge: 形の縁をなぞる、fill: 中を埋める、gap: 細い筆で隙間を埋める）
        self._tip = None     # 見えている筆先の位置（上げているときは None）
        self._glide = None   # 画素を置かずに運んでいる筆の、まだ見せていない位置
        self.last_capsule = None   # 最後に画素を置いた筆の区切り (始め, 終わり, 半径)
        self._fit = None           # いま塗っている色の形の中の近さ（_inner_depth）と、その左上の位置
        self._held = None          # 置いたまま、まだ見せていない筆の区切りの終わり（flush で 1 コマにする）
        self._edge_extra = 0.0     # 中を埋める筆で、形の縁と境目の筋の画素にだけ届く分（それ以外の画素はその分だけ手前まで）
        # 色のまとめ（_groups）は大きな絵で十数秒かかる（1024×499 の絵で 69 色、13.6 秒）。画面の糸で計算すると、その間
        # 窓が止まったので、裏の糸で計算し、終わるまでは筆を上げたまま待つ
        self._grouped = {}
        self._ready = threading.Event()
        threading.Thread(target=self._group_in_background, daemon=True).start()
        self.steps = self._ahead() if ahead else self._paint()

    # 中を埋める筆が、形の縁と境目の筋の画素にだけさらに届かせる分（rim_reach）、残った画素を最後の 1 画素の筆で埋めるか
    # （sweep_left）、境目の筋を置くために色の箱を広げる画素の数（box_margin）。Plus はどれも使う（縁と筋を前の絵のまま
    # 残さず、最後のコマを採用した絵とそろえる）。Pro の塗りの計画（fill_plan）は 0・False・0 にする。Pro は本物の筆で描き、
    # 境目は色ごとの整えで直すので、縁へ伸ばす筆と広げた箱（帯の点を選ぶ升がずれる）が筆の向きのそろいを下げた
    rim_reach = 1.5
    sweep_left = True
    box_margin = 3
    # 見えている筆先から離れた筆の始めへ、筆を付けたまま滑らせて見せるか（_stroke。Plus は使う。Pro の塗りの計画 fill_plan は
    # 筆先の位置を計画の点として使うので、滑らせる点を入れない）
    slide_visible = True
    # 筆の太さを決める形で埋める、同じ色の画素の間の隙間（画素。_paint）。0 は前のまま（この色の画素だけの形）。Plus は __init__ で
    # 決める（Pro の塗りの計画 fill_plan は __init__ を通らないので 0 のまま）
    close_px = 0
    near_group = False
    speck_sweep = False
    close_share = 0.5   # 埋めた形のうち、この色の画素がこの割合より少なければ埋めない（私の推測）

    def _solid(self, key, g, box):
        """筆の太さを決める形（box = (y0, y1, x0, x1) の中）。この色 g の画素に、この色の画素の間の close_px より狭い隙間のうち、
        別の色の細い所（幅が close_px より狭い点や筋）だけを足す。隣の色の広い面は足さない（筆の丸が隣の形へはみ出して見えない
        ように）。広い面かどうかは箱の外も見て決める（箱の縁で切れた隣の面を細い筋と取り違えない）"""
        y0, y1, x0, x1 = box
        if not self.close_px:
            return key[y0:y1, x0:x1] == g
        from atelier.paint.stroke_marks import dilate, erode
        k = max(1, self.close_px // 2)
        p = self.close_px + 2 * k + 1
        h, w = key.shape
        Y0, Y1, X0, X1 = max(0, y0 - p), min(h, y1 + p), max(0, x0 - p), min(w, x1 + p)
        mine = key[Y0:Y1, X0:X1] == g
        closed = erode(dilate(mine, self.close_px), self.close_px) | mine
        inner = (slice(y0 - Y0, y1 - Y0), slice(x0 - X0, x1 - X0))
        if mine[inner].sum() < self.close_share * closed[inner].sum():
            return mine[inner]
        wide = dilate(erode(~mine, k), k)   # 別の色の、幅が 2k+1 より広い面
        return (mine | (closed & ~wide))[inner]

    _dirty = None   # 前のコマから画素を置いた所の箱（_PathReplay と同じ）
    _log = None     # 先に塗る写し（_ahead）だけが持つ、前のコマから置いた画素の番号（絵全体の平らな番号）の並び
    # 窓の Plus の塗りが _ahead を使うか。筆が画素を置いた区切り（_dab）をコマごとに数える試験は、_dab が画面の糸で同じコマに
    # 呼ばれる _paint で数える（_ahead のコマが _paint と同じことは tests/test_replay_frame_by_box.py が確かめる）
    AHEAD = True
    # 色のまとめ（裏の糸）を _paint が待つ秒。画面の糸で動く _paint は待たない（0。まとまるまでは筆を上げたままのコマを返す。
    # 前は初めのコマで最大 1 秒、画面の糸を止めた。#437）。裏の糸で先に塗る _ahead の写しは、待って区切りを並べる
    _ready_wait = 0.0
    # いまのコマが、色のまとめか裏の塗りを待つだけのコマ（筆を上げたまま）か。再生（Player._paced_step）は、待つ間に筆の
    # 道のりを貯めない（貯めると、待ち終えた筆が貯めた分だけ速く走った）
    waiting = False
    # 裏の糸が先に塗って並べておく、まだ見せていないコマの数の上限（#485）。前は上限が無く、表示が遅れると塗り終わりまでの
    # コマ（置いた画素の番号と筆先）を全部抱えた（570×700 の人物で 5,216 コマ）。上限に届いたら裏の糸だけが表示を待つ。
    # 描く量と順は変えず、画面の糸は待たない。数は、形の通り道の計算で裏の糸が数秒止まっても表示が途切れない分（私の推測）
    ahead_limit = 512

    def _ahead(self):
        """_paint と同じコマを、裏の糸で先に塗った写しから受け取って出す（窓の Plus の塗りが使う）。

        _paint は、色ごと・形ごとの筆の通り道（_inner_depth・_shape_path・_walk_nearest）を、その形の初めのコマの中で計算する。
        実寸（768×1152）の塗りでは 1 コマに 5〜9 秒かかる所があり、その間は画面の糸が止まった（窓が応答なしになる）。
        裏の糸で同じ _paint を写し（同じ画素と同じ決まり）に走らせ、コマごとに置いた画素の番号と筆先を並べておく。
        画面の糸は並んだコマを順に受け取り、同じ画素を手本から置くだけにする。置く画素・順・筆先は _paint と同じで、
        裏の塗りが追いついていないコマだけ、筆を上げたまま（None）待つ（色のまとめを待つ間と同じ）"""
        import weakref
        from collections import deque
        import numpy as np
        plan = ColorReplay.__new__(ColorReplay)
        plan.__dict__.update(self.__dict__)   # 色のまとめ（_grouped・_ready）は同じ物を見る
        plan._now, plan._left, plan._log = self._now.copy(), self._left.copy(), []
        plan.steps = None
        plan._ready_wait = 1.0   # 裏の糸なので、色のまとめを待ってよい（画面の糸は止めない）
        events, done, failed = deque(), threading.Event(), []
        room = threading.Condition()   # 表示がコマを受け取ったら、上限で待つ裏の糸を起こす
        limit = self.ahead_limit
        owner = weakref.ref(self)

        def work():
            try:
                for tip in plan._paint():
                    idx = np.concatenate(plan._log) if plan._log else None
                    plan._log = []
                    with room:
                        while len(events) >= limit:
                            if owner() is None:
                                return   # 見せる側が捨てられた。待たずに抜ける
                            room.wait(0.25)   # 捨てられたかを見直すための間。描く量は切らない
                    events.append((tip, idx, plan.color, plan.stage, plan.last_capsule))
                    if owner() is None:
                        return   # 見せる側が捨てられた（止めた・別の絵に替えた）。残りは塗らない
            except Exception as error:   # noqa: BLE001  画面の糸で、同じ失敗として出し直す
                failed.append(error)
            finally:
                done.set()
        self._ahead_done = done   # 裏の塗りが終わったか（試験が、先に塗り終えてから受け取る形を作るのに使う）
        threading.Thread(target=work, daemon=True, name="plus-paint-ahead").start()
        return self._ahead_frames(events, done, failed, room)

    def _ahead_frames(self, events, done, failed, room=None):
        """_ahead の画面の糸の側。並んだコマを順に受け取り、置いた画素を手本から写して筆先を出す"""
        goal, now, left = self._goal.reshape(-1, 3), self._now.reshape(-1, 3), self._left.reshape(-1)
        w = self._now.shape[1]
        while True:
            finished = done.is_set()   # 先に読む（読んだあとに最後のコマが並んで終わっても、取りこぼさない）
            if not events:
                if finished:
                    if failed:
                        raise failed[0]
                    return
                # 裏の塗りが追いついていないコマは、待たずに筆を上げたまま返す。前は初めのコマだけ画面の糸で 2 ミリ秒ずつ
                # 最大 0.1 秒待ち、その間は入力も再描画も止まった（#437）
                self.waiting = True
                yield None
                continue
            self.waiting = False
            tip, idx, self.color, self.stage, self.last_capsule = events.popleft()
            if room is not None:
                with room:
                    room.notify()
            if idx is not None and len(idx):
                now[idx] = goal[idx]
                left[idx] = False
                lo, hi = int(idx.min()), int(idx.max())
                xs = idx % w
                self._dirty = _union(self._dirty, (int(xs.min()), lo // w, int(xs.max()) + 1, hi // w + 1))
            yield tip

    def _group_in_background(self):
        try:
            key, seeds, order = self._groups()
            self._grouped["value"] = (key, seeds, order, _thin_strips(key))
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
        from atelier.app.window.image_convert import qimage_from_rgb_array
        tip = next(self.steps)
        # 毎コマ、絵全体を PIL へ写して RGBA へ直してから QImage にしていた（4 回の写し）。配列から 1 回で作る（画素は同じ）
        return qimage_from_rgb_array(self._now), tip

    take_dirty = _PathReplay.take_dirty

    def region(self, box):
        """今の絵の box の中の RGB（uint8 の配列。写さずに見る）"""
        x0, y0, x1, y1 = box
        return self._now[y0:y1, x0:x1]

    # 筆の道のりで進める再生（brush_reveal.Player._paced_step）の口。1 コマに何区切りも進めるとき、区切りごとに絵を変換しない
    pace_px_s = None   # 筆の速さ（絵の画素／秒）。窓が Plus の工程の画材から決めて入れる（無ければ 1 コマに 1 区切り）
    travel_px_s = None   # 筆を上げて次の所へ移る速さ（絵の画素／秒。無ければ描く速さ）

    def step(self):
        return next(self.steps)

    def picture(self):
        from atelier.app.window.image_convert import qimage_from_rgb_array
        return qimage_from_rgb_array(self._now)   # frame と同じ 1 回の写し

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
        order = [g for g in order if sizes[g]]
        # 目の所は、ほかを塗り終えてから 白目 → 瞳の下塗り → 瞳の縁と上の暗い所 → 瞳孔 → 下の光 → ハイライト の順に塗る
        # （人の目の塗り方。広い順のままだと、瞳の光が瞳の下塗りより先に塗られることがあった）。目が読めない絵は前のまま
        if getattr(self, "_grouped", None) is not None:   # Pro の塗りの計画（fill_plan）は、まとめたあとに _grouped を置く
            self._grouped["eye_from"] = len(kinds)   # これより大きい番号は目の所の組（決まった順で塗る）
        if order:
            from atelier.person import eye_strokes
            roles = eye_strokes.paint_roles(self._goal)
            key, seeds, order = eye_strokes.reorder_groups(key, seeds, order, roles)
        return key, seeds, order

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
        d2 = (xx - (ax + t * dx)) ** 2 + (yy - (ay + t * dy)) ** 2
        near = d2 <= radius * radius + 1e-6
        if self._edge_extra:
            # 縁（形の外まで 2.5 画素の内）と境目の筋（形の外。近さ 0）の画素は丸の外まで、それ以外は手前まで
            depth, (fy, fx) = self._fit
            rim = depth[y0 - fy:y1 - fy, x0 - fx:x1 - fx] <= 2.5
            inner = max(0.0, radius - self._edge_extra)
            near &= rim | (d2 <= inner * inner + 1e-6)
        put = sub & near
        if not put.any():
            return False
        self._now[y0:y1, x0:x1][put] = self._goal[y0:y1, x0:x1][put]
        self._left[y0:y1, x0:x1][put] = False
        self._dirty = _union(self._dirty, (x0, y0, x1, y1))
        if self._log is not None:
            ys, xs = np.nonzero(put)
            self._log.append(((ys + y0) * self._now.shape[1] + (xs + x0)).astype(np.int64))
        self.last_capsule = (start, end, radius)
        return True

    def _stroke(self, start, end, radius, allow, origin, color, stage, show=0.0):
        """筆の 1 区切り。見えている筆先から遠い所へ移るときは、先に筆を上げる（筆先が飛んで、離れた 2 か所が続けて
        現れないように）。同じ色の形の上は、もう塗った所や形のすき間を通るときも筆を上げずに運ぶ（置く画素が無い区切りで
        筆を上げると、1 本の筆が点のような短い筆に切れた）。画素を置かない運びは、筆の半径ほど進むごとに 1 コマだけ見せる。
        show より短い区切りは、続けて置いてから 1 コマにまとめる（縁を 1 画素ずつなぞる筆で、画素ごとに 1 コマにしない）"""
        if self._tip is not None and math.dist(self._tip, end) > 2 * self.radius:
            yield from self.flush()
            self._raise_brush()
            yield None
        radius = self._fit_radius(start, end, radius)
        if self.slide_visible and self._tip is not None:
            # 筆の始め（start）が、見えている筆先から今の筆の幅（形に合わせた太さ。塗りの筆は縁へ届かせる分を足す）より離れて
            # いれば、筆を付けたまま筆の幅ずつ滑らせて見せてから置く。前は細い筆も太い筆の半径（self.radius）の 2 倍までは
            # 見せずに跳び、1 画素ほどの筆が跳んだ先で置くのを繰り返して、ミミズが走るように見えた（B-190）。上げずに滑らせるのは、
            # 上げると 1 本の筆が点のような短い筆に切れたため
            yield from self._slide(start, 2 * max(1.5, radius + (1.5 + self.rim_reach if stage == "fill" else 0.0)), radius)
        # 中を埋める筆は、形の縁の画素（筆の丸の外の 1.5 画素まで）も同じ筆で置く。置くのは今の色の形の中だけなので、
        # はみ出さない。縁を別の筆でなぞる時間も、縁の残りを細い筆で巡り直す時間も掛けない（Plus は速さも求める）
        # 縁の画素と境目の筋（allow に入れた隣の色の細い筋）には、さらに 1.5 画素先まで届かせる。帯の筆が縁の近くを
        # 通るときに縁まで置き、縁だけが前の絵のまま輪のように残る間を作らない
        fill = stage == "fill"
        self._edge_extra = self.rim_reach if fill else 0.0
        try:
            placed = self._dab(start, end, radius + 1.5 + self.rim_reach if fill else radius, allow, origin)
        finally:
            self._edge_extra = 0.0
        if placed:
            self.color, self.stage = color, stage
            if self._tip is not None and math.dist(self._tip, end) < show:
                self._held = (*end, radius)
                return
            self._tip, self._glide, self._held = end, None, None
            yield (*end, radius)
        elif self._tip is not None and self.color == color:
            self._glide = end
            if math.dist(self._tip, end) >= self.radius:
                yield from self.flush()
                self._tip, self._glide = end, None
                self.stage = stage
                yield (*end, radius)

    def _slide(self, to, step, radius):
        """見えている筆先から to まで step より離れていれば、筆を付けたまま step ずつ滑らせて、to の step の内まで見せる。
        to そのものはコマにせず、続けて置く筆のコマで見せる（滑らせ終わりを別のコマにすると、手本でコマの数が 1 割ほど増えた）。
        筆先（_tip）は最後に見せた所にする（見せていない to にすると、次の筆がそこから測って、見えている筆先から跳んだ）"""
        if self._tip is None or math.dist(self._tip, to) <= step:
            return
        yield from self.flush()
        tip = self._tip
        hops = math.ceil(math.dist(tip, to) / step)
        for q in range(1, hops):
            here = (tip[0] + (to[0] - tip[0]) * q / hops, tip[1] + (to[1] - tip[1]) * q / hops)
            self._tip, self._glide = here, None
            yield (*here, radius)

    _lifted_at = None   # 最後に筆を上げた所（筆を上げている間に次の色を選ぶときの、今の筆の位置）

    def _raise_brush(self):
        if self._tip is not None:
            self._lifted_at = self._tip
        self._tip = self._glide = None

    def _where(self):
        """今の筆の位置。筆を上げている間は、Plus では上げた所（次の形と色を、上げた所から近い順に選ぶ）"""
        if self._tip is None and self.near_group:
            return self._lifted_at
        return self._tip

    def _lift(self):
        """筆が紙に付いていれば、見せていない区切りを見せてから筆を上げる"""
        yield from self.flush()
        if self._tip is not None:
            self._raise_brush()
            yield None

    def flush(self):
        """置いたまま見せていない筆の区切りがあれば、その終わりを筆先にした 1 コマにする"""
        if self._held is not None:
            held, self._held = self._held, None
            self._tip, self._glide = held[:2], None
            yield held

    def _fit_radius(self, start, end, radius):
        """筆の半径を、区切りの始め・真ん中・終わりで形の中に収まる太さまで細くする"""
        depth, (oy, ox) = self._fit
        h, w = depth.shape
        mid = ((start[0] + end[0]) / 2.0, (start[1] + end[1]) / 2.0)
        # 形の箱の外の点は形の外（近さ 0）。前は箱の縁の近さを読み、形の外へ伸びた筆（_stroke_across）が形の外で太さを持った
        room = min(float(depth[round(p[1]) - oy, round(p[0]) - ox])
                   if 0 <= round(p[1]) - oy < h and 0 <= round(p[0]) - ox < w else 0.0
                   for p in (start, mid, end))
        # 一番近い外の画素の真ん中まで room。丸はその手前まで（置く画素は真ん中が丸の中にある画素なので、外の画素は入らない）
        return max(0.0, min(float(radius), math.floor((room - .05) * 10) / 10))

    def _shape_path(self, region, origin, rr, at, real=None):
        """形（region。origin は左上の位置）を塗る筆の通り道。筆の丸が形に収まる太さで、縁から内へ帯ごとに形に沿って運ぶ。
        - 1 本目の帯は、縁から rr+1 の近さの線（半径 rr の筆の丸が形の縁に届く所）。これが縁をなぞる筆
        - 筆の幅より細い所（その近さに届かない所）は、形の真ん中の尾根（近さが周りより小さくない画素）を、収まる太さの筆でなぞる
        - 2 本目からは、筆の幅（2rr）ずつ内の近さの線
        帯の上の画素を筆の半径ほどの升ごとに 1 つ選び、今の位置から近い順にたどる。real（まだ塗っていない画素）から
        筆の幅より離れた点は通らない。返すのは [(帯の番号, [(x, y), ...]), ...]（帯の番号 0 が縁）"""
        import numpy as np
        from atelier.paint.stroke_marks import dilate
        oy, ox = origin
        depth, _ = self._fit
        real = region if real is None else real
        near = region & dilate(real, max(1, rr + 1))
        rr = max(1, rr)
        first = float(rr)   # 縁の帯は、半径 rr の丸が縁の画素に届く近さ
        d = np.where(near, depth, 0)
        p = np.pad(d, 1)
        h, w = d.shape
        peak = np.ones_like(near)
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                if dy or dx:
                    peak &= d >= p[1 + dy:1 + dy + h, 1 + dx:1 + dx + w]
        ring = np.full(d.shape, -1, np.int32)
        lane = 1.6 * rr   # 帯の間（筆の幅より狭くして、帯と帯の間を空けない）
        k = np.round((d - first) / lane)
        on = (d >= first - .5) & (np.abs(d - first - k * lane) < .5)
        ring[on] = k[on].astype(np.int32) + 1
        thin = near & (d > 0) & (d < first - .5) & peak
        ring[thin] = 1
        # 一番内の帯より内に残る真ん中（尾根）も、その深さの帯で通る（通らないと、形の真ん中が塗り残った）
        core = near & peak & (d >= first) & (ring < 0)
        ring[core] = np.ceil((d[core] - first) / lane).astype(np.int32) + 1
        # 輪 0 は形の縁の画素そのもの。収まる太さ（縁では画素 1 つ）の筆で縁を一続きになぞる。帯の丸だけで縁まで
        # 届かせると、縁の点を結ぶ弦が内へ反る所で縁の画素が細かく残り、細い筆で絵じゅうを巡り直した
        ring[near & (d > 0) & (d < 1.5)] = 0
        ys, xs = np.nonzero(ring >= 0)
        if not len(ys):
            ys, xs = np.nonzero(near & (d > 0))
            if not len(ys):
                return []
            ring[ys, xs] = 0
        pitch = max(1, int(round(rr * 0.9)))
        rk = ring[ys, xs]
        step = np.where(rk == 0, 1, pitch)   # 縁は画素ごと、帯は筆の半径ほどの升ごとに 1 点
        by, bx = ys // step, xs // step
        far = (ys - (by * step + step / 2.0)) ** 2 + (xs - (bx * step + step / 2.0)) ** 2
        cell = (rk.astype(np.int64) * (h + 2) + by) * (w + 2) + bx
        pick = np.lexsort((far, cell))
        _, first_i = np.unique(cell[pick], return_index=True)
        chosen = pick[first_i]
        px, py, pr = xs[chosen] + ox, ys[chosen] + oy, rk[chosen]
        out = []
        for k in sorted(set(pr.tolist())):
            sel = pr == k
            out.append((k, _walk_nearest(px[sel], py[sel], at)))
            at = out[-1][1][-1]
        return out

    def _paint_shape(self, region, allow, origin, rr, color, gap, real=None):
        stride = max(1.0, rr * .4)
        at = self._where()
        for ring, points in self._shape_path(region, origin, rr, at, real):
            if ring == 0 and not gap:
                # 塗るための枠線（形の縁を細い筆で先に一周する筆）は見せない。中を埋める帯の筆で縁の近くまで塗り、
                # 届かなかった縁の画素は、同じ形を離れる前の細い筆（gap）が埋める。前は形ごとに枠線を引いてから
                # 中を塗り、枠線だけが見えるコマが続いた
                continue
            stage = "gap" if gap else ("edge" if ring == 0 else "fill")
            if ring == 0 and len(points) > 2 and math.dist(points[-1], points[0]) <= 4 * max(1, rr):
                # 縁は一周して始めの所まで戻る（戻らないと、始めと終わりの間の縁だけがなぞられずに残った）
                points = points + [points[0]]
            runs = [[points[0]]]
            for p in points[1:]:
                if math.dist(runs[-1][-1], p) > (2.5 if ring == 0 else 2 * rr + 1):
                    runs.append([])
                runs[-1].append(p)
            for run in runs:
                if ring and rr >= 2 and sum(math.dist(a, b) for a, b in zip(run, run[1:])) < 2 * rr:
                    # 筆の幅より短い筆（離れた 1〜2 点だけの所）は、真ん中の点で形に沿った 1 本にする
                    run = _stroke_across(run[len(run) // 2], region, origin, rr)
                last = run[0]
                for p in run:
                    # 塗りは押し付けて同じ太さで運ぶ（入り抜きで細くすると、縁に細かい塗り残しが点のように残った）。
                    # 太さは _fit_radius が形の幅に合わせる
                    size = rr
                    hops = max(1, math.ceil(math.dist(last, p) / stride))
                    for q in range(1, hops + 1):
                        tip = tuple(round(a + (b - a) * q / hops) for a, b in zip(last, p))
                        yield from self._stroke(last, tip, size, allow, origin, color, stage, show=stride)
                        last = tip
                yield from self.flush()

    # 次の色を選ぶとき、広さが一番広い残りの色のこの割合までの色は同じ広さとみなし、今の筆先から近い色を先に塗る（私の推測）
    NEAR_SIZE = 0.8

    def _next_group(self, pending, where, sizes, eye_from, w):
        """pending（広い順の色の番号）から次に塗る色を選んで外す。広さが先頭の NEAR_SIZE 倍までの色のうち、今の筆先に一番近い
        画素を持つ色を選ぶ。前は広さが同じ色を番号の順に選び、筆先と関係なく絵の端から端へ往復した（#448）。目の所の組
        （eye_from より大きい番号）は、決まった順（白目から光まで）のまま"""
        import numpy as np
        head = pending[0]
        here = self._tip if self._tip is not None else self._lifted_at
        if not self.near_group or here is None or head >= eye_from:
            return pending.pop(0)
        band = []
        for i, g in enumerate(pending):
            if g >= eye_from or sizes[g] < self.NEAR_SIZE * sizes[head]:
                break
            band.append(i)
        if len(band) < 2:
            return pending.pop(0)
        tx, ty = here[:2]
        best, best_d = band[0], None
        for i in band:
            idx = where[pending[i]]
            idx = idx[self._left.ravel()[idx]]
            if not len(idx):
                continue
            ys, xs = np.divmod(idx, w)
            d = float(((xs - tx) ** 2 + (ys - ty) ** 2).min())
            if best_d is None or d < best_d:
                best, best_d = i, d
        return pending.pop(best)

    def _edge_strips(self, key, seeds, strips, box, g):
        """色 g を塗り終えた所の縁に接する、別の色の細い筋（色と色の境目のぼけ。_thin_strips）を、筋の色ごとに筆を替えて細い筆で
        なぞる。前はこの筋を色 g の筆が一緒に置き、1 コマに 2 色が現れた（#436）。筋の色の番まで待たせると、塗った面と面の間に
        前の絵のままの線が残る（#309）ので、塗り終えた面の縁を、その場で 1 色ずつ仕上げる"""
        import numpy as np
        from atelier.paint.stroke_marks import dilate
        y0, y1, x0, x1 = box
        near = np.zeros_like(self._left)
        near[y0:y1, x0:x1] = dilate(key[y0:y1, x0:x1] == g, 2) & strips[y0:y1, x0:x1] & self._left[y0:y1, x0:x1]
        near &= key != g
        # 筋のうち、向こう側の面ももう塗った所（塗った面と面の間に挟まれて線に見える所）だけ。向こう側がまだ塗っていない筋は、
        # 向こう側の面を塗り終えたときか、筋の色の番に塗る（全部の筋をその場でなぞると、筋のかけらごとに筆を上げて移り、
        # 570×700 の影で筆を上げて移る道のりが 4 倍になった）
        painted = ~self._left & ~strips & (key >= 0) & (key != g)
        near &= dilate(painted, 2)
        if not near.any():
            return
        hues = np.unique(key[near])
        while len(hues):
            # 今の筆の位置に近い筋の色から
            here = self._where()
            if here is None:
                h = int(hues[0])
            else:
                def gap_to(c):
                    ys, xs = np.nonzero(near & (key == c))
                    return float(((xs - here[0]) ** 2 + (ys - here[1]) ** 2).min()) if len(ys) else float("inf")
                h = int(min(hues, key=gap_to))
            hues = hues[hues != h]
            rest = near & (key == h) & self._left
            if rest.any():
                yield from self._lift()
                self._fit = None
                yield from self._sweep(rest, tuple(int(v) for v in seeds[h]), 1.0)

    def speck_radius(self):
        """残りのかけらをなぞる筆の半径。太い筆の 2 分の 1 で、1.5〜3 画素（私の推測）"""
        return max(1.5, min(3.0, self.radius / 2.0))

    def _sweep(self, mask, color, radius=.75, travel=None):
        """mask の残りの画素（どれも同じ色 color の画素）を、今の筆先から近いかけらから順に、細い筆で続けてなぞって埋める（最後の筆）。
        かけら（筆の半径ほどの内で続く残りの画素）の中は筆を上げずに運び、通った所の画素だけを置く。離れたかけらへは筆を上げて移る。
        前は残りの画素を 1 画素ずつ別の筆で置き、3 画素ごとに 1 コマにしたので、離れた所に点が 1 つずつ現れた（#433）
        travel（この色の形。絵全体の大きさ）があれば、次のかけらまでの道がその中だけを通るときは筆を上げずに滑らせて移る
        （同じ色の面の上の移り。上げると、縁の小さなかけらごとに点のような短い筆に切れた）"""
        import numpy as np
        ys, xs = np.nonzero(mask & self._left)
        if not len(ys):
            return
        yield from self.flush()
        fit, self._fit = self._fit, (np.zeros(mask.shape, np.float64), (0, 0))
        self.stage = "gap"
        self.color = color
        join = max(2, int(math.ceil(2 * radius)))

        def room(x, y):
            if fit is None:
                return 1.0
            depth, (oy, ox) = fit
            if not (0 <= y - oy < depth.shape[0] and 0 <= x - ox < depth.shape[1]):
                return 1.0
            return math.floor((float(depth[y - oy, x - ox]) - .05) * 10) / 10
        try:
            pieces = self._shapes(mask & self._left, join)
            while pieces:
                here = self._where()
                j = 0 if here is None else min(range(len(pieces)), key=lambda i: math.dist(here, pieces[i][1]))
                piece, _ = pieces.pop(j)
                py, px = np.nonzero(piece & mask & self._left)
                if not len(py):
                    continue
                path = _walk_nearest(px, py, self._tip)
                if self._tip is not None and math.dist(self._tip, path[0]) > join + 1:
                    # 同じ色の面の上だけを通り、太い筆の半径の 8 倍（私の推測）までの移りは上げない。遠い移りまで付けたまま運ぶと、
                    # 描く速さで運ぶ道のりが増え、筆を上げて速く移るより遅くなった
                    if travel is not None and math.dist(self._tip, path[0]) <= 8 * self.radius \
                            and _inside_path(travel, self._tip, path[0]):
                        if self.slide_visible:
                            yield from self._slide(path[0], 2 * max(1.5, radius), radius)
                    else:
                        yield from self.flush()
                        self._raise_brush()
                        yield None
                last = path[0] if self._tip is None else self._tip
                for x, y in path:
                    if not self._left[y, x]:
                        continue
                    # 前の点からこの点まで筆を付けたまま運ぶ（通った所の残りの画素だけを置く）。筆の太さは、この点での形
                    # （この色の筆の太さを決める形。_paint の _fit）に収まる太さまでにし、1 画素の点の筆（半径 1 より細い筆）にはしない
                    size = max(1.0, min(radius, room(x, y)))
                    if (yield from self._sweep_dab(last, (x, y), size, mask, radius)):
                        self._held = (x, y, size)
                        if self._tip is None or math.dist(self._tip, (x, y)) >= max(2.0, radius):
                            yield from self.flush()
                    last = (x, y)
                yield from self.flush()
        finally:
            self._fit = fit   # 同じ色の次の形は、その色の近さで塗る

    def _sweep_dab(self, start, end, size, mask, radius):
        """_sweep の 1 区切り（start から end へ筆を付けたまま運ぶ）。区切りが太い筆の半径の半分より長ければ、その長さごとに
        分けて置き、分けた所ごとに筆先を見せる（置いた所は描く速さ、置く画素の無い所は運ぶ速さで、窓が進める）。置く画素は
        分けないときと同じ（筆の丸の通る所の和は同じ）。前は塗り終えた所を通って次の残りまでの 15〜55 画素を 1 区切りにし、
        区切りの画素が一度に現れてから、その道のりの分だけ画面が止まった（336×416 の影で 3.4 秒、B-387）。置いたら True"""
        piece = max(2.0, self.radius * 0.5)
        n = max(1, math.ceil(math.dist(start, end) / piece))
        if n == 1:
            return self._dab(start, end, size, mask, (0, 0))
        placed = False
        a = start
        for q in range(1, n + 1):
            b = end if q == n else (start[0] + (end[0] - start[0]) * q / n, start[1] + (end[1] - start[1]) * q / n)
            if self._dab(a, b, size, mask, (0, 0)):
                placed = True
                if q < n:
                    self._held = (*b, size)
                    if self._tip is None or math.dist(self._tip, b) >= max(2.0, radius):
                        yield from self.flush()
            elif q < n and self._tip is not None and math.dist(self._tip, b) >= max(2.0, min(radius, size)):
                # 筆の太さは、ここで運ぶ筆（size）で測る。色の筆の太さ（radius）で測ると、細くした筆が塗り終えた所を通る間、
                # 筆先を見せないまま 4 画素先に色が出た（B-546）
                yield from self.flush()
                self._tip, self._glide = b, None
                yield (*b, size)
            a = b
        return placed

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
        while not self._ready.wait(self._ready_wait):
            self.waiting = True
            yield None
        self.waiting = False
        if "error" in self._grouped:
            raise self._grouped["error"]
        key, seeds, order, strips = self._grouped["value"]
        r = self.radius
        h, w = key.shape
        pending = list(order)
        eye_from = self._grouped.get("eye_from", len(seeds))
        sizes = np.bincount(key[key >= 0], minlength=len(seeds))
        flat = key.ravel()
        by = np.argsort(flat, kind="stable")
        cuts = np.searchsorted(flat[by], np.arange(len(seeds) + 1))
        where = [by[cuts[g]:cuts[g + 1]] for g in range(len(seeds))]   # 色ごとの画素の平らな番号
        while pending:
            g = self._next_group(pending, where, sizes, eye_from, w)
            ys, xs = np.nonzero(key == g)
            if not self._left[ys, xs].any():
                continue
            # 色を替えるときは筆を上げる（筆を洗って次の色を付ける。前の色の筆と次の色の筆を同じコマに出さない。#436）
            if self.near_group:
                yield from self._lift()
            # 色の箱を、縁に届く分だけ広げる
            m = self.box_margin
            y0, y1 = max(0, int(ys.min()) - m), min(h, int(ys.max()) + 1 + m)
            x0, x1 = max(0, int(xs.min()) - m), min(w, int(xs.max()) + 1 + m)
            mine = key[y0:y1, x0:x1] == g
            if not (mine & self._left[y0:y1, x0:x1]).any():
                continue   # 前の色の筆が、境目の筋として全部置いた
            # この色の筆が置くのは、この色の画素だけ。前はこの色に 2 画素の内で接する別の色の細い筋（色の境目のぼけ）も同じ筆で
            # 置き、筆の色と違う色が同じコマに現れた（#436）。筋は、その色の番にその色の筆で塗る
            allow = mine
            # 形の中の各画素から形の外までの距離。筆の丸はその手前まで（筆の丸が形の中に収まる太さ。細い所は細い筆、
            # 広い所でも self.radius まで）。前は形の幅によらず極太の筆の跡を見せ、形からはみ出して塗っているように見えた
            # 筆の太さを決める形は、この色の画素の間の細い隙間を埋めた形（_solid。模型の絵の塗りは、粒やぼけで同じ色の
            # 面に別の色の点が散り、点ごとに筆が 1 画素まで細った）。置くのは前と同じくこの色の画素だけなので、隣の色は塗らない。
            # 埋めた所の半分以上がこの色の画素の時だけ（散った点の面）。まばらな色（細い影やハイライトの筋）は、埋めると筆が何も置かない
            # 所を運ぶ道のりが増えた（570×700 の影で、いつも埋めると 66,280 → 75,042 画素）
            solid = self._solid(key, g, (y0, y1, x0, x1))
            self._fit = (_inner_depth(solid, max(mine.shape)), (y0, x0))
            color = tuple(int(v) for v in seeds[g])
            todo = mine & self._left[y0:y1, x0:x1]
            shapes = self._shapes(todo, r)
            while shapes:
                here = self._where()
                j = 0 if here is None else min(range(len(shapes)), key=lambda i: math.dist(
                    here, (shapes[i][1][0] + x0, shapes[i][1][1] + y0)))
                region, _ = shapes.pop(j)
                rr, gap = r, False
                while True:
                    todo = region & mine & self._left[y0:y1, x0:x1]
                    if not todo.any():
                        break
                    if gap and self.speck_sweep:
                        # 太い筆の残り（散った点と細い隙間）は、1 画素の筆で 1 点ずつ打たず、残りのかけらを筆を付けたまま
                        # 続けてなぞる（_sweep。置くのはこの色の画素だけ）。前は 1 画素の筆の区切りが残りの画素の数だけ並び
                        # （570×700 の塗りで 1,130 区切り）、点が 1 つずつ現れた（#433）
                        full = np.zeros_like(self._left)
                        full[y0:y1, x0:x1] = region & mine
                        travel = np.zeros_like(self._left)
                        travel[y0:y1, x0:x1] = mine
                        yield from self._sweep(full, color, self.speck_radius(), travel)
                        break
                    # 筆の幅で届かなかった隙間は、その形を離れる前に細い筆で埋める（色の全部の形を塗ってから隙間を巡り直すと、
                    # 絵じゅうを跳び回った）
                    parts = self._shapes(todo, rr) if gap else [(region, (0.0, 0.0))]
                    while parts:
                        here = self._where()
                        j = 0 if here is None else min(range(len(parts)), key=lambda i: math.dist(
                            here, (parts[i][1][0] + x0, parts[i][1][1] + y0)))
                        part, _ = parts.pop(j)
                        yield from self._paint_shape(part, allow, (y0, x0), rr, color, gap, todo)
                    left = int((region & mine & self._left[y0:y1, x0:x1]).sum())
                    if gap and rr == 0 and left and left >= int(todo.sum()):
                        # 一番細い筆でも進まない画素は、最後の筆で 1 画素ずつ埋める（同じ所を回り続けない）
                        if self.sweep_left:
                            full = np.zeros_like(self._left)
                            full[y0:y1, x0:x1] = region & mine
                            yield from self._sweep(full, color)
                        break
                    rr, gap = (max(0, rr // 3) if rr > 1 else 0), True
            if self.near_group:
                yield from self._edge_strips(key, seeds, strips, (y0, y1, x0, x1), g)
        if self.sweep_left and self._left.any():
            # どの色の筆でも残った画素。最後の筆で 1 色ずつ埋め、最後のコマを採用した絵とそろえる（1 つの筆で別の色を置かない。#436）
            for g in order:
                rest = (key == g) & self._left
                if rest.any():
                    yield from self._lift()
                    self._fit = None   # 形の近さは無い（どの形にも収まる 1 画素の太さで続けてなぞる）
                    yield from self._sweep(rest, tuple(int(v) for v in seeds[g]), 1.0)
            if self._left.any():
                # 色の番号の無い残り（無いはずの物。あれば画素ごとの色で埋めて、最後の絵をそろえる）
                for y, x in zip(*np.nonzero(self._left)):
                    if self._left[y, x]:
                        yield from self._lift()
                        self._fit = None
                        yield from self._sweep(self._left & (self._goal == self._goal[y, x]).all(axis=2),
                                               tuple(int(v) for v in self._goal[y, x]), 1.0)
        yield from self.flush()
        if self._tip is not None:
            self._raise_brush()
            yield None


def _thin_strips(key):
    """色の番号の表（key。変わらない画素は -1）のうち、細い筋になった色の画素（幅 4 画素まで）。色と色の境目のぼけと、
    線のまわりのぼけが、別の色として分かれた画素がこれになる。広い面の縁の画素は、2 画素の内に面の奥（縁から 3 画素より奥）の
    画素があるので入らない"""
    import numpy as np
    from atelier.paint.stroke_marks import dilate
    h, w = key.shape

    def inner(mask):
        p = np.pad(mask, 1)
        out = mask.copy()
        for dy in range(3):
            for dx in range(3):
                out &= p[dy:dy + h, dx:dx + w]
        return out

    p = np.pad(key, 1, constant_values=-2)
    same = np.ones((h, w), bool)
    for dy in range(3):
        for dx in range(3):
            same &= p[dy:dy + h, dx:dx + w] == key
    deep = inner(same & (key >= 0))   # 縁から 3 画素より奥（同じ色の 5×5 の真ん中）
    return (key >= 0) & ~dilate(deep, 2)


def _inner_depth(mask, most):
    """mask の各画素から mask の外の一番近い画素までの距離（外は 0）。半径が距離より小さい丸は、形の外の画素の真ん中を含まない。
    scipy があればユークリッドの距離。無ければ正方形で細らせた回数（ユークリッドより小さいか同じ。most で打ち切る）。
    正方形の近さで帯を作ると、斜めの所で帯と帯の間が空き、細い筆の描き直しが何百回も続いた"""
    import numpy as np
    try:
        from scipy.ndimage import distance_transform_edt
    except ImportError:
        from atelier.paint.stroke_marks import erode
        depth = np.zeros(mask.shape, np.float64)
        inner = np.pad(mask, 1)
        for _ in range(int(most)):
            if not inner.any():
                break
            depth += inner[1:-1, 1:-1]
            inner = erode(inner, 1)
        return depth
    return distance_transform_edt(np.pad(mask, 1))[1:-1, 1:-1]


def _stroke_across(point, region, origin, rr):
    """離れた 1 点の筆を、その所の形の長い向きに沿った、筆の幅の 2 倍ほどの 1 本にする（形の中の、ほかの筆から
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


WALK_CELL = 8   # _walk_nearest の升の一辺（画素）


def _walk_nearest(xs, ys, start):
    """点の表を、start（無ければ最初の点）から、まだ通っていない一番近い点へ順にたどる並びにする。

    距離が同じ点が並んだら、表の前の方の点を選ぶ（numpy の argmin と同じ）。前は 1 歩ごとに残りの点を全部測り直し
    （点の数の 2 乗）、実寸（832×1216）の Plus の仕上げで、縁の画素を 1 つずつ並べた数万点の帯が 1 本に数十秒から
    数分かかった。裏の塗りが表示に追いつかず、筆を上げたまま 17 分止まった。いまは点を升に分け、今の所の升から外へ
    升の輪を広げて探し、見つけた点より近い点が残りの升に無いと分かった所で止める。選ぶ点と順は前と 1 点も変わらない"""
    import numpy as np
    px = np.asarray(xs, np.float64).reshape(-1)
    py = np.asarray(ys, np.float64).reshape(-1)
    n = len(px)
    if not n:
        return []
    fx, fy = px.tolist(), py.tolist()
    cx = np.floor(px / WALK_CELL).astype(np.int64).tolist()
    cy = np.floor(py / WALK_CELL).astype(np.int64).tolist()
    cells = {}
    for i in range(n):
        cells.setdefault((cx[i], cy[i]), []).append(i)   # 升の中は表の順（番号の小さい順）
    left = np.ones(n, bool)
    out = []
    at = None if start is None else (float(start[0]), float(start[1]))
    for done in range(n):
        j = 0 if at is None else _nearest_left(at, cells, fx, fy, left, n - done, px, py)
        left[j] = False
        bucket = cells[(cx[j], cy[j])]
        bucket.remove(j)
        if not bucket:
            del cells[(cx[j], cy[j])]
        at = (fx[j], fy[j])
        out.append((int(fx[j]), int(fy[j])))
    return out


def _nearest_left(at, cells, fx, fy, left, remaining, px, py):
    """_walk_nearest の 1 歩。at から一番近い残りの点の番号（同じ距離なら番号の小さい点）"""
    ax, ay = at
    acx, acy = math.floor(ax / WALK_CELL), math.floor(ay / WALK_CELL)
    best = best_d = None
    scanned = r = 0
    while True:
        if r == 0:
            ring = ((acx, acy),)
        else:
            ring = [(acx + d, acy - r) for d in range(-r, r + 1)] + [(acx + d, acy + r) for d in range(-r, r + 1)] \
                + [(acx - r, acy + d) for d in range(1 - r, r)] + [(acx + r, acy + d) for d in range(1 - r, r)]
        for key in ring:
            for i in cells.get(key, ()):
                dx, dy = fx[i] - ax, fy[i] - ay
                d = dx * dx + dy * dy   # numpy の (pts - at) ** 2 の和と同じ丸め
                if best_d is None or d < best_d or (d == best_d and i < best):
                    best, best_d = i, d
        # 輪 r までを見た。まだ見ていない升の点は、at から r 升分（r * WALK_CELL 画素）より離れている
        if best_d is not None and best_d < (r * WALK_CELL) ** 2:
            return best
        scanned += len(ring)
        if scanned > remaining + len(cells) + 64:
            # 残りが遠くにしか無い（升の輪が空のまま広がる）。残りの点を全部測る方が速い（前と同じ測り方）
            import numpy as np
            idx = np.flatnonzero(left)
            dist = (px[idx] - ax) ** 2 + (py[idx] - ay) ** 2
            return int(idx[int(np.argmin(dist))])
        r += 1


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
        radius = max(3, round(max(w,h)/260))
        step = max(2, min(14, distance / max(1, frames - len(paths))))
        # 筆の道のりで進める再生（窓の Player._paced_step）では、1 区切り（筆が置いてから見せる所）を筆の半径までにし、次の筆で
        # 越えるなら先に見せる。1 区切りの画素は一度に現れるので、前の 14 画素まで（越えてから見せるので最大でその 2 倍ほど）の
        # 区切りは、336×416 のペン（1 コマに 6 画素ほど）で、まとめて描いたあと 1〜2 コマ絵が止まった（B-387）。
        # 1 コマに 1 区切りで見せる再生は、前のとおり frames コマに収まる区切り
        paced = self.pace_px_s is not None
        if paced:
            step = min(step, radius)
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
                    span=math.dist(start,end)
                    if paced and changed and travel+span>step:
                        count+=1
                        yield *start,radius
                        travel,changed=0.,False
                    changed=self._dab(start,end,radius) or changed
                    travel+=span
                    start=end
                    if not paced and travel>=step and changed:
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
        # 描き終えたら、ここで終える。前は frames（45）コマに届くまで、絵も筆も変わらないコマを出し続けて次の工程を待たせた
