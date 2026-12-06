"""読めなかった語に、日本語でタグを書いたときの試験。

絵の模型は日本語を読めないので、日本語のタグは渡さない。日本語だけのタグを空として覚えると、空は
「描く物を変えない語」の印なので、その語は以後どの頼みでも読めなかった語の段から消え、黙って落ちた。
日本語だけのタグは覚えず、読めなかった語のまま残し、画面では英語で書き直すよう同じ窓で聞き直すことを確かめる。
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

REQUEST = "ブランコに座る少女"


class Home:
    """利用者のデータの置き場を一時の所にする（本物の辞書に触れない）"""

    def __enter__(self):
        self.d = TemporaryDirectory()
        self.p = mock.patch.dict(os.environ, {"ATELIER_HOME": self.d.name})
        self.p.start()
        return Path(self.d.name)

    def __exit__(self, *a):
        self.p.stop()
        self.d.cleanup()


def kind_of(word: str, text: str = REQUEST) -> str:
    from atelier.words.japanese_terms import align
    return next(r["kind"] for r in align(text) if r["word"] == word)


def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


class DictionaryTest(unittest.TestCase):
    def test_japanese_only_tag_is_not_kept_as_empty(self):
        from atelier.words import dictionary as worddict
        from atelier.words.japanese_terms import leftover
        with Home():
            self.assertEqual(kind_of("ブランコ"), "lost")
            self.assertFalse(worddict.set_term("ブランコ", "ぶらんこ"))
            self.assertNotIn("ブランコ", worddict.terms())
            self.assertEqual(kind_of("ブランコ"), "lost")   # 読めなかった語の段に出たまま
            self.assertIn("ブランコ", leftover("公園のブランコで遊ぶ男の子"))

    def test_japanese_tag_does_not_wipe_earlier_fix(self):
        from atelier.words import dictionary as worddict
        from atelier.words.japanese_terms import tags_from
        with Home():
            self.assertTrue(worddict.set_term("ブランコ", "swing"))
            self.assertFalse(worddict.set_term("ブランコ", "遊具"))
            self.assertEqual(worddict.terms()["ブランコ"], "swing")
            self.assertIn("swing", tags_from(REQUEST))

    def test_english_part_and_empty_tag_still_kept(self):
        from atelier.words import dictionary as worddict
        with Home():
            self.assertTrue(worddict.set_term("ブランコ", "swing, ぶらんこ"))   # 英語の所だけを渡す
            self.assertEqual(worddict.terms()["ブランコ"], "swing")
            self.assertTrue(worddict.set_term("ブランコ", ""))   # 空は今まで通り、描く物を変えない語として覚える
            self.assertEqual(worddict.terms()["ブランコ"], "")
            self.assertEqual(kind_of("ブランコ"), "quiet")


class WindowTest(unittest.TestCase):
    """読めなかった語の段と単語辞書の窓で、日本語を書いたときに聞き直し、英語で直せば覚える"""

    def test_lost_row_asks_again_for_english(self):
        from PySide6.QtWidgets import QLineEdit
        from atelier.panels.word_panel import LostRow
        from atelier.words import dictionary as worddict
        app()
        with Home():
            entry = QLineEdit(REQUEST)
            changed = []
            row = LostRow(entry, on_change=lambda: changed.append(1))
            row.update_words(["ブランコ"])
            chip = row.flow.itemAt(0).widget()
            answers = iter([("ぶらんこ", True), ("swing", True)])
            with mock.patch("atelier.panels.word_panel.QInputDialog.getText",
                            side_effect=lambda *a, **k: next(answers)) as ask:
                chip.click()
            self.assertEqual(ask.call_count, 2)
            again = ask.call_args_list[1]
            self.assertIn("英語", again.args[2])
            self.assertEqual(again.kwargs.get("text"), "ぶらんこ")   # 書いた語を消さずに出す
            self.assertEqual(worddict.terms()["ブランコ"], "swing")
            self.assertEqual(changed, [1])

            # 聞き直しで閉じたら、何も覚えず、読めなかった語のまま
            worddict.remove_term("ブランコ")
            answers = iter([("遊具", True), ("", False)])
            with mock.patch("atelier.panels.word_panel.QInputDialog.getText",
                            side_effect=lambda *a, **k: next(answers)):
                chip.click()
            self.assertNotIn("ブランコ", worddict.terms())
            self.assertEqual(kind_of("ブランコ"), "lost")
            self.assertEqual(changed, [1])

    def test_word_dialog_keeps_tags_on_japanese(self):
        from PySide6.QtWidgets import QLineEdit
        from atelier.panels.word_panel import WordDialog
        from atelier.words import dictionary as worddict
        app()
        with Home():
            worddict.set_term("ブランコ", "swing")
            dlg = WordDialog(QLineEdit(REQUEST))
            i = [r["word"] for r in dlg.rows].index("ブランコ")
            answers = iter([("遊具", True), ("", False)])
            with mock.patch("atelier.panels.word_panel.QInputDialog.getText",
                            side_effect=lambda *a, **k: next(answers)) as ask:
                dlg.map.cellDoubleClicked.emit(i, 1)
            self.assertEqual(ask.call_count, 2)
            self.assertEqual(worddict.terms()["ブランコ"], "swing")
            self.assertEqual(dlg.map.item(i, 1).text(), "swing")
            dlg.close()


if __name__ == "__main__":
    unittest.main()
