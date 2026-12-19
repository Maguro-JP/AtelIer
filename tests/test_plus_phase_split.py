"""Plus の工程の分け方を確かめる試験。

Plus は Pro と同じ人の描き方の工程（pro_design.PHASES: 構図ラフ → アタリ → 描き込みラフ → 線画 → 清書 → 下塗り → 細部 → 影 → 明暗 → ハイライト → 仕上げ。細部は塗り分ける所のある題材だけ）に
分け、工程ごとに別のレイヤーへ描き、描いた段ごとに確かめ（stage_check）、進み具合の欄に「工程 i/N 名前」を出す。
前は線画・清書と塗りから後の 4 枚だけで、下描きと仕上げが無く、N も段が来るたびに 4 から 9 へ増えていた。
手本は模型が描いた実寸の人物の絵（tests/fixtures/swordswoman-front.png）の頭から胸までを切り出した物（試験の時間を抑えるため）。
"""
import os
import re
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

SAMPLE = ROOT / "tests" / "fixtures" / "swordswoman-front.png"



def plus_phases():
    """Plus が描く工程（Pro の設計の表のうち、PLUS_NOT_YET に無い物）"""
    from atelier.ai import plus_pipeline, pro_design
    return [p for p in pro_design.PHASES if p.name not in plus_pipeline.PLUS_NOT_YET]

class Painter:
    model = "fake"

    def __init__(self, image):
        self.image = image

    def paint(self, *_a, **_k):
        return self.image.copy()


def sample():
    with Image.open(SAMPLE) as im:
        return im.convert("RGB").crop((0, 0, 285, 350))


class PlusPhaseSplitTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from atelier.ai import plus_pipeline
        cls.guide = sample()
        cls.said, cls.rows = [], []
        with TemporaryDirectory() as folder:
            cls.got = plus_pipeline.run(Painter(cls.guide), "a swordswoman in armor, portrait", 7, cls.guide.size,
                                        Path(folder), be_inspected=lambda *_a: plus_pipeline.Inspection(),
                                        say=cls.said.append, on_stage=lambda _im, row: cls.rows.append(row))

    def test_stages_follow_the_pro_design_order_on_their_own_layers(self):
        """描く段は Pro の設計の表の工程の順（Plus がまだ描かない細部を除く）で、それぞれ設計のレイヤーと画材で描く（レイヤーは段ごとに別）"""
        from atelier.ai import pro_design
        drawn = [r for r in self.rows if r["numbers"].get("display_layer")]
        self.assertEqual([r["numbers"]["display_layer"] for r in drawn], [p.layer for p in plus_phases()])
        self.assertEqual([r["phase"] for r in drawn], ["下絵なぞり・" + p.layer for p in plus_phases()])
        self.assertEqual([r["numbers"]["tool"] for r in drawn], [p.medium for p in plus_phases()])
        names = [r["phase"] for r in self.rows]
        self.assertEqual(names[0], "生成した下敷き")
        self.assertEqual(names[-2:], ["指示と崩れの確認", "仕上がりの確認"])
        for r in drawn[:4]:
            self.assertGreater(len(r["drawing_strokes"]), 0, r["phase"])

    def test_each_drawn_stage_is_checked_and_passes(self):
        """描いた段はどれも確かめの結果を持ち、手本の絵では崩れが無い。仕上げで生成した絵と同じに戻る"""
        drawn = [r for r in self.rows if r["numbers"].get("display_layer")]
        for r in drawn:
            check = r["numbers"].get("check")
            self.assertIsNotNone(check, r["phase"])
            self.assertEqual(check["problems"], [], r["phase"])
        self.assertEqual(drawn[-1]["numbers"]["check"]["diff_px"], 0)
        self.assertEqual(self.got["image"].tobytes(), self.guide.tobytes())

    def test_progress_line_counts_every_stage_up_front(self):
        """「工程 i/N 名前」の N は初めから全部の段の数（下敷き・描く 11 段・確かめ 2 つの 14）で、段が来ても増えない。i は 1 から順に進む"""
        heads = [re.match(r"工程 (\d+)/(\d+)「(.+)」$", m) for m in self.said if m.startswith("工程 ")]
        heads = [h for h in heads if h]
        self.assertEqual([int(h.group(1)) for h in heads], list(range(1, 15)))
        self.assertEqual({int(h.group(2)) for h in heads}, {14})
        from atelier.ai.plus_pipeline import stage_label   # 見出しは見せる名前（内部の名前「下絵なぞり・」は出さない）
        self.assertEqual([h.group(3) for h in heads], [stage_label(r["phase"]) for r in self.rows])


class PlusAnySubjectTest(unittest.TestCase):
    def test_object_picture_gets_the_same_stages_without_figure_lines(self):
        """人物を前提にしない: 人物の写っていない絵（箱）でも同じ工程に分け、アタリに頭・肩・腰の線を引かない。
        人物の写っている絵（剣士）でだけ、人物の骨組みの線を引く"""
        from PIL import ImageDraw
        from atelier.ai import plus_pipeline, pro_design
        box = Image.new("RGB", (400, 300), "ivory")
        ImageDraw.Draw(box).rectangle((80, 60, 320, 240), fill="#234b7e", outline="#191414", width=6)
        rows = []
        with TemporaryDirectory() as folder:
            plus_pipeline.run(Painter(box), "a blue box on a table", 7, box.size, Path(folder),
                              be_inspected=lambda *_a: plus_pipeline.Inspection(), on_stage=lambda _im, row: rows.append(row))
        drawn = [r for r in rows if r["numbers"].get("display_layer")]
        # 1 色の箱には塗り分ける細部が無いので、細部の段は描かずに外す（#493）
        self.assertEqual([r["numbers"]["display_layer"] for r in drawn], [p.layer for p in plus_phases() if p.name != "細部"])
        figure = ("頭", "肩", "腰", "顔", "目", "手", "足")
        atari = next(r for r in drawn if r["numbers"]["display_layer"] == "アタリ")["drawing_strokes"]
        self.assertFalse([s["what"] for s in atari if any(w in s["what"] for w in figure)])
        self.assertFalse(plus_pipeline.figure_seen(box))
        with Image.open(SAMPLE) as im:
            self.assertTrue(plus_pipeline.figure_seen(im.convert("RGB")))   # 切り出す前の剣士の絵（顔の目の対が読める）


class PlusFinishSplitTest(unittest.TestCase):
    def test_color_stages_get_closer_and_finish_is_the_generated_picture(self):
        """塗り → 影 → 明暗 → ハイライト → 仕上げ の順に生成した絵へ近づき、仕上げは生成した絵そのもの。
        ハイライトは小さい光の島だけを戻し、広い光の面は仕上げに残す（split の 4 枚と前の 3 枚は同じ）"""
        from atelier.ai import light_steps
        guide = sample()
        steps = light_steps.split_finish(guide)
        old = light_steps.split(guide)
        self.assertEqual(list(steps), ["塗り", "細部", "影", "明暗", "ハイライト", "仕上げ"])
        for name in ("塗り", "細部", "影", "明暗"):
            self.assertEqual(steps[name].tobytes(), old[name].tobytes(), name)
        self.assertEqual(steps["仕上げ"].tobytes(), guide.tobytes())
        ref = np.asarray(guide, np.int16)
        gaps = [float(np.abs(np.asarray(steps[n], np.int16) - ref).mean()) for n in steps]
        self.assertEqual(gaps, sorted(gaps, reverse=True))
        self.assertEqual(gaps[-1], 0.0)
        self.assertLess(gaps[4], gaps[3])   # ハイライトの段で光の点が入る
        self.assertGreater(gaps[4], 0.0)    # 広い光の面は仕上げまで残る

    def test_stage_check_reports_ink_shade_and_a_finish_that_differs(self):
        """確かめは本当に落とす: 線の無い線の段、影の線の入った清書、生成した絵と違う仕上げ"""
        from atelier.ai.plus_pipeline import stage_check
        guide = sample()
        white = Image.new("RGB", guide.size, "white")
        self.assertEqual(stage_check("線画", white, [], guide)["problems"], ["線がありません"])
        shade = [{"what": "影の斜線", "points": [(1, 1, .5), (9, 9, .5)]}]
        self.assertIn("影か斜線の線が 1 本あります", stage_check("清書", guide, shade, guide)["problems"])
        self.assertTrue(stage_check("仕上げ", white, None, guide, previous=guide)["problems"])


if __name__ == "__main__":
    unittest.main()
