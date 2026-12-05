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
