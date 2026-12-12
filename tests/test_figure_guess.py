"""体の点の模型が無いときも、人物のラフ画とアタリが骨組み（頭・肩・腰・手足）で描かれること。

前は体の点が読めないと塊の目印（body_frame.mass_frame）になり、ラフ画は人物全体の外形の袋 1 つと中心線、
アタリは外形と横線だけで、利用者に「ラフ画でもアタリでもない」と言われた。figure_guess は顔の肌と主役の形から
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
        got = self.whats("アタリ")
        for need in ("頭の形", "十字・縦", "十字・横", "肩の線", "腰の線", "右脚の軸", "左脚の軸", "右膝の印", "左膝の印"):
            self.assertIn(need, got)

    def test_rough_draws_parts_not_one_outline(self):
        got = self.whats("ラフ画")
        self.assertNotIn("外形", got)
        for need in ("髪", "顔の形", "右脚", "左脚"):
            self.assertIn(need, got)


if __name__ == "__main__":
    unittest.main()
