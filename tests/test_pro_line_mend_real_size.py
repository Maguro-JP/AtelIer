"""Pro の清書・線画の直しの回（線の消えた直しの絵が届く回）を、実寸で描いて数える試験（B-473）。

直しのレイヤー（atelier/paint/line_mend_job.py）は、手本の絵からなぞった初めの線を 1 回引くだけで終えていた。なぞる道は升
（実寸で 4 画素）の重心をつなぐので、実寸の太い線は細く切れ切れになり、消えた線は片側の縁が覆われずに残った。160×160 の試験
（tests/test_pro_line_mend_on_canvas.py）では線が升より細く、この崩れは出なかった。
直したあとは、描く側のストロークを、直した所を通る所だけ、その太さと筆圧のまま引く。覆い残した線は進みが止まるまで覆い直し、
清書の直しは、見えている線が手本に足りない所を描き足す。

手本は、剣士の絵（tests/fixtures）からなぞった道を、描く側の筆（scene_strokes）で引いた清書と線画。直しの絵は、線の 7 本に 1 本を
除き（消えた線）、その次の 1 本をずらした物（描き直した線）。窓の道具の立て方（_tool_prepare）で、1 回目の絵と直しの絵を続けて描く。

裏が模型で直した線の絵は、ストロークを持たずに窓へ届く（atelier/ai/phases.py の直しの絵の出し方）。その形（直しの絵の印に
ストロークが無い）でも、線を手本の太さのまま引く（B-474。前は道具の実物の幅でなぞり、線画の線の内側の 60.9% が紙のままだった）。
覆い直す線が今の手本の線を削ったら引き直すこと、線を足しただけの描き直し（消えた線の無い回）が足した線の入りと抜きを
失わないことも、ここで確かめる。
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
# 直す前は清書が 39.6%（832×1216）と 28.1%（1024×1536）、線画が 61.9%。直したあとはどれも 0.0%
INNER_MOST = 0.02
# 直した所の手本の暗い画素のうち、見えなくてよい割合（筆の縁の濃さの違いで出る分。私の推測）。
# 直す前は清書が 45.4% と 32.4%、線画が 34.8%。直したあとは 1.7%・0.9%・0.0%
MISSING_MOST = 0.06
# 直した所で、手本の線から 2 画素より離れた暗い画素（覆い残した消えた線）の数。2 画素四方の点より小さければ見えないとみる（私の推測）。
# 直す前は清書が 78 と 232、線画が 113。直したあとはどれも 0
LEFT_MOST = 4
FAR = 8   # 直した所からこれより離れた所は、筆の縁も届かない（G ペンの一番太い線の半分より広い）。1 画素も変えない
# 直した所で、手本が暗くない所に置いてよい暗い画素（線の太り）の、手本の暗い画素に対する割合。直したあとは清書が 5.2% と 3.4%、
# 線画が 8.1%（9 割近くは、消えた線のうち今の手本の線の隣 1 画素にあって覆わない画素。B-475）。直しの回で引く線の太さを
# 1.5 倍にすると、832×1216 の清書が 41.9%、線画が 47.0% になる
EXTRA_MOST = 0.12
# ストロークの無い直しの絵（手本の絵からなぞる）の物差し。なぞった線は描く側のストロークほど手本に重ならない。
# 見えない画素は、直す前が 34.8%（線画）、直したあとは 5.8%。太りは、直す前が 28.4%、直したあとは 23.8%（私の推測の値）
TRACED_MISSING_MOST = 0.10
TRACED_EXTRA_MOST = 0.30
# 覆い直す線が横切った今の手本の線で、見えなくてよい暗い画素。引き直す前は 320×240 の見本で 105 画素のうち 15 画素、引き直したあとは 0 画素
CUT_MOST = 4
# 描いてあるレイヤーへ足した線の縦の幅が、手本より細くてよい幅（画素）。押して運ぶ線で丸ごと引いた形は、太さ 5 が 0.77、太さ 9 が
# 0.61 画素細かった。0.1.495 と直したあとは、どの太さも手本より細くない（+0.19〜+0.74 画素。私の推測の値）
THIN_MOST = 0.35
# 足した線の入り（左端）と抜き（右端）の筆圧の上限。入りと抜きのある線は 0.06〜0.19、押して運ぶ線は 0.85〜0.86
ENTRY_MOST = 0.3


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


def window(canvas):
    """窓の道具の立て方（_tool_prepare）だけを持つ、小さな窓"""
    from atelier.app.window.pro_tool_draw import ProToolDrawMixin

    class Win(ProToolDrawMixin):
        def __init__(self):
            self.canvas = canvas
            self.live = {}

        def _pro_live(self):
            return self.live

        def _retire_sketches(self, kind, live, **kw):
            return []

    return Win()


def play(case, win, canvas, img, stage, tool, tag, previous, rounds):
    """窓の立てた頼みを、進みが止まるまで描く。返すのは (頼み, 描き足しの回ごとの操作の列, 描き終わりの見え方)"""
    from atelier.app.window.image_convert import qimage_to_pil
    from atelier.paint import tool_player as tp
    index, job = win._tool_prepare(img, stage, tool, parts_tag=tag, previous=previous, rounds=rounds)
    refine, log = job.refine, []

    def logged(layer, round_no, start=(0.0, 0.0)):
        ops = refine(layer, round_no, start)
        log.append(ops)
        return ops

    job.refine = logged
    p = tp.ToolPlayer(canvas, threaded=False)
    p.paced = False
    p.start(job, index)
    while p.active():
        p.step(0.05)
    case.assertFalse(p.error, p.error)
    return job, log, np.asarray(qimage_to_pil(canvas.flatten()).convert("RGB"))


class ProLineMendRealSizeTest(unittest.TestCase):
    def check(self, size, stage, tool, strokes=True):
        """strokes を外すと、直しの絵の印にストロークを付けない（裏が模型で直した線の絵が届く形）"""
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        from atelier.paint import stroke_render
        from atelier.paint.line_mend_job import PAPER
        from atelier.paint.refine_ops import target_ink
        from atelier.paint.stroke_marks import dilate
        from tests.test_pro_draw_with_tools import make_canvas

        first = stage_strokes(size, stage)
        second = mended(first, tool)
        self.assertLess(len(second), len(first), "直しの絵から除いた線が無い")
        a = stroke_render.render(first, size).convert("RGB")
        b = stroke_render.render(second, size).convert("RGB")
        canvas = make_canvas(*size)
        win = window(canvas)
        tag = {"phase": stage, "no": 1, "need": 5, "total": 1, "layer": stage, "tool": tool}
        if stage == "線画":
            tag["draft_line"] = True   # あとに清書が来る線画
        _, _, seen1 = play(self, win, canvas, a, stage, tool, dict(tag, strokes=first), None, 0)
        base = np.asarray(qimage_to_pil_rgba(win.live[stage].image)).copy()
        job, rounds, seen2 = play(self, win, canvas, b, stage, tool, dict(tag, strokes=second) if strokes else tag, a, 1)
        self.assertEqual(type(job).__name__, "LineMendJob", "直しの絵を、直しのレイヤーの頼みで描いていない")
        self.assertIn(f"{stage}（直し）", win.live, "直しのレイヤーが立っていない")
        after = np.asarray(qimage_to_pil_rgba(win.live[stage].image))
        self.assertEqual(int((after != base).any(axis=2).sum()), 0, "前の回が描いたレイヤーの画素を変えた")
        # 描き足すのは清書の直しだけ。あとに清書が来る線画の直しは、覆い直しの無い回に線を足さない（線画で清書しない）
        self.assertEqual(job.topup, stage != "線画", "直しの回の描き足しの決まり（清書は描き足す、線画は描き足さない）が違う")
        if stage == "線画":
            for ops in rounds:
                if not any(tuple(o.color) == PAPER for o in ops):
                    self.assertEqual(len(ops), 0, "線画の直しが、覆い直しの無い回に線を描き足した")

        changed = dilate(target_ink(np.asarray(a)) ^ target_ink(np.asarray(b)), 3)
        want = lum_of(np.asarray(b).astype(np.float32)) < 128
        got_lum = lum_of(seen2.astype(np.float32))
        got = got_lum < 128
        three = np.ones((3, 3), bool)
        inner = ndimage.binary_erosion(want, three) & changed
        paper = int((inner & (got_lum > 200)).sum())
        missing = int((want & ~got & changed).sum())
        left = int((got & ~ndimage.binary_dilation(want, three, iterations=2) & changed).sum())
        extra = int((got & ~want & changed).sum())
        far = ~ndimage.binary_dilation(changed, three, iterations=FAR)
        moved = int((seen2 != seen1).any(axis=2)[far].sum())
        n_inner, n_want = max(1, int(inner.sum())), max(1, int((want & changed).sum()))
        print(f"\n{stage} {size[0]}×{size[1]} の直し（ストローク{'あり' if strokes else '無し'}）: 直した所 {int(changed.sum())} 画素、"
              f"線の内側 {n_inner} 画素のうち紙 {paper}（{100.0 * paper / n_inner:.1f}%）、手本の暗い画素 {n_want} のうち見えない {missing}"
              f"（{100.0 * missing / n_want:.1f}%）、手本が暗くない所の暗い画素 {extra}（{100.0 * extra / n_want:.1f}%）、"
              f"覆い残した消えた線 {left} 画素、離れた所で変わった画素 {moved}", file=sys.stderr)
        self.assertGreater(n_inner, 300, "直した所に、内側のある太い線が無い（見本が直しを試していない）")
        self.assertLessEqual(paper / n_inner, INNER_MOST, "直した所の線の内側に紙が残った（線が細く切れ切れ）")
        self.assertLessEqual(missing / n_want, MISSING_MOST if strokes else TRACED_MISSING_MOST, "直した所で、手本の線が見えていない")
        self.assertLessEqual(extra / n_want, EXTRA_MOST if strokes else TRACED_EXTRA_MOST, "直した所の線が、手本より太った")
        self.assertLessEqual(left, LEFT_MOST, "手本から消えた線が、覆われずに見えている")
        self.assertEqual(moved, 0, "直した所から離れた所の見え方を変えた")

    def test_cleanup_832x1216(self):
        self.check((832, 1216), "清書", "gpen")

    def test_cleanup_1024x1536(self):
        self.check((1024, 1536), "清書", "gpen")

    def test_line_art_832x1216(self):
        self.check((832, 1216), "線画", "pen")

    def test_line_art_without_strokes_832x1216(self):
        self.check((832, 1216), "線画", "pen", strokes=False)


class LateCoverRedrawTest(unittest.TestCase):
    def test_line_under_a_late_cover_is_drawn_again(self):
        """覆い直す線（線を引いたあとに、覆い残しを覆う線）が今の手本の線の上を通ったら、覆い直したあとに線を引き直す（消してから描く）。
        覆う線の道は升の重心をつなぐので、線の角では今の手本の線の上を通ることがある。あとに清書が来る線画の直しは描き足さないので、
        引き直さないと、覆う線の通った所が白い切れ目のまま残った"""
        from PIL import ImageDraw, ImageFilter
        from atelier.paint.line_mend_job import COVER_TOOL, PAPER, LineMendJob
        from atelier.paint.refine_ops import composite
        from atelier.paint.tool_ops import Op
        from atelier.paint.tool_player import ToolPlayer, layer_rgba
        from tests.test_pro_draw_with_tools import make_canvas
        w, h = 320, 240
        im = Image.new("RGB", (w, h), "white")
        ImageDraw.Draw(im).line([(40, 120), (280, 120)], fill=(20, 20, 20), width=5)
        now = im.filter(ImageFilter.GaussianBlur(0.7))                      # 今の手本: 横の線 1 本
        changed = np.zeros((h, w), bool)
        changed[100:141, 30:291] = True                                     # 直した所: 線のまわり
        gone = np.zeros((h, w), bool)
        gone[104:107, 60:120] = True                                        # 手本から消えた線（今の線には掛からない）
        xs = np.arange(40.0, 281.0, 2.0)
        pressures = 0.6 + 0.4 * np.sin(np.linspace(0.0, np.pi, len(xs)))   # 入りと抜きのある筆圧
        plan = [Op("pen", (20, 20, 20), 5.0, np.stack([xs, np.full_like(xs, 120.0)], 1), pressures, "line")]
        late = []

        class CrossingCover(LineMendJob):
            """覆い直しの回に 1 回だけ、今の手本の線を横切る覆う線を引く（升の重心をつなぐ道が、角で線の上を通った形）"""

            def _cover_ops(self, start, left=None):
                if left is None or late:
                    return super()._cover_ops(start, left)
                ys = np.arange(108.0, 133.0, 1.0)
                late.append(Op(COVER_TOOL, PAPER, 3.0, np.stack([np.full_like(ys, 160.0), ys], 1), np.full(len(ys), 1.0), "line"))
                return list(late)

            def refine(self, layer, round_no, start=(0.0, 0.0)):
                ops = super().refine(layer, round_no, start)
                rounds.append(ops)
                return ops

        rounds = []
        canvas = make_canvas(w, h)
        p = ToolPlayer(canvas, threaded=False)
        p.paced = False
        p.start(CrossingCover(now, "pen", changed, gone, plan=plan, topup=False), canvas.current)
        while p.active():
            p.step(0.05)
        self.assertFalse(p.error, p.error)
        self.assertTrue(late, "覆い直しの回を通っていない（試験が確かめる所に届いていない）")
        seen = lum_of(composite(np.full((h, w, 3), 255, np.uint8), layer_rgba(canvas, canvas.current)).astype(np.float32))
        want = lum_of(np.asarray(now).astype(np.float32)) < 128
        want[:, :150] = want[:, 171:] = False                               # 覆い直す線（x=160、太さ 3）が通った所とそのまわり
        cut = int((want & (seen >= 128)).sum())
        again = [o for o in rounds[0] if tuple(o.color) != PAPER]
        print(f"\n覆い直す線が横切った所: 今の手本の暗い画素 {int(want.sum())} のうち見えない {cut}、引き直した線 {len(again)} 本", file=sys.stderr)
        self.assertLessEqual(cut, CUT_MOST, "覆い直す線が通った今の手本の線を、引き直していない")
        self.assertEqual(len(again), 1, "引き直すのは、覆い直す線が通った所の線だけ")
        k = int(np.argmin(np.abs(xs - again[0].points[0][0])))
        np.testing.assert_allclose(again[0].points, plan[0].points[k:k + len(again[0].points)])
        np.testing.assert_allclose(again[0].pressures, pressures[k:k + len(again[0].points)], err_msg="引き直した線の筆圧が、描く側のストロークと違う")
        self.assertLess(float(np.ptp(again[0].points[:, 0])), 40.0, "覆い直す線が通っていない所まで、線を引き直した")


class AddedLinesRedrawTest(unittest.TestCase):
    def test_added_gpen_lines_keep_entry_exit_and_width(self):
        """線を足しただけの清書の描き直し（消えた線の無い回）は、描いてあるレイヤーへ足りない線を描き足す。足した線は、白紙から描く線と
        同じく、入りと抜きのある線で引く。線の内側を押して埋める線（筆圧をほとんど抜かない線）は、描いた線の内側に残った紙を埋める
        線で、足した線を丸ごとこの線で引くと、端の筆圧が 0.85 より下がらずに入りと抜きが無くなり、縁を引く線も省くので線が細った"""
        from atelier.ai import stroke_shapes
        from atelier.paint import stroke_render
        from tests.test_pro_draw_with_tools import make_canvas
        size = w, h = 832, 1216
        widths = (3.0, 5.0, 9.0)

        def line(width, y):
            return stroke_shapes.stroke("gpen", (22, 22, 25), width, [(100, y), (400, y + 40), (700, y)], "輪郭", w, h)

        base = [line(5.0, 100 + 90 * k) for k in range(4)]
        added = [line(wd, 620 + 90 * k) for k, wd in enumerate(widths)]
        a = stroke_render.render(base, size).convert("RGB")
        b = stroke_render.render(base + added, size).convert("RGB")
        canvas = make_canvas(*size)
        win = window(canvas)
        tag = {"phase": "清書", "no": 1, "need": 5, "total": 1, "layer": "清書", "tool": "gpen"}
        play(self, win, canvas, a, "清書", "gpen", dict(tag, strokes=base), None, 0)
        job, rounds, seen = play(self, win, canvas, b, "清書", "gpen", dict(tag, strokes=base + added), a, 1)
        self.assertEqual(type(job).__name__, "ToolJob", "消えた線の無い描き直しに、直しのレイヤーを立てた")
        want, got = lum_of(np.asarray(b).astype(np.float32)) < 128, lum_of(seen.astype(np.float32)) < 128
        yy, xx = np.mgrid[0:h, 0:w]
        report = []
        for k, wd in enumerate(widths):
            top = 620 + 90 * k
            # 初めの回にこの線を引いた操作の、線の入り（左端）と抜き（右端）の筆圧
            mine = [o for o in rounds[0] if top - 15 < float(np.mean(o.points[:, 1])) < top + 55]
            ends = [(float(o.points[i][0]), float(o.pressures[i])) for o in mine for i in (0, -1)]
            self.assertTrue(ends, f"足した線（太さ {wd:g}）を、初めの回に引いていない")
            entry, leave = min(ends)[1], max(ends)[1]
            mid = top + 40 * (1 - np.abs(xx - 400) / 300.0)                  # 足した線の真ん中（折れ線）
            band = (np.abs(yy - mid) < 22) & (xx >= 150) & (xx < 650)
            sample_w, drawn_w = float((want & band).sum()) / 500.0, float((got & band).sum()) / 500.0
            report.append(f"太さ {wd:g}: 入り {entry:.2f} 抜き {leave:.2f}、縦の幅 手本 {sample_w:.2f} 描いた {drawn_w:.2f}")
            with self.subTest(width=wd):
                self.assertLess(max(entry, leave), ENTRY_MOST, "足した線の入りと抜きが無い（押して運ぶ線で丸ごと引いた）")
                self.assertGreaterEqual(drawn_w, sample_w - THIN_MOST, "足した線が、手本より細い")
        print("\n足した線: " + "、".join(report), file=sys.stderr)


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
