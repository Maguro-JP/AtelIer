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

    def test_refresh_keeps_the_rows_of_a_detached_folder(self):
        """外付けを外している間に一覧を並べ直しても、そこの作品の評価とタグを索引から消さない（#573、#637）。
        ファイルが無い間は並べず、つなぎ直したら同じ行がまた並ぶ"""
        from atelier.files.library import LIKE, Library
        ext = self.d / "external"
        ext.mkdir()
        entry = self.work("external/kept.png", "sea")
        self.w.library.rate(entry["id"], LIKE)
        self.w.library.set_tags(entry["id"], ["blue"])
        deleted = self.work("deleted.png", "sky")
        shown = lambda: [self.panel.works.item(i).data(Qt.UserRole) for i in range(self.panel.works.count())]  # noqa: E731
        ext.rename(self.d / "parked")
        (self.d / "deleted.png").unlink()
        self.panel.refresh()
        self.assertNotIn(entry["id"], shown())
        rows = {i["id"]: i for i in Library(self.w.library.root).items}
        self.assertNotIn(deleted["id"], rows)   # 同じ場所でファイルだけ消した絵は、前と同じく外す
        self.assertEqual((rows[entry["id"]]["rating"], rows[entry["id"]]["tags"]), (LIKE, ["blue"]))
        (self.d / "parked").rename(ext)
        self.panel.refresh()
        self.assertIn(entry["id"], shown())

    def test_works_of_an_unseen_folder_are_left_out_everywhere(self):
        """日付のフォルダーごと消した（外付けを外した）作品の行は索引に残すが、絵を見せる・渡す・評価する所には出さない"""
        import shutil

        from atelier.agent.commands import BY_NAME
        from atelier.files.library import LIKE, NONE
        (self.d / "day1").mkdir()
        (self.d / "day2").mkdir()
        a = self.work("day1/a.png", "sea")
        away = [self.work(f"day2/b{i}.png", "sky") for i in range(31)]   # スマホに渡す 30 枚の枠を全部占める数
        self.w.library.set_verdict(away[0]["id"], "unfinished")
        self.panel.refresh()
        self.assertEqual(self.w.remote_snapshot()[3][-1], away[-1]["path"])
        shutil.rmtree(self.d / "day2")
        shown = lambda: [self.panel.works.item(i).data(Qt.UserRole) for i in range(self.panel.works.count())]  # noqa: E731
        self.panel.refresh()
        self.assertEqual(shown(), [a["id"]])
        self.panel.set_period("all")
        self.panel.refresh_works()          # 絞り込みを変えても、消えた絵が戻ってこない
        self.assertEqual((shown(), self.panel.shown_label.text()), ([a["id"]], "1 枚"))
        self.assertEqual([i["id"] for i in self.panel._shown_works()], [a["id"]])
        self.panel._fill_folder_menu()
        self.assertEqual(sum(x.isCheckable() for x in self.panel.folder_menu.actions()), 1)
        self.panel.set_period("week")
        self.panel.show_unfinished()        # 出せる未完成が無いので、期間の選びを勝手に変えない
        self.assertEqual(self.panel.period_key(), "week")
        self.w._recent_seen = (None, 0.0, [])   # 確かめ直す間隔を待たずに見る
        self.assertEqual(self.w.remote_snapshot()[3], [a["path"]])
        with mock.patch("atelier.ai.references.find_images", return_value=[]) as find, \
             mock.patch.object(self.w, "in_background", lambda work, done, *_a: done(work())):
            self.w.find_reference("sky")
        self.assertEqual([i["id"] for i in find.call_args.args[1]], [a["id"]])   # 参考画像にも、無い絵を置かない
        BY_NAME["like"].run(self.w, "")
        BY_NAME["broken"].run(self.w, "")
        self.assertEqual((a["rating"], a["flags"]), (LIKE, ["broken"]))
        self.assertTrue(all((i["rating"], i["flags"]) == (NONE, []) for i in away))
        new = self.work("day1/new.png", "sun")
        self.panel.add(new)
        self.assertEqual((shown(), self.panel.shown_label.text()), ([new["id"], a["id"]], "2 枚"))
        self.assertEqual(self.w.remote_snapshot()[3], [a["path"], new["path"]])
        self.assertEqual(len(self.w.library.listing()), 33)   # 行（評価とタグ）は索引に残っている

    def test_words_waiting_for_translation_are_offered_when_reopened(self):
        """訳を待つ間に「言葉を付ける」を開き直すと、待っている言葉が欄に出て、書き足しても先の言葉が消えない"""
        a, jobs = self.work("a.png", "sea"), []
        words = mock.Mock(ask=True)
        words.to_prompt.side_effect = lambda t: {"赤い髪": "red hair"}[t.strip()]
        ask = mock.Mock(side_effect=lambda *_a, text="", **_k: (text + ", blue", True))
        with mock.patch.object(self.w.studio, "words", words), \
             mock.patch.object(self.w, "in_background", lambda work, done: jobs.append((work, done))), \
             mock.patch("atelier.panels.library_panel.QInputDialog.getText", ask):
            self.panel.tag(a["id"], "赤い髪")
            self.panel.tag(a["id"])
            for work, done in jobs:
                done(work())
            self.assertEqual(self.w.library.get(a["id"])["tags"], ["red hair", "blue"])
            self.panel.tag(a["id"])   # 待つ物が無ければ、前と同じく今の言葉が初めの値
            self.assertEqual(ask.call_args.kwargs["text"], "red hair, blue")

    def test_late_translation_does_not_overwrite_a_later_edit(self):
        """遅い翻訳が、同じ作品の後の編集を上書きしない（#620）。別の作品の編集はそれぞれ残る"""
        from atelier.files.library import Library
        a, b = self.work("a.png", "sea"), self.work("b.png", "sky")
        jobs = []
        words = mock.Mock(ask=True)
        words.to_prompt.side_effect = lambda t: {"赤い髪": "red hair", "水彩": "watercolor", "海": "sea"}[t]
        tags = lambda e: next(i for i in Library(self.w.library.root).items if i["id"] == e["id"])["tags"]  # noqa: E731

        def finish(i):
            work, done = jobs[i]
            done(work())
        with mock.patch.object(self.w.studio, "words", words), \
             mock.patch.object(self.w, "in_background", lambda work, done: jobs.append((work, done))):
            self.panel.tag(a["id"], "赤い髪")       # 0: 訳し終わる前に
            self.panel.tag(b["id"], "海")           # 1: 別の作品
            self.panel.tag(a["id"], "blue eyes")    # 同じ作品を英語で直した（すぐ残る）
            self.assertEqual(tags(a), ["blue eyes"])
            finish(0)
            finish(1)
            self.assertEqual((tags(a), tags(b)), (["blue eyes"], ["sea"]))
            self.panel.tag(a["id"], "赤い髪")       # 2
            self.panel.tag(a["id"], "水彩")         # 3: 後の頼みが先に返る
            finish(3)
            jobs[2][1](RuntimeError("訳せない"))    # 古い頼みの失敗も、元の言葉で上書きしない
            self.assertEqual(tags(a), ["watercolor"])
            self.panel.tag(a["id"], "赤い髪")       # 4: 後の編集が無ければ、前と同じく残る
            finish(4)
            self.assertEqual(tags(a), ["red hair"])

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
