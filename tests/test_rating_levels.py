"""作品の評価の段階（好き・いまいち・嫌い・不快）と、好みとは別の軸の印（壊れてる）の試験。

前の版の索引（好き 1・いまいち -1）はそのまま読めること、好きと壊れてるを一緒に付けられること、
右クリックのメニューから付けて外せることを見る。
"""
import json
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image  # noqa: E402

from atelier.files.library import (BROKEN, DISLIKE, HATE, LIKE, NONE, UNPLEASANT,  # noqa: E402
                                   Library)


def _row(path, rating=NONE, prompt="", **extra):
    row = {"id": Path(path).stem, "kind": "work", "path": str(path), "added": "2026-12-12 10:00",
           "text": "", "prompt": prompt, "style": "", "model": "", "seed": None,
           "rating": rating, "tags": [], "note": "", "seen": True}
    row.update(extra)
    return row


class RatingLevelsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.root = Path(self.tmp.name) / "lib"
        self.root.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, rows):
        (self.root / "index.json").write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")

    def test_new_levels_save_and_load(self):
        self.write([_row(self.root / f"{n}.png") for n in "abcd"])
        lib = Library(self.root)
        for key, value in zip("abcd", (LIKE, DISLIKE, HATE, UNPLEASANT)):
            lib.rate(key, value)
        again = Library(self.root)
        self.assertEqual([again.get(k)["rating"] for k in "abcd"], [LIKE, DISLIKE, HATE, UNPLEASANT])

    def test_old_index_reads_unchanged(self):
        """前の版の行（flags の欄が無い、値は 1・0・-1）は、そのままの評価で読め、書き戻しても値が変わらない"""
        self.write([_row(self.root / "a.png", LIKE), _row(self.root / "b.png", DISLIKE), _row(self.root / "c.png", NONE)])
        lib = Library(self.root)
        self.assertEqual([lib.get(k)["rating"] for k in "abc"], [LIKE, DISLIKE, NONE])
        self.assertEqual([lib.get(k)["flags"] for k in "abc"], [[], [], []])
        lib.save()
        saved = json.loads((self.root / "index.json").read_text(encoding="utf-8"))
        self.assertEqual([r["rating"] for r in saved], [1, -1, 0])

    def test_unknown_flags_are_kept(self):
        """後の版で足した印を、この版で開いて保存しても消さない（戻せない変換をしない）"""
        self.write([_row(self.root / "a.png", LIKE, flags=[BROKEN, "later-flag"])])
        Library(self.root).save()
        self.assertEqual(Library(self.root).get("a")["flags"], [BROKEN, "later-flag"])

    def test_like_and_broken_together(self):
        self.write([_row(self.root / "a.png")])
        lib = Library(self.root)
        lib.rate("a", LIKE)
        lib.set_flag("a", BROKEN, True)
        again = Library(self.root)
        self.assertEqual(again.get("a")["rating"], LIKE)
        self.assertEqual(again.get("a")["flags"], [BROKEN])
        self.assertEqual([i["id"] for i in again.flagged(BROKEN)], ["a"])
        again.rate("a", DISLIKE)   # 評価を変えても印は残る
        self.assertEqual(Library(self.root).get("a")["flags"], [BROKEN])
        again.set_flag("a", BROKEN, False)   # 印を外しても評価は残る
        self.assertEqual((Library(self.root).get("a")["rating"], Library(self.root).get("a")["flags"]), (DISLIKE, []))

    def test_profile_counts_like_of_broken_and_avoids_hate_harder(self):
        rows = [_row(self.root / "l1.png", LIKE, "cat ears", flags=[BROKEN]),
                _row(self.root / "l2.png", LIKE, "cat ears"),
                _row(self.root / "h.png", HATE, "rain"),       # 嫌い 1 枚で避ける（いまいちなら 2 枚要る）
                _row(self.root / "d.png", DISLIKE, "fog"),     # いまいち 1 枚では避けない
                _row(self.root / "u.png", UNPLEASANT, "smoke")]
        self.write(rows)
        p = Library(self.root).profile()
        self.assertIn("cat ears", p["tags"])     # 壊れている好きな絵の言葉も数える
        self.assertIn("rain", p["avoid"])
        self.assertIn("smoke", p["avoid"])
        self.assertNotIn("fog", p["avoid"])
        self.assertEqual((p["rated"], p["liked"], p["broken"]), (5, 2, 1))

    def test_profile_same_as_before_for_old_data(self):
        """いまいちだけの言葉は、前の版と同じく好きに 1 度でも出たら避けない"""
        rows = [_row(self.root / "a.png", LIKE, "hat"),
                _row(self.root / "b.png", DISLIKE, "hat"), _row(self.root / "c.png", DISLIKE, "hat")]
        self.write(rows)
        self.assertNotIn("hat", Library(self.root).profile()["avoid"])


class RatingMenuTest(unittest.TestCase):
    """右クリックのメニューから、評価と壊れてるの印を付けて外せる"""

    def setUp(self):
        from tests import model_parts
        from tests.test_uifix import app
        model_parts.assume_installed()
        self.qapp = app()
        self.tmp = TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.home = mock.patch("atelier.files.paths.HOME", self.d / "home")
        self.home.start()
        out = self.d / "out"
        out.mkdir()
        self.pic = out / "a.png"
        Image.new("RGB", (64, 64), (200, 120, 80)).save(self.pic)
        from atelier.ai.engine import Studio
        from atelier.app.main_window import Window
        from tests.test_draw import FakePainter, FakeWords
        self.w = Window(Studio(FakeWords(), FakePainter(), out))
        self.w.library = Library(self.d / "lib")

    def tearDown(self):
        self.w.hide()
        self.w.deleteLater()
        self.home.stop()
        self.tmp.cleanup()

    def menu(self):
        view = self.w.library_panel.works
        return self.w.library_panel._menu(view, view.visualItemRect(view.item(0)).center(), run=False)

    def stamps(self, menu=None):
        """メニューのスタンプの列の、意味 → ボタン"""
        from atelier.panels.library_panel import StampRow
        rows = [a.defaultWidget() for a in (menu or self.menu()).actions()
                if hasattr(a, "defaultWidget") and isinstance(a.defaultWidget(), StampRow)]
        self.assertEqual(len(rows), 1)
        return {b.accessibleName(): b for b in rows[0].buttons}

    def test_stamps_in_one_row(self):
        """評価 4 つと壊れてるは、縦に並べず横 1 列のボタンにし、名前はボタンの中でなくツールチップに出す"""
        self.w.library.add_work(str(self.pic), {"prompt": "x"})
        self.w.library_panel.refresh()
        m = self.menu()
        texts = [a.text() for a in m.actions() if not a.isSeparator()]
        for word in ("好き", "いまいち", "嫌い", "不快", "壊れてる", "評価を外す"):
            self.assertFalse(any(word in t for t in texts), texts)   # 文字の行としては出さない
        buttons = self.stamps(m)
        self.assertEqual(list(buttons), ["好き", "いまいち", "嫌い", "不快", "壊れてる"])
        m.popup(m.pos())
        self.qapp.processEvents()
        ys = {b.mapTo(m, b.rect().topLeft()).y() for b in buttons.values()}
        self.assertEqual(len(ys), 1)   # 全部が同じ高さに並ぶ
        for word, b in buttons.items():
            self.assertEqual(len(b.text()), len(b.text().strip()))
            self.assertNotIn(word, b.text())
            self.assertIn(word, b.toolTip())
        m.close()

    def test_menu_sets_and_clears(self):
        w = self.w
        item = w.library.add_work(str(self.pic), {"prompt": "x"})
        w.library_panel.refresh()
        entry = w.library.get(item["id"])
        for word, value in (("好き", LIKE), ("いまいち", DISLIKE), ("嫌い", HATE), ("不快", UNPLEASANT)):
            self.stamps()[word].click()   # どのスタンプも押せば付く
            self.assertEqual(entry["rating"], value)
            self.assertTrue(self.stamps()[word].isChecked())
        self.stamps()["好き"].click()
        self.stamps()["壊れてる"].click()
        self.assertEqual((entry["rating"], entry["flags"]), (LIKE, [BROKEN]))
        got = self.stamps()
        self.assertTrue(got["好き"].isChecked() and got["壊れてる"].isChecked())
        got["不快"].click()   # 好みは 1 つだけ。不快に替わり、印は残る
        self.assertEqual((entry["rating"], entry["flags"]), (UNPLEASANT, [BROKEN]))
        self.stamps()["壊れてる"].click()   # 印を外す
        self.stamps()["不快"].click()       # 選んでいる評価をもう一度押すと外れる
        self.assertEqual((entry["rating"], entry["flags"]), (NONE, []))

    def test_stamps_by_keyboard(self):
        """上下のキーで列に来て、左右で選び、Enter で付ける"""
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        item = self.w.library.add_work(str(self.pic), {"prompt": "x"})
        self.w.library_panel.refresh()
        m = self.menu()
        buttons = list(self.stamps(m).values())
        m.popup(m.pos())
        self.qapp.processEvents()
        QTest.keyClick(m, Qt.Key_Down)
        self.qapp.processEvents()
        self.assertTrue(buttons[0].hasFocus())
        QTest.keyClick(buttons[0], Qt.Key_Right)
        self.assertTrue(buttons[1].hasFocus())
        QTest.keyClick(buttons[1], Qt.Key_Return)
        self.assertEqual(self.w.library.get(item["id"])["rating"], DISLIKE)

    def test_stamps_on_picture_not_in_name(self):
        """評価と印は絵の隅のスタンプで出し、名前の横に文字で並べない。意味はツールチップで出す"""
        from PySide6.QtCore import QEvent
        from PySide6.QtGui import QHelpEvent
        from PySide6.QtWidgets import QStyleOptionViewItem
        from atelier.panels.library_panel import STAMPS_ROLE
        w = self.w
        item = w.library.add_work(str(self.pic), {"prompt": "x"})
        w.library.rate(item["id"], LIKE)
        w.library.set_flag(item["id"], BROKEN, True)
        w.library_panel.refresh()
        view = w.library_panel.works
        row = view.item(0)
        self.assertEqual(row.data(STAMPS_ROLE), [("❤️", "好き"), ("💥", "壊れてる")])
        self.assertEqual(row.text(), "")                    # 名前の横に文字を足さない
        self.assertIn("❤️ 好き", row.toolTip())
        self.assertIn("💥 壊れてる", row.toolTip())
        # スタンプに合わせたときは、そのスタンプの意味だけを出す
        delegate = view.itemDelegate()
        opt = QStyleOptionViewItem()
        opt.rect = view.visualItemRect(row)
        rects = delegate._rects(opt, 2)
        shown = []
        with mock.patch("atelier.panels.library_panel.QToolTip.showText", lambda pos, text, *a: shown.append(text)):
            for r in rects:
                ev = QHelpEvent(QEvent.ToolTip, r.center(), view.viewport().mapToGlobal(r.center()))
                self.assertTrue(delegate.helpEvent(ev, view, opt, view.indexFromItem(row)))
        self.assertEqual(shown, ["❤️ 好き", "💥 壊れてる"])
        # 隅に描いたスタンプが、絵の上に実際に出る（白い丸の画素がある）
        img = view.viewport().grab().toImage()
        c = img.pixelColor(rects[0].center().x() - 6, rects[0].center().y())
        self.assertGreater(min(c.red(), c.green(), c.blue()), 200)

    def test_stamp_bar_only_when_selected(self):
        w = self.w
        item = w.library.add_work(str(self.pic), {"prompt": "x"})
        panel = w.library_panel
        panel.refresh()
        panel.tabs.setCurrentWidget(panel.works)
        panel.works.clearSelection()
        self.assertTrue(panel.stamp_bar.isHidden())        # 選んでいない時は場所を取らない
        panel.works.item(0).setSelected(True)
        self.assertFalse(panel.stamp_bar.isHidden())
        like, broken = panel.stamp_buttons[("rating", LIKE)], panel.stamp_buttons[("flag", BROKEN)]
        self.assertEqual(like.toolTip(), "❤️ 好き")
        like.click()
        broken.click()
        entry = w.library.get(item["id"])
        self.assertEqual((entry["rating"], entry["flags"]), (LIKE, [BROKEN]))
        self.assertTrue(like.isChecked() and broken.isChecked())
        like.click()                                       # もう一度押すと外れる
        broken.click()
        self.assertEqual((entry["rating"], entry["flags"]), (NONE, []))
        self.assertLessEqual(panel.stamp_bar.sizeHint().height(), 40)
        panel.works.clearSelection()
        self.assertTrue(panel.stamp_bar.isHidden())

    def test_chat_words(self):
        from atelier.agent.chat_ops import by_rules
        self.assertEqual([by_rules(t).arg for t in ("この絵嫌い", "不快", "壊れてる")], ["hate", "unpleasant", "broken"])


if __name__ == "__main__":
    unittest.main()
