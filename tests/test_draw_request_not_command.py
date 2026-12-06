"""描く題材の語に操作の言葉が入っていても（ペンギンのペン、回転木馬の回転）、操作にせずに描く試験。

操作の言葉を字の並びで探していたので、「ペンギン」でペンの道具に替わり、「回転木馬」で表示が回り、「ツアーガイド」で案内の幕が出て、
「文字盤」「四角い箱」「スプレー缶」「筆箱」で道具やブラシが替わり、絵が描かれなかった（チャットでも、描くワードの欄でも）。
操作の言葉そのものを言った頼み（「色を赤にして描いて」「ペンツールにして」「履歴見せて」）は、今までどおり操作をする。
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

# 操作の言葉（ペン・四角・ツアー・回転・文字・スプレー・筆）を、長い語の頭に含む題材
SUBJECTS = ["ペンギン", "四角い箱", "ツアーガイド", "回転木馬", "文字盤", "スプレー缶", "筆箱"]
PLAIN = "カモノハシ"   # 操作の言葉を含まない題材（比べる相手）
# 「〜を描いて」のほかの言い方。描くかどうかは言い方の読み方で決まるので、操作の言葉を含まない題材と同じ道を通ることを確かめる
OTHER_FORMS = ["{}", "{}の絵", "{}の絵をお願い", "{}を描いてね", "{}を描いてほしい", "{}を描け"]

# 操作のあとに「描いて」が付いた頼み。前から操作として伝わっていた（頼み, 操作の名前）
OPERATIONS = [
    ("色を赤にして描いて", "color"), ("枚数を2にして描いて", "count"), ("種を固定して描いて", "seed_lock"), ("保存して描いて", "save"),
    ("レイヤーを足して描いて", "add_layer"), ("太さ10で描いて", "size"), ("回転して描いて", "rotate"),
    ("参考画像に寄せて描いて", "use_reference"), ("消しゴムで消して描いて", "eraser"), ("ペンを太くして描いて", "pen"),
]
# 操作の言葉に、操作の語（ツール・表示・形）、向きや色、頼みの動詞になる名詞（装飾して）、助詞を略した動詞が続く頼み。
# これも前から操作として伝わっていた
STILL_COMMANDS = [
    ("ペンにして", "pen"), ("四角にして", "rect"), ("多角形を描いて", "polyshape"), ("新規で描いて", "mode_new"),
    ("もう一度描いて", "draw_again"), ("ペンで描いて", "pen"), ("大きい円を描いて", "ellipse"), ("回転を戻して", "reset_rotation"),
    ("ペンツールにして", "pen"), ("消しゴムツールにして", "eraser"), ("等倍表示にして", "actual"), ("不透明度を50にして", "opacity"),
    ("クリエイター向けの配置にして", "layout_creator"), ("四角形を描いて", "rect"), ("新規キャンバス 800 600", "new_canvas"),
    ("文字入力にして", "text"), ("履歴一覧を出して", "show_history"), ("鉛筆ブラシにして", "brush"), ("ペン系にして", "pen"),
    ("ツアー開始して", "tour"), ("文字入れて", "text"), ("円描いて", "ellipse"), ("赤ペンにして", "redpen"),
    ("アップデートチェックして", "check_update"), ("ツアー再開", "tour"), ("文字挿入", "text"), ("ライブラリー検索して", "show_library"),
    ("文字装飾して", "text"), ("回転補正する", "rotate"), ("回転右に90度", "rotate"), ("回転左", "rotate"), ("ペン赤にして", "pen"),
]


class WordsTest(unittest.TestCase):
    """言葉の決まり（commands.by_words と chat_ops.by_rules）が、題材の中の操作の言葉を操作に読まない"""

    def test_subjects_are_not_commands(self):
        from atelier.agent import chat_ops
        from atelier.agent.commands import by_words, looks_like_command
        for subject in SUBJECTS:
            for form in ["{}を描いて"] + OTHER_FORMS:
                text = form.format(subject)
                with self.subTest(text=text):
                    self.assertIsNone(by_words(text)[0])
                    self.assertFalse(looks_like_command(text))
                    rule = chat_ops.by_rules(text)
                    self.assertNotEqual(getattr(rule, "kind", None), "command")
        for subject in SUBJECTS:
            with self.subTest(subject=subject):
                self.assertEqual(chat_ops.by_rules(subject + "を描いて"), chat_ops.Op("draw", subject))

    def test_operations_followed_by_draw_stay_operations(self):
        """「色を赤にして描いて」の「色を赤にして」を題材にしない（操作が消えて、操作の言葉が絵の模型に渡っていた）"""
        from atelier.agent.commands import by_words, looks_like_command
        for text, name in OPERATIONS:
            with self.subTest(text=text):
                self.assertTrue(looks_like_command(text))
                self.assertEqual(by_words(text)[0].name, name)

    def test_command_words_still_work(self):
        from atelier.agent.commands import by_words, looks_like_command
        for text, name in STILL_COMMANDS:
            with self.subTest(text=text):
                self.assertTrue(looks_like_command(text))
                self.assertEqual(by_words(text)[0].name, name)

    def test_history_without_particle_is_still_read(self):
        """「履歴見せて」（助詞を略した動詞）の「履歴」は、長い語の頭ではない"""
        from atelier.agent.commands import by_words
        self.assertEqual(by_words("履歴見せて")[0].name, "show_history")
        self.assertEqual(by_words("履歴全部見せて")[0].name, "show_history")
        self.assertIsNone(by_words("履歴書を持つ男性")[0])

    def test_noun_that_does_something_is_a_subject(self):
        """「文字装飾して」は頼みの動詞。「〜している人」「〜する人」は物の様子で、操作の言葉は長い語の頭"""
        from atelier.agent.commands import by_words
        for text in ("ペン習字している人", "ペン習字する人", "回転運動している歯車"):
            with self.subTest(text=text):
                self.assertIsNone(by_words(text)[0])


class _WindowCase(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        self.tmp = TemporaryDirectory()

    def tearDown(self):
        from tests.test_draw import sweep_windows
        sweep_windows()
        self.tmp.cleanup()

    def window(self, words=None):
        """窓と、起きたことの記録（押された道具、AI の答え、開いた窓）"""
        from atelier.ai.engine import Studio
        from atelier.app.main_window import Window
        from tests.test_draw import FakePainter, FakeWords

        class NoWords(FakeWords):
            def ready(self):
                return False
        self.painter = FakePainter()
        w = Window(Studio(words or NoWords(), self.painter, Path(self.tmp.name)))
        w.settings.set("output_dir", str(Path(self.tmp.name) / "out"))
        self.tools, self.said, self.opened = [], [], []
        for key, act in w.tool_actions.items():
            act.triggered.connect(lambda *_a, k=key: self.tools.append(k))
        add = w.chat.add
        w.chat.add = lambda who, text, *a, **k: (self.said.append((who, text)), add(who, text, *a, **k))[1]
        for name in ("start_tour", "save_project"):
            setattr(w, name, lambda *a, n=name, **k: self.opened.append(n))
        return w

    def settle(self, w):
        end = time.time() + 30
        while time.time() < end and (getattr(w, "asking", False) or getattr(w, "bg_pending", 0)):
            self.app.processEvents()
            time.sleep(0.01)
        self.app.processEvents()

    def begin(self, w):
        """頼む前に、記録を空にして表示の角度を覚える（前の頼みで起きたことを次の頼みに数えない）"""
        del self.tools[:], self.said[:], self.opened[:]
        self.angle = w.canvas.angle

    def assert_untouched(self, w, text):
        """道具・表示・案内・保存に触っていない（操作として行っていない）"""
        from atelier.agent.commands import COMMANDS
        says = {c.say for c in COMMANDS}
        self.assertEqual(self.tools, [], text)
        self.assertEqual(self.opened, [], text)
        self.assertEqual(w.canvas.angle, self.angle, text)   # 「回転木馬」で表示を回さない
        self.assertFalse([t for who, t in self.said if who == "ai" and t in says], text)


class ChatTest(_WindowCase):
    """チャットから送ったとき"""

    def chat(self, w, text):
        self.begin(w)
        del self.sent[:]
        w.chat_send(text)
        self.settle(w)
        return list(self.sent), [t for who, t in self.said if who == "ai"]

    def chat_window(self, words=None):
        w = self.window(words)
        self.sent = []
        w.send = lambda once=None: self.sent.append(once)
        return w

    def draws(self, words):
        w = self.chat_window(words)
        for subject in SUBJECTS:
            with self.subTest(subject=subject):
                sent, _ai = self.chat(w, subject + "を描いて")
                self.assertEqual(sent, [subject])   # 題材をそのまま、この回の描く言葉にする
                self.assert_untouched(w, subject)

    def test_draws_without_words_model(self):
        self.draws(None)

    def test_draws_when_words_model_answers_draw(self):
        from tests.test_draw import FakeWords

        class DrawWords(FakeWords):
            def ask(self, system, text, max_tokens=48, one_line=False):
                return '{"op": "draw", "arg": ""}'
        self.draws(DrawWords())

    def test_other_forms_go_the_same_way_as_a_plain_subject(self):
        """「ペンギン」「ペンギンの絵をお願い」「ペンギンを描いてね」も、「ペンにしました」と答えない。カモノハシと同じ道を通る"""
        w = self.chat_window()
        for form in OTHER_FORMS:
            want_sent, want_ai = self.chat(w, form.format(PLAIN))
            self.assert_untouched(w, form.format(PLAIN))
            for subject in SUBJECTS:
                text = form.format(subject)
                with self.subTest(text=text):
                    sent, ai = self.chat(w, text)
                    self.assert_untouched(w, text)
                    self.assertEqual(sent, [s.replace(PLAIN, subject) for s in want_sent])
                    self.assertEqual(ai, [s.replace(PLAIN, subject) for s in want_ai])

    def test_operations_followed_by_draw_are_run(self):
        """「色を赤にして描いて」は色を変える。操作の言葉を絵の模型に渡さない（send を呼ばない）"""
        from PySide6.QtGui import QColor
        from atelier.agent.commands import BY_NAME
        w = self.chat_window()
        w.color_panel.set_color(QColor("#000000"))
        w.ai_panel.set_count(1)
        w.ai_panel.seed_lock.setChecked(False)
        w.ai_panel.use_ref.setChecked(False)
        w.size_box.setValue(6)

        def state():
            return {"color": w.canvas.color.name(), "count": w.ai_panel.count(), "seed": w.ai_panel.seed_lock.isChecked(),
                    "ref": w.ai_panel.use_ref.isChecked(), "size": w.size_box.value(), "angle": w.canvas.angle,
                    "layers": len(w.canvas.layers)}
        changes = {"color": {"color": "#e5322d"}, "count": {"count": 2}, "seed_lock": {"seed": True}, "save": {},
                   "add_layer": {"layers": len(w.canvas.layers) + 1}, "size": {"size": 10}, "rotate": {"angle": w.canvas.angle + 15},
                   "use_reference": {"ref": True}, "eraser": {}, "pen": {}}
        for text, name in OPERATIONS:
            with self.subTest(text=text):
                before = state()
                sent, ai = self.chat(w, text)
                self.assertEqual(sent, [])
                self.assertEqual(ai, [BY_NAME[name].say])
                self.assertEqual(state(), {**before, **changes[name]})
                self.assertEqual(self.tools, [name] if name in ("eraser", "pen") else [])
                self.assertEqual(self.opened, ["save_project"] if name == "save" else [])


class EntryTest(_WindowCase):
    """描くワードの欄に書いて「描く」を押したとき（描く頼みの主な入口）"""

    def setUp(self):
        super().setUp()
        from tests.test_draw import assume_parts
        assume_parts(self)   # 偽の描き手で描く道を通す。描く部品の無い機械でも描き始める

    def test_subject_in_entry_is_drawn(self):
        from tests.test_draw import wait_idle
        for subject in SUBJECTS:
            with self.subTest(subject=subject):
                w = self.window()
                self.begin(w)
                w.entry.setText(subject)
                w.send()
                self.settle(w)
                wait_idle(self.app, w, 60)
                self.assert_untouched(w, subject)
                self.assertEqual(w.entry.text(), subject)   # 操作と読むと、欄を空にしていた
                self.assertEqual(w.last_text, subject)
                self.assertTrue(self.painter.calls, "描き手が呼ばれていない")
                self.assertTrue(w.images, "絵が出来ていない")

    def test_operation_in_entry_is_still_run(self):
        w = self.window()
        self.begin(w)
        w.entry.setText("ペンツールにして")
        w.send()
        self.settle(w)
        self.assertEqual(self.tools, ["pen"])
        self.assertEqual(w.entry.text(), "")
        self.assertIsNone(w.thread)
        self.assertEqual(self.painter.calls, [])


if __name__ == "__main__":
    unittest.main()
