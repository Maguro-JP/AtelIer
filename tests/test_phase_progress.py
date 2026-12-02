"""Pro モードの進み（工程 i/N）が、実際の工程と合っているか。

工程の中の描画の i/n が届いたあと、文だけの知らせ（検品しています など）が届くと、外へ出す割合（進みのポップアップの帯と
窓の題名）がその工程の頭の値へ戻り、同じ工程の中で 2% → 0% → 2% と行ったり来たりして、止まったか戻ったように見えた。
工程の確かめの窓も、進みの欄の「工程 i/N」とは別の数え方（工程の種類の番号）で出ていて、番号が食い違った"""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from PySide6.QtWidgets import QApplication  # noqa: E402


class PercentTest(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        from atelier.panels.activity_panel import ActivityPanel
        self.p = ActivityPanel()
        self.p.begin("赤いマフラーの女の子", "Pro モード")
        self.sent = []
        self.p.changed.connect(lambda _t, pct: self.sent.append(pct))

    def test_percent_does_not_go_back_within_one_phase(self):
        p = self.p
        p.status("工程 2/4「サムネイル／描く」（直し 0 回）: 描く")
        p.status("描いています（1/2）", 1, 2)
        p.status("描いています（2/2）", 2, 2)
        p.status("「サムネイル」の検品: 崩れは見つかりませんでした")
        within = [x for x in self.sent if x >= 0]
        self.assertEqual(within, sorted(within), f"同じ工程の中で割合が戻った: {within}")
        p.status("工程 3/4「アタリ／描く」（直し 0 回）: 描く")
        self.assertEqual(self.sent[-1], 50)

    def test_next_sheet_does_not_show_last_phase_of_previous_sheet(self):
        """何枚も描くとき、2 枚目を始めたら、1 枚目の最後の工程（仕上げ・99%）を出したままにしない"""
        p = self.p
        p.status("1/2 枚目を描きます")
        p.status("工程 3/3「仕上げ／描く」（直し 0 回）: 描く")
        p.status("2/2 枚目を描きます")
        self.assertIsNone(p.phase)
        self.assertNotIn("仕上げ", p.state.text())
        self.assertEqual(p.stage, 0)


class ConfirmNumberTest(unittest.TestCase):
    def test_confirm_window_uses_same_number_as_panel(self):
        """工程の確かめの窓の番号は、進みの欄の「工程 i/N」と同じにする"""
        from tempfile import TemporaryDirectory
        from PySide6.QtWidgets import QMessageBox
        from atelier.ai.engine import Studio
        from test_draw import FakePainter, FakeWords, sweep_windows
        from atelier.app.main_window import Window
        QApplication.instance() or QApplication([])
        d = TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.addCleanup(sweep_windows)
        w = Window(Studio(FakeWords(), FakePainter(), Path(d.name)))
        w.closing_checked = True
        w.activity.begin("赤いマフラーの女の子", "Pro モード")
        w.activity.status("工程 4/45「サムネイル／確かめる 画面の重さ」（直し 0 回）: 見る物: 画面の重さ")
        shown = []
        with mock.patch.object(QMessageBox, "exec", lambda box: shown.append(box.text()) or 0):
            w.ask_phase(1, "サムネイル", None, {"found": []})
        self.assertTrue(shown)
        self.assertIn("工程 4/45「サムネイル」", shown[0])


if __name__ == "__main__":
    unittest.main()
