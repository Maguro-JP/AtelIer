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
なぞり直す線は縁が手本より薄いので、覆う線は下に描けている今の手本の線を削らない（B-476）。
覆い直す線が今の手本の線を削ったら引き直すこと、線を足しただけの描き直し（消えた線の無い回）が足した線の入りと抜きを
失わないこと、消えた線と交わる変わっていない線の縁を覆う線が白く削らないこと、切り出して引き直す線が切り口で細く始まらない
こと（B-477）、今の手本の線から離れた覆い残しを 1 画素でも覆い直すことも、ここで確かめる。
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
from PIL import Image, ImageFilter  # noqa: E402
from scipy import ndimage  # noqa: E402

from atelier.bench.hires_bench import FakePainter, lum_of  # noqa: E402

# 直した所の線の内側（暗い画素の縁の 1 画素を除いた所）に、紙が残ってよい割合。
# 直す前は清書が 39.6%（832×1216）と 28.1%（1024×1536）、線画が 61.9%。直したあとはどれも 0.0%（ストロークの無い線画は 0.8%）
INNER_MOST = 0.02
# 直した所の手本の暗い画素のうち、見えなくてよい割合（筆の縁の濃さの違いで出る分。私の推測）。
# 直す前は清書が 45.4% と 32.4%、線画が 34.8%。直したあとは 1.3%・0.7%・0.1%
MISSING_MOST = 0.06
# 直した所で、手本の線から 2 画素より離れた暗い画素（覆い残した消えた線）の数。2 画素四方の点より小さければ見えないとみる（私の推測）。
# 直す前は清書が 78 と 232、線画が 113。直したあとはどれも 0（ストロークの無い清書は 1）
LEFT_MOST = 4
FAR = 8   # 直した所からこれより離れた所は、筆の縁も届かない（G ペンの一番太い線の半分より広い）。1 画素も変えない
# 直した所で、手本が暗くない所に置いてよい暗い画素（線の太り）の、手本の暗い画素に対する割合。消えた線・動いた線のうち
# 今の手本の線の隣 1 画素にある画素を覆わなかった間は、清書が 5.2% と 3.4%、線画が 8.1%（9 割近くがその画素。B-475）。
# 前の手本にだけ線があった画素を今の線の隣でも覆ってからは、1.0% と 0.5%、1.2%。直しの回で引く線の太さを 1.5 倍にすると、
# 832×1216 の清書が 41.9%、線画が 47.0% になる
EXTRA_MOST = 0.03
# ストロークの無い直しの絵（手本の絵からなぞる）の物差し。なぞった線は描く側のストロークほど手本に重ならない。
# 見えない画素は、直す前が 34.8%（線画）、直したあとは線画が 4.7%、清書が 4.5%。太りは、直す前が 28.4%（線画）、なぞり直す線を
# 手本の太さにして 23.8%、変わっていない線をなぞり直さず、消えた線を今の線の隣まで覆って 18.4%（清書は 12.5% から 9.5%。
# 私の推測の値）。線の真ん中の道と筆の太さの表でなぞってからは（B-483）、見えない画素が 0.5〜0.8%、太りが 2.2〜3.4%
# （縁のぼけた手本では 7.0%）
TRACED_MISSING_MOST = 0.03
TRACED_EXTRA_MOST = 0.10
# ストロークの無い直しの絵で、直しの回が見えなくしてよい、1 回目に見えていた手本の暗い画素。なぞり直す線は縁が手本より薄いので、
# 覆う線が下に描けている今の手本の線（動いた線が前の位置と重なる所など）を削ると、なぞり直しても白いまま残った。削っていた間は
# 清書が 69 画素、線画が 20 画素。覆う線の穂先を下に描けている線に掛けなくしてからは 5 画素と 4 画素（私の推測の値）
TRACED_GRAY_MOST = 0.02   # ストロークの無い直しの絵の、濃い線（明るさ 60 未満）のうち灰色か白に見える割合の上限（前の描き方は 13%、今は 1% 前後）
# 線画の線が増えて、切れる所と交わる所も増えたので、合計の画素の数ではなく、直した所の手本の暗い画素に対する割合と、いちばん大きい
# 欠けの塊で見る（ひと続きの白い欠けだけが目に見える。離れた 1 画素は、なぞり直した線の縁の揺れ。覆う線が交わる線を削る欠けは NICK_MOST の試験が見る。
# 私の推測の値）
TRACED_NICK_SHARE = 0.004
TRACED_NICK_BLOB = 4
# 覆い直す線が横切った今の手本の線で、見えなくてよい暗い画素。引き直す前は 320×240 の見本で 105 画素のうち 15 画素、引き直したあとは 0 画素
CUT_MOST = 4
# 描いてあるレイヤーへ足した線の縦の幅が、手本より細くてよい幅（画素）。押して運ぶ線で丸ごと引いた形は、太さ 5 が 0.77、太さ 9 が
# 0.61 画素細かった。0.1.495 と直したあとは、どの太さも手本より細くない（+0.19〜+0.74 画素。私の推測の値）
THIN_MOST = 0.35
FAT_MOST = 0.15      # 足した線が手本より太くてよい幅（画素。0.1.498 は 0.22〜0.74 太く、直したあとは 0.05 まで。境は私の推測）
# 足した線の入り（左端）と抜き（右端）の筆圧の上限。入りと抜きのある線は 0.06〜0.19、押して運ぶ線は 0.85〜0.86
ENTRY_MOST = 0.3
# 消えた線と交わる、変わっていない線の暗い画素のうち、直しの回が見えなくしてよい数（1 回目は見えていた画素）。覆う線の丸い端が
# 交わる線の縁に掛かっていた間は、9 画素の線で 24 画素（描く側のストロークあり）、7 画素の線で 27 画素（ストローク無し）。
# 覆う線の穂先を変わっていない線に掛けなくしてからは、どちらも 0 画素。2 画素四方の点より小さければ見えないとみる（私の推測）
NICK_MOST = 4
# 交わる所に残ってよい、消えた線の暗い画素（今の手本が紙の所）。直したあとは 3 と 6、直す前はストローク無しで 14（私の推測の値）
STUB_MOST = 8
# 交わる所で、今の手本の線を引く前の覆いが届かなくてよい、消えた線の画素。届かなかった所を引く前に覆い直さない間は 16 画素の
# 回があり、覆い直してからはどちらも 0 画素（私の推測の値）
FIRST_LEFT_MOST = 6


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
    from atelier.app.window.results_and_progress import ResultsAndProgressMixin

    class Win(ProToolDrawMixin):
        # 描く前からあるレイヤーの覚えは、本物の窓の物をそのまま使う
        _pro_know_prior = ResultsAndProgressMixin._pro_know_prior
        _pro_watch = ResultsAndProgressMixin._pro_watch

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
    def check(self, size, stage, tool, strokes=True, soft=False):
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
        if soft:   # 模型が直した線の絵に似せる（線の縁がぼけ、明るさが少し揺れる）
            blurred = np.asarray(b.filter(ImageFilter.GaussianBlur(0.7))).astype(np.float64)
            shake = np.random.default_rng(3).normal(0.0, 4.0, (size[1], size[0], 1))
            b = Image.fromarray(np.clip(blurred + shake, 0, 255).astype(np.uint8))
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
        nicked = want & (lum_of(seen1.astype(np.float32)) < 128) & ~got & changed
        nick = int(nicked.sum())
        blob = int(np.bincount(ndimage.label(nicked, three)[0].ravel())[1:].max(initial=0))
        solid = (lum_of(np.asarray(b).astype(np.float32)) < 60) & changed
        gray = int((solid & (got_lum >= 60)).sum()) / max(1, int(solid.sum()))
        n_inner, n_want = max(1, int(inner.sum())), max(1, int((want & changed).sum()))
        print(f"\n{stage} {size[0]}×{size[1]} の直し（ストローク{'あり' if strokes else '無し'}）: 直した所 {int(changed.sum())} 画素、"
              f"線の内側 {n_inner} 画素のうち紙 {paper}（{100.0 * paper / n_inner:.1f}%）、手本の暗い画素 {n_want} のうち見えない {missing}"
              f"（{100.0 * missing / n_want:.1f}%）、手本が暗くない所の暗い画素 {extra}（{100.0 * extra / n_want:.1f}%）、"
              f"覆い残した消えた線 {left} 画素、1 回目に見えていて直しの回が見えなくした画素 {nick}（いちばん大きい塊 {blob}）、離れた所で変わった画素 {moved}、濃い線のうち灰色か白 {100.0 * gray:.1f}%", file=sys.stderr)
        self.assertGreater(n_inner, 300, "直した所に、内側のある太い線が無い（見本が直しを試していない）")
        self.assertLessEqual(paper / n_inner, INNER_MOST, "直した所の線の内側に紙が残った（線が細く切れ切れ）")
        self.assertLessEqual(missing / n_want, MISSING_MOST if strokes else TRACED_MISSING_MOST, "直した所で、手本の線が見えていない")
        self.assertLessEqual(extra / n_want, EXTRA_MOST if strokes else TRACED_EXTRA_MOST, "直した所の線が、手本より太った")
        self.assertLessEqual(left, LEFT_MOST, "手本から消えた線が、覆われずに見えている")
        if not strokes:
            self.assertLessEqual(gray, TRACED_GRAY_MOST, "なぞり直した濃い線に、灰色や白の画素が混じってざらつく")
            self.assertLessEqual(nick / n_want, TRACED_NICK_SHARE, "覆う線が、下に描けている今の手本の線を削った（なぞり直しても白いまま残る）")
            self.assertLessEqual(blob, TRACED_NICK_BLOB, "今の手本の線に、ひと続きの白い欠けが残った")
        self.assertEqual(moved, 0, "直した所から離れた所の見え方を変えた")

    def test_cleanup_832x1216(self):
        self.check((832, 1216), "清書", "gpen")

    def test_cleanup_1024x1536(self):
        self.check((1024, 1536), "清書", "gpen")

    def test_line_art_832x1216(self):
        self.check((832, 1216), "線画", "pen")

    def test_line_art_without_strokes_832x1216(self):
        self.check((832, 1216), "線画", "pen", strokes=False)

    def test_soft_line_art_without_strokes_1024x1536(self):
        """線の縁がぼけた手本。道具の太さの上限をわずかに超える太い線を、中の抜けた 2 本の帯にしない"""
        self.check((1024, 1536), "線画", "pen", strokes=False, soft=True)

    def test_cleanup_without_strokes_832x1216(self):
        self.check((832, 1216), "清書", "gpen", strokes=False)


class LateCoverRedrawTest(unittest.TestCase):
    def test_late_cover_does_not_cut_the_line(self):
        """覆い直す線（線を引いたあとに、覆い残しを覆う線）が今の手本の線の上を通っても、線が欠けない。間違えた線は消える。
        覆う線の道は升の重心をつなぐので、線の角では今の手本の線の上を通ることがある。あとに清書が来る線画の直しは描き足さないので、
        削ると、覆う線の通った所が白い切れ目のまま残る。前は削ってから引き直し、いまは手本と合う画素を覆う線が変えない（line_aim）"""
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
        under = np.where(gone, 20.0, 255.0)                                 # 直しのレイヤーの下に、消えた線がまだ見えている
        xs = np.arange(40.0, 281.0, 2.0)
        pressures = 0.6 + 0.4 * np.sin(np.linspace(0.0, np.pi, len(xs)))   # 入りと抜きのある筆圧
        plan = [Op("pen", (20, 20, 20), 5.0, np.stack([xs, np.full_like(xs, 120.0)], 1), pressures, "line")]
        late = []

        rounds = []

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

        canvas = make_canvas(w, h)
        p = ToolPlayer(canvas, threaded=False)
        p.paced = False
        p.start(CrossingCover(now, "pen", changed, gone, plan=plan, under=under, topup=False), canvas.current)
        while p.active():
            p.step(0.05)
        self.assertFalse(p.error, p.error)
        self.assertTrue(late, "覆い直しの回を通っていない（試験が確かめる所に届いていない）")
        paper = np.repeat(under[..., None], 3, axis=2).astype(np.uint8)
        seen = lum_of(composite(paper, layer_rgba(canvas, canvas.current)).astype(np.float32))
        left = int((gone & (seen < 235)).sum())
        want = lum_of(np.asarray(now).astype(np.float32)) < 128
        want[:, :150] = want[:, 171:] = False                               # 覆い直す線（x=160、太さ 3）が通った所とそのまわり
        cut = int((want & (seen >= 128)).sum())
        again = [o for ops in rounds for o in ops if tuple(o.color) != PAPER]
        print(f"\n覆い直す線が横切った所: 今の手本の暗い画素 {int(want.sum())} のうち見えない {cut}、引き直した線 {len(again)} 本、"
              f"残った間違いの線 {left} 画素", file=sys.stderr)
        self.assertLessEqual(cut, CUT_MOST, "覆い直す線が通った所で、今の手本の線が欠けた")
        self.assertEqual(left, 0, "手本から消えた線が残った")
        for o in again:   # 引き直すなら、覆い直す線が通った所だけ
            self.assertLess(float(np.ptp(o.points[:, 0])), 40.0, "覆い直す線が通っていない所まで、線を引き直した")


class KeptLineAtCrossingTest(unittest.TestCase):
    """消えた線と交わる、変わっていない太い線。交わる所の線の縁だけが直した所に入り、線の真ん中は入らない。覆う線は消えた線より
    太く、端が丸いので、消えた線の端（今の手本の線の 1 画素手前）で交わる線の縁に掛かる。描く側のストロークは真ん中が直した所の
    外にあるので引き直されず、なぞり直す線は細い縁の帯をなぞるだけで、縁が白く欠けたまま残った"""

    def check(self, keep_w, gone_w, strokes):
        from atelier.ai import stroke_shapes
        from atelier.paint import stroke_render
        from tests.test_pro_draw_with_tools import make_canvas
        size = w, h = 416, 608
        ink = (22, 22, 25)
        kept = [stroke_shapes.stroke("gpen", ink, keep_w, [(60, 300), (210, 310), (360, 300)], "輪郭", w, h)]
        gone = [stroke_shapes.stroke("gpen", ink, gone_w, [(150, 200), (210, 305), (270, 420)], "輪郭", w, h),
                stroke_shapes.stroke("gpen", ink, gone_w, [(100, 420), (140, 306), (160, 200)], "輪郭", w, h)]
        a = stroke_render.render(kept + gone, size).convert("RGB")
        b = stroke_render.render(kept, size).convert("RGB")
        canvas = make_canvas(*size)
        win = window(canvas)
        tag = {"phase": "清書", "no": 1, "need": 5, "total": 1, "layer": "清書", "tool": "gpen"}
        _, _, seen1 = play(self, win, canvas, a, "清書", "gpen", dict(tag, strokes=kept + gone), None, 0)
        job, _, seen2 = play(self, win, canvas, b, "清書", "gpen", dict(tag, strokes=kept) if strokes else tag, a, 1)
        self.assertEqual(type(job).__name__, "LineMendJob", "消えた線のある直しの絵を、直しのレイヤーの頼みで描いていない")
        sample = lum_of(np.asarray(b).astype(np.float32))
        before, after = lum_of(seen1.astype(np.float32)), lum_of(seen2.astype(np.float32))
        want = sample < 128
        nick = int((want & (before < 128) & (after >= 128)).sum())
        stub = int(((after < 128) & (sample > 200)).sum())
        print(f"\n交わる線（太さ {keep_w:g}、消えた線 {gone_w:g}、ストローク{'あり' if strokes else '無し'}）: 今の手本の暗い画素 "
              f"{int(want.sum())} のうち、直しの回が見えなくした {nick}、消えた線の残り {stub}", file=sys.stderr)
        self.assertGreater(int((want & job.changed).sum()), 50, "交わる線の縁が、直した所に入っていない（見本が直しを試していない）")
        self.assertLessEqual(nick, NICK_MOST, "消えた線と交わる、変わっていない線の縁を白く削った")
        self.assertLessEqual(stub, STUB_MOST, "交わる所に、消えた線が覆われずに残った")
        # 今の手本の線を引く前の覆い（初めの覆い）が、消えた線を覆い残していないこと。守る線のそばで細くした覆う線は、守る線の
        # 反対側の縁に届かない。届かなかった所を引く前に覆い直さないと、今の線を引いたあとの覆い直しが、線の縁を削りながら何回も続いた
        from atelier.paint.line_mend_job import to_cover
        first = int(to_cover(job.gone & ~job._swept(job._cover_ops((0.0, 0.0)), 0.0)).sum())
        print(f"  初めの覆いが届かなかった消えた線 {first} 画素（消えた線 {int(job.gone.sum())} 画素）", file=sys.stderr)
        self.assertLessEqual(first, FIRST_LEFT_MOST, "初めの覆いが、守る線の脇の消えた線を覆い残した")

    def test_kept_thick_line_with_strokes(self):
        self.check(9.0, 5.0, True)

    def test_kept_thick_line_without_strokes(self):
        self.check(7.0, 7.0, False)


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
                self.assertLessEqual(drawn_w, sample_w + FAT_MOST, "足した線が、手本より太い（細く引いてから縁を継ぎ足した）")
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
        self.assertAlmostEqual(got[0].lead, 18.0, msg="切り出した線が、元の線の始めからの長さを持っていない")
        self.assertEqual(within([Op("gpen", (20, 20, 20), 5.0, pts + (0.0, 15.0), pr, "line")], mask), [],
                         "直した所を通らない線を引いた")

    def test_cut_piece_does_not_start_thin(self):
        """線の途中から切り出して引く線は、切り口で細く始まらない。G ペンは描き始めが細い先から太くなる（穂先の入り）。切り出した線を
        新しい 1 本として引くと、切り口ごとに入りが付き、覆う線が削った所を引き直しても、太さの 1.2 倍の長さが細いまま残った"""
        from atelier.paint.line_mend_job import within
        from atelier.paint.tool_ops import Op
        from atelier.paint.tool_player import ToolJob, ToolPlayer, layer_rgba
        from tests.test_pro_draw_with_tools import make_canvas
        w, h = 200, 80
        xs = np.arange(20.0, 181.0, 2.0)
        whole = Op("gpen", (20, 20, 25), 8.0, np.stack([xs, np.full_like(xs, 40.0)], 1), np.full(len(xs), 1.0), "line")
        mask = np.zeros((h, w), bool)
        mask[:, 100:] = True
        piece, = within([whole], mask)

        def drawn(ops):
            class Once(ToolJob):
                def first_ops(self, start=(0.0, 0.0)):
                    return list(ops)

                def refine(self, layer, round_no, start=(0.0, 0.0)):
                    return []

                def score(self, layer):
                    return {"error": 0.0, "cover": 1.0, "extra": 0.0}

            canvas = make_canvas(w, h)
            player = ToolPlayer(canvas, threaded=False)
            player.paced = False
            player.start(Once(Image.new("RGB", (w, h), "white"), "line", "gpen", erase=False), canvas.current)
            while player.active():
                player.step(0.05)
            self.assertFalse(player.error, player.error)
            return layer_rgba(canvas, canvas.current)[..., 3]

        full, cut = drawn([whole]), drawn([piece])
        widths = [(x, int((full[:, x] >= 128).sum()), int((cut[:, x] >= 128).sum())) for x in (100, 102, 104, 108)]
        print("\n切り出した線の切り口（x、元の線の幅、切り出した線の幅）: " + "、".join(f"{x}: {a} と {b}" for x, a, b in widths), file=sys.stderr)
        for x, a, b in widths:
            self.assertGreaterEqual(a, 6, "元の線が、切り口の所で太くない（見本が切り口を試していない）")
            self.assertGreaterEqual(b, a - 1, f"切り出した線が、切り口（x={x}）で細く始まった")


class CoverLeftOverTest(unittest.TestCase):
    """覆い残しの覆い直し。筆の縁の 1〜2 画素の外れは、今の手本の線のそばでは覆い直さない（線の縁の揺れで、覆うと今の線の縁を削る）。
    今の手本の線から離れた所に残った消えた線は、1 画素の点でも覆い直す（覆う線の継ぎ目に残る。832×1216 の直しで 2 個）"""

    def job(self):
        from PIL import ImageDraw
        from atelier.paint.line_mend_job import LineMendJob
        w, h = 832, 1216                                                              # 実寸（道をたどる升が 4 画素になる大きさ）
        im = Image.new("RGB", (w, h), "white")
        ImageDraw.Draw(im).line([(20, 80), (220, 80)], fill=(20, 20, 20), width=5)   # 今の手本: 横の線（y が 78〜82）
        return LineMendJob(im, "pen", np.ones((h, w), bool), np.zeros((h, w), bool), topup=False), (h, w)

    def covered_by(self, job, shape, pixels):
        left = np.zeros(shape, bool)
        for x, y in pixels:
            left[y, x] = True
        ops = job._cover_ops((0.0, 0.0), left)
        swept = job._swept(ops, 0.0) if ops else np.zeros(shape, bool)
        return ops, [bool(swept[y, x]) for x, y in pixels]

    def test_speck_far_from_the_line_is_covered(self):
        job, shape = self.job()
        # 3 画素の残りは、1 つの升（x が 148〜151、y が 40〜43）の中に置く
        for name, pixels in (("1 画素", [(60, 30)]), ("2 画素", [(100, 120), (101, 120)]), ("3 画素", [(148, 40), (149, 40), (150, 40)])):
            ops, hit = self.covered_by(job, shape, pixels)
            self.assertTrue(ops and all(hit), f"今の手本の線から離れた覆い残し（{name}）を、覆い直していない")

    def test_cover_clears_the_specks_and_keeps_the_line(self):
        """覆い残しの点は消え、すぐ脇の今の手本の線は 1 画素も変わらない（覆う線の太さは問わない。見えている結果で確かめる）"""
        from PIL import ImageDraw
        from atelier.paint.line_mend_job import LineMendJob
        from atelier.paint.tool_player import ToolPlayer, layer_rgba
        from tests.test_pro_draw_with_tools import make_canvas
        w, h = 240, 160
        im = Image.new("RGB", (w, h), "white")
        ImageDraw.Draw(im).line([(20, 80), (220, 80)], fill=(20, 20, 20), width=5)   # 今の手本: 横の線（y が 78〜82）
        goal = lum_of(np.asarray(im).astype(np.float32))
        left = np.zeros((h, w), bool)
        left[74, 60] = left[86, 100:102] = left[40, 148:151] = True   # 線の縁から 4 画素の点、離れた点
        under = np.where(left, 20.0, goal)   # 直しのレイヤーの下: 今の線は描けていて、消えた線の点が残っている
        job = LineMendJob(im, "pen", left, left, under=under, topup=False)
        job.first_ops = lambda start=(0.0, 0.0): job._cover_ops(start, left)
        canvas = make_canvas(w, h)
        player = ToolPlayer(canvas, threaded=False)
        player.paced = False
        player.start(job, canvas.current)
        while player.active():
            player.step(0.05)
        self.assertFalse(player.error, player.error)
        self.assertGreater(player.strokes_done, 0)
        layer = layer_rgba(canvas, canvas.current)
        a = layer[..., 3].astype(np.float32) / 255.0
        seen = under * (1.0 - a) + lum_of(layer[..., :3].astype(np.float32)) * a
        self.assertGreater(float(seen[left].min()), 235.0, "覆い残しの点が残った")
        self.assertLessEqual(float(np.abs(seen - under)[goal < 128].max()), 1.0, "覆う線が、脇の今の手本の線を削った")

    def test_speck_beside_the_line_is_left(self):
        job, shape = self.job()
        for name, pixels in (("1 画素", [(60, 76)]), ("2 画素", [(100, 84), (101, 84)])):
            ops, _ = self.covered_by(job, shape, pixels)
            self.assertEqual(ops, [], f"今の手本の線のそばの {name} の外れを、覆い直した（今の線の縁を削る）")


if __name__ == "__main__":
    unittest.main()
