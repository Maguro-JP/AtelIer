"""AI が描いている途中に欄・帯の配置が変わっても、描くのが止まらず、絵が正しく置かれるかを、窓から通す（偽の模型）。

起きていた不具合: 描いている途中に Tab で欄を隠す・配置を替える・並びを初めに戻すと、キーを受けていた部品が隠れ、
Qt が次の受け手に緊急停止のボタンを選んだ。そのあと絵を動かすつもりで押した Space が緊急停止を押し、描くのが止まった。

ここは、起きていた不具合（StrayKeyTest）、1 つのキーの割り当て（KeysTest）、Select モードと赤ペンの直し（OtherWaysTest）。
配置を変える入口を全部回す試験とPro モードは tests/test_layout_entrances.py（1 ファイルの時間の上限に収めるために分けた）。
"""
import os
import sys
import threading
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT / ".cache" / "simple" / "lib"))
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QPoint, Qt, QTimer  # noqa: E402
from PySide6.QtGui import QAction  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QAbstractButton, QApplication, QMenu  # noqa: E402

import atelier.ui.motion  # noqa: E402
from atelier.ai.engine import Studio  # noqa: E402
from tests.test_draw import FakePainter, FakeWords, wait_bg, wait_idle  # noqa: E402
from tests.test_editing import app, figure  # noqa: E402

atelier.ui.motion.MOTION = False

DONE = (200, 40, 40)   # 描き終えた絵の色（キャンバスに置かれたかを色で見る）

# 1 つのキーだけで配置が変わる割り当て（押し間違えやすい）。増やす・変えるときは、描いている途中に押しても
# 描くのが止まらないことを KeysTest で確かめてから、ここを直す
LAYOUT_KEYS = {"Tab": "欄を隠す・出す（絵だけを見る）", "F3": "ブラシ", "F4": "道具", "F5": "カラー", "F6": "AI", "F7": "履歴",
               "F8": "レイヤー", "F9": "表示", "F10": "チャット", "F11": "進み", "F12": "ライブラリー"}
OTHER_KEYS = {"F1", "X", "D", "Del"}   # 配置を変えない 1 つのキー（道具のキーのほか）


class GatePainter(FakePainter):
    """描き始めたら途中の絵を 1 枚出し、試験が門を開けるまで待つ（描いている途中を、試験の好きな長さだけ作る）"""

    def __init__(self):
        super().__init__()
        self.entered = threading.Event()
        self.gate = threading.Event()
        self.stop = False

    def _hold(self):
        from atelier.ai.engine import STOP, Stopped
        self.entered.set()
        while not self.gate.wait(0.02):
            if self.stop is True or STOP.is_set():
                raise Stopped("止めました")

    def paint(self, prompt, seed, on_step=None, **kw):
        from PIL import Image
        self.calls.append((prompt, seed))
        size = kw.get("size") or (64, 96)
        if kw.get("on_preview"):
            kw["on_preview"](Image.new("RGB", size, (90, 90, 160)))
        self._hold()
        return Image.new("RGB", size, DONE)

    def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
        from PIL import Image, ImageChops
        self.calls.append(("redraw", prompt, seed))
        self._hold()
        # 良い直しを演じる: 囲みの中は色だけを DONE の方向へ一律にずらし、きめ・線は元のまま残す。
        # 囲みを 1 色で平らに塗りつぶす描き直しは、検品で崩れ（平らな塗り）と判定され、直しは残したまま
        # 「崩れあり」として知らせるのが正しい振る舞い（tests/test_redpen_flaws_kept.py が守る）。
        # この試験が守るのは窓の流れなので、偽の描き直しは崩れの出ない形にしておく
        shifted = ImageChops.offset(image, 0, 0)   # 写し（ずらすのは色だけ）
        r, g, b = shifted.split()
        g = g.point(lambda v: max(0, v - 40))
        b = b.point(lambda v: max(0, v - 40))
        shifted = Image.merge("RGB", (r, g, b))
        out = image.copy()
        out.paste(shifted, (0, 0), mask)
        return out


def is_stop_button(w, b) -> bool:
    return isinstance(b, QAbstractButton) and (
        b is w.stop_button or b.objectName() == "emergencyStop"
        or getattr(b, "defaultAction", lambda: None)() is w.emergency_stop)


def leaves(w, tops=("ウィンドウ", "配置")) -> dict[str, QAction]:
    """メニューの中の項目。道（「ウィンドウ / 欄の位置 / AI / 左」）→ 操作"""
    menus = {m.menuAction(): m for m in w.findChildren(QMenu)}
    out: dict[str, QAction] = {}

    def walk(menu, path):
        for a in menu.actions():
            if a.isSeparator():
                continue
            if a in menus:
                walk(menus[a], path + [a.text()])
            else:
                out[" / ".join(path + [a.text()])] = a
    for top in w.menuBar().actions():
        if top.text() in tops:
            walk(menus[top], [top.text()])
    return out


class Base(unittest.TestCase):
    painter_class = GatePainter

    def setUp(self):
        from atelier.app.main_window import Window
        self.qapp = app()
        self.tmp = TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.painter = self.painter_class()
        self.studio = Studio(FakeWords(), self.painter, self.d)
        self.studio.pro_ink_first = False  # These entrance/replay tests cover the retained draft route.
        self.w = w = Window(self.studio)
        w.settings.set("output_dir", str(self.d / "out"))
        w.check_ai = lambda: {"torch": True, "image": True, "words": True, "reason": ""}
        w.offer_two_stage_parts = lambda: None
        self._tours = w.layout_store.value("feature_tours", 1)
        w.layout_store.setValue("feature_tours", 0)   # 初めての案内は出さない（案内が開くと、配置が当たるのは閉じたあとになる）
        w.arrange()   # 前の試験が残した並びではなく、初めの並びから始める
        w.resize(1200, 800)
        w.show()
        w.activateWindow()
        self.failed, self.done = [], []
        record = w._record_job

        def watch(job):
            job.failed.connect(self.failed.append)
            job.done.connect(lambda: self.done.append(1))
            record(job)
        w._record_job = watch
        self.opened = []   # 描いている途中に開いた窓（開いたままだと試験が止まるので閉じて、名前を残す）
        self.closer = QTimer()
        self.closer.setInterval(50)
        self.closer.timeout.connect(self._close_modal)
        self.closer.start()
        QTest.qWait(80)

    def _close_modal(self):
        for box in (QApplication.activeModalWidget(), QApplication.activePopupWidget()):
            if box is not None:
                self.opened.append(box.windowTitle() or type(box).__name__)
                box.close()

    def tearDown(self):
        w = self.w
        self.closer.stop()
        self.painter.gate.set()
        wait_idle(self.qapp, w, 60)
        wait_bg(self.qapp, w)
        if w.fullscreen_on():
            w.leave_fullscreen()
        w.layout_store.setValue("feature_tours", self._tours)
        w.dirty = False
        w.closing_checked = True
        w.close()
        self.tmp.cleanup()

    # ---- 描く ----
    def start(self, by_mouse: bool = True, text: str = "1girl, red scarf"):
        """描き始め、偽の模型が描いている途中（途中の絵を出して待っている所）まで進める"""
        w = self.w
        self.painter.entered.clear()
        self.painter.gate.clear()
        if text:
            w.mode.setCurrentIndex(0)
            w.entry.setText(text)
        if by_mouse:
            QTest.mouseClick(w.button, Qt.LeftButton)
        else:
            w.entry.setFocus()
            QTest.keyClick(w.entry, Qt.Key_Return)
        end = time.time() + 30
        while not self.painter.entered.is_set() and time.time() < end:
            self.qapp.processEvents()
            time.sleep(0.005)
        self.assertTrue(self.painter.entered.is_set(), "描き始めない")
        self.pump(60)
        self.assertTrue(self.drawing())

    def pump(self, ms: int = 30):
        QTest.qWait(ms)

    def drawing(self) -> bool:
        """描くワーカーが動いていて、止める印も立っていない"""
        from atelier.ai.engine import STOP
        return self.w.thread is not None and not STOP.is_set() and self.painter.stop is not True and not self.failed

    def finish(self):
        """門を開け、描き終わりと裏の処理（保存）の終わりまで待つ。筆で見せている途中なら見せ終える"""
        w = self.w
        self.painter.gate.set()
        wait_idle(self.qapp, w, 120)
        for _ in range(4):
            wait_bg(self.qapp, w)
            self.pump(20)
        # 置いた絵を筆で見せ終えるまで待つ（見せ終えると重ね絵が外れる。キャンバスには触らない）。
        # 筆の時計だけを速め、見せ方の道筋（途中の絵 → 置いた絵 → 重ね絵を外す）はそのまま通す
        player = getattr(w, "_phase_player", None)
        if player is not None:
            player.timer.setInterval(1)
        end = time.time() + 60
        while player is not None and player.active() and time.time() < end:
            self.pump(20)
        self.pump(20)

    def center(self):
        from atelier.app.main_window import qimage_to_pil
        im = qimage_to_pil(self.w.canvas.flatten()).convert("RGB")
        return im.getpixel((im.width // 2, im.height // 2))

    def assert_idle(self):
        """描き終えたあとの画面: ボタンが戻り、進みが待機に戻り、途中の絵（重ね絵）が残っていない"""
        w = self.w
        self.assertIsNone(w.thread)
        self.assertTrue(w.button.isEnabled())
        self.assertFalse(w.stop_button.isEnabled())
        self.assertEqual(w.activity.state.text(), "待機中")
        self.assertIsNone(w.activity.started)
        overlay = getattr(w.canvas, "overlay", None)
        self.assertFalse(overlay is not None and overlay.isVisible(), "途中の絵が残っている")
        self.assertEqual(self.opened, [], "描いている途中に窓が開いた")

    def assert_drawn(self, images: int):
        self.assertEqual(self.failed, [])
        self.assertEqual(len(self.w.images), images)
        self.assertEqual(self.center(), DONE)
        self.assert_idle()

    def stray_keys(self):
        """配置を変えたあとに、絵を動かす・確かめるつもりで押すキー（Space、Enter）。受け手が止めるボタンでなく、
        押しても描くのが止まらない"""
        w = self.w
        self.pump(30)
        fw = QApplication.focusWidget()
        self.assertFalse(is_stop_button(w, fw), "キーの受け手が止めるボタンになった")
        if fw is None or fw is w.canvas:   # ほかの部品（書く欄など）にキーを打つと、その部品の働きを試すことになるので打たない
            for key in (Qt.Key_Space, Qt.Key_Return):
                QTest.keyClick(fw or w, key)
        self.pump(20)
        self.assertTrue(self.drawing(), "キーで描くのが止まった")


class StrayKeyTest(Base):
    """配置が変わってキーの受け手が押し出されても、Space や Enter で描くのが止まらない"""

    def test_stop_buttons_take_no_key_focus(self):
        """止めるボタンは、キーの受け手にならない（押すのはマウスと Shift+Esc だけ）"""
        w = self.w
        self.start()
        stops = [b for b in w.findChildren(QAbstractButton) if is_stop_button(w, b)]
        self.assertGreaterEqual(len(stops), 4)   # AI の欄の ■、緊急停止の帯、進みの欄、右下のポップアップ
        self.assertEqual([b for b in stops if b.focusPolicy() != Qt.NoFocus], [])
        self.assertEqual(w.emergency_stop.shortcut().toString(), "Shift+Esc")   # キーで止める道は残す
        self.finish()
        self.assert_drawn(1)

    def test_tab_then_space_keeps_drawing(self):
        """描くを押して（受け手は AI の欄の中）Tab で欄を隠し、Space を押す。前は緊急停止が押されて止まった"""
        w = self.w
        self.start(by_mouse=True)
        QTest.keyClick(QApplication.focusWidget() or w, Qt.Key_Tab)
        self.pump()
        self.assertTrue(w._all_hidden)
        self.assertTrue(w.panels["chat"][0].isHidden())
        self.assertIs(QApplication.focusWidget(), w.canvas)   # 受け手はキャンバス（Space は絵を動かす）
        self.stray_keys()
        QTest.keyClick(w.canvas, Qt.Key_Tab)   # もう一度の Tab で欄が戻る
        self.pump()
        self.assertFalse(w.panels["chat"][0].isHidden())
        self.stray_keys()
        self.finish()
        self.assert_drawn(1)

    def test_hiding_layouts_then_space_keeps_drawing(self):
        """AI の欄が隠れる配置（絵だけ、作画中心、シンプル）、保存した配置、並びを初めに戻す、のあとの Space"""
        from atelier.ui import layouts as L
        w = self.w
        L.canvas_only(w)
        L.save(w, w.layout_store, "__試験__")
        self.addCleanup(lambda: L.remove(w.layout_store, "__試験__"))
        L.recommended(w)
        self.pump()
        ways = {"絵だけ": lambda: w.shared["layout:絵だけ"].trigger(),
                "作画中心": lambda: w.shared["layout:作画中心"].trigger(),
                "シンプル": lambda: w.shared["layout:シンプル"].trigger(),
                "保存した配置": lambda: L.load(w, w.layout_store, "__試験__"),
                "並びを初めの形に戻す": w.reset_layout,
                "AI の欄を閉じる": lambda: w.panels["chat"][0].close(),
                "F6（AI の欄）": lambda: QTest.keyClick(QApplication.focusWidget() or w, Qt.Key_F6)}
        n = 0
        for name, change in ways.items():
            with self.subTest(way=name):
                w.reset_layout()
                self.pump()
                self.start(by_mouse=True)
                change()
                self.stray_keys()
                self.finish()
                n += 1
                self.assert_drawn(n)

    def test_focus_goes_back_when_the_field_is_still_shown(self):
        """書いていた欄が配置を替えたあとも見えていれば、受け手はその欄に戻る。隠れたときだけキャンバスに渡す"""
        w = self.w
        w.entry.setFocus()
        self.pump()
        w.shared["layout:作画中心"].trigger()   # AI の欄が隠れる
        self.pump()
        self.assertIs(QApplication.focusWidget(), w.canvas)
        w.shared["layout:おすすめ"].trigger()
        self.pump()
        w.entry.setFocus()
        self.pump()
        w.shared["layout:おすすめ"].trigger()   # 並べ直しの間だけ隠れ、また見える
        self.pump()
        self.assertIs(QApplication.focusWidget(), w.entry)

    def test_own_moves_are_left_alone(self):
        """利用者が自分で移した受け手と、欄の中のタブの切り替えには触らない"""
        w = self.w
        w.entry.setFocus()
        self.pump()
        w.button.setFocus()
        self.pump()
        self.assertIs(QApplication.focusWidget(), w.button)
        tabs = w.ai_panel.tabs
        if tabs.count() > 1:
            tabs.setCurrentIndex(1)
            self.pump()
            self.assertIsNot(QApplication.focusWidget(), w.canvas)


class KeysTest(Base):
    """1 つのキーだけで配置が変わる割り当てを、描いている途中に押す"""

    def single_keys(self) -> dict[str, str]:
        return {a.shortcut().toString(): a.text() for a in self.w.findChildren(QAction)
                if a.shortcut().toString() and "+" not in a.shortcut().toString()}

    def test_single_key_layout_shortcuts_are_known(self):
        """1 つのキーだけの割り当ては、道具のキーと、ここに挙げた物だけ。増えたら、押し間違えで配置が変わらないかを見直す"""
        w = self.w
        tools = {a.shortcut().toString() for a in w.tool_actions.values()}
        rest = {k: v for k, v in self.single_keys().items() if k not in tools and k not in OTHER_KEYS}
        self.assertEqual(rest, LAYOUT_KEYS)

    def test_layout_keys_keep_drawing(self):
        w = self.w
        keys = {"Tab": Qt.Key_Tab, "F3": Qt.Key_F3, "F4": Qt.Key_F4, "F5": Qt.Key_F5, "F6": Qt.Key_F6, "F7": Qt.Key_F7,
                "F8": Qt.Key_F8, "F9": Qt.Key_F9, "F10": Qt.Key_F10, "F11": Qt.Key_F11, "F12": Qt.Key_F12}
        self.assertEqual(set(keys), set(LAYOUT_KEYS))
        for by_mouse in (True, False):
            self.start(by_mouse=by_mouse)
            if not by_mouse:
                w.canvas.setFocus()   # 書く欄にいる間の Tab は次の欄へ移るだけなので、絵の上で押す
            for _round in (1, 2):   # 隠す回と、戻す回
                for name, key in keys.items():
                    QTest.keyClick(QApplication.focusWidget() or w, key)
                    self.pump(15)
                    self.assertTrue(self.drawing(), f"{name} で描くのが止まった")
                    self.stray_keys()
            # 全画面（Ctrl+Shift+F）と、全画面から戻る Esc、最小化（Ctrl+M）
            QTest.keyClick(QApplication.focusWidget() or w, Qt.Key_F, Qt.ControlModifier | Qt.ShiftModifier)
            self.pump()
            self.assertTrue(w.fullscreen_on())
            self.stray_keys()
            QTest.keyClick(w.canvas, Qt.Key_Escape)
            self.pump()
            self.assertFalse(w.fullscreen_on())
            self.stray_keys()
            QTest.keyClick(QApplication.focusWidget() or w, Qt.Key_M, Qt.ControlModifier)
            self.pump()
            w.showNormal()
            self.pump()
            self.assertTrue(self.drawing())
            self.finish()
            self.assert_drawn(1 if by_mouse else 2)

    def test_tab_in_the_prompt_field_keeps_drawing(self):
        """書く欄にいる間の Tab は欄を隠さず次の部品へ移る。移った先が止めるボタンにならない"""
        w = self.w
        self.start(by_mouse=False)
        for _ in range(40):   # 受け手を次へ次へと送っても、止めるボタンには止まらない
            fw = QApplication.focusWidget()
            self.assertFalse(is_stop_button(w, fw))
            if fw is None:
                break
            w.focusNextPrevChild(True)
        self.assertTrue(self.drawing())
        self.finish()
        self.assert_drawn(1)


CHANGES = ("Tab", "絵だけ", "並びを初めの形に戻す", "保存した配置", "全画面", "全画面から戻る", "すべて別ウィンドウにする", "おすすめ")


class OtherWaysTest(Base):
    """Select モード、赤ペンの直し。描いている途中に配置を替えても、案を選ぶ窓が出て、選んだ絵・直しが置かれる"""

    def change(self, name: str):
        from atelier.ui import layouts as L
        w = self.w
        if name == "Tab":
            QTest.keyClick(QApplication.focusWidget() or w, Qt.Key_Tab)
        elif name == "保存した配置":
            snap = L.snapshot(w)
            L.canvas_only(w)
            self.assertTrue(L.restore(w, snap))
        elif name == "全画面":
            w.enter_fullscreen()
        elif name == "全画面から戻る":
            w.leave_fullscreen()
        elif name == "並びを初めの形に戻す":
            w.reset_layout()
        elif name == "すべて別ウィンドウにする":
            w.float_all()
        else:
            w.shared[f"layout:{name}"].trigger()
        self.pump(20)
        self.assertTrue(self.drawing(), f"「{name}」で描くのが止まった")
        self.stray_keys()

    def test_select_mode(self):
        w = self.w
        from atelier.app.settings import AI_MODE, SELECT
        w.choose_way(SELECT)
        self.addCleanup(lambda: w.choose_way(AI_MODE))
        w.proposal_spin.setValue(2)
        self.start()
        box = w._pick_box
        self.assertTrue(box.isVisible())   # 選ぶ窓は描き始めにすぐ出る（案は描けた物から足す）
        for name in CHANGES:
            self.change(name)
        self.assertIs(w._pick_box, box)    # 配置を変えても、選ぶ窓は出たまま
        self.finish()
        self.assertEqual(box.ready(), 2)
        box.list.setCurrentRow(1)
        QTest.mouseClick(box.adopt, Qt.LeftButton)
        self.finish()
        self.assert_drawn(1)               # 描いた絵として残るのは、採用して仕上げた 1 枚
        self.assertEqual(w._placed, w.images[0])   # 選んだ案が置かれる

    def test_redpen_fix(self):
        w = self.w
        src = self.d / "a.png"
        figure().save(src)
        w.canvas.replace_with_image(str(src))
        self.pump(50)
        w.tool_actions["redpen"].trigger()
        c = w.canvas
        vp = c.viewport()
        at = c.mapFromScene(c.sceneRect().center()) + QPoint(-30, -30)
        QTest.mousePress(vp, Qt.LeftButton, Qt.NoModifier, at)
        for i in range(1, 16):
            QTest.mouseMove(vp, at + QPoint(4 * i, 4 * i))
        QTest.mouseRelease(vp, Qt.LeftButton, Qt.NoModifier, at + QPoint(60, 60))
        self.pump(20)
        w.note_edit.setText("笑顔に")
        QTest.keyClick(w.note_edit, Qt.Key_Return)
        layers = len(c.layers)
        marks = len(c.redpen.marks)
        self.assertEqual(marks, 1)
        self.start(text="")
        self.assertEqual(w.job_kind, "fix")
        for name in CHANGES:
            self.change(name)
        self.finish()
        self.assertEqual(self.failed, [])
        self.assertEqual(self.done, [1])
        self.assertEqual(len(c.layers), layers + 1)   # 直した所だけのレイヤーが一番上に置かれる
        self.assertEqual(c.current, len(c.layers) - 1)
        self.assertEqual(self.center(), DONE)
        self.assert_idle()


if __name__ == "__main__":
    unittest.main()
