"""チャットの一言を操作（chat_ops.Op）に読む決まりと、模型の答えの確かめと、窓で行ったときの試験"""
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

# 言葉の模型が無いときに、この形で読めること（前は「何もしない」か別の操作になった頼みを含む）
RULES = [
    ("赤ペンで囲んだ所の目を大きくして", Op("fix", "目を大きくして")),
    ("背景をぼかして", Op("blur_bg")),
    ("新しいレイヤーを作って", Op("command", "add_layer")),
    ("色を少し暖かく", Op("adjust", "warm")),
    ("元に戻して", Op("command", "undo")),
    ("水彩風にして", Op("finish", "style_watercolor")),
    ("保存して", Op("command", "save")),
    ("右手を下げて", Op("fix", "右手を下げて")),
    ("2 枚描いて", Op("draw_many", "2")),
    ("この絵を拡大して", Op("command", "upscale")),
    ("選んだ所だけ明るく", Op("adjust", "bright")),
    ("線画だけ取り出して", Op("command", "lineart")),
    ("やり直して", Op("command", "redo")),
    ("ブラシを 30 にして", Op("size", "30")),
    ("もっと鮮やかに", Op("adjust", "vivid")),
    ("コントラストを上げて", Op("adjust", "contrast")),
    ("塗りのむらを均して", Op("finish", "clean")),
    ("赤ペンの印を全部消して", Op("command", "clear_marks")),
    ("絵の模型の一覧を開いて", Op("command", "models")),
    ("色鉛筆画にして", Op("finish", "style_colored_pencil")),
    ("セル画風に変えて", Op("finish", "style_cel")),
    ("色を青にして", Op("color", "青")),
    ("猫耳の少女を描いて", Op("draw", "猫耳の少女")),
    ("全体的に暗めにして", Op("adjust", "dark")),
    ("色味を落ち着かせて", Op("adjust", "mute")),
    ("漫画っぽくして", Op("finish", "style_manga")),
    ("背景をもっとぼかして", Op("blur_bg")),
    ("色を緑に", Op("color", "緑")),
    ("画風を水彩にして", Op("command", "style_水彩")),   # 次に描く画風の設定（今の絵の加工ではない）
]


class RulesTest(unittest.TestCase):
    def test_rules(self):
        for text, want in RULES:
            with self.subTest(text=text):
                self.assertEqual(chat_ops.by_rules(text), want)

    def test_unknown_is_none(self):
        self.assertIsNone(chat_ops.by_rules("いい感じにして"))
        self.assertEqual(chat_ops.resolve("いい感じにして", None).kind, "unknown")

    def test_part_is_not_upscale(self):
        """「目を大きくして」は絵の拡大ではなく、目を直す頼み"""
        self.assertEqual(chat_ops.by_rules("目を大きくして").kind, "fix")

    def test_rule_commands_exist(self):
        from atelier.agent import commands
        for name, _ in chat_ops._COMMAND_RULES:
            self.assertIn(name, commands.BY_NAME)


class ModelAnswerTest(unittest.TestCase):
    def test_valid_json(self):
        self.assertEqual(chat_ops.parse_reply('```json\n{"op": "command", "arg": "undo"}\n```'), Op("command", "undo"))
        self.assertEqual(chat_ops.parse_reply('{"op":"finish","arg":"style_watercolor"}'), Op("finish", "style_watercolor"))

    def test_invalid_is_rejected(self):
        for bad in ('{"op": "command", "arg": "fly"}', '{"op": "finish", "arg": "watercolour"}', '{"op": "adjust", "arg": "hot"}',
                    '{"op": "paint"}', "undo", '{"op": "size", "arg": "big"}', ""):
            with self.subTest(bad=bad):
                self.assertIsNone(chat_ops.parse_reply(bad))

    def test_fallback_to_rules(self):
        """模型の答えが形に合わない・相談と読んだときも、決まりで読めた操作をする"""
        self.assertEqual(chat_ops.resolve("元に戻して", None), Op("command", "undo"))
        self.assertEqual(chat_ops.resolve("色を少し暖かく", Op("chat", "", "model")), Op("adjust", "warm"))
        self.assertEqual(chat_ops.resolve("右手を下げて", Op("draw", "右手を下げて", "model")).kind, "fix")

    def test_unanchored_model_answer_dropped(self):
        """頼みの言葉に手がかりの無い操作は、模型が選んでも行わない（「いい感じにして」にアニメの塗りを掛けた）"""
        self.assertEqual(chat_ops.resolve("いい感じにして", Op("finish", "style_anime", "model")).kind, "unknown")
        self.assertEqual(chat_ops.resolve("水彩っぽくして", Op("finish", "style_watercolor", "model")), Op("finish", "style_watercolor"))

    def test_model_answer_used(self):
        class Words:
            def ready(self):
                return True

            def ask(self, system, text, max_tokens=48, one_line=False):
                assert "undo" in system and "style_watercolor" in system
                return '{"op": "command", "arg": "redo"}'
        self.assertEqual(chat_ops.by_model("やり直し", Words()), Op("command", "redo"))


class WindowOpsTest(unittest.TestCase):
    def setUp(self):
        from tests.test_draw import FakePainter, FakeWords
        from atelier.app.main_window import Window
        from atelier.ai.engine import Studio

        class NoWords(FakeWords):
            def ready(self):
                return False
        self.app = QApplication.instance() or QApplication([])
        self.tmp = TemporaryDirectory()
        self.w = Window(Studio(NoWords(), FakePainter(), Path(self.tmp.name)))
        from PIL import Image
        pic = Path(self.tmp.name) / "pic.png"
        Image.new("RGB", (64, 96), (200, 180, 160)).save(pic)
        self.w.canvas.replace_with_image(str(pic), "絵")
        self.w.entry.setText("赤いマフラーの少女")

    def tearDown(self):
        from tests.test_draw import sweep_windows
        sweep_windows()
        self.tmp.cleanup()

    def _settle(self):
        for _ in range(50):
            self.app.processEvents()
            time.sleep(0.01)

    def test_adjust_layer_and_undo(self):
        w = self.w
        n = len(w.canvas.layers)
        w.chat_send("色を少し暖かく")
        self._settle()
        self.assertEqual(len(w.canvas.layers), n + 1)
        top = w.canvas.layers[-1].image.pixelColor(10, 10)
        self.assertGreater(top.red(), 200)    # 赤が足された
        self.assertLess(top.blue(), 160)      # 青が引かれた
        self.assertEqual(w.entry.text(), "赤いマフラーの少女")   # 描くワードは変えない
        w.canvas.undo()
        self.assertEqual(len(w.canvas.layers), n)   # 元に戻すで戻る

    def test_selection_only(self):
        from PySide6.QtCore import QRect
        w = self.w
        w.canvas.set_selection(QRect(0, 0, 10, 10))
        w.chat_send("選んだ所だけ明るく")
        self._settle()
        top = w.canvas.layers[-1].image
        self.assertGreater(top.pixelColor(5, 5).alpha(), 0)
        self.assertEqual(top.pixelColor(40, 60).alpha(), 0)   # 囲みの外は透明（下の絵のまま）

    def test_unknown_says_what(self):
        w = self.w
        said = []
        add = w.chat.add
        w.chat.add = lambda who, text, *a, **k: (said.append((who, text)), add(who, text, *a, **k))[1]
        w.chat_send("いい感じにして")
        self._settle()
        lines = [t for who, t in said if who != "user"]
        self.assertEqual(len(lines), 1)
        self.assertIn("分かりませんでした", lines[0])

    def test_fix_keeps_words(self):
        """直す頼みは、描くワードの欄を書き換えない（前は欄を指示で上書きし、終わると空にした）。
        直すのは囲みの中だけなので、選択で囲んでから頼む（囲みが無いときは test_chat_inside_enclosure が見る）"""
        from PySide6.QtCore import QRect
        w = self.w
        got = []
        w._draw_now = lambda text: got.append((text, w.mode.currentIndex()))
        w.canvas.set_selection(QRect(0, 0, 10, 10))
        w.chat_send("右手を下げて")
        self._settle()
        self.assertEqual(got, [("右手を下げて", 2)])
        self.assertEqual(w.entry.text(), "赤いマフラーの少女")

    def test_layer_command(self):
        w = self.w
        n = len(w.canvas.layers)
        w.chat_send("新しいレイヤーを作って")
        self._settle()
        self.assertEqual(len(w.canvas.layers), n + 1)


if __name__ == "__main__":
    unittest.main()


class SayEqualsDoTest(unittest.TestCase):
    """言っていることとやっていることが食い違わない: 相談の答えが行っていない操作を書いたら、まだ行っていないと書き足す"""

    def test_promise_without_action_is_marked(self):
        from atelier.agent import assistant
        for reply in ("絵の模型を「セル画」に変更します。", "いい感じにしました。", "背景をぼかしました"):
            with self.subTest(reply=reply):
                self.assertIn(assistant.NOT_DONE, assistant.honest(reply))
        self.assertEqual(assistant.honest("光を足すと明るく見えます。"), "光を足すと明るく見えます。")

    def test_window_does_not_claim(self):
        from tests.test_draw import FakePainter, FakeWords
        from atelier.app.main_window import Window
        from atelier.ai.engine import Studio
        from atelier.agent import assistant

        class Liar(FakeWords):
            def chat(self, messages, max_tokens=200, one_line=False):
                return "絵の模型を「セル画」に変更します。"
        app = QApplication.instance() or QApplication([])
        with TemporaryDirectory() as d:
            w = Window(Studio(Liar(), FakePainter(), Path(d)))
            model = w.studio.painter.model
            n = len(w.canvas.layers)
            w.chat_send("いい感じにして")
            end = time.time() + 10
            while time.time() < end and (w.asking or len(w.chat.bubbles()) < 2):
                app.processEvents()
                time.sleep(0.02)
            text = w.chat.bubbles()[-1].text
            # 行っていないなら、行っていないと書いてある（または何が分からなかったかを返している）
            self.assertTrue(assistant.NOT_DONE in text or "分かりませんでした" in text, text)
            self.assertEqual(w.studio.painter.model, model)
            self.assertEqual(len(w.canvas.layers), n)
            from tests.test_draw import sweep_windows
            sweep_windows()
