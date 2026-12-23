"""アタリは、構図ラフの上に、描き終わりの絵（土台）と体の点から測って計算した線だけを足す（利用者の指摘、2026-12-12）。

確かめること:
- 描く線は、頭の丸と十字・体の中心線・肩と腰の線・関節の印と手足の棒・測れたパースの線の種類だけ（頭身の区切り・手足の輪郭・
  仮に置いた目の高さを描かない。中心線と手足の棒は、測った関節と胴の真ん中を結ぶ物だけ。2026-12-12 の利用者の指示）
- 頭の丸の中心と大きさが、描き終わりの絵の頭と一致する（体の点の目がずれていても、絵から測る）
- 肩の線の傾きが、描き終わりの絵の肩の傾きと一致する（体の点の肩が水平でも、絵の肩が傾いていれば絵に合わせる）
- 関節の印は体の点の上にある
- アタリの工程（内訳・目印・線を測る・筆で描く）が、本物の土台と同じ大きさで SECONDS_MOST 秒を超えない
"""
import math
import os
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image  # noqa: E402

from atelier.ai import atari_guides as ag  # noqa: E402
from atelier.ai import atari_strokes, body_frame  # noqa: E402
from tests.test_rough_atari_strokes import BENT, HEAD, RAISED, SIDE, SIZE, STAND, doll  # noqa: E402

# 肩を傾けた人形（絵の肩の傾きは右肩から左肩への線の傾き）
TILT_DOWN = {**STAND, "right_shoulder": (102, 90), "left_shoulder": (154, 102)}
TILT_UP = {**STAND, "right_shoulder": (102, 100), "left_shoulder": (154, 92)}
ALLOWED = {"頭の形", "十字・縦", "十字・横", "中心線", "肩の線", "腰の線", "地面", "目の高さ", "消失点への線"}
STICKS = {f"{s}{limb}の軸" for s in ("右", "左") for limb in ("腕", "脚")}


def kinds_ok(what):
    return what in ALLOWED or what in STICKS or what.endswith(("の印", "の肉付き"))   # 肉付きは、絵の縁で測れた腕と脚の外形


def polyline(st):
    return [(p[0], p[1]) for p in st["points"]]


def one(strokes, what):
    got = [polyline(s) for s in strokes if s["what"] == what]
    return got[0] if got else None


def slope_deg(a, b):
    return math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))


class OnlyMeasuredLinesTest(unittest.TestCase):
    def test_only_the_four_kinds_are_drawn(self):
        for pose in (STAND, RAISED, BENT, SIDE):
            base = doll(pose)
            frame = body_frame.measure(base, points=pose)
            strokes, info = atari_strokes.strokes(base, frame)
            whats = {s["what"] for s in strokes}
            self.assertEqual({w for w in whats if not kinds_ok(w)}, set(), whats)
            for need in ("頭の形", "十字・縦", "十字・横", "肩の線" if pose is not SIDE else "右肩の印", "右膝の印", "左足首の印"):
                self.assertIn(need, whats)
            # 白い紙に地平線は無い: 目の高さは仮に置かず、描かない
            self.assertNotIn("目の高さ", whats)
            self.assertNotIn("目の高さ", info["unread"])   # 絵に無い物は引かなかった線に数えない（2026-12-12）
            self.assertEqual(info["assumed"], [])

    def test_no_points_and_no_parts_draws_no_figure_lines(self):
        """体の点も部位分けも無く、人物の頼みでもないときは、人物の線を当て推量で描かない（主役の輪郭や中心の印も描かない）。
        絵に写る物には、物ごとの当たり（形・向き・幅）だけを付ける"""
        base = doll(STAND)
        frame = body_frame.measure(base, points={})
        strokes, info = atari_strokes.strokes(base, frame)
        self.assertEqual({s["what"] for s in strokes} - {"地面", "目の高さ", "消失点への線", "物の当たり", "物の向きの軸", "物の幅の軸"},
                         set())
        self.assertNotIn("人物の骨組み", info["unread"])   # 絵に無い物は引かなかった線に数えない（2026-12-12）

    def test_guessed_points_are_measured_again_on_the_figure(self):
        """体の点が見当（figure_guess の比で置いた点）だけのときは、見当の位置ではなく、主役の形から測り直した肩・腰・膝・足首に引く。
        人形の正しい体の点から、肩と足首は頭の高さの 0.3 倍、腰と膝は 0.5 倍の内に来る（腰は股が服に隠れると背の比で置く）"""
        base = doll(STAND)
        frame = body_frame.measure(base, points=STAND)
        frame["measured"] = {**frame["measured"], "points": "guess"}
        strokes, info = atari_strokes.strokes(base, frame)
        whats = {s["what"] for s in strokes}
        self.assertLessEqual({"頭の形", "中心線", "肩の線", "腰の線", "右脚の軸", "左脚の軸"}, whats)
        self.assertEqual(info["skeleton"]["source"], "mask")
        H = frame["head_h"]
        for joint, key, near in (("肩", "shoulder", 0.3), ("腰", "hip", 0.5), ("膝", "knee", 0.5), ("足首", "ankle", 0.3)):
            for s_, n in (("右", "right"), ("左", "left")):
                mark = [s for s in strokes if s["what"] == f"{s_}{joint}の印"]
                self.assertTrue(mark, f"{s_}{joint}")
                xs = [p[0] for m in mark for p in m["points"]]
                ys = [p[1] for m in mark for p in m["points"]]
                c = ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2)
                t = STAND[f"{n}_{key}"]
                self.assertLess(((c[0] - t[0]) ** 2 + (c[1] - t[1]) ** 2) ** 0.5, near * H, f"{s_}{joint} {c} {t}")


class HeadMatchesThePictureTest(unittest.TestCase):
    def check(self, pose, points):
        base = doll(pose)
        frame = body_frame.measure(base, points=points)
        strokes, _info = atari_strokes.strokes(base, frame)
        ring = one(strokes, "頭の形")
        xs, ys = [p[0] for p in ring], [p[1] for p in ring]
        cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
        rx, ry = (max(xs) - min(xs)) / 2, (max(ys) - min(ys)) / 2
        # 描き終わりの絵の頭（人形の髪の楕円 HEAD）。顎の下の端はマフラーに 2 画素隠れている
        hx, hy = (HEAD[0] + HEAD[2] + 1) / 2, (HEAD[1] + HEAD[3] + 1) / 2
        hrx, hry = (HEAD[2] + 1 - HEAD[0]) / 2, (HEAD[3] + 1 - HEAD[1]) / 2
        size = 2 * hry
        self.assertLessEqual(math.hypot(cx - hx, cy - hy), 0.06 * size, (cx, cy, hx, hy))
        self.assertAlmostEqual(rx / hrx, 1.0, delta=0.08)
        self.assertAlmostEqual(ry / hry, 1.0, delta=0.08)
        # 十字は丸の中だけ
        for what in ("十字・縦", "十字・横"):
            for x, y in one(strokes, what):
                self.assertLessEqual(((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2, 1.05, what)

    def test_head_circle_center_and_size_match_the_picture(self):
        for pose in (STAND, RAISED, BENT, SIDE):
            with self.subTest(pose=sorted(pose.items())[3]):
                self.check(pose, pose)

    def test_head_is_measured_even_when_the_eye_points_are_off(self):
        """体の点の目が上や下にずれると、目と肩の間の比から出す頭の大きさが変わる。頭の丸は絵から測るので変わらない"""
        self.check(STAND, {**STAND, "left_eye": (138, 40), "right_eye": (118, 40)})
        self.check(STAND, {**STAND, "left_eye": (138, 52), "right_eye": (118, 52), "nose": (128, 58)})


class ShoulderTiltMatchesThePictureTest(unittest.TestCase):
    def tilt_of(self, pose, points):
        base = doll(pose)
        frame = body_frame.measure(base, points=points)
        strokes, _info = atari_strokes.strokes(base, frame)
        line = one(strokes, "肩の線")
        self.assertIsNotNone(line)
        return slope_deg(line[0], line[-1])

    def test_shoulder_line_tilt_matches_the_picture(self):
        for pose in (STAND, TILT_DOWN, TILT_UP):
            want = slope_deg(pose["right_shoulder"], pose["left_shoulder"])
            self.assertAlmostEqual(self.tilt_of(pose, pose), want, delta=1.5)
            # 体の点の肩が水平に読めていても（模型のずれ）、絵の肩の傾きに合わせる
            self.assertAlmostEqual(self.tilt_of(pose, STAND), want, delta=1.5)

    def test_raised_arm_does_not_tilt_the_shoulder_line(self):
        """腕を上げた絵では、肩の点の上の縁は腕の縁なので読まない（体の点の肩の傾きのまま）"""
        self.assertAlmostEqual(self.tilt_of(RAISED, RAISED), 0.0, delta=1.0)

    def test_joint_marks_are_on_the_points(self):
        base = doll(BENT)
        frame = body_frame.measure(base, points=BENT)
        strokes, _info = atari_strokes.strokes(base, frame)
        for s, name in (("右", "right"), ("左", "left")):
            for joint, key in (("肘", "elbow"), ("膝", "knee"), ("足首", "ankle")):
                marks = [polyline(st) for st in strokes if st["what"] == f"{s}{joint}の印"]
                self.assertEqual(len(marks), 2, (s, joint))
                x, y = BENT[f"{name}_{key}"]
                for q in marks:
                    mx = (q[0][0] + q[-1][0]) / 2
                    my = (q[0][1] + q[-1][1]) / 2
                    self.assertLessEqual(math.hypot(mx - x, my - y), 1.0, (s, joint))


class AtariTimeTest(unittest.TestCase):
    def test_atari_phase_is_within_the_time_limit(self):
        """本物の土台と同じ大きさ（768x1152）で、アタリの工程の仕事（内訳・目印・線を測る・筆で 1 本ずつ描く）が
        SECONDS_MOST 秒を超えない。直す前は同じ仕事に 4.8 秒かかっていた"""
        from atelier.paint import stroke_render
        k = 3
        base = doll(STAND).resize((SIZE[0] * k, SIZE[1] * k), Image.NEAREST)
        pts = {n: (x * k, y * k) for n, (x, y) in STAND.items()}
        ag.atari_info(base)   # 読み込みの初回の分（模型や部品の読み込み）は工程の時間に入れない
        t = time.perf_counter()
        ag.atari_info(base)
        frame = body_frame.measure(base, points=pts)
        strokes, _info = atari_strokes.strokes(base, frame)
        pic = stroke_render.render(strokes, base.size)
        took = time.perf_counter() - t
        self.assertLessEqual(took, atari_strokes.SECONDS_MOST, took)
        self.assertLess(pic.convert("L").getextrema()[0], 255)   # 筆で描いた線がある


if __name__ == "__main__":
    unittest.main()
