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
        p.status("工程 2/4「ラフ画／描く」（直し 0 回）: 描く")
        p.status("描いています（1/2）", 1, 2)
        p.status("描いています（2/2）", 2, 2)
        p.status("「ラフ画」の検品: 崩れは見つかりませんでした")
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
        w.activity.status("工程 4/45「ラフ画／確かめる 画面の重さ」（直し 0 回）: 見る物: 画面の重さ")
        shown = []
        with mock.patch.object(QMessageBox, "exec", lambda box: shown.append(box.text()) or 0):
            w.ask_phase(1, "ラフ画", None, {"found": []})
        self.assertTrue(shown)
        self.assertIn("工程 4/45「ラフ画」", shown[0])


class StoppedNumberTest(unittest.TestCase):
    def test_stop_message_uses_same_number_as_panel(self):
        """Pro モードを止めたときの見出しも、進みの欄と同じ「工程 i/N「名前」」で出す。
        前は累計の工程の数（描いた絵の数）で「工程 7 で止めました」と出し、欄の「工程 5/45」と食い違った"""
        import json
        from tempfile import TemporaryDirectory
        from PIL import Image
        from atelier.ai.engine import Studio
        from test_draw import FakePainter, FakeWords, sweep_windows
        from atelier.app.main_window import Window
        QApplication.instance() or QApplication([])
        d = TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.addCleanup(sweep_windows)
        s = Studio(FakeWords(), FakePainter(), Path(d.name))
        w = Window(s)
        w.closing_checked = True
        keep = Path(d.name) / ".stages" / "x-phases"
        keep.mkdir(parents=True)
        img = keep / "007-04-線画.png"
        Image.new("RGB", (32, 32), "white").save(img)
        (keep / "progress.json").write_text(json.dumps(
            {"state": "drawing", "phase": "線画", "step": "線画／描く", "no": 5, "total": 7, "need": 45, "left": [],
             "images": [str(img)], "names": ["線画"], "image": str(img)}, ensure_ascii=False), encoding="utf-8")
        s.last_phase_keep = keep
        w.job_kind, w.job_studio = "draw", s
        head, _detail = w._put_stopped_phases()
        self.assertIn("工程 5/45「線画／描く」", head)

    def test_stop_before_any_picture_does_not_claim_hidden_layers(self):
        """1 枚目の絵が描ける前（ラフ画を描いている間）に止めた回は、隠したレイヤーを置かないので、
        知らせに「止めた所までの絵は隠したレイヤーにあります」と出さない。前は置いていないのにそう出ていた"""
        import json
        from tempfile import TemporaryDirectory
        from atelier.ai.engine import Studio
        from test_draw import FakePainter, FakeWords, sweep_windows
        from atelier.app.main_window import Window
        QApplication.instance() or QApplication([])
        d = TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.addCleanup(sweep_windows)
        s = Studio(FakeWords(), FakePainter(), Path(d.name))
        w = Window(s)
        w.closing_checked = True
        keep = Path(d.name) / ".stages" / "x-phases"
        keep.mkdir(parents=True)
        (keep / "progress.json").write_text(json.dumps(
            {"state": "drawing", "phase": "ラフ画", "step": "ラフ画／描く", "no": 1, "total": 0, "need": 51, "left": [],
             "images": [], "names": [], "image": None}, ensure_ascii=False), encoding="utf-8")
        s.last_phase_keep = keep
        w.job_kind, w.job_studio = "draw", s
        names = [l.name for l in w.canvas.layers]
        head, detail = w._put_stopped_phases()
        self.assertIn("工程 1/51「ラフ画／描く」", head)
        self.assertEqual([l.name for l in w.canvas.layers], names)   # 置く絵が無いので、レイヤーは増えない
        self.assertNotIn("隠したレイヤー", detail)
        self.assertIn("キャンバスは元のままです", detail)


class FixStepTest(unittest.TestCase):
    def test_fix_step_is_counted(self):
        """赤ペンの直しの描画の知らせ（描いています（i/n・k/m か所目））でも、進みの帯と見出しに i/n を出す。
        前は「（i/n）」の形しか読まず、直しの間は帯が往復したまま、何歩目かが出なかった"""
        from tempfile import TemporaryDirectory
        from atelier.ai.engine import Studio
        from test_draw import FakePainter, FakeWords, sweep_windows
        from atelier.app.main_window import Window
        QApplication.instance() or QApplication([])
        d = TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.addCleanup(sweep_windows)
        w = Window(Studio(FakeWords(), FakePainter(), Path(d.name)))
        w.closing_checked = True
        w.activity.begin("赤いマフラー", "直す")
        w.on_status("描いています（3/24・1/1 か所目）")
        self.assertEqual((getattr(w.activity, "steps_done", None), getattr(w.activity, "steps_total", None)), (3, 24))
        self.assertIn("3/24", w.activity.state.text())


if __name__ == "__main__":
    unittest.main()
