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

    def test_bar_does_not_go_back_when_drawing_runs_twice_in_one_phase(self):
        """1 つの工程の中で描画を 2 回回すとき（アタリの paint のあとの refine など）、2 回目の 1/n で欄の帯を工程の頭の値へ
        戻さない。前は外へ出す割合だけを押さえ、欄の帯には押さえる前の値を入れたので、帯だけが戻り、ポップアップと題名の値と食い違った"""
        p = self.p
        bars = []
        p.status("工程 3/10「アタリ／描く」（直し 0 回）: 描く")
        for k in range(1, 5):
            p.status(f"描いています（{k}/4）", k, 4)
            bars.append(p.bar.value())
        for k in range(1, 3):
            p.status(f"描いています（{k}/2）", k, 2)
            bars.append(p.bar.value())
            self.assertEqual(p.bar.value(), self.sent[-1], "欄の帯と外へ出す割合が食い違った")
        self.assertEqual(bars, sorted(bars), f"同じ工程の中で欄の帯が戻った: {bars}")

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

    def test_stopped_layer_uses_same_number_as_head(self):
        """止めた所までの絵のレイヤー名も、見出し・進みの欄と同じ「工程 i/N「名前」」で出す。
        前は見出しだけを直し、レイヤー名は累計の数で「工程 7「線画」」と出て、見出しの「工程 5/45」と食い違った"""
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
        w._put_stopped_phases()
        stopped = [l.name for l in w.canvas.layers if l.name.startswith("止めた所までの絵")]
        self.assertEqual(stopped, ["止めた所までの絵（工程 5/45「線画／描く」）"])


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

    def test_fix_progress_does_not_go_back_across_regions_and_seams(self):
        """2 か所を囲んで直すと、欄の帯と外へ出す割合は囲みと継ぎ目をまたいでも戻らず、全体の進みで満ちる。
        前は描画の i/n だけを読み、1 か所目で 100% まで満ちたあと、2 か所目と継ぎ目の描き直しで頭へ戻っていた"""
        from tempfile import TemporaryDirectory
        from PIL import Image
        from atelier.ai.engine import Studio
        from test_draw import FakePainter, FakeWords, sweep_windows
        from atelier.app.main_window import Window

        class StepPainter(FakePainter):
            """本物と同じく、強さに合わせた歩数で on_step を呼ぶ（atelier/ai/engine.py の _redraw）"""
            def redraw(self, prompt, seed, image, mask, on_step=None, strength=0.75, **kw):
                total = int(32 * strength)
                for i in range(1, total + 1):
                    if on_step:
                        on_step(i, total)
                return super().redraw(prompt, seed, image, mask, **kw)

        QApplication.instance() or QApplication([])
        d = TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.addCleanup(sweep_windows)
        studio = Studio(FakeWords(), StepPainter(), Path(d.name))
        w = Window(studio)
        w.closing_checked = True
        w.activity.begin("赤いマフラー", "直す")
        emitted, bars, after_first = [], [], []
        w.activity.changed.connect(lambda _text, pct: emitted.append(pct))

        def on_status(msg):
            w.on_status(msg)
            bar = w.activity.bar
            if bar.maximum() > 0:
                bars.append((msg, bar.value() / bar.maximum()))
            if msg.startswith("描いています（24/24・1/2 か所目）"):
                after_first.append(emitted[-1])

        image = Image.new("RGB", (64, 96), "white")
        regions = []
        for box in ((4, 4, 30, 30), (34, 50, 60, 90)):
            mask = Image.new("L", image.size, 0)
            mask.paste(255, box)
            regions.append((mask, "赤いマフラー"))
        # 継ぎ目が残ったことにして、囲みごとに継ぎ目の描き直し（「…か所目の継ぎ目」）も通す
        with mock.patch("atelier.ai.engine.seams", side_effect=lambda before, after, mask: mask.convert("L")):
            studio.fix(image, regions, 1, on_status=on_status, strength=0.75, check=False)
        shown = [p for p in emitted if p >= 0]
        backs = [(a, b) for a, b in zip(shown, shown[1:]) if b < a]
        self.assertEqual(backs, [], f"外へ出す割合が戻りました: {shown}")
        bar_backs = [(m1, a, m2, b) for (m1, a), (m2, b) in zip(bars, bars[1:]) if b < a]
        self.assertEqual(bar_backs, [], "欄の帯が戻りました")
        self.assertEqual(after_first, [50], "1 か所目の描画が終わった所は、2 か所のうちの半分")
        self.assertEqual(shown[-1], 100)


if __name__ == "__main__":
    unittest.main()
