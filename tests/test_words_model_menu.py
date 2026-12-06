"""「言葉の模型を選ぶ…」の置き場の試験。

項目は意味の合うメニューに置く（CLAUDE.md の「ユーザーの決めたこと」）。模型は「AI」のメニューで切り替え
（decisions.md 2026-10-24）、「設定」のメニューには模型を置かない（decisions.md 2026-11-01）。
0.1.11 で言葉の模型を選ぶ項目だけが「設定」に置かれ、絵の模型と模型の管理のある「AI」と分かれていた。
ここでは、項目が「AI」の「模型の管理…」の隣にだけあり、押すと選ぶ窓が開いて選んだ物を覚えることを、
利用者と同じメニューの入口から確かめる。
"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests.test_works import window  # noqa: E402

ITEM = "言葉の模型を選ぶ…"


def top_menus(w) -> dict:
    return {a.text(): a.menu() for a in w.menuBar().actions() if a.menu() is not None}


def opened_texts(menu) -> list[str]:
    """開いたときの項目（「AI」は開くたびに作り直すので、開いたことにしてから読む）"""
    menu.aboutToShow.emit()
    return [a.text() for a in menu.actions() if not a.isSeparator()]


class WordsModelMenuTest(unittest.TestCase):
    def setUp(self):
        self._d = TemporaryDirectory()
        self.addCleanup(self._d.cleanup)
        env = mock.patch.dict(os.environ, {"ATELIER_HOME": self._d.name})
        env.start()
        self.addCleanup(env.stop)
        self.w = window(self._d.name)
        self.addCleanup(lambda: (self.w.hide(), self.w.deleteLater()))

    def test_item_lives_in_ai_menu_next_to_model_manager(self):
        menus = top_menus(self.w)
        self.assertNotIn(ITEM, opened_texts(menus["設定"]))
        ai = opened_texts(menus["AI"])
        self.assertIn(ITEM, ai)
        self.assertEqual(abs(ai.index(ITEM) - ai.index("模型の管理…")), 1, ai)
        # 開き直して作り直しても残り、メニューバーの入口は 1 か所だけ
        ai = opened_texts(menus["AI"])
        self.assertEqual(ai.count(ITEM), 1, ai)
        elsewhere = [name for name, m in menus.items() if name != "AI" and ITEM in opened_texts(m)]
        self.assertEqual(elsewhere, [])

    def test_item_opens_chooser_and_remembers_choice(self):
        from PySide6.QtCore import QSettings
        from atelier.app.settings import Settings
        from atelier.models.manager import words_chosen
        w = self.w
        w.settings = Settings(QSettings(str(Path(self._d.name) / "s.ini"), QSettings.IniFormat))   # 利用者の設定に書かない
        w._studio_from_settings = lambda: w.studio   # 偽の模型のまま（本物の模型を読みに行かない）
        menu = top_menus(w)["AI"]
        opened_texts(menu)
        acts = [a for a in menu.actions() if a.text() == ITEM]
        self.assertEqual(len(acts), 1, "「AI」のメニューに言葉の模型を選ぶ項目が無い")
        act = acts[0]
        asked = []

        def get_item(parent, title, label, items, current=0, editable=True):
            asked.append(list(items))
            return "使わない", True
        with mock.patch("PySide6.QtWidgets.QInputDialog.getItem", get_item):
            act.trigger()
        self.assertEqual(len(asked), 1)
        self.assertEqual(asked[0][-1], "使わない")
        self.assertTrue(words_chosen(w.settings))
        self.assertEqual(w.settings.get("words_model"), "")


if __name__ == "__main__":
    unittest.main()
