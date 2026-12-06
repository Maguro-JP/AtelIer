"""チャットの「髪の色を赤にして」のような、絵の部位の色を変える頼みの試験。

前は筆の色の決まりが部位の直しより先に当たり、筆の色だけを赤にして「色を赤にしました」と返し、絵の髪は変わらなかった。
言葉の模型が直す（fix）と答えても、決まりの筆の色の方が選ばれた。直しの表も「髪の色を赤に」を訳せず、
直しに回っても模型には「赤い髪」が届かなかった。

ここでは、部位の付いた色の頼みが囲みの中の直しになり（囲みが無ければ、赤ペンで囲んでもらう）、模型に red hair が渡ること、
部位の無い「色を赤にして」「ペンの色を赤にして」は今までどおり筆の色のままであることを確かめる。
"""
import os
import sys
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

from PySide6.QtWidgets import QApplication  # noqa: E402

from atelier.agent import chat_ops  # noqa: E402
from atelier.agent.chat_ops import Op  # noqa: E402

# 絵の部位の色を変える頼み → 直す頼み（arg は囲みの前置きを除いた頼み）
PART_COLOR = [
    ("髪の色を赤にして", Op("fix", "髪の色を赤にして")),
    ("服の色を青に変えて", Op("fix", "服の色を青に変えて")),
    ("目の色を緑にして", Op("fix", "目の色を緑にして")),
    ("髪の色を赤に変えてください", Op("fix", "髪の色を赤に変えて")),
    ("背景の色を青にして", Op("fix", "背景の色を青にして")),
    ("赤ペンで囲んだ所の髪の色を赤にして", Op("fix", "髪の色を赤にして")),   # 囲みがあれば囲みの中を直す
]

# 部位の無い色の頼みは、今までどおり筆の色
BRUSH_COLOR = [
    ("色を赤にして", Op("color", "赤")),
    ("色を青にして", Op("color", "青")),
    ("ペンの色を赤にして", Op("color", "赤")),
    ("ブラシの色を青に", Op("color", "青")),
    ("赤にして", Op("color", "赤")),
]


class PartColorRulesTest(unittest.TestCase):
    def test_part_color_is_fix(self):
        for text, want in PART_COLOR:
            with self.subTest(text=text):
                self.assertEqual(chat_ops.by_rules(text), want)

    def test_brush_color_stays(self):
        for text, want in BRUSH_COLOR:
            with self.subTest(text=text):
                self.assertEqual(chat_ops.by_rules(text), want)

    def test_model_answers_do_not_turn_it_into_brush_color(self):
        """言葉の模型が直す・相談・筆の色のどれと答えても、部位の色の頼みは直しにする"""
        text = "髪の色を赤にして"
        for answer in (Op("fix", "髪を赤く", "model"), Op("chat", text, "model"), Op("color", "赤", "model"),
                       Op("command", "color", "model"), Op("unknown", "", "model"), None):
            with self.subTest(answer=answer):
                self.assertEqual(chat_ops.resolve(text, answer).kind, "fix")

    def test_model_brush_color_without_part_stays(self):
        self.assertEqual(chat_ops.resolve("色を赤にして", Op("color", "赤", "model")), Op("color", "赤"))


class PartColorWordsTest(unittest.TestCase):
    """直しの表で、部位の色の頼みを模型に渡す言葉にする（言葉の模型が無いときの道）"""

    def test_fix_tags(self):
        from atelier.words.japanese_terms import fix_tags
        self.assertEqual(fix_tags("髪の色を赤にして"), (["red hair"], []))
        self.assertEqual(fix_tags("目の色を緑にして"), (["green eyes"], []))
        self.assertIn("blue clothes", fix_tags("服の色を青に変えて")[0])
        self.assertEqual(fix_tags("髪を赤くして"), (["red hair"], []))   # 前から読めていた言い方は変わらない

    def test_fix_words_replace_source_hair_color(self):
        """直す所の描く言葉に red hair が入り、元の絵の black hair は外れる（両方渡すと模型が指示を負かす）"""
        from atelier.ai.engine import Studio, Words
        from tests.test_draw import FakePainter
        with TemporaryDirectory() as d:
            studio = Studio(Words(Path("")), FakePainter(), Path(d))
            said = []
            prompt = studio.fix_words("髪の色を赤にして", "1girl, black hair, red scarf", say=said.append)
        self.assertIn("red hair", prompt)
        self.assertNotIn("black hair", prompt)
        self.assertFalse(any("訳せなかった" in s for s in said), said)


class PartColorWindowTest(unittest.TestCase):
    """窓のチャットから送ったとき、筆の色は変えず、絵を直す道を最後まで通って描き手に red hair が渡る。
    言葉の模型は無い形（本物の Words で、模型のファイルが無い）、描き手は試験用（tests.test_draw の FakePainter）"""

    def setUp(self):
        from tests.test_draw import FakePainter, assume_parts
        from atelier.app.main_window import Window
        from atelier.ai.engine import Studio, Words
        assume_parts(self)
        self.app = QApplication.instance() or QApplication([])
        self.tmp = TemporaryDirectory()
        self.painter = FakePainter()
        self.w = Window(Studio(Words(Path("")), self.painter, Path(self.tmp.name)))
        from PIL import Image
        pic = Path(self.tmp.name) / "pic.png"
        Image.new("RGB", (64, 96), (200, 180, 160)).save(pic)
        self.w.canvas.replace_with_image(str(pic), "絵")
        self.w.entry.setText("赤いマフラーの少女")

    def tearDown(self):
        from tests.test_draw import sweep_windows
        sweep_windows()
        self.tmp.cleanup()

    def _listen(self):
        w, said = self.w, []
        add = w.chat.add
        w.chat.add = lambda who, text, *a, **k: (said.append((who, text)), add(who, text, *a, **k))[1]
        return said

    def test_hair_color_without_enclosure_asks_to_circle_and_keeps_brush(self):
        """囲みが無いときは、筆の色を変えず、絵全体も描き直さず、赤ペンで囲んでもらう（AI の直しは囲んだ所の中だけ）"""
        w = self.w
        brush, layers = w.canvas.color.name(), len(w.canvas.layers)
        said = self._listen()
        w.chat_send("髪の色を赤にして")
        self.assertIsNone(w.thread, said)                          # 絵全体の描き直しを始めない
        self.assertEqual(w.canvas.color.name(), brush)            # 筆の色は変えない
        self.assertEqual(len(w.canvas.layers), layers)
        self.assertEqual(w.entry.text(), "赤いマフラーの少女")
        ai = [t for who, t in said if who == "ai"]
        self.assertTrue(any("囲んで" in t for t in ai), said)      # 囲んでもらう知らせが出る
        self.assertFalse(any(t == "色を赤にしました" for t in ai), said)

    def test_hair_color_fixes_picture_not_brush(self):
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QPainterPath
        w = self.w
        path = QPainterPath()
        path.addRect(QRectF(16, 4, 32, 28))   # 髪のあたりを赤ペンで囲む
        self.assertEqual(w.canvas.redpen.add_shape(path), 1)
        brush, layers = w.canvas.color.name(), len(w.canvas.layers)
        said = self._listen()
        w.chat_send("髪の色を赤にして")
        # 言葉の模型が無いときは、送った中で直しの裏の糸まで始まる。始まらなければ（筆の色にした前の動き）待たずに確かめる
        self.assertIsNotNone(w.thread, said)
        end = time.time() + 600   # 混んだ機械でも描き終わりまで待つ
        while time.time() < end and w.thread is not None:
            self.app.processEvents()
            time.sleep(0.01)
        self.assertIsNone(w.thread, "直しが終わらなかった")
        for _ in range(20):   # 終わりの知らせ（レイヤーに置く）を受ける
            self.app.processEvents()
            time.sleep(0.01)
        redraws = [c for c in self.painter.calls if c[0] == "redraw"]
        self.assertTrue(redraws, said)                            # 絵を直す道を通った
        self.assertIn("red hair", redraws[0][1])                  # 描き手に赤い髪が渡った
        self.assertEqual(w.canvas.color.name(), brush)            # 筆の色は変えない
        self.assertEqual(len(w.canvas.layers), layers + 1)        # 直しは新しいレイヤーに置く
        self.assertEqual(w.entry.text(), "赤いマフラーの少女")     # 描くワードの欄も変えない
        self.assertFalse(any(t == "色を赤にしました" for who, t in said if who == "ai"), said)


if __name__ == "__main__":
    unittest.main()
