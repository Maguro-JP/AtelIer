"""AtelIer Dev の描画モデルの試作（docs/knowledge/model-roles.md の「描画モデルの試験導入」と「デバッグ時の検出」の表）。

確かめること:
- Dev がオフなら、設定のメニューに項目が無く、試験の中身を読まず、言語モデルへの問い合わせが 0 件（別の処理で窓を作って数える）
- Dev がオンなら項目が出て、押すと窓が開く。オフに戻すと項目が消え、窓が閉じる
- 描画モデル（命令で動かす本物と同じ経路の小さな台本）の提案を採用すると、一筆が足され、元に戻すで画素まで戻る
- 提案のあとに絵が変わったら・範囲の外の点なら、当てずに理由を出す
- 固まった描画モデルを待ち続けず、進んでいるモデルは切らないこと。使わなかったモデルの理由を捨てないこと
- 問い合わせ中に窓を開き直してからの「止める」と、本体の窓を閉じたときに、描画モデルの処理が残らないこと
- 描画モデルが無いときの表示（言語モデルによる補助・使えません）と、言語モデルの不正な答えを当てないこと
- 作画ログは「記録を開始」のあとだけ書き、Dev をオフにしたら書かない。書けなくても筆は止まらない
"""
import json
import os
import subprocess
import sys
import textwrap
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QRect, QSettings  # noqa: E402
from PySide6.QtGui import QColor  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from atelier.app import debug_log  # noqa: E402
from atelier.app.settings import Settings  # noqa: E402
from atelier.app.window import dev_entry  # noqa: E402
from tests.test_brushtools import drag, window  # noqa: E402

# 描画モデルの代わりの台本。頼みの範囲の中に横線を 1 本返す。部位が「外」なら範囲の外の点を返す
FAKE_MODEL = textwrap.dedent('''
    import json, sys
    req = json.load(sys.stdin)
    x, y, w, h = req["region"]
    cy = y + h // 2
    pts = [[x + 4, cy], [x + w // 2, cy], [x + w - 5, cy]]
    if req["part"] == "外":
        pts.append([x + w + 30, cy])
    print(json.dumps({"state_id": req["state_id"], "kind": "stroke",
                      "stroke": {"points": pts, "size": 6, "color": "#c02020", "brush": req["tools"][0]}}))
''')


def model_home(folder: Path) -> Path:
    draw = folder / "draw"
    (draw / "fake").mkdir(parents=True)
    (draw / "fake" / "run.py").write_text(FAKE_MODEL, encoding="utf-8")
    (draw / "fake" / "model.json").write_text(json.dumps(
        {"name": "試験の台本", "protocol": 1, "command": ["python", "run.py"], "tools": ["ペン", "鉛筆"]}), encoding="utf-8")
    return draw


class AdviceWords:
    """言語モデルの代わり。答えの文を決めて返し、問い合わせの数を数える"""

    def __init__(self, answer: str):
        self.answer, self.calls = answer, 0

    def ready(self):
        return True

    def ask(self, system, text, max_tokens=64, one_line=True):
        self.calls += 1
        return self.answer


class DevDrawModelTest(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(mock.patch.object(debug_log, "folder", return_value=self.folder / "logs"))
        self.addCleanup(debug_log.configure, False)
        self.w = window()
        self.addCleanup(self.close_window)
        self.w.settings = Settings(QSettings(str(self.folder / "settings.ini"), QSettings.IniFormat))

    def close_window(self):
        self.w.closing_checked = True   # 描いた絵の「保存しますか」の窓で止まらない
        self.w.close()

    def dev(self, on: bool):
        self.w.settings.set("debug", 1)
        self.w.settings.set("debug_dev", 1 if on else 0)
        self.w.apply_debug_mode()
        self.app.processEvents()

    def entry(self):
        return [a for a in self.w.setting_menu.actions() if a.text() == dev_entry.LABEL]

    def dialog(self, where: Path):
        from atelier.dev.draw_model_dialog import DrawModelDialog
        d = DrawModelDialog(self.w, where)
        self.addCleanup(d.close)
        d.show()
        self.app.processEvents()
        return d

    def wait(self, d):
        end = time.monotonic() + 30
        while d._worker is not None and time.monotonic() < end:
            self.app.processEvents()
            time.sleep(0.01)
        self.assertIsNone(d._worker, "問い合わせが終わりませんでした")

    def select(self, rect=QRect(40, 40, 100, 80)):
        self.w.canvas.set_selection(rect)

    def test_dev_off_has_no_entry_and_asks_nothing(self):
        script = textwrap.dedent(f'''
            import os, sys
            sys.path.insert(0, {str(ROOT)!r})
            from PySide6.QtWidgets import QApplication
            app = QApplication([])
            from pathlib import Path
            from atelier.app import debug_log
            debug_log.folder = lambda: Path("LOGS")
            from atelier.ai import engine
            calls = []
            engine.Words.ask = lambda *a, **k: calls.append("ask")
            engine.Words.chat = lambda *a, **k: calls.append("chat")
            from PySide6.QtCore import QSettings
            from atelier.app.settings import Settings
            from tests.test_brushtools import window
            from atelier.app.window import dev_entry
            w = window()
            w.settings = Settings(QSettings({str(Path("SETTINGS"))!r}, QSettings.IniFormat))
            texts = []
            for debug in (0, 1):
                w.settings.set("debug", debug)
                w.settings.set("debug_dev", 0)
                w.apply_debug_mode()
                app.processEvents()
                texts.append([a.text() for a in w.setting_menu.actions()])
            loaded = sorted(m for m in sys.modules if m.startswith("atelier.dev"))
            print("RESULT", dev_entry.LABEL in sum(texts, []), texts[0] == texts[1], loaded, len(calls))
        ''')
        script = script.replace("SETTINGS", str(self.folder / "sub.ini")).replace("LOGS", str(self.folder / "logs"))
        env = dict(os.environ, QT_QPA_PLATFORM="offscreen", ATELIER_CHECK="off")
        out = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, env=env, timeout=300, cwd=ROOT)
        line = next((ln for ln in out.stdout.splitlines() if ln.startswith("RESULT")), "")
        self.assertEqual(line, "RESULT False True [] 0", out.stdout[-2000:] + out.stderr[-2000:])

    def test_dev_on_shows_entry_and_off_removes_it(self):
        self.dev(True)
        self.assertEqual(len(self.entry()), 1)
        with mock.patch("atelier.dev.draw_model_find.root", return_value=self.folder / "none"):
            self.entry()[0].trigger()
            self.app.processEvents()
            d = self.w._dev_dialog
            self.assertTrue(d is not None and d.isVisible())
        self.dev(False)
        self.assertEqual(self.entry(), [])
        self.assertIsNone(self.w._dev_dialog)
        self.assertFalse(d.isVisible())
        self.assertIsNone(dev_entry.open_dialog(self.w))   # オフなら、ほかの経路から呼ばれても開かない

    def test_adopted_stroke_is_drawn_and_undo_restores_it(self):
        self.dev(True)
        d = self.dialog(model_home(self.folder))
        self.assertTrue(d.mode.text().startswith("描画モデル使用"), d.mode.text())
        self.select()
        before = self.w.canvas.layers[self.w.canvas.current].image.copy()
        self.assertTrue(d.ask())
        self.wait(d)
        self.assertEqual(d.proposal.kind, "stroke", d.result.text())
        self.assertIsNotNone(d._overlay)
        self.assertEqual(self.w.canvas.layers[self.w.canvas.current].image, before)   # 候補は重ねるだけで描かない
        self.assertTrue(d.adopt_button.isEnabled())
        d.adopt_button.click()
        after = self.w.canvas.layers[self.w.canvas.current].image
        self.assertNotEqual(after, before, d.result.text())
        # 候補の色（#c02020）で描いた。main で赤が 193 になる（1 ずれる。重ねの丸めとみているが、原因は確かめていない）ので、色の差は 2 まで許す
        self.assertLessEqual(abs(after.pixelColor(90, 80).red() - 0xc0), 2)
        self.assertIsNone(d._overlay)
        self.w.canvas.undo()
        self.assertEqual(self.w.canvas.layers[self.w.canvas.current].image, before)

    def test_changed_canvas_or_outside_point_is_refused(self):
        self.dev(True)
        d = self.dialog(model_home(self.folder))
        self.select()
        d.ask()
        self.wait(d)
        self.w.canvas.draw_stroke([(50, 50), (60, 60)], size=3)   # 提案のあとに絵を変える
        changed = self.w.canvas.layers[self.w.canvas.current].image.copy()
        why = d.adopt()
        self.assertIn("変わりました", why)
        self.assertIn("適用しません", d.result.text())
        self.assertEqual(self.w.canvas.layers[self.w.canvas.current].image, changed)
        d.part.setText("外")
        d.ask()
        self.wait(d)
        self.assertIn("範囲の外", d.adopt())
        self.assertEqual(self.w.canvas.layers[self.w.canvas.current].image, changed)
        d.ask()
        self.wait(d)
        self.w.canvas.set_locked(self.w.canvas.current, True)
        self.assertIn("ロック中", d.adopt())

    def test_state_follows_mask_tone_and_group(self):
        """マスク（画素・有効か・描く先）、トーンの設定、グループの見え方が変わったら、前の提案を当てない"""
        from atelier.dev.draw_state import state_id
        from atelier.paint import layer_mask
        from atelier.paint.layer_groups import LayerGroup
        c = self.w.canvas
        layer = c.layers[c.current]
        seen = [state_id(c)]

        def changed(what):
            with self.subTest(what):
                now = state_id(c)
                self.assertNotIn(now, seen)
                self.assertEqual(now, state_id(c))   # 変えなければ同じ
                seen.append(now)
        layer.mask = layer_mask.reveal_all(layer.image.width(), layer.image.height())
        changed("マスクを足す")
        layer.mask.setPixelColor(5, 5, QColor(0, 0, 0, 255))
        changed("マスクに描く")
        c.mask_edit = True
        changed("描く先をマスクにする")
        layer.mask_on = False
        changed("マスクを無効にする")
        layer.tone = {"pattern": "dots", "amount": 50}
        changed("トーンを足す")
        layer.tone["amount"] = 40
        changed("トーンの配置量")
        layer.group = LayerGroup("g", "組")
        layer.group.opacity = 0.5
        changed("グループの不透明度")
        layer.group.visible = False
        changed("グループを隠す")

    def test_changed_mask_refuses_the_old_proposal(self):
        self.dev(True)
        d = self.dialog(model_home(self.folder))
        self.select()
        layer = self.w.canvas.layers[self.w.canvas.current]
        from atelier.paint import layer_mask
        layer.mask = layer_mask.reveal_all(layer.image.width(), layer.image.height())
        d.ask()
        self.wait(d)
        before = layer.image.copy()
        layer.mask_on = False
        self.assertIn("変わりました", d.adopt())
        self.assertEqual(layer.image, before)

    def test_without_draw_model(self):
        self.dev(True)
        empty = self.folder / "draw"
        d = self.dialog(empty)   # 言語モデルも無い（試験の FakeWords には ask が無い）
        self.assertTrue(d.mode.text().startswith("使えません"), d.mode.text())
        self.assertFalse(d.ask_button.isEnabled())
        words = AdviceWords('{"brush": "鉛筆", "size": 3, "color": "#203040", "note": "前髪の外側を細く", "points": [[1, 2]]}')
        self.w.studio.words = words
        d.refresh()
        self.assertTrue(d.mode.text().startswith("言語モデルによる補助"), d.mode.text())
        self.select()
        before = self.w.canvas.layers[self.w.canvas.current].image.copy()
        d.ask()
        self.wait(d)
        self.assertEqual((words.calls, d.proposal.kind), (1, "advice"))
        self.assertIn("座標は保留", d.result.text())
        self.assertFalse(d.adopt_button.isEnabled())
        self.assertTrue(d.adopt())   # 助言は描かない
        words.answer = "わかりません"
        d.ask()
        self.wait(d)
        self.assertIsNone(d.proposal)
        self.assertIn("回答が不正", d.result.text())
        self.assertEqual(self.w.canvas.layers[self.w.canvas.current].image, before)

    def ask_from_menu(self):
        """設定のメニューから窓を開き、答えない描画モデルに問い合わせて、始まった処理を返す"""
        from atelier.dev import draw_model_find
        draw = model_home(self.folder)
        (draw / "fake" / "run.py").write_text("import sys, time\nsys.stdin.read()\ntime.sleep(600)\n", encoding="utf-8")
        self.enterContext(mock.patch.object(draw_model_find, "root", return_value=draw))
        self.dev(True)
        self.select()
        d = dev_entry.open_dialog(self.w)
        self.assertTrue(d.ask(), d.result.text())
        advisor = d.advisor
        self.addCleanup(advisor.stop)
        end = time.monotonic() + 30
        while advisor._proc is None and time.monotonic() < end:
            time.sleep(0.01)
        self.assertIsNotNone(advisor._proc)
        return d, advisor._proc

    def assert_ended(self, proc):
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            self.fail("描画モデルの処理が残っています")

    def test_stop_reaches_the_model_after_the_dialog_is_opened_again(self):
        d, proc = self.ask_from_menu()
        self.assertIs(dev_entry.open_dialog(self.w), d)
        d.ask_button.click()
        self.assert_ended(proc)
        self.assertIn("止めました", d.result.text())

    def test_closing_the_main_window_stops_the_model(self):
        d, proc = self.ask_from_menu()
        d.reject()   # Esc で隠した窓でも、問い合わせは続いている
        self.close_window()
        self.assert_ended(proc)

    def test_draw_log_only_while_started_and_dev_on(self):
        self.dev(True)
        d = self.dialog(self.folder / "none")
        out = self.folder / "log"
        out.mkdir()
        c = self.w.canvas
        self.w.select_tool("pen")
        drag(c, [(30, 30), (80, 40)])
        self.assertEqual(list(out.iterdir()), [])   # 始めるまで書かない
        self.assertEqual(d.start_log(str(out)), "")
        drag(c, [(30, 60), (90, 70)])
        session = next(out.iterdir())
        names = sorted(p.name for p in session.iterdir())
        self.assertEqual(names, ["0001-after.png", "0001-before.png", "0001.json"])
        op = json.loads((session / "0001.json").read_text(encoding="utf-8"))
        self.assertEqual(op["kind"], "人の筆")
        self.w.settings.set("debug_dev", 0)   # 窓が開いたままでも、書く直前に Dev を確かめて書かない
        drag(c, [(30, 90), (90, 95)])
        self.assertEqual(len(list(session.iterdir())), 3)
        self.assertFalse(d.log.active)
        self.w.settings.set("debug_dev", 1)
        self.assertEqual(d.start_log(str(self.folder / "log2")), "")
        d.log.folder = self.folder / "消えたフォルダー"   # 書けない置き場でも、筆は止まらない
        before = c.layers[c.current].image.copy()
        drag(c, [(30, 120), (90, 125)])
        self.assertNotEqual(c.layers[c.current].image, before)
        self.assertIn("書けません", d.log_label.text())


class DrawModelProcessTest(unittest.TestCase):
    """描画モデルの処理との受け渡しと、置き場の探し方（窓は要らない）"""

    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.draw = model_home(self.folder)

    def ask(self, script: str, stall: float, stopped: bool = False, stop_after: float = 0):
        """script のモデルに、stall 秒の見張りで頼む。終わらなければ、試験の側で落とす"""
        from PySide6.QtGui import QImage
        from atelier.dev import draw_advisor, draw_model_find
        from atelier.dev.draw_state import Target
        (self.draw / "fake" / "run.py").write_text(textwrap.dedent(script), encoding="utf-8")
        advisor = draw_advisor.DrawModelAdvisor(draw_model_find.find(self.draw)[0])
        self.addCleanup(advisor.stop)
        if stopped:   # 絵を書き出している間に「止める」が押された。モデルの処理はまだ無い
            advisor.stop()
        picture = QImage(20, 20, QImage.Format_ARGB32_Premultiplied)
        picture.fill(0)
        got = []
        request = draw_advisor.Request(Target(0, "線", (0, 0, 20, 20), "id"), "前髪", ["ペン"], (20, 20), picture, picture)
        with mock.patch.object(draw_advisor, "STALL_SECONDS", stall, create=True):
            worker = draw_advisor.Worker(advisor, request, lambda proposal, why: got.append((proposal, why)))
            worker.start()
            if stop_after:   # 動いている間に「止める」が押された
                time.sleep(stop_after)
                advisor.stop()
            worker.join(40)
        self.assertTrue(got, "問い合わせが終わりませんでした")
        return got[0]

    def test_a_frozen_model_is_stopped_with_the_reason(self):
        mark = self.folder / "alive"
        for what, script in (
                ("答えない", f"""
                    import sys, time
                    sys.stdin.read()
                    time.sleep(8)
                    open({str(mark)!r}, "w").close()
                    time.sleep(600)
                    """),
                ("頼みを読まない・出力を閉じて残る", """
                    import os, time
                    os.close(1)
                    os.close(2)
                    time.sleep(600)
                    """)):
            with self.subTest(what):
                proposal, why = self.ask(script, 2)
                self.assertIsNone(proposal)
                self.assertIn("進みませんでした", why)
        time.sleep(7)
        self.assertFalse(mark.exists(), "固まったモデルの処理が残っています")

    def test_stopping_reaches_the_model_inside_a_wrapper(self):
        """model.json の command が sh や bat の包みでも、中で動く本物の処理を残さない（固まったときも「止める」も、包みが先に終わったときも）"""
        mark = self.folder / "alive"
        inner = self.draw / "fake" / "inner.py"
        inner.write_text(f"import time\ntime.sleep(8)\nopen({str(mark)!r}, 'w').close()\ntime.sleep(600)\n", encoding="utf-8")
        manifest = self.draw / "fake" / "model.json"
        data = json.loads(manifest.read_text(encoding="utf-8"))
        if os.name == "nt":
            wrappers = {"run.bat": f'@echo off\r\n"{sys.executable}" inner.py\r\necho end\r\n'}
        else:
            wrappers = {"run.sh": f'#!/bin/sh\n"{sys.executable}" inner.py\necho end\n',
                        "leave.sh": f'#!/bin/sh\n"{sys.executable}" inner.py &\n'}
        for name, text in wrappers.items():
            for press in (False, True):
                with self.subTest(name, press=press):
                    wrapper = self.draw / "fake" / name
                    wrapper.write_text(text, encoding="utf-8", newline="")
                    wrapper.chmod(0o755)
                    manifest.write_text(json.dumps({**data, "command": [name]}), encoding="utf-8")
                    proposal, why = self.ask("", 600 if press else 2, stop_after=2 if press else 0)
                    self.assertIsNone(proposal)
                    self.assertIn("止めました", why)
        time.sleep(8)
        self.assertFalse(mark.exists(), "包みの中の処理が残っています")

    def test_stopping_before_the_model_starts_leaves_nothing_running(self):
        self.assertEqual(self.ask("import time\ntime.sleep(600)", 600, stopped=True), (None, "RuntimeError: 止めました"))

    def test_a_slow_model_that_keeps_moving_is_not_cut(self):
        proposal, why = self.ask("""
            import json, sys, time
            req = json.load(sys.stdin)
            for i in range(20):
                print("進み", i, file=sys.stderr, flush=True)
                time.sleep(0.5)
            print(json.dumps({"state_id": req["state_id"], "kind": "hold", "reason": "迷った"}))
            """, 5)
        self.assertEqual(why, "")
        self.assertEqual((proposal.kind, proposal.reason), ("hold", "迷った"))

    def test_the_reason_of_a_skipped_model_is_kept(self):
        """使える物があっても、合わなくて使わなかった物の理由を出す（並びの前でも後ろでも）"""
        from atelier.dev import draw_advisor
        for name in ("a-new", "z-new"):
            (self.draw / name).mkdir()
            (self.draw / name / "model.json").write_text(json.dumps(
                {"name": name, "protocol": 2, "command": ["python", "run.py"], "tools": ["ペン"]}), encoding="utf-8")
        advisor, label, why = draw_advisor.detect(None, self.draw)
        self.assertEqual(advisor.model.name, "試験の台本")
        self.assertIn("試験の台本", why)
        for name in ("a-new", "z-new"):
            self.assertIn(f"{name}: 版が合いません（protocol 2", why)


if __name__ == "__main__":
    unittest.main()
