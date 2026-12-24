"""アタリの線を、今の絵に合う 1 組にそろえる窓の口。足りない線を引き終えてから、要らなくなった線を隠す。

アタリの線は、裏で直した元の絵に合わせて何度か替わり、引いている途中で止めて続けることもある。何が引けているかを、届いた絵の
順番や直しのレイヤーの有無で決めると、筆を途中で切った回に、手の線が無いまま引き終えたとみた。レイヤーに見えている画素で決める。
替わる前の線を先に隠すと、新しい線を引く前に筆を切った回に、どちらの線も見えなくなる。隠すのは、引き終えたあとにする。
引き終えて前の線を隠したら、直しのレイヤーは「アタリ」にまとめる。残すと、手を直すたびにレイヤーの欄に 1 枚ずつ増えた。
"""
from __future__ import annotations

NEAR = 2          # 線の点からこの画素までに描いた画素があれば、引けているとみる（筆の揺れと、紙の目で抜ける所。私の推測）
STRANGE = 28      # 線の色からこれを超えて離れた色の画素は、筆が置いた物でないとみる（0〜255。薄い画素は丸めの分を足す。私の推測）
OVERLAPS = (0.3, 0.4, 0.5, 0.6, 0.7, 0.85, 1.0, 1.2, 1.4, 1.7, 2.0, 2.5, 3.0, 4.0)
# ↑ 線の色を何回掛けた濃さまでを、同じ色鉛筆とみるか。35 本の人物を何度も直すと、紙の目の縁で 0.4 回ぶんまで薄く、交わる所で 1.7 回
#   ぶんまで濃くなり、間を空けて比べると筆の線を利用者の物とみて、前の線が数画素残った
OWN_PIXELS = 40   # 線の通らない所の画素がこの数を超えたら、利用者も描いたとみる（何度も直した人物で、前の線の残りが 15 画素あった。40 は私の推測）
MISS_POINTS = 3   # 1 画素ごとに取った点のうち、引けていない点がこの数までは引けた線とみる（先の細る線の端。私の推測）


def line_key(line: dict):
    """同じ線かを比べる鍵（一時停止の控えを通ると、点の組が tuple から list に替わる）"""
    return (line.get("what"), line.get("tool"), tuple(line.get("color") or ()), round(float(line.get("width") or 0), 2),
            tuple(tuple(round(float(v), 2) for v in p) for p in line["points"]))


class ProAtariLinesMixin:
    def _atari_layers(self, live: dict) -> list:
        """アタリの線を見せているレイヤー（引いたレイヤーと、直しのレイヤー）。下から。
        隠れたレイヤーの線は画面に無いので数えない（数えると、利用者が隠した直しの線を見えているとみて、新しく引いた手の線を隠した）。
        隠してロックした「アタリ」だけは、_tool_prepare と同じく、今までのレイヤーのまま使う"""
        from atelier.paint import pro_layers as pro
        return [live[k] for k in sorted((k for k in live if k == "アタリ" or k.startswith("アタリ（直し")), key=pro.rank)
                if live[k].visible or (k == "アタリ" and live[k].locked)]

    def _atari_seen(self, layers):
        """layers のどれかに見えている画素（マスクで隠した所を除く bool の配列）"""
        import numpy as np
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        from atelier.paint import layer_mask
        w, h = self.canvas.size_px()
        seen = np.zeros((h, w), bool)
        for layer in layers:
            seen |= np.asarray(qimage_to_pil_rgba(layer_mask.baked(layer)))[..., 3] > 0
        return seen

    def _atari_strange(self, layer, lines):
        """layer のうち、アタリの筆が置いた色でない画素（利用者が描き足した物。bool の配列）。色を知る線が無ければ、どれも選ばない"""
        import numpy as np
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        got = np.asarray(qimage_to_pil_rgba(layer.image))
        out = got[..., 3] > 0
        colors = {tuple(x["color"][:3]) for x in lines if x.get("color")}
        if not colors:
            return np.zeros_like(out)
        ink = got[out].astype(np.int16)   # 描いた画素だけを見る（実寸の絵の全部の画素を比べると、画面が止まる）
        shades = [255.0 * (np.array(c, np.float64) / 255.0) ** n for c in colors for n in OVERLAPS]
        off = np.min([np.abs(ink[:, :3] - x.astype(np.int16)).max(axis=1) for x in shades], axis=0)
        out[out] = off > STRANGE + 512 // ink[:, 3]   # 薄い画素の色は、透明度を掛けて持つ間の丸めで揺れる
        return out

    def _atari_ink(self, img):
        """手本の絵 img の、線の画素（キャンバスの大きさの bool の配列）"""
        import numpy as np
        from PIL import Image
        from atelier.paint import pro_layers as pro
        size = self.canvas.size_px()
        pic = pro.fit(img, size)
        page = Image.new("RGB", size, "white")
        page.paste(pic, (0, 0), pic if pic.mode == "RGBA" else None)
        return np.asarray(page).min(axis=2) < 250

    def _atari_area(self, lines, img_size, grow: int = 0):
        """lines の筆の幅（と、その外の grow 画素）が通る所（キャンバスの大きさの bool の配列）。画面のスレッドで求めるので、
        紙の目の付いた線を描き直さず、折れ線で求める（実寸の 35 本を描き直すと、1 回 0.4 秒かかった）"""
        import numpy as np
        from PIL import Image, ImageDraw
        w, h = self.canvas.size_px()
        k = min(w / img_size[0], h / img_size[1])
        page = Image.new("1", (w, h), 0)
        pen = ImageDraw.Draw(page)
        for line in lines:
            ys, xs = self._atari_points(line, img_size)
            r = max(0.5, float(line.get("width") or 1.0) * k / 2.0) + grow
            for x, y in set(zip(xs.tolist(), ys.tolist())):
                pen.ellipse((x - r, y - r, x + r, y + r), fill=1)
        return np.asarray(page, bool)

    def _atari_points(self, line, img_size):
        """線をキャンバスの画素ごとにたどった点の番号 (ys, xs)。キャンバスの外の点は除く"""
        import numpy as np
        w, h = self.canvas.size_px()
        k = min(w / img_size[0], h / img_size[1])   # pro.fit・pro.stroke_ops と同じ置き方
        off = ((w - round(img_size[0] * k)) / 2.0, (h - round(img_size[1] * k)) / 2.0)
        pts = np.asarray([p[:2] for p in line["points"]], np.float64) * k + off
        steps = np.hypot(*np.diff(pts, axis=0).T) if len(pts) > 1 else np.zeros(0)
        at = np.concatenate([[0.0], np.cumsum(steps)])
        go = np.arange(0.0, at[-1] + 1.0) if at[-1] > 0 else np.zeros(1)
        xs, ys = (np.floor(np.interp(go, at, pts[:, i])).astype(int) for i in (0, 1))
        inside = (xs >= 0) & (xs < w) & (ys >= 0) & (ys < h)
        return ys[inside], xs[inside]

    def _atari_held(self, lines, img, layers) -> list:
        """手本の絵 img の線 lines のうち、引き終えて見えている物を [(線, 引いてあるレイヤー, 引いてある線)] で返す。
        測り直しで 1 画素ほど揺れただけの前の線は、今の線として数える（引き直すと 2 重になる）。
        線の太さの半分より離れて動いた線は、画素が近くても別の線とみる（指 1 本の動きは、隣の線の画素と数画素しか違わない）"""
        from atelier.ai import atari_follow
        from atelier.paint.stroke_marks import dilate
        ink = self._atari_ink(img)   # 手本でも見えないほど薄い線の端は、引けていない所に数えない
        wide = dilate(ink, NEAR)
        near = [dilate(self._atari_seen([layer]), NEAR) for layer in layers]
        told = any(layer.lines for layer in layers)
        out = []

        def drawn(line, seen, page):
            ys, xs = self._atari_points(line, img.size)
            return int((page[ys, xs] & ~seen[ys, xs]).sum()) <= min(MISS_POINTS, len(ys) // 4)   # 短い印は、全部が抜けても 3 点に届かない
        for line in lines:
            key = line_key(line)
            for layer, seen in reversed(list(zip(layers, near))):
                was = next((x for x in layer.lines if line_key(x) == key), None)
                like = was or next((x for x in layer.lines if atari_follow.same(x, line)), None)
                if like is None and not told:
                    like = line   # 何を引いたかを知らないレイヤー（記録から戻した絵）は、画素だけで見る
                if like is not None and drawn(like, seen, ink if like is was else wide):
                    out.append((line, layer, like))
                    break
        return out

    def _atari_draw(self, img, tool: str, tag: dict, previous=None, rounds=None):
        """ToolQueue の prepare。アタリの線のうち、まだ引き終えていない線だけを引く。返りは _tool_prepare と同じ（引く線が無ければ None）。
        止めた筆の続きは、その線を引いていたレイヤーに引く。新しい線は直しのレイヤーに引き、引けている線には触らない
        （色鉛筆は薄く重なるので、同じ線をなぞり直すと、そこだけ濃くなる）"""
        import numpy as np
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        from atelier.paint import layer_mask
        lines = [x for x in tag["strokes"] if x.get("points")]
        live = self._run_layers()
        base = live.get("アタリ")
        if base is None or not (base.visible or base.locked):
            got = self._tool_prepare(img, "アタリ", tool, parts_tag=tag, previous=previous, rounds=rounds)
            self._pro_live()["アタリ"].lines = tuple(lines)
            return got
        layers = self._atari_layers(live)
        held = self._atari_held(lines, img, layers)
        rest = [x for x in lines if not any(x is y for y, *_ in held)]
        if not rest:
            return None
        todo = []   # [(続きを引くレイヤー。None は新しい直しのレイヤー, そこに引く線の全部)]
        for layer in layers:
            here = {line_key(x) for x in layer.lines}
            hidden = layer_mask.active(layer)
            hide = None if hidden is None else np.asarray(qimage_to_pil_rgba(hidden))[..., 3] > 0

            def shown(line):
                ys, xs = self._atari_points(line, img.size)
                return hide is None or int(hide[ys, xs].sum()) <= MISS_POINTS
            mine = [x for x in rest if line_key(x) in here and shown(x)]
            if mine:
                todo.append((layer, [x for x in lines if line_key(x) in here and shown(x)]))
                rest = [x for x in rest if not any(x is y for y in mine)]
        if rest:
            todo.append((None, rest))
        self.canvas.snapshot_all()
        self._atari_undo = self.canvas.undo_stack[-1]
        for layer, group in reversed(todo[1:]):
            self._tool_queue().items.appendleft(
                ("アタリ", lambda layer=layer, group=group: self._atari_job(layer, group, img, tool, tag, rounds)))
        return self._atari_job(*todo[0], img, tool, tag, rounds)

    def _atari_job(self, layer, lines, img, tool: str, tag: dict, rounds):
        """layer（None なら新しい直しのレイヤー）に lines を引く頼み（レイヤーの番号, ToolJob）。
        線画・清書の直しと違い、紙の色で覆わない。アタリの下には構図ラフが見えていて、覆うと下のラフの線まで白く欠けた"""
        import numpy as np
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        from atelier.paint import pro_layers as pro
        from atelier.paint import stroke_render, tool_motion
        from atelier.paint.tool_player import ToolJob
        canvas = self.canvas
        live = self._run_layers()
        if layer is None:
            layer = self._tool_mend_layer("アタリ", live)
            layer.opacity = live["アタリ"].opacity
            layer.lines = tuple(lines)
        canvas.rebuild()
        if hasattr(self, "_refresh_layers"):
            self._refresh_layers()
        size = canvas.size_px()
        only = {**tag, "strokes": lines}
        whole = len(lines) == sum(1 for x in tag["strokes"] if x.get("points"))
        sample = img if whole else stroke_render.render(lines, img.size)   # 全部の線の手本は、届いた絵そのもの
        job = ToolJob(pro.fit(sample, size), "line", tool, erase=False,
                      existing=np.asarray(qimage_to_pil_rgba(layer.image)), parts=lambda: pro.tool_parts(only, img.size, size),
                      plan=pro.stroke_ops(only, img.size, size, tool),
                      pace_x=None if rounds is None else tool_motion.stage_speed("アタリ", rounds))
        job.line_x = None if rounds is None else tool_motion.line_ratio("アタリ", rounds)
        return next(i for i, x in enumerate(canvas.layers) if x is layer), job

    def _atari_hide_old(self, img, tag: dict, failed: int):
        """ToolQueue の prepare（描く物は返さない）。今の線を引き終えたあとに、今の線に無い前の線をレイヤーマスクで隠し、直しのレイヤーを
        「アタリ」にまとめる。
        順番待ちの中で筆のあとに置くので、筆を途中で切った回はここへ来ず、前の線は見えたまま残る。
        failed は届いたときの失敗の数。筆が失敗した回は、替わりの線が引けていないので隠さない"""
        import numpy as np
        from PySide6.QtGui import QImage, QPainter
        from atelier.ai import atari_follow
        from atelier.paint import layer_mask
        if len(self._tool_queue().failures) != failed:
            return None
        lines = [x for x in tag["strokes"] if x.get("points")]
        layers = self._atari_layers(self._run_layers())
        gone_tag = [x for x in (tag.get("line_mend") or {}).get("gone", ()) if x.get("points")]
        now = {line_key(x) for x in lines}
        if len(layers) < 2 and not gone_tag and all(line_key(x) in now for layer in layers for x in layer.lines):
            return None   # 初めの線を引いただけの回
        held = self._atari_held(lines, img, layers)
        size, hidden = self.canvas.size_px(), False
        foreign = any(layer.mask is not None and layer.mask.cacheKey() not in getattr(self, "_atari_masks", ()) for layer in layers)
        for layer in layers:
            # このレイヤーに残す線は、今の線と同じ線のうち、上の直しのレイヤーに引き直していない物
            above = [x for x, at, _like in held if at is not layer]
            mine = [x for x in lines if not any(x is y for y in above)]
            keep = [x for x in layer.lines if any(line_key(x) == line_key(y) or atari_follow.same(x, y) for y in mine)]
            old = [x for x in layer.lines if not any(x is y for y in keep)] if layer.lines else gone_tag
            if not old:
                continue
            cover = self._atari_area(old, img.size, 1) & ~self._atari_area(keep if layer.lines else mine, img.size)
            cover &= ~self._atari_strange(layer, [*layer.lines, *lines, *gone_tag])   # 利用者が描き足した物は隠さない
            if not (cover & self._atari_seen([layer])).any():
                continue
            rgba = np.zeros((size[1], size[0], 4), np.uint8)
            rgba[..., 3] = cover * 255
            over = QImage(rgba.tobytes(), size[0], size[1], size[0] * 4, QImage.Format_RGBA8888)
            mask = layer.mask.copy() if layer.mask is not None else layer_mask.reveal_all(*size)
            p = QPainter(mask)
            p.drawImage(0, 0, over)   # マスクが見るのは透明度だけ（_hold_mended と同じ）
            p.end()
            layer.mask = mask
            self._atari_masks = {*getattr(self, "_atari_masks", ()), layer.mask.cacheKey()}
            hidden = True
        if hidden:
            self.canvas.rebuild()
            if hasattr(self, "_refresh_layers"):
                self._refresh_layers()
        if not foreign:
            self._atari_fold(lines, layers, held, img.size, gone_tag)
        return None

    def _atari_fold(self, lines, layers, held, img_size, gone):
        """見えている直しのレイヤーを「アタリ」にまとめる（筆が置いた画素だけを写し、隠した前の線は落とす）。
        利用者が直しのレイヤーに触った（選んだ・名前や濃さやグループを変えた・ロックした・描いた・並びを変えた）ときは、
        まとめずに残す。利用者の付けたマスクがある回は呼ばれない（焼き込むと、利用者が外して戻せなくなる）。
        元に戻すには手を積まない。筆が引いている間に利用者が描いた線の上に積むと、次の「元に戻す」がその線を消さずにまとめだけを戻し、
        工程のレイヤーの覚えも切れて、次の工程が白い紙を足して利用者の絵を隠した"""
        from PySide6.QtGui import QPainter
        from atelier.paint import layer_mask
        canvas = self.canvas
        base = layers[0] if layers else None
        if base is None or base.name != "アタリ" or base.locked or not base.visible:
            return
        now = canvas.layers[canvas.current] if 0 <= canvas.current < len(canvas.layers) else None
        ups = layers[1:]
        live = self._run_layers()
        if any(x is now or x.locked or x.opacity != base.opacity or x.group is not base.group or live.get(x.name) is not x
               for x in ups):
            return
        if base.mask is None and not ups:
            return
        if now is base and canvas.editing_mask() or getattr(canvas, "_hand_down", False):
            return
        steps = self._atari_steps(base, ups)
        if steps is None or any(self._atari_own_under_mask(x, [*x.lines, *lines, *gone], img_size) for x in layers):
            return
        p = QPainter(base.image)
        try:
            hide = layer_mask.active(base)
            if hide is not None:
                p.setCompositionMode(QPainter.CompositionMode_DestinationOut)
                p.drawImage(0, 0, hide)
                p.setCompositionMode(QPainter.CompositionMode_SourceOver)
            for up in ups:
                p.drawImage(0, 0, layer_mask.baked(up))
        finally:
            p.end()
        base.mask = None
        drawn = [like for _x, _at, like in held]
        left = [x for x in lines if not any(x is y for y, *_ in held) and any(line_key(x) == line_key(y) for at in layers for y in at.lines)]
        base.lines = tuple(drawn + left)   # 引き終えていない線も、このレイヤーに続きを引く
        for stack, k, entry in steps:
            stack[k] = entry
        for up in ups:
            self._drop_layer(up)
        if not ups:
            canvas.rebuild()

    def _atari_steps(self, base, ups):
        """ups のレイヤーが無くなったあとの、元に戻す・やり直すの手 [(積んである list, 番号, 新しい手)]。まとめられないときは None。
        1 枚の絵と表示の切り替えはレイヤーの番号で積んであるので、番号を詰める。直しを引き始めたときの並びの手から先は、まとめる前の
        並びへ戻ったあとに使うので、そのまま残す。まとめるレイヤーに描いた手（戻す先が無くなる）と、引き始めたあとに利用者が並びを
        変えた手（その並びにまとめたレイヤーがある）があれば、まとめない"""
        canvas = self.canvas
        gone = [i for i, x in enumerate(canvas.layers) if any(x is y for y in ups)]
        held = {*gone, next(i for i, x in enumerate(canvas.layers) if x is base)}
        out = []
        for stack in (canvas.undo_stack, canvas.redo_stack):
            for k in range(len(stack) - 1, -1, -1):
                entry = stack[k]
                if entry[0] == "all":
                    if stack is canvas.undo_stack and entry is not getattr(self, "_atari_undo", None):
                        return None
                    break
                if entry[0] not in ("one", "vis"):
                    continue
                if entry[1] in held:
                    return None
                low = sum(i < entry[1] for i in gone)
                if low:
                    out.append((stack, k, (entry[0], entry[1] - low, *entry[2:])))
        return out

    def _atari_own_under_mask(self, layer, lines, img_size) -> bool:
        """layer のマスクの下に、利用者が描き足した物があるかもしれないか。まとめるとマスクの下の画素は無くなる。
        線と違う色の画素が隠れているか、線の通らない所にも描いてあれば、描き足したとみる"""
        import numpy as np
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        from atelier.paint import layer_mask
        mask = layer_mask.active(layer)
        if mask is None:
            return False
        ink = np.asarray(qimage_to_pil_rgba(layer.image))[..., 3] > 0
        hide = np.asarray(qimage_to_pil_rgba(mask))[..., 3] > 0
        if not (ink & hide).any():
            return False
        if (self._atari_strange(layer, lines) & hide).any():
            return True
        return int((ink & ~self._atari_area(lines, img_size, NEAR + 2)).sum()) > OWN_PIXELS
