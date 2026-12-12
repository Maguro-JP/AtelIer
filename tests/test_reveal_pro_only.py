"""描く様子を見せるのは Pro モードで描いている回だけかを、窓の経路で確かめる。Pro の工程は道具で 1 本ずつ描き
（atelier/app/window/pro_tool_draw.py）、完成した絵をなぞって見せる見せ方（brush_reveal）は通らない。

決まり: 筆で魅せるのは、Pro モード（工程に分けて描く）で描いている回の工程の絵と、その回の結果だけ。
AI モード・Select モードで描いた結果、加工（透過・エフェクト・整える道具など）の結果、修正（赤ペンの直し）の結果は、
置いたら筆を通さず、その場でキャンバスに出す。途中の絵はキャンバスに出さない（普通の生成 AI と同じく、仕上がった絵を 1 回で置く）。描き方の設定が Pro モードのままでも、
加工・修正の結果は筆を通さない。前の Pro モードの回の筆が動いている所・覆いが残っている所へ置くときは、
筆を終わらせて覆いを外し、置いた結果を隠さない。

0.1.130 までは、どの結果も置く前に重ね絵で覆い、置いたあとに筆で描き込む様子を見せていた（結果がすぐには見えなかった）。
絵の模型と言葉の模型は偽物にし、画面の無い窓（offscreen）で、押した所から置かれる所までを通す。
"""
import os
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image, ImageChops, ImageDraw  # noqa: E402
from PySide6.QtCore import QPoint, QRectF, Qt  # noqa: E402
from PySide6.QtGui import QPainterPath  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from tests import test_layout_entrances as LE  # noqa: E402
from tests import test_layout_while_drawing as LW  # noqa: E402
from tests import test_phases as TP  # noqa: E402
from tests.test_draw import wait_bg, wait_idle  # noqa: E402
from tests.test_editing import figure  # noqa: E402

DONE = LW.DONE          # 偽の模型（LW.GatePainter）が描き終えた絵の色


def overlay_on(w) -> bool:
    ov = getattr(w.canvas, "overlay", None)
    return ov is not None and ov.isVisible()


def flat(w) -> Image.Image:
    """キャンバスのレイヤーを重ねた絵"""
    from atelier.app.window.image_convert import qimage_to_pil
    return qimage_to_pil(w.canvas.flatten())


def on_screen(w) -> Image.Image:
    """画面に見えている絵。重ね絵が出ていれば重ね絵（レイヤーの絵を隠している）、無ければレイヤーを重ねた絵"""
    from atelier.app.window.image_convert import qimage_to_pil
    if overlay_on(w):
        return qimage_to_pil(w.canvas.overlay.pixmap().toImage())
    return flat(w)


def center(im: Image.Image):
    return im.convert("RGB").getpixel((im.width // 2, im.height // 2))


def stages(size):
    """Pro モードの工程の絵の代わり（線だけの絵と、色をのせた絵）"""
    w, h = size
    line = Image.new("RGB", size, "white")
    d = ImageDraw.Draw(line)
    d.ellipse((w * 0.25, h * 0.2, w * 0.75, h * 0.8), outline="black", width=max(2, w // 60))
    d.line((w * 0.1, h * 0.9, w * 0.9, h * 0.9), fill="black", width=max(2, w // 60))
    col = line.copy()
    ImageDraw.floodfill(col, (w // 2, h // 2), (200, 60, 60))
    return line, col


PRO_FINAL = "Pro の描き終わり"   # Watch.put に控える、_put_pro_final で置いた描き終わりの絵の名前


class Watch:
    """筆の見せ方（Player）が呼ばれたかと、結果を置いた直後の画面を控える。

    shows: Player.show が呼ばれた回。（"結果" は窓の put_result か _put_pro_final の中、"ほか" は工程の絵・途中の絵、keep）
    covers: Player.cover（置く前に重ね絵で覆う）が呼ばれた回数
    placed: canvas.place_result が返った直後の（重ね絵が出ているか、筆が動いているか）
    put: 窓の put_result が返った直後の（名前、重ね絵が出ているか、筆が動いているか）。Pro モードの描き終わりの絵は、
         工程のレイヤーを残したまま _put_pro_final で置く（put_result を通らない）ので、置けた回を名前 PRO_FINAL で控える"""

    def __init__(self, w):
        self.w = w
        self.shows, self.covers, self.placed, self.put = [], 0, [], []
        self.last_result_stroke = None
        self._in_put = 0

    def clear(self):
        self.shows, self.covers, self.placed, self.put = [], 0, [], []
        self.last_result_stroke = None

    def _now(self):
        """（重ね絵が出ているか、筆か道具が描いているか）"""
        player = getattr(self.w, "_phase_player", None)
        queue = getattr(self.w, "_pro_tool_queue", None)
        return overlay_on(self.w), bool(player is not None and player.active()) or bool(queue is not None and queue.active())

    def __enter__(self):
        from atelier.paint import brush_reveal as br
        w = self.w
        show, cover = br.Player.show, br.Player.cover
        place, put, put_pro = type(w.canvas).place_result, type(w).put_result, type(w)._put_pro_final
        seen = self

        def spy_show(player, before, after, keep=False, max_seconds=None, **kw):
            # kw は工程の画材（tool）など。見せ方の引数が増えても、控えるだけで中身は本物にそのまま渡す
            seen.shows.append(("結果" if seen._in_put else "ほか", bool(keep)))
            write = kw.get("paint_into")
            if seen._in_put and write is not None:
                def remember(ink):
                    write(ink)
                    seen.last_result_stroke = flat(w).convert("RGB").tobytes()
                kw["paint_into"] = remember
            return show(player, before, after, keep, max_seconds, **kw)

        def spy_cover(player, im):
            seen.covers += 1
            return cover(player, im)

        def spy_place(canvas, *a, **k):
            got = place(canvas, *a, **k)
            if canvas is w.canvas:
                seen.placed.append(seen._now())
            return got

        def spy_put(win, path, name, *a, **k):
            seen._in_put += 1
            try:
                got = put(win, path, name, *a, **k)
            finally:
                seen._in_put -= 1
            if win is w:
                seen.put.append((name,) + seen._now())
            return got

        def spy_put_pro(win, path, *a, **k):
            seen._in_put += 1
            try:
                got = put_pro(win, path, *a, **k)
            finally:
                seen._in_put -= 1
            if win is w and got:
                seen.put.append((PRO_FINAL,) + seen._now())
            return got
        self._patches = [mock.patch.object(br.Player, "show", spy_show), mock.patch.object(br.Player, "cover", spy_cover),
                         mock.patch.object(type(w.canvas), "place_result", spy_place), mock.patch.object(type(w), "put_result", spy_put),
                         mock.patch.object(type(w), "_put_pro_final", spy_put_pro)]
        for p in self._patches:
            p.start()
        return self

    def __exit__(self, *exc):
        for p in reversed(self._patches):
            p.stop()
        return False


class Base(LW.Base):
    """LW.Base（門のある偽の模型と本物の窓）に、描き方の選び方と、そのまま出たかの確かめを足す"""

    def setUp(self):
        super().setUp()
        from atelier.app.settings import AI_MODE
        self.way(AI_MODE)
        self.addCleanup(lambda: self.w.settings.set("draw_way", AI_MODE))   # 次の試験の窓に描き方を残さない

    def way(self, value: str):
        """描き方を選び、描き手にもすぐ効かせる（設定に前の試験の描き方が残っていても）"""
        from atelier.app.settings import PRECISE
        self.w.choose_way(value)
        self.w._pick_way()
        if value == PRECISE:
            # 目的はキャンバスと工程の順序。模型の代わりの絵は、小さくしても同じ経路を通る。
            sizes = self.w.size_pick
            if sizes.findData((128, 192)) < 0:
                sizes.addItem("試験", (128, 192))
            sizes.setCurrentIndex(sizes.findData((128, 192)))

    def wait(self, until, why: str, sec: float = 60.0):
        end = time.time() + sec
        while not until() and time.time() < end:
            self.pump(10)
        self.assertTrue(until(), why)

    def open_picture(self, im: Image.Image, name: str = "base.png") -> Path:
        """キャンバスを、この絵 1 枚にする（加工・修正を掛ける元の絵）"""
        path = self.d / name
        im.save(path)
        self.w.canvas.replace_with_image(str(path))
        self.pump(30)
        return path

    def assert_plain(self, seen: Watch, what: str):
        """筆を通さずにそのまま出た: 見せ方も覆いも頼んでいない、置いた直後に重ね絵が無い、筆が動いていない"""
        w = self.w
        self.assertTrue(seen.placed, f"{what}: 結果がキャンバスに置かれていない")
        self.assertEqual(seen.shows, [], f"{what}: 筆の見せ方（Player.show）を通した")
        self.assertEqual(seen.covers, 0, f"{what}: 置く前に重ね絵で覆った")
        self.assertEqual(set(seen.placed), {(False, False)}, f"{what}: 置いた直後の（重ね絵, 筆）が {seen.placed}")
        player = getattr(w, "_phase_player", None)
        self.assertFalse(player is not None and player.active(), f"{what}: 筆が動いている")
        self.assertFalse(overlay_on(w), f"{what}: 重ね絵が残って、置いた結果を隠している")

    def assert_canvas_is(self, want: Image.Image, what: str):
        """画面に見えている絵が、結果の絵と 1 画素も違わない"""
        got, want = np.asarray(on_screen(self.w).convert("RGB")), np.asarray(want.convert("RGB"))
        self.assertEqual(got.shape, want.shape, what)
        self.assertTrue(np.array_equal(got, want), f"{what}: 画面に見えている絵が結果の絵と違う")


def thumb_shown(w) -> bool:
    """進みのポップアップに途中の絵の小さい絵が出ているか"""
    from PySide6.QtWidgets import QLabel
    return w.progress_popup.findChild(QLabel, "progressThumb") is not None


class AiModeTest(Base):
    """AI モードで描く。途中の絵はキャンバスにもポップアップにも出さず、結果は置いた所ですぐ見える"""

    def test_preview_is_not_shown_and_result_appears_at_once(self):
        w = self.w
        frames = len(w.recorder.frames)
        with Watch(w) as seen:
            self.start()   # 偽の模型が途中の絵を 1 枚出して待っている所
            self.wait(lambda: len(w.recorder.frames) > frames, "途中の絵が窓に届かない（タイムラプスに残っていない）")
            # (c) 途中の絵は筆も重ね絵も通さず、キャンバスに出さない
            self.assertFalse(overlay_on(w), "AI モードの途中の絵をキャンバスに重ねた")
            self.assertEqual(seen.shows, [], "AI モードの途中の絵に筆の見せ方を通した")
            self.assertEqual(seen.covers, 0)
            player = getattr(w, "_phase_player", None)
            self.assertFalse(player is not None and player.active(), "AI モードの途中の絵で筆が動いている")
            self.assertFalse(thumb_shown(w), "AI モードの途中の絵を進みのポップアップに出した")
            self.assertTrue(w.recorder.enabled)   # タイムラプスの記録は今までどおり
            self.painter.gate.set()
            wait_idle(self.qapp, w, 120)
            wait_bg(self.qapp, w)
            # (a) 結果は筆を通さず、置いた所ですぐ見える
            self.assert_plain(seen, "AI モードで描いた絵")
            self.assertEqual([name for name, _o, _p in seen.put], ["AI の絵 1"])
        self.assertEqual(self.failed, [])
        self.assertEqual(len(w.images), 1)
        self.assert_canvas_is(Image.open(w.images[0]), "AI モードで描いた絵")
        self.assertEqual(center(flat(w)), DONE)
        self.assert_idle()   # 筆が動いていないので、止めるボタンも残らない

    def test_draw_from_rough_with_pro_setting_is_not_a_pro_turn(self):
        """描き方の設定が Pro モードでも、ラフから描く回は工程に分けずに 1 回で描く。筆を通すかは設定ではなく、
        その回が工程に分けて描いているかで決まるので、この回の途中の絵と結果は筆を通さない"""
        from atelier.app.settings import PRECISE
        w = self.w
        self.open_picture(figure())
        self.way(PRECISE)
        self.assertEqual(self.studio.way, "phases")
        w.mode.setCurrentIndex(1)   # ラフから
        w.entry.setText("1girl, red scarf")
        with Watch(w) as seen:
            self.start(text="")
            self.assertIsNone(self.studio.last_phase_keep, "ラフから描く回が工程に分かれた")
            frames = len(w.recorder.frames)
            self.wait(lambda: len(w.recorder.frames) > frames or self.painter.entered.is_set(), "描き始めない")
            self.pump(120)
            self.assertFalse(overlay_on(w), "ラフから描く回の途中の絵をキャンバスに重ねた")
            self.assertEqual(seen.shows, [], "ラフから描く回の途中の絵に筆の見せ方を通した")
            self.painter.gate.set()
            wait_idle(self.qapp, w, 120)
            wait_bg(self.qapp, w)
            self.assert_plain(seen, "Pro モードの設定でラフから描いた絵")
        self.assertEqual(self.failed, [])
        self.assertEqual(center(on_screen(w)), DONE)


class SelectModeTest(Base):
    """Select モード。採用した案は、筆を通さずにそのまま置く"""

    def test_adopted_proposal_appears_at_once(self):
        from atelier.app.settings import SELECT
        w = self.w
        self.way(SELECT)
        w.proposal_spin.setValue(2)
        with Watch(w) as seen:
            self.start()
            self.painter.gate.set()
            wait_idle(self.qapp, w, 120)
            wait_bg(self.qapp, w)
            box = w._pick_box
            self.assertEqual(box.ready(), 2)
            self.assertEqual(seen.shows, [], "案の途中の絵・並べた案に筆の見せ方を通した")
            box.list.setCurrentRow(1)
            QTest.mouseClick(box.adopt, Qt.LeftButton)
            wait_idle(self.qapp, w, 120)
            wait_bg(self.qapp, w)
            self.pump(30)
            self.assert_plain(seen, "Select モードで採用した案")
        self.assertEqual(self.failed, [])
        self.assertEqual(w._placed, w.images[0])
        self.assert_canvas_is(Image.open(w.images[0]), "Select モードで採用した案")


class EditAndFixTest(Base):
    """加工の結果（put_result、透過、エフェクト、整える道具）と修正の結果（赤ペンの直し）は、筆を通さずにそのまま出る。
    描き方の設定が Pro モードのままでも同じ"""

    def ways(self):
        from atelier.app.settings import AI_MODE, PRECISE
        for value, way in ((AI_MODE, "auto"), (PRECISE, "phases")):
            self.way(value)
            if way == "phases":
                self.assertEqual(self.studio.way, "phases")
            yield value

    def test_put_result(self):
        """加工の結果を置く共通の入口（線画・ドット絵・画風・綺麗にする・拡大・広げる・チャットの直し・ちびキャラが通る）"""
        w = self.w
        base = figure()
        out = ImageChops.invert(base)
        for value in self.ways():
            with self.subTest(way=value):
                self.open_picture(base)
                path = self.d / "out.png"
                out.save(path)
                with Watch(w) as seen:
                    self.assertTrue(w.put_result(str(path), "加工"))
                    self.assert_plain(seen, "加工の結果")
                self.assertEqual(w.canvas.layers[-1].name, "加工")
                self.assert_canvas_is(out, "加工の結果")

    def test_transparent(self):
        """「透過」: 裏で切り抜いた結果を、下を隠して一番上に置く所"""
        w = self.w
        c = w.canvas

        def cut(path):
            im = Image.open(path).convert("RGBA")
            im.putalpha(Image.new("L", im.size, 0))
            im.paste(Image.new("RGBA", (40, 60), (200, 120, 90, 255)), (im.width // 2 - 20, im.height // 2 - 30))
            return im
        layers = mock.MagicMock()
        layers.anime_cut.side_effect = cut
        for value in self.ways():
            with self.subTest(way=value):
                self.open_picture(figure())
                before = len(c.layers)
                with Watch(w) as seen, mock.patch.dict(sys.modules, {"layers": layers}):
                    w.make_transparent()
                    self.wait(lambda: len(c.layers) > before, "透過の結果が置かれない", 30)
                    wait_bg(self.qapp, w)
                    self.assert_plain(seen, "透過の結果")
                self.assertEqual(c.layers[-1].name, "透過")
                self.assertEqual(center(flat(w)), (200, 120, 90))

    def test_effect(self):
        """エフェクト: 変わった画素だけのレイヤーを、今の絵の一番上に置く所"""
        w = self.w
        base = figure()
        out = base.copy()
        ImageDraw.Draw(out).rectangle((30, 40, 66, 90), fill=(250, 240, 120))
        for value in self.ways():
            with self.subTest(way=value):
                self.open_picture(base)
                with Watch(w) as seen:
                    self.assertIsNotNone(w._place_finished("air_haze", base, out))
                    self.assert_plain(seen, "エフェクトの結果")
                self.assertTrue(w.canvas.layers[-1].name.startswith("エフェクト: "))
                self.assert_canvas_is(out, "エフェクトの結果")

    def test_menu_tool(self):
        """「整える・揃える・消す」の「囲んだ物を消す」をメニューから押した所"""
        from PySide6.QtWidgets import QMenu

        from atelier.ai import fix_menu
        w = self.w
        for value in self.ways():
            with self.subTest(way=value):
                self.open_picture(figure())
                cw, ch = w.canvas.size_px()
                shape = QPainterPath()
                shape.addEllipse(QRectF(cw * 0.3, ch * 0.3, cw * 0.4, ch * 0.3))
                w.canvas.redpen.add_shape(shape)
                menu = QMenu()
                fix_menu.fill_tools(w, menu)
                with Watch(w) as seen:
                    next(a for a in menu.actions() if a.text() == "囲んだ物を消す").trigger()
                    self.assert_plain(seen, "囲んだ物を消した結果")
                self.assertEqual(w.canvas.layers[-1].name, "囲んだ物を消す")

    def test_redpen_fix(self):
        """赤ペンで囲んで直す（窓から押して、直した所だけのレイヤーが置かれる所まで。_put_fix を通る）"""
        w = self.w
        c = w.canvas
        for value in self.ways():
            with self.subTest(way=value):
                self.open_picture(figure())
                w.tool_actions["redpen"].trigger()
                vp = c.viewport()
                at = c.mapFromScene(c.sceneRect().center()) + QPoint(-30, -30)
                QTest.mousePress(vp, Qt.LeftButton, Qt.NoModifier, at)
                for i in range(1, 16):
                    QTest.mouseMove(vp, at + QPoint(4 * i, 4 * i))
                QTest.mouseRelease(vp, Qt.LeftButton, Qt.NoModifier, at + QPoint(60, 60))
                self.pump(20)
                w.note_edit.setText("笑顔に")
                QTest.keyClick(w.note_edit, Qt.Key_Return)
                self.assertEqual(len(c.redpen.marks), 1)
                layers = len(c.layers)
                with Watch(w) as seen:
                    self.start(text="")
                    self.assertEqual(w.job_kind, "fix")
                    self.painter.gate.set()
                    wait_idle(self.qapp, w, 120)
                    wait_bg(self.qapp, w)
                    self.assert_plain(seen, "赤ペンの直し")
                    self.assertEqual(len(seen.put), 1)
                    self.assertTrue(seen.put[0][0].startswith("赤ペンの直し"), seen.put)
                self.assertEqual(self.failed, [])
                self.assertEqual(len(c.layers), layers + 1)   # 直した所だけのレイヤーが一番上に置かれる
                self.assertTrue(c.layers[-1].name.startswith("赤ペンの直し"))
                self.assertEqual(center(flat(w)), DONE)


class OldBrushTest(Base):
    """(e) 前の Pro モードの回の道具がまだ描いている所へ、Pro モード以外の結果を置く・AI モードで描く。
    道具は描いた所で止まり（残りの工程は描かない）、置いた結果はそのまま見え、そのあとに前の回の道具が描き足さない"""

    def brush_running(self):
        """Pro モードの工程の絵を 2 枚続けて受けた所（1 枚目の線画を道具で描き終え、2 枚目の塗りを描いている）。
        道具のコマは試験が進めるので、結果を置くまで「描いている最中」のまま"""
        w = self.w
        w.PRO_TOOL_THREADED = False
        self.open_picture(Image.new("RGB", (96, 128), "white"))
        for i, im in enumerate(stages(w.canvas.size_px()), 1):
            w.show_phase_work(im, {"no": i, "need": 2, "phase": "線画" if i == 1 else "塗り"})
        queue = w._pro_tool_queue
        queue.rate = 50.0
        for _ in range(200000):   # 1 枚目（線画）を描き終え、2 枚目（塗り）を描き始めた所まで進める
            if queue.log and queue.current is not None:
                break
            queue.step(0.016)
        for _ in range(5):
            queue.step(0.016)
        self.assertEqual([r["name"] for r in queue.log], ["線画"])
        self.assertTrue(queue.active(), "Pro モードの工程の絵で道具が動いていない")
        self.assertFalse(overlay_on(w), "工程の絵をキャンバスに重ねた")
        return queue

    def assert_ended(self, queue, shows: int, seen: Watch, what: str):
        w = self.w
        self.assertFalse(queue.active(), f"{what}: 前の回の道具が描いたまま")
        self.assertEqual(queue.waiting(), 0, f"{what}: 前の回の残りの工程を描こうとしている")
        self.assertFalse(overlay_on(w), f"{what}: 重ね絵が残って、置いた結果を隠している")
        self.assertEqual(len(seen.shows), shows, f"{what}: 置いた結果に筆の見せ方を通した")
        self.assertEqual(seen.placed[-1], (False, False), f"{what}: 置いた直後の（重ね絵, 道具）が {seen.placed[-1]}")
        self.assertTrue(np.array_equal(np.asarray(on_screen(w)), np.asarray(flat(w))))
        now = np.asarray(flat(w)).copy()
        for _ in range(30):   # 止めたあとは、前の回の道具が何も描き足さない
            queue.step(0.016)
            self.qapp.processEvents()
        self.assertTrue(np.array_equal(now, np.asarray(flat(w))), f"{what}: 置いたあとに前の回の道具が描き足した")

    def test_put_result_ends_the_old_brush(self):
        w = self.w
        with Watch(w) as seen:
            player = self.brush_running()
            shows = len(seen.shows)
            self.assertEqual(shows, 0, "Pro の工程の絵をなぞって見せた（道具で描く）")
            out = ImageChops.invert(stages(w.canvas.size_px())[1])
            path = self.d / "out.png"
            out.save(path)
            self.assertTrue(w.put_result(str(path), "加工"))
            self.assert_ended(player, shows, seen, "加工の結果")
        self.assert_canvas_is(out, "加工の結果")

    def test_effect_ends_the_old_brush(self):
        w = self.w
        with Watch(w) as seen:
            player = self.brush_running()
            shows = len(seen.shows)
            base = flat(w)
            out = base.copy()
            ImageDraw.Draw(out).rectangle((30, 40, 66, 90), fill=(250, 240, 120))
            self.assertIsNotNone(w._place_finished("air_haze", base, out))
            self.assert_ended(player, shows, seen, "エフェクトの結果")
        self.assert_canvas_is(out, "エフェクトの結果")

    def test_menu_tool_ends_the_old_brush(self):
        from PySide6.QtWidgets import QMenu

        from atelier.ai import fix_menu
        w = self.w
        with Watch(w) as seen:
            player = self.brush_running()
            shows = len(seen.shows)
            cw, ch = w.canvas.size_px()
            shape = QPainterPath()
            shape.addEllipse(QRectF(cw * 0.2, ch * 0.15, cw * 0.6, ch * 0.7))
            w.canvas.redpen.add_shape(shape)
            menu = QMenu()
            fix_menu.fill_tools(w, menu)
            layers = len(w.canvas.layers)
            next(a for a in menu.actions() if a.text() == "囲んだ物を消す").trigger()
            self.assertEqual(len(w.canvas.layers), layers + 1, "囲んだ物を消した結果が置かれていない")
            self.assert_ended(player, shows, seen, "囲んだ物を消した結果")

    def test_transparent_ends_the_old_brush(self):
        w = self.w
        c = w.canvas

        def cut(path):
            im = Image.open(path).convert("RGBA")
            im.putalpha(Image.new("L", im.size, 0))
            im.paste(Image.new("RGBA", (40, 60), (200, 120, 90, 255)), (im.width // 2 - 20, im.height // 2 - 30))
            return im
        layers = mock.MagicMock()
        layers.anime_cut.side_effect = cut
        with Watch(w) as seen, mock.patch.dict(sys.modules, {"layers": layers}):
            player = self.brush_running()
            shows = len(seen.shows)
            before = len(c.layers)
            w.make_transparent()
            self.wait(lambda: len(c.layers) > before, "透過の結果が置かれない", 30)
            wait_bg(self.qapp, w)
            self.assert_ended(player, shows, seen, "透過の結果")
        self.assertEqual(center(on_screen(w)), (200, 120, 90))

    def test_result_after_tools_finished_is_plain(self):
        """前の Pro の回の道具が描き終えた所へ置く。置いた結果はそのまま見え、前の回の道具は描き足さない"""
        from tests.test_pro_draw_with_tools import drain
        w = self.w
        with Watch(w) as seen:
            queue = self.brush_running()
            drain(w)
            self.assertFalse(queue.active())
            shows = len(seen.shows)
            out = ImageChops.invert(stages(w.canvas.size_px())[1])
            path = self.d / "out.png"
            out.save(path)
            self.assertTrue(w.put_result(str(path), "加工"))
            self.assert_ended(queue, shows, seen, "道具が描き終えた所への加工の結果")
        self.assert_canvas_is(out, "道具が描き終えた所への加工の結果")

    def test_ai_mode_draw_ends_the_old_brush(self):
        """前の回の筆が動いている間に AI モードで描く。途中の絵が届いたら前の筆を終わらせ、途中の絵は出さず、結果はそのまま出る"""
        w = self.w
        with Watch(w) as seen:
            player = self.brush_running()
            shows = len(seen.shows)
            self.start()
            self.wait(lambda: not player.active(), "AI モードの途中の絵が届いても、前の回の道具が描いたまま")
            self.assertFalse(overlay_on(w), "前の回の重ね絵か、AI モードの途中の絵が、キャンバスに残っている")
            self.painter.gate.set()
            wait_idle(self.qapp, w, 120)
            wait_bg(self.qapp, w)
            self.assert_ended(player, shows, seen, "AI モードで描いた絵")
        self.assertEqual(self.failed, [])
        self.assert_canvas_is(Image.open(w.images[0]), "AI モードで描いた絵")


def hands_on_figure():
    """偽の手の検品。初めの 2 回だけ「指が 6 本」を、絵の主役の上（真ん中）の枠で返し、そのあとは崩れを返さない。
    tests.test_phases の HAND の枠（左上の 10〜30 画素）は、窓で描く大きさの絵では主役に重ならない。
    土台・ラフ画・アタリを 1 回ずつ描く流れでは、その崩れがアタリまで届き、アタリの直しが主役に重ならない枠を
    誤検出として直さずに残すので、回が検品を通らず、結果をキャンバスに置く所（この試験が見る所）まで行かなかった"""
    calls = {"n": 0}

    def hands(image, prompt):
        calls["n"] += 1
        if calls["n"] > 2:
            return dict(TP.CLEAN_HAND)
        w, h = image.size
        box = [int(w * 0.4), int(h * 0.4), int(w * 0.6), int(h * 0.6)]
        return {"readable": True, "bad": ["手 1: 指が 6 本"], "hands": [{"box": box, "bad": ["指が 6 本"], "seen": True}],
                "feet": [], "faces": []}
    return hands


class ProModeTest(Base):
    """(d) Pro モードで描く回は、今までどおり工程の絵とその回の結果を筆で見せる。
    その回の最中・あとに置く加工の結果は、筆を通さない"""
    painter_class = LE.GatePhasePainter

    def test_phase_pictures_draw_and_only_approved_result_replays(self):
        from atelier.ai import phase_tools as pt
        from atelier.ai import phases
        from atelier.app.settings import PRECISE
        w = self.w
        self.way(PRECISE)
        from tests.legacy_sketch_case import start_legacy_sketch
        legacy = start_legacy_sketch()
        legacy.start()
        self.addCleanup(legacy.stop)
        self.assertEqual(self.studio.way, "phases")
        C, _ = TP.checks(False)
        patches = [mock.patch.object(w, "_keep_original", lambda x: x),
                   mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0})]
        patches += [mock.patch.object(phases.Checks, k, staticmethod(getattr(C, k))) for k in ("request", "body", "points", "pose")]
        # 手の崩れは、主役の上の枠で返す（アタリで囲みの中を直して消える。回が検品を通り、結果を置く所まで進む）
        patches += [mock.patch.object(phases.Checks, "hands", staticmethod(hands_on_figure()))]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        extra = self.d / "extra.png"
        with Watch(w) as seen:
            self.start()   # 工程に分けて描き始め、初めの 1 回を描く所で待っている
            self.assertIsNotNone(self.studio.last_phase_keep, "工程に分けて描き始めていない")
            with self.subTest("Pro モードで描いている最中に置いた加工の結果は、筆を通さない"):
                ImageChops.invert(flat(w)).save(extra)
                self.assertTrue(w.put_result(str(extra), "加工"))
                self.assert_plain(seen, "Pro モードで描いている最中に置いた加工の結果")
            player = getattr(w, "_phase_player", None)
            if player is not None:
                player.finish()   # 上の確かめが落ちた版でも、ここから先は同じ形（筆が止まった所）から見る
            seen.clear()
            self.painter.gate.set()
            end = time.time() + 600
            while w.thread is not None and time.time() < end:
                self.pump(50)
            self.assertIsNone(w.thread, "Pro モードの回が終わらない")
            wait_bg(self.qapp, w)
            self.assertEqual(self.failed, [])
            self.assertEqual([r["phase"] for r in self.studio.last_phases], phases.NAMES)   # 全部の工程が終わった
            # 工程の絵（線画から先）は手本としてだけ使い、道具で工程のレイヤーに描く（出来た絵を筆の形で写して見せない）
            self.assertNotIn(("ほか", False), seen.shows, "Pro モードの工程の絵を、出来た絵を写す筆で見せた")
            queue = getattr(w, "_pro_tool_queue", None)
            self.assertTrue(queue is not None and any(r["strokes"] for r in queue.log), "Pro モードの工程を道具で描いていない")
            # Only an approved result can use the existing terminal replay.
            # A review snapshot is not a second painting instruction.
            player = w._phase_player
            if self.studio.last_passed:
                # その回の結果も筆で見せる。置いた直後は筆が動いていて、出来た絵はまだ重ね絵の下にある
                self.assertIn(("結果", False), seen.shows, "Pro モードの回の結果を筆で見せていない")
                self.assertEqual(seen.put, [(PRO_FINAL, False, True)])
                # 見せ終えたら、置いてある絵がそのまま見える
                player.timer.setInterval(1)
                self.wait(lambda: not player.active(), "筆の見せ方が終わらない", 300)
                self.pump(30)
                self.assertFalse(overlay_on(w))
                self.assertIsNotNone(seen.last_result_stroke, "結果をレイヤーに描いていません")
                self.assertEqual(flat(w).convert("RGB").tobytes(), seen.last_result_stroke,
                                 "最後の筆跡を表示後に別の絵へ差し替えました")
            else:
                self.assertNotIn(("結果", False), seen.shows)
                self.assertFalse(any(kind == PRO_FINAL for kind, _overlay, _active in seen.put))
                self.assertFalse(player.active())
                self.assertFalse(overlay_on(w))
                self.assertIsNone(seen.last_result_stroke)
            seen.clear()
            with self.subTest("Pro モードの回のあとに置いた加工の結果は、筆を通さない（描き手に前の回の工程の記録が残っていても）"):
                ImageChops.invert(flat(w)).save(extra)
                self.assertTrue(w.put_result(str(extra), "加工"))
                self.assert_plain(seen, "Pro モードの回のあとに置いた加工の結果")
            player.finish()
        self.assertEqual(len(w.batch), 1)
        if self.studio.last_passed:
            self.assertEqual(w.images, w.batch)
        else:
            self.assertEqual(w.images, [])
            self.assertEqual(Path(w.batch[0]).name, "review-preview.png")
        self.assert_idle()

    def test_first_of_two_pictures_is_shown_by_the_brush_after_the_next_one_has_started(self):
        """枚数が 2 枚の Pro モードの回。1 枚目を置く知らせが画面に届く前に、裏の糸が 2 枚目を描き始めて
        描き手の工程の記録を戻していても、1 枚目の結果は筆で見せる（同じ回は Pro モードで描いている回のまま）。
        描き手の記録だけで決めると、2 枚目の言葉を作っている間（記録が空の間）に置いた 1 枚目が、筆を通らずに出た"""
        from atelier.ai import phase_tools as pt
        from atelier.ai import phases
        from atelier.app.settings import PRECISE
        w = self.w
        self.way(PRECISE)
        from tests.legacy_sketch_case import start_legacy_sketch
        legacy = start_legacy_sketch()
        legacy.start()
        self.addCleanup(legacy.stop)
        w.ai_panel.set_count(2)
        self.addCleanup(w.ai_panel.set_count, 1)
        C, _ = TP.checks(False)
        patches = [mock.patch.object(w, "_keep_original", lambda x: x),
                   mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0})]
        patches += [mock.patch.object(phases.Checks, k, staticmethod(getattr(C, k))) for k in ("body", "points", "pose")]
        patches += [mock.patch.object(phases.Checks, "request", staticmethod(
            lambda _im, _prompt: {"readable": True, "missing": [], "extra": [], "people": [], "body": []}))]
        patches += [mock.patch.object(phases.Checks, "hands", staticmethod(lambda _im, _prompt: dict(TP.CLEAN_HAND)))]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        # 2 枚目を描き始めて工程の記録を戻した所で、裏の糸を待たせる（本物では、ここで頼みを描く言葉に直している）
        reset = self.studio._reset_draw_record
        resets, second, release = [], threading.Event(), threading.Event()
        self.addCleanup(release.set)

        def held():
            reset()
            resets.append(1)
            if len(resets) == 2:
                second.set()
                release.wait(300)
        self.studio._reset_draw_record = held
        self.addCleanup(lambda: self.studio.__dict__.pop("_reset_draw_record", None))
        with Watch(w) as seen:
            self.start()
            seen.clear()
            # 工程を画面で描く間も、完成の知らせだけは置く前で待たせる。
            completed = []
            job = w.job
            job.one.disconnect(w.on_one)
            job.one.connect(lambda prompt, path: completed.append((prompt, path)), Qt.DirectConnection)
            self.painter.gate.set()
            self.wait(lambda: second.is_set() and completed, "2 枚目を描き始めない", 600)
            self.assertIsNone(self.studio.last_phase_keep)
            self.assertIsNone(self.studio.last_phases)
            self.assertEqual(w.images, [], "1 枚目がもう置かれている")
            job.one.disconnect()
            job.one.connect(w.on_one)
            w.on_one(*completed[0])
            self.wait(lambda: len(w.images) == 1, "1 枚目が置かれない")
            # 工程は筆でレイヤーに描き終えている。描き終わりの絵で描き直さない（まとめて絵が出てきた）ので、置いたあとに筆は動かない
            self.assertEqual(seen.put, [(PRO_FINAL, False, False)], "1 枚目を置くときに、描き終わりの絵を筆で出し直した")
            self.assertEqual([(k, keep) for k, keep in seen.shows if k == "結果"], [])
            release.set()
            end = time.time() + 600
            while w.thread is not None and time.time() < end:
                self.pump(50)
            self.assertIsNone(w.thread, "Pro モードの回が終わらない")
            wait_bg(self.qapp, w)
            self.assertEqual(self.failed, [])
            self.assertEqual(len(w.images), 2)
            self.assertEqual([name for name, _ov, _br in seen.put], [PRO_FINAL])   # 2 枚目は履歴に入るだけ
            player = w._phase_player
            player.timer.setInterval(1)
            self.wait(lambda: not player.active(), "筆の見せ方が終わらない", 300)
            self.pump(30)
            self.assertFalse(overlay_on(w))
        self.assert_idle()


if __name__ == "__main__":
    unittest.main()
