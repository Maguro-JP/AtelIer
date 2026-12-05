"""「猫を描いてほしい」「猫の絵を描いて欲しいです」のような、描いてほしいと頼む言い方を描く頼みとして読む試験。
言葉の模型が無い環境（初めて入れた人は模型の置き場が空）でも、決まりで描く頼みと読み、
「どの操作にするかが分かりませんでした」で終えずに描くことを、文の読みと窓の chat_send の経路の両方で確かめる"""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

from atelier.agent import assistant, chat_ops  # noqa: E402
from atelier.agent.chat_ops import Op  # noqa: E402
from tests.test_chatbrain import Flow  # noqa: E402
from tests.test_draw import FakeWords  # noqa: E402

# 頼みの文と、描く物として取り出す言葉
WISHES = [
    ("猫を描いてほしい", "猫"),
    ("猫の絵を描いて欲しいです", "猫の絵"),
    ("猫を描いてほしいです。", "猫"),
]


class WishTextTest(unittest.TestCase):
    def test_draw_request_reads_wish(self):
        for text, want in WISHES:
            with self.subTest(text=text):
                self.assertEqual(assistant.draw_request(text), want)

    def test_rules_resolve_to_draw_without_model(self):
        for text, want in WISHES:
            with self.subTest(text=text):
                self.assertEqual(chat_ops.by_rules(text), Op("draw", want))
                self.assertEqual(chat_ops.resolve(text, None), Op("draw", want))

    def test_existing_forms_unchanged(self):
        """今まで読めていた言い方は、同じ物を取り出す"""
        self.assertEqual(assistant.draw_request("猫を描いてください"), "猫")
        self.assertEqual(assistant.draw_request("猫を描いて"), "猫")
        self.assertIsNone(assistant.draw_request("髪を長くしてほしい"))   # 描く頼みでない「〜してほしい」は描かない


class NoModel(FakeWords):
    def ready(self):
        return False


class WishWindowTest(Flow):
    def test_wish_draws_without_language_model(self):
        self.w.entry.setText("赤いマフラーの少女")
        self.w.studio.words = NoModel()
        for text, want in WISHES:
            with self.subTest(text=text):
                sent = []
                with mock.patch.object(self.w, "send", lambda once=None: sent.append(once)):
                    self.w.chat_send(text)
                    self.pump(lambda: not self.w.asking)
                self.assertEqual(sent, [want])
                last = self.texts()[-1]
                self.assertNotIn("分かりませんでした", last)
                self.assertIn(want, last)
                self.assertEqual(self.w.entry.text(), "赤いマフラーの少女")   # 描くワードの欄は変えない


if __name__ == "__main__":
    unittest.main()
