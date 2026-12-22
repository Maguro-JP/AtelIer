"""Pro の清書・線画の直しの回（線の消えた直しの絵が届く回）を、実寸で描いて数える試験（B-473）。

直しのレイヤー（atelier/paint/line_mend_job.py）は、手本の絵からなぞった初めの線を 1 回引くだけで終えていた。なぞる道は升
（実寸で 4 画素）の重心をつなぐので、実寸の太い線は細く切れ切れになり、消えた線は片側の縁が覆われずに残った。160×160 の試験
（tests/test_pro_line_mend_on_canvas.py）では線が升より細く、この崩れは出なかった。
直したあとは、描く側のストロークを、直した所を通る所だけ、その太さと筆圧のまま引く。覆い残した線は進みが止まるまで覆い直し、
清書の直しは、見えている線が手本に足りない所を描き足す。

手本は、剣士の絵（tests/fixtures）からなぞった道を、描く側の筆（scene_strokes）で引いた清書と線画。直しの絵は、線の 7 本に 1 本を
除き（消えた線）、その次の 1 本をずらした物（描き直した線）。窓の道具の立て方（_tool_prepare）で、1 回目の絵と直しの絵を続けて描く。
"""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))

from tests import fast_mode  # noqa: E402
fast_mode.use()   # 見るのは描き終わりの線で、速さではない

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402
from scipy import ndimage  # noqa: E402

from atelier.bench.hires_bench import FakePainter, lum_of  # noqa: E402

# 直した所の線の内側（暗い画素の縁の 1 画素を除いた所）に、紙が残ってよい割合。
# 直す前は清書が 39.6%（832×1216）と 28.1%（1024×1536）、線画が 61.9%。直したあとは 0.0%・0.0%・0.5%
INNER_MOST = 0.02
# 直した所の手本の暗い画素のうち、見えなくてよい割合（筆の縁の濃さの違いで出る分。私の推測）。
# 直す前は清書が 45.4% と 32.4%、線画が 34.8%。直したあとは 2.0%・0.9%・0.3%
MISSING_MOST = 0.06
# 直した所で、手本の線から 2 画素より離れた暗い画素（覆い残した消えた線）の数。2 画素四方の点より小さければ見えないとみる（私の推測）。
# 直す前は清書が 78 と 232、線画が 113。直したあとはどれも 0
LEFT_MOST = 4
FAR = 8   # 直した所からこれより離れた所は、筆の縁も届かない（G ペンの一番太い線の半分より広い）。1 画素も変えない


def stage_strokes(size, stage):
    """工程の絵を描く側のストローク（清書は G ペンと細いペン、線画は太さのそろった細いペン）"""
    from atelier.ai import scene_strokes, trace_lines
    raw = FakePainter()._picture(size)
    paths, major = trace_lines.paths(raw)
    blank = Image.new("RGB", size, "white")
    if stage == "清書":
        return scene_strokes.ink(blank, paths, "gpen", major_count=major, reference=raw)
    return scene_strokes.ink(blank, paths, "pen", major_count=major, even=True)


def mended(strokes, tool):
    """直しの絵のストローク。tool の線の 7 本に 1 本を除き、その次の 1 本を右下へ (6, 4) 画素ずらす"""
    mine = [i for i, s in enumerate(strokes) if s.get("tool") == tool]
    drop, move = set(mine[2::7]), set(mine[3::7])
    out = []
    for i, s in enumerate(strokes):
        if i in drop:
            continue
        if i in move:
            s = dict(s, points=[(x + 6.0, y + 4.0, *rest) for x, y, *rest in s["points"]])
        out.append(s)
    return out


class ProLineMendRealSizeTest(unittest.TestCase):
    def play(self, win, canvas, img, stage, tool, tag, previous, rounds):
        from atelier.app.window.image_convert import qimage_to_pil
        from atelier.paint import tool_player as tp
        index, job = win._tool_prepare(img, stage, tool, parts_tag=tag, previous=previous, rounds=rounds)
        p = tp.ToolPlayer(canvas, threaded=False)
        p.paced = False
        p.start(job, index)
        while p.active():
            p.step(0.05)
        self.assertFalse(p.error, p.error)
        return type(job).__name__, np.asarray(qimage_to_pil(canvas.flatten()).convert("RGB"))

    def check(self, size, stage, tool):
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        from atelier.app.window.pro_tool_draw import ProToolDrawMixin
        from atelier.paint import stroke_render
        from atelier.paint.refine_ops import target_ink
        from atelier.paint.stroke_marks import dilate
        from tests.test_pro_draw_with_tools import make_canvas

        first = stage_strokes(size, stage)
        second = mended(first, tool)
        self.assertLess(len(second), len(first), "直しの絵から除いた線が無い")
        a = stroke_render.render(first, size).convert("RGB")
        b = stroke_render.render(second, size).convert("RGB")
        canvas = make_canvas(*size)

        class Win(ProToolDrawMixin):
            def __init__(self):
                self.canvas = canvas
                self.live = {}

            def _pro_live(self):
                return self.live

            def _retire_sketches(self, kind, live, **kw):
                return []

        win = Win()
        tag = {"phase": stage, "no": 1, "need": 5, "total": 1, "layer": stage, "tool": tool}
        if stage == "線画":
            tag["draft_line"] = True   # あとに清書が来る線画
        _, seen1 = self.play(win, canvas, a, stage, tool, dict(tag, strokes=first), None, 0)
        base = np.asarray(qimage_to_pil_rgba(win.live[stage].image)).copy()
        job, seen2 = self.play(win, canvas, b, stage, tool, dict(tag, strokes=second), a, 1)
        self.assertEqual(job, "LineMendJob", "直しの絵を、直しのレイヤーの頼みで描いていない")
        self.assertIn(f"{stage}（直し）", win.live, "直しのレイヤーが立っていない")
        after = np.asarray(qimage_to_pil_rgba(win.live[stage].image))
        self.assertEqual(int((after != base).any(axis=2).sum()), 0, "前の回が描いたレイヤーの画素を変えた")

        changed = dilate(target_ink(np.asarray(a)) ^ target_ink(np.asarray(b)), 3)
        want = lum_of(np.asarray(b).astype(np.float32)) < 128
        got_lum = lum_of(seen2.astype(np.float32))
        got = got_lum < 128
        three = np.ones((3, 3), bool)
        inner = ndimage.binary_erosion(want, three) & changed
        paper = int((inner & (got_lum > 200)).sum())
        missing = int((want & ~got & changed).sum())
        left = int((got & ~ndimage.binary_dilation(want, three, iterations=2) & changed).sum())
        far = ~ndimage.binary_dilation(changed, three, iterations=FAR)
        moved = int((seen2 != seen1).any(axis=2)[far].sum())
        n_inner, n_want = max(1, int(inner.sum())), max(1, int((want & changed).sum()))
        print(f"\n{stage} {size[0]}×{size[1]} の直し: 直した所 {int(changed.sum())} 画素、線の内側 {n_inner} 画素のうち紙 {paper}"
              f"（{100.0 * paper / n_inner:.1f}%）、手本の暗い画素 {n_want} のうち見えない {missing}（{100.0 * missing / n_want:.1f}%）、"
              f"覆い残した消えた線 {left} 画素、離れた所で変わった画素 {moved}", file=sys.stderr)
        self.assertGreater(n_inner, 300, "直した所に、内側のある太い線が無い（見本が直しを試していない）")
        self.assertLessEqual(paper / n_inner, INNER_MOST, "直した所の線の内側に紙が残った（線が細く切れ切れ）")
        self.assertLessEqual(missing / n_want, MISSING_MOST, "直した所で、手本の線が見えていない")
        self.assertLessEqual(left, LEFT_MOST, "手本から消えた線が、覆われずに見えている")
        self.assertEqual(moved, 0, "直した所から離れた所の見え方を変えた")

    def test_cleanup_832x1216(self):
        self.check((832, 1216), "清書", "gpen")

    def test_cleanup_1024x1536(self):
        self.check((1024, 1536), "清書", "gpen")

    def test_line_art_832x1216(self):
        self.check((832, 1216), "線画", "pen")


class CutStrokeKeepsPressureTest(unittest.TestCase):
    def test_cut_keeps_points_and_pressure(self):
        """直した所の中だけを切り出した線は、元のストロークの点と筆圧のまま（筆圧を一定にしない・切り口で入り抜きを付け直さない）"""
        from atelier.paint.line_mend_job import within
        from atelier.paint.tool_ops import Op
        xs = np.arange(0.0, 60.0, 2.0)
        pts = np.stack([xs, np.full_like(xs, 20.0)], 1)
        pr = np.linspace(0.3, 0.9, len(xs))
        mask = np.zeros((40, 80), bool)
        mask[10:30, 20:41] = True          # x が 20〜40 の点（10 番目〜20 番目）が中
        got = within([Op("gpen", (20, 20, 20), 5.0, pts, pr, "line")], mask)
        self.assertEqual(len(got), 1)
        np.testing.assert_allclose(got[0].points, pts[9:22])        # 切り口は 1 点だけ外まで
        np.testing.assert_allclose(got[0].pressures, pr[9:22])
        self.assertEqual((got[0].tool, got[0].size, got[0].color), ("gpen", 5.0, (20, 20, 20)))
        self.assertEqual(within([Op("gpen", (20, 20, 20), 5.0, pts + (0.0, 15.0), pr, "line")], mask), [],
                         "直した所を通らない線を引いた")


if __name__ == "__main__":
    unittest.main()
