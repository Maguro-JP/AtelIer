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


if __name__ == "__main__":
    unittest.main()
