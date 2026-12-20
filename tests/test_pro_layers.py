"""Pro モードの 1 枚を、人の描き方と同じレイヤー（下から 紙・構図ラフ・アタリ・線画・清書・塗り）で描く（利用者の決まり、2026-12-05）。

本物の窓（offscreen の Window）に、phases.draw が渡すのと同じ印の付いた工程の絵を順に流し、数で確かめる:
- レイヤーの名前と順。紙は前の絵があるキャンバスにだけ足す。新規レイヤーは一番上に足し、名前に工程の番号を入れない
- 各時点の不透明度と表示（アタリで構図ラフ 0.4、線画でアタリ 0.4・構図ラフ 0.15、色で構図ラフとアタリを隠す）
- 線のレイヤーは線だけ（透明な画素が大半。前は白い紙ごとの不透明な絵で塗っていた）
- 色の工程で見えている絵（canvas.flatten）は工程の絵と同じ（差の平均 1 未満）
- 同じ種類の絵でレイヤーが増えない。描き終わりは Pro のレイヤーを残して前の絵を置き換え、元に戻すで戻る
- 工程の絵が届くたびに筆（brush_reveal.Player）のこまが 1 つ以上進む。筆が動かせないときは黙らずに知らせる
"""
import os
import sys
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from atelier.ai import phases  # noqa: E402
from atelier.paint import pro_layers as pro  # noqa: E402

import importlib.util  # noqa: E402
HAVE_SCIPY = importlib.util.find_spec("scipy") is not None   # 筆の運び（brush_reveal.Plan）は scipy で作る

W, H = 128, 192


def lines(width: int, gray: int) -> Image.Image:
    im = Image.new("RGB", (W, H), "white")
    g = ImageDraw.Draw(im)
    g.ellipse([20, 15, 108, 100], outline=(gray,) * 3, width=width)
    g.rectangle([35, 100, 93, 180], outline=(gray,) * 3, width=width)
    return im


def colored(k: int) -> Image.Image:
    im = Image.new("RGB", (W, H), "white")
    g = ImageDraw.Draw(im)
    g.ellipse([20, 15, 108, 100], fill=(240, 200 - 20 * k, 170), outline=(20, 20, 20), width=2)
    g.rectangle([35, 100, 93, 180], fill=(60 + 30 * k, 90, 200), outline=(20, 20, 20), width=2)
    return im


LAYER = {"構図ラフ": "構図ラフ", "アタリ": "アタリ", "線画": "線画", "線の仕上げ": "線画", "清書": "清書"}   # phases.layer_of と同じ（印は phases.py が付ける）
SEQ = [("構図ラフ", lines(2, 150)), ("アタリ", lines(2, 90)), ("線画", lines(3, 20)), ("線画", lines(4, 10)),
       ("下塗り", colored(0)), ("影", colored(1)), ("仕上げ", colored(2))]


def mad(a: Image.Image, b: Image.Image) -> float:
    x = np.asarray(a.convert("RGB").resize(b.size), np.float32)
    return float(np.abs(x - np.asarray(b.convert("RGB"), np.float32)).mean())


class ProLayersWindowTest(unittest.TestCase):
    def setUp(self):
        from atelier.ai.engine import Studio
        from atelier.app.main_window import Window
        from tests.test_draw import FakePainter, FakeWords
        from tests.test_editing import app
        self.qapp = app()
        self.d = Path(self.enterContext(TemporaryDirectory()))
        self.w = Window(Studio(FakeWords(), FakePainter(), self.d))
        self.w.tour_first = lambda *a, **k: False
        # この試験は筆（brush_reveal.Player）で工程を見せる経路を測る。Pro の既定は道具で描く経路（pro_tool_draw）で、
        # そちらは test_pro_draw_with_tools が測る。ここでは前の見せ方に切り替えて、レイヤーの決まりと筆の経路を確かめる
        self.w.PRO_TOOL_DRAW = False
        self.w.resize(1100, 760)
        self.w.show()
        self.qapp.processEvents()
        self.said = []
        real_say = self.w.say
        self.w.say = lambda text, *a, **k: (self.said.append(str(text)), real_say(text, *a, **k))[1]
        self.addCleanup(self._close)

    def _close(self):
        pl = getattr(self.w, "_phase_player", None)
        if pl is not None:
            pl.finish()
        self.w.thread = None
        self.w.dirty = False
        self.w.close()

    def flat(self) -> Image.Image:
        from atelier.app.window.image_convert import qimage_to_pil
        return qimage_to_pil(self.w.canvas.flatten())

    def layer(self, name):
        return next((l for l in self.w.canvas.layers if l.name == name), None)

    def state(self):
        return [(l.name, round(l.opacity, 2), l.visible) for l in self.w.canvas.layers]

    def send(self, phase, img, k, frames=None):
        """工程の絵を 1 枚、描いている途中の窓に渡す（Job の preview と同じ入口）。筆のこまが 1 つ進むまで待ってから見せ終える"""
        img = img.copy()
        img.info[phases.PHASE_TAG] = {"phase": phase, "no": k, "need": len(SEQ), "total": k, "layer": LAYER.get(phase, "塗り")}
        count = {"n": 0}
        # 筆のこま: タイマーの 1 回の進みのうち、運び（plan か replay）がある間の物を数える。途中の絵はキャンバスに
        # 重ねないので、見せた絵ではなく筆の進みを数える。Player._tick を差し替えると、タイマーは作った時の関数を
        # 持ち続けるので、初めの send で作った Player の数えだけが進み、後の工程は 0 になった。タイマーに直に数えをつなぐ
        player = self.w._player()

        def counting():
            if player.plan is not None or player._replay is not None:
                count["n"] += 1
        player.timer.timeout.connect(counting)
        self.w.thread = object()   # 描いている間だけ受け取る
        try:
            self.w.show_preview(img)
            t = time.time()
            while time.time() - t < 20 and count["n"] < 2 and player.active():
                self.qapp.processEvents()
                time.sleep(0.005)
        finally:
            player.timer.timeout.disconnect(counting)
        self.w._phase_player.finish()
        self.qapp.processEvents()
        if frames is not None:
            frames[f"{k}:{phase}"] = count["n"]
        return img

    def test_live_atari_draws_into_the_layer_without_showing_the_reference(self):
        from atelier.paint.stroke_render import render

        w = self.w
        w.canvas.new_canvas(W, H)
        w.thread = object()
        stroke = {"tool": "color_pencil", "color": (40, 70, 190), "width": 5.0, "what": "アタリ",
                  "points": [(12, 22, 1.0), (92, 22, 1.0)]}
        guide = render([stroke], (W, H))
        ImageDraw.Draw(guide).rectangle((40, 56, 60, 70), fill="red")
        guide.info[phases.PHASE_TAG] = {"phase": "アタリ", "layer": "アタリ", "tool": "color_pencil",
                                      "strokes": [stroke], "draw_on_layer": True}
        visible_during_refresh = []
        refresh = w._refresh_layers

        def inspect_refresh():
            layer = self.layer("アタリ")
            if layer is not None:
                visible_during_refresh.append(layer.image.pixelColor(50, 60).alpha())
            refresh()

        with mock.patch.object(w, "_refresh_layers", side_effect=inspect_refresh):
            w.show_preview(guide)
        self.assertEqual(visible_during_refresh, [0])
        layer = self.layer("アタリ")
        self.assertIsNotNone(layer)
        self.assertEqual(layer.image.pixelColor(15, 22).alpha(), 0)
        for _ in range(150):
            if not w._phase_player.active():
                break
            w._phase_player._tick()
        self.assertFalse(w._phase_player.active())
        self.assertGreater(layer.image.pixelColor(15, 22).alpha(), 0)
        self.assertEqual(layer.image.pixelColor(50, 60).alpha(), 0)

    def _reopen_latest_library_work(self):
        from PySide6.QtCore import Qt
        w = self.w
        path = w.library.items[0]["path"]
        works = w.library_panel.works
        item = next(works.item(i) for i in range(works.count()) if works.item(i).data(Qt.UserRole + 1) == path)
        w.library_panel.place_item(item)   # キャンバスに置く（ダブルクリックは見る窓）
        self.qapp.processEvents()
        self.assertEqual(w.source_path, path)
        return self.flat().convert("RGB")

    def test_stop_during_atari_keeps_visible_work_outside_the_library(self):
        import json
        from PySide6.QtCore import QThread
        from atelier.ai.engine import STOP
        from atelier.paint.stroke_render import render

        w = self.w
        w.settings.set("result_place", "上のレイヤー")
        w.pin_action.setChecked(False)
        w.canvas.new_canvas(W, H)
        self.send("構図ラフ", lines(2, 150), 1)
        w.thread = QThread(w)
        self.addCleanup(STOP.clear)
        w.job_kind = "draw"
        w.job_studio = w.studio
        w._worker = None
        atari = {"tool": "color_pencil", "color": (40, 70, 190), "width": 5.0, "what": "アタリ",
                 "points": [(12, 22, 1.0), (92, 22, 1.0)]}
        calc = render([atari], (W, H))
        calc.info[phases.PHASE_TAG] = {"phase": "アタリ", "layer": "アタリ", "tool": "color_pencil",
                                      "strokes": [atari], "draw_on_layer": True}
        w.show_preview(calc)
        player = w._phase_player
        for _ in range(5):
            player._tick()
        self.assertTrue(player.active())
        before_stop = self.flat().convert("RGB")
        self.assertNotEqual(before_stop.tobytes(), calc.convert("RGB").tobytes())
        keep = self.d / "phase-stop"
        keep.mkdir()
        path = keep / "atari.png"
        calc.save(path)
        (keep / "progress.json").write_text(json.dumps(
            {"state": "running", "phase": "アタリ", "no": 2, "total": 2, "need": 9,
             "images": [str(path)], "names": ["アタリ"], "image": str(path)}), encoding="utf-8")
        original_count = len(w.library.items)
        w.studio.last_phase_keep = keep
        w.stop()
        visible = self.flat().convert("RGB")
        self.assertEqual(visible.tobytes(), before_stop.tobytes())
        self.assertEqual(len(w.library.items), original_count)
        with Image.open(keep / "stopped-preview.png") as preview:
            self.assertEqual(preview.convert("RGB").tobytes(), visible.tobytes(),
                             "作品ではなく、作業用の控えに停止後と同じ絵を保存する")

    def test_completed_result_reopens_same_image_from_library(self):
        path = self._ended_with(colored(3), verdict=True)
        self.w.thread = None
        self.assertEqual(self.w.library.items[0]["path"], str(path))
        visible = self.flat().convert("RGB")
        self.assertEqual(self._reopen_latest_library_work().tobytes(), visible.tobytes())

    def test_live_highlight_adds_pigment_to_existing_color_layer(self):
        from atelier.paint.stroke_render import render

        w = self.w
        w.canvas.new_canvas(W, H)
        w.thread = object()
        base = Image.new("RGB", (W, H), "#943b32")
        w._pro_put(base, "塗り")
        stroke = {"tool": "brush", "color": (255, 246, 225), "width": 8.0, "what": "ハイライト",
                  "points": [(22, 32, 1.0), (42, 32, 1.0)]}
        candidate = render([stroke], (W, H), paper=base)
        candidate.putpixel((80, 80), (0, 255, 0))
        candidate.info[phases.PHASE_TAG] = {"phase": "ハイライト", "layer": "塗り", "tool": "brush",
                                          "strokes": [stroke], "draw_on_layer": True}
        w.show_preview(candidate)
        self.assertEqual(self.flat().getpixel((32, 32)), base.getpixel((32, 32)))
        for _ in range(150):
            if not w._phase_player.active():
                break
            w._phase_player._tick()
        self.assertFalse(w._phase_player.active())
        self.assertGreater(self.flat().getpixel((32, 32))[1], base.getpixel((32, 32))[1] + 30)
        self.assertEqual(self.flat().getpixel((80, 80)), base.getpixel((80, 80)))
        self.assertEqual([layer.name for layer in w.canvas.layers].count("塗り"), 1)

    def test_completed_pro_work_keeps_only_editable_layers(self):
        self.send("下塗り", colored(0), 1)
        path = self.d / "下塗り.png"
        colored(0).save(path)
        self.w.job_kind = "draw"
        self.w.studio.last_phases = [
            {"phase": "下塗り", "image": str(path), "seconds": 1, "fixed": False, "found": []},
        ]
        before = self.state()

        self.w._put_phases(also=(str(path), "検品を通っていない絵"))

        self.assertEqual(self.state(), before)
        # 確かめは裏で行う。直しの要らなかった工程の検品の結果は会話に流さない
        self.assertFalse(any("下塗り" in line for line in self.said), self.said)

    def test_phases_go_to_their_own_layers(self):
        """白いだけのキャンバス: 紙は足さず、構図ラフ・アタリ・線画・塗りが別のレイヤーになり、白で塗らない"""
        w = self.w
        base = [l.name for l in w.canvas.layers]
        undo0 = len(w.canvas.undo_stack)
        frames, seen = {}, {}
        for k, (phase, img) in enumerate(SEQ, 1):
            self.send(phase, img, k, frames)
            seen[f"{k}:{phase}"] = (self.state(), self.flat(), img)
        names = lambda st: [n for n, _o, _v in st]   # noqa: E731
        # 1. ラフ画: 新規レイヤー「ラフ画」を一番上に足す（紙は足さない。工程の番号を名前に入れない）
        st = seen["1:構図ラフ"][0]
        self.assertEqual(names(st), base + ["構図ラフ"], st)
        # 2. アタリ: ラフ画の不透明度を 0.4 に下げ、新規レイヤー「アタリ」
        st = seen["2:アタリ"][0]
        self.assertEqual(st[len(base):], [("構図ラフ", 0.4, True), ("アタリ", 1.0, True)], st)
        # 3. 線画: アタリ 0.4、ラフ画 0.15、新規レイヤー「線画」。2 枚目の線画ではレイヤーを増やさない
        for key in ("3:線画", "4:線画"):
            st = seen[key][0]
            self.assertEqual(st[len(base):], [("構図ラフ", 0.15, True), ("アタリ", 0.4, True), ("線画", 1.0, True)], (key, st))
        # 4. 色: ラフ画とアタリを隠し（消さない）、新規レイヤー「塗り」。影・仕上げでは増やさない
        for key in ("5:下塗り", "6:影", "7:仕上げ"):
            st = seen[key][0]
            self.assertEqual(st[len(base):], [("構図ラフ", 0.15, False), ("アタリ", 0.4, False), ("線画", 1.0, True), ("塗り", 1.0, True)],
                             (key, st))
        # 5. 色の工程では、見えている絵は工程の絵と同じ。ただし工程の絵の主線（暗い細い線）は塗りに描かない
        #    （線は線画・清書のレイヤーの物。0.1.355 の B-219 で layer_target が塗りの手本から線を除く）。
        #    主線の所は、周りの面の色で埋まり、暗い線が塗りから現れないことを確かめる
        for key in ("5:下塗り", "6:影", "7:仕上げ"):
            _st, shown, img = seen[key]
            ink = np.asarray(img.convert("L")) < 60
            a = np.asarray(shown.convert("RGB"), np.float32)
            b = np.asarray(img.convert("RGB"), np.float32)
            self.assertLess(float(np.abs(a - b)[~ink].mean()), 1.0, key)
            self.assertGreater(float(np.asarray(shown.convert("L"))[ink].mean()), 120.0,
                               f"{key}: 塗りから工程の絵の主線が現れた")
        # 6. 線画の時点の見えている絵も線画の絵に近い（薄いラフ・アタリが透ける分だけ違う）
        self.assertLess(mad(seen["4:線画"][1], SEQ[3][1]), 2.0)
        # 7. 線のレイヤーは線だけ: 透明な画素が大半で、不透明な所は線の暗い所
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        for name in ("構図ラフ", "アタリ", "線画"):
            rgba = qimage_to_pil_rgba(self.layer(name).image)
            self.assertGreater(pro.transparent_share(rgba), 0.8, name)
            a = np.asarray(rgba)
            inked = a[..., 3] > 0   # 鉛筆の薄い線は半透明になる（暗さを不透明度に移す）
            self.assertTrue(inked.any(), f"{name} に線が無い")
            self.assertLess(float(a[inked][:, :3].mean()), 160.0, f"{name} の線の所が白い")
        # 8. 「塗り」は下の見え方と違う所だけ（白い紙の所は透明のまま）
        paint = qimage_to_pil_rgba(self.layer("塗り").image)
        self.assertGreater(pro.transparent_share(paint), 0.2)
        self.assertEqual(paint.getpixel((2, 2))[3], 0)
        # 9. 元に戻す 1 回で Pro のレイヤーは全部消え、前の大きさのキャンバスに戻る
        self.assertEqual(len(w.canvas.undo_stack) - undo0, 1)
        w.canvas.undo()
        self.assertEqual([l.name for l in w.canvas.layers], base)
        # 10. 筆: 工程の絵が届くたびに、こまが 1 つ以上進む（線画・塗りでも）
        if HAVE_SCIPY:
            self.assertTrue(all(n >= 1 for n in frames.values()), frames)

    def test_paper_on_prior_picture_and_final_replaces_it(self):
        """前の絵があるキャンバス: 白い紙を足してから描き、描き終わりは Pro のレイヤーを残して前の絵を置き換える（元に戻す 1 回で描く前に戻る）"""
        from PySide6.QtGui import QColor
        w = self.w
        w.canvas.new_canvas(150, 150)
        w.canvas.layers[1].image.fill(QColor(200, 30, 30))
        w.canvas.rebuild()
        before = [(l.name, l.visible) for l in w.canvas.layers]
        for k, (phase, img) in enumerate(SEQ, 1):
            self.send(phase, img, k)
            if k == 1:
                self.assertEqual([l.name for l in w.canvas.layers], [n for n, _v in before] + ["紙", "構図ラフ"])
        self.assertEqual([(l.name, l.visible) for l in w.canvas.layers[:2]], before)   # 前の絵には触らない
        # 紙の上なので、前の赤い絵は見えない（見えている絵は縦横比を保って収めた工程の絵）
        shown = np.asarray(self.flat(), np.float32)
        self.assertLess(float(shown[..., 0].mean() - shown[..., 1].mean()), 60.0)
        final = colored(3)
        path = self.d / "final.png"
        final.save(path)
        w.thread = None
        w.job_kind = "draw"
        w.mode.setCurrentIndex(0)
        w.place(str(path))
        w._phase_player.finish()
        self.assertEqual(self.state(), [("紙", 1.0, True), ("構図ラフ", 0.15, False), ("アタリ", 0.4, False), ("線画", 1.0, True),
                                        ("塗り", 1.0, True)])
        self.assertEqual(w.canvas.size_px(), final.size)
        self.assertLess(mad(self.flat(), final), 1.0)   # 見えている絵は最後の絵と同じ
        self.assertEqual(w.canvas.layers[w.canvas.current].name, "塗り")
        w.canvas.undo()   # 1 回で描き始める前に戻る（置き換えは初めの 1 枚の 1 手にまとめる。_merge_pro_undo）
        self.assertEqual([(l.name, l.visible) for l in w.canvas.layers], before)
        w.canvas.redo()   # やり直すで描いた絵に戻る
        self.assertIn("塗り", [l.name for l in w.canvas.layers])
        self.assertLess(mad(self.flat(), final), 1.0)

    def test_line_art_ending_keeps_lines_only(self):
        """線画で終わる頼み: 塗りを作らず、線画のレイヤーを最後の線にし、構図ラフとアタリを隠す。見えている絵は最後の絵と同じ"""
        w = self.w
        for k, (phase, img) in enumerate(SEQ[:3], 1):
            self.send(phase, img, k)
        self.send("線の仕上げ", lines(5, 0), 4)
        self.assertEqual([l.name for l in w.canvas.layers][-3:], ["構図ラフ", "アタリ", "線画"])
        final = lines(5, 0)
        path = self.d / "line.png"
        final.save(path)
        w.thread = None
        w.job_kind = "draw"
        w.mode.setCurrentIndex(0)
        w.place(str(path))
        w._phase_player.finish()
        self.assertEqual(self.state(), [("紙", 1.0, True), ("構図ラフ", 0.15, False), ("アタリ", 0.4, False), ("線画", 1.0, True)])
        self.assertLess(mad(self.flat(), final), 1.0)

    def test_pencil_layers_have_no_color(self):
        """構図ラフのレイヤーは鉛筆の線だけ。色の付いた絵が届いても色を捨てて明るさだけにする。
        アタリは色鉛筆の線なので色を残す（2026-12-05 の設計。前はアタリも鉛筆として色を捨てていた）"""
        self.send("構図ラフ", colored(0), 1)
        self.send("アタリ", colored(1), 2)
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        spreads = {}
        for name in ("構図ラフ", "アタリ"):
            a = np.asarray(qimage_to_pil_rgba(self.layer(name).image)).astype(np.int16)
            inked = a[..., 3] > 0
            self.assertTrue(inked.any(), name)
            spreads[name] = (a[..., :3].max(axis=2) - a[..., :3].min(axis=2))[inked]
        self.assertLessEqual(int(spreads["構図ラフ"].max()), 2, "構図ラフのレイヤーに色がある")
        self.assertGreater(int((spreads["アタリ"] > 60).sum()), 100, "アタリのレイヤーの色が消えている")

    def test_saved_work_file_keeps_the_layers(self):
        """作業ファイルに保存して開き直しても、Pro のレイヤーの名前・不透明度・表示が残る"""
        from atelier.files import project_file as project
        w = self.w
        for k, (phase, img) in enumerate(SEQ[:5], 1):
            self.send(phase, img, k)
        want = self.state()
        path = self.d / "work.atelier"
        project.save(w.canvas, path)
        w.canvas.new_canvas(32, 32)
        project.load(w.canvas, path)
        self.assertEqual(self.state(), want)

    def test_stopped_note_names_the_layers(self):
        """止めた・通らなかった回は、Pro のレイヤーを残し（今までの作業用のレイヤーと同じ決まり）、どこにあるかを 1 文で言う"""
        for k, (phase, img) in enumerate(SEQ[:3], 1):
            self.send(phase, img, k)
        note = self.w._work_note()
        self.assertIn("構図ラフ・アタリ・線画", note)
        self.assertIn("元に戻すで消せます", note)

    def test_stop_in_atari_keeps_sketch_layers_and_says_so(self):
        """アタリで止めた回: 止めた所までの絵が構図ラフ・アタリの線だけなら、線画・塗りのレイヤーへ写さない（canvas_image が無い）。
        progress.json が無いときの知らせは「描いた所までのレイヤー（構図ラフ・アタリ）は残しています」で、「元のまま」と言わない"""
        import json
        w = self.w
        for k, (phase, img) in enumerate(SEQ[:2], 1):
            self.send(phase, img, k)
        before = self.state()
        path = self.d / "atari.png"
        SEQ[1][1].save(path)
        keep = self.d / "keep-atari"
        keep.mkdir()
        (keep / "progress.json").write_text(json.dumps(
            {"state": "running", "phase": "アタリ", "step": "アタリ／描く", "no": 2, "total": 2, "need": 9, "left": [],
             "images": [str(path)], "names": ["アタリ"], "image": str(path), "canvas_image": None}, ensure_ascii=False),
            encoding="utf-8")
        w.job_kind, w.job_studio = "draw", w.studio
        w.studio.last_phase_keep = str(keep)
        w.thread = None
        self.assertIsNotNone(w._put_stopped_phases())
        names = [l.name for l in w.canvas.layers]
        for k in ("線画", "塗り"):
            self.assertNotIn(k, names)
        self.assertEqual([x for x in self.state() if x[0] in ("構図ラフ", "アタリ")],
                         [x for x in before if x[0] in ("構図ラフ", "アタリ")])
        told = []
        w.thread = object()
        with mock.patch.object(w, "_halt", return_value=True), \
                mock.patch.object(w, "_put_stopped_phases", return_value=None), \
                mock.patch.object(w.progress_popup, "tell", side_effect=lambda *a: told.append(a)):
            w.stop()
        w.thread = None
        self.assertEqual(told[-1][0], "止めました")
        self.assertIn("描いた所までのレイヤー（構図ラフ・アタリ）", told[-1][1])

    def test_rough_and_atari_follow_the_original_strokes(self):
        from atelier.paint import stroke_render

        def send(layer, tool, color, y):
            strokes = [{"tool": tool, "color": color, "width": 5.0, "what": "輪郭",
                        "points": [(x, y + dy, 0.9), (112, y + dy, 0.9)]}
                       for x, dy in [(16, 0), (8, 28)]]
            img = stroke_render.render(strokes, (W, H))
            self.w.show_phase_work(img, {"layer": layer, "tool": tool, "strokes": strokes})

        self.w.canvas.new_canvas(W, H)
        send("構図ラフ", "pencil", (40, 40, 40), 20)
        send("アタリ", "color_pencil", (180, 40, 40), 80)
        player = self.w._phase_player

        # 筆の途中のコマはキャンバスに重ねない（覗く窓は外した）。画材が順に替わり、描き終わるとレイヤーに入る
        player._tick()
        self.assertFalse(hasattr(self.w.canvas, "overlay"))
        for _ in range(200):
            if player.tool == "color_pencil":
                break
            player._tick()
        self.assertEqual(player.tool, "color_pencil")
        player._tick()
        self.assertFalse(hasattr(self.w.canvas, "overlay"))
        for _ in range(200):
            if not player.active():
                break
            player._tick()
        self.assertFalse(player.active())
        self.assertFalse(hasattr(self.w.canvas, "overlay"))
        self.assertLess(self.flat().getpixel((8, 108))[1], 220)

    def test_job_waits_for_direct_color_before_sending_the_highlight(self):
        from threading import Event, Thread
        from atelier.app.window.jobs import Job
        from atelier.paint.brush_reveal import Player

        w = self.w
        job = Job(w.studio, "猫を描く", 3)
        w.thread, w._worker = object(), job
        w.canvas.new_canvas(W, H)
        job.connect_preview(w)
        returned = Event()
        paint = Image.new("RGB", (W, H), "#943b32")
        paint.info[phases.PHASE_TAG] = {"phase": "下塗り", "layer": "塗り", "tool": "brush", "draw_on_layer": True}

        def send_color():
            job._preview(paint)
            returned.set()

        worker = Thread(target=send_color, daemon=True)
        worker.start()
        try:
            end = time.monotonic() + 3
            while self.layer("塗り") is None and time.monotonic() < end:
                self.qapp.processEvents()
                time.sleep(0.001)
            self.assertIsNotNone(self.layer("塗り"))
            self.assertTrue(w._phase_player.active())
            self.assertFalse(returned.is_set())
            # Manual finish interrupts; a successful receipt requires natural replay.
            end = time.monotonic() + 10
            with mock.patch.object(Player, "PHASE_RATE", 20.0):
                while not returned.is_set() and time.monotonic() < end:
                    self.qapp.processEvents()
                    time.sleep(0.001)
            self.assertTrue(returned.is_set())
        finally:
            w.thread = None
            worker.join(timeout=0.1)

    def test_job_draws_rough_atari_and_ink_in_order(self):
        from threading import Event, Thread
        from atelier.app.window.jobs import Job
        from atelier.paint import stroke_render

        job = Job(self.w.studio, "猫を描く", 3)
        self.w.thread = object()
        self.w._worker = job
        self.w.canvas.new_canvas(W, H)
        job.connect_preview(self.w)
        sent = []
        complete = Event()

        def run():
            for layer, tool, color, y in (("構図ラフ", "pencil", (40, 40, 40), 20),
                                           ("アタリ", "color_pencil", (180, 40, 40), 80)):
                strokes = [{"tool": tool, "color": color, "width": 5.0, "what": "輪郭",
                            "points": [(12, y, 0.9), (112, y, 0.9)]}]
                img = stroke_render.render(strokes, (W, H))
                img.info[phases.PHASE_TAG] = {"layer": layer, "tool": tool, "strokes": strokes}
                job._preview(img)
                sent.append(layer)
            ink = Image.new("RGB", (W, H), "white")
            ImageDraw.Draw(ink).line((12, 130, 112, 130), fill="black", width=5)
            ink.info[phases.PHASE_TAG] = {"layer": "線画", "tool": "pen"}
            job._preview(ink)
            sent.append("線画")
            complete.set()

        def wait_for(ready):
            end = time.monotonic() + 3
            while not ready() and time.monotonic() < end:
                self.qapp.processEvents()
                time.sleep(0.001)
            self.assertTrue(ready())

        worker = Thread(target=run, daemon=True)
        worker.start()
        try:
            wait_for(lambda: self.layer("構図ラフ") is not None)
            player = self.w._phase_player
            self.assertTrue(player.active())
            self.assertEqual(sent, [])
            self.assertIsNone(self.layer("アタリ"))
            player.finish()
            wait_for(lambda: self.layer("アタリ") is not None)
            self.assertEqual(sent, ["構図ラフ"])
            self.assertTrue(player.active())
            self.assertLess(self.flat().getpixel((20, 20))[1], 255)
            self.assertIsNone(self.layer("線画"))
            player.finish()
            wait_for(lambda: self.layer("線画") is not None)
            self.assertEqual(sent, ["構図ラフ", "アタリ"])
            self.assertEqual(player.tool, "pen")
            self.assertTrue(player.active())
            self.assertFalse(hasattr(self.w.canvas, "overlay"))   # 途中の絵はキャンバスに重ねない
            wait_for(lambda: player.plan is not None)
            self.assertTrue(player.plan.strokes)
            player.finish()
            wait_for(complete.is_set)
            self.assertEqual(sent, ["構図ラフ", "アタリ", "線画"])
            self.assertLess(self.flat().getpixel((20, 130))[1], 20)
            clean = Image.new("RGB", (W, H), "white")
            ImageDraw.Draw(clean).line((12, 133, 112, 133), fill="black", width=5)
            self.w.show_phase_work(clean, {"layer": "清書", "tool": "gpen"})
            self.assertFalse(self.layer("アタリ").visible)
            self.assertFalse(self.layer("構図ラフ").visible)
            self.assertFalse(hasattr(self.w.canvas, "overlay"))
            player.finish()
            original = self.flat().tobytes()
            self.w.show_phase_work(Image.new("RGB", (W, H), "blue"), {"layer": "アタリ"})
            self.assertFalse(player.active())
            self.assertEqual(self.flat().tobytes(), original)
        finally:
            self.w.thread = None
            self.w._worker = None
            self.qapp.processEvents()
            worker.join(0.2)

    def test_realistic_paint_hides_ink_without_deleting_it(self):
        w = self.w
        w.canvas.new_canvas(W, H)
        for phase, frame in (("構図ラフ", lines(2, 140)), ("アタリ", lines(2, 100)),
                             ("線画", lines(3, 60)), ("清書", lines(4, 20))):
            w.show_phase_work(frame, {"phase": phase})
            w._phase_player.finish()
        clean = self.layer("清書")
        self.assertTrue(clean.visible)
        paint = Image.new("RGB", (W, H), "white")
        ImageDraw.Draw(paint).rectangle((35, 35, 88, 170), fill=(183, 147, 132))
        w.show_phase_work(paint, {"phase": "下塗り", "keep_ink": False})
        w._phase_player.finish()
        self.assertIs(self.layer("清書"), clean)
        self.assertFalse(clean.visible)
        self.assertFalse(self.layer("線画").visible)
        self.assertEqual(self.flat().tobytes(), paint.tobytes())

    def test_pro_direct_ink_fades_but_keeps_showing_the_colored_construction_layer(self):
        """Pro の筆で線画を描くとき、アタリは隠さず薄くするだけ（隠すと工程の切り替わりで絵が消えて見えた）"""
        w = self.w
        w.canvas.new_canvas(W, H)
        guide = Image.new("RGB", (W, H), "white")
        ImageDraw.Draw(guide).line((12, 85, 105, 85), fill=(18, 53, 211), width=7)
        w.show_phase_work(guide, {"phase": "アタリ", "tool": "color_pencil"})
        w._phase_player.finish()
        saved_guide = self.layer("アタリ")
        self.assertTrue(saved_guide.visible)
        pixels = saved_guide.image.copy()
        w.show_phase_work(lines(4, 20), {"phase": "線画", "tool": "pen", "draw_on_layer": True})
        self.assertIs(self.layer("アタリ"), saved_guide)
        self.assertEqual(saved_guide.image, pixels)
        self.assertTrue(saved_guide.visible)
        self.assertLess(saved_guide.opacity, 1.0)
        self.assertNotEqual(self.flat().getpixel((32, 85)), (255, 255, 255))

    def test_final_does_not_repaint_brushed_layers(self):
        """筆で工程のレイヤーに描いた回は、描き終わりの絵で画素を差し替えず、筆も動かし直さない（まとめて絵が出てきた）"""
        w=self.w
        w.canvas.new_canvas(W,H)
        image=Image.new("RGB",(W,H),"#9f4532")
        path=self.d/"already-painted.png"
        image.save(path)
        w._pro_put(image,"塗り",exact_color=True)
        w._pro_draw_on_layer=True
        layer=self.layer("塗り")
        before=self.flat().tobytes()
        recorder=[]
        player=w._player()
        show=player.show
        def spy(*a,**k):
            write=k["paint_into"]
            def record(frame):
                write(frame)
                recorder.append(self.flat().tobytes())
            k["paint_into"]=record
            return show(*a,**k)
        image2=Image.new("RGB",(W,H),"#2a6f9e")
        path2=self.d/"different-final.png"
        image2.save(path2)
        with mock.patch.object(player,"show",side_effect=spy):
            self.assertTrue(w._put_pro_final(str(path2),replace=False,exact_color=True))
        self.assertFalse(player.active())
        self.assertIs(self.layer("塗り"),layer)
        self.assertEqual(recorder,[])
        self.assertEqual(self.flat().tobytes(),before)

    def test_existing_clean_repair_clears_only_its_transparent_pixels(self):
        from atelier.app.window.image_convert import qimage_to_pil_rgba

        w = self.w
        w.canvas.new_canvas(W, H)
        rough = Image.new("RGB", (W, H), "white")
        ImageDraw.Draw(rough).line((15, 12, 109, 12), fill="gray", width=3)
        w._pro_put(rough, "構図ラフ")
        guide = Image.new("RGB", (W, H), "white")
        ImageDraw.Draw(guide).line((15, 97, 109, 97), fill="#1953d2", width=4)
        w._pro_put(guide, "アタリ")
        ink = Image.new("RGB", (W, H), "white")
        d = ImageDraw.Draw(ink)
        d.line((15, 25, 95, 25), fill="black", width=5)
        d.line((20, 60, 45, 60), fill="black", width=5)
        w._pro_put(ink, "清書")
        layer = self.layer("清書")
        layer.opacity = .63
        saved = qimage_to_pil_rgba(layer.image)
        guide_layer = self.layer("アタリ")
        self.assertFalse(guide_layer.visible)
        guide_pixels = guide_layer.image.copy()
        fixed = ink.copy()
        d = ImageDraw.Draw(fixed)
        d.rectangle((19, 57, 46, 63), fill="white")
        d.line((23, 68, 45, 68), fill="black", width=5)
        w.show_phase_work(fixed, {"phase":"清書","draw_on_layer":True})
        self.assertEqual(qimage_to_pil_rgba(layer.image).tobytes(),saved.tobytes())
        for _ in range(25):
            if not w._phase_player.active():
                break
            w._phase_player._tick()
            frame = qimage_to_pil_rgba(layer.image)
            self.assertEqual(frame.crop((10,19,100,35)).tobytes(), saved.crop((10,19,100,35)).tobytes())
        self.assertFalse(w._phase_player.active())
        self.assertIs(self.layer("清書"), layer)
        self.assertAlmostEqual(layer.opacity, .63)
        self.assertEqual(guide_layer.image, guide_pixels)
        out = qimage_to_pil_rgba(layer.image)
        self.assertEqual(out.getpixel((25,60))[3], 0)
        self.assertGreater(out.getpixel((31,68))[3], 200)
        w.show_phase_work(rough, {"phase":"構図ラフ", "draw_on_layer":True})
        self.assertFalse(self.layer("構図ラフ").visible)

    def test_color_correction_keeps_other_paint_and_uses_existing_opacity(self):
        w=self.w
        w.canvas.new_canvas(W,H)
        before=Image.new("RGB",(W,H),"#c2394a")
        w._pro_put(before,"塗り")
        paint=self.layer("塗り")
        paint.opacity=.48
        saved=paint.image.copy()
        fixed=before.copy()
        ImageDraw.Draw(fixed).rectangle((25,31,45,50),fill="#43965e")
        w.show_phase_work(fixed,{"phase":"下塗り","draw_on_layer":True})
        self.assertEqual(paint.image,saved)
        for _ in range(25):
            if not w._phase_player.active():
                break
            w._phase_player._tick()
        self.assertFalse(w._phase_player.active())
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        old,out=qimage_to_pil_rgba(saved),qimage_to_pil_rgba(paint.image)
        self.assertEqual(out.crop((70,70,W,H)).tobytes(),old.crop((70,70,W,H)).tobytes())
        self.assertNotEqual(out.getpixel((30,36)),old.getpixel((30,36)))
        self.assertAlmostEqual(paint.opacity,.48)

    def test_pro_direct_underpainting_keeps_ink_until_paint_reaches_it(self):
        w = self.w
        w.canvas.new_canvas(W, H)
        def drain():
            player = w._phase_player
            end = time.monotonic() + 5
            while player.active() and time.monotonic() < end:
                player._last = time.monotonic() - player.MAX_LAG
                player._tick()
                if player.plan is None and player.active():
                    time.sleep(0.001)
            self.assertFalse(player.active())

        clean = lines(4, 20)
        w.show_phase_work(clean, {"phase": "清書", "draw_on_layer": True})
        drain()
        accepted_layer = self.layer("清書")
        accepted_pixels = accepted_layer.image.copy()
        before = self.flat()
        self.assertLess(before.getpixel((64, 16))[0], 240)
        paint = Image.new("RGB", (W, H), "white")
        ImageDraw.Draw(paint).ellipse((20, 15, 108, 100), fill=(183, 74, 61))
        w.show_phase_work(paint, {"phase": "下塗り", "keep_ink": False, "draw_on_layer": True})
        self.assertTrue(accepted_layer.visible)
        self.assertEqual(self.flat().tobytes(), before.tobytes())
        drain()
        # 筆が塗った物がそのまま結果（描き終わりのコマで工程の絵に差し替えない）。塗った所は工程の絵の色に近い
        import numpy as np
        got = np.asarray(self.flat().convert("RGB"), np.int16)
        want = np.asarray(paint.convert("RGB"), np.int16)
        self.assertLess(float(np.abs(got[40:80, 40:90] - want[40:80, 40:90]).mean()), 40.0)
        self.assertIs(self.layer("清書"), accepted_layer)
        self.assertEqual(accepted_layer.image, accepted_pixels)

    def test_stop_during_pro_direct_underpaint_does_not_settle_unpainted_pixels(self):
        w = self.w
        w.canvas.new_canvas(W, H)
        w.show_phase_work(lines(4, 20), {"phase": "清書"})
        w._phase_player.finish()
        before = self.flat()
        paint = colored(2)
        w.show_phase_work(paint, {"phase": "下塗り", "keep_ink": False, "draw_on_layer": True})
        w._phase_player.finish()
        self.assertEqual(self.flat().tobytes(), before.tobytes())
        self.assertNotEqual(self.flat().tobytes(), paint.tobytes())
        self.assertTrue(self.layer("清書").visible)

    def test_brush_failure_is_told(self):
        """筆の運びが作れなかったら（scipy が無いなど）、絵はレイヤーに置いたまま、見せられなかったことを 1 行知らせる"""
        import atelier.paint.brush_reveal as br

        def broken(*a, **k):
            raise ImportError("No module named 'scipy'")
        with mock.patch.object(br, "Plan", broken):
            self.w.thread = object()
            img = SEQ[0][1].copy()
            img.info[phases.PHASE_TAG] = {"phase": "構図ラフ", "no": 1, "need": 7, "total": 1, "layer": "構図ラフ"}
            self.w.show_preview(img)
            t = time.time()
            while time.time() - t < 10 and not [m for m in self.said if "筆で描き込む様子を見せられませんでした" in m]:
                self.qapp.processEvents()
                time.sleep(0.005)
        told = [m for m in self.said if "筆で描き込む様子を見せられませんでした" in m]
        self.assertEqual(len(told), 1, self.said[-3:])
        self.assertIn("scipy", told[0])
        self.assertIsNotNone(self.layer("構図ラフ"))

    def _prior(self, size):
        """前の絵（赤）があるキャンバスにする"""
        from PySide6.QtGui import QColor
        self.w.canvas.new_canvas(*size)
        self.w.canvas.layers[1].image.fill(QColor(200, 30, 30))
        self.w.canvas.rebuild()

    def test_lines_show_on_prior_picture_of_other_size(self):
        """前の絵があり、工程の絵と大きさの違うキャンバス（300x300、384x256）でも、構図ラフ・アタリ・線画のレイヤーに線が残り、
        アタリの筆も動く。前は fit の透明な黒の余白を紙の色と読み、線がほとんど全部透明になって、線画の前は白い紙のままだった"""
        for size in ((300, 300), (384, 256)):
            with self.subTest(size=size):
                self._prior(size)
                self.w._pro_reset()
                frames = {}
                for k, (phase, img) in enumerate(SEQ[:3], 1):
                    self.send(phase, img, k, frames)
                    lay = self.layer(phase)
                    from atelier.app.window.image_convert import qimage_to_pil_rgba
                    alpha = np.asarray(qimage_to_pil_rgba(lay.image))[..., 3]
                    # 同じ線の絵を白い余白で収めたときの線の画素の数（大きさが同じなら余白の色に関わらず同じになるはず）
                    white = Image.new("RGB", size, "white")
                    fitted = pro.fit(img, size)
                    white.paste(fitted, (0, 0), fitted)
                    expect = int((np.asarray(pro.line_layer(white, mono=phase in pro.PENCIL_KINDS))[..., 3] > 0).sum())
                    self.assertGreater(expect, 500)
                    self.assertEqual(int((alpha > 0).sum()), expect, (size, phase))
                self.assertGreater(frames["2:アタリ"], 0)   # アタリの筆のこま
                shown = np.asarray(self.flat().convert("L"), np.float32)
                self.assertLess(float(shown.min()), 100.0)   # 線画の工程のあとの見えている絵に線がある（白い紙のままではない）

    def test_line_art_ending_on_prior_picture_keeps_lines(self):
        """キャンバスを元に描いた回（置き換えない）で、線画で終わる頼みを、大きさの違う前の絵の上に置いても、線画のレイヤーに線が残る"""
        w = self.w
        self._prior((300, 300))
        for k, (phase, img) in enumerate(SEQ[:3], 1):
            self.send(phase, img, k)
        final = lines(5, 0)
        path = self.d / "line.png"
        final.save(path)
        w.thread = None
        w.job_kind = "draw"
        w.mode.setCurrentIndex(1)
        w.place(str(path))
        w._phase_player.finish()
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        alpha = np.asarray(qimage_to_pil_rgba(self.layer("線画").image))[..., 3]
        white = Image.new("RGB", (300, 300), "white")
        fitted = pro.fit(final, (300, 300))
        white.paste(fitted, (0, 0), fitted)
        expect = int((np.asarray(pro.line_layer(white))[..., 3] > 0).sum())
        self.assertGreater(expect, 1000)
        self.assertEqual(int((alpha > 0).sum()), expect)
        self.assertTrue(self.layer("線画").visible)
        self.assertIsNone(self.layer("塗り"))   # 線だけで最後の絵と同じに見える（線を「塗り」で背負わない）

    def test_resumed_run_keeps_drawing_on_its_own_layers(self):
        """線画のあとで一時停止した回を resume_paused で再開すると、止める前の構図ラフ・アタリ・線画のレイヤーに続きを描く。
        前は再開で覚えを空にしたので、線の上に白い紙を重ね、「塗り」に線ごと入れ、描き終わりは [紙, 塗り] だけになった"""
        from types import SimpleNamespace
        from PySide6.QtCore import QThread
        from atelier.app.window.jobs import PAUSED_HEAD
        from atelier.files import pause_keep
        w = self.w
        for k, (phase, img) in enumerate(SEQ[:4], 1):
            self.send(phase, img, k)
        w.thread = None
        w.job_kind = "draw"
        w.job = SimpleNamespace(paused="pk")
        with mock.patch.object(w, "offer_paused", lambda: None):
            w._fail(PAUSED_HEAD + "メモリが足りません")
        self.assertEqual([l.name for l in w.canvas.layers][-3:], ["構図ラフ", "アタリ", "線画"])
        rec = {"job": {"text": "x", "seeds": [1]}, "kind": "phases", "label": "x"}
        with mock.patch.object(pause_keep, "info", lambda k: rec), mock.patch.object(QThread, "start", lambda self_: None):
            self.assertTrue(w.resume_paused("pk"))
        w.thread = None
        for k, (phase, img) in enumerate(SEQ[4:], 5):
            self.send(phase, img, k)
            names = [l.name for l in w.canvas.layers]
            self.assertNotIn("紙", names)   # 白いだけのキャンバスなので紙は足さない（線の上に紙を重ねない）
            self.assertEqual(names[-4:], ["構図ラフ", "アタリ", "線画", "塗り"])
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        paint = np.asarray(qimage_to_pil_rgba(self.layer("塗り").image))[..., 3]
        self.assertLess(float((paint > 0).mean()), 0.9)   # 「塗り」は線の見え方と違う所だけ（線ごと全部を持たない）
        final = colored(3)
        path = self.d / "final.png"
        final.save(path)
        w.job_kind = "draw"
        w.mode.setCurrentIndex(0)
        w.place(str(path))
        w._phase_player.finish()
        self.assertEqual([l.name for l in w.canvas.layers], ["紙", "構図ラフ", "アタリ", "線画", "塗り"])
        self.assertLess(mad(self.flat(), final), 1.0)

    def test_clean_line_on_prior_picture_of_other_size(self):
        """清書（G ペン）のレイヤーも、前の絵がある大きさの違うキャンバス（300x300）で空にならず、筆のこまが進む"""
        self._prior((300, 300))
        self.w._pro_reset()
        frames = {}
        seq = SEQ[:3] + [("清書", lines(4, 0))]
        for k, (phase, img) in enumerate(seq, 1):
            self.send(phase, img, k, frames)
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        alpha = np.asarray(qimage_to_pil_rgba(self.layer("清書").image))[..., 3]
        white = Image.new("RGB", (300, 300), "white")
        fitted = pro.fit(seq[-1][1], (300, 300))
        white.paste(fitted, (0, 0), fitted)
        expect = int((np.asarray(pro.line_layer(white))[..., 3] > 0).sum())
        self.assertGreater(expect, 1000)
        self.assertEqual(int((alpha > 0).sum()), expect)
        self.assertGreater(frames["4:清書"], 0)

    def test_resumed_run_after_clean_line_keeps_its_layers(self):
        """清書のあとで一時停止した回を再開しても、止める前の構図ラフ・アタリ・線画・清書のレイヤーに続きを描き、
        色を置くときは清書の線を残して線画・アタリ・構図ラフを隠す（hide_for）"""
        from types import SimpleNamespace
        from PySide6.QtCore import QThread
        from atelier.app.window.jobs import PAUSED_HEAD
        from atelier.files import pause_keep
        w = self.w
        seq = SEQ[:3] + [("清書", lines(4, 0))] + SEQ[4:]
        for k, (phase, img) in enumerate(seq[:4], 1):
            self.send(phase, img, k)
        w.thread = None
        w.job_kind = "draw"
        w.job = SimpleNamespace(paused="pk2")
        with mock.patch.object(w, "offer_paused", lambda: None):
            w._fail(PAUSED_HEAD + "メモリが足りません")
        rec = {"job": {"text": "x", "seeds": [1]}, "kind": "phases", "label": "x"}
        with mock.patch.object(pause_keep, "info", lambda k: rec), mock.patch.object(QThread, "start", lambda self_: None):
            self.assertTrue(w.resume_paused("pk2"))
        w.thread = None
        for k, (phase, img) in enumerate(seq[4:], 5):
            self.send(phase, img, k)
        names = [l.name for l in w.canvas.layers]
        self.assertNotIn("紙", names)
        self.assertEqual(names[-5:], ["構図ラフ", "アタリ", "線画", "清書", "塗り"])
        vis = {l.name: l.visible for l in w.canvas.layers}
        self.assertEqual((vis["構図ラフ"], vis["アタリ"], vis["線画"], vis["清書"]), (False, False, False, True))

    def test_next_run_after_pro_is_placed_as_ai_picture(self):
        """Pro の回が描き終わったあと、_draw_now を通らない回（resume_paused で再開した 1 回描きの回）の絵は、
        前の回の Pro のレイヤーに入れず、今までどおり「AI の絵 n」に置き換える"""
        from PySide6.QtCore import QThread
        from atelier.files import pause_keep
        w = self.w
        for k, (phase, img) in enumerate(SEQ, 1):
            self.send(phase, img, k)
        w.thread = None
        w.job_kind = "draw"
        w.mode.setCurrentIndex(0)
        first = self.d / "a.png"
        colored(3).save(first)
        w.place(str(first))
        w._phase_player.finish()
        self.assertIn("塗り", [l.name for l in w.canvas.layers])
        rec = {"job": {"text": "x", "seeds": [1]}, "kind": "draw", "label": "x"}
        with mock.patch.object(pause_keep, "info", lambda k: rec), mock.patch.object(pause_keep, "clear", lambda k: None), \
                mock.patch.object(QThread, "start", lambda self_: None):
            self.assertTrue(w.resume_paused("k"))
        w.thread = None
        second = self.d / "b.png"
        Image.new("RGB", (200, 300), (10, 120, 60)).save(second)
        w.place(str(second))
        w._phase_player.finish()
        names = [l.name for l in w.canvas.layers]
        self.assertTrue(any(n.startswith("AI の絵") for n in names), names)
        for k in ("紙", *pro.KINDS):
            self.assertNotIn(k, names)
        self.assertEqual(w.canvas.size_px(), (200, 300))
        self.assertLess(mad(self.flat(), Image.open(second)), 1.0)


    def _ended_with(self, final, undone=True, verdict=False, working_preview=False):
        """崩れが残った回（undone）か止めた回の描き終わりを、本物の窓の入口（on_one・stop）で通す"""
        import json
        w = self.w
        for k, (phase, img) in enumerate(SEQ[:5], 1):
            self.send(phase, img, k)
        path = (self.d / ".stages" / "turn-phases" / "review-preview.png"
                if working_preview else self.d / "last.png")
        path.parent.mkdir(parents=True, exist_ok=True)
        final.save(path)
        keep = self.d / "keep"
        keep.mkdir(exist_ok=True)
        w.job_kind = "draw"
        w.batch, w.batch_items = [], []   # 回を始めたところ（_draw_now が空にする）
        w.job_studio = w.studio
        w.mode.setCurrentIndex(0)
        rows = [{"phase": n, "image": str(path), "after": ["手: 指の数が違います"], "found": [], "fixed": False, "seconds": 1}
                for n in ("構図ラフ", "アタリ", "線画", "下塗り")]
        w.studio.last_phases, w.studio.last_passed, w.studio.last_left = rows, verdict, ["手: 指の数が違います"] if verdict is False else []
        if undone:
            w.thread = object()
            w.on_one("1girl", str(path))
        else:
            (keep / "progress.json").write_text(json.dumps(
                {"state": "running", "phase": "下塗り", "step": "下塗り／描く", "no": 4, "total": 5, "need": 9,
                 "left": ["手: 指の数が違います"], "images": [str(path)], "names": ["下塗り"], "image": str(path)},
                ensure_ascii=False), encoding="utf-8")
            w.studio.last_phase_keep = str(keep)
            w.thread = None
            got = w._put_stopped_phases()
            self.assertIsNotNone(got)
            self.assertFalse(w._phase_player.active())   # 止めたあとに筆を動かさない
        w._phase_player.finish()
        self.qapp.processEvents()
        return path

    def test_approved_pro_completion_keeps_a_post_stage_layer_edit(self):
        from atelier.app.window.jobs import Job
        from PySide6.QtGui import QColor

        w = self.w
        w.canvas.new_canvas(W, H)
        self.send("下塗り", colored(0), 1)
        w.job_kind = "draw"
        w.batch, w.batch_items = [], []
        w.job_studio = w.studio
        w.job = w._worker = Job(w.studio, "particular scene", [7])
        w.job.pro_final_canvas = w._pro_final_canvas_stamp()
        w.studio.last_passed = True
        w.studio.last_phases = [
            {"phase": "下塗り", "seconds": 1, "fixed": False, "found": []},
        ]
        w.studio.way = "phases"
        w.pin_action.setChecked(False)
        w.settings.set("result_place", "上のレイヤー")
        w.canvas.current = len(w.canvas.layers)-1
        w.canvas.add_layer()
        user = w.canvas.layers[-1]
        user.image.setPixelColor(15, 15, QColor("red"))
        w.canvas.rebuild()
        before = self.flat().tobytes()
        undo = list(w.canvas.undo_stack)
        final = self.d / "approved.png"
        colored(0).save(final)
        w.on_one("example", str(final))
        from unittest.mock import patch
        with patch.object(w, "notify") as notice, patch.object(w, "_end"):
            w._finish()
        message = notice.call_args.args[2]
        self.assertIn("履歴に保存しました", message)
        self.assertNotIn("キャンバスに出しました", message)
        self.assertIn(str(final), w.images)
        self.assertTrue(final.is_file())
        self.assertIs(user, w.canvas.layers[-1])
        self.assertEqual(self.flat().tobytes(), before)
        self.assertEqual(w.canvas.undo_stack, undo)
        self.assertFalse(w._phase_player.active())

    def test_native_pro_review_does_not_repaint_accepted_layers(self):
        w = self.w
        w.canvas.new_canvas(W, H)
        w.thread = object()
        w.job_kind = "draw"
        w.job_studio = w.studio
        w.batch, w.batch_items = [], []
        for j, (phase, source) in enumerate((("清書", lines(3, 20)), ("下塗り", colored(0))), 1):
            img = source.copy()
            img.info[phases.PHASE_TAG] = {"phase": phase, "layer": "清書" if j == 1 else "塗り",
                                          "draw_on_layer": True, "no": j, "need": 2, "total": j}
            w.show_preview(img)
            w._phase_player.finish()
        self.assertTrue(w._pro_draw_on_layer)
        before = self.flat().tobytes()
        images = {k: v.image.cacheKey() for k, v in w._pro_live().items()}
        selection = w.canvas.layers[w.canvas.current]
        undo = list(w.canvas.undo_stack)
        path = self.d / ".stages" / "turn-phases" / "review-preview.png"
        path.parent.mkdir(parents=True)
        colored(3).save(path)
        self.assertNotEqual(self.flat().convert("RGB").tobytes(), colored(3).tobytes())
        w.on_one("example", str(path))
        self.assertFalse(w._phase_player.active(), "QC started another painting replay")
        self.assertEqual(self.flat().tobytes(), before)
        self.assertEqual({k: v.image.cacheKey() for k, v in w._pro_live().items()}, images)
        self.assertIs(w.canvas.layers[w.canvas.current], selection)
        self.assertEqual(w.canvas.undo_stack, undo)
        self.assertNotIn(str(path), w.images)
        self.assertEqual(w.batch, [str(path)])
        self.assertTrue(path.is_file())

    def test_unapproved_working_preview_does_not_add_an_undo_step(self):
        w = self.w
        w.canvas.new_canvas(W, H)
        before = self.flat().convert("RGB").tobytes()
        self._ended_with(colored(3), working_preview=True)
        self.assertIsNotNone(w._pro_undo, "続けて赤ペンで直すときの元に戻す位置を失わない")
        self.assertTrue(w._pro_live())
        w.thread = None
        w.canvas.set_tool("pen")
        w.shared["undo"].trigger()
        self.qapp.processEvents()
        names = {layer.name.split("（")[0] for layer in w.canvas.layers}
        self.assertFalse(names.intersection(pro.KINDS), "未検品プレビューが勝手に別の元に戻す手を積みました")
        self.assertEqual(self.flat().convert("RGB").tobytes(), before)

    def test_pro_result_without_a_verdict_is_marked_incomplete(self):
        self._ended_with(colored(3), verdict=None)
        w = self.w
        self.assertIn("検品を通っていない", w.canvas.layers[w.canvas.current].name)
        w.thread = None
        with mock.patch.object(w, "notify") as notify:
            w._finish()
        self.assertIn("未完成", notify.call_args.args[0])
        self.assertFalse(any("描けました" in line for line in self.said))

    def test_undone_run_shows_the_last_picture(self):
        """崩れが残って終わった回: Pro のレイヤーを残したまま、見えている絵をその回で最後に描けた絵にそろえる。
        検品を通っていないことを表示中のレイヤー名に残す"""
        final = colored(3)
        self._ended_with(final, undone=True)
        names = [l.name for l in self.w.canvas.layers]
        self.assertLess(mad(self.flat(), final), 1.0, names)
        kinds = [n.split("（")[0] for n in names]   # 見えている一番上の Pro のレイヤーには「（検品を通っていない）」の印が付く
        for k in ("構図ラフ", "アタリ", "線画", "塗り"):   # この回で描いた工程のレイヤーは全部残る（SEQ に清書の工程は無い）
            self.assertIn(k, kinds)
        top = self.w.canvas.layers[self.w.canvas.current]
        self.assertTrue(top.visible)
        self.assertEqual(top.name, "塗り（検品を通っていない）", "見えている一番上のレイヤーの名前で、検品を通っていないことが分からない")
        self.assertNotIn("検品を通っていない絵", names)
        self.assertFalse([m for m in self.said if "描けました" in m or "出来ました" in m], self.said[-5:])

    def test_stopped_run_shows_the_last_picture(self):
        """止めた回: 見えている絵は止めた所までの絵（その回で最後に描けた絵）と同じ。編集レイヤーに止めた所までの絵を残す"""
        final = colored(4)
        self._ended_with(final, undone=False)
        names = [l.name for l in self.w.canvas.layers]
        self.assertLess(mad(self.flat(), final), 1.0, names)
        self.assertFalse(any(name.startswith(("工程 ", "止めた所までの絵")) for name in names), names)


class DrawPassesPhasePicturesTest(unittest.TestCase):
    """phases.draw が窓へ渡す絵: 構図ラフとアタリの線を渡し、土台・拡散の途中の絵・ガイドは線画より前に渡さず、同じ絵を続けて渡さない"""

    def run_draw(self, checks):
        from atelier.ai import phase_tools as pt
        from tests import test_phases as tp
        got_imgs, said = [], []
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(tp.Painter(), "1girl, red scarf", 5, (64, 96), Path(d) / "k", checks=checks,
                              on_preview=got_imgs.append, say=said.append)
        return got, got_imgs, said

    def check_order(self, imgs):
        tags = [(im.info.get(phases.PHASE_TAG) or {}) for im in imgs]
        self.assertFalse([im for im in imgs if phases.BASE_TAG in im.info], "土台の絵を窓へ渡した")
        first_line = next(k for k, t in enumerate(tags) if t.get("phase") == "線画")
        last_atari = max(k for k, t in enumerate(tags) if t.get("phase") == "アタリ")
        early = tags[:last_atari + 1]
        # アタリまでに窓へ渡るのは、印の付いたラフ画とアタリの絵だけ（拡散の途中の絵・ガイド・土台は渡らない）。
        # 印の無い拡散の途中の絵は、線画を描き始めてから（最後のアタリのあと）だけ
        self.assertLess(last_atari, first_line)
        self.assertEqual({t.get("phase") for t in early}, {"構図ラフ", "アタリ"}, early)
        self.assertEqual(early[0]["phase"], "構図ラフ")
        # ラフ画はラフ画のレイヤー（鉛筆）、アタリはアタリのレイヤーの色鉛筆の線だけ（鉛筆の下描きをラフ画のレイヤーへ漏らさない）
        self.assertEqual([t["layer"] for t in early], [t["phase"] for t in early], early)
        self.assertEqual({(t["layer"], t["tool"]) for t in early}, {("構図ラフ", "pencil"), ("アタリ", "color_pencil")}, early)
        # ラフ画のレイヤーは鉛筆の線だけ（色が無い）。ラフ画は模型がラフの画材で描き重ねる絵（B-144）で、偽の描き手は色の付いた絵を返すので、
        # 窓がラフ画のレイヤーに置く形（pro_layers.line_layer の mono）で見る。前は工程の絵そのものを見ていた（抜いたラフは必ず色が無かった）
        from atelier.paint import pro_layers as pro
        shown = pro.line_layer(imgs[0], mono=True)
        a = np.asarray(shown.convert("RGBA")).astype(np.int16)
        ink = a[..., 3] > 0
        self.assertTrue(ink.any(), "構図ラフのレイヤーに線が無い")
        self.assertLess(float(((a[..., :3].max(axis=2) - a[..., :3].min(axis=2)) >= 15)[ink].mean()), 0.01)
        # 同じレイヤーへ同じ絵を続けて渡さない（絵の変わらなかった直しは見せない）。清書が線画とほぼ同じ線でも、
        # 清書のレイヤーは立てるので、レイヤーが違えば同じ画素でも渡してよい
        for (x, tx), (y, ty) in zip(zip(imgs, tags), zip(imgs[1:], tags[1:])):
            self.assertFalse(tx.get("layer") == ty.get("layer") and x.size == y.size and x.tobytes() == y.tobytes(),
                             "同じレイヤーへ同じ絵を続けて渡した")
        return tags

    def test_passing_run(self):
        from tests import test_phases as tp
        got, imgs, _said = self.run_draw(tp.hand_only_checks(bad_times=0))
        self.check_order(imgs)

    def test_flaws_left_until_the_end(self):
        """崩れが最後まで残る回でも、アタリで止めて聞かずに線画へ進み、アタリの直しで変わった絵はアタリの印で渡す"""
        from tests import test_finish_base as fb
        painter = fb.SeedPainter()
        got_imgs, said = [], []
        from atelier.ai import phase_tools as pt
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(painter, "1girl, red scarf", fb.SEED, (64, 96), Path(d) / "k",
                              checks=fb.checks_with(painter, {fb.SEED}), on_preview=got_imgs.append, say=said.append)
        self.assertFalse(got["complete"])
        tags = self.check_order(got_imgs)
        self.assertIn("線画", [t.get("phase") for t in tags])   # アタリで止まらずに線画へ進んだ
        self.assertTrue(got["left"])   # 残った崩れは最後に出す


class LineLayerPaperTest(unittest.TestCase):
    """線のレイヤーは、むらのある紙（周辺減光・左右の傾き・粒）でも線の無い所を透明にし、線は全部残す。
    前は紙の色を四隅の色 1 つで決めたので、四隅より暗い所の紙全体が薄い灰色として残った（端 248・真ん中 236 の紙で透明な画素 15.6%）"""

    def test_uneven_paper_is_transparent(self):
        w, h = 192, 288
        yy, xx = np.mgrid[0:h, 0:w]
        d = np.hypot((xx - w / 2) / (w / 2), (yy - h / 2) / (h / 2))
        rng = np.random.default_rng(3)
        papers = {"白": np.full((h, w), 255.0), "周辺減光": 236 + 12 * d / d.max(),
                  "左右の傾き": np.tile(np.linspace(244, 232, w), (h, 1)),
                  "粒と傾き": 238 + rng.normal(0, 4, (h, w)) + np.linspace(-6, 6, w)[None, :]}
        for name, paper in papers.items():
            with self.subTest(paper=name):
                im = Image.fromarray(np.repeat(np.clip(paper, 0, 255).astype(np.uint8)[..., None], 3, 2))
                mask = Image.new("L", (w, h), 0)
                for g, c in ((ImageDraw.Draw(im), (20, 20, 20)), (ImageDraw.Draw(mask), 255)):
                    g.ellipse([60, 30, 132, 110], outline=c, width=3)
                    g.rectangle([70, 110, 122, 260], outline=c, width=3)
                line = np.asarray(mask) > 0
                for mono in (False, True):   # mono はラフ画（鉛筆）。アタリ・線画・清書は mono を付けない
                    alpha = np.asarray(pro.line_layer(im, mono=mono))[..., 3]
                    self.assertEqual(int((alpha[line] > 0).sum()), int(line.sum()), mono)   # 線は全部残る
                    self.assertLess(float((alpha[~line] > 0).mean()), 0.01, mono)          # 線の無い所は透明


class PaintTargetOneColorTest(unittest.TestCase):
    """塗りの手本から線を除くとき、線の所は隣の面の色 1 つで埋め、2 つの面の色を混ぜた新しい色を作らない（#453 の
    「下塗りは一色ずつ、面ごとに固有色」）。前は周りの画素の平均で埋め、髪と肌と線の交わる角に (172, 128, 100) が出て、
    Plus の塗りの段に面の色でも紙の色でもない画素が残った（tests/test_plus_fill_gaps）"""

    def test_lines_are_filled_with_one_neighbour_color(self):
        from tests.test_plus_fill_gaps import figure
        a = np.asarray(figure().convert("RGB"))
        out = pro.without_lines(a)
        self.assertGreater(int((out != a).any(axis=2).sum()), 0, "線を除いていない")
        before = {tuple(c) for c in a.reshape(-1, 3)}
        mixed = {tuple(c) for c in out.reshape(-1, 3)} - before
        self.assertEqual(len(mixed), 0, sorted(mixed)[:5])


@unittest.skipUnless(HAVE_SCIPY, "筆の運びは scipy で作る")
class FaintBrushTest(unittest.TestCase):
    """色の差がどこも小さい工程（光源の弱い傾き、仕上げの調子）でも、筆の運びは空にならず、長くなりすぎない。
    前は差が 10 未満の画素を「変わっていない」としたので運びが空になり、筆のこまが 1 つも進まず、知らせも無かった"""

    def test_faint_change_has_strokes(self):
        import atelier.paint.brush_reveal as br
        base = np.asarray(colored(0), np.float32)
        light = base + np.linspace(8, -8, W)[None, :, None]       # 光源: 左右に ±8 の明るさの傾き
        tone = base * 0.98 + 3                                     # 仕上げ: 全体の調子
        for name, after in (("光源", light), ("仕上げ", tone)):
            with self.subTest(phase=name):
                plan = br.Plan(colored(0), Image.fromarray(np.clip(after, 0, 255).astype(np.uint8)))
                plan.fill()
                self.assertFalse(plan.empty())
                self.assertLess(plan.seconds, 12.0, len(plan.strokes))
        same = br.Plan(colored(0), colored(0))
        same.fill()
        self.assertTrue(same.empty())   # 変わっていない絵は、今までどおり筆を通さない


class PhaseTagTest(unittest.TestCase):
    """phases.py が窓へ渡す印に、描くレイヤーが入る"""

    def test_layer_of(self):
        # 色の工程も設計の表（atelier/ai/pro_design.py）の工程ごとのレイヤー。光源は絵を描かないので下塗りと同じ「塗り」。
        # #453 で細部（前のディテール。前は仕上げのレイヤーに描いた）は自分のレイヤーを持つ
        self.assertEqual([phases.layer_of(n) for n in phases.NAMES[1:]],
                         ["構図ラフ", "アタリ", "描き込みラフ", "線画", "清書", "塗り", "塗り", "細部", "影", "明暗", "ハイライト", "仕上げ"])
        self.assertEqual(phases.layer_of("線の仕上げ"), "線画")
        self.assertEqual(phases.layer_of("サムネイル"), "構図ラフ")   # 前の名前の記録
        self.assertEqual(pro.kind_of({"phase": "影"}), "影")         # layer の無い前の版の印も、工程の名前からレイヤーを決める


class DetailLayerTargetTest(unittest.TestCase):
    """細部のレイヤーは、細部の工程が下塗りの絵に描き足した所だけを持つ。下の「塗り」は固有色だけなので、細部の工程の絵そのものを
    手本にすると、下塗りの絵の陰影（肌のなめらかな明るさの変化）まで細部のレイヤーが 1 色ずつの筆で塗り直し、面に段と斑が出た。
    下塗りの陰影は影・明暗・ハイライトのレイヤーが受け持つ"""

    @staticmethod
    def _skin():
        # 肌のなめらかな明るさの変化（固有色 (230,190,170) の上の、左右 ±18 の傾き）
        y, x = np.mgrid[0:H, 0:W]
        base = np.array([230, 190, 170], np.float32)
        return Image.fromarray(np.clip(base + ((x - W / 2) * 36 / W)[..., None], 0, 255).astype(np.uint8))

    def test_detail_layer_keeps_the_underpaint_shading_out(self):
        fill = self._skin()                                   # 下塗りの工程の絵（陰影のある肌）
        below = Image.new("RGB", (W, H), (230, 190, 170))     # 塗りのレイヤーまでの見え方（固有色だけ）
        got = pro.paint_layer(pro.layer_target("細部", fill, below, fill), below)
        self.assertEqual(int((np.asarray(got)[..., 3] > 0).sum()), 0, "細部の工程が何も足していないのに、細部のレイヤーが下塗りの陰影を塗った")

    def test_detail_layer_holds_only_the_added_marks(self):
        fill = self._skin()
        picture = np.asarray(fill).copy()
        picture[40:44, 30:60] = (150, 90, 80)                 # 細部の工程が描き足した小さな印
        below = Image.new("RGB", (W, H), (230, 190, 170))
        got = np.asarray(pro.paint_layer(pro.layer_target("細部", Image.fromarray(picture), below, fill), below))
        mark = np.zeros((H, W), bool)
        mark[40:44, 30:60] = True
        self.assertTrue((got[..., 3][mark] == 255).all(), "描き足した印が細部のレイヤーに無い")
        self.assertEqual(int((got[..., 3][~mark] > 0).sum()), 0, "描き足した印の外まで細部のレイヤーが塗った")
        self.assertEqual(tuple(got[41, 40, :3]), (150, 90, 80))


if __name__ == "__main__":
    unittest.main()
