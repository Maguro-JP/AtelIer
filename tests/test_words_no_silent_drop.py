"""表に訳の無い場所や動きの語（境内、降りる）を黙って落とさず、読めなかった語として利用者に見せ、言葉の模型があれば 1 語ずつ
訳させることを見る。1 語には 1 つの訳だけを渡し、頼んでいない言葉（商店街の storefront）を足さないことも見る。

表に空のタグで置いた語は「描く物を変えない言い回し」として拾われ、読めなかった語の欄にも 1 語ずつの訳にも回らない。
場所（境内）や動き（降りる）を空のタグにすると、模型に渡らないのに、利用者からも渡らなかったことが見えなくなった。
"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

from atelier.words import japanese_terms as jaterms  # noqa: E402

# 頼みと、表に訳が無いので読めなかった語として出るはずの語
SHOWN = {"寺の境内で遊ぶ少女": "境内", "階段を降りる少女": "降り", "電車を降りる女性": "降り"}


class Home:
    """利用者のデータの置き場を一時の所にする（本物の辞書と記録に触れない）"""

    def __enter__(self):
        self.d = TemporaryDirectory()
        self.p = mock.patch.dict(os.environ, {"ATELIER_HOME": self.d.name})
        self.p.start()
        return Path(self.d.name)

    def __exit__(self, *a):
        self.p.stop()
        self.d.cleanup()


class WordsNoSilentDropTest(unittest.TestCase):
    def test_untranslated_place_and_motion_are_shown(self):
        with Home():
            for text, word in SHOWN.items():
                rows = jaterms.align(text)
                kinds = {r["word"]: r["kind"] for r in rows}
                self.assertEqual(kinds.get(word), "lost", (text, rows))
                self.assertFalse([r for r in rows if r["kind"] == "quiet" and r["word"] in word], (text, rows))
                self.assertIn(word, jaterms.leftover(text), text)

    def test_snowing_still_read(self):
        # 訳のある言い回し（雪の降る → snowing）は、空のタグを外しても今までどおり読む
        with Home():
            self.assertIn("snowing", jaterms.tags_from("雪の降る街"))

    def test_language_model_translates_them_word_by_word(self):
        from atelier.ai.engine import ASK_WORD, Words

        class Fake(Words):
            def __init__(self):
                self.asked = []

            def ready(self):
                return True

            def ask(self, system, text, max_tokens=64, one_line=True):
                self.asked.append((system, text))
                if system == ASK_WORD:
                    return {"境内": "shrine grounds", "降り": "descending"}.get(text, "わからない")
                return "1girl, stairs"
        with Home():
            w = Fake()
            out = [t.strip() for t in w.to_prompt("神社の境内で階段を降りる少女").split(",")]
            words = [t for s, t in w.asked if s == ASK_WORD]
            self.assertIn("境内", words)
            self.assertIn("降り", words)
            for t in ("shrine grounds", "descending", "stairs"):
                self.assertIn(t, out)

    def test_one_translation_per_word(self):
        # 1 語に 1 つの訳だけを渡す。商店街に店先（storefront）を足すと、頼んでいない物を描かせた
        with Home():
            self.assertEqual(jaterms.tags_from("商店街を歩く少女"), ["shopping street", "walking", "1girl"])


if __name__ == "__main__":
    unittest.main()
