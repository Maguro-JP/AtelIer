"""アタリの線は、決め打ちの一覧ではなく、絵の中に見つかった物からだけ決める（atelier/ai/atari_strokes.py の冒頭）。

前は、頭・肩・腰・肘・手首・膝・足首・地面・目の高さ・床の四角を必ず在る物として照らし、絵に無い物を「引かなかった線」として
毎回並べ、主役の形の外に置かれた体の点にも関節の印を引いていた。腰の点の無い上半身の絵では、頭も肩もあるのにアタリの線が 1 本も
無かった。ここでは、
- 上半身の絵（脚も手も無い）に、脚・腰・手の線が無く、絵に無い物を「引かなかった線」に数えないこと（頭と肩は引く）
- 姿勢の模型が主役の形の外に置いた関節の点には印を引かないこと
- 人のいない絵に、体の線が無いこと
- 全身の絵には、今までどおり頭・肩・腰・関節を引くこと
- 描く流れのアタリの工程が 1 回で終わり、同じ線を引き直さないこと
を確かめる"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

from PIL import Image, ImageDraw  # noqa: E402

from atelier.ai import atari_strokes, body_frame, phases  # noqa: E402
from tests.test_phase_tools import Clean, Rec  # noqa: E402
from tests.test_rough_atari_strokes import STAND, doll  # noqa: E402

SIZE = (256, 384)
BODY_WORDS = ("頭", "十字", "肩", "肘", "手首", "腰", "膝", "足首")
# 上半身の絵の体の点: 顔と肩だけ（腰・膝・足首・手首は絵に無い）
UPPER = {"nose": (128, 150), "left_eye": (145, 128), "right_eye": (111, 128), "left_ear": (164, 135),
         "right_ear": (92, 135), "right_shoulder": (70, 262), "left_shoulder": (186, 262)}
# 姿勢の模型が主役の形の外（背景）に肘と膝を置いた回
STRAY = {**UPPER, "right_elbow": (6, 300), "left_elbow": (250, 300), "right_knee": (20, 360), "left_knee": (236, 360)}


def portrait(size=SIZE):
    """上半身の絵: 頭と、下の縁で切れた胴（手も脚も無い）"""
    im = Image.new("RGB", SIZE, "white")
    d = ImageDraw.Draw(im)
    d.polygon([(40, 384), (60, 250), (196, 250), (216, 384)], fill=(60, 90, 200))
    d.ellipse((78, 40, 178, 200), fill=(60, 40, 30))
    d.ellipse((92, 70, 164, 200), fill=(232, 190, 160))
    return im.resize(size)


def landscape(size=SIZE):
    """人のいない絵: 空と山と草原"""
    im = Image.new("RGB", SIZE, (150, 190, 230))
    d = ImageDraw.Draw(im)
    d.polygon([(0, 220), (90, 120), (170, 210), (256, 140), (256, 260), (0, 260)], fill=(90, 110, 90))
    d.rectangle((0, 260, 256, 384), fill=(120, 160, 80))
    return im.resize(size)


def body_lines(whats):
    return {w for w in whats if any(k in w for k in BODY_WORDS)}


class FromPictureTest(unittest.TestCase):
    def test_portrait_gets_head_and_shoulders_only(self):
        """上半身の絵: 頭の丸と十字、肩の線と肩の印を引き、腰・膝・足首・手首の線は無く、引かなかった線も無い"""
        base = portrait()
        frame = body_frame.measure(base, points=UPPER)
        atari, info = atari_strokes.strokes(base, frame)
        whats = {s["what"] for s in atari}
        self.assertLessEqual({"頭の形", "十字・縦", "十字・横", "肩の線", "右肩の印", "左肩の印"}, whats)
        self.assertFalse({w for w in whats if any(k in w for k in ("腰", "膝", "足", "手"))}, whats)
        self.assertNotIn("地面", whats)
        self.assertEqual(info["unread"], {})   # 絵に無い物を「引かなかった線」に数えない
        self.assertNotIn("床の四角", str(info))

    def test_stray_points_off_the_figure_get_no_marks(self):
        """主役の形の外（背景）に置かれた肘と膝の点には印を引かない（絵に無い物の線）"""
        base = portrait()
        frame = body_frame.measure(base, points=STRAY)
        atari, info = atari_strokes.strokes(base, frame)
        whats = {s["what"] for s in atari}
        self.assertFalse({w for w in whats if "肘" in w or "膝" in w}, whats)
        self.assertIn("肩の線", whats)
        self.assertEqual(info["unread"], {})

    def test_scene_without_a_person_gets_no_body_lines(self):
        """人のいない絵（体の点も部位分けも無い）: 体の線は 1 本も無く、人物の線を「引かなかった」とも言わない"""
        base = landscape()
        frame = body_frame.measure(base, points={})
        atari, info = atari_strokes.strokes(base, frame)
        self.assertEqual(body_lines({s["what"] for s in atari}), set())
        self.assertNotIn("人物の骨組み", info["unread"])
        self.assertNotIn("目の高さ", info["unread"])
        self.assertNotIn("床の四角", info["unread"])

    def test_full_figure_still_gets_head_shoulders_hips_and_joints(self):
        """全身の絵（人形）: 頭の丸と十字、肩と腰の線、12 の関節の印を、今までどおり引く"""
        base = doll(STAND)
        frame = body_frame.measure(base, points=STAND)
        atari, info = atari_strokes.strokes(base, frame)
        whats = {s["what"] for s in atari}
        need = {"頭の形", "十字・縦", "十字・横", "肩の線", "腰の線", "地面"}
        need |= {f"{s}{j}の印" for s in ("右", "左") for j in ("肩", "肘", "手首", "腰", "膝", "足首")}
        self.assertLessEqual(need, whats, need - whats)
        self.assertEqual(info["unread"], {})

    def test_full_figure_gets_center_line_and_limb_sticks(self):
        """体の点の読めた全身の絵: 体の中心線と、肩→肘→手首・腰→膝→足首の棒を引く。棒は目安の線（線画の下敷きへ渡さない）"""
        from atelier.ai import stroke_shapes
        base = doll(STAND)
        atari, _info = atari_strokes.strokes(base, body_frame.measure(base, points=STAND))
        whats = {s["what"] for s in atari}
        self.assertLessEqual({"中心線", "右腕の軸", "左腕の軸", "右脚の軸", "左脚の軸"}, whats)
        self.assertTrue(all(stroke_shapes.is_guide(w) for w in whats - {"頭の形"}), whats)
        stick = next(s for s in atari if s["what"] == "右脚の軸")
        self.assertLess(abs(stick["points"][0][1] - STAND["right_hip"][1]), 3)
        self.assertLess(abs(stick["points"][-1][1] - STAND["right_ankle"][1]), 3)

    def test_person_without_points_is_measured_from_the_mask(self):
        """姿勢の模型も部位分けも読めない人物の絵（偽の模型の回）: 主役の形から測った頭・中心線・肩と腰・脚を引く。
        人物の頼みでなければ（person=False）、同じ塊の目印でも体の線を引かない（絵に無い物の線を引かない）"""
        base = doll(STAND)
        frame = body_frame.measure(base, points={})
        self.assertEqual(frame["kind"], "mass")
        atari, info = atari_strokes.strokes(base, frame, person=True)
        whats = {s["what"] for s in atari}
        self.assertLessEqual({"頭の形", "十字・縦", "十字・横", "中心線", "肩の線", "腰の線", "右脚の軸", "左脚の軸",
                              "右膝の印", "左足首の印", "地面"}, whats)
        self.assertEqual(info["skeleton"]["source"], "mask")
        ring = next(s for s in atari if s["what"] == "頭の形")
        ys = [p[1] for p in ring["points"]]
        self.assertLess(abs(max(ys) - STAND["nose"][1]) , 40)   # 頭の丸の下（顎）は鼻の少し下（人形の顎）
        plain, _ = atari_strokes.strokes(base, frame)
        self.assertEqual(body_lines({s["what"] for s in plain}), set())

    def test_mask_frame_ignores_a_sword_tip_and_a_floor_ring(self):
        """足の裏は、主役の形の一番下（剣の先や床の細い輪）ではなく、厚みのある足の幅の塊で測る"""
        im = doll(STAND)
        d = ImageDraw.Draw(im)
        d.ellipse((30, 330, 226, 380), outline=(90, 90, 90), width=3)   # 足元の細い輪
        frame = body_frame.measure(im, points={})
        mf = atari_strokes.mask_frame(im, frame)
        self.assertIsNotNone(mf)
        self.assertLess(abs(mf["ankles"]["右"][1] - STAND["right_ankle"][1]), 0.3 * mf["head_h"], mf["ankles"])


class AtariStepTest(unittest.TestCase):
    """描く流れ（精度優先）のアタリの工程が 1 回で終わり、絵に無い物の線を引き直さない"""

    def run_pro(self, prompt, picture, pts):
        class Painter(Rec):
            def paint(self, prompt, seed, on_step=None, **kw):
                super().paint(prompt, seed, on_step=on_step, **kw)
                return picture(kw.get("size") or (64, 96))

        class Checks(Clean):
            @staticmethod
            def points(image):
                s = image.size[0] / SIZE[0]
                return {"readable": True, "points": {k: (v[0] * s, v[1] * s) for k, v in pts.items()}}

        said, shown = [], []
        with TemporaryDirectory() as d:
            got = phases.draw(Painter(), prompt, 7, (128, 192), Path(d) / "k", say=said.append, checks=Checks,
                              prefer_quality=True,
                              on_preview=lambda im: shown.append(im) if phases.PHASE_TAG in im.info else None)
        atari = [im for im in shown if im.info[phases.PHASE_TAG]["layer"] == "アタリ"]
        rows = [r for r in got["history"] if r["phase"] == "アタリ"]
        return got, atari, rows, said

    def test_portrait_step_ends_once_without_absent_lines(self):
        got, atari, rows, said = self.run_pro("1girl, portrait, upper body", portrait, UPPER)
        self.assertEqual(len(rows), 1)                      # アタリの工程は 1 回で終わる（引き直しの回が無い）
        self.assertEqual(len(atari), 1)                     # 窓へ渡したアタリの線は 1 回だけ
        strokes = atari[0].info[phases.PHASE_TAG]["strokes"]
        whats = [s["what"] for s in strokes]
        self.assertEqual(len(whats), len(strokes))
        self.assertIn("肩の線", whats)
        self.assertFalse({w for w in whats if any(k in w for k in ("腰", "膝", "足首", "手首"))}, whats)
        rec = [r for r in got["phases"] if r["phase"] == "アタリ"][0]["numbers"]["atari"]["strokes"]
        self.assertEqual(rec["unread"], {})
        self.assertFalse([m for m in said if "引かなかった" in m], [m for m in said if "アタリ" in m])

    def test_scene_step_draws_no_body_lines(self):
        got, atari, rows, _said = self.run_pro("landscape, mountains, no humans, scenery", landscape, {})
        self.assertEqual(len(rows), 1)
        self.assertTrue(atari)
        for im in atari:
            whats = {s["what"] for s in im.info[phases.PHASE_TAG].get("strokes") or []}
            self.assertEqual(body_lines(whats), set(), whats)


class PoseCountTest(unittest.TestCase):
    """骨組みの検品が要る体の点の数を絵で決める（17 点のうち 10 点を決め打ちで要るとしない）"""

    def test_portrait_needs_only_face_and_shoulders(self):
        self.assertEqual(phases.Checks.points_lacking(portrait(), UPPER), "")
        no_shoulder = {k: v for k, v in UPPER.items() if not k.endswith("shoulder")}
        self.assertIn("骨組みが読めない", phases.Checks.points_lacking(portrait(), no_shoulder))

    def test_full_figure_still_needs_ten_points(self):
        self.assertIn("骨組みが読めない", phases.Checks.points_lacking(doll(STAND), UPPER))
        self.assertEqual(phases.Checks.points_lacking(doll(STAND), STAND), "")


if __name__ == "__main__":
    unittest.main()
