"""ライブラリーの欄を絵を見る所にし、設定を欄の外へ出した形を確かめる。

好みの言葉は欄に出さず裏で読み取って設定の「好み」に出す、作品の右クリックからキャラクターとして登録して名前を直し消せる、
欄の見出しの歯車で設定の「保存」が開く、の 3 つ。前は好みのタブと保存先・フォルダの登録が欄に並び、絵を見る所が狭かった。
"""
import os
from unittest import mock

from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from tests.test_proposals import Flow


class LibraryPanelSettings(Flow):
    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ, {"ATELIER_HOME": str(self.d / "home")})
        env.start()
        self.addCleanup(env.stop)
        self.panel = self.w.library_panel
        if not self.w.panel_in_front("library"):
            self.w.toggle_panel("library")

    def work(self, name: str, prompt: str) -> dict:
        path = self.d / name
        Image.new("RGB", (32, 48), (200, 80, 60)).save(path)
        return self.w.library.add_work(str(path), {"prompt": prompt, "style_name": "水彩"})

    def menu_texts(self, menu):
        return [a.text() for a in menu.actions() if not a.isSeparator()]

    def menu_for(self, item_id):
        self.panel.refresh()
        view = self.panel.works
        row = next(i for i in range(view.count()) if view.item(i).data(Qt.UserRole) == item_id)
        return self.panel._menu(view, view.visualItemRect(view.item(row)).center(), run=False)

    def test_taste_tab_is_gone_and_taste_is_counted_behind(self):
        from atelier.app.settings import SettingsDialog
        from atelier.files.library import DISLIKE, LIKE
        tabs = self.panel.tabs
        self.assertNotIn("好み", [tabs.tabText(i) for i in range(tabs.count())])
        for prompt, rating in (("red hair, watercolor", LIKE), ("red hair, armor", LIKE),
                               ("dark, horror", DISLIKE), ("dark, gore", DISLIKE)):
            self.panel.rate(self.work(f"{len(self.w.library.items)}.png", prompt)["id"], rating)
        p = self.w.library.profile()   # 欄に出さなくても、評価のたびに裏で集計される
        self.assertEqual((p["tags"], p["avoid"]), (["red hair"], ["dark"]))
        dlg = SettingsDialog(self.w.settings, self.w, "好み")
        self.assertIs(dlg.tabs.currentWidget(), dlg.pages["好み"])
        self.assertIn("red hair", dlg.taste_summary.text())
        self.assertIn("dark", dlg.taste_summary.text())
        self.w.layout_store.setValue("use_taste", 0)
        dlg = SettingsDialog(self.w.settings, self.w, "好み")
        dlg.use_taste.setChecked(True)
        dlg.save()   # 「好みで描く」は設定の窓で入れ外しし、描く言葉に効く
        self.assertIn("red hair", self.w.ai_panel.style_tags())
        dlg = SettingsDialog(self.w.settings, self.w, "好み")
        dlg.use_taste.setChecked(False)
        dlg.save()
        self.assertNotIn("red hair", self.w.ai_panel.style_tags())

    def test_register_character_from_menu_then_rename_and_remove(self):
        from atelier.ai.references import RefSets
        item = self.work("hero.png", "1girl")
        before = len([d for d in RefSets().all() if d["kind"] == "character"])
        menu = self.menu_for(item["id"])
        reg = next(a for a in menu.actions() if a.text() == "キャラクターとして登録…")
        self.assertTrue(reg.toolTip())
        with mock.patch("atelier.panels.library_panel.QInputDialog.getText", return_value=("ミナ", True)):
            reg.trigger()
        chars = [d for d in RefSets().all() if d["kind"] == "character"]
        self.assertEqual(len(chars), before + 1)
        self.assertEqual(chars[-1]["name"], "ミナ")
        self.assertEqual(chars[-1]["images"], [item["path"]])
        texts = self.menu_texts(self.menu_for(item["id"]))
        self.assertIn("キャラクター「ミナ」の名前を直す…", texts)
        rename = next(a for a in self.menu_for(item["id"]).actions() if a.text() == "キャラクター「ミナ」の名前を直す…")
        with mock.patch("atelier.panels.library_panel.QInputDialog.getText", return_value=("ミナミ", True)):
            rename.trigger()
        self.assertIsNone(RefSets().get("ミナ"))
        self.assertEqual(RefSets().get("ミナミ")["target"], "ミナミ")
        drop = next(a for a in self.menu_for(item["id"]).actions() if a.text() == "キャラクター「ミナミ」の登録を外す")
        drop.trigger()
        self.assertEqual(len([d for d in RefSets().all() if d["kind"] == "character"]), before)
        self.assertTrue(os.path.isfile(item["path"]), "登録を外しても絵は消さない")
        self.assertNotIn("キャラクター「ミナミ」の登録を外す", self.menu_texts(self.menu_for(item["id"])))

    def test_gear_opens_save_settings(self):
        from atelier.app import settings as st
        gear = self.w.library_gear
        self.assertEqual(gear.text(), "⚙")
        self.assertTrue(gear.toolTip())
        self.assertIs(gear.parent(), self.w.panels["library"][0].titleBarWidget())
        seen = []

        def exec_(dlg):
            seen.append(dlg.tabs.tabText(dlg.tabs.currentIndex()))
            seen.append(dlg.tabs.currentWidget() is dlg.pages["保存"])
            return 0
        with mock.patch.object(st.SettingsDialog, "exec", exec_):
            QTest.mouseClick(gear, Qt.LeftButton)
        self.assertEqual(seen, ["保存", True])
        # 欄には設定（フォルダの足し外し）を並べない
        texts = {b.text() for b in self.panel.findChildren(type(gear))}
        self.assertFalse(texts & {"フォルダを追加…", "一覧から外す", "好みを AI プリセットにする"})
