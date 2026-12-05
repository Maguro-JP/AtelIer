"""単語辞書の対応表で「描かない物」の行のタグを直しても、打ち消しが残って描かない物のままになることの試験。

対応表の打ち消しの行の語は、打ち消しまで含めた「帽子なし」です。その語のまま辞書に覚えると、次から頼みを読むときに
「帽子なし」を描く物として拾い、後ろに打ち消しが無いので、帽子を描かないでの頼みが帽子を描く頼みになった。
画面は本物と同じ経路で、窓を開き、行を直して（ダブルクリックで出る窓の OK も）、頼みの読み取りを見る。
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

from PySide6.QtWidgets import QApplication, QInputDialog, QLineEdit  # noqa: E402

from atelier.words import japanese_terms as jaterms  # noqa: E402


def app():
    return QApplication.instance() or QApplication([])


class NegativeRowFixTest(unittest.TestCase):
    def setUp(self):
        app()
        self.d = TemporaryDirectory()
        self.p = mock.patch.dict(os.environ, {"ATELIER_HOME": self.d.name})   # 本物の辞書に触れない
        self.p.start()

    def tearDown(self):
        self.p.stop()
        self.d.cleanup()

    def dialog(self, text):
        from atelier.panels.word_panel import WordDialog
        entry = QLineEdit(text)
        dlg = WordDialog(entry)
        neg = [i for i, r in enumerate(dlg.rows) if r["kind"] == "neg"]
        self.assertEqual(len(neg), 1, dlg.rows)
        return dlg, neg[0]

    def test_new_tag_on_negative_row_stays_negative(self):
        text = "帽子なしの少女"
        dlg, i = self.dialog(text)
        self.assertEqual(dlg.rows[i]["tags"], ["hat"])
        dlg.fix_row(i, "cap")
        self.assertNotIn("cap", jaterms.tags_from(text))
        self.assertNotIn("hat", jaterms.tags_from(text))
        self.assertEqual(jaterms.negatives(text), ["cap"])
        row = next(r for r in dlg.rows if r["tags"] == ["cap"])   # 窓の対応表も描かない物のまま
        self.assertEqual(row["kind"], "neg")

    def test_double_click_ok_keeps_negative(self):
        text = "傘を持たない少女"
        dlg, i = self.dialog(text)
        self.assertEqual(dlg.rows[i]["tags"], ["umbrella"])
        # 出た窓の文字のまま OK を押す（直さずに閉じても、頼みの読みが変わってはいけない）
        with mock.patch.object(QInputDialog, "getText", side_effect=lambda *a, **k: (k.get("text", ""), True)):
            dlg.map.cellDoubleClicked.emit(i, 1)
        self.assertNotIn("umbrella", jaterms.tags_from(text))
        self.assertEqual(jaterms.negatives(text), ["umbrella"])
        self.assertEqual([r["kind"] for r in dlg.rows if r["tags"] == ["umbrella"]], ["neg"])


if __name__ == "__main__":
    unittest.main()
