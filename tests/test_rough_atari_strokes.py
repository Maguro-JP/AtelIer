"""構図ラフとアタリを、鉛筆と色鉛筆のストロークの並びとして描くこと（F97）。

前の構図ラフは出来上がった絵（土台）から線を抜いた絵で、まつ毛やひだまで入ったなぞり書きだった。
前のアタリは土台の部位の輪郭を部位ごとの色で塗った絵で、人物のまわりを色の点々の輪が囲むだけだった。
形（紙との差）だけから当て推量で作った骨組みは、上げた腕や曲げた脚で人物の上に乗らなかった。ここでは、
- 人物の骨組みは土台の体の 17 点から作り、関節の印は渡した点の上、頭の形は頭の枠に収まる円であること（上げた腕・曲げた脚・横向きでも）
- 構図ラフは鉛筆のストロークの並び（大きい形から、ゆるく重ねた長い線。顔の中や細部は描かない。主役の枠から外へ出ない）で、
  土台に細部を描き足してもストロークが変わらない（なぞり書きでない）こと
- アタリは 1 色の色鉛筆のストロークの並び（頭の丸と十字・肩と腰の線・関節の印・測れたパースの線。どれもつながった線）で、
  消失点や地平線を測れないときはその線を引かず、床の四角も当てはめで置かず、絵に無い物を「引かなかった線」に数えないこと（図形の当てはめはしない）
- 体の点が読めないときは人物の線を描かず、読めなかったと残すこと
- 窓へ渡る工程の絵（印 PHASE_TAG）に、その絵を描いたストロークの並び（strokes）が付き、土台の体の点を読む回数が増えないこと
- 模型が土台を描いている間は「構図ラフを描いています」と言わないこと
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
SKIN, HAIR, COAT, SKIRT, SHOE = (232, 190, 160), (60, 40, 30), (60, 90, 200), (110, 110, 160), (40, 40, 40)
SCARF = (225, 35, 50)
WALL, FLOOR = (226, 206, 180), (150, 118, 92)

# 人形の体の 17 点（人物から見た左右。right は画面の左）。腕を上げた形・脚を曲げた形・横向きを含む
EYE_ROW = 130   # 人形の胸の高さ（腰より上）の地平線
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



GRAIN_SPAN = 9   # 紙の目の粒をならす幅（画素）。線の太さの段（線を継いだ所）は、この幅でならしても残る


def grainless(ink):
    """線に沿った墨の量を、紙の目の粒の幅でならした物（端は切る）"""
    return np.convolve(ink, np.ones(GRAIN_SPAN) / GRAIN_SPAN, mode="valid")

def doll(points, details=False, room=False):
    """体の点から人形の土台の絵を描く。頭は HEAD の楕円、胴は肩と腰の四角、手足は関節を結ぶ太い線、首にマフラー。
    details なら、まつ毛・ひだ・模様の細い線を描き足す（なぞり書きなら構図ラフが変わる所）。
    room なら、白い紙ではなく壁と床（境は FLOOR_ROW の横の線）の前に立たせる。room に行を渡すと、境をその高さに置く"""
    im = Image.new("RGB", SIZE, "white")
    d = ImageDraw.Draw(im)
    if room:
        row = FLOOR_ROW if room is True else room
        d.rectangle([0, 0, SIZE[0], row], fill=WALL)
        d.rectangle([0, row, SIZE[0], SIZE[1]], fill=FLOOR)
    p = points
    for s in ("right", "left"):   # 脚はスカートの下（スカートが太ももを覆う）
        d.line([p[f"{s}_hip"], p[f"{s}_knee"], p[f"{s}_ankle"]], fill=SKIN, width=16)
        a = p[f"{s}_ankle"]
        d.polygon([(a[0] - 8, a[1]), (a[0] + 8, a[1]), (a[0] + 11, a[1] + 16), (a[0] - 11, a[1] + 16)], fill=SHOE)
    d.polygon([p["right_shoulder"], p["left_shoulder"], (p["left_hip"][0] + 4, p["left_hip"][1]),
               (p["right_hip"][0] - 4, p["right_hip"][1])], fill=COAT)
    d.polygon([(p["right_hip"][0] - 4, p["right_hip"][1] - 6), (p["left_hip"][0] + 4, p["left_hip"][1] - 6),
               (p["left_hip"][0] + 16, p["left_hip"][1] + 36), (p["right_hip"][0] - 16, p["right_hip"][1] + 36)], fill=SKIRT)
    for s in ("right", "left"):
        d.line([p[f"{s}_shoulder"], p[f"{s}_elbow"], p[f"{s}_wrist"]], fill=COAT, width=14)
        d.ellipse([p[f"{s}_wrist"][0] - 9, p[f"{s}_wrist"][1] - 9, p[f"{s}_wrist"][0] + 9, p[f"{s}_wrist"][1] + 9], fill=SKIN)
    d.ellipse(HEAD, fill=HAIR)
    d.ellipse([HEAD[0] + 7, HEAD[1] + 16, HEAD[2] - 7, HEAD[3]], fill=SKIN)
    nx = (p["right_shoulder"][0] + p["left_shoulder"][0]) // 2
    d.polygon([(nx - 20, 80), (nx + 20, 80), (nx + 22, 100), (nx - 22, 100)], fill=SCARF)   # 首に巻いた所
    d.polygon([(nx + 4, 98), (nx + 16, 98), (nx + 18, 150), (nx + 6, 150)], fill=SCARF)     # 胸に垂れる帯
    if details:
        for k in range(6):   # まつ毛（目の高さ。髪の生え際には掛けない）
            d.line([(114 + k * 5, 56), (116 + k * 5, 52)], fill=(10, 10, 10), width=1)
        for k in range(8):   # スカートのひだ（スカートの中だけ）
            x = p["right_hip"][0] - 2 + k * 5
            d.line([(x, p["right_hip"][1] + 2), (x - 3, p["right_hip"][1] + 30)], fill=(70, 70, 120), width=1)
        for k in range(5):   # 上着の模様（胸に垂れるマフラーの帯より下）
            d.ellipse([114 + k * 6, 170, 118 + k * 6, 174], fill=(250, 250, 120))
    return im


FLOOR_ROW = 300


def length(stroke):
    pts = stroke["points"]
    return sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts, pts[1:]))


def center(stroke):
    xs = [q[0] for q in stroke["points"]]
    ys = [q[1] for q in stroke["points"]]
    return ((max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2)


def blue_x(im):
    """色鉛筆（水色）の線の画素の x の平均。線の位置が動いたかを見る"""
    a = np.asarray(im.convert("RGB"), dtype=np.int16)
    ys, xs = np.nonzero((a[..., 2] - a[..., 0]) > 40)
    return float(xs.mean()) if len(xs) else float("nan")


def tags_of(shown, layer):
    return [im.info[phases.PHASE_TAG] for im in shown if im.info[phases.PHASE_TAG]["layer"] == layer]


def made(points):
    base = doll(points)
    frame = body_frame.measure(base, points=points)
    return base, frame, rough_strokes.strokes(base, frame), atari_strokes.strokes(base, frame)


class FrameFromPointsTest(unittest.TestCase):
    """骨組みは体の点から。関節の印は渡した点の上、頭の形は頭の大きさ"""

    def check_pose(self, points):
        base, frame, _rough, (atari, _info) = made(points)
        self.assertEqual(frame["kind"], "figure")
        H = frame["head_h"]
        side = {"右": "right", "左": "left"}
        joints = {"肩": "shoulder", "肘": "elbow", "手首": "wrist", "腰": "hip", "膝": "knee", "足首": "ankle"}
        seen = 0
        for s in atari:
            w = s["what"]
            if w.endswith("の印"):
                q = points[f"{side[w[0]]}_{joints[w[1:-2]]}"]
                c = center(s)
                self.assertLessEqual(math.hypot(c[0] - q[0], c[1] - q[1]), 0.15 * H, (w, c, q))
                seen += 1
        self.assertEqual(seen, 24)   # 関節 12 か所 × 十字の印 2 本
        head = [s for s in atari if s["what"] == "頭の形"][0]
        xs = [q[0] for q in head["points"]]
        ys = [q[1] for q in head["points"]]
        real_w, real_h = HEAD[2] - HEAD[0], HEAD[3] - HEAD[1]
        self.assertAlmostEqual((max(xs) - min(xs)) / real_w, 1.0, delta=0.15)
        self.assertAlmostEqual((max(ys) - min(ys)) / real_h, 1.0, delta=0.15)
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
        self.assertNotIn("左肘の印", [s["what"] for s in atari])
        self.assertNotIn("左肘の印", info["unread"])   # 読めなかった点は要らない物。絵に無い物は引かなかった線に数えない（2026-12-12）
        self.assertFalse([s for s in rough if s["what"].startswith("左") and ("腕" in s["what"] or s["what"] == "左手")])


LOOSE = ("上着", "髪", "ワンピース")   # 少しずらして 2 回描く塊（rough_strokes.plan の loose）
TRUE_COLOR = {"上着": COAT, "髪": HAIR, "マフラー": SCARF, "スカート": SKIRT}


def filled(strokes, name):
    """名前の塊の外形の線をつないだ輪を塗った真偽の配列（2 回描く塊は 1 回目の線だけ）"""
    lines = [st["points"] for st in strokes if st["what"] == name]
    if name in LOOSE:
        lines = lines[:len(lines) // 2]
    im = Image.new("L", SIZE, 0)
    ring = [(x, y) for ln in lines for x, y, _p in ln]
    if len(ring) >= 3:
        ImageDraw.Draw(im).polygon(ring, fill=255)
    return np.asarray(im) > 0


def color_mask(base, color):
    a = np.asarray(base.convert("RGB"), dtype=np.int16)
    return (np.abs(a - np.array(color, dtype=np.int16)).max(axis=2) <= 6)


class RoughStrokesTest(unittest.TestCase):
    """構図ラフは絵全体の下書き: 髪・上着・マフラー・スカート・脚・靴の大きな塊、背景の大きな線を、大きい順に、
    角を落とした長い線で描く。人形の卵形や手足の筒は、服の塊が取れた所では描かない（骨組みはアタリの役目）"""

    @classmethod
    def setUpClass(cls):
        cls.base, cls.frame, cls.strokes, _a = made(RAISED)
        cls.whats = [s["what"] for s in cls.strokes]

    def test_count_and_long_lines(self):
        n = len(self.strokes)
        self.assertTrue(15 <= n <= 80, n)
        H = self.frame["head_h"]
        lens = sorted(length(s) for s in self.strokes)
        self.assertGreaterEqual(lens[len(lens) // 2], 0.5 * H, (lens, H))
        short = sum(1 for v in lens if v < 0.15 * H)
        self.assertLessEqual(short, 0.1 * n, (short, n))

    def test_the_parts_of_the_picture_are_drawn(self):
        """土台に何が描いてあるかが構図ラフから読める: 髪・上着・マフラー・スカート・左右の脚・左右の靴の塊がある"""
        for need in ("髪", "上着", "マフラー", "スカート", "右脚", "左脚", "右靴", "左靴"):
            self.assertIn(need, self.whats, self.whats)
        self.assertEqual(self.whats.count("右脚"), 2)   # 脚は左右 1 本ずつの筒（外側と内側の線の対）
        self.assertEqual(self.whats.count("左脚"), 2)

    def test_doll_shapes_are_not_drawn_where_the_clothes_are_read(self):
        """服の塊が取れた所では、人形の卵形（胸・骨盤）と上腕・太もも・すねの筒を描かない"""
        self.assertFalse(set(self.whats) & {"頭", "胸", "骨盤", "右上腕", "左上腕", "右太もも", "左太もも", "右すね", "左すね"},
                         self.whats)

    def test_blocks_cover_the_parts_of_the_base(self):
        """塊の線が、土台のその部品の色の所を外さずに囲む: 線の枠と部品の枠の重なり（IoU）が 0.6 以上で、線のどの点も部品から
        頭の高さの 0.2 倍より離れない（なぞらず、外しもしない。人形の腕は角の欠けた太い線なので、肘を回る袖の弧が欠けた角から
        頭の高さの 0.2 倍まで離れる）。塊は大づかみの形（髪は頭を包む弧、胴は台形と袖の筒、
        スカートは台形、マフラーは首の帯と垂れる帯）で、閉じた輪とは限らないので、塗った形ではなく枠と距離で比べる。
        上着は袖（右袖・左袖と、袖の中の前腕の筒の右前腕・左前腕）と合わせて比べる（袖は上着の続き）"""
        from scipy import ndimage
        H = self.frame["head_h"]
        for name, color in TRUE_COLOR.items():
            names = {name} | ({"右袖", "左袖", "右前腕", "左前腕"} if name == "上着" else set())
            pts = [(x, y) for st in self.strokes if st["what"] in names for x, y, _p in st["points"]]
            self.assertTrue(pts, name)
            want = color_mask(self.base, color)
            ys, xs = np.nonzero(want)
            gx0, gy0, gx1, gy1 = min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)
            wx0, wy0, wx1, wy1 = xs.min(), ys.min(), xs.max(), ys.max()
            ix = max(0.0, min(gx1, wx1) - max(gx0, wx0)) * max(0.0, min(gy1, wy1) - max(gy0, wy0))
            un = (gx1 - gx0) * (gy1 - gy0) + (wx1 - wx0) * (wy1 - wy0) - ix
            self.assertGreaterEqual(ix / max(1.0, un), 0.6, (name, round(ix / max(1.0, un), 3)))
            far = ndimage.distance_transform_edt(~want)
            worst = max(far[int(min(SIZE[1] - 1, max(0, y))), int(min(SIZE[0] - 1, max(0, x)))] for x, y in pts)
            self.assertLessEqual(worst, 0.2 * H + 2, (name, round(float(worst), 1)))

    def test_coat_is_not_cut_by_the_scarf_and_hair_has_no_lower_edge(self):
        """上着の線はマフラーの所で U 字に切り抜かれない（胴の脇の線は肩から裾へ外側を通る）。髪の弧は顔の前を横切らない
        （髪の下の縁をなぞると、顔の上にお椀や仮面の形ができた）"""
        H = self.frame["head_h"]
        nx = self.frame["neck"][0]
        sh_w = abs(self.frame["shoulders"]["左"][0] - self.frame["shoulders"]["右"][0])
        for st in self.strokes:
            if st["what"] == "上着":
                hip_y = (self.frame["hips"]["右"][1] + self.frame["hips"]["左"][1]) / 2
                for x, y, _p in st["points"]:   # 胴の脇の線は、首の付け根より下で胴の真ん中（マフラーの帯の所）へ入り込まない（裾の線は除く）
                    if self.frame["neck"][1] + 0.2 * H < y < hip_y - 0.3 * H:
                        self.assertGreater(abs(x - nx), 0.25 * sh_w, (x, y))
            if st["what"] == "髪":
                fx0, fy0, fx1, fy1 = self.frame["face_box"]
                for x, y, _p in st["points"]:
                    self.assertFalse(fx0 + 0.2 * (fx1 - fx0) < x < fx1 - 0.2 * (fx1 - fx0) and y > self.frame["eye_y"] - 0.1 * H,
                                     (x, y))

    def test_large_forms_first_details_last(self):
        """動きの線が最初（外形は描かない）、塊は土台の広い順、小さい物の印（目の位置・手の向き）が最後"""
        self.assertEqual(self.whats[0], "動きの線")
        first = {w: self.whats.index(w) for w in TRUE_COLOR}
        areas = {w: int(color_mask(self.base, c).sum()) for w, c in TRUE_COLOR.items()}
        by_area = sorted(TRUE_COLOR, key=lambda w: -areas[w])
        self.assertEqual(sorted(TRUE_COLOR, key=lambda w: first[w]), by_area, (first, areas))
        marks = [k for k, w in enumerate(self.whats) if w == "目の位置" or w.endswith("手の向き")]
        blocks = [k for k, w in enumerate(self.whats) if w in TRUE_COLOR or w.endswith(("脚", "靴"))]
        self.assertTrue(marks)
        self.assertGreater(min(marks), max(blocks))

    def test_nothing_inside_the_face(self):
        """顔の中（目・まつ毛・口の所）に入るストロークが無い（動きの線と、目の高さの位置の印 1 本は除く）"""
        fx0, fy0, fx1, fy1 = self.frame["face_box"]
        mx, my = (fx1 - fx0) * 0.2, (fy1 - fy0) * 0.2
        self.assertEqual(self.whats.count("目の位置"), 1)
        for s in self.strokes:
            if s["what"] in ("動きの線", "目の位置"):
                continue
            for x, y, _p in s["points"]:
                self.assertFalse(fx0 + mx < x < fx1 - mx and fy0 + my < y < fy1 - my, (s["what"], x, y))

    def test_stays_near_the_figure(self):
        """人物の線は主役の枠から頭の高さの 0.3 倍より外へ出ない（人物より大きい丸や、画面の端まで伸びる線を出さない）"""
        H = self.frame["head_h"]
        x0, y0, x1, y1 = self.frame["subject_box"]
        for s in self.strokes:
            if s["what"].startswith("背景"):
                continue
            for x, y, _p in s["points"]:
                self.assertTrue(x0 - 0.3 * H - 0.5 <= x <= x1 + 0.3 * H + 0.5 and y0 - 0.3 * H - 0.5 <= y <= y1 + 0.3 * H + 0.5,
                                (s["what"], x, y))

    def test_only_supported_atari_marks_feed_the_ink_reference(self):
        from unittest import mock

        from PIL import ImageDraw
        from atelier.ai import atari_guides, phase_tools

        rough = Image.new("RGB", (96, 96), "white")
        ImageDraw.Draw(rough).line((15, 30, 79, 30), fill=(215, 215, 215))
        guides = Image.new("RGB", rough.size, "white")
        draw = ImageDraw.Draw(guides)
        draw.line((15, 30, 79, 30), fill="blue")
        draw.line((45, 15, 45, 85), fill="blue")
        edges = Image.new("RGB", rough.size, "white")
        ImageDraw.Draw(edges).line((15, 30, 79, 30), fill="black")

        with mock.patch.object(phase_tools, "rough_from", return_value=edges):
            draft = atari_guides.corroborated_draft(rough, guides, edges)
        self.assertLess(draft.getpixel((30, 30))[0], rough.getpixel((30, 30))[0])
        self.assertEqual(draft.getpixel((45, 70)), (255, 255, 255))

    def test_details_on_the_base_do_not_change_the_rough(self):
        """土台にまつ毛・ひだ・模様を描き足しても、構図ラフの線の本数と種類は変わらず、どの線も前の同じ物の線から頭の高さの 0.03 倍しか離れない
        （土台の細かい縁をなぞらない。脚の縁は明るさの段差から探すので、脚を横切るひだの線で 1 画素ほど動く）"""
        busy = doll(RAISED, details=True)
        again = rough_strokes.strokes(busy, body_frame.measure(busy, points=RAISED))
        self.assertEqual([s["what"] for s in again], self.whats)
        H = self.frame["head_h"]

        def far(xs, ys):   # xs の線の点のうち、ys の同じ名前の線から一番離れた点の距離（点の数は角の落とし方で変わってよい）
            segs = [(p, q) for st in ys for p, q in zip(st["points"], st["points"][1:])]

            def to_seg(c, p, q):
                vx, vy = q[0] - p[0], q[1] - p[1]
                L = vx * vx + vy * vy
                t = 0.0 if L == 0 else max(0.0, min(1.0, ((c[0] - p[0]) * vx + (c[1] - p[1]) * vy) / L))
                return math.hypot(c[0] - p[0] - t * vx, c[1] - p[1] - t * vy)
            return max(min(to_seg(c, p, q) for p, q in segs) for st in xs for c in st["points"])
        for name in set(self.whats):
            a = [s for s in again if s["what"] == name]
            b = [s for s in self.strokes if s["what"] == name]
            worst = max(far(a, b), far(b, a))
            self.assertLessEqual(worst, 0.03 * H, (name, worst))

    def test_loose_overlap_on_main_forms(self):
        for name in ("上着", "髪"):
            lines = [s for s in self.strokes if s["what"] == name]
            self.assertGreaterEqual(len(lines), 2, name)
            self.assertEqual(len(lines) % 2, 0, name)   # 同じ外形を 2 回

    def test_pencil_gray_and_pressure_light_at_the_ends(self):
        for s in self.strokes:
            self.assertEqual(s["tool"], "pencil")
            r, g, b = s["color"]
            self.assertLessEqual(max(r, g, b) - min(r, g, b), 20)
            ps = [p for _x, _y, p in s["points"]]
            self.assertTrue(all(0.0 < p <= 1.0 for p in ps))
            self.assertLess(ps[0], max(ps))

    def test_no_scrap_lines_and_face_and_hands_are_whole_shapes(self):
        """頭の高さの 0.15 倍より短いごみの線が無い。顔は卵形 1 つ（前髪と目で欠けた色の塊の形にしない）、手は楕円で描く"""
        H = self.frame["head_h"]
        self.assertFalse([s["what"] for s in self.strokes if length(s) < rough_strokes.SHORT_MOST * H])
        self.assertEqual(self.whats.count("顔の形"), 1, self.whats)
        self.assertNotIn("顔", self.whats)
        self.assertIn("右手", self.whats)
        self.assertIn("左手", self.whats)

    def test_same_input_same_strokes(self):
        self.assertEqual(rough_strokes.strokes(self.base, self.frame), self.strokes)

    def test_background_lines_only_when_the_background_has_them(self):
        """壁と床の境がある土台では背景の横の線を描き、白い紙では背景の線を描かずに訳を残す"""
        room = doll(STAND, room=True)
        rough, info = rough_strokes.plan(room, body_frame.measure(room, points=STAND))
        floor = [s for s in rough if s["what"] == "背景の横の線"]
        self.assertTrue(floor, info)
        for s in floor:
            self.assertTrue(all(abs(y - FLOOR_ROW) <= 4 for _x, y, _p in s["points"]))
        self.assertFalse([s for s in rough if s["what"] == "背景の縦の線"])
        self.assertIn("髪", info["drawn"])   # 壁の前でも人物の塊は読める
        _r, plain = rough_strokes.plan(self.base, self.frame)
        self.assertIn("背景", plain["unread"])
        self.assertFalse([w for w in self.whats if w.startswith("背景")])


class AtariStrokesTest(unittest.TestCase):
    """アタリのストロークの決まり（頭・肩と腰・関節・測れたパース、1 色、つながった線、床の四角は置かない）"""

    @classmethod
    def setUpClass(cls):
        cls.base, cls.frame, _r, (cls.strokes, cls.info) = made(STAND)

    def test_all_parts_of_the_frame_are_drawn(self):
        whats = [s["what"] for s in self.strokes]
        for need in ("頭の形", "十字・縦", "十字・横", "肩の線", "腰の線",
                     "右肩の印", "左肘の印", "右膝の印", "左足首の印", "地面"):
            self.assertIn(need, whats, whats)
        # 測って計算した線だけを足す（2026-12-12）。当て推量の目安や輪郭は描かない。中心線と手足の棒は、測った関節を結ぶ物として引く
        for need in ("中心線", "右腕の軸", "左脚の軸"):
            self.assertIn(need, whats, whats)
        for gone in ("頭身の区切り", "右手", "左足", "目の高さ"):
            self.assertNotIn(gone, whats)

    def test_one_color_pencil_and_connected_lines(self):
        self.assertEqual({s["tool"] for s in self.strokes}, {"color_pencil"})
        self.assertEqual(len({tuple(s["color"]) for s in self.strokes}), 1)
        for s in self.strokes:
            pts = s["points"]
            self.assertGreaterEqual(len(pts), 2, s["what"])
            gap = max(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts, pts[1:]))
            self.assertLessEqual(gap, 2 * s["width"] + 1e-6, (s["what"], gap, s["width"]))

    def test_eye_level_and_ground_are_level_and_wide(self):
        ground = [s for s in self.strokes if s["what"] == "地面"]
        self.assertEqual(len(ground), 1)
        xs = [p[0] for p in ground[0]["points"]]
        ys = [p[1] for p in ground[0]["points"]]
        self.assertGreaterEqual(max(xs) - min(xs), 0.9 * SIZE[0])
        self.assertLessEqual(max(ys) - min(ys), 0.5)
        # 地平線の無い白い紙では、目の高さを仮に置かない（当て推量の線を描かない。2026-12-12）
        H = self.frame["head_h"]
        self.assertFalse([s for s in self.strokes if s["what"] == "目の高さ"])
        self.assertNotIn("目の高さ", self.info["unread"])   # 地平線の無い絵には目の高さの線が要らない。絵に無い物は引かなかった線に数えない（2026-12-12）
        self.assertEqual(self.info["assumed"], [])
        # 地面は足の裏（人形の靴の下の端は足首 + 16）。靴を横切らない
        g = ys[0]
        sole = max(STAND["right_ankle"][1], STAND["left_ankle"][1]) + 16
        self.assertGreaterEqual(g, sole - 2, (g, sole))
        self.assertLessEqual(g, sole + 0.1 * H, (g, sole))

    def test_no_floor_box_is_drawn(self):
        """床の四角は置かない（消失点を仮に置いて四角を作る当てはめになる。利用者の決まりで図形の当てはめを外した）。
        引くのは足の裏で測った地面の線と、背景から測れた消失点への線だけ。白い紙では消失点を測れないので引かず、
        記録の perspective に floor は残らず、訳が残る"""
        whats = [s["what"] for s in self.strokes]
        self.assertNotIn("床の四角", whats)
        self.assertNotIn("箱の縦", whats)
        self.assertNotIn("箱の上", whats)
        self.assertNotIn("消失点への線", whats)   # 白い紙では消失点を測れない
        self.assertNotIn("floor", self.info["perspective"])
        self.assertNotIn("floor", self.info["perspective"]["drawn"])
        self.assertNotIn("vanish", self.info["perspective"]["drawn"])
        self.assertNotIn("床の四角", self.info["unread"])   # 床の四角は決め打ちの一覧の物。絵に無い物は引かなかった線に数えない（2026-12-12）
        self.assertIn("地面", whats)

    def test_head_is_a_circle_in_the_head_box(self):
        """頭は利用者の設計「頭の円と十字」の円（楕円）で、測った頭の枠に収まる。輪は閉じていて、枠の大部分を占める"""
        pts = [s for s in self.strokes if s["what"] == "頭の形"][0]["points"]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        self.assertLess(math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]), 3.0)   # 閉じた輪
        x0, top, x1, chin = self.frame["head_box"]
        self.assertGreaterEqual(min(xs), x0 - 1)
        self.assertLessEqual(max(xs), x1 + 1)
        self.assertGreaterEqual(min(ys), top - 1)
        self.assertLessEqual(max(ys), chin + 1)
        self.assertGreaterEqual(max(xs) - min(xs), 0.7 * (x1 - x0))
        self.assertGreaterEqual(max(ys) - min(ys), 0.7 * (chin - top))

    def test_no_traced_outline_of_the_figure(self):
        """人物の外形をなぞった閉じた輪が無い（頭・手・足の、領域そのものの輪郭は除く）"""
        for s in self.strokes:
            if s["what"] == "頭の形" or s["what"].endswith(("手", "足")):
                continue
            a, b = s["points"][0], s["points"][-1]
            closed = math.hypot(b[0] - a[0], b[1] - a[1]) < 2 and length(s) > 4 * s["width"]
            self.assertFalse(closed, s["what"])


    def test_color_pencil_is_as_readable_as_the_pencil(self):
        """白い紙に描いたとき、アタリの色鉛筆の線は、構図ラフの鉛筆の線の 0.6 倍以上の濃さと、同じくらいの太さで読める"""
        from atelier.paint import stroke_render
        rough = [s for s in made(STAND)[2] if s["what"] in ("右脚", "左脚")]   # 外形は描かなくなったので、脚の筒の線と比べる
        atari = [s for s in self.strokes if s["what"] in ("肩の線", "腰の線", "頭の形")]

        def ink(strokes):
            a = np.asarray(stroke_render.render(strokes, SIZE).convert("L"), dtype=np.float64)
            dark = 255.0 - a
            drawn = dark > 10
            return float(dark[drawn].mean()), int(drawn.sum())
        r_dark, _n = ink(rough)
        a_dark, _m = ink(atari)
        self.assertGreaterEqual(a_dark, 0.6 * r_dark, (a_dark, r_dark))
        self.assertGreaterEqual(min(s["width"] for s in self.strokes), min(s["width"] for s in rough))


class NoPointsTest(unittest.TestCase):
    """体の点が読めないとき（模型が無い、物の頼み）は人物の骨組みを当て推量で描かない"""

    def test_mass_rough_and_subject_shape_atari(self):
        base = doll(STAND)
        frame = body_frame.measure(base, points={})
        self.assertEqual(frame["kind"], "mass")
        rough = rough_strokes.strokes(base, frame)
        atari, info = atari_strokes.strokes(base, frame)
        rw = {s["what"] for s in rough}
        aw = {s["what"] for s in atari}
        self.assertNotIn("主役の塊", rw)   # 主役の外形はなぞらず（土台の輪郭に沿ったなぞり書きになった）、色の塊ごとの単純な形で描く
        self.assertIn("大きな色の塊", rw)
        self.assertIn("中心の軸", rw)
        self.assertFalse(rw & {"頭", "胸", "骨盤", "動きの線"}, rw)
        # 体の点も部位分けも無いときは、人物の線（主役の輪郭・中心の印・仮に置いた目の高さも）を描かず、測れたパースの線だけ
        self.assertLessEqual(aw, {"地面", "消失点への線", "物の当たり", "物の向きの軸", "物の幅の軸"}, aw)   # 物ごとの当たりだけ
        self.assertEqual(info["assumed"], [])
        self.assertNotIn("人物の骨組み", info["unread"])   # 体の点が無い絵の人物の線は要らない物。絵に無い物は引かなかった線に数えない（2026-12-12）
        self.assertTrue(any("人物の骨組み" in u for u in frame["unread"]))

    def test_missing_points_are_named(self):
        """腰の点だけが無いときは、目印には読めなかったのが腰だと残し（目も肩も読めなかったように書かない）、アタリは読めた頭と肩から
        引く（腰・脚の線は引かず、引かなかった線にも数えない）"""
        base = doll(STAND)
        pts = {k: v for k, v in STAND.items() if not k.endswith("_hip")}
        frame = body_frame.measure(base, points=pts)
        self.assertEqual(frame["kind"], "mass")
        self.assertTrue(any("腰" in u and "肩" not in u for u in frame["unread"] if u.startswith("体の点")), frame["unread"])
        atari, info = atari_strokes.strokes(base, frame)
        whats = {s["what"] for s in atari}
        self.assertLessEqual({"頭の形", "肩の線"}, whats)
        self.assertFalse({w for w in whats if "腰" in w or "膝" in w or "足首" in w}, whats)
        self.assertEqual(info["unread"], {})

    def test_broken_points_do_not_make_a_figure(self):
        """全部の点が同じ所にある壊れた結果では、人物の骨組みを描かない（白紙の上に骨組みを描いた）"""
        base = doll(STAND)
        frame = body_frame.measure(base, points={k: (100.0, 100.0) for k in STAND})
        self.assertEqual(frame["kind"], "mass")
        self.assertTrue(any("体の点" in u for u in frame["unread"]), frame["unread"])

    def test_mass_rough_draws_one_outline_and_the_color_blocks(self):
        """点が無いときの構図ラフは、色の塊ごとの単純な形を 1 重だけ描く（同じ所に 2 本目の輪を重ねない）。主役の外形はなぞらない"""
        base = doll(STAND, room=True)
        frame = body_frame.measure(base, points={})
        rough = rough_strokes.strokes(base, frame)
        whats = [s["what"] for s in rough]
        self.assertIn("大きな色の塊", whats)
        self.assertNotIn("主役の塊", whats)
        self.assertTrue(any(w.startswith("背景") for w in whats), whats)
        outline = [s for s in rough if s["what"] in ("大きな色の塊", "足元の塊")]
        self.assertTrue(outline)
        # 外形の線を描いた順につないだ輪が、胴の中の 1 点の周りを何周するか（巻き数）。1 重なら 1 周、ずらして 2 回描けば 2 周
        ys, xs = np.nonzero(color_mask(base, COAT))
        cx, cy = float(xs.mean()), float(ys.mean())
        # 線ごとに数え、胴を囲む線が 1 本だけで、その線が 1 周だけ（ほかの塊の形の輪は胴を囲まないので 0 周）
        turns = []
        for st in outline:
            ring = [(x, y) for x, y, _p in st["points"]]
            turn = 0.0
            for (x0, y0), (x1, y1) in zip(ring, ring[1:] + ring[:1]):
                d = math.atan2(y1 - cy, x1 - cx) - math.atan2(y0 - cy, x0 - cx)
                turn += (d + math.pi) % (2 * math.pi) - math.pi
            turns.append(round(abs(turn) / (2 * math.pi)))
        self.assertEqual(sorted(turns)[-1], 1, turns)
        self.assertEqual(turns.count(1), 1, turns)


class PointsClean(Clean):
    """体の点を返す偽の検品（偽の描き手の 64x96 の人物に合わせた点）。点を読んだ絵を数える"""
    seen = []

    @classmethod
    def points(cls, image):
        cls.seen.append(image)
        s = 64 / 256
        return {"readable": True, "points": {k: (v[0] * s, v[1] * s) for k, v in STAND.items()}}


class PhasePicturesCarryStrokesTest(unittest.TestCase):
    """描く流れから窓へ渡る構図ラフとアタリの絵が、ストロークで描いた絵であること"""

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
        tags = tags_of(self.shown, "構図ラフ")
        self.assertEqual(len(tags), 1)
        strokes = tags[0].get("strokes")
        self.assertTrue(strokes, tags[0])
        self.assertEqual({s["tool"] for s in strokes}, {"pencil"})
        # ラフ画は鉛筆のスケッチ（当たり・輪郭・探りの重ね線・細部・背景の物・調子の斜線）。動きの線・中心の線のような目安の線は描かない
        whats = {s["what"] for s in strokes}
        self.assertIn("輪郭", whats)
        self.assertLessEqual(whats, {"当たり", "輪郭", "探り", "細部", "背景", "調子"})
        from atelier.ai import stroke_shapes as _sh
        self.assertFalse([w for w in whats if _sh.is_guide(w)])
        from atelier.ai import stroke_shapes
        # 1 本目は形の線（当たり・輪郭）の中で一番大きい形の線。当たりの輪は同じ長さに分けるので 1 割の差は同じ大きさとみる。
        # 調子の斜線は何本かを 1 筆につなぐので、長さが形の大きさを表さない（比べない）
        forms = [stroke_shapes.length(s) for s in strokes if s["what"] in ("当たり", "輪郭")]
        self.assertEqual(strokes[0]["what"], "当たり")
        self.assertGreaterEqual(forms[0], 0.9 * max(forms))

    def test_atari_tag_has_one_color_pencil_strokes(self):
        tags = tags_of(self.shown, "アタリ")
        self.assertEqual(len(tags), 1)
        strokes = tags[0].get("strokes")
        self.assertTrue(strokes, tags[0])
        self.assertEqual({s["tool"] for s in strokes}, {"color_pencil"})
        self.assertEqual(len({tuple(s["color"]) for s in strokes}), 1)   # 部位ごとに色を分けない
        whats = {s["what"] for s in strokes}
        for need in ("頭の形", "肩の線", "右肘の印"):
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
        """保存した構図ラフの工程の絵は、窓へ渡した鉛筆の絵と同じ（検品が測る抜いたラフではない）"""
        rough = [im for im in self.shown if im.info[phases.PHASE_TAG]["layer"] == "構図ラフ"][0]
        row = [r for r in self.got["phases"] if r["phase"] == "構図ラフ"][0]
        self.assertEqual(row["numbers"]["rough"]["frame"], "outline")
        self.assertGreaterEqual(row["numbers"]["rough"]["strokes"], 1)
        self.assertEqual(rough.size, (64, 96))

    def test_base_points_are_read_once(self):
        """どの道（測る台の only_draw、アプリの Pro モード、構図ラフの形を見ない設定）でも、構図ラフとアタリは土台の体の点から
        人物の骨組み（figure）で描き、体の点の模型は土台 1 枚につき 1 回だけ呼ぶ。見せる絵は土台から抜いた線の絵（rough_from）
        ではなく筆の絵。前は測る台の道で体の点を 1 度も読まず、本物の模型の回の構図ラフとアタリが主役の塊の目印になった"""
        from unittest import mock
        from atelier.ai import phase_tools as pt
        for only_draw, shape in ((True, True), (False, True), (False, False)):
            with self.subTest(only_draw=only_draw, thumb_shape=shape):
                PointsClean.seen = []
                bases = []

                class Keep(Rec):
                    def paint(self, prompt, seed, on_step=None, **kw):
                        im = super().paint(prompt, seed, on_step=on_step, **kw)
                        bases.append(im)
                        return im

                with TemporaryDirectory() as d, mock.patch.object(phases, "THUMB_SHAPE", shape):
                    got = phases.draw(Keep(), P, 7, (64, 96), Path(d) / "k", say=lambda m: None, checks=PointsClean,
                                      only_draw=only_draw)
                    rows = {r["phase"]: r for r in got["phases"]}
                    shown = {k: np.asarray(Image.open(rows[k]["image"]).convert("RGB"), dtype=np.int16) for k in ("構図ラフ", "アタリ")}
                base = bases[0]
                self.assertEqual(sum(1 for im in PointsClean.seen if im is base), 1, len(PointsClean.seen))
                if only_draw:
                    # 測る台は土台の 1 回だけ。最後の絵の目の色では読まない（前は 2 回目を最後の絵で呼んだ）
                    self.assertEqual(len(PointsClean.seen), 1, len(PointsClean.seen))
                self.assertEqual(rows["構図ラフ"]["numbers"]["rough"]["frame"], "outline")   # ラフ画は体の点を使わず、輪郭から描く
                self.assertEqual(rows["アタリ"]["numbers"]["atari"]["strokes"]["frame"], "figure")
                cut = np.asarray(pt.rough_from(base).resize((64, 96)).convert("RGB"), dtype=np.int16)
                for k, a in shown.items():
                    self.assertGreater(int(np.abs(a - cut).max()), 40, k)   # 抜いた線の絵ではない
                self.assertGreater(int((shown["アタリ"][..., 2] - shown["アタリ"][..., 0]).max()), 40)   # 水色の色鉛筆の線

    def test_no_points_falls_back_to_mass_with_reason(self):
        """体の点を返さない読み手では、構図ラフとアタリは主役の塊の目印（mass）になり、読めなかった訳が記録に残る（どちらの道でも）"""
        for only_draw in (True, False):
            with self.subTest(only_draw=only_draw), TemporaryDirectory() as d:
                got = phases.draw(Rec(), P, 7, (64, 96), Path(d) / "k", say=lambda m: None, checks=Clean, only_draw=only_draw)
                rows = {r["phase"]: r["numbers"] for r in got["phases"]}
                self.assertEqual(rows["構図ラフ"]["rough"]["frame"], "outline")   # ラフ画は体の点を使わない
                self.assertEqual(rows["アタリ"]["atari"]["strokes"]["frame"], "mass")
                # 体の点が 1 つも無い絵の人物の線は要らない物（読めなかった訳は道具が止まったときだけ残す）。絵に無い物は引かなかった線に数えない（2026-12-12）
                self.assertNotIn("人物の骨組み", rows["アタリ"]["atari"]["strokes"]["unread"])

    def test_points_error_reason_is_kept(self):
        """体の点の模型が例外で止まったら、アタリは塊の目印で続け、止まった訳を知らせる（構図ラフは体の点を使わない）。
        同じ土台では読み直さない（測る台の道で模型の呼び出しは 1 回）。前は訳を捨て、「体の点が読めません」としか残らなかった"""
        calls = []

        class Raising(Clean):
            @staticmethod
            def points(image):
                calls.append(image)
                raise RuntimeError("体の点の模型が止まった")

        for only_draw in (True, False):
            calls.clear()
            with self.subTest(only_draw=only_draw), TemporaryDirectory() as d:
                said = []
                got = phases.draw(Rec(), P, 7, (64, 96), Path(d) / "k", say=said.append, checks=Raising, only_draw=only_draw)
                rows = {r["phase"]: r["numbers"] for r in got["phases"]}
                # ラフ画は体の点を使わない（輪郭から描く）。体の点を読むのはアタリで、止まった訳はそこで知らせる
                self.assertEqual(rows["構図ラフ"]["rough"]["frame"], "outline")
                self.assertEqual(rows["アタリ"]["atari"]["strokes"]["frame"], "mass")
                self.assertTrue(any("RuntimeError" in m and "体の点の模型が止まった" in m for m in said), said)
                if only_draw:
                    self.assertEqual(len(calls), 1, len(calls))

    def test_model_and_check_calls_stay_as_before(self):
        """構図ラフとアタリをストロークにしても、検品を呼ぶ回数は前の版（d42ea5a に e04c7bd を取り込んだ版）と同じ。
        模型を呼ぶ回数は、構図ラフの描き重ねが無くなった分だけ減る（構図ラフの中で模型が生成するのは土台の 1 回だけ）。
        構図ラフとアタリは体の点から人物の骨組み（figure）で描く"""
        calls = {}

        class Counting(PointsClean):
            pass
        for name in ("points", "hands", "pose", "request", "body"):
            def wrap(name, real):
                def f(cls, image, *a, **k):
                    calls[name] = calls.get(name, 0) + 1
                    return real.__func__(cls, image, *a, **k) if hasattr(real, "__func__") else real(image, *a, **k)
                return classmethod(f)
            setattr(Counting, name, wrap(name, getattr(PointsClean, name)))
        painter = Rec()
        with TemporaryDirectory() as d:
            got = phases.draw(painter, P, 7, (64, 96), Path(d) / "k", say=lambda m: None, checks=Counting)
        # 画材とレイヤーの直し（e04c7bd）で土台の検品の結果を持ち続けるようになり、下塗りの出口で土台を姿勢・頼んだ物の模型で
        # 読み直す 1 回ずつが無くなった（取り込む前は pose 7・request 8）。ラフ画とアタリの線はこの数を増やさない
        # ディテールの工程を、絵を描き足す工程に戻した分（描き足した絵を 1 回確かめる）で、手・体の点・姿勢・頼んだ物が 1 回ずつ増える
        # 0.1.236 で影・明暗・ハイライトをそれぞれのレイヤーに描く工程にし、明暗の描いた絵とハイライトの描いた絵を 1 回ずつ確かめる
        # 分で、手・姿勢・頼んだ物が 2 回ずつ増えた（確かめを足しただけで、減らしてはいない）
        # #453 で細部（前のディテール）を下塗りの後へ移したので、仕上げの入り口の絵はハイライトの確かめで読んだ絵と同じになり、
        # 仕上げの「縮めて見る」で体の点を読み直す 1 回が無くなった（同じ絵を 2 度読まない。確かめの項目は減らしていない）
        # 全部の道具に筆圧を載せ（線画の細いペンは筆圧で細る。入りと抜きもある）、この小さい絵（64×96）では清書の最初の線の強弱が
        # 0.467 と物差し（LINE_WEIGHT_LEAST 0.47）をわずかに下回る。清書は線の強弱を直して確かめ直し（0.474 で通る）、
        # その確かめ直しの 1 回で、体・体の点・姿勢・頼んだ物が 1 回ずつ増えていた
        # B-503 で、外の輪郭が太く引けている絵を「線の強弱が無い」と数えなくなり、この絵の直しと確かめ直しの 1 回が無くなった
        # （割合の 0.467 は縁の途切れを含んだ値で、線そのものは太い）
        self.assertEqual(calls, {"body": 5, "hands": 7, "points": 5, "pose": 9, "request": 10})
        # 土台を 1 回描き、そのあとの工程の描き重ねが 5 回（ディテールの描き足しを含む）。
        # 前はラフ画の中に鉛筆の描き重ね（内側の下描き）が 1 回あったが、ラフ画の成果はストロークで描いた絵になり、無くなった
        self.assertEqual([c["op"] for c in painter.rec], ["paint"] + ["refine"] * 5)
        nums = {r["phase"]: r["numbers"] for r in got["phases"] if r["phase"] in ("構図ラフ", "アタリ")}
        self.assertEqual(nums["構図ラフ"]["rough"]["frame"], "outline")
        self.assertEqual(nums["アタリ"]["atari"]["strokes"]["frame"], "figure")

    def test_foundation_setup_stays_out_of_drawing_progress(self):
        """内部の土台が済んだら、利用者に見える鉛筆の工程だけを知らせる"""
        said = []

        class Marking(Rec):
            def paint(self, prompt, seed, on_step=None, **kw):
                said.append("<模型が描く>")
                return super().paint(prompt, seed, on_step=on_step, **kw)

        with TemporaryDirectory() as d:
            phases.draw(Marking(), P, 7, (64, 96), Path(d) / "k", say=said.append, checks=PointsClean)
        first = said.index("<模型が描く>")
        self.assertFalse([m for m in said if "画面に出" in m or "画面には出" in m or "土台の絵を測る" in m])
        lines_ = [k for k, m in enumerate(said) if "鉛筆の線を決める" in m]
        self.assertTrue(lines_, said[first:first + 6])
        self.assertGreater(lines_[0], first)

    def test_atari_mend_saves_the_mended_picture_and_redraws_the_lines(self):
        """アタリを直した回に保存する工程の絵は直した結果の絵（直す前の絵と違う画素がある）。利用者に見せるアタリのレイヤーは、
        直したあとの下描きから引き直した色鉛筆の線で、窓へもアタリのレイヤーとして渡る（記録の絵と見せる絵を別に持つ）"""
        first = []

        class Broken(PointsClean):
            @staticmethod
            def body(image, prompt, tags=None):
                return {"readable": True, "bad": ["腕が 3 本"], "avoid": []}

            @classmethod
            def points(cls, image):
                # 土台のあとの絵（直した下描き）では人物が右へ 8 画素動いたと読む。線が下描きに付いて動くかを見る
                first.append(first[0] if first else image)
                got = PointsClean.points.__func__(cls, image)
                dx = 0 if image is first[0] else 8
                return {"readable": True, "points": {k: (v[0] + dx, v[1]) for k, v in got["points"].items()}}

        shown = []
        with TemporaryDirectory() as d:
            got = phases.draw(Rec(), P, 7, (64, 96), Path(d) / "k", say=lambda m: None, checks=Broken,
                              on_preview=lambda im: shown.append(im) if phases.PHASE_TAG in im.info else None)
            rows = [r for r in got["history"] if r["phase"] == "アタリ"]
            mends = [m["image"] for r in rows for m in r.get("mends", []) if m.get("image")]
            self.assertGreaterEqual(len(mends), 2, rows)
            pics = [np.asarray(Image.open(path).convert("RGB"), dtype=np.int16) for path in mends]
        for a in pics:
            self.assertLessEqual(int((a[..., 2] - a[..., 0]).max()), 40)   # 色鉛筆の線の絵ではなく、直した鉛筆の下描き
        for a, b in zip(pics, pics[1:]):
            self.assertGreater(int(np.abs(a - b).max()), 0)   # 直しごとに直した結果を残す（同じ線の絵を何度も保存しない）
        atari = [im for im in shown if im.info[phases.PHASE_TAG]["layer"] == "アタリ"]
        self.assertGreaterEqual(len(atari), 2, len(atari))   # 描いた線と、直したあとに引き直した線
        last = np.asarray(atari[-1].convert("RGB"), dtype=np.int16)
        self.assertGreater(int((last[..., 2] - last[..., 0]).max()), 40)
        self.assertTrue(atari[-1].info[phases.PHASE_TAG].get("strokes"))
        # 引き直した線は、直した下描きで読んだ体の点（右へ 8 画素）に付いて動く。土台の点のまま引き直すと動かない。
        # 直しが別の崩れを増やして直す前の下描きに戻した回は、前に見せたアタリの線をそのまま戻す（動いていない線を新しく引かない）。
        # 前は最後の線だけを見ていて、数の部品の版（numpy・scipy）でラフの線の数が変わり、直しが戻る回が増えると落ちた
        xs = [blue_x(im) for im in atari]
        self.assertTrue(any(x - xs[0] > 3 for x in xs[1:]), xs)   # 直した下描きから引き直した線がある
        for k, im in enumerate(atari[1:], 1):
            if xs[k] - xs[0] <= 3:
                self.assertTrue(any(im.tobytes() == before.tobytes() for before in atari[:k]), (k, xs))

    def test_base_is_not_called_rough_while_the_model_paints(self):
        """模型が土台を描いている間は「構図ラフを描いています」と言わない。鉛筆が描くときに言う"""
        said = []

        class Marking(Rec):
            def paint(self, prompt, seed, on_step=None, **kw):
                said.append("<模型が描く>")
                return super().paint(prompt, seed, on_step=on_step, **kw)

        with TemporaryDirectory() as d:
            phases.draw(Marking(), P, 7, (64, 96), Path(d) / "k", say=said.append, checks=PointsClean)
        first = said.index("<模型が描く>")
        self.assertFalse([m for m in said[:first] if "構図ラフを描いています" in m], said[:first + 1])
        pencil = [k for k, m in enumerate(said) if m.startswith("構図ラフを描いています（鉛筆で")]
        self.assertTrue(pencil, said)
        self.assertGreater(pencil[0], first)


class AtariMendLinesTest(unittest.TestCase):
    """アタリの構図の直し（描かれていない物を描き重ね、下描きが右へ 6 画素動く）のあとの、保存する絵と窓のアタリの線。
    採った直しでは、保存する「アタリ-直し」の絵が直す前の下描きと違う画素で、線は直した下描きに付いて動く。
    直しが別の崩れを増やして直す前の絵に戻した回は、下描きと一緒にアタリの色鉛筆の線も直す前の線へ戻る。
    戻すのは、戻した回に窓へ直す前の線を渡し直す所（渡し直さないと、窓のアタリのレイヤーは捨てた直しの下描きから引き直した線のまま残る）。
    控えは dict(st) の写しで足りる（引き直しはレイヤーの dict を置き換え、控えの dict の中を書き換えない）"""

    def run_mend(self, revert):
        import hashlib
        from unittest import mock
        from atelier.ai import phase_tools as pt

        def h(im):
            return hashlib.md5(im.convert("RGB").tobytes()).hexdigest()

        before, after, mended, calls = [], [], set(), {"request": 0}

        class Painter(Rec):
            def refine(self, prompt, seed, image, strength=0.5, on_step=None, on_preview=None):
                out = super().refine(prompt, seed, image, strength=strength, on_step=on_step, on_preview=on_preview)
                if prompt.startswith("red scarf"):   # 構図の直し（描かれていない物が言葉の頭に来る）
                    before.append(image.convert("RGB").copy())
                    out = image.convert("RGB").copy()
                    ImageDraw.Draw(out).rectangle([28, 30, 36, 34], fill=(220, 40, 40))
                    out = Image.fromarray(np.roll(np.asarray(out), 6, axis=1))   # 直しが下描きを右へ動かした
                    after.append(out.copy())
                    mended.add(h(out))
                return out

        class C(Clean):
            @staticmethod
            def request(image, prompt):
                calls["request"] += 1   # アタリの確かめ（3 回目）から、ずっと欠けている
                return {"readable": True, "missing": ["red scarf"] if calls["request"] >= 3 else [], "extra": [],
                        "people": [], "body": [], "read": []}

            @staticmethod
            def body(image, prompt, tags=None):
                if revert and h(image) in mended:   # 直した絵でだけ体が崩れる（直しが壊した）
                    return {"readable": True, "bad": ["腕が 3 本", "脚が 3 本", "首が長い"], "avoid": []}
                return {"readable": True, "bad": [], "avoid": []}

            @staticmethod
            def points(image):
                s, dx = image.size[0] / 256, (6 if h(image) in mended else 0)
                return {"readable": True, "points": {k: (v[0] * s + dx, v[1] * s) for k, v in STAND.items()}}

        shown, said = [], []
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(Painter(), "1girl, red scarf", 5, (64, 96), Path(d) / "k", say=said.append, checks=C,
                              on_preview=lambda im: shown.append(im) if phases.PHASE_TAG in im.info else None)
            mends = [m for r in got["history"] if r["phase"] == "アタリ" for m in r.get("mends", []) if m.get("image")]
            saved = [np.asarray(Image.open(m["image"]).convert("RGB"), dtype=np.int16) for m in mends]
        atari = [im for im in shown if im.info[phases.PHASE_TAG]["layer"] == "アタリ"]
        return before, after, saved, atari, said

    def test_kept_mend_saves_a_changed_picture_and_moves_the_lines(self):
        before, after, saved, atari, _said = self.run_mend(revert=False)
        self.assertTrue(before and saved, (len(before), len(saved)))
        b0 = np.asarray(before[0], dtype=np.int16)
        self.assertGreater(int(np.abs(saved[0] - b0).max()), 40)   # 「アタリ-直し」の絵は直す前の下描きと違う画素
        self.assertTrue((saved[0] == np.asarray(after[0], dtype=np.int16)).all())   # 保存したのは直した結果の絵そのもの
        self.assertGreater(blue_x(atari[1]) - blue_x(atari[0]), 3, [blue_x(im) for im in atari])   # 線が下描きに付いて右へ動いた

    def test_reverted_mend_brings_the_lines_back(self):
        _before, _after, _saved, atari, said = self.run_mend(revert=True)
        self.assertTrue(any("直す前の絵に戻します" in m for m in said), said[-20:])
        xs = [blue_x(im) for im in atari]
        self.assertGreater(max(xs) - xs[0], 3, xs)   # 直しの間は線が動いた
        self.assertLess(abs(xs[-1] - xs[0]), 0.5, xs)   # 戻したあとの窓の線は、直す前の線の位置
        first, last = np.asarray(atari[0].convert("RGB")), np.asarray(atari[-1].convert("RGB"))
        self.assertTrue((first == last).all())   # 直す前の線の絵そのもの
        self.assertEqual(len(atari[-1].info[phases.PHASE_TAG].get("strokes") or []),
                         len(atari[0].info[phases.PHASE_TAG].get("strokes") or []))   # 戻した線も筆のストロークで描ける


class BenchDrawsTest(unittest.TestCase):
    """測る台の draws（Actions の precise-fast）が、利用者と同じ道で構図ラフとアタリを描き、見せる絵と記録を残すこと。
    前は体の点も「読めない」にする検品で流し、本物の模型の回の構図ラフとアタリが必ず主役の塊の目印になった"""

    def test_draws_read_points_and_keep_the_shown_pictures(self):
        from unittest import mock
        from atelier.bench import phase_bench as pb
        self.assertIsNot(pb.DrawChecks.points, pb.NoChecks.points)   # 体の点だけは本物で読む
        with TemporaryDirectory() as d, mock.patch.object(pb.DrawChecks, "points", PointsClean.points), \
                mock.patch("builtins.print"):
            got = pb.run_draws(Path(d), Rec(), P, 7, (64, 96))
            rows = {r["phase"]: r for r in got["rows"]}
            files = {k: (Path(d) / "draws" / rows[k]["file"]).is_file() for k in ("構図ラフ", "アタリ")}
        self.assertEqual(files, {"構図ラフ": True, "アタリ": True})
        self.assertEqual(rows["構図ラフ"]["sketch"]["rough"]["frame"], "outline")
        self.assertTrue(rows["構図ラフ"]["sketch"]["rough"]["pencil"])
        self.assertEqual(set(rows["構図ラフ"]["sketch"]["rough_seconds"]), {"base", "checks", "frame", "strokes"})
        self.assertEqual(rows["アタリ"]["sketch"]["atari"]["frame"], "figure")
        self.assertTrue(rows["アタリ"]["sketch"]["atari"]["pencil"])

    def test_draws_keep_atari_when_the_underdrawing_barely_changes(self):
        """アタリの鉛筆の下描きが描き重ねでほとんど変わらない回（描き重ねが絵を変えない描き手）も、利用者に見せる色鉛筆の線の絵と
        アタリの記録が測る台の置き場に残る。前は工程の絵（image）が無く、draws が飛ばして置き場にアタリが無かった"""
        from unittest import mock
        from atelier.bench import phase_bench as pb

        class Still(Rec):
            def refine(self, prompt, seed, image, strength=0.5, on_step=None, on_preview=None):
                super().refine(prompt, seed, image, strength=strength, on_step=on_step, on_preview=on_preview)
                return image.convert("RGB").copy()   # 描き重ねても絵は変わらない

        with TemporaryDirectory() as d, mock.patch.object(pb.DrawChecks, "points", PointsClean.points), \
                mock.patch("builtins.print"):
            got = pb.run_draws(Path(d), Still(), P, 7, (64, 96))
            rows = {r["phase"]: r for r in got["rows"]}
            self.assertIn("アタリ", rows, list(rows))
            a = np.asarray(Image.open(Path(d) / "draws" / rows["アタリ"]["file"]).convert("RGB"), dtype=np.int16)
        self.assertGreater(int((a[..., 2] - a[..., 0]).max()), 40)   # 保存したのは水色の色鉛筆の線の絵
        self.assertEqual(rows["アタリ"]["sketch"]["atari"]["frame"], "figure")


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


    def test_stages_follow_the_drawing_order(self):
        """stage_cuts は何の線かの変わり目で区切り、最後は最後のストローク。stages は区切りごとに線が増えていく絵"""
        from atelier.paint import stroke_render
        whats = ["動きの線"] * 2 + ["胴"] * 3 + ["右袖"] * 2 + ["顔"]
        strokes = [{"tool": "pencil", "color": (90, 90, 90), "width": 3.0, "what": w,
                    "points": [(10, 8 + 9 * k, 0.6), (110, 8 + 9 * k, 0.6)]} for k, w in enumerate(whats)]
        cuts = stroke_render.stage_cuts(strokes)
        self.assertEqual(cuts, [1, 4, 6, 7])
        self.assertEqual(len(stroke_render.stage_cuts(strokes * 4, most=3)), 3)
        self.assertEqual(stroke_render.stage_cuts(strokes * 4, most=3)[-1], len(strokes) * 4 - 1)
        pics = stroke_render.stages(strokes, (120, 80), cuts)
        dark = [int((np.asarray(p.convert("L")) < 200).sum()) for p in pics]
        self.assertEqual(len(pics), 4)
        self.assertEqual(dark, sorted(dark))
        self.assertLess(dark[0], dark[-1])
        last = np.asarray(stroke_render.render(strokes, (120, 80)).convert("L"), dtype=np.int16)
        self.assertLess(float(np.abs(np.asarray(pics[-1].convert("L"), dtype=np.int16) - last).mean()), 1.0)

# 4 回目の直しの人形: 折りたたんだ腕（肘が下、手首が肩の高さ）、靴が絵の下の縁の近く、上げた手へ漏れた細い髪の色
FOLDED = {**STAND, "right_elbow": (96, 156), "right_wrist": (100, 104), "left_elbow": (160, 156), "left_wrist": (156, 104)}
LOW_FEET = {**STAND, "right_knee": (114, 288), "left_knee": (142, 288), "right_ankle": (115, 362), "left_ankle": (141, 362)}


def polyline(stroke):
    return [(x, y) for x, y, _p in stroke["points"]]


def inside_ring(ring, q):
    x, y = q
    c = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1 + 1e-12) + x1:
            c = not c
    return c


def turns_near_ends(pts, H, span=0.3, step=0.05):
    """線の両端の span*H の間で、端の向きから一番大きく変わった向きの角度（度）"""
    worst = 0.0
    for q in (pts, pts[::-1]):
        r = [q[0]]
        for b in q[1:]:
            a = r[-1]
            d = math.hypot(b[0] - a[0], b[1] - a[1])
            while d >= step * H:
                t = step * H / d
                a = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
                r.append(a)
                d = math.hypot(b[0] - a[0], b[1] - a[1])
        r = r[:int(round(span / step)) + 1]
        if len(r) < 3:
            continue
        d0 = math.atan2(r[1][1] - r[0][1], r[1][0] - r[0][0])
        for a, b in zip(r[1:], r[2:]):
            d = math.atan2(b[1] - a[1], b[0] - a[0])
            worst = max(worst, math.degrees(abs((d - d0 + math.pi) % (2 * math.pi) - math.pi)))
    return worst


class RoundFourShapesTest(unittest.TestCase):
    """構図ラフとアタリの絵の形（4 回目）: 前腕と手、スカートと上着の裾、髪の端、目の高さ、床の四角を置かないこと"""

    def test_forearm_is_drawn_to_the_wrist_and_the_hand_sits_on_it(self):
        """S1: 折りたたんだ腕でも、両腕とも前腕（肘から手首までの筒）のストロークがあり、手の楕円の縁と前腕の筒の先の間が
        頭の高さの 0.1 倍以下（手が袖の先から浮かない）"""
        far_hand = {"hands": [{"box": [90, 51, 110, 77]}]}   # 手の検品の枠が手首から離れて上にある（本物の土台の折りたたんだ腕）
        for pose, hands in ((STAND, None), (RAISED, None), (FOLDED, None), (FOLDED, far_hand)):
            base = doll(pose)
            frame = body_frame.measure(base, points=pose, hands=hands)
            rough = rough_strokes.strokes(base, frame)
            H = frame["head_h"]
            for s in ("右", "左"):
                fore = [st for st in rough if st["what"] == f"{s}前腕"]
                self.assertGreaterEqual(len(fore), 2, (s, [st["what"] for st in rough]))
                e, wr = frame["elbows"][s], frame["wrists"][s]
                near_e = min(math.hypot(x - e[0], y - e[1]) for st in fore for x, y in polyline(st))
                near_w = min(math.hypot(x - wr[0], y - wr[1]) for st in fore for x, y in polyline(st))
                self.assertLessEqual(near_e, 0.3 * H, (s, near_e))
                self.assertLessEqual(near_w, 0.3 * H, (s, near_w))
                hand = polyline([st for st in rough if st["what"] == f"{s}手"][0])
                gap = min(0.0 if inside_ring(hand, q) else min(math.hypot(q[0] - c[0], q[1] - c[1]) for c in hand)
                          for st in fore for q in polyline(st))
                self.assertLessEqual(gap, 0.1 * H, (s, gap / H))

    def test_skirt_top_is_not_drawn_twice_with_the_coat_hem(self):
        """S2: スカートの上の辺が上着の裾から 0.25H の内なら描かない。上着の裾からスカートの裾までの間の、スカートの幅の半分より
        長い水平の線は 1 本だけ（ゆるく重ねた 2 本目は同じ線とみる）"""
        # 上着の前は真ん中が裾（212）まで垂れ、脇ではスカートが裾より上（200）から見えている人形（本物の土台の制服の形）
        base = doll(STAND)
        a = np.asarray(base).copy()
        a[color_mask(base, SKIRT)] = (200, 200, 215)   # 上着と色の離れた明るいスカート（色の塊が上着に続かない）
        base = Image.fromarray(a)
        ImageDraw.Draw(base).rectangle([120, 200, 136, 212], fill=COAT)
        frame = body_frame.measure(base, points=STAND)
        rough = rough_strokes.strokes(base, frame)
        H = frame["head_h"]
        sk = [p for st in rough if st["what"] == "スカート" for p in polyline(st)]
        skw = max(p[0] for p in sk) - min(p[0] for p in sk)
        bottom = max(p[1] for p in sk)
        coat_hem = 212
        ys = []
        for st in rough:
            q = polyline(st)
            wd = max(p[0] for p in q) - min(p[0] for p in q)
            ht = max(p[1] for p in q) - min(p[1] for p in q)
            y = (max(p[1] for p in q) + min(p[1] for p in q)) / 2
            if wd > 0.5 * skw and ht < 0.25 * wd and coat_hem - 0.25 * H <= y < bottom - 0.15 * H:
                ys.append(y)
        lines = []
        for y in sorted(ys):
            if not lines or y - lines[-1] > 0.06 * H:
                lines.append(y)
        self.assertEqual(len(lines), 1, (sorted(ys), H))

    def test_hair_stays_in_the_hair_and_has_no_hooks(self):
        """S3: 上げた手へ細く漏れた髪の色があっても、髪の線は髪の本体の外接の箱から 0.1H より外へ出ず、端から 0.3H の間で
        向きを 60 度より大きく折り返さない"""
        base = doll(RAISED)
        ImageDraw.Draw(base).line([(150, 62), (205, 52)], fill=HAIR, width=8)   # 上げた手の方へ漏れた細い髪の色
        frame = body_frame.measure(base, points=RAISED)
        H = frame["head_h"]
        hair = [polyline(st) for st in rough_strokes.strokes(base, frame) if st["what"] == "髪"]
        self.assertTrue(hair)
        for q in hair:
            for x, y in q:
                out = max(HEAD[0] - x, x - HEAD[2], HEAD[1] - y, y - HEAD[3], 0)
                self.assertLessEqual(out, 0.1 * H, (x, y))
            self.assertLessEqual(turns_near_ends(q, H), 60.0)

    def test_no_floor_box_and_only_the_ground_line_near_the_feet(self):
        """S5（改）: 床の四角は置かない（消失点を仮に置いて作る当てはめ。利用者の決まりで外した）ので、
        足元の 0.4H の帯に、幅の半分より長い水平の線は地面の 1 本だけ。記録の perspective に floor は残らない"""
        for pose in (STAND, LOW_FEET):
            base = doll(pose)
            frame = body_frame.measure(base, points=pose)
            atari, info = atari_strokes.strokes(base, frame)
            H = frame["head_h"]
            g = frame["feet_y"]
            self.assertNotIn("floor", info["perspective"])
            self.assertFalse([st for st in atari if st["what"] in ("床の四角", "箱の縦", "箱の上")])
            band = []
            for st in atari:
                q = polyline(st)
                wd = max(p[0] for p in q) - min(p[0] for p in q)
                ht = max(p[1] for p in q) - min(p[1] for p in q)
                if wd > SIZE[0] / 2 and ht < 0.25 * wd and abs((max(p[1] for p in q) + min(p[1] for p in q)) / 2 - g) <= 0.2 * H:
                    band.append(st["what"])
            self.assertLessEqual(len(band), 1, (pose is LOW_FEET, band))

    def test_eye_level_is_one_level_line_across_the_picture(self):
        """S6: 目の高さの線は人物の上で切らず、画面の端から端まで 1 本の水平な線（幅の 90% 以上、傾き 1 度以内）。
        目の高さは地平線を測れたときだけ引くので、地平線が胸の高さにある所に立つ人形で見る"""
        base = doll(STAND, room=EYE_ROW)
        atari, _info = atari_strokes.strokes(base, body_frame.measure(base, points=STAND))
        eyes = [polyline(st) for st in atari if st["what"] == "目の高さ"]
        self.assertEqual(len(eyes), 1)
        q = eyes[0]
        self.assertGreaterEqual(max(p[0] for p in q) - min(p[0] for p in q), 0.9 * SIZE[0])
        tilt = math.degrees(math.atan2(abs(q[-1][1] - q[0][1]), abs(q[-1][0] - q[0][0])))
        self.assertLessEqual(tilt, 1.0)

    def test_floor_line_below_the_hips_is_not_the_eye_level(self):
        """立つ人物の腰より下を渡る横の線（壁と床の境、段差）は床の線で、目の高さとして引かない（見る人の目が膝の高さになり、遠近と食い違う）"""
        base = doll(STAND, room=True)
        atari, info = atari_strokes.strokes(base, body_frame.measure(base, points=STAND))
        self.assertEqual([st for st in atari if st["what"] == "目の高さ"], [])
        self.assertNotIn("目の高さ", info["unread"])

    def test_guide_lines_are_whole_lines(self):
        """S7: 長い真っ直ぐな目安の線（目の高さ、地面）は、それぞれ 1 本のつながった線で、途中（入りと抜きの間）で太さが段にならない
        （筆圧で太さの変わる筆では、長い線の途中で太さが段になり、縮めて見ると切れて見えた。箱の辺は図形の当てはめとして外した）。
        目の高さは地平線を測れたときだけ引くので、地平線が胸の高さにある所に立つ人形で見る"""
        from atelier.paint import stroke_render
        base = doll(STAND, room=EYE_ROW)
        atari, info = atari_strokes.strokes(base, body_frame.measure(base, points=STAND))
        sides = [st for st in atari if st["what"] in ("目の高さ", "地面")]
        self.assertEqual(len(sides), 2)
        for st in sides:
            # 途中の筆圧は一定（段にならない）。2026-12-20 から入りと抜きだけは付く（筆圧は全部の道具で効かせる）
            prs = [p for _x, _y, p in st["points"]]
            top = max(prs)
            self.assertGreaterEqual(sum(p == top for p in prs), 0.5 * len(prs), st["what"])
            self.assertLess(prs[0], top, st["what"])
            self.assertLess(prs[-1], top, st["what"])
            a = np.asarray(stroke_render.render([st], SIZE).convert("L"), dtype=np.float64)
            q = polyline(st)
            vertical = abs(q[0][0] - q[-1][0]) < 1
            lo, hi = plateau(st, vertical)
            c = int(round(q[0][0] if vertical else q[0][1]))
            ink = np.array([(255 - (a[t, max(0, c - 4):c + 5] if vertical else a[max(0, c - 4):c + 5, t])).sum()
                            for t in range(int(lo) + 6, int(hi) - 6)])
            med = float(np.median(ink))
            self.assertEqual(int((ink < 0.3 * med).sum()), 0, st["what"])   # 途切れが無い
            # 太さの段が無い。鉛筆の紙の目（1〜2 画素の粒）の濃淡は段ではないので、粒より長い幅でならしてから比べる
            self.assertEqual(int((np.abs(np.diff(grainless(ink))) > 0.1 * med).sum()), 0, st["what"])


def plateau(st, vertical):
    """真っ直ぐな目安の線の、筆圧が一番強いまま続く所（入りと抜きを除いた途中）の、線に沿う向きの始めと終わり"""
    top = max(p for _x, _y, p in st["points"])
    along = [(y if vertical else x) for x, y, p in st["points"] if p == top]
    return min(along), max(along)


def turning_signs(pts, H, step=0.1, least=3.0):
    """線を step*H おきに置き直し、向きの変わり（least 度より小さい物は除く）の符号が入れ替わる回数（線のうねりの数）。
    角を丸めた多角形なら頂点の数より多くならない。土台の輪郭をなぞった線は、細かい凹凸の数だけ入れ替わる"""
    r = [pts[0]]
    for b in pts[1:]:
        a = r[-1]
        d = math.hypot(b[0] - a[0], b[1] - a[1])
        while d >= step * H:
            t = step * H / d
            a = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
            r.append(a)
            d = math.hypot(b[0] - a[0], b[1] - a[1])
    turns = []
    for a, b, c in zip(r, r[1:], r[2:]):
        d = math.atan2(c[1] - b[1], c[0] - b[0]) - math.atan2(b[1] - a[1], b[0] - a[0])
        d = math.degrees((d + math.pi) % (2 * math.pi) - math.pi)
        if abs(d) >= least:
            turns.append(d)
    return sum(1 for a, b in zip(turns, turns[1:]) if (a > 0) != (b > 0))


def total_turning(pts, H, step=0.05):
    """線を step*H おきに置き直した向きの変わりの合計（度）。波打つ線ほど大きい"""
    r = [pts[0]]
    for b in pts[1:]:
        a = r[-1]
        d = math.hypot(b[0] - a[0], b[1] - a[1])
        while d >= step * H:
            t = step * H / d
            a = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
            r.append(a)
            d = math.hypot(b[0] - a[0], b[1] - a[1])
    tot = 0.0
    for a, b, c in zip(r, r[1:], r[2:]):
        d = math.atan2(c[1] - b[1], c[0] - b[0]) - math.atan2(b[1] - a[1], b[0] - a[0])
        tot += abs((d + math.pi) % (2 * math.pi) - math.pi)
    return math.degrees(tot)


def wavy_legs(points):
    """すねの縁が波打つ人形（靴下のたるみ。縁を探した点をそのまま結ぶと波打つ細い線になる所）"""
    im = doll(points)
    d = ImageDraw.Draw(im)
    for s in ("right", "left"):
        k, a = points[f"{s}_knee"], points[f"{s}_ankle"]
        for y in range(int(k[1]) - 40, int(a[1]) - 4, 2):
            t = (y - (k[1] - 40)) / max(1, a[1] - (k[1] - 40))
            x = k[0] + (a[0] - k[0]) * max(0.0, t)
            half = 8 + 3 * math.sin(y / 3.0)
            d.line([(x - half, y), (x + half, y)], fill=SKIN, width=2)
    return im


def doll_labels(base, points):
    """人形の部位分けの番号（tools/gen/edit.py の LABELS）。左右の向きは rough_blocks.LABEL_TO_BLOCK の靴と同じ（画面の左が 9）。
    腕は袖（上着の色）に包まれているので、腕の番号は付けない"""
    lab = np.zeros((SIZE[1], SIZE[0]), np.uint8)
    lab[color_mask(base, HAIR)] = 2
    lab[color_mask(base, COAT)] = 4
    lab[color_mask(base, SKIRT)] = 5
    lab[color_mask(base, SCARF)] = 17
    cx = (points["right_hip"][0] + points["left_hip"][0]) / 2
    cols = np.arange(SIZE[0])[None, :]
    rows = np.arange(SIZE[1])[:, None]
    skin = color_mask(base, SKIN)
    lab[skin & (rows < HEAD[3])] = 11
    legs = skin & (rows > points["right_hip"][1])
    lab[legs & (cols < cx)] = 12
    lab[legs & (cols >= cx)] = 13
    shoe = color_mask(base, SHOE)
    lab[shoe & (cols < cx)] = 9
    lab[shoe & (cols >= cx)] = 10
    return lab


class RoundFourCheckTest(unittest.TestCase):
    """4 回目の直しのうち、前の試験では外しても落ちなかった所（揺れの上限、脚の筒の波、長い目安の線の太さの段）と、
    体の点が無い道の構図ラフとアタリ（S8、S9）"""

    def test_short_lines_do_not_hook_when_loosened(self):
        """S3: 頭の高さの 0.3〜0.4 倍の短い線をゆるく揺らしても、端から 0.3H の間で向きが 60 度より大きく折れない
        （揺れの大きさを線の長さに見合う大きさにしないと、短い線の端が鉤の形に折れた。髪の線は後で鉤を切るので、揺らした線そのものを見る）"""
        H = 60.0
        for share in (0.3, 0.4):
            line = [(0.0, k * share * H / 20) for k in range(21)]
            for seed in range(40):
                q = rough_strokes._loosen(line, rough_strokes.LOOSE * H, rough_strokes._rng(seed))
                self.assertLessEqual(turns_near_ends(q, H), 60.0, (share, seed))

    def test_wavy_leg_edges_become_plain_tubes(self):
        """S4: すねの縁が波打っていても、脚の筒の線は波打たない（向きの変わりの合計が 30 度以下。膝の曲がりの小さい立ち姿）"""
        base = wavy_legs(STAND)
        frame = body_frame.measure(base, points=STAND)
        H = frame["head_h"]
        legs = [polyline(st) for st in rough_strokes.strokes(base, frame) if st["what"].endswith("脚")]
        self.assertEqual(len(legs), 4)
        for q in legs:
            self.assertLessEqual(total_turning(q, H), 30.0)

    def test_long_guides_have_no_width_step_on_a_big_picture(self):
        """S7: 本物の土台と同じ大きさ（768x1152）の部屋の人形で、目の高さ・地面の線を 1 本ずつ描き、
        線の真ん中の行（列）ごとの墨の量の変わりが中ほどの値の 1 割を越えない（筆圧で点の太さが刻みをまたぐ所で、
        太さが段になって縮めた絵で切れて見えた。小さな人形の絵では刻みをまたがず、段が出なかった）"""
        from atelier.paint import stroke_render
        k = 3
        base = doll(STAND, room=EYE_ROW).resize((SIZE[0] * k, SIZE[1] * k), Image.NEAREST)
        pts = {n: (x * k, y * k) for n, (x, y) in STAND.items()}
        frame = body_frame.measure(base, points=pts)
        atari, _info = atari_strokes.strokes(base, frame)
        long_ = [st for st in atari if st["what"] in ("目の高さ", "地面") and length(st) >= 0.25 * base.size[0]]
        self.assertEqual(sorted(st["what"] for st in long_), ["地面", "目の高さ"])
        for st in long_:
            a = np.asarray(stroke_render.render([st], base.size).convert("L"), dtype=np.float64)
            q = polyline(st)
            vertical = abs(q[0][0] - q[-1][0]) < 1
            lo, hi = plateau(st, vertical)
            c = int(round(q[0][0] if vertical else q[0][1]))
            ink = np.array([(255 - (a[t, max(0, c - 5):c + 6] if vertical else a[max(0, c - 5):c + 6, t])).sum()
                            for t in range(int(lo) + 6, int(hi) - 6)])
            med = float(np.median(ink))
            self.assertEqual(int((ink < 0.3 * med).sum()), 0, st["what"])
            self.assertLessEqual(float(np.abs(np.diff(grainless(ink))).max()), 0.1 * med, st["what"])

    def test_mass_rough_fits_simple_shapes_and_draws_both_shoes(self):
        """S8: 体の点が無いときの構図ラフは、主役の外形をなぞらず（主役の塊の線が無い）、色の塊ごとの単純な形（1 つの形のうねりは
        頂点の上限 12 以下）で描く。閉じていない短い欠片（主役の高さの 1/6 の半分より短い）は無く、靴は両方に形がある"""
        base = doll(STAND)
        frame = body_frame.measure(base, points={})
        rough, info = rough_strokes.plan(base, frame)
        bh = frame["subject_box"][3] - frame["subject_box"][1]
        U = bh / 6
        self.assertFalse([st for st in rough if st["what"] == "主役の塊"])
        shapes = [st for st in rough if st["what"] in ("大きな色の塊", "足元の塊")]
        self.assertTrue(shapes)
        for st in shapes:
            q = polyline(st)
            closed = math.hypot(q[-1][0] - q[0][0], q[-1][1] - q[0][1]) <= 0.05 * U
            if not closed:
                self.assertGreaterEqual(math.hypot(q[-1][0] - q[0][0], q[-1][1] - q[0][1]), rough_strokes.OPEN_LEAST * U)
            self.assertLessEqual(turning_signs(q, U), rough_strokes.rf.SHAPE_MOST)
        def closed_(st):
            q = polyline(st)
            return math.hypot(q[-1][0] - q[0][0], q[-1][1] - q[0][1]) <= 0.05 * U
        feet = []
        for s in ("right", "left"):   # 靴ごとに、その靴の枠の中に真ん中がある閉じた形（両足を 1 本の筒で渡した線では数えない）
            a = STAND[f"{s}_ankle"]
            box = (a[0] - 11, a[1], a[0] + 11, a[1] + 16)   # 人形の靴の台形の枠
            inside = [id(st) for st in shapes if closed_(st) and box[0] <= center(st)[0] <= box[2] and box[1] <= center(st)[1] <= box[3]]
            self.assertTrue(inside, s)
            feet.append(set(inside))
        self.assertFalse(feet[0] & feet[1])

    def test_mass_rough_with_parts_draws_named_shapes(self):
        """S8: 体の点が無くても部位分けが読めれば、部位ごとに名前の付いた単純な形（髪・上着・スカート・脚・靴）で描く"""
        base = doll(STAND)
        frame = body_frame.measure(base, points={})
        rough, info = rough_strokes.plan(base, frame, labels=doll_labels(base, STAND))
        self.assertEqual(info["source"], "parts")
        whats = {st["what"] for st in rough}
        for name in ("髪", "上着", "スカート", "右脚", "左脚", "右靴", "左靴"):
            self.assertIn(name, whats)
        self.assertNotIn("主役の塊", whats)

    def test_mass_atari_with_parts_draws_a_measured_skeleton(self):
        """S9: 体の点が無くても部位分けが読めれば、部位の塊から測った頭の形と十字、肩の線、腰の線を描き、
        中心線・脚と腕の軸・足・主役の形は描かない（測った物だけを足す）。部位分けが無ければ人物の線を描かない"""
        base = doll(STAND)
        frame = body_frame.measure(base, points={})
        lab = doll_labels(base, STAND)
        atari, info = atari_strokes.strokes(base, frame, labels=lab)
        whats = {st["what"] for st in atari}
        for name in ("頭の形", "十字・縦", "十字・横", "肩の線", "腰の線"):
            self.assertIn(name, whats)
        self.assertFalse(whats & {"主役の形", "中心線", "右脚の軸", "左脚の軸", "右足", "左足", "右腕の軸", "左腕の軸"}, whats)
        head = [polyline(st) for st in atari if st["what"] == "頭の形"][0]
        hx, hy = sum(p[0] for p in head) / len(head), sum(p[1] for p in head) / len(head)
        self.assertTrue(HEAD[0] <= hx <= HEAD[2] and HEAD[1] <= hy <= HEAD[3], (hx, hy))
        plain, _i = atari_strokes.strokes(base, frame)
        self.assertFalse({st["what"] for st in plain} & {"主役の形", "頭の形"})


class RoundFourFixTest(unittest.TestCase):
    """体の点が無いときの構図ラフの形"""

    def _pieces(self, pose, room):
        base = doll(pose, room=room)
        frame = body_frame.measure(base, points={})
        self.assertEqual(frame["kind"], "mass")
        rough, info = rough_strokes.plan(base, frame)
        bh = frame["subject_box"][3] - frame["subject_box"][1]
        return base, rough, info, bh / 6

    def test_mass_rough_splits_a_standing_figure_into_pieces(self):
        """S8: 体の点も部位分けも無くても、立った人物の形なら、頭・胴・腰・腕と手・脚・足に分け、部位ごとに、その部位の塊自身の
        外形の線（閉じた輪）で描く（図形の組み立てで描かない決まり。利用者、2026-12-09）。
        頭の形は頭の上、胴の形は上着の真ん中を囲み、脚は 1 本ずつ膝と足首の上を通るつながった輪（2 本の脚を 1 つの箱にしない）、
        曲げた脚は膝で折れる 1 本の輪（太もも・すね・靴下の切れ切れの形にしない）。形はどれも閉じた輪か、
        主役の高さの 1/6 の半分より長い線。色の塊ごとに形を当てると、胴を囲む形が無く、両脚が 1 つの箱になった"""
        for pose, room in ((STAND, True), (BENT, False), (BENT, True)):
            base, rough, info, U = self._pieces(pose, room)
            self.assertEqual(info["source"], "pieces", (pose is BENT, room))
            for name in ("頭の塊", "胴の塊", "脚の塊", "足元の塊"):
                self.assertIn(name, info["pieces"])
            self.assertEqual(info["pieces"].count("脚の塊"), 2)
            self.assertEqual(info["pieces"].count("足元の塊"), 2)
            shapes = [st for st in rough if st["what"] in ("大きな色の塊", "足元の塊")]
            closed = []
            for st in shapes:
                q = polyline(st)
                gap = math.hypot(q[-1][0] - q[0][0], q[-1][1] - q[0][1])
                if gap <= 0.05 * U:
                    closed.append(q)
                else:
                    self.assertGreaterEqual(gap, rough_strokes.OPEN_LEAST * U)
            def holders(pt):
                return [i for i, q in enumerate(closed) if inside_ring(q, pt)]
            hx, hy = (HEAD[0] + HEAD[2]) / 2, (HEAD[1] + HEAD[3]) / 2
            self.assertTrue(holders((hx, hy)), "頭")
            ys, xs = np.nonzero(color_mask(base, COAT))
            self.assertTrue(holders((float(np.median(xs)), float(np.median(ys)))), "胴")
            lows = []
            for s in ("right", "left"):
                k, a = pose[f"{s}_knee"], pose[f"{s}_ankle"]
                low = (k[0] + (a[0] - k[0]) * 0.6, k[1] + (a[1] - k[1]) * 0.6)
                if room and low[1] < FLOOR_ROW:   # 壁の前では、肌が壁の色に近く、床より上の脚が主役の形に入らない
                    low = (k[0] + (a[0] - k[0]) * 0.85, k[1] + (a[1] - k[1]) * 0.85)
                self.assertTrue(holders(low), (s, low))
                lows.append(set(holders(low)))
                if not room:   # 膝と足首の近くが同じ 1 本の筒の中（脚がつながっている）
                    self.assertTrue(set(holders(k)) & set(holders(low)), (s, "膝"))
            self.assertFalse(lows[0] & lows[1])   # 2 本の脚は別の形
            for s in ("right", "left"):   # 靴は両方、閉じた形の中
                a = pose[f"{s}_ankle"]
                self.assertTrue(holders((a[0], a[1] + 8)), (s, "靴"))

    def test_mass_rough_keeps_color_blocks_when_it_is_not_a_standing_figure(self):
        """S8: 立った人物と読めない形（横に広い物）では、部位に分けず、色の塊ごとの形のまま（人物の形を当て推量しない）"""
        im = Image.new("RGB", SIZE, "white")
        d = ImageDraw.Draw(im)
        d.ellipse([20, 150, 236, 260], fill=(200, 60, 60))
        d.rectangle([60, 180, 120, 230], fill=(60, 60, 200))
        frame = body_frame.measure(im, points={})
        rough, info = rough_strokes.plan(im, frame)
        self.assertNotEqual(info["source"], "pieces")
        self.assertNotIn("pieces", info)


def uncovered_share(base):
    """体の点が無い道の構図ラフで、主役の塊（frame["subject"]）の画素のうち、構図ラフの閉じた形（大きな色の塊・足元の塊を塗りつぶした物）の
    どれにも入らない画素の割合"""
    frame = body_frame.measure(base, points={})
    rough, info = rough_strokes.plan(base, frame)
    subject = np.array(frame["subject"], bool)
    im = Image.new("1", base.size, 0)
    d = ImageDraw.Draw(im)
    for st in rough:
        if st["what"] in ("大きな色の塊", "足元の塊"):
            d.polygon(polyline(st), fill=1)
    return float((subject & ~np.asarray(im, bool)).sum() / subject.sum()), info


HUG = {**STAND, "left_elbow": (162, 160), "left_wrist": (170, 84)}   # 画面の右の腕を胴の横に沿って上げた形


def flared(points):
    """壁と床の前に立つ人形の、スカートを裾で大きく広げ、太ももをすねより太くした物（本物の土台のプリーツのスカートと脚の形）"""
    im = doll(points, room=True)
    d = ImageDraw.Draw(im)
    p = points
    for s in ("right", "left"):
        d.line([p[f"{s}_hip"], p[f"{s}_knee"]], fill=SKIN, width=26)
    d.polygon([(p["right_hip"][0] - 4, p["right_hip"][1] - 6), (p["left_hip"][0] + 4, p["left_hip"][1] - 6),
               (p["left_hip"][0] + 34, p["left_hip"][1] + 40), (p["right_hip"][0] - 34, p["right_hip"][1] + 40)], fill=SKIRT)
    return im


class RoundFiveTest(unittest.TestCase):
    """構図ラフの形の残り（外形・描く順・脚の筒の波・髪の線・覆われない塊）と、アタリへ部位分けを渡す道"""

    def test_points_rough_draws_no_outline(self):
        """T1: 体の点がある道の構図ラフは、人物全体の外形を描かない（0 本。外形は頭の上から上げた手へ背景の上を斜めに渡った）。
        体の点が無い道は今のまま（部位の形で描き、外形の名の線は無い）"""
        for pose in (STAND, RAISED, BENT):
            for room in (False, True):
                base = doll(pose, room=room)
                frame = body_frame.measure(base, points=pose)
                whats = [st["what"] for st in rough_strokes.strokes(base, frame)]
                self.assertEqual(whats.count("外形"), 0, whats)
                for need in ("髪", "上着", "右脚", "左脚"):
                    self.assertIn(need, whats)
        base = doll(STAND, room=True)
        rough, info = rough_strokes.plan(base, body_frame.measure(base, points={}))
        self.assertEqual(info["source"], "pieces")
        self.assertNotIn("外形", [st["what"] for st in rough])

    def test_background_before_the_details(self):
        """T2: 大きい物から描き、細部は最後: 背景の線の番号は、顔の形・手・目の位置・手の向きのどれよりも前"""
        for pose in (STAND, RAISED, BENT):
            base = doll(pose, room=True)
            frame = body_frame.measure(base, points=pose)
            whats = [st["what"] for st in rough_strokes.strokes(base, frame)]
            bg = [k for k, w in enumerate(whats) if w.startswith("背景")]
            fine = [k for k, w in enumerate(whats) if w in ("顔の形", "目の位置") or w.endswith(("手", "手の向き"))]
            self.assertTrue(bg and fine, whats)
            self.assertLess(max(bg), min(fine), whats)
            self.assertEqual(whats[0], "動きの線")

    def test_leg_sides_do_not_wave(self):
        """T3: 脚の筒の横の線は、縁を探した点が波打っていても（本物の土台では明るさの段差の揺れで波打った）、0.1H ごとに置き直した線で
        曲がる向きの入れ替わりが 1 回以下（0.1 度より小さい向きの変わりは座標の丸めの揺れなので数えない）。幅は付け根・膝・足首で測る"""
        from unittest import mock
        from atelier.ai import rough_blocks as rb
        real = rb.leg_sides

        def wavy(base, frame, start_y, avoid=None, grid=None):
            got = real(base, frame, start_y, avoid=avoid, grid=grid)
            H = frame["head_h"]
            out = {}
            for s, (outer, inner) in got.items():
                y0 = outer[0][1]
                out[s] = tuple([(x + 0.12 * H * math.sin((y - y0) / (0.08 * H)), y) for x, y in side] for side in (outer, inner))
            return out
        base = doll(BENT)
        frame = body_frame.measure(base, points=BENT)
        with mock.patch.object(rb, "leg_sides", wavy):
            rough = rough_strokes.strokes(base, frame)
        legs = [polyline(st) for st in rough if st["what"] in ("右脚", "左脚")]
        self.assertEqual(len(legs), 4)
        for q in legs:
            self.assertLessEqual(turning_signs(q, frame["head_h"], step=0.1, least=0.1), 1)

    def test_leg_sides_stay_on_the_found_edge(self):
        """T3: 脚の筒の横の線は、縁を探した点の列から頭の高さの 0.04 倍より外へ出ない（曲げた脚で、付け根・膝・足首の 3 点を通る 1 本の
        放物線にした版は、膝の両側で弧が張り出して両脚の間の背景の上を通り、人形で 0.079〜0.097、本物の土台で主役の塊から 18 画素離れた。
        角を丸めた折れ線では 0.015 以下。0.04 は前と後の間）。膝で折れた縁の点の列（作った点）でも、線は点の列から 3 画素の内"""
        from unittest import mock
        from atelier.ai import rough_blocks as rb
        real = rb.leg_sides

        def gap(line, edge):
            def seg(q, p, r):
                dx, dy = r[0] - p[0], r[1] - p[1]
                n = dx * dx + dy * dy
                t = 0.0 if n < 1e-9 else max(0.0, min(1.0, ((q[0] - p[0]) * dx + (q[1] - p[1]) * dy) / n))
                return math.hypot(q[0] - p[0] - t * dx, q[1] - p[1] - t * dy)
            return max(min(seg(q, p, r) for p, r in zip(edge, edge[1:])) for q in line)

        for pose in (STAND, RAISED, BENT):
            got = {}

            def spy(*a, **kw):
                got["sides"] = real(*a, **kw)
                return got["sides"]
            base = doll(pose)
            frame = body_frame.measure(base, points=pose)
            with mock.patch.object(rb, "leg_sides", spy):
                rough = rough_strokes.strokes(base, frame)
            edges = [e for s in ("右", "左") if got["sides"].get(s) for e in got["sides"][s]]
            legs = [polyline(st) for st in rough if st["what"] in ("右脚", "左脚")]
            self.assertEqual(len(legs), 4)
            for line in legs:
                self.assertLessEqual(min(gap(line, e) for e in edges), 0.04 * frame["head_h"])

        def along(p, q, n):
            return [(p[0] + (q[0] - p[0]) * k / n, p[1] + (q[1] - p[1]) * k / n) for k in range(n)]
        for knee in ((-30, 100), (25, 120), (-10, 100)):
            end = (40, 200) if knee[0] < 0 else (-10, 200)
            edge = along((0, 0), knee, 10) + along(knee, end, 10) + [end]
            self.assertLessEqual(gap(rough_strokes.leg_line(edge, knee[1], 100.0), edge), 3.0)   # 放物線は 10〜13 画素

    def test_hair_line_leaves_the_scarf_edge(self):
        """T4: 髪の弧が顎より下でマフラーの縁に沿って下りても（本物の土台で、髪の塊に混じった上着の暗い色まで伸びた）、
        顎より下でマフラー・上着の塊の近くを通る所は描かず、髪の線の一番下は髪の塊の下の端から頭の高さの 0.1 倍の内"""
        from unittest import mock
        from scipy import ndimage
        from atelier.ai import rough_blocks as rb
        from atelier.ai import rough_forms as rf
        base = doll(STAND)
        frame = body_frame.measure(base, points=STAND)
        H, chin = frame["head_h"], frame["head_box"][3]
        scarf = color_mask(base, SCARF)
        ys, xs = np.nonzero(scarf[int(chin) + 2:int(chin) + 20])
        edge = int(xs.max()) - 1   # マフラーの首の帯の右の縁の内側
        cx, cy, rx, ry = (HEAD[0] + HEAD[2]) / 2, (HEAD[1] + HEAD[3]) / 2, (HEAD[2] - HEAD[0]) / 2, (HEAD[3] - HEAD[1]) / 2
        arc = [(cx - rx * math.cos(t), cy - ry * math.sin(t)) for t in np.linspace(0.3, math.pi - 0.3, 14)]
        arc += [(edge, y) for y in range(int(chin) + 3, int(chin) + 18, 3)]   # 顎より下でマフラーの縁をなぞる所

        with mock.patch.object(rf, "hair_arc", lambda m, f, fr: [list(arc)]):
            rough = rough_strokes.strokes(base, frame)
        pts = [q for st in rough if st["what"] == "髪" for q in polyline(st)]
        self.assertTrue(pts)
        far = ndimage.distance_transform_edt(~scarf)
        near = [q for q in pts if q[1] > chin and far[int(q[1]), int(min(SIZE[0] - 1, q[0]))] <= 0.5 * rough_strokes.HAIR_EDGE * H]
        self.assertEqual(near, [])
        blocks, info = rb.figure_blocks(base, frame)
        hair = [b["mask"] for b in blocks if b["what"] == "髪"][0]
        bottom = (np.nonzero(hair.any(axis=1))[0].max() + 1) * info["grid"]
        self.assertLessEqual(max(q[1] for q in pts), bottom + 0.1 * H)

    def test_uncovered_figure_gets_shapes(self):
        """T5: 体の点が無い道で、主役の塊の画素のうち、構図ラフの閉じた形のどれにも入らない画素の割合が 15% 以下。
        広がったスカートの両脇（腰の台形を開きで縁の落ちた芯で測ると外に残った）、太ももの外側（脚の幅を 1 つの中ほどで測ると外に残った）、
        部位に分けられずに残った塊（当てないと腕が消えた）にも形を当てる。前の版はこの人形で 0.186。
        腰の形の下の辺はスカートの裾の幅の 8 割以上（芯で測ると 0.62。0.8 は前と後の間）。
        脚の筒は付け根・膝・足首で幅を測り、太ももから足首へ細くなる脚の 82% 以上を包む（中ほど 1 つの幅では 0.748。0.82 は前と後の間）"""
        from atelier.ai import rough_forms as rf
        share, info = uncovered_share(flared(HUG))
        self.assertEqual(info["source"], "pieces")
        self.assertLessEqual(share, 0.15, (round(share, 3), info.get("pieces")))
        self.assertIn("残りの塊", info["pieces"])
        # 腰の形（スカートの裾を含む閉じた輪）の下の辺は、スカートの裾の幅の 8 割以上（芯で測ると 61.5 / 99 画素）
        base = flared(HUG)
        rough, _info = rough_strokes.plan(base, body_frame.measure(base, points={}))
        def hem_width(pts):
            low = max(y for _x, y in pts)
            hem = [x for x, y in pts if y > low - 6]
            return max(hem) - min(hem)
        waist = max((polyline(st) for st in rough if st["what"] == "大きな色の塊"), key=hem_width)
        skirt = color_mask(base, SKIRT)
        xs = np.nonzero(skirt[np.nonzero(skirt.any(axis=1))[0].max() - 1])[0]
        self.assertGreaterEqual(hem_width(waist), 0.8 * (xs.max() - xs.min() + 1))
        m = np.zeros((90, 40), bool)
        for y in range(90):
            w = 18 if y < 30 else (12 if y < 60 else 7)
            m[y, 20 - w // 2:20 - w // 2 + w] = True
        im = Image.new("1", (160, 360), 0)
        ImageDraw.Draw(im).polygon([tuple(q) for q in rf.leg_tube(m, 4, 140.0)], fill=1)
        big = np.kron(m, np.ones((4, 4), bool))
        self.assertGreaterEqual(float((big & np.asarray(im, bool)).sum() / big.sum()), 0.82)

    def test_atari_gets_the_parts_without_more_parts_calls(self):
        """道: 体の点が無くて部位分けが読める回は、phases の流れでもアタリに部位の塊から測った骨組み（頭の形・肩の線）が出て、主役の形は出ない。
        部位分けの模型は構図ラフと同じ土台で 1 回だけ（アタリが部位分けを受け取らない版と同じ回数）"""
        from unittest import mock
        from atelier.ai import face_features as facefeat
        from atelier.ai import finishers
        lab_full = doll_labels(doll(STAND), STAND)
        calls = []

        class Model:
            @staticmethod
            def parts(path):
                with Image.open(path) as im:
                    size = im.size
                calls.append(size)
                return Image.fromarray(lab_full).resize(size, Image.NEAREST)

        class Doll(Rec):
            def paint(self, prompt, seed, on_step=None, **kw):
                super().paint(prompt, seed, on_step=on_step, **kw)
                return doll(STAND).resize(kw.get("size") or (64, 96), Image.NEAREST)

        def run(strip):
            calls.clear()
            real = atari_strokes.strokes
            cut = (lambda base, frame, persp=None, labels=None, person=False, hands=None: real(base, frame, persp)) if strip else real
            with TemporaryDirectory() as d, mock.patch.dict(facefeat._SEG, clear=True), \
                    mock.patch.object(facefeat, "ready", lambda: True), \
                    mock.patch.object(finishers, "_gen", lambda _name: Model), \
                    mock.patch.object(atari_strokes, "strokes", cut):
                got = phases.draw(Doll(), P, 7, (128, 192), Path(d) / "k", say=lambda m: None, checks=Clean, only_draw=True)
            rows = {r["phase"]: r["numbers"] for r in got["phases"]}
            return rows["アタリ"]["atari"]["strokes"], rows["構図ラフ"]["rough"], len(calls)
        atari, rough, n = run(strip=False)
        self.assertEqual(atari["frame"], "mass")
        self.assertIn("頭の形", atari["drawn"])
        self.assertIn("肩の線", atari["drawn"])
        self.assertNotIn("主役の形", atari["drawn"])
        self.assertEqual(rough["source"], "pencil")   # ラフ画は部位分けではなく模型の絵から鉛筆画で描く（輪郭は outline_plan）
        stripped, _rough, n0 = run(strip=True)
        self.assertNotIn("頭の形", stripped["drawn"])   # 部位分けを渡さないと人物の線が出ない（この試験が渡す道を見ている）
        self.assertEqual(n, n0)
        self.assertGreaterEqual(n, 1)

    def test_atari_mend_keeps_the_parts_lines_without_parts_calls(self):
        """道: 体の点が無くて土台の部位分けからアタリの骨組みを引いた回に、アタリの構図の直し（描かれていない物を描き重ね、下描きが右へ動く）が
        入っても、直したあとの下描きから線を引き直す所では部位分けの模型を呼ばない（同じ絵をもう読んでいれば使い回すだけ）。
        直しを入れた回と入れない回で、部位分けの模型を呼ぶ回数は同じ。直したあとの下描きの部位分けが無いときは、主役の形に替えず、
        前の部位の骨組みの線のまま進み、訳を知らせる（その所を外すと窓のアタリが主役の形に替わる。引き直しで模型を読ませると回数が増える）"""
        import inspect
        from unittest import mock
        from atelier.ai import face_features as facefeat
        from atelier.ai import finishers
        from atelier.ai import phase_tools as pt
        lab_full = doll_labels(doll(STAND), STAND)

        def run(mend):
            calls, inside, mends, req, said, shown = [], [], [], {"n": 0}, [], []

            class Model:
                @staticmethod
                def parts(path):
                    with Image.open(path) as im:
                        size = im.size
                    calls.append(size)
                    inside.append(any(f.function == "atari_lines_after_mend" for f in inspect.stack()))
                    return Image.fromarray(lab_full).resize(size, Image.NEAREST)

            class Doll(Rec):
                def paint(self, prompt, seed, on_step=None, **kw):
                    super().paint(prompt, seed, on_step=on_step, **kw)
                    return doll(STAND).resize(kw.get("size") or (64, 96), Image.NEAREST)

                def refine(self, prompt, seed, image, strength=0.5, on_step=None, on_preview=None):
                    out = super().refine(prompt, seed, image, strength=strength, on_step=on_step, on_preview=on_preview)
                    if prompt.startswith("red scarf"):   # 構図の直し（描かれていない物が言葉の頭に来る）
                        out = image.convert("RGB").copy()
                        ImageDraw.Draw(out).rectangle([28, 30, 36, 34], fill=(220, 40, 40))
                        out = Image.fromarray(np.roll(np.asarray(out), 6, axis=1))   # 直しが下描きを右へ動かした
                        mends.append(1)
                    return out

            class C(Clean):
                @staticmethod
                def request(image, prompt):
                    req["n"] += 1   # 直しを入れる回は、アタリの確かめ（3 回目）から、ずっと欠けている
                    return {"readable": True, "missing": ["red scarf"] if mend and req["n"] >= 3 else [], "extra": [],
                            "people": [], "body": [], "read": []}

            with TemporaryDirectory() as d, mock.patch.dict(facefeat._SEG, clear=True), \
                    mock.patch.object(facefeat, "ready", lambda: True), \
                    mock.patch.object(finishers, "_gen", lambda _name: Model), \
                    mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
                phases.draw(Doll(), "1girl, red scarf", 5, (128, 192), Path(d) / "k", say=said.append, checks=C,
                            on_preview=lambda im: shown.append(im) if phases.PHASE_TAG in im.info else None)
            atari = [im for im in shown if im.info[phases.PHASE_TAG]["layer"] == "アタリ"]
            return len(calls), sum(inside), len(mends), said, atari
        n, inside, mends, said, atari = run(mend=True)
        self.assertGreaterEqual(mends, 1)
        self.assertEqual(inside, 0)   # 直したあとの引き直しから部位分けの模型を呼ばない
        n0, _inside0, mends0, _said0, _atari0 = run(mend=False)
        self.assertEqual(mends0, 0)
        self.assertEqual(n, n0)   # 直しを入れても部位分けの模型を呼ぶ回数は増えない
        self.assertTrue(any("部位分けが無いので" in m for m in said), said[-20:])
        self.assertTrue(atari)
        for im in atari:
            whats = {s.get("what") for s in (im.info[phases.PHASE_TAG].get("strokes") or [])}
            self.assertIn("頭の形", whats)
            self.assertNotIn("主役の形", whats)   # 前の部位の骨組みのまま
        first = np.asarray(atari[0].convert("RGB"))
        self.assertTrue(all((np.asarray(im.convert("RGB")) == first).all() for im in atari))


class RoundSixTest(unittest.TestCase):
    """構図ラフの形の残り（6 回目）: 胴に沿って上げた腕、袖の筒の太さ、折りたたんだ腕の二重の線、部位の形の間の細い隙間、覚えた部位分けの読み"""

    def test_arm_along_the_trunk_is_an_arm_without_a_hand(self):
        """胴の縁に沿う縦に長い欠け（胴の横に上げた腕の、胴の台形からはみ出た所）は、腕の形 1 つにし、手の楕円を付けない。
        飛ばすと腕に形が無くなり（手の楕円だけが肩の横に浮いた）、手と腕に分ける道へ回すと、肘に 2 つ目の手が付いた"""
        from atelier.ai import rough_forms as rf
        fig = np.zeros((180, 64), bool)
        yy, xx = np.mgrid[0:180, 0:64]
        fig |= ((xx - 30) / 10.0) ** 2 + ((yy - 14) / 14.0) ** 2 <= 1   # 頭
        fig[29:96, 18:43] = True   # 胴
        fig[96:171, 19:29] = True  # 脚
        fig[96:171, 33:43] = True
        fig[40:82, 44:49] = True   # 胴の右の縁から 1 升離れて沿う、縦に長い腕
        out = rf.standing_pieces(fig, np.full(fig.shape + (3,), 100.0), 1, 170 / 6, 30.0)
        names = [n for n, _c, _p in out]
        self.assertNotIn("手の塊", names, names)
        arms = [pts for n, _c, pts in out if n == "腕の塊"]
        self.assertEqual(len(arms), 1, names)
        ys = [q[1] for q in arms[0]]
        self.assertLessEqual(min(ys), 40 + 3)
        self.assertGreaterEqual(max(ys), 82 - 3)

    def test_sleeve_side_follows_the_found_edge(self):
        """袖の筒の太さは側ごとに測る。片側が胴に続いて縁が見つからないとき、両側の平均を両側に使うと、袖の外の線が腕の縁より
        外を通った（本物の土台の折りたたんだ腕で 10〜20 画素外。この作った形では 15 画素）。外の線は腕の縁から 2 画素の内"""
        from atelier.ai import rough_forms as rf
        m = np.zeros((100, 120), bool)
        m[:, :60] = True     # 胴
        m[:, 60:80] = True   # 腕（外の縁は x=80）
        lines = rf._tube(m, 1, (70, 10), (70, 90), 5, 40, False)
        outer = max(lines, key=lambda ln: sum(q[0] for q in ln))
        for x, _y in outer:
            self.assertLessEqual(abs(x - 80), 2.0, outer)

    def test_folded_arm_upper_lines_leave_the_forearm(self):
        """肘で深く折りたたんだ腕は、上腕の線（袖）を前腕の筒の内に描かない。前は上腕と前腕の筒の線が腕の縁に平行に並び、
        二重に見えた（この人形で袖の点の 83 / 144 と 72 / 158 が前腕の筒の内）。折りたたんでいない腕の袖は今のまま描く"""
        for pose, folded in ((FOLDED, True), (STAND, False), (RAISED, False)):
            base = doll(pose)
            rough = rough_strokes.strokes(base, body_frame.measure(base, points=pose))
            for s in ("右", "左"):
                sides = [polyline(st) for st in rough if st["what"] == f"{s}前腕" and len(st["points"]) > 2][:2]
                self.assertEqual(len(sides), 2)
                ring = sides[0] + list(reversed(sides[1]))
                up = [polyline(st) for st in rough if st["what"] == f"{s}袖"]
                if not folded:
                    self.assertGreaterEqual(len(up), 2, (pose is STAND, s))
                inside = [q for p in up for q in p if inside_ring(ring, q)]
                self.assertLessEqual(len(inside), 0 if folded else 2, (s, len(inside)))

    def test_thin_seam_between_pieces_gets_no_shape(self):
        """体の点が無い道で、部位の形の間に挟まれた細い隙間（胴の台形と腕の台形の間の上着）には形を当てない（本物の土台で、胴の縁と腕の間に
        幅 12 画素の欠片の四角が出た）。太い残りと、同じくらい細くても縁の半分が背景に面する残り（胴の横に沿う腕。太さだけで決めると
        室内の土台の腕が消えた）には今まで通り当てる"""
        from unittest import mock
        from atelier.ai import rough_forms as rf
        base = Image.new("RGB", SIZE, "white")
        d = ImageDraw.Draw(base)
        d.ellipse(HEAD, fill=HAIR)
        d.rectangle([90, 82, 172, 210], fill=COAT)        # 胴（右の縁の 6 画素は、どの部位の形にも入らない帯）
        d.rectangle([108, 210, 124, 350], fill=SKIN)      # 脚
        d.rectangle([132, 210, 148, 350], fill=SKIN)
        frame = body_frame.measure(base, points={})
        box = lambda x0, y0, x1, y1: [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]
        pieces = [("頭の塊", True, box(96, 12, 160, 84)),
                  ("胴の塊", True, box(86, 78, 112, 214)),     # 胴を 3 つの形で覆い、間に細い隙間（9 画素）と太い隙間（20 画素）を残す
                  ("胴の塊", True, box(121, 78, 132, 214)),
                  ("胴の塊", True, box(152, 78, 166, 214)),
                  ("脚の塊", True, box(104, 206, 152, 356))]
        with mock.patch.object(rf, "standing_pieces", lambda *a, **k: pieces):
            rough, info = rough_strokes.plan(base, frame)
        self.assertEqual(info["source"], "pieces")
        rest = [polyline(st) for st in rough if st["what"] == "大きな色の塊"]   # 部位の形の中心（99・126・128・159）は隙間の外
        cx = [(min(q[0] for q in p) + max(q[0] for q in p)) / 2 for p in rest]
        self.assertTrue(any(132 < x < 152 for x in cx), cx)      # 太い隙間には形を当てる
        self.assertFalse(any(112 < x < 121 for x in cx), cx)     # 細い隙間には当てない（前は 117 に形が出た）
        self.assertTrue(any(166 < x < 176 for x in cx), cx)      # 同じ太さで背景に面する縁の帯には当てる

    def test_parts_known_logs_unexpected_errors(self):
        """覚えた部位分けを読む所（parts_known）は、部位分けの部品が無い・絵が読めないときは黙って None、ほかの例外は None にして記録に残す
        （全部を黙って捨てると、覚えの鍵の間違いまで「読んでいない」に見えた）"""
        from unittest import mock
        from atelier.ai import face_features as facefeat
        from atelier.ai import phase_tools as pt
        im = Image.new("RGB", (8, 8))
        for err in (ImportError("no seg"), OSError("broken"), ValueError("bad")):
            with mock.patch.object(facefeat, "_key", side_effect=err), self.assertNoLogs("atelier.ai.phase_tools", level="WARNING"):
                self.assertIsNone(pt.parts_known(im))
        with mock.patch.object(facefeat, "_key", side_effect=KeyError("key")), \
                self.assertLogs("atelier.ai.phase_tools", level="WARNING") as got:
            self.assertIsNone(pt.parts_known(im))
        self.assertIn("KeyError", "\n".join(got.output))


class CroppedHandConstructionTest(unittest.TestCase):
    def test_unobserved_hand_is_not_closed_at_frame_edge(self):
        pose = {**STAND, "right_elbow": (92, 169), "right_wrist": (90, 201), "left_wrist": (166, 175)}
        im = doll(pose).crop((0, 0, SIZE[0], 208))
        frame = body_frame.measure(im, points=pose)
        self.assertIsNone(frame["hands"]["右"])
        self.assertIsNotNone(frame["hands"]["左"])
        self.assertEqual(frame["wrists"]["右"], pose["right_wrist"])
        self.assertEqual(frame["measured"]["右手"], "outside")
        for strokes in (rough_strokes.strokes(im, frame), atari_strokes.strokes(im, frame)[0]):
            marks = {s["what"] for s in strokes}
            self.assertNotIn("右手", marks)

    def test_observed_partial_hand_and_visible_other_side_are_preserved(self):
        pose = {**STAND, "right_elbow": (92, 169), "right_wrist": (90, 201), "left_wrist": (166, 162)}
        im = doll(pose).crop((0, 0, SIZE[0], 208))
        frame = body_frame.measure(im, points=pose, hands={"hands": [{"box": [86, 194, 101, 208]}]})
        self.assertEqual(frame["hands"]["右"], (86, 194, 101, 208))
        self.assertIsNotNone(frame["hands"]["左"])


if __name__ == "__main__":
    unittest.main()
