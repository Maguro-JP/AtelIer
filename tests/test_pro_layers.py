"""Pro モードの 1 枚を、人の描き方と同じレイヤー（下から 紙・ラフ画・アタリ・線画・塗り）で描く（利用者の決まり、2026-12-05）。

本物の窓（offscreen の Window）に、phases.draw が渡すのと同じ印の付いた工程の絵を順に流し、数で確かめる:
- レイヤーの名前と順。紙は前の絵があるキャンバスにだけ足す。新規レイヤーは一番上に足し、名前に工程の番号を入れない
- 各時点の不透明度と表示（アタリでラフ画 0.4、線画でアタリ 0.4・ラフ画 0.15、色でラフ画とアタリを隠す）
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


LAYER = {"ラフ画": "ラフ画", "アタリ": "アタリ", "線画": "線画", "線の仕上げ": "線画"}   # phases.layer_of と同じ（印は phases.py が付ける）
SEQ = [("ラフ画", lines(2, 150)), ("アタリ", lines(2, 90)), ("線画", lines(3, 20)), ("線画", lines(4, 10)),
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
        import atelier.paint.brush_reveal as br
        img = img.copy()
        img.info[phases.PHASE_TAG] = {"phase": phase, "no": k, "need": len(SEQ), "total": k, "layer": LAYER.get(phase, "塗り")}
        count = {"n": 0}
        real = br.Player._paint

        def counting(player, t0, t1):
            count["n"] += 1
            return real(player, t0, t1)
        self.w.thread = object()   # 描いている間だけ受け取る
        with mock.patch.object(br.Player, "_paint", counting):
            self.w.show_preview(img)
            t = time.time()
            while time.time() - t < 20 and count["n"] < 2 and self.w._phase_player.active():
                self.qapp.processEvents()
                time.sleep(0.005)
        self.w._phase_player.finish()
        self.qapp.processEvents()
        if frames is not None:
            frames[f"{k}:{phase}"] = count["n"]
        return img

    def test_phases_go_to_their_own_layers(self):
        """白いだけのキャンバス: 紙は足さず、ラフ画・アタリ・線画・塗りが別のレイヤーになり、白で塗らない"""
        w = self.w
        base = [l.name for l in w.canvas.layers]
        undo0 = len(w.canvas.undo_stack)
        frames, seen = {}, {}
        for k, (phase, img) in enumerate(SEQ, 1):
            self.send(phase, img, k, frames)
            seen[f"{k}:{phase}"] = (self.state(), self.flat(), img)
        names = lambda st: [n for n, _o, _v in st]   # noqa: E731
        # 1. ラフ画: 新規レイヤー「ラフ画」を一番上に足す（紙は足さない。工程の番号を名前に入れない）
        st = seen["1:ラフ画"][0]
        self.assertEqual(names(st), base + ["ラフ画"], st)
        # 2. アタリ: ラフ画の不透明度を 0.4 に下げ、新規レイヤー「アタリ」
        st = seen["2:アタリ"][0]
        self.assertEqual(st[len(base):], [("ラフ画", 0.4, True), ("アタリ", 1.0, True)], st)
        # 3. 線画: アタリ 0.4、ラフ画 0.15、新規レイヤー「線画」。2 枚目の線画ではレイヤーを増やさない
        for key in ("3:線画", "4:線画"):
            st = seen[key][0]
            self.assertEqual(st[len(base):], [("ラフ画", 0.15, True), ("アタリ", 0.4, True), ("線画", 1.0, True)], (key, st))
        # 4. 色: ラフ画とアタリを隠し（消さない）、新規レイヤー「塗り」。影・仕上げでは増やさない
        for key in ("5:下塗り", "6:影", "7:仕上げ"):
            st = seen[key][0]
            self.assertEqual(st[len(base):], [("ラフ画", 0.15, False), ("アタリ", 0.4, False), ("線画", 1.0, True), ("塗り", 1.0, True)],
                             (key, st))
        # 5. 色の工程では、見えている絵は工程の絵と同じ
        for key in ("5:下塗り", "6:影", "7:仕上げ"):
            _st, shown, img = seen[key]
            self.assertLess(mad(shown, img), 1.0, key)
        # 6. 線画の時点の見えている絵も線画の絵に近い（薄いラフ・アタリが透ける分だけ違う）
        self.assertLess(mad(seen["4:線画"][1], SEQ[3][1]), 2.0)
        # 7. 線のレイヤーは線だけ: 透明な画素が大半で、不透明な所は線の暗い所
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        for name in ("ラフ画", "アタリ", "線画"):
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
        """前の絵があるキャンバス: 白い紙を足してから描き、描き終わりは Pro のレイヤーを残して前の絵を置き換える（元に戻すで戻る）"""
        from PySide6.QtGui import QColor
        w = self.w
        w.canvas.new_canvas(150, 150)
        w.canvas.layers[1].image.fill(QColor(200, 30, 30))
        w.canvas.rebuild()
        before = [(l.name, l.visible) for l in w.canvas.layers]
        for k, (phase, img) in enumerate(SEQ, 1):
            self.send(phase, img, k)
            if k == 1:
                self.assertEqual([l.name for l in w.canvas.layers], [n for n, _v in before] + ["紙", "ラフ画"])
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
        self.assertEqual(self.state(), [("紙", 1.0, True), ("ラフ画", 0.15, False), ("アタリ", 0.4, False), ("線画", 1.0, True),
                                        ("塗り", 1.0, True)])
        self.assertEqual(w.canvas.size_px(), final.size)
        self.assertLess(mad(self.flat(), final), 1.0)   # 見えている絵は最後の絵と同じ
        self.assertEqual(w.canvas.layers[w.canvas.current].name, "塗り")
        w.canvas.undo()   # 置き換える前（前の絵の上に Pro のレイヤー）
        self.assertEqual([l.name for l in w.canvas.layers][:2], [n for n, _v in before])
        self.assertIn("塗り", [l.name for l in w.canvas.layers])
        w.canvas.undo()   # 描き始める前
        self.assertEqual([(l.name, l.visible) for l in w.canvas.layers], before)

    def test_line_art_ending_keeps_lines_only(self):
        """線画で終わる頼み: 塗りを作らず、線画のレイヤーを最後の線にし、ラフ画とアタリを隠す。見えている絵は最後の絵と同じ"""
        w = self.w
        for k, (phase, img) in enumerate(SEQ[:3], 1):
            self.send(phase, img, k)
        self.send("線の仕上げ", lines(5, 0), 4)
        self.assertEqual([l.name for l in w.canvas.layers][-3:], ["ラフ画", "アタリ", "線画"])
        final = lines(5, 0)
        path = self.d / "line.png"
        final.save(path)
        w.thread = None
        w.job_kind = "draw"
        w.mode.setCurrentIndex(0)
        w.place(str(path))
        w._phase_player.finish()
        self.assertEqual(self.state(), [("紙", 1.0, True), ("ラフ画", 0.15, False), ("アタリ", 0.4, False), ("線画", 1.0, True)])
        self.assertLess(mad(self.flat(), final), 1.0)

    def test_pencil_layers_have_no_color(self):
        """ラフ画とアタリのレイヤーは鉛筆の線だけ。色の付いた絵が届いても色を捨てて明るさだけにする（色の土台を見せない）"""
        self.send("ラフ画", SEQ[0][1], 1)
        self.send("アタリ", colored(1), 2)
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        for name in ("ラフ画", "アタリ"):
            a = np.asarray(qimage_to_pil_rgba(self.layer(name).image)).astype(np.int16)
            inked = a[..., 3] > 0
            self.assertTrue(inked.any(), name)
            spread = (a[..., :3].max(axis=2) - a[..., :3].min(axis=2))[inked]
            self.assertLessEqual(int(spread.max()), 2, f"{name} のレイヤーに色がある")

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
        self.assertIn("ラフ画・アタリ・線画", note)
        self.assertIn("元に戻すで消せます", note)

    def test_brush_failure_is_told(self):
        """筆の運びが作れなかったら（scipy が無いなど）、絵はレイヤーに置いたまま、見せられなかったことを 1 行知らせる"""
        import atelier.paint.brush_reveal as br

        def broken(*a, **k):
            raise ImportError("No module named 'scipy'")
        with mock.patch.object(br, "Plan", broken):
            self.w.thread = object()
            img = SEQ[0][1].copy()
            img.info[phases.PHASE_TAG] = {"phase": "ラフ画", "no": 1, "need": 7, "total": 1, "layer": "ラフ画"}
            self.w.show_preview(img)
            t = time.time()
            while time.time() - t < 10 and not [m for m in self.said if "筆で描き込む様子を見せられませんでした" in m]:
                self.qapp.processEvents()
                time.sleep(0.005)
        told = [m for m in self.said if "筆で描き込む様子を見せられませんでした" in m]
        self.assertEqual(len(told), 1, self.said[-3:])
        self.assertIn("scipy", told[0])
        self.assertIsNotNone(self.layer("ラフ画"))

    def _prior(self, size):
        """前の絵（赤）があるキャンバスにする"""
        from PySide6.QtGui import QColor
        self.w.canvas.new_canvas(*size)
        self.w.canvas.layers[1].image.fill(QColor(200, 30, 30))
        self.w.canvas.rebuild()

    def test_lines_show_on_prior_picture_of_other_size(self):
        """前の絵があり、工程の絵と大きさの違うキャンバス（300x300、384x256）でも、ラフ画・アタリ・線画のレイヤーに線が残り、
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


    def _ended_with(self, final, undone=True):
        """崩れが残った回（undone）か止めた回の描き終わりを、本物の窓の入口（on_one・stop）で通す"""
        import json
        w = self.w
        for k, (phase, img) in enumerate(SEQ[:5], 1):
            self.send(phase, img, k)
        path = self.d / "last.png"
        final.save(path)
        keep = self.d / "keep"
        keep.mkdir(exist_ok=True)
        w.job_kind = "draw"
        w.batch, w.batch_items = [], []   # 回を始めたところ（_draw_now が空にする）
        w.job_studio = w.studio
        w.mode.setCurrentIndex(0)
        rows = [{"phase": n, "image": str(path), "after": ["手: 指の数が違います"], "found": [], "fixed": False, "seconds": 1}
                for n in ("ラフ画", "アタリ", "線画", "下塗り")]
        w.studio.last_phases, w.studio.last_passed, w.studio.last_left = rows, False, ["手: 指の数が違います"]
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

    def test_user_opacity_is_kept(self):
        """利用者がレイヤーの欄で変えた不透明度は、次の工程の絵が届いても上書きしない（変えていないレイヤーだけを透かす）"""
        w = self.w
        self.send("ラフ画", SEQ[0][1], 1)
        self.layer("ラフ画").opacity = 0.9
        self.send("アタリ", SEQ[1][1], 2)
        self.assertAlmostEqual(self.layer("ラフ画").opacity, 0.9, places=3, msg=self.state())
        self.layer("ラフ画").opacity = 0.8
        self.layer("アタリ").opacity = 0.7
        self.send("線画", SEQ[2][1], 3)
        self.assertAlmostEqual(self.layer("ラフ画").opacity, 0.8, places=3, msg=self.state())
        self.assertAlmostEqual(self.layer("アタリ").opacity, 0.7, places=3, msg=self.state())
        # 変えていない回は今までどおり透かす
        w.canvas.undo()
        w._pro_reset()
        self.send("ラフ画", SEQ[0][1], 1)
        self.send("アタリ", SEQ[1][1], 2)
        self.send("線画", SEQ[2][1], 3)
        self.assertEqual([(n, o) for n, o, _v in self.state() if n in ("ラフ画", "アタリ")], [("ラフ画", 0.15), ("アタリ", 0.4)])

    def test_second_picture_does_not_rewrite_the_first(self):
        """枚数 2 枚の回: 1 枚目を置いたあとに届く 2 枚目の工程の絵は、1 枚目の Pro のレイヤーを書き換えず、
        新しいレイヤーとして元に戻せる形で足す（前は 1 枚目のラフ画などの中身を書き換え、元に戻すにも積まなかった）"""
        w = self.w
        for k, (phase, img) in enumerate(SEQ, 1):
            self.send(phase, img, k)
        first = self.d / "first.png"
        SEQ[-1][1].save(first)
        w.job_kind = "draw"
        w.batch, w.batch_items = [], []
        w.job_studio = w.studio
        w.mode.setCurrentIndex(0)
        w.studio.last_phases = [{"phase": n, "image": str(first), "after": [], "found": [], "fixed": False, "seconds": 1}
                                for n in ("ラフ画", "アタリ", "線画", "下塗り")]
        w.studio.last_passed, w.studio.last_left = True, []
        w.thread = object()
        w.on_one("1girl", str(first))
        w._phase_player.finish()
        self.qapp.processEvents()
        before = [(l.name, l.image.copy()) for l in w.canvas.layers]
        flat1 = self.flat()
        undo0 = len(w.canvas.undo_stack)
        self.send("ラフ画", lines(3, 60), 1)   # 2 枚目のラフ画
        for (name, im), layer in zip(before, w.canvas.layers):
            self.assertEqual(layer.name, name)
            self.assertTrue(layer.image == im, f"1 枚目のレイヤー「{name}」の中身が 2 枚目の絵で書き換わった")
        self.assertGreater(len(w.canvas.layers), len(before), "2 枚目の工程の絵を新しいレイヤーに足していない")
        self.assertEqual(len(w.canvas.undo_stack), undo0 + 1, "2 枚目の工程の絵を元に戻すに積んでいない")
        w.canvas.undo()
        self.assertEqual([l.name for l in w.canvas.layers], [n for n, _im in before])
        self.assertLess(mad(self.flat(), flat1), 0.5)

    def test_noise_preview_is_not_brushed(self):
        """Pro モードで描いている途中に届く拡散の途中の絵（印の無い絵）は、筆にもポップアップの小さい絵にも出さない。
        前はノイズの絵の筆の運びが何分もかかり、その後ろに工程の絵が溜まって、描き終えたあともキャンバスがノイズで覆われた"""
        w = self.w
        self.send("ラフ画", SEQ[0][1], 1)
        flat0 = self.flat()
        thumbs, recorded = [], []
        rng = np.random.default_rng(3)
        noise = Image.fromarray(rng.integers(0, 255, (H, W, 3), dtype=np.uint8), "RGB")
        w.thread = object()
        with mock.patch.object(type(w), "_pro_drawing", lambda _self: True), \
                mock.patch.object(w.progress_popup, "set_thumb", lambda q: thumbs.append(q)), \
                mock.patch.object(w.recorder, "add", lambda im: recorded.append(im)):
            w.show_preview(noise)
            self.qapp.processEvents()
            self.assertFalse(w._phase_player.active(), "ノイズの絵を筆で描き始めた")
            ov = getattr(w.canvas, "overlay", None)
            self.assertFalse(ov is not None and ov.isVisible(), "ノイズの絵を重ね絵で出した")
            self.assertEqual(thumbs, [], "ノイズの絵を進みのポップアップに出した")
            self.assertEqual(len(recorded), 1, "タイムラプスの記録には残す")
            self.assertLess(mad(self.flat(), flat0), 0.01)
            # 次の工程の絵は待たずにすぐ筆で描き始める
            self.send("アタリ", SEQ[1][1], 2)
            self.assertIsNotNone(self.layer("アタリ"))

    def test_stopped_at_atari_keeps_the_atari(self):
        """アタリを描いている所で止めた回: 止めた所までの絵（アタリ）を「線画」のレイヤーに作り替えない。
        ラフ画とアタリのレイヤーを見えるまま残す（前はラフ画とアタリを隠し、描いていない「線画」のレイヤーがいきなり出た）"""
        import json
        w = self.w
        self.send("ラフ画", SEQ[0][1], 1)
        self.send("アタリ", SEQ[1][1], 2)
        path = self.d / "atari.png"
        SEQ[1][1].save(path)
        keep = self.d / "keep"
        keep.mkdir(exist_ok=True)
        (keep / "progress.json").write_text(json.dumps(
            {"state": "running", "phase": "アタリ", "step": "アタリ／確かめる", "no": 2, "total": 2, "need": 9,
             "left": ["手: 指の数が違います"], "images": [str(path)], "names": ["アタリ"], "image": str(path)},
            ensure_ascii=False), encoding="utf-8")
        w.job_kind = "draw"
        w.studio.last_phase_keep = str(keep)
        w.thread = None
        self.assertIsNotNone(w._put_stopped_phases())
        self.assertIsNone(self.layer("線画"), self.state())
        self.assertTrue(self.layer("ラフ画").visible and self.layer("アタリ").visible, self.state())
        self.assertFalse(w._phase_player.active())

    def test_undone_run_shows_the_last_picture(self):
        """崩れが残って終わった回: Pro のレイヤーを残したまま、見えている絵をその回で最後に描けた絵にそろえる。
        一番上の Pro のレイヤーの名前に「検品を通っていない」と書き（0.1.134 の place の note と同じ）、「出来た」とは出さない"""
        final = colored(3)
        self._ended_with(final, undone=True)
        names = [l.name for l in self.w.canvas.layers]
        self.assertLess(mad(self.flat(), final), 1.0, names)
        for k in pro.KINDS:
            self.assertTrue(any(n == k or n.startswith(k + "（") for n in names), (k, names))
        top = self.w.canvas.layers[self.w.canvas.current]
        self.assertTrue(top.visible)
        self.assertIn("検品を通っていない", top.name)
        self.assertFalse([m for m in self.said if "描けました" in m or "出来ました" in m], self.said[-5:])

    def test_stopped_run_shows_the_last_picture(self):
        """止めた回: 見えている絵は止めた所までの絵（その回で最後に描けた絵）と同じ。止めた所までの絵は隠したレイヤーにも置く"""
        final = colored(4)
        self._ended_with(final, undone=False)
        names = [l.name for l in self.w.canvas.layers]
        self.assertLess(mad(self.flat(), final), 1.0, names)
        stopped = [l for l in self.w.canvas.layers if l.name.startswith("止めた所までの絵")]
        self.assertEqual(len(stopped), 1)
        self.assertFalse(stopped[0].visible)


class DrawPassesPhasePicturesTest(unittest.TestCase):
    """phases.draw が窓へ渡す絵: ラフ画とアタリの線を渡し、土台・拡散の途中の絵・ガイドは線画より前に渡さず、同じ絵を続けて渡さない"""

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
        self.assertEqual({t.get("phase") for t in early}, {"ラフ画", "アタリ"}, early)
        self.assertEqual(early[0]["phase"], "ラフ画")
        self.assertEqual([t["layer"] for t in early], [t["phase"] for t in early])
        # ラフ画は鉛筆の線だけ（色が無い）
        a = np.asarray(imgs[0].convert("RGB")).astype(np.int16)
        self.assertLess(float(((a.max(axis=2) - a.min(axis=2)) >= 15).mean()), 0.01)
        # 同じレイヤーに同じ絵を続けて渡さない（絵の変わらなかった直しは見せない）。レイヤーが違えば同じ画素でも渡す
        last = {}
        for im, t in zip(imgs, tags):
            if not t:
                continue
            key = (im.size, im.tobytes())
            self.assertNotEqual(last.get(t["layer"]), key, f"同じ絵を「{t['layer']}」に続けて渡した")
            last[t["layer"]] = key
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


class RefinePainter:
    """本物の engine.Painter と同じく refine（描き重ね）を持つ偽の描き手。how で描き重ねの返し方を決める。
    same: 渡された絵をそのまま返す（描き重ねても絵が変わらない回。門と前後比較で「変わりませんでした」になる）
    change: 毎回、種ごとに違う絵を返す（候補を描き足して選ぶ回）"""

    def __init__(self, how, events):
        from tests import test_phases as tp
        self.base = tp.Painter()
        self.abilities, self.steps = self.base.abilities, self.base.steps
        self.how, self.events = how, events

    def __getattr__(self, name):
        return getattr(self.base, name)

    def paint(self, *a, **k):
        self.events.append(("paint",))
        return self.base.paint(*a, **k)

    def redraw(self, *a, **k):
        self.events.append(("redraw",))
        return self.base.redraw(*a, **k)

    def refine(self, prompt, seed, image, strength=0.5, on_step=None, on_preview=None):
        from PIL import ImageChops
        self.events.append(("refine", seed))
        im = image.convert("RGB")
        if self.how == "same":
            return im.copy()
        return ImageChops.add(im, im.point(lambda _v: 20 + seed % 13))


class AtariShownTest(unittest.TestCase):
    """アタリを描かせ、描いている間にアタリのレイヤーへ絵を渡す（利用者の決まり、2026-12-05）。
    描き手は refine を持つ（本物の engine.Painter と同じ経路。tp.Painter は refine を持たず、この経路を通らなかった）"""

    def run_draw(self, how, checks):
        from atelier.ai import phase_tools as pt
        events, said = [], []
        painter = RefinePainter(how, events)

        def seen(im):
            t = im.info.get(phases.PHASE_TAG)
            events.append(("preview", (t or {}).get("layer")))

        class Counted(checks):
            @staticmethod
            def request(image, prompt):
                events.append(("request",))
                return checks.request(image, prompt)
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(painter, "1girl, red scarf", 5, (64, 96), Path(d) / "k", checks=Counted,
                              on_preview=seen, say=said.append)
        return got, events, said

    def layers(self, events):
        return [e[1] for e in events if e[0] == "preview" and e[1]]

    def test_atari_shown_when_refine_changes_nothing(self):
        """描き重ねても絵が変わらない回（門が戻した回と同じ）: アタリのレイヤーに初めの 1 枚が渡る。
        前は前に渡したラフ画と画素が同じなので捨てられ、窓へ渡る順がラフ画・線画・下塗り…になってアタリが抜けた"""
        from tests import test_phases as tp
        got, events, said = self.run_draw("same", tp.hand_only_checks(bad_times=0))
        self.assertTrue(any("変わりませんでした" in m for m in said), "この試験の場面（アタリが変わらない回）になっていない")
        shown = self.layers(events)
        self.assertIn("アタリ", shown, shown)
        self.assertLess(shown.index("ラフ画"), shown.index("アタリ"))
        if "線画" in shown:
            self.assertLess(shown.index("アタリ"), shown.index("線画"), shown)

    def test_atari_shown_while_candidates_are_drawn(self):
        """崩れが残る回は候補のアタリを描き足して選ぶ。初めのアタリは、候補を描き足す前に窓へ渡る（描いている間に筆で描かれていく）"""
        from tests import test_phases as tp
        got, events, said = self.run_draw("change", tp.hand_only_checks(bad_times=99))
        shown = self.layers(events)
        self.assertIn("アタリ", shown, shown)
        refines = [k for k, e in enumerate(events) if e[0] == "refine"]
        first_atari = next(k for k, e in enumerate(events) if e == ("preview", "アタリ"))
        cands = [m for m in said if "枚描いて、一番崩れの少ない物を選びました" in m]
        self.assertTrue(cands, "この試験の場面（候補のアタリを描き足す回）になっていない")
        self.assertGreater(len(refines), 1)
        self.assertLess(first_atari, refines[1], "初めのアタリが、候補を描き足し終えるまで窓へ渡らなかった")
        self.assertFalse(got["complete"])   # 崩れが残っても止めて聞かずに最後まで描き、残った崩れを出す
        self.assertFalse(got.get("asked"))
        self.assertIn("線画", shown)

    def test_rough_shown_before_it_is_measured(self):
        """描けたラフ画は、測る（検品）前に窓へ渡る。前は測り終えるまで十数秒、キャンバスが白紙のままだった"""
        from tests import test_phases as tp
        _got, events, _said = self.run_draw("change", tp.hand_only_checks(bad_times=0))
        rough = events.index(("preview", "ラフ画"))
        first_request = events.index(("request",))
        self.assertLess(rough, first_request, events[:10])
        self.assertEqual(self.layers(events).count("ラフ画"), 1, "同じラフ画を 2 回渡した")


class AtariMendShownTest(unittest.TestCase):
    """アタリの直しの絵は、確かめ直す（検品の模型を待つ）前に窓へ渡し、筆で描き足して見せる。確かめ直しで直す前の絵に戻した回は、
    戻した絵をもう一度渡す。前は確かめ直しを通るまで渡さず、アタリの直しの間（本物の窓で 40〜120 秒）キャンバスが動かなかった"""

    def run_draw(self, checks, events=None):
        from atelier.ai import phase_tools as pt
        events = [] if events is None else events
        said = []
        painter = RefinePainter("change", events)

        def seen(im):
            t = im.info.get(phases.PHASE_TAG) or {}
            events.append(("preview", t.get("layer"), bool(t.get("trial")), im.tobytes()))

        class Counted(checks):
            @staticmethod
            def hands(image, prompt):
                events.append(("hands", image.tobytes()))
                return checks.hands(image, prompt)
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(painter, "1girl, red scarf", 5, (64, 96), Path(d) / "k", checks=Counted,
                              on_preview=seen, say=said.append)
        return got, events, said

    def test_mend_shown_before_recheck(self):
        """アタリの直し（redraw）の絵は、その絵を確かめ直す検品より前に、アタリのレイヤーへ渡る"""
        from tests import test_phases as tp
        _got, events, _said = self.run_draw(tp.hand_only_checks(bad_times=99))
        first_line = next(k for k, e in enumerate(events) if e[0] == "preview" and e[1] == "線画")
        redraws = [k for k, e in enumerate(events[:first_line]) if e[0] == "redraw"]
        self.assertTrue(redraws, "この試験の場面（アタリを囲みで直す回）になっていない")
        for k in redraws:
            # 直した絵を確かめる検品（次の hands）に渡る絵と同じ絵が、その検品より前にアタリへ渡っている
            check = next((j for j in range(k + 1, first_line) if events[j][0] == "hands"), None)
            self.assertIsNotNone(check)
            shown = [e for e in events[k + 1:check] if e[0] == "preview" and e[1] == "アタリ"]
            self.assertTrue(shown, f"アタリの直しの絵が確かめ直しより前に渡っていない（redraw の位置 {k}）")
            self.assertEqual(shown[-1][3], events[check][1], "渡した絵と確かめ直す絵が違う")
            self.assertTrue(shown[-1][2], "確かめ直す前の直しの絵に trial の印が無い")

    def test_reverted_mend_shows_the_restored_atari(self):
        """確かめ直しで崩れが増えて直す前の絵に戻した回は、戻した絵（前に渡したアタリ）をもう一度渡す"""
        from tests import test_phases as tp
        base = tp.hand_only_checks(bad_times=99)
        events = []

        class Worse(base):
            @staticmethod
            def hands(image, prompt):
                got = dict(base.hands(image, prompt))
                if [e for e in events if e[0] in ("redraw", "refine", "paint")][-1:] == [("redraw",)]:
                    # 囲みの直しのあとの確かめ直しで、崩れが増えたと返す（直す前の絵に戻る）
                    got["bad"] = list(got.get("bad", [])) + ["手 2: 指が 7 本"]
                    got["hands"] = list(got.get("hands", [])) + [{"box": [30, 40, 50, 60], "bad": ["指が 7 本"], "seen": True}]
                return got
        _got, events, said = self.run_draw(Worse, events)
        self.assertTrue(any("直す前の絵に戻します" in m for m in said), "この試験の場面（直す前の絵に戻す回）になっていない")
        first = next(k for k, e in enumerate(events) if e[0] == "redraw")
        before = {e[1] for e in events[:first] if e[0] == "hands"}   # 直す前に確かめたアタリ（候補のどれか。直す前の絵はこの中にある）
        atari = [e for e in events[first:] if e[0] == "preview" and e[1] == "アタリ"]
        self.assertTrue(atari and atari[0][2], [e[:3] for e in atari])   # 確かめ直す前の直しの絵
        self.assertGreater(len(atari), 1, "戻した絵が渡っていない")
        self.assertFalse(atari[1][2])
        self.assertNotEqual(atari[1][3], atari[0][3])
        self.assertIn(atari[1][3], before, "戻した絵が、直す前に確かめたアタリのどれでもない")


class PhaseTagTest(unittest.TestCase):
    """phases.py が窓へ渡す印に、描くレイヤーが入る"""

    def test_layer_of(self):
        self.assertEqual([phases.layer_of(n) for n in phases.NAMES[1:]],
                         ["ラフ画", "アタリ", "線画", "塗り", "塗り", "塗り", "塗り", "塗り", "塗り"])
        self.assertEqual(phases.layer_of("線の仕上げ"), "線画")
        self.assertEqual(phases.layer_of("サムネイル"), "ラフ画")   # 前の名前の記録
        self.assertEqual(pro.kind_of({"phase": "影"}), "塗り")       # layer の無い前の版の印


if __name__ == "__main__":
    unittest.main()
