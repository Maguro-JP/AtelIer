"""完成・未完成を利用者が手で付け替える。

AI の検品の判定は見逃しも見誤りもするので、利用者の判定を優先し、AI の元の判定は別の欄に残す。
付け替え（両向き）、再起動のあと、続きから描く一覧への出入り、元に戻す、右クリックと詳細の窓の置き場を確かめる。
"""
import json
import os
from unittest import mock

from PIL import Image
from PySide6.QtCore import Qt

from atelier.files import pause_keep as pausekeep
from atelier.files.library import FINISHED, UNFINISHED, Library
from tests.test_proposals import Flow


class ManualVerdict(Flow):
    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ, {"ATELIER_HOME": str(self.d / "home")})
        env.start()
        self.addCleanup(env.stop)
        pausekeep.ROOT = self.d / "paused"
        self.addCleanup(setattr, pausekeep, "ROOT", None)
        learned = mock.patch("atelier.ai.own_style.learn_from")   # 学び直しの中身（検品の基準）はここでは測らない
        self.learn = learned.start()
        self.addCleanup(learned.stop)
        self.panel = self.w.library_panel
        if not self.w.panel_in_front("library"):
            self.w.toggle_panel("library")
        self.ai_done = self.work("done.png", {})
        self.ai_held = self.work("held.png", {"drawing_route": "plus", "passed": False,
                                              "plus_review": {"defects": ["指が 6 本"]}})

    def work(self, name, meta):
        path = self.d / name
        Image.new("RGB", (32, 48), (200, 80, 60)).save(path)
        return self.w.library.add_work(str(path), dict(meta, prompt="red hair"))

    def menu_actions(self, item_id):
        self.panel.refresh()
        view = self.panel.works
        row = next(i for i in range(view.count()) if view.item(i).data(Qt.UserRole) == item_id)
        menu = self.panel._menu(view, view.visualItemRect(view.item(row)).center(), run=False)
        return {a.text(): a for a in menu.actions() if not a.isSeparator()}

    def label(self, item_id):
        view = self.panel.works
        return next(view.item(i).text() for i in range(view.count()) if view.item(i).data(Qt.UserRole) == item_id)

    def in_resume_list(self, path):
        return [r for r in pausekeep.listing() if r["kind"] == "image" and r["job"]["path"] == str(path)]

    def test_both_ways_from_menu_win_over_ai_and_survive_restart(self):
        lib = self.w.library
        self.assertFalse(self.ai_done["unfinished"])
        self.assertTrue(self.ai_held["unfinished"])
        acts = self.menu_actions(self.ai_done["id"])
        self.assertTrue(acts["未完成にする"].toolTip())   # 説明はツールチップ
        acts["未完成にする"].trigger()
        acts = self.menu_actions(self.ai_held["id"])
        acts["完成にする"].trigger()
        self.assertEqual([r["path"] for r in lib.unfinished()], [self.ai_done["path"]])
        self.assertIn(self.ai_held["path"], [r["path"] for r in lib.works()])   # 完成にした絵は好み・学習の候補に入る
        self.assertEqual(self.label(self.ai_done["id"]), "未完成（手動）")   # 利用者の判定は見分けられる
        self.assertEqual(self.label(self.ai_held["id"]), "完成（手動）")
        self.learn.assert_any_call(self.ai_done["path"], "reject", "")   # 検品の学びの材料にする
        self.learn.assert_any_call(self.ai_held["path"], "pass", "")

        self.w.library = Library(lib.root)   # 再起動と同じく索引を読み直す
        self.panel.refresh()
        again = {r["id"]: r for r in self.w.library.items}
        self.assertEqual((again[self.ai_done["id"]]["verdict"], again[self.ai_done["id"]]["unfinished"],
                          again[self.ai_done["id"]]["ai_unfinished"]), (UNFINISHED, True, False))
        self.assertEqual((again[self.ai_held["id"]]["verdict"], again[self.ai_held["id"]]["unfinished"],
                          again[self.ai_held["id"]]["ai_unfinished"]), (FINISHED, False, True))
        self.assertEqual(self.label(self.ai_held["id"]), "完成（手動）")
        log = [json.loads(x) for x in (lib.root / "verdicts.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual([(x["ai"], x["user"]) for x in log], [("完成", "未完成"), ("未完成", "完成")])

    def test_resume_list_follows_verdict_and_resume_opens_the_picture(self):
        self.panel.set_verdict(self.ai_done["id"], UNFINISHED, "顔が平たい")
        self.assertEqual(len(self.in_resume_list(self.ai_done["path"])), 1)
        self.assertEqual(self.w.library.get(self.ai_done["id"])["verdict_reason"], "顔が平たい")
        self.assertFalse(self.w.activity.resume_tool.isHidden())   # 進み具合の欄の「再開」に出る
        self.w.new_blank(64, 64)
        rec, = self.in_resume_list(self.ai_done["path"])
        self.assertTrue(self.w.resume_paused(rec["key"]))
        self.assertEqual(tuple(self.w.canvas.size_px()), (32, 48))   # 未完成にした絵を開いて続きから描ける
        self.panel.set_verdict(self.ai_done["id"], FINISHED)
        self.assertEqual(self.in_resume_list(self.ai_done["path"]), [])   # 完成にしたら一覧から外れる
        self.panel.set_verdict(self.ai_held["id"], FINISHED)
        self.assertEqual(self.in_resume_list(self.ai_held["path"]), [])

    def test_undo_and_back_to_ai(self):
        lib = self.w.library
        self.panel.set_verdict(self.ai_held["id"], FINISHED)
        self.panel.set_verdict(self.ai_held["id"], UNFINISHED)
        self.assertEqual(len(self.in_resume_list(self.ai_held["path"])), 1)
        acts = self.menu_actions(self.ai_held["id"])
        acts["判定の付け替えを元に戻す"].trigger()
        self.assertEqual(lib.get(self.ai_held["id"])["verdict"], FINISHED)
        self.assertEqual(self.in_resume_list(self.ai_held["path"]), [])   # 戻すと一覧も戻る
        self.menu_actions(self.ai_held["id"])["AI の判定に戻す"].trigger()
        got = lib.get(self.ai_held["id"])
        self.assertEqual((got["verdict"], got["unfinished"]), (None, True))
        self.assertEqual(self.label(self.ai_held["id"]), "未完成")
        self.panel.undo_verdict()
        self.assertEqual(lib.get(self.ai_held["id"])["verdict"], FINISHED)

    def test_detail_window_changes_verdict(self):
        acts = self.menu_actions(self.ai_held["id"])
        acts["詳細…"].trigger()
        dlg = self.panel._detail
        self.assertIn("AI の判定: 未完成", dlg.ai_line.text())
        self.assertIn("まだ付けていません", dlg.user_line.text())
        self.assertTrue(all(b.toolTip() for b in (dlg.finish_button, dlg.unfinish_button, dlg.ai_button, dlg.undo_button)))
        self.assertFalse(dlg.undo_button.isEnabled())
        dlg.reason.setText("直したので完成")
        dlg.finish_button.click()
        self.assertIn("あなたの判定: 完成", dlg.user_line.text())
        self.assertIn("AI の判定: 未完成", dlg.ai_line.text())   # AI の元の判定は残る
        self.assertEqual(self.w.library.get(self.ai_held["id"])["verdict_reason"], "直したので完成")
        self.assertFalse(dlg.finish_button.isEnabled())
        dlg.undo_button.click()
        self.assertIsNone(self.w.library.get(self.ai_held["id"])["verdict"])
        self.assertIn("まだ付けていません", dlg.user_line.text())
        dlg.close()
