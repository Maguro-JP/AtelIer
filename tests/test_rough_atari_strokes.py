"""ラフ画とアタリを、鉛筆と色鉛筆のストロークの並びとして描くこと（F97）。

前のラフ画は出来上がった絵（土台）から線を抜いた絵で、まつ毛やひだまで入ったなぞり書きだった。
前のアタリは土台の部位の輪郭を部位ごとの色で塗った絵で、人物のまわりを色の点々の輪が囲むだけだった。
形（紙との差）だけから当て推量で作った骨組みは、上げた腕や曲げた脚で人物の上に乗らなかった。ここでは、
- 人物の骨組みは土台の体の 17 点から作り、関節の丸は渡した点の上、頭の丸は頭の大きさに合うこと（上げた腕・曲げた脚・横向きでも）
- ラフ画は鉛筆のストロークの並び（大きい形から、ゆるく重ねた長い線。顔の中や細部は描かない。主役の枠から外へ出ない）で、
  土台に細部を描き足してもストロークが変わらない（なぞり書きでない）こと
- アタリは 1 色の色鉛筆のストロークの並び（骨組みの線とパースの線。どれもつながった線）で、消失点を測れないときは
  人物の上を横切る線を引かず、足元の周りだけに短く引いて仮に置いたと残すこと
- 体の点が読めないときは人物の骨組みを描かず、主役の塊と箱と軸だけを描き、読めなかったと残すこと
- 窓へ渡る工程の絵（印 PHASE_TAG）に、その絵を描いたストロークの並び（strokes）が付き、土台の体の点を読む回数が増えないこと
- 模型が土台を描いている間は「ラフ画を描いています」と言わないこと
を確かめる。決まりの数字は docs/knowledge/tech/rough-and-atari.md の「機械で確かめる決まり」"""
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
from PIL import Image, ImageDraw  # noqa: E402

from atelier.ai import phases  # noqa: E402
from atelier.ai import atari_strokes, body_frame, rough_strokes  # noqa: E402
from tests.test_phase_tools import P, Rec, Clean  # noqa: E402

SIZE = (256, 384)
SKIN, HAIR, COAT, SKIRT, SHOE = (232, 190, 160), (60, 40, 30), (60, 90, 200), (200, 50, 50), (40, 40, 40)

# 人形の体の 17 点（人物から見た左右。right は画面の左）。腕を上げた形・脚を曲げた形・横向きを含む
STAND = {"nose": (128, 52), "left_eye": (138, 46), "right_eye": (118, 46), "left_ear": (148, 50), "right_ear": (108, 50),
         "right_shoulder": (102, 96), "left_shoulder": (154, 96), "right_elbow": (92, 150), "left_elbow": (164, 150),
         "right_wrist": (90, 200), "left_wrist": (166, 200), "right_hip": (112, 206), "left_hip": (144, 206),
         "right_knee": (114, 274), "left_knee": (142, 274), "right_ankle": (115, 340), "left_ankle": (141, 340)}
RAISED = {**STAND, "right_elbow": (78, 92), "right_wrist": (84, 40), "left_elbow": (186, 128), "left_wrist": (214, 82)}
BENT = {**STAND, "left_knee": (170, 252), "left_ankle": (160, 312)}
SIDE = {**STAND, "right_shoulder": (126, 96), "left_shoulder": (131, 96), "right_hip": (126, 206), "left_hip": (131, 206),
        "right_ear": (122, 50), "left_ear": (134, 50), "right_eye": (136, 46), "left_eye": (140, 46),
        "right_elbow": (120, 150), "left_elbow": (138, 150), "right_wrist": (124, 200), "left_wrist": (142, 200),
        "right_knee": (124, 274), "left_knee": (133, 274), "right_ankle": (124, 340), "left_ankle": (133, 340)}
HEAD = (102, 18, 154, 82)   # 人形の頭（髪を含む）の枠


def doll(points, details=False):
    """体の点から人形の土台の絵を描く。頭は HEAD の楕円、胴は肩と腰の四角、手足は関節を結ぶ太い線。
    details なら、まつ毛・ひだ・模様の細い線を描き足す（なぞり書きならラフ画が変わる所）"""
    im = Image.new("RGB", SIZE, "white")
    d = ImageDraw.Draw(im)
    p = points
    d.polygon([p["right_shoulder"], p["left_shoulder"], (p["left_hip"][0] + 4, p["left_hip"][1]),
               (p["right_hip"][0] - 4, p["right_hip"][1])], fill=COAT)
    d.polygon([(p["right_hip"][0] - 4, p["right_hip"][1] - 6), (p["left_hip"][0] + 4, p["left_hip"][1] - 6),
               (p["left_hip"][0] + 16, p["left_hip"][1] + 36), (p["right_hip"][0] - 16, p["right_hip"][1] + 36)], fill=SKIRT)
    for s in ("right", "left"):
        d.line([p[f"{s}_shoulder"], p[f"{s}_elbow"], p[f"{s}_wrist"]], fill=COAT, width=14)
        d.ellipse([p[f"{s}_wrist"][0] - 9, p[f"{s}_wrist"][1] - 9, p[f"{s}_wrist"][0] + 9, p[f"{s}_wrist"][1] + 9], fill=SKIN)
        d.line([p[f"{s}_hip"], p[f"{s}_knee"], p[f"{s}_ankle"]], fill=SKIN, width=16)
        a = p[f"{s}_ankle"]
        d.polygon([(a[0] - 8, a[1]), (a[0] + 8, a[1]), (a[0] + 11, a[1] + 16), (a[0] - 11, a[1] + 16)], fill=SHOE)
    d.ellipse(HEAD, fill=HAIR)
    d.ellipse([HEAD[0] + 7, HEAD[1] + 16, HEAD[2] - 7, HEAD[3]], fill=SKIN)
    if details:
        for k in range(6):   # まつ毛
            d.line([(114 + k * 5, 42), (116 + k * 5, 38)], fill=(10, 10, 10), width=1)
        for k in range(8):   # ひだ
            x = p["right_hip"][0] - 8 + k * 7
            d.line([(x, p["right_hip"][1] + 2), (x - 3, p["right_hip"][1] + 30)], fill=(120, 20, 20), width=1)
        for k in range(5):   # 模様
            d.ellipse([110 + k * 8, 120, 114 + k * 8, 124], fill=(250, 250, 120))
    return im


def length(stroke):
    pts = stroke["points"]
    return sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts, pts[1:]))


def center(stroke):
    xs = [q[0] for q in stroke["points"]]
    ys = [q[1] for q in stroke["points"]]
    return ((max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2)


def tags_of(shown, layer):
    return [im.info[phases.PHASE_TAG] for im in shown if im.info[phases.PHASE_TAG]["layer"] == layer]


def made(points):
    base = doll(points)
    frame = body_frame.measure(base, points=points)
    return base, frame, rough_strokes.strokes(base, frame), atari_strokes.strokes(base, frame)


class FrameFromPointsTest(unittest.TestCase):
    """骨組みは体の点から。関節の丸は渡した点の上、頭の丸は頭の大きさ、腕と脚の軸は点を結ぶ線の上"""

    def check_pose(self, points):
        base, frame, _rough, (atari, _info) = made(points)
        self.assertEqual(frame["kind"], "figure")
        H = frame["head_h"]
        side = {"右": "right", "左": "left"}
        joints = {"肩": "shoulder", "肘": "elbow", "手首": "wrist", "腰": "hip", "膝": "knee", "足首": "ankle"}
        seen = 0
        for s in atari:
            w = s["what"]
            if w.endswith("の丸") and w != "頭の丸":
                q = points[f"{side[w[0]]}_{joints[w[1:-2]]}"]
                c = center(s)
                self.assertLessEqual(math.hypot(c[0] - q[0], c[1] - q[1]), 0.15 * H, (w, c, q))
                seen += 1
        self.assertEqual(seen, 12)
        head = [s for s in atari if s["what"] == "頭の丸"][0]
        xs = [q[0] for q in head["points"]]
        ys = [q[1] for q in head["points"]]
        real_w, real_h = HEAD[2] - HEAD[0], HEAD[3] - HEAD[1]
        self.assertAlmostEqual((max(xs) - min(xs)) / real_w, 1.0, delta=0.15)
        self.assertAlmostEqual((max(ys) - min(ys)) / real_h, 1.0, delta=0.15)
        for s in atari:   # 腕と脚の軸の折れ目は、渡した関節の点
            if s["what"].endswith(("腕の軸", "脚の軸")):
                lim = "elbow" if "腕" in s["what"] else "knee"
                q = points[f"{side[s['what'][0]]}_{lim}"]
                near = min(math.hypot(x - q[0], y - q[1]) for x, y, _p in s["points"])
                self.assertLessEqual(near, 1.5, s["what"])
        return frame, atari

    def test_standing(self):
        self.check_pose(STAND)

    def test_raised_arms(self):
        self.check_pose(RAISED)

    def test_bent_leg(self):
        self.check_pose(BENT)

    def test_side_view_draws_no_short_shoulder_line(self):
        frame, atari = self.check_pose(SIDE)
        whats = [s["what"] for s in atari]
        self.assertNotIn("肩の線", whats)
        self.assertNotIn("腰の線", whats)

    def test_missing_elbow_draws_no_arm(self):
        pts = {k: v for k, v in STAND.items() if k != "left_elbow"}
        base = doll(STAND)
        frame = body_frame.measure(base, points=pts)
        rough = rough_strokes.strokes(base, frame)
        atari, info = atari_strokes.strokes(base, frame)
        self.assertNotIn("左腕の軸", [s["what"] for s in atari])
        self.assertIn("左腕の軸", info["unread"])
        self.assertFalse([s for s in rough if s["what"].startswith("左") and ("腕" in s["what"] or s["what"] == "左手")])


class RoughStrokesTest(unittest.TestCase):
    """ラフ画のストロークの決まり（大きな形・ゆるい重ね描き・細部なし・なぞり書きでない・主役の枠の中）"""

    @classmethod
    def setUpClass(cls):
        cls.base, cls.frame, cls.strokes, _a = made(RAISED)

    def test_count_and_long_lines(self):
        n = len(self.strokes)
        self.assertTrue(15 <= n <= 80, n)
        H = self.frame["head_h"]
        lens = sorted(length(s) for s in self.strokes)
        self.assertGreaterEqual(lens[len(lens) // 2], 0.5 * H, (lens, H))
        short = sum(1 for v in lens if v < 0.15 * H)
        self.assertLessEqual(short, 0.1 * n, (short, n))

    def test_large_forms_first_details_last(self):
        whats = [s["what"] for s in self.strokes]
        self.assertEqual(whats[0], "動きの線")
        self.assertEqual(whats[1], "頭")
        last_body = max(k for k, w in enumerate(whats) if w in ("胸", "骨盤") or w.endswith(("上腕", "前腕", "太もも", "すね")))
        hands = [k for k, w in enumerate(whats) if w.endswith(("手", "足"))]
        sil = [k for k, w in enumerate(whats) if w.startswith(("髪", "服"))]
        self.assertTrue(hands and sil, whats)
        self.assertGreater(min(hands), last_body)
        self.assertGreater(min(sil), last_body)

    def test_nothing_inside_the_face(self):
        """顔の中（目・まつ毛・口の所）に入るストロークが無い（頭の塊と動きの線は顔を囲む・通るので除く）"""
        fx0, fy0, fx1, fy1 = self.frame["face_box"]
        mx, my = (fx1 - fx0) * 0.2, (fy1 - fy0) * 0.2
        for s in self.strokes:
            if s["what"] in ("頭", "動きの線"):
                continue
            for x, y, _p in s["points"]:
                self.assertFalse(fx0 + mx < x < fx1 - mx and fy0 + my < y < fy1 - my, (s["what"], x, y))

    def test_stays_near_the_figure(self):
        """主役の枠から頭の高さの 0.3 倍より外へ出ない（人物より大きい丸や、画面の端まで伸びる線を出さない）"""
        H = self.frame["head_h"]
        x0, y0, x1, y1 = self.frame["subject_box"]
        for s in self.strokes:
            for x, y, _p in s["points"]:
                self.assertTrue(x0 - 0.3 * H - 0.5 <= x <= x1 + 0.3 * H + 0.5 and y0 - 0.3 * H - 0.5 <= y <= y1 + 0.3 * H + 0.5,
                                (s["what"], x, y))

    def test_details_on_the_base_do_not_change_the_rough(self):
        """土台にまつ毛・ひだ・模様を描き足しても、ラフ画のストロークは変わらない（土台の細かい縁をなぞらない）"""
        busy = doll(RAISED, details=True)
        again = rough_strokes.strokes(busy, body_frame.measure(busy, points=RAISED))
        self.assertEqual(again, self.strokes)

    def test_loose_overlap_on_main_forms(self):
        whats = [s["what"] for s in self.strokes]
        for name in ("頭", "胸", "髪"):
            self.assertGreaterEqual(whats.count(name), 2, (name, whats))

    def test_pencil_gray_and_pressure_light_at_the_ends(self):
        for s in self.strokes:
            self.assertEqual(s["tool"], "pencil")
            r, g, b = s["color"]
            self.assertLessEqual(max(r, g, b) - min(r, g, b), 20)
            ps = [p for _x, _y, p in s["points"]]
            self.assertTrue(all(0.0 < p <= 1.0 for p in ps))
            self.assertLess(ps[0], max(ps))

    def test_same_input_same_strokes(self):
        self.assertEqual(rough_strokes.strokes(self.base, self.frame), self.strokes)


class AtariStrokesTest(unittest.TestCase):
    """アタリのストロークの決まり（骨組みとパース、1 色、つながった線、頭身の区切り、仮の消失点は足元だけ）"""

    @classmethod
    def setUpClass(cls):
        cls.base, cls.frame, _r, (cls.strokes, cls.info) = made(STAND)

    def test_all_parts_of_the_frame_are_drawn(self):
        whats = [s["what"] for s in self.strokes]
        for need in ("頭身の区切り", "頭の丸", "十字・縦", "十字・横", "中心線", "肩の線", "腰の線",
                     "右腕の軸", "左腕の軸", "右脚の軸", "左脚の軸", "右手", "左手", "右足", "左足",
                     "地面", "目の高さ", "消失点への線", "箱の縦"):
            self.assertIn(need, whats, whats)

    def test_one_color_pencil_and_connected_lines(self):
        self.assertEqual({s["tool"] for s in self.strokes}, {"color_pencil"})
        self.assertEqual(len({tuple(s["color"]) for s in self.strokes}), 1)
        for s in self.strokes:
            pts = s["points"]
            self.assertGreaterEqual(len(pts), 2, s["what"])
            gap = max(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts, pts[1:]))
            self.assertLessEqual(gap, 2 * s["width"] + 1e-6, (s["what"], gap, s["width"]))

    def test_eye_level_and_ground_are_level_and_wide(self):
        for name in ("目の高さ", "地面"):
            st = [s for s in self.strokes if s["what"] == name][0]
            xs = [p[0] for p in st["points"]]
            ys = [p[1] for p in st["points"]]
            self.assertGreaterEqual(max(xs) - min(xs), 0.9 * SIZE[0])
            self.assertLessEqual(max(ys) - min(ys), 0.5)
        eye = [s for s in self.strokes if s["what"] == "目の高さ"][0]
        self.assertAlmostEqual(eye["points"][0][1], (STAND["left_eye"][1] + STAND["right_eye"][1]) / 2, delta=1)

    def test_assumed_vanishing_lines_stay_around_the_feet(self):
        """背景から消失点を測れない（白い紙）ときは、人物の上を横切る線を引かず、足元の周りだけに短く引いて、仮に置いたと残す"""
        H = self.frame["head_h"]
        fy = self.frame["feet_y"]
        self.assertTrue(self.info["assumed"], self.info)
        for s in self.strokes:
            if s["what"] in ("消失点への線", "箱の縦"):
                self.assertLessEqual(length(s), 0.85 * H, s["what"])
                for _x, y, _p in s["points"]:
                    self.assertGreaterEqual(y, fy - 0.85 * H)

    def test_head_ticks_are_one_head_apart(self):
        H = self.frame["head_h"]
        ticks = sorted(s["points"][0][1] for s in self.strokes if s["what"] == "頭身の区切り" and
                       abs(s["points"][0][1] - s["points"][-1][1]) < 1)
        self.assertGreaterEqual(len(ticks), 3, ticks)
        for a, b in zip(ticks, ticks[1:]):
            self.assertAlmostEqual(b - a, H, delta=0.1 * H)

    def test_no_traced_outline_of_the_figure(self):
        """人物の外形をなぞった閉じた輪が無い（頭の丸と関節の丸、手の楕円、足の台形は除く）"""
        for s in self.strokes:
            if s["what"] == "頭の丸" or s["what"].endswith(("の丸", "手", "足")):
                continue
            a, b = s["points"][0], s["points"][-1]
            closed = math.hypot(b[0] - a[0], b[1] - a[1]) < 2 and length(s) > 4 * s["width"]
            self.assertFalse(closed, s["what"])


class NoPointsTest(unittest.TestCase):
    """体の点が読めないとき（模型が無い、物の頼み）は人物の骨組みを当て推量で描かない"""

    def test_mass_rough_and_box_atari(self):
        base = doll(STAND)
        frame = body_frame.measure(base, points={})
        self.assertEqual(frame["kind"], "mass")
        rough = rough_strokes.strokes(base, frame)
        atari, info = atari_strokes.strokes(base, frame)
        rw = {s["what"] for s in rough}
        aw = {s["what"] for s in atari}
        self.assertIn("主役の塊", rw)
        self.assertIn("中心の軸", rw)
        self.assertFalse(rw & {"頭", "胸", "骨盤", "動きの線"}, rw)
        self.assertIn("主役の箱", aw)
        self.assertIn("中心の軸", aw)
        self.assertFalse(aw & {"頭の丸", "中心線", "肩の線", "右腕の軸"}, aw)
        self.assertIn("人物の骨組み", info["unread"])
        self.assertTrue(any("人物の骨組み" in u for u in frame["unread"]))


class PointsClean(Clean):
    """体の点を返す偽の検品（偽の描き手の 64x96 の人物に合わせた点）。点を読んだ絵を数える"""
    seen = []

    @classmethod
    def points(cls, image):
        cls.seen.append(image)
        s = 64 / 256
        return {"readable": True, "points": {k: (v[0] * s, v[1] * s) for k, v in STAND.items()}}


class PhasePicturesCarryStrokesTest(unittest.TestCase):
    """描く流れから窓へ渡るラフ画とアタリの絵が、ストロークで描いた絵であること"""

    @classmethod
    def setUpClass(cls):
        PointsClean.seen = []
        cls.shown, cls.said = [], []
        cls.painter = Rec()
        with TemporaryDirectory() as d:
            cls.got = phases.draw(cls.painter, P, 7, (64, 96), Path(d) / "k", say=cls.said.append, checks=PointsClean,
                                  on_preview=lambda im: cls.shown.append(im) if phases.PHASE_TAG in im.info else None)
        cls.seen = list(PointsClean.seen)

    def test_rough_tag_has_pencil_strokes(self):
        tags = tags_of(self.shown, "ラフ画")
        self.assertEqual(len(tags), 1)
        strokes = tags[0].get("strokes")
        self.assertTrue(strokes, tags[0])
        self.assertEqual({s["tool"] for s in strokes}, {"pencil"})
        self.assertEqual(strokes[0]["what"], "動きの線")   # 一番大きい動きの線から描く

    def test_atari_tag_has_one_color_pencil_strokes(self):
        tags = tags_of(self.shown, "アタリ")
        self.assertEqual(len(tags), 1)
        strokes = tags[0].get("strokes")
        self.assertTrue(strokes, tags[0])
        self.assertEqual({s["tool"] for s in strokes}, {"color_pencil"})
        self.assertEqual(len({tuple(s["color"]) for s in strokes}), 1)   # 部位ごとに色を分けない
        whats = {s["what"] for s in strokes}
        for need in ("頭の丸", "中心線", "右腕の軸", "目の高さ"):
            self.assertIn(need, whats)
        rec = [r for r in self.got["phases"] if r["phase"] == "アタリ"][0]["numbers"]["atari"]
        self.assertIn(rec["source"], ("parts", "mask"))   # 部位分けの内訳は記録に残す
        self.assertEqual(rec["strokes"]["frame"], "figure")

    def test_atari_picture_is_not_the_colored_part_outlines(self):
        """アタリのレイヤーの絵に、部位ごとの色（atari_guides.GUIDE_COLORS）の画素が残っていない"""
        from atelier.ai import atari_guides as ag
        im = [im for im in self.shown if im.info[phases.PHASE_TAG]["layer"] == "アタリ"][0]
        a = np.asarray(im.convert("RGB"), dtype=np.int16)
        for name, color in ag.GUIDE_COLORS.items():
            if name in ("axis", "shoes"):
                continue   # 灰は鉛筆の濃い所と見分けが付かない
            near = (np.abs(a - np.array(color, dtype=np.int16)).max(axis=2) <= 12).sum()
            self.assertLessEqual(int(near), 2, name)

    def test_saved_rough_picture_is_the_pencil_picture(self):
        """保存したラフ画の工程の絵は、窓へ渡した鉛筆の絵と同じ（検品が測る抜いたラフではない）"""
        rough = [im for im in self.shown if im.info[phases.PHASE_TAG]["layer"] == "ラフ画"][0]
        row = [r for r in self.got["phases"] if r["phase"] == "ラフ画"][0]
        self.assertEqual(row["numbers"]["rough"]["frame"], "figure")
        self.assertGreaterEqual(row["numbers"]["rough"]["strokes"], 15)
        self.assertEqual(rough.size, (64, 96))

    def test_base_points_are_read_once(self):
        """土台の体の点は 1 回だけ読む（ラフ画の確かめ・一覧・ラフ画とアタリのストロークが使い回す）"""
        base = self.seen[0]
        self.assertEqual(sum(1 for im in self.seen if im is base), 1, len(self.seen))

    def test_base_is_not_called_rough_while_the_model_paints(self):
        """模型が土台を描いている間は「ラフ画を描いています」と言わない。鉛筆が描くときに言う"""
        said = []

        class Marking(Rec):
            def paint(self, prompt, seed, on_step=None, **kw):
                said.append("<模型が描く>")
                return super().paint(prompt, seed, on_step=on_step, **kw)

        with TemporaryDirectory() as d:
            phases.draw(Marking(), P, 7, (64, 96), Path(d) / "k", say=said.append, checks=PointsClean)
        first = said.index("<模型が描く>")
        self.assertFalse([m for m in said[:first] if "ラフ画を描いています" in m], said[:first + 1])
        pencil = [k for k, m in enumerate(said) if m.startswith("ラフ画を描いています（鉛筆で")]
        self.assertTrue(pencil, said)
        self.assertGreater(pencil[0], first)


class StrokeRenderTest(unittest.TestCase):
    """ストロークをアプリの筆の部品（brush.stamp）で、1 本ずつ順に白い紙に描く"""

    def test_draws_each_stroke_in_order_with_its_color(self):
        from atelier.paint import stroke_render
        strokes = [
            {"tool": "pencil", "color": (90, 90, 90), "width": 3.0, "points": [(10, 10, 0.3), (60, 12, 0.8), (110, 14, 0.3)], "what": "a"},
            {"tool": "color_pencil", "color": (90, 170, 230), "width": 3.0, "points": [(10, 60, 0.4), (110, 60, 0.7)], "what": "b"},
        ]
        order = []
        img = stroke_render.render(strokes, (120, 80), on_stroke=lambda k, s: order.append(s["what"]))
        self.assertEqual(order, ["a", "b"])
        self.assertEqual(img.size, (120, 80))
        a = np.asarray(img.convert("RGB"), dtype=np.int16)
        self.assertLess(int(a[8:17, 50:70].min()), 200)   # 鉛筆の線
        blue = a[56:65, 40:80]
        self.assertGreater(int((blue[..., 2] - blue[..., 0]).max()), 40)   # 水色の線
        self.assertGreater(float((a.min(axis=2) > 240).mean()), 0.8)   # 地は白い紙


if __name__ == "__main__":
    unittest.main()
