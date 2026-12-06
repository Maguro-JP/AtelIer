"""Select モードで採用した案は、仕上げた 1 枚を検品し、見つけた崩れを先に知らせる（窓から通す。偽の模型と偽の検品）。
案は描くだけで検品しない（選ばれない案まで検品すると、案の数だけ待つ）。検品と直しは採用のあと（利用者の依頼 F55）。
仕上げは絵全体に描き重ねて新しい絵を作るので、検品しないまま渡すと、描き重ねで出た崩れが知らされない"""
import unittest
from pathlib import Path

from tests.test_proposals import ADOPT, Flow


class AdoptedProposalInspectionTest(Flow):
    """採用して仕上げた絵を、AI モードの 1 枚と同じ検品（頼んだ物・体の数と目・手と指）に 1 回ずつ通す"""

    def setUp(self):
        super().setUp()
        from atelier.qc import hand_check, request_check, sanity
        self.seen = []   # (検品の種類, 検品した絵の大きさ, 左上の隅の色)。隅の色で、描き重ねを通った絵かを見分ける
        self.readable = True
        saved = (request_check.check, sanity.check, hand_check.check)

        def look(kind, img):
            from PIL import Image
            im = Image.open(img).convert("RGB") if isinstance(img, (str, Path)) else img.convert("RGB")
            self.seen.append((kind, im.size, im.getpixel((2, 2))))

        def req(img, prompt, *a, **k):
            look("頼んだ物", img)
            return {"readable": self.readable, "missing": [], "extra": [], "read": {}, "reason": "読めませんでした"}

        self.body_bad = ["余分な腕 1 本"]   # 体の数と目の検品が返す崩れ
        self.hand_result = None              # 手と指の検品が返す結果（None なら、崩れ 1 件の結果）
        self.hold_hand = None                # 門（Event）を入れると、手と指の検品は門が開くまで終わらない（検品の途中を作る）

        def san(img, prompt, *a, **k):
            look("体の数と目", img)
            return {"readable": self.readable, "bad": list(self.body_bad) if self.readable else [], "avoid": [],
                    "reason": "" if self.readable else "読めませんでした"}

        def hand(img, *a, **k):
            look("手と指", img)
            while self.hold_hand is not None and not self.hold_hand.wait(0.01):
                pass   # 止めるときは、窓がこの糸に Stopped を投げ込む
            if self.hand_result is not None:
                return dict(self.hand_result)
            if not self.readable:
                return {"readable": False, "bad": [], "hands": [], "feet": [], "reason": "手を読めませんでした"}
            return {"readable": True, "bad": ["手 1: 指 6 本"], "hands": [{"seen": 1}], "feet": []}
        request_check.check, sanity.check, hand_check.check = req, san, hand

        def restore():
            request_check.check, sanity.check, hand_check.check = saved
        self.addCleanup(restore)
        self.notes = []
        notify = self.w.notify
        self.w.notify = lambda title, level="info", *a, **k: (self.notes.append((title, level)), notify(title, level, *a, **k))[1]

    def test_finished_picture_is_inspected_and_flaws_come_first(self):
        """案の回は検品しない。採用した B 案を仕上げた絵（頼まれた大きさ・描き重ねの印あり）を 3 つの検品に 1 回ずつ通し、
        見つけた崩れを「採用しました」より先に会話に書く。崩れのある絵を「済んだ」の知らせで渡さない"""
        self.w.proposal_spin.setValue(2)
        self.draw()
        self.assertEqual(self.seen, [])                                   # 案は描くだけ
        said0 = len(self.said)
        self.pick(ADOPT, 1)
        self.assertEqual(len(self.painter.refines), 1)                    # 仕上げは今までどおり 1 回
        self.assertEqual(sorted(k for k, _s, _c in self.seen), sorted(["手と指", "体の数と目", "頼んだ物"]))   # 3 つに 1 回ずつ
        for kind, size, corner in self.seen:
            self.assertEqual(size, self.full, kind)                       # 小さい案ではなく、仕上げた絵を検品した
            self.assertEqual(corner, (1, 2, 3), kind)
        said = self.said[said0:]
        done = next(i for i, t in enumerate(said) if "満足ならこれで完成です" in t)
        arm = next(i for i, t in enumerate(said) if "余分な腕 1 本" in t)
        finger = next(i for i, t in enumerate(said) if "指 6 本" in t)
        self.assertLess(arm, done, said)                                  # 崩れを先に書く
        self.assertLess(finger, done, said)
        self.assertEqual(self.color(), (60, 40, 40))                      # 採用した B 案は今までどおり置かれる
        placed = [lv for t, lv in self.notes if "B 案を置きました" in t]
        self.assertTrue(placed, self.notes)
        self.assertNotEqual(placed[-1], "ok", self.notes)

    def test_uninspectable_picture_is_told_as_not_checked(self):
        """検品できなかった絵は、崩れが無いことにしない。検品できなかったと先に書く"""
        self.readable = False
        self.w.proposal_spin.setValue(2)
        self.draw()
        said0 = len(self.said)
        self.pick(ADOPT, 0)
        said = self.said[said0:]
        done = next(i for i, t in enumerate(said) if "満足ならこれで完成です" in t)
        unread = [i for i, t in enumerate(said) if "検品できなかった" in t]
        self.assertTrue(unread, said)
        self.assertLess(unread[0], done, said)
        self.assertEqual(self.color(), (20, 40, 40))

    def test_hand_check_not_run_is_told_as_not_checked(self):
        """手と指の検品が部品の無さで走らなかった絵は、頼んだ物と体の数と目を読めて崩れが 0 件でも、検品できなかったと
        先に書き、「キャンバスに出しました」の知らせ（ok）で渡さない（検品できなかった絵は崩れとして扱う）"""
        self.body_bad = []
        self.hand_result = {"readable": False, "bad": [], "hands": [], "feet": [], "reason": "検品の部品がありません（probe）"}
        self.w.proposal_spin.setValue(2)
        self.draw()
        said0 = len(self.said)
        self.pick(ADOPT, 1)
        self.assertEqual(sorted(k for k, _s, _c in self.seen), sorted(["手と指", "体の数と目", "頼んだ物"]))
        said = self.said[said0:]
        done = next(i for i, t in enumerate(said) if "満足ならこれで完成です" in t)
        unread = [i for i, t in enumerate(said) if "検品できなかった" in t]
        self.assertTrue(unread, said)
        self.assertLess(unread[0], done, said)
        placed = [lv for t, lv in self.notes if "B 案を置きました" in t]
        self.assertEqual(placed, ["warn"], self.notes)
        self.assertEqual(self.color(), (60, 40, 40))                      # 採用した B 案は置かれる

    def test_stopping_the_inspection_says_inspection_was_stopped(self):
        """頼まれた大きさの案（ラフから描いた案）は仕上げずに検品だけを回す。検品の途中で止めたら、仕上げではなく
        検品を止めたと書く（仕上げはしていない）。止めた回の絵はキャンバスに置かない"""
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        import threading
        self.hold_hand = threading.Event()
        self.addCleanup(self.hold_hand.set)
        self.w.proposal_spin.setValue(2)
        self.w.mode.setCurrentIndex(1)   # ラフから描く案は、頼まれた大きさのまま描く
        self.w.entry.setPlainText("1girl, red scarf") if hasattr(self.w.entry, "setPlainText") else self.w.entry.setText("1girl, red scarf")
        QTest.mouseClick(self.w.button, Qt.LeftButton)
        self.settle()
        before = self.color()
        b = self.box()
        self.assertIsNotNone(b, "選ぶ窓が出ていない")
        said0 = len(self.said)
        b.list.setCurrentRow(0)
        QTest.mouseClick(b.adopt, Qt.LeftButton)
        self.until(lambda: any(k == "手と指" for k, _s, _c in self.seen))
        self.w.stop()
        self.settle()
        said = self.said[said0:]
        self.assertEqual(self.painter.refines, [])                       # 仕上げは回していない
        self.assertTrue(any("検品を止めました" in t for t in said), said)
        self.assertFalse(any("仕上げを止めました" in t for t in said), said)
        self.assertFalse(any("満足ならこれで完成です" in t for t in said), said)
        self.assertEqual(self.color(), before)                            # 止めた回の絵は置かない


if __name__ == "__main__":
    unittest.main()
