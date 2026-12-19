"""体の点の模型が無いときも、人物の構図ラフとアタリが骨組み（頭・肩・腰・手足）で描かれること。

前は体の点が読めないと塊の目印（body_frame.mass_frame）になり、構図ラフは人物全体の外形の袋 1 つと中心線、
アタリは外形と横線だけで、利用者に「構図ラフでもアタリでもない」と言われた。figure_guess は顔の肌と主役の形から
体の点の見当を取る。ここでは library/samples の本物の絵で、見当の点が人の並びになり、Pro のアタリが
頭の形と十字・肩と腰の線・関節の印・腕と脚の軸を持つことを確かめる。
"""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

from PIL import Image  # noqa: E402

from atelier.ai import figure_guess  # noqa: E402
from tests.test_pro_line_layers import run_pro  # noqa: E402

PEOPLE = ROOT / "library" / "samples" / "people"


class FigureGuess(unittest.TestCase):
    def test_points_follow_a_standing_person(self):
        """立ち絵の点: 目 < 肩 < 腰 < 膝 < 足首 の順に下へ並び、左右の肩は顔をはさむ"""
        for name in ("anime-ideal-female.png", "base-female.png", "race-elf-male.png", "outfit-plaid-skirt.png"):
            im = Image.open(PEOPLE / name).convert("RGB")
            p = figure_guess.points(im)
            for k in ("nose", "right_shoulder", "left_shoulder", "right_hip", "left_hip", "right_knee", "right_ankle"):
                self.assertIn(k, p, name)
            ys = [p["nose"][1], p["right_shoulder"][1], p["right_hip"][1], p["right_knee"][1], p["right_ankle"][1]]
            self.assertEqual(ys, sorted(ys), (name, ys))
            self.assertLess(p["right_shoulder"][0], p["nose"][0], name)
            self.assertGreater(p["left_shoulder"][0], p["nose"][0], name)
            self.assertLess(p["right_ankle"][1], im.height, name)

    def test_bust_rough_draws_torso_and_sleeves(self):
        """胸から上だけの絵（立ち絵の上 42% を切った物）でも、構図ラフに上着と両袖が出て、絵の下の縁に沿う線を引かない"""
        from atelier.ai import body_frame, rough_strokes
        for name in ("base-female.png", "outfit-white-hoodie.png", "race-elf-male.png"):
            full = Image.open(PEOPLE / name).convert("RGB")
            im = full.crop((0, 0, full.width, int(full.height * 0.42)))
            frame = body_frame.measure(im, points=figure_guess.points(im))
            strokes, info = rough_strokes.plan(im, frame)
            for need in ("上着", "右袖", "左袖"):
                self.assertIn(need, info.get("drawn") or [], name)
            if name == "base-female.png":   # 下の縁にわずかに入ったスカートの帯は、形が読めないので描かない
                self.assertNotIn("スカート", info.get("drawn") or [], name)
            for s in strokes:
                pts = s.points if hasattr(s, "points") else s["points"]
                along = sum(1 for p in pts if p[1] >= im.height - 2)
                self.assertLess(along, max(3, len(pts) // 2), (name, s.get("what") if isinstance(s, dict) else None))

    def test_no_guess_without_a_human_face(self):
        """人の肌の色の顔が無い絵・何人も並んだ絵では見当を作らない（塊の目印のまま）"""
        for name in ("skin-blue-female.png", "body-types-female.png"):
            self.assertEqual(figure_guess.points(Image.open(PEOPLE / name).convert("RGB")), {}, name)


class ProSketchWithoutPoseModel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ref, cls.shown = run_pro(last="アタリ")

    def whats(self, layer):
        return {s.get("what") for s in self.shown[layer][1]}

    def test_atari_has_head_cross_shoulders_hips_and_limbs(self):
        """体の点が見当だけ（体の点の模型が無い）のアタリは、見当の比の位置ではなく、主役の形から測り直した頭の丸と十字・
        中心線・肩と腰の線・脚の棒と関節を引く（decisions.md 2026-12-12「姿勢の模型が読めない回も、主役の形から測れる物は引く」）"""
        got = self.whats("アタリ")
        for need in ("頭の形", "十字・縦", "十字・横", "中心線", "肩の線", "腰の線", "右脚の軸", "左脚の軸"):
            self.assertIn(need, got)

    def test_rough_draws_outlines_of_the_picture_without_guides(self):
        """構図ラフは模型の絵から描く鉛筆画の線だけ（当たり・輪郭・探りの重ね線・細部・背景の物・調子の斜線。rough_strokes.pencil_plan。
        人形の部品や中心の線・動きの線のような目安の線を描かない）"""
        from atelier.ai import stroke_shapes
        got = self.whats("構図ラフ")
        self.assertIn("輪郭", got)
        self.assertLessEqual(got, {"当たり", "輪郭", "探り", "細部", "背景", "調子"})
        self.assertFalse([w for w in got if stroke_shapes.is_guide(w)])


if __name__ == "__main__":
    unittest.main()
