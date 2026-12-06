"""指の数の検品（tools/gen/hands.py の count_fingers）。手の模型は点をいつも 5 本に置くので、
付け根から先まで続く手の色の筋で数える。描いた手で 4 本・5 本（6 本指）を見分けるか、
指の外に重なった同じ色の体の肌や髪を指と数えないか、読めない手で数を言い切らないかを確かめる"""
import os
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "gen"))

SKIN = np.array([240.0, 200.0, 180.0])
LINE = np.array([60.0, 30.0, 30.0])


def _lm(xs, base=260, step=46):
    """人差し指〜小指の点を、4 本の x に縦に置く（指先が上）"""
    lm = np.zeros((21, 2))
    lm[0] = (np.mean(xs), 400)
    for f, x in zip((5, 9, 13, 17), xs):
        for j in range(4):
            lm[f + j] = (x, base - j * step)
    return lm


def _four(xs):
    """n 本の指の中心から、模型が点を置く 4 本を選ぶ（6 本指でも模型は 4 本に広げて置く）"""
    return [xs[0], xs[len(xs) // 3], xs[(2 * len(xs)) // 3], xs[-1]]


def hand(n: int, gap: int = 6, width: int = 14):
    """肌色の手のひら（下）と、その上に n 本の指（白地の上の縦の筋）。指の付け根は y=260、指先は y=120"""
    a = np.full((448, 448, 3), 255.0)
    x0 = 224 - (n * width + (n - 1) * gap) // 2
    a[260:400, x0 - 10:x0 + n * (width + gap) + 10] = SKIN
    for i in range(n):
        x = x0 + i * (width + gap)
        a[120:262, x:x + width] = SKIN
    xs = [x0 + i * (width + gap) + width / 2 for i in range(n)]
    return a, _lm(_four(xs)), SKIN


def anime_hand(n: int, width: int = 24, back=SKIN, line: int = 2):
    """アニメの絵の手。指は隙間なく並び、指どうしを暗い線だけで区切る。手の外（back）も肌色にすると、
    体の肌に重なった手になる（前の数え方は、ここを指と数えて 4 本の手を 5〜6 本と言った）"""
    a = np.empty((448, 448, 3))
    a[:] = back
    x0 = 224 - n * width // 2
    a[262:400, x0:x0 + n * width] = SKIN
    for i in range(n):
        x = x0 + i * width
        a[110:264, x:x + width] = SKIN
        a[110:264, x:x + line] = LINE                       # 指の左の輪郭
        a[108:110, x:x + width] = LINE                      # 指先
    a[110:400, x0 + n * width:x0 + n * width + line] = LINE   # 一番右の指と手のひらの輪郭
    a[262:400, x0:x0 + line] = LINE
    xs = [x0 + i * width + width / 2 for i in range(n)]
    return a, _lm(_four(xs), base=262, step=48), SKIN


class FingerCountTest(unittest.TestCase):
    def test_counts(self):
        from hands import count_fingers
        for n in (4, 5):
            a, lm, skin = hand(n)
            self.assertEqual(count_fingers(a, lm, skin)["count"], n)

    def test_closed_fingers_are_not_counted(self):
        from hands import count_fingers
        a, lm, skin = hand(4, gap=0)
        self.assertIsNone(count_fingers(a, lm, skin)["count"])   # 隙間が無い手は数えない（数え違いで落とさない）

    def test_fingers_split_by_lines(self):
        """隙間の無い指を、間の暗い線で分ける"""
        from hands import count_fingers
        for n in (4, 5):
            a, lm, skin = anime_hand(n, back=np.array([255.0, 255.0, 255.0]))
            self.assertEqual(count_fingers(a, lm, skin)["count"], n)

    def test_body_skin_around_hand_is_not_a_finger(self):
        """手が同じ色の体の肌に重なっても、輪郭の外の肌を指と数えない（4 本の手を 5〜6 本と言った）"""
        from hands import count_fingers
        for n in (4, 5):
            a, lm, skin = anime_hand(n, back=SKIN)
            self.assertEqual(count_fingers(a, lm, skin)["count"], n)
        a, lm, skin = anime_hand(4, back=SKIN * 0.97)          # 少し暗い肌（影の中の体）
        self.assertEqual(count_fingers(a, lm, skin)["count"], 4)

    def test_bent_fingers_are_not_counted(self):
        """握った手は数えない（握り拳を 3 本と数えた）"""
        from hands import count_fingers
        a, lm, skin = anime_hand(4)
        lm[11] = lm[10] + (30, 10)                              # 中指の先を横へ折る
        lm[12] = lm[11] + (10, 30)
        self.assertIsNone(count_fingers(a, lm, skin)["count"])

    def test_tilted_points(self):
        """模型の点が指の中心から少しずれ、傾いても数が変わらない"""
        from hands import count_fingers
        rng = np.random.default_rng(0)
        for n in (4, 5):
            a, lm, skin = anime_hand(n, back=SKIN)
            for _ in range(5):
                j = lm + rng.normal(0, 3, lm.shape)
                self.assertEqual(count_fingers(a, j, skin)["count"], n)


def leaning_hand(n: int, slope: float, width: int = 10, spacing: int = 40):
    """指が模型の点の扇から傾いた手。点は縦に並べ、描いた指は付け根から先へ slope の傾きで横へずらす（真ん中で点と重なる）。
    暗い地の上に置く（白い地では、細い指の真ん中が両側の白より暗い谷になり、筋が切れる）"""
    from PIL import Image, ImageDraw
    skin = tuple(int(v) for v in SKIN)
    im = Image.new("RGB", (448, 448), (80, 90, 110))
    d = ImageDraw.Draw(im)
    xs = [224 - (n - 1) * spacing / 2 + i * spacing for i in range(n)]
    mid = 262 - 0.5 * 144
    d.rectangle((xs[0] - width, 262, xs[-1] + width, 400), fill=skin)
    for x in xs:
        d.line([(x - slope * (270 - mid), 270), (x - slope * (100 - mid), 100)], fill=skin, width=width)
    return np.asarray(im, float), _lm(_four(xs), base=262, step=48), SKIN


class LeaningFingersTest(unittest.TestCase):
    """点の扇が指から傾いた手（B-172）。同じ指の筋が線ごとに筋の幅の半分より横へ動くと、前のつなぎ方では指が切れ切れになり、
    どの線にも 4 本の筋があるのに「指が 0 本にしか見えない」「切った線ごとに数が揺れる」と読めなかった"""

    def test_counts_leaning_fingers(self):
        from hands import count_fingers
        for n in (4, 5):
            for slope in (0.3, 0.4, 0.5):
                a, lm, skin = leaning_hand(n, slope, spacing=40 if n == 4 else 30)
                with self.subTest(n=n, slope=slope):
                    r = count_fingers(a, lm, skin)
                    self.assertEqual(r["count"], n, r)   # 6 本指（親指の外に 5 本）は 5 本と読む

    def test_order_read_does_not_guess(self):
        """並びの順で読み直しても、数がそろわない線や、筋が隣の筋の所まで動く線では数を言い切らない"""
        from hands import _order_read
        steady = [[(0, 10), (40, 10), (80, 10), (120, 10)]] * 5
        self.assertEqual(len(_order_read(steady)), 4)
        self.assertIsNone(_order_read([[(0, 10), (40, 10), (80, 10), (120, 10), (160, 10)]] * 3 + [[(0, 10), (40, 10), (80, 10)]] * 2))
        jump = [[(0, 10), (40, 10), (80, 10), (120, 10)], [(25, 10), (65, 10), (105, 10), (145, 10)]] * 2 + [[(0, 10)]]
        self.assertIsNone(_order_read(jump))
        self.assertIsNone(_order_read([[(0, 10), (40, 10)]] * 5))   # 2 本以下は、重なって隠れた指と見分けられない


def line_hand(n: int, width: int = 16, gap: int = 12, ink: float = 70.0, closed: bool = True, tips: bool = True):
    """線の絵（ラフ画・アタリ）の手。白い紙に、指と手のひらの輪郭だけを暗い線で描く。手の中も指の間も紙の白。
    closed=False は、手のひらの左の線が手首より上で途切れ、手の中が紙の外とつながる手（線が閉じていない手）。
    tips=False は、指先の線を描かず、指の間を暗く塗った手（アタリで多い描き方。指先が手の外へ開いている）"""
    a = np.full((448, 448, 3), 255.0)
    x0 = 224 - (n * width + (n - 1) * gap) // 2
    x1 = x0 + n * width + (n - 1) * gap
    a[262:264, x0 - 10:x1 + 10] = ink                 # 手のひらの上の線（指の付け根で切る）
    a[262:400, x0 - 12:x0 - 10] = ink                 # 手のひらの左の線
    a[262:400, x1 + 10:x1 + 12] = ink                 # 手のひらの右の線
    if not closed:
        a[290:340, x0 - 12:x0 - 10] = 255.0           # 左の線が途切れる
    a[398:400, x0 - 12:x1 + 12] = ink                 # 手のひらの下の線
    for i in range(n):
        x = x0 + i * (width + gap)
        a[110:264, x:x + 2] = ink                     # 指の左の線
        a[110:264, x + width - 2:x + width] = ink     # 指の右の線
        if tips:
            a[110:112, x:x + width] = ink             # 指先
        elif i < n - 1:
            a[110:262, x + width:x + width + gap] = ink   # 指の間を塗る
        a[262:264, x + 2:x + width - 2] = 255.0       # 指の付け根は手のひらへ開く
    xs = [x0 + i * (width + gap) + width / 2 for i in range(n)]
    return a, _lm(_four(xs), base=262, step=48), np.array([255.0, 255.0, 255.0])


class LineArtFingersTest(unittest.TestCase):
    """線の絵の手（B-172）。手の中も指の間も紙の白なので、手の色の筋では指と隙間を分けられず、指 4 本と隙間 3 つを
    7 本の筋と数えていた。線に囲まれて手のひらとつながった所（line_inside）を手として、指の形を数える"""

    def test_counts_fingers_enclosed_by_lines(self):
        from hands import count_fingers, is_line_art, line_inside
        for n in (4, 5):
            a, lm, paper = line_hand(n)
            with self.subTest(n=n):
                self.assertTrue(is_line_art(a))
                inside = line_inside(a, lm)
                self.assertIsNotNone(inside)
                self.assertEqual(count_fingers(a, lm, paper, inside=inside)["count"], n)   # 6 本指（親指の外に 5 本）は 5 本と読む

    def test_open_outline_is_not_read(self):
        """線が閉じずに手の中が紙の端までつながる手は、手の形を囲めないので None（線の読み方で数を言い切らない）"""
        from hands import line_inside
        a, lm, _paper = line_hand(4, closed=False)
        self.assertIsNone(line_inside(a, lm))

    def test_open_wrist_is_closed_by_the_wrist_cut(self):
        """手首の下の線が無く、手の中が袖・腕へつながる手。手首の点で区切るので、手の形として囲める（区切らないと、
        塗りが人の形全体に広がり、アタリの見本のどの手も囲めなかった）"""
        from hands import count_fingers, line_inside
        a, lm, paper = line_hand(4)
        a[392:448] = 255.0                     # 手首の点（y=400）の少し上から下を消す
        a[392:448, 224 - 70:224 - 68] = 70.0   # 腕の左右の線が紙の下の端まで続く
        a[392:448, 224 + 68:224 + 70] = 70.0
        inside = line_inside(a, lm)
        self.assertIsNotNone(inside)
        self.assertEqual(count_fingers(a, lm, paper, inside=inside)["count"], 4)

    def test_open_fingertips_are_read_inside_the_hand_points(self):
        """指先を線で閉じず、指の間を暗く塗る描き方（ラフ画・アタリの見本の手の多く）。線だけでは指先から手の外へ漏れるので、
        手の 21 の点を囲む形の中で塗り直して数える"""
        from hands import count_fingers, line_inside
        for n in (4, 5):
            a, lm, paper = line_hand(n, tips=False)
            lm[[8, 12, 16, 20]] = lm[[8, 12, 16, 20]] - (0, 6)   # 模型は指先の点を指先の少し内に置く
            with self.subTest(n=n):
                self.assertIsNone(line_inside(a, lm))
                inside = line_inside(a, lm, hull=True)
                self.assertIsNotNone(inside)
                self.assertEqual(count_fingers(a, lm, paper, inside=inside)["count"], n)

    def test_fill_writes_on_an_image_made_from_an_array(self):
        """Pillow 12 では配列から作った絵は読むだけで、floodfill が黙って何もしなかった（指先の開いた手が None になった）"""
        from hands import line_inside
        a, lm, _paper = line_hand(4, tips=False)
        inside = line_inside(a, lm, hull=True)
        self.assertIsNotNone(inside)
        self.assertGreater(int(inside.sum()), 1000)

    def test_colored_hand_is_not_line_art(self):
        from hands import is_line_art
        a, _lm_, _skin = anime_hand(4, back=np.array([90.0, 110.0, 160.0]))
        self.assertFalse(is_line_art(a))


class ReadAgainTest(unittest.TestCase):
    """ほかの切り出しでの読み直し（hands.read、B-172）。手の点を読む模型は切り出しの大きさと角度で点が指からずれ、
    同じ手が切り出しごとに違う崩れになった。崩れ無く指 4 本を数えた切り出しが READ_AGREE 以上あるときだけ通し、
    数えられなかった読み（曲げた指）や 1 つだけの読みでは通さないことを確かめる"""

    def _read(self, readings, rules="v6"):
        import hands
        from unittest import mock
        seq = iter(readings)
        cands = [(0.99 - 0.01 * i, object()) for i in range(len(readings))]

        def fake_measure(_c):
            bad, count = next(seq)
            return {"fingers": {"count": count}}, list(bad), None
        with mock.patch.object(hands, "crops", lambda im, box, rot: cands), \
                mock.patch.object(hands, "measure", fake_measure), mock.patch.object(hands, "RULES", rules):
            return hands.read(None, (0, 0, 10, 10), 0.0)[1]

    def _agree(self):
        import hands
        return hands.READ_AGREE

    def test_enough_clean_readings_pass(self):
        self.assertEqual(self._read([(["thumb 0.7"], 4)] + [([], 4)] * self._agree()), [])

    def test_too_few_clean_readings_do_not_pass(self):
        got = self._read([(["thumb 0.7"], 4)] + [([], 4)] * (self._agree() - 1) + [(["thumb 0.6"], 4)] * 3)
        self.assertEqual(got, ["thumb 0.7"])

    def test_uncounted_readings_do_not_pass(self):
        """曲げた指で数えなかった読み（count None で崩れの文が無い）は、読めた読みに入れない"""
        got = self._read([(["指を数えられない（揺れる）"], None)] + [([], None)] * (self._agree() + 2))
        self.assertEqual(got, ["指を数えられない（揺れる）"])

    def test_unreadable_is_not_read_again(self):
        got = self._read([(["読めない: 手らしさ 0.3"], None)] + [([], 4)] * self._agree())
        self.assertEqual(got, ["読めない: 手らしさ 0.3"])

    def test_old_rules_keep_first_reading(self):
        self.assertEqual(self._read([(["thumb 0.7"], 4)] + [([], 4)] * self._agree(), rules="v5"), ["thumb 0.7"])


class ShapeReaderTest(unittest.TestCase):
    """v8: 21 点の読み方が崩れと言った手を、手の形の読み手（hand_shape）で読み直して取り消す決まり（B-172）。
    取り消すのは、手らしさの高い切り出しのどれかで手の形が 5 本と読め、どの切り出しでも 6 本以上と読まなかったときだけ。
    読めない手、指が多い・薄い指と言った手は取り消さない（読めない手を通さない決まり、6 本指の見逃しを避ける）"""

    def _read(self, bad, shapes, rules="v8", least=None):
        import hands
        import hand_shape
        from unittest import mock
        seq = iter(shapes)
        n = len(shapes)
        cands = [((least if least is not None else 0.99) - 0.001 * i, object()) for i in range(max(n, 1))]
        first = iter([(list(bad), 4)] + [(list(bad), 4)] * 10)

        def fake_measure(_c):
            b, count = next(first)
            return {"fingers": {"count": count}}, b, None
        sq = np.tile(SKIN, (448, 448, 1))   # 色の絵の切り出し（線の絵の切り出しは手の形の読み手へ渡さない）
        with mock.patch.object(hands, "crops", lambda im, box, rot: cands), \
                mock.patch.object(hands, "measure", fake_measure), mock.patch.object(hands, "RULES", rules), \
                mock.patch.object(hands, "landmarks", lambda c: (sq, np.zeros((21, 2)), 0.99)), \
                mock.patch.object(hand_shape, "shape_read", lambda a, lm: next(seq)):
            return hands.read(None, (0, 0, 10, 10), 0.0)[1]

    FIVE = {"ws": {"tips": 5, "rings": [5, 5, 5], "ends": 5}}
    SIX = {"ws": {"tips": 6, "rings": [6, 6, 5], "ends": 6}}
    FOUR = {"ws": {"tips": 4, "rings": [4, 4, 4], "ends": 4}}
    UNCOUNTED = "指を数えられない（指が 2 本にしか見えない）"

    def test_five_in_every_crop_clears_the_point_reading(self):
        self.assertEqual(self._read([self.UNCOUNTED], [self.FIVE, self.FIVE]), [])

    def test_one_crop_that_is_not_five_keeps_the_break(self):
        """崩れた手でも、切り出しによっては手の形が 5 本に見える（指を消した・くっつけた手）。1 つでも 5 本でなければ残す"""
        self.assertEqual(self._read([self.UNCOUNTED], [self.FOUR, self.FIVE]), [self.UNCOUNTED])

    def test_rings_must_agree(self):
        """外形の山と骨組みの端点が 5 でも、円を横切る弧が 5 でなければ 5 本とみない（指をくっつけた手で、弧が 4 だった）"""
        f = {"ws": {"tips": 5, "rings": [4, 4, 5], "ends": 5}}
        self.assertEqual(self._read([self.UNCOUNTED], [f, f]), [self.UNCOUNTED])

    def test_six_in_any_crop_keeps_the_break(self):
        got = self._read(["指を数えられない（揺れる）"], [self.FIVE, self.SIX])
        self.assertEqual(got, ["指を数えられない（揺れる）"])

    def test_six_skeleton_ends_keep_the_break(self):
        """骨組みの端点が 6 本以上でも 6 本指の読みとして残す（指を写した手で、端点だけが 6 以上になった）"""
        f = {"ws": {"tips": 5, "rings": [5, 5, 5], "ends": 7}}
        self.assertEqual(self._read([self.UNCOUNTED], [self.FIVE, f]), [self.UNCOUNTED])

    def test_no_five_keeps_the_break(self):
        self.assertEqual(self._read([self.UNCOUNTED], [self.FOUR, self.FOUR]), [self.UNCOUNTED])

    def test_unreadable_and_extra_fingers_are_never_cleared(self):
        for why in ("読めない: 手らしさ 0.3", "指が多い（親指の外に 5 本。4 本のはず）", "指の間に薄い指がある（1 本）"):
            self.assertEqual(self._read([why], [self.FIVE] * 3), [why])

    def test_named_breaks_are_never_cleared(self):
        """指が足りない・くっついている・長さ・手の色の文は、手の形が 5 本でも取り消さない（数えられない手だけを読み直す）"""
        for bad in (["指が足りない（親指の外に 3 本。4 本のはず）"], ["指がくっついている（指 2 本分の幅の塊）"],
                    ["thumb 0.5"], ["indexの手の色 0.0（0.85〜1.01）"], ["index 0.64（0.75〜1.5）", self.UNCOUNTED]):
            self.assertEqual(self._read(bad, [self.FIVE] * 3), bad)

    def test_low_hand_likeness_crops_are_not_read(self):
        import hands
        self.assertEqual(self._read([self.UNCOUNTED], [self.FIVE], least=hands.SHAPE_LEAST - 0.1), [self.UNCOUNTED])

    def test_line_art_crops_are_not_read(self):
        """線の絵の切り出しは手の形の読み手へ渡さない（線の絵では試していない）"""
        import hands
        from unittest import mock
        with mock.patch.object(hands, "is_line_art", lambda a: True):
            self.assertEqual(self._read([self.UNCOUNTED], [self.FIVE] * 3), [self.UNCOUNTED])

    def test_old_rules_do_not_use_the_shape(self):
        self.assertEqual(self._read([self.UNCOUNTED], [self.FIVE] * 3, rules="v7"), [self.UNCOUNTED])


@unittest.skipUnless(__import__("importlib").util.find_spec("skimage"), "scikit-image が無い")
class ShapeCountTest(unittest.TestCase):
    """手の形の読み手（hand_shape.shape_read）が、6 本指の手を 6 本以上と読み、5 本の手を 6 本以上と読まないこと。
    6 本以上の読みは、21 点の読み方の崩れを取り消さない拒否に使う（6 本指の手を見逃さないため）"""

    @staticmethod
    def _hand(n):
        """色の背景の上に、輪郭の線で囲んだ手（親指と、親指の外に n 本）"""
        from PIL import Image, ImageDraw
        skin, line = (240, 200, 180), (60, 30, 30)
        im = Image.new("RGB", (448, 448), (120, 150, 200))
        d = ImageDraw.Draw(im)
        cx, cy = 224, 300
        d.ellipse((cx - 75, cy - 70, cx + 75, cy + 70), fill=skin, outline=line, width=3)
        d.rectangle((cx - 40, cy + 50, cx + 40, 448), fill=skin, outline=line, width=3)
        for a in np.radians(np.linspace(-60, 60, n)):
            p0, p1 = (cx + 50 * np.sin(a), cy - 50 * np.cos(a)), (cx + 150 * np.sin(a), cy - 150 * np.cos(a))
            d.line(p0 + p1, fill=line, width=26)
            d.line(p0 + p1, fill=skin, width=20)
        d.line((cx - 60, cy + 10, cx - 150, cy - 30), fill=line, width=28)
        d.line((cx - 60, cy + 10, cx - 150, cy - 30), fill=skin, width=22)
        d.ellipse((cx - 70, cy - 60, cx + 70, cy + 60), fill=skin)
        lm = np.zeros((21, 2))
        lm[0] = (cx, cy + 80)
        for f, a in zip((5, 9, 13, 17), np.radians(np.linspace(-45, 45, 4))):
            for j in range(4):
                lm[f + j] = (cx + (55 + 30 * j) * np.sin(a), cy - (55 + 30 * j) * np.cos(a))
        for j in range(1, 5):
            lm[j] = (cx - 60 - 20 * j, cy + 10 - 10 * j)
        return np.asarray(im).astype(float), lm

    def test_six_finger_hand_is_read_as_many(self):
        import hand_shape
        self.assertTrue(hand_shape.many(hand_shape.shape_read(*self._hand(5))))

    def test_five_finger_hand_is_not_read_as_many(self):
        import hand_shape
        f = hand_shape.shape_read(*self._hand(4))
        self.assertFalse(hand_shape.many(f))
        self.assertEqual(f["ws"]["tips"], 5)


WALL_LEFT = np.array([176.0, 151.0, 135.0])    # 肌に近い壁の色（手のひらの色との差の和が 120 より小さい）
WALL_RIGHT = np.array([167.0, 140.0, 122.0])   # 同じ壁の、少し暗い右の方（差の和が 120 を超える）
PALM = np.array([219.0, 175.0, 170.0])


def wall_hand(n: int, spread: bool = True):
    """肌に近い壁の前で、指を開いた手（親指の外に n 本）。指は暗い輪郭で囲み、指の間から壁が見える。
    n=3 のときは、模型が点を置くように、中指と薬指の点を 2 本目の指の両側に置き、人差し指と 2 本目の指の間の
    壁が中指の点のすぐ外に来るようにする（本物の Pro モードの回の最後の絵の右の手と同じ並び）"""
    a = np.empty((448, 448, 3))
    width = 24
    xs = [180, 230, 300] if n == 3 else [170, 214, 258, 302]
    edge = xs[1] + width // 2 + 3   # 壁は 2 本目の指の右から暗くなる（本物の絵の壁も右へ暗くなっていた）
    a[:, :edge] = WALL_LEFT
    a[:, edge:] = WALL_RIGHT
    a[262:400, xs[0] - width // 2 - 2:xs[-1] + width // 2 + 2] = PALM
    for x in xs:
        x0 = x - width // 2
        a[110:264, x0 - 2:x0 + width + 2] = LINE
        a[112:264, x0:x0 + width] = PALM
    lm = _lm([xs[0], xs[1] - 8, xs[1] + 8, xs[2]] if n == 3 else xs, base=262, step=48)
    return a, lm, PALM


class WallBehindFingersTest(unittest.TestCase):
    """肌に近い壁の前の手で、指の間から見える壁を指と数えない（B-173）。
    本物の回の最後の絵の右の手（親指と指 3 本）は、人差し指と 2 本目の指の間の壁（手のひらの色との差の和 102）を
    暗い輪郭に挟まれた手の色の筋と読み、指 4 本と数えて崩れを言わなかった"""

    def test_three_fingers_are_not_counted_as_four(self):
        from hands import count_fingers
        a, lm, palm = wall_hand(3)
        self.assertNotEqual(count_fingers(a, lm, palm)["count"], 4)

    def test_four_fingers_in_front_of_the_wall_are_counted(self):
        """直しで、壁の前の正しい手（親指の外に 4 本）を数えられなくしない"""
        from hands import count_fingers
        a, lm, palm = wall_hand(4)
        self.assertEqual(count_fingers(a, lm, palm)["count"], 4)


BLUE = np.array([120.0, 130.0, 150.0])
SHADE = np.array([181.0, 148.0, 152.0])   # 指の横のぼけた影（手のひらの色との差の和が 120 より小さい）
FAN_PALM = np.array([236.0, 175.0, 153.0])


def six_finger_hand():
    """青い背景の前の、親指の外に 5 本の指がある手。一番外の指の右に輪郭が無く、ぼけた影が背景へ少しずつ
    暗くなる（固定の見本 x06 の手と同じ形）。模型は点を 4 本に広げて置くので、端の指の点より外へ延ばした所は
    ほとんど影の色になる"""
    a = np.empty((448, 448, 3))
    a[:] = BLUE
    xs = [150, 200, 250, 300, 350]
    widths = [30, 30, 30, 30, 14]   # 一番外の指は細い（x06 の手の小指の側の指も細かった）
    a[262:400, xs[0] - 17:xs[-1] + 7] = FAN_PALM
    for x, width in zip(xs, widths):
        x0 = x - width // 2
        a[110:264, x0 - 2:x0 + width] = LINE
        a[112:264, x0:x0 + width] = FAN_PALM
    # 一番外の指の右: 輪郭の代わりに、影の色から背景の青へ 44 画素かけて暗くなる
    x1 = xs[-1] + widths[-1] // 2
    for k in range(44):
        a[110:400, x1 + k] = SHADE + (BLUE - SHADE) * (k / 43.0)
    return a, _lm(_four(xs), base=262, step=48), FAN_PALM


class ShadedEdgeFingerTest(unittest.TestCase):
    """指の間から見えた背景を指と数えない決まり（B-173 の v7）で、端の指とその横のぼけた影が 1 本の筋に
    つながった手の指を、背景と読んで落とさない。落とすと、6 本指の手の正しい診断（指が多い）が消え、
    どの切る線でも 1 本落ちる手では 6 本指の手を 4 本と数えて通す"""

    def test_six_finger_hand_is_counted_as_five(self):
        from hands import count_fingers
        a, lm, palm = six_finger_hand()
        self.assertEqual(count_fingers(a, lm, palm)["count"], 5)


def _images():
    """描いた絵で確かめる。絵はリポジトリに置かないので、ATELIER_FINGER_IMAGES に置き場があるときだけ流す"""
    d = os.environ.get("ATELIER_FINGER_IMAGES")
    return Path(d) if d else None


@unittest.skipUnless(_images(), "ATELIER_FINGER_IMAGES（描いた絵の置き場）が無い")
class FingerCountImageTest(unittest.TestCase):
    """手の枠ごとに、言ってはいけない数を確かめる。目で数えた本数（親指の外）は
    bk-comp の腰の手 4 本、bk-3-pose-depth-s7 の腰の手 4 本、同じ絵の上げた手 4 本。
    握った手（bk-comp の上げた手）は数えられない"""
    CASES = [("bk-comp.png", (431, 463, 557, 589), {None, 4}),
             ("bk-comp.png", (326, 41, 466, 180), {None}),
             ("bk-3-pose-depth-s7.png", (324, 8, 481, 165), {None, 4}),
             ("bk-3-pose-depth-s7.png", (457, 475, 552, 570), {None, 4})]

    def test_hands(self):
        try:
            from atelier.qc import hand_check as handcheck
            hands = handcheck._hands()
            hands._litert()
            if not handcheck.ensure_models(fetch=False):
                self.skipTest("手の模型が無い")
        except Exception as e:
            self.skipTest(f"検品の部品が無い（{e}）")
        from PIL import Image
        for name, box, allowed in self.CASES:
            f = _images() / name
            if not f.exists():
                continue
            im = Image.open(f).convert("RGB")
            res = handcheck.check(im, fetch=False)
            near = [h for h in res["hands"] if abs(h["box"][0] - box[0]) < 30 and abs(h["box"][1] - box[1]) < 30]
            for h in near:
                with self.subTest(name=name, box=box):
                    self.assertIn(h["measure"]["fingers"]["count"], allowed)


if __name__ == "__main__":
    unittest.main()
