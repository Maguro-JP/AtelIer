"""Pro と Plus の筆の運びが、プリンターの動き（行の往復、点打ち、飛び回り）にならないことを、コマごとに増える画素で測る試験。

利用者の指示は「線は 1 本ずつ、色は 1 つずつ、人の描き方で、その場で描く」。コマごとに新しく出た画素の重心を筆の通り道とみて、
次の 3 つを数え、上限で止める。
- 行の往復: 向きが逆で横に少しずれた真っすぐな区間が、続けて 4 本以上並ぶ所（行って・戻って・また行く印字の動き）の折り返しの数
- 孤立した点: 筆を下ろして 1 コマだけで上げるストロークの数（点を打つ動き）
- 飛ぶ距離: ストロークの終わりから次のストロークの始まりまでの道のりの合計（絵の対角線を 1 とする）
Plus は plus_reveal の再生をそのまま 1 コマずつ進める。Pro は道具の操作（fill_ops・line_ops）を、1 コマに筆が進む道のり
（CHUNK 画素）ごとに区切って塗る（ToolPlayer がコマごとに進める道のりの代わり。私の推測の値）。
直す前（0.1.205）と後の数字は、各試験の注釈に書く。
"""
import math
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

SIZE = 320
CHUNK = 10.0
INK = (30, 20, 20)


def figure(lines_only=False):
    """人物らしい形の絵（顔・髪・胴・腕の線、背景と地面）。lines_only は線だけの絵（塗りの前の工程）"""
    s = SIZE / 320
    im = Image.new("RGB", (SIZE, SIZE), "white" if lines_only else (235, 240, 250))
    d = ImageDraw.Draw(im)
    w = max(2, int(3 * s))

    def box(*v):
        return [int(x * s) for x in v]
    if not lines_only:
        d.rectangle([0, int(250 * s), SIZE, SIZE], fill=(120, 170, 110))
    d.ellipse(box(100, 40, 220, 170), fill=None if lines_only else (250, 215, 190), outline=INK, width=w)
    if lines_only:
        d.arc(box(90, 25, 230, 150), 180, 360, fill=INK, width=w)
    else:
        d.pieslice(box(90, 25, 230, 150), 180, 360, fill=(90, 60, 40), outline=INK, width=w)
    body = [tuple(box(110, 170)), tuple(box(210, 170)), tuple(box(240, 300)), tuple(box(80, 300))]
    d.polygon(body, fill=None if lines_only else (60, 90, 200), outline=INK)
    d.line([tuple(box(80, 300)), tuple(box(30, 200))], fill=INK, width=w)
    return im


def marks(n=6):
    """離れた短い線が並ぶ絵（髪の毛先や柄のような細かい所）"""
    im = Image.new("RGB", (SIZE, SIZE), "white")
    d = ImageDraw.Draw(im)
    step = SIZE / (n + 1)
    for i in range(n):
        for j in range(n):
            x, y = step * (j + 1), step * (i + 1)
            d.line([(x - step * .25, y - step * .2), (x + step * .25, y + step * .2)], fill=INK, width=2)
    return im


PLACES = ((40, 40, 130, 130), (190, 40, 280, 130), (40, 190, 130, 280), (190, 190, 280, 280))


def dense_places():
    """線の密集した場所が 4 つ離れて並ぶ絵（顔、手、髪の束、服のしわ）。行の順に描くと、上の 2 つの場所を行き来する"""
    im = Image.new("RGB", (SIZE, SIZE), "white")
    d = ImageDraw.Draw(im)
    # 顔: 輪郭と目と口と前髪
    d.ellipse((50, 50, 120, 120), outline=INK, width=2)
    d.ellipse((68, 75, 76, 83), outline=INK, width=2)
    d.ellipse((94, 75, 102, 83), outline=INK, width=2)
    d.arc((75, 90, 95, 105), 20, 160, fill=INK, width=2)
    for i in range(5):
        d.line((60 + 11 * i, 52, 66 + 11 * i, 70), fill=INK, width=2)
    # 手: 手のひらと 5 本の指
    d.ellipse((205, 85, 255, 125), outline=INK, width=2)
    for i in range(5):
        d.line((208 + 11 * i, 86, 200 + 14 * i, 45), fill=INK, width=2)
    # 髪の束: 並んだ曲線
    for i in range(7):
        d.arc((45 + 6 * i, 195, 115 + 6 * i, 275), 200, 320, fill=INK, width=2)
    # 服のしわ
    for i in range(6):
        d.line((200 + 12 * i, 200, 210 + 12 * i, 270), fill=INK, width=2)
    return im


def stroke_list(frames):
    """コマの表を、ストローク（筆を上げずに続くコマの、新しく出た画素の重心の表）に分ける"""
    out, lifted = [], True
    for f in frames:
        if f is None:
            lifted = True
            continue
        ys, xs = np.nonzero(f)
        if lifted or not out:
            out.append([])
        out[-1].append((float(xs.mean()), float(ys.mean())))
        lifted = False
    return out


def returns_to_places(strokes):
    """場所（PLACES の枠）を離れたあとで、また同じ場所に戻ったストロークの数"""
    seen, now, back = set(), None, 0
    for st in strokes:
        x, y = st[len(st) // 2]
        place = next((i for i, (x0, y0, x1, y1) in enumerate(PLACES) if x0 <= x <= x1 and y0 <= y <= y1), None)
        if place is None or place == now:
            continue
        if place in seen:
            back += 1
        seen.add(place)
        now = place
    return back


def breaks_in_strokes(strokes):
    """1 本のストロークの中で、筆先が跳んだ（コマの間で対角線の 5% より遠くへ移った）所の数"""
    far = 0.05 * math.hypot(SIZE, SIZE)
    return sum(1 for st in strokes for a, b in zip(st, st[1:]) if math.dist(a, b) > far)


def replay_frames(replay):
    """plus_reveal の再生を 1 歩ずつ進め、歩ごとに新しく出た画素（None は筆を上げた所）"""
    prev = np.asarray(replay.remaining) > 0
    out = []
    for step in replay.steps:
        now = np.asarray(replay.remaining) > 0
        new = prev & ~now
        prev = now
        if step is None:
            out.append(None)
        if new.any():
            out.append(new)
    return out


def op_frames(ops):
    """道具の操作を、CHUNK 画素の道のりごとのコマに区切り、コマごとに新しく塗った画素にする（操作の間は筆を上げる）"""
    painted = np.zeros((SIZE, SIZE), bool)
    out = []
    for op in ops:
        out.append(None)
        r = max(1.0, op.size / 2)
        cuts = list(np.arange(0, op.length, CHUNK)) + [op.length]
        for a, b in zip(cuts, cuts[1:] or [op.length]):
            sel = op.points[(op.arc >= a) & (op.arc <= b)]
            if not len(sel):
                sel = op.points[[min(len(op.points) - 1, int(np.searchsorted(op.arc, a)))]]
            m = Image.new("L", (SIZE, SIZE))
            dr = ImageDraw.Draw(m)
            seq = [tuple(p) for p in sel]
            if len(seq) > 1:
                dr.line(seq, fill=255, width=int(2 * r))
            for x, y in seq:
                dr.ellipse([x - r, y - r, x + r, y + r], fill=255)
            mm = np.asarray(m) > 0
            new = mm & ~painted
            painted |= mm
            if new.any():
                out.append(new)
            if len(op.points) == 1:
                break
    return out


def motion(frames):
    """コマの表から、行の往復の数・孤立した点の数・飛ぶ距離の合計（対角線を 1 とする）"""
    diag = math.hypot(SIZE, SIZE)
    cents, lift_before, lifted = [], [], True
    for f in frames:
        if f is None:
            lifted = True
            continue
        ys, xs = np.nonzero(f)
        cents.append((xs.mean(), ys.mean()))
        lift_before.append(lifted)
        lifted = False
    cents = np.array(cents)
    strokes = []
    for i in range(len(cents)):
        if lift_before[i] or not strokes:
            strokes.append([i])
        else:
            strokes[-1].append(i)
    jumps = [math.dist(cents[a[-1]], cents[b[0]]) for a, b in zip(strokes, strokes[1:])]
    dots = sum(1 for st in strokes if len(st) == 1)
    runs, cur = [], None
    for i, v in enumerate(np.diff(cents, axis=0)):
        length = float(np.hypot(*v))
        if length < 1e-6:
            continue
        if cur is not None and float(np.dot(v / length, cur["dir"])) > 0.8:
            cur["vec"] = cur["vec"] + v
            cur["dir"] = cur["vec"] / max(1e-6, float(np.hypot(*cur["vec"])))
            cur["end"], cur["k"] = i + 1, cur["k"] + 1
        else:
            cur = {"vec": v.copy(), "dir": v / length, "start": i, "end": i + 1, "k": 1}
            runs.append(cur)
    runs = [r for r in runs if r["k"] >= 2 and float(np.hypot(*r["vec"])) >= 0.04 * diag]

    def back(a, b):
        if b["start"] - a["end"] > 3 or float(np.dot(a["dir"], b["dir"])) >= -0.85:
            return False
        off = cents[(b["start"] + b["end"]) // 2] - cents[(a["start"] + a["end"]) // 2]
        return abs(float(off[0] * -a["dir"][1] + off[1] * a["dir"][0])) < 0.1 * diag
    recip, streak = 0, 0
    for f in [back(a, b) for a, b in zip(runs, runs[1:])] + [False]:
        if f:
            streak += 1
            continue
        if streak >= 3:   # 1〜2 回の折り返しは、細い形に沿って行って戻る筆なので数えない
            recip += streak
        streak = 0
    return {"strokes": len(strokes), "reciprocations": recip, "dots": dots,
            "jump_sum": float(np.sum(jumps)) / diag if jumps else 0.0}


class ProStrokeOrderTest(unittest.TestCase):
    def test_fill_follows_shapes_without_dotting(self):
        """Pro の塗り（fill_ops）は、形ごとに形に沿った続いたストロークで塗る。
        直す前はストローク 597 本のうち 463 本が 1 コマの点、飛ぶ距離の合計は対角線の 31.2 倍。縁を通る道が描いてはいけない所に
        かすかに触れるたびに 1〜3 画素ずつ筆を上げ（tool_fit.fit_ops）、縁の一周が 1 画素ほどのかけらに切れていた。
        直したあとは 162 本、点 35 本、飛ぶ距離 19.9 倍"""
        from atelier.paint.fill_ops import fill_ops, smooth_colors
        from atelier.paint.tool_ops import rgb_on_white
        ops = fill_ops(smooth_colors(rgb_on_white(figure())), rgb_on_white(figure(lines_only=True)), "brush")
        m = motion(op_frames(ops))
        self.assertEqual(m["reciprocations"], 0, m)
        self.assertLessEqual(m["dots"], 0.3 * m["strokes"], m)
        self.assertLessEqual(m["jump_sum"], 25.0, m)

    def test_lines_go_to_the_nearest_branch(self):
        """Pro の線（line_ops）は、枝を今の筆の位置から近い順に引く。直す前は枝を左上から行の順に取り出したまま引き、
        左右の枝を左・右・左と往復した（飛ぶ距離の合計 8.0 倍）。直したあとは 2.8 倍"""
        from atelier.paint.line_ops import line_ops
        from atelier.paint.tool_ops import rgb_on_white
        m = motion(op_frames(line_ops(rgb_on_white(figure(lines_only=True)), "pen")))
        self.assertEqual(m["reciprocations"], 0, m)
        self.assertLessEqual(m["jump_sum"], 4.0, m)

    def test_thick_line_lanes_do_not_go_back_and_forth(self):
        """道具より太い線を何本かの帯で引くとき、帯ごとに向きを逆にして線の上を往復しない"""
        from atelier.paint.line_ops import line_ops
        from atelier.paint.tool_ops import rgb_on_white
        m = motion(op_frames(line_ops(rgb_on_white(marks()), "pen")))
        self.assertEqual(m["reciprocations"], 0, m)


class PlaceTest(unittest.TestCase):
    """線の密集した所（顔・手・髪の束）は、その場所の線を全部描き終えてから、近い次の場所へ移る。1 本のストロークは
    始点から終点まで続いた道で引く。直す前（0.1.205）は、Pro の線で同じ場所に戻る回数が 3 回、Plus の線で 13 回"""

    @classmethod
    def setUpClass(cls):
        from tests.test_uifix import app
        app()

    def test_pro_lines_finish_each_place_before_leaving(self):
        from atelier.paint.line_ops import line_ops
        from atelier.paint.tool_ops import rgb_on_white
        ops = line_ops(rgb_on_white(dense_places()), "pen")
        strokes = stroke_list(op_frames(ops))
        self.assertEqual(returns_to_places(strokes), 0)
        self.assertEqual(breaks_in_strokes(strokes), 0)
        for op in ops:   # 1 本の道の点は続いている（点の間が 3 画素より空かない）
            gaps = np.hypot(*np.diff(op.points, axis=0).T) if len(op.points) > 1 else np.zeros(0)
            self.assertLessEqual(float(gaps.max(initial=0.0)), 3.0)

    def test_plus_lines_finish_each_place_before_leaving(self):
        from atelier.paint.plus_reveal import InkTraceReplay
        im = dense_places()
        strokes = stroke_list(replay_frames(InkTraceReplay(Image.new("RGB", im.size, "white"), im, [], im.size)))
        self.assertEqual(returns_to_places(strokes), 0)
        self.assertEqual(breaks_in_strokes(strokes), 0)


class PlusStrokeOrderTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from tests.test_uifix import app
        app()

    def test_ink_is_not_printed_row_by_row(self):
        """Plus の線の残り（_remaining_lines）は、近い線へ順に移る。直す前は細線化の線を左上から行の順に描き、
        行の終わりから次の行の始めへ戻った（飛ぶ距離の合計 4.8 倍。直したあとは 2.8 倍）"""
        from atelier.paint.plus_reveal import InkTraceReplay
        im = marks()
        m = motion(replay_frames(InkTraceReplay(Image.new("RGB", im.size, "white"), im, [], im.size)))
        self.assertEqual(m["dots"], 0, m)
        self.assertLessEqual(m["jump_sum"], 3.5, m)

    def test_color_is_painted_one_color_at_a_time_near_first(self):
        """Plus の塗り（ColorReplay）は、1 色の所を近い順に塗り終えてから次の色へ移る。直す前は色の所を濃さと大きさの順に
        並べて色を替えながら跳び回り、色の境目の中間の色を 1 色ずつ巡った（ストローク 58 本、点 6 本、行の往復 3 回、
        飛ぶ距離の合計 14.3 倍。直したあとは 34 本、5 本、0 回、7.1 倍）"""
        from atelier.paint.plus_reveal import ColorReplay
        im = Image.new("RGB", (SIZE, SIZE), (240, 235, 225))
        d = ImageDraw.Draw(im)
        step = SIZE / 6
        for i in range(5):
            for j in range(5):
                x, y = step * (j + 1), step * (i + 1)
                d.ellipse([x - step * .3, y - step * .3, x + step * .3, y + step * .3],
                          fill=[(200, 60, 60), (60, 120, 200)][(i + j) % 2])
        m = motion(replay_frames(ColorReplay(Image.new("RGB", im.size, "white"), im)))
        self.assertEqual(m["reciprocations"], 0, m)
        self.assertLessEqual(m["dots"], 5, m)
        # 筆の太さを形の幅に合わせ、形の外へ 1 画素も出さないことにした（利用者の指示）。丸と丸の間や絵の端に残る細い背景を
        # 細い筆で拾いに行くので、移る距離の合計は 19.5 前後になった（形からはみ出す太い筆では 7〜9.8）。
        # 色を替えながら跳び回る崩れは、往復 0 と色の数だけの切り替え（test_plus_path_replay）で見る。ここは測った値の上に
        # 少しの余裕を置き、細い所の拾い方が今より遠回りになったら落ちるようにする
        self.assertLessEqual(m["jump_sum"], 21.0, m)


if __name__ == "__main__":
    unittest.main()
