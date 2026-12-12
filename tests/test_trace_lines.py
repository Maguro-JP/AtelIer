"""Pro の線画が、描き終わりの参照の絵（模型の絵）の輪郭と中の線を 1 本ずつなぞっているかを測る。

利用者の指摘（2026-12-12）: 「Pro の線画、せめてなぞってでも描けよ」。前の線画はアタリの近くに乗る長い線だけを残し、
顔・髪・服のしわと体の下半分が消えた（facebox-fox で再現率 0.436、適合率 0.824）。
library の本物の絵を土台にして Pro を線画まで 1 回流し（模型は呼ばない）、窓へ渡る線画の絵を
参照の絵の線（atelier/ai/trace_lines.source）と比べる。再現率は正解の線のうち線画の線から 2 画素の内にある割合、
適合率は線画の線のうち正解の線から 2 画素の内にある割合。どちらも 0.85 以上。"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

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
        # 線画の影（ペンの斜線、ink_shadow）は線画と同じ工程・同じレイヤーに描く決まり。影は参照の絵の線ではないので、
        # なぞりの数は輪郭と形の線のストロークだけで測る（影まで入れると、狐の子の適合率が 0.749 になる）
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
        self.check(FOX, "a fox girl, full body", 512, 150)   # 直す前 206 本、直した後 213 本

    def test_standing_girl_line_art_follows_the_picture(self):
        """立った人物: 再現率・適合率 0.85 以上（直す前 0.714・0.960）"""
        self.check(FEMALE, "a girl standing, full body", 384, 40)   # 直す前 30 本、直した後 49 本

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

        img = shown["線画"][0]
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


if __name__ == "__main__":
    unittest.main()
