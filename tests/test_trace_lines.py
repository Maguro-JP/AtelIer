"""Pro の線画が、描き終わりの参照の絵（模型の絵）の輪郭と中の線を 1 本ずつなぞっているかを測る。

利用者の指摘（2026-12-12）: 「Pro の線画、せめてなぞってでも描けよ」。前の線画はアタリの近くに乗る長い線だけを残し、
顔・髪・服のしわと体の下半分が消えた（facebox-fox で再現率 0.436、適合率 0.824）。
library の本物の絵を土台にして Pro を線画まで 1 回流し（模型は呼ばない）、窓へ渡る線画の絵を
参照の絵の線（atelier/ai/trace_lines.source）と比べる。再現率は正解の線のうち線画の線から 2 画素の内にある割合、
適合率は線画の線のうち正解の線から 2 画素の内にある割合。どちらも 0.85 以上。"""
import math
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

from atelier.ai import phases, trace_lines  # noqa: E402
from tests import line_layer_measure as lm  # noqa: E402
from tests.test_phase_tools import Clean  # noqa: E402

FOX = ROOT / "library" / "feedback" / "finish" / "2026-11-07" / "facebox" / "facebox-fox-s0.jpg"
FEMALE = ROOT / "library" / "samples" / "people" / "anime-ideal-female.png"


class _Enough(Exception):
    pass


def line_art(path, request, width):
    ref = Image.open(path).convert("RGB")
    ref = ref.resize((width, round(ref.height * width / ref.width)))

    class Painter:
        model = "fake"

        def paint(self, *_a, **_k):
            return ref.copy()

    shown = {}

    def preview(img):
        tag = img.info.get(phases.PHASE_TAG) or {}
        shown.setdefault(tag.get("layer"), (img.copy(), list(tag.get("strokes") or [])))
        if tag.get("phase") == "線画":
            raise _Enough

    with TemporaryDirectory() as folder:
        try:
            phases.draw(Painter(), request, 7, ref.size, Path(folder), checks=Clean, only_draw=True,
                        prefer_quality=True, original_request=request, on_preview=preview)
        except _Enough:
            pass
    assert "線画" in shown, list(shown)
    line_art.shown = shown
    return ref, shown["線画"]


class LineArtTracesThePicture(unittest.TestCase):
    def check(self, path, request, width, strokes_at_least):
        from atelier.paint import stroke_render

        ref, (img, strokes) = line_art(path, request, width)
        # 線画の影・明暗のペンの斜線（線で入れる影）は元絵の線をなぞる物ではないので、なぞりの再現率・適合率からは外して測る
        # （斜線があることは tests/test_shade_layers.py と tests/test_pro_ink_shadow.py が見る）
        strokes = [s for s in strokes if s.get("what") != "線で入れる影"]
        img = stroke_render.render(strokes, img.size)
        got = trace_lines.agreement(img, ref)
        got.update(lm.pieces(img), doubled=lm.doubled(strokes, img.size))
        got["strokes"] = len(strokes)
        self.assertGreater(got["truth"], 1000, got)   # 正解の線が十分にある（測る物がある）
        # 正解の線は参照の絵（模型の絵）から測る。ラフ画とアタリは使わない。線画は数本で終わらず、参照の絵の線を最後まで引く
        self.assertGreaterEqual(got["strokes"], strokes_at_least, got)
        self.assertGreaterEqual(got["recall"], 0.85, got)
        self.assertGreaterEqual(got["precision"], 0.85, got)
        self.assertEqual(got["dots"], 0, got)
        self.assertLessEqual(got["fragments"], 2, got)
        self.assertLessEqual(got["doubled"], 2, got)

    def test_fox_girl_line_art_follows_the_picture(self):
        """着物の狐の子（顔・髪の束・着物のしわ・手・尻尾）: 再現率・適合率 0.85 以上（直す前 0.436・0.824）"""
        # 直す前 206 本、直した後 213 本。目と眉を元の大きさの線にして（B-207）、並んだ 2 本目の 14 本を引かなくなった後は 146 本
        # （再現率 0.873→0.869、適合率 0.970→0.967、二重線 14→0）。本数は「数本で終わらない」ことを見る下限なので、2 本目を引かない分だけ下げた
        self.check(FOX, "a fox girl, full body", 512, 140)

    def test_standing_girl_line_art_follows_the_picture(self):
        """立った人物: 再現率・適合率 0.85 以上（直す前 0.714・0.960）"""
        # 直す前 30 本、直した後 49 本。B-207 の後は 39 本（二重線 4→0、再現率 0.921→0.923、適合率 0.951→0.941）
        self.check(FEMALE, "a girl standing, full body", 384, 36)

    def test_line_art_does_not_trace_the_rough_or_atari(self):
        """ラフ画とアタリは置き場所の目安で、崩れていることもある。線画はその線を引かない。
        参照の絵に線の無い所（参照の絵の色の縁と線の地図から短い辺の 2% より遠い所）で、ラフ画・アタリのストロークの上に線画の墨が無いこと
        （直す前は人物 1 画素、狐の子 8 画素。直した後はどちらも 0）"""
        for path, request, width in ((FEMALE, "a girl standing, full body", 384), (FOX, "a fox girl, full body", 512)):
            with self.subTest(path.name):
                self.not_on_guides(*line_art(path, request, width)[:1], line_art.shown)

    def not_on_guides(self, ref, shown):
        import math

        import numpy as np
        from scipy.ndimage import distance_transform_edt
        from skimage.feature import canny

        from atelier.paint import stroke_render

        # 線画の影・明暗のペンの斜線（線で入れる影）は元絵の暗い面に引く物で、ラフ画の調子の斜線と同じ面に乗る。
        # ラフ画やアタリをなぞった線ではないので、ここでは斜線を除いた線画の線で見る
        img, drawn = shown["線画"]
        img = stroke_render.render([s for s in drawn if s.get("what") != "線で入れる影"], img.size)
        guides = [s for name in ("ラフ画", "アタリ") for s in (shown.get(name) or (None, []))[1]]
        self.assertTrue(guides, list(shown))
        a = np.asarray(ref.convert("RGB"), np.float32) / 255.0
        edges = np.logical_or.reduce([canny(a[..., c], sigma=1.5) for c in range(3)])
        lines = np.asarray(Image.fromarray(trace_lines.source(ref)).resize(ref.size, Image.Resampling.NEAREST))   # 参照の絵の線の地図
        free = distance_transform_edt(~(edges | lines)) > 0.02 * min(ref.size)
        w, h = ref.size
        on = np.zeros((h, w), bool)
        for s in guides:
            pts = [(float(p[0]), float(p[1])) for p in s["points"]]
            for p0, p1 in zip(pts, pts[1:]):
                n = max(1, int(math.dist(p0, p1)))
                for t in range(n + 1):
                    x, y = round(p0[0] + (p1[0] - p0[0]) * t / n), round(p0[1] + (p1[1] - p0[1]) * t / n)
                    if 0 <= x < w and 0 <= y < h:
                        on[y, x] = True
        on &= free
        self.assertGreater(int(on.sum()), 20, "ラフ画とアタリに、参照の絵に線の無い所を通る線がありません（測る物が無い）")
        self.assertEqual(int((lm.ink(img.resize((w, h))) & on).sum()), 0, int(on.sum()))

    def test_measure_tells_a_bare_outline_from_a_traced_line_art(self):
        """物差しが効くこと: 長い線（主の線）だけの絵は再現率が下がり、ずらした線は適合率が下がる"""
        from atelier.ai import stroke_shapes as sh
        from PIL import ImageDraw

        ref = Image.open(FOX).convert("RGB").resize((384, 576))
        paths, major = trace_lines.paths(ref)

        def drawn(chosen, shift=0):
            img = Image.new("RGB", ref.size, "white")
            d = ImageDraw.Draw(img)
            for p in chosen:
                d.line([(x + shift, y + shift) for x, y in sh.densify(p, 1.0)], fill="black", width=2)
            return img

        whole = trace_lines.agreement(drawn(paths), ref)
        self.assertGreaterEqual(whole["recall"], 0.85, whole)
        self.assertLess(trace_lines.agreement(drawn(paths[:max(1, major // 4)]), ref)["recall"], 0.7)
        self.assertLess(trace_lines.agreement(drawn(paths, shift=6), ref)["precision"], 0.6)


def ink_until_clean(path, request, width):
    """Pro を清書まで 1 回流し（模型は呼ばない）、線画と清書のストロークを返す"""
    ref = Image.open(path).convert("RGB")
    if width:
        ref = ref.resize((width, round(ref.height * width / ref.width)))

    class Painter:
        model = "fake"

        def paint(self, *_a, **_k):
            return ref.copy()

    shown = {}

    def preview(img):
        tag = img.info.get(phases.PHASE_TAG) or {}
        shown.setdefault(tag.get("layer"), list(tag.get("strokes") or []))
        if tag.get("layer") == "清書":
            raise _Enough

    with TemporaryDirectory() as folder:
        try:
            phases.draw(Painter(), request, 7, ref.size, Path(folder), checks=Clean, only_draw=True,
                        prefer_quality=True, original_request=request, on_preview=preview)
        except _Enough:
            pass
    assert "線画" in shown and "清書" in shown, list(shown)
    return ref, shown["線画"], shown["清書"]


class CleanInkKeepsTheLineArt(unittest.TestCase):
    """線画は線の太さと色以外ほぼ完成した絵。元絵の線（兜の格子・鍔・髪の 1 本 1 本のような短い線を含む）は線画で引き終え、
    清書（G ペン）は同じ線の太さと色だけを変える。実寸の騎士（832×1216）で、前は清書が線画に無い線を足して形を直していた"""

    def test_knight_line_art_is_already_complete(self):
        from atelier.paint import stroke_render

        ref, line, clean = ink_until_clean(KNIGHT, "a knight standing, full body", 0)
        got_line = trace_lines.agreement(stroke_render.render(line, ref.size), ref)
        got_clean = trace_lines.agreement(stroke_render.render(clean, ref.size), ref)
        numbers = {"線画": (len(line), got_line), "清書": (len(clean), got_clean)}
        self.assertGreaterEqual(got_line["recall"], 0.92, numbers)   # 線画だけで元絵の線がそろう
        self.assertGreaterEqual(got_clean["recall"], got_line["recall"] - 0.01, numbers)   # 清書は線画の線を落とさない
        self.assertGreaterEqual(got_clean["precision"], 0.9, numbers)

    def test_line_art_already_has_the_hair_strands(self):
        """髪の 1 本 1 本（髪の上の短い補足の線）も線画で引き、清書で初めて出る髪の線を残さない"""
        from atelier.ai import hair_strokes

        ref, line, clean = ink_until_clean(FEMALE, "a girl standing, full body", 0)
        hair = hair_strokes.mask(ref, ref.size)
        self.assertIsNotNone(hair)

        def strands(strokes):
            minor = [[p[:2] for p in s["points"]] for s in strokes if s.get("what") == "形の補足"]
            return [p for p, f in zip(minor, hair_strokes.hair_paths(minor, hair)) if f]

        drawn = np.asarray([p[:2] for s in line for p in s["points"]], float)
        self.assertGreater(len(strands(clean)), 0)
        late = [p for p in strands(clean) if np.median([np.hypot(*(drawn - q).T).min() for q in np.asarray(p, float)]) > 3]
        self.assertEqual(late, [], "清書で初めて出た髪の線がある")


def _wobble(points):
    """2 画素おきの向きの変化（曲率）の、隣どうしの差の中央値（度）。なめらかな曲線は 0 に近い"""
    q = np.asarray([p[:2] for p in points], float)
    arc = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(q, axis=0).T))])
    s = np.arange(0, arc[-1], 2.0)
    r = np.stack([np.interp(s, arc, q[:, 0]), np.interp(s, arc, q[:, 1])], 1)
    ang = np.unwrap(np.arctan2(*np.diff(r, axis=0).T[::-1]))
    return float(np.degrees(np.median(np.abs(np.diff(ang, 2)))))


class LineArtIsOneSmoothLine(unittest.TestCase):
    """線画の線は、1 本の輪郭を短いストロークの継ぎ合わせで描かず、切れと並んだ 2 本目を残さず、画素の段で揺れない
    （利用者の指摘「線画はまだ落書きでラフレベル」。実寸の人物 2 枚で、直す前は 739 本・切れ 101 か所・曲率の乱れの
    90 分位 14.7〜18.2 度、直した後は 457 本・切れ 15 か所・4.2〜7.0 度）"""

    def test_broken_line_is_linked_into_one(self):
        # 1 本の曲線を、分かれ目（同じ点）と 6 画素の切れで 3 本に割った物は 1 本につなぐ
        curve = [(100.0 + k, 200.0 + 30 * math.sin(k / 80)) for k in range(240)]
        parts = [curve[:80], curve[79:150], curve[156:]]
        out = trace_lines._link(parts, 10.0)
        self.assertEqual(len(out), 1, [len(p) for p in out])
        self.assertGreater(len(out[0]), 230)

    def test_sharp_corner_is_not_linked(self):
        # 向きが直角に変わる所（別の線の分かれ目）はつながない
        a = [(100.0 + k, 100.0) for k in range(60)]
        b = [(159.0, 100.0 + k) for k in range(60)]
        self.assertEqual(len(trace_lines._link([a, b], 10.0)), 2)

    def test_fit_smooths_pixel_steps_without_leaving_the_line(self):
        rng = np.random.default_rng(5)
        raw = [(float(100 + k), float(round(200 + 25 * math.sin(k / 50) + rng.uniform(-0.8, 0.8)))) for k in range(200)]
        out = trace_lines.fit(raw)
        ref = np.asarray(raw)
        far = max(float(np.hypot(*(ref - p).T).min()) for p in out)
        self.assertLessEqual(far, trace_lines.FIT_KEEP + 0.01)
        self.assertLess(_wobble(out), _wobble(raw) * 0.5, (_wobble(out), _wobble(raw)))
        self.assertEqual(out[0], raw[0])
        self.assertEqual(out[-1], raw[-1])

    def test_only_the_doubled_stretch_is_cut(self):
        # 長い線の 2 画素脇を途中まで並んで走る線は、並んだ所だけを切り、離れた残りは残す
        long_ = [(50.0 + k, 100.0) for k in range(300)]
        side = [(100.0 + k, 102.0) for k in range(100)] + [(199.0 + k, 102.0 + k) for k in range(1, 120)]
        out = trace_lines._trim_doubles([long_, side], (600, 400))
        self.assertEqual(len(out), 2)
        rest = min(out, key=len)
        self.assertTrue(all(y > 102.5 for _, y in rest), rest[:5])   # 並んだ所（y = 102）は残らない
        self.assertGreater(len(rest), 100)                            # 離れた残り（斜めの所）は残る


class LineArtSkipsLightSteps(unittest.TestCase):
    """人の線画は形の輪郭と部位の境を引き、同じ物の中の影と光の境（同じ色相の明るさだけの段）は引かない（影は塗りの工程が
    別のレイヤーに描く）。前は色の境目をそのまま線にし、影の境を塊の形に囲んだ（この絵で影の境の 82% に線が乗った）"""

    def setUp(self):
        from PIL import ImageDraw, ImageFilter

        im = Image.new("RGB", (320, 320), (40, 48, 70))   # 暗い背景
        d = ImageDraw.Draw(im)
        d.ellipse([60, 60, 260, 260], fill=(236, 204, 186))              # 肌の色の丸
        d.chord([60, 60, 260, 260], 300, 120, fill=(212, 170, 156))       # その影（同じ色相で少し暗い）
        d.rectangle([120, 140, 200, 175], fill=(200, 30, 45))             # 色相の違う部位（リボン）
        self.im = im.filter(ImageFilter.GaussianBlur(1.0))

    def share(self, draw):
        """draw で引いた 1 画素の線のうち、線画の道から 3 画素の内にある割合"""
        from PIL import ImageDraw
        from scipy.ndimage import distance_transform_edt

        paths, _ = trace_lines.paths(self.im)
        ink = Image.new("L", self.im.size, 0)
        pen = ImageDraw.Draw(ink)
        for p in paths:
            pen.line(p, fill=255, width=1)
        near = distance_transform_edt(np.asarray(ink) == 0) <= 3
        mark = Image.new("L", self.im.size, 0)
        draw(ImageDraw.Draw(mark))
        mark = np.asarray(mark) > 0
        return float((near & mark).sum() / mark.sum())

    def test_outline_and_part_border_are_drawn(self):
        self.assertGreater(self.share(lambda g: g.ellipse([60, 60, 260, 260], outline=255)), 0.9)
        self.assertGreater(self.share(lambda g: g.rectangle([120, 140, 200, 175], outline=255)), 0.9)

    def test_shadow_border_is_not_drawn(self):
        # 影の境の真ん中の所（丸の縁とリボンから離れた所）。直す前は 0.82
        self.assertLess(self.share(lambda g: g.line([(209, 87), (183, 132)], fill=255)), 0.1)
        self.assertLess(self.share(lambda g: g.line([(137, 183), (111, 228)], fill=255)), 0.1)

    def test_truth_leaves_out_the_shadow_border(self):
        # 正解の線（drawn_truth）も影の境を数えない。影の境を正解に数えると、影を囲む線画ほど再現率が高く出た
        truth = trace_lines.drawn_truth(self.im)
        raw = trace_lines.source(self.im)
        self.assertGreater(raw[87:132, 183:210].sum(), 20)
        self.assertEqual(truth[87:132, 183:210].sum(), 0)


KNIGHT = ROOT / "library" / "feedback" / "baseline" / "2026-10-18" / "knight" / "knight-stand-s5.jpg"


class LineArtIsSteady(unittest.TestCase):
    """線画の線は迷わない: 真っ直ぐな縁は真っ直ぐ、曲がる所はなめらかな弧にし、色の段の縁の波打ちと、照りや色の塊の縁の
    小さな輪を残さない（利用者の指摘「ナメクジが描いた絵」）。波打ちは、線の長さ 100 画素あたりの曲がりの向きの入れ替わりの数
    （trace_lines.wiggle）で測る。騎士の絵（実寸 832×1216）で、直す前は 1.354、色の段の小さな輪は 12 個のうち全部が残った"""

    def test_wavy_straight_edge_becomes_straight(self):
        # 長さ 400 画素の縁が、振れ幅 2 画素・20 画素おきに波打つ。ならすと真っ直ぐになり、端は動かない
        raw = [(100.0 + k, 300.0 + 2.0 * math.sin(k * math.pi / 10)) for k in range(401)]
        out = trace_lines.calm(raw, 832)
        self.assertGreater(trace_lines.wiggle([raw], (832, 1216))["flips_per_100px"], 3.0)
        self.assertEqual(trace_lines.wiggle([out], (832, 1216))["flips_per_100px"], 0.0)
        self.assertLess(max(abs(y - 300.0) for _, y in out), 0.5)
        self.assertEqual(out[0], raw[0])
        self.assertEqual(out[-1], raw[-1])

    def test_corner_stays_sharp(self):
        # 波打つ 2 本の縁が直角に会う角は、ならしても角のまま（角の点が残り、角を丸めない）
        a = [(100.0 + k, 100.0 + 1.5 * math.sin(k / 3)) for k in range(150)]
        b = [(249.0 + 1.5 * math.sin(k / 3), 100.0 + k) for k in range(1, 150)]
        out = trace_lines.calm(a + b, 832)
        self.assertLess(min(math.dist(p, (249.0, 100.0)) for p in out), 2.5)
        self.assertEqual(trace_lines.wiggle([out], (832, 1216))["flips_per_100px"], 0.0)

    def test_highlight_ring_is_not_drawn_but_a_dark_hole_and_an_eye_are(self):
        from PIL import ImageDraw, ImageFilter

        im = Image.new("RGB", (400, 400), (235, 230, 232))   # 明るい背景
        d = ImageDraw.Draw(im)
        d.rectangle([60, 60, 340, 340], fill=(120, 128, 150))       # 鎧の板
        d.ellipse([119, 115, 141, 129], fill=(245, 245, 250))       # 照り（中が明るい小さな塊）
        d.ellipse([236, 203, 264, 221], fill=(15, 15, 20))          # 覗き穴（中が暗い小さな穴）
        d.rectangle([80, 250, 200, 330], fill=(120, 96, 86))        # 肌の色の所
        d.ellipse([129, 281, 151, 295], fill=(250, 250, 250))       # 白目（中が明るいが、色味が肌と違う）
        im = im.filter(ImageFilter.GaussianBlur(1.0))
        paths, _ = trace_lines.paths(im)

        def around(cx, cy):
            return [p for p in paths if all(abs(x - cx) < 30 and abs(y - cy) < 22 for x, y in p)]
        self.assertEqual(around(130, 122), [])
        self.assertTrue(around(250, 212))
        self.assertTrue(around(140, 288))   # 照りと同じく中が明るい白目は、色味が違うので描く

    @staticmethod
    def _middle(ref, points):
        """端と端を結んだ輪の中の色（中央値）"""
        from PIL import ImageDraw
        mask = Image.new("1", ref.size)
        ImageDraw.Draw(mask).polygon([tuple(q[:2]) for q in points], fill=1)
        return np.median(np.asarray(ref, float)[np.asarray(mask)], 0)

    def test_knight_lines_are_steady(self):
        """騎士の絵: 波打ち 0.9 以下（直す前 1.354）、色の段の小さな輪 0（直す前は 12 個の輪を全部描いた）、
        正解の線の再現率 0.80 以上（直す前 0.824）"""
        from PIL import ImageDraw

        ref = Image.open(KNIGHT).convert("RGB")
        paths, _ = trace_lines.paths(ref)
        got = trace_lines.wiggle(paths, ref.size)
        self.assertLessEqual(got["flips_per_100px"], 0.9, got)
        u = min(ref.size)
        loops = [p for p in paths if trace_lines._loop(p, sum(math.dist(a, b) for a, b in zip(p, p[1:])), u)]
        # 中が背景の色の輪は、鎧の板の間の切れ込みで、体の外の輪郭（スカートの裾の先と同じで、線画に要る。B-729）
        paper = np.median(np.asarray(ref.crop((0, 200, 40, 500)), float).reshape(-1, 3), 0)
        self.assertEqual([p[0] for p in loops if trace_lines._color_step(ref, p)
                          and np.abs(self._middle(ref, p) - paper).max() > 12], [])
        img = Image.new("RGB", ref.size, "white")
        d = ImageDraw.Draw(img)
        for p in paths:
            d.line(p, fill="black", width=2)
        self.assertGreaterEqual(trace_lines.agreement(img, ref)["recall"], 0.80)


if __name__ == "__main__":
    unittest.main()
