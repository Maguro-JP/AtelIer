"""Pro モードの 1 枚を、人の描き方と同じレイヤー（下から 紙・ラフ画・アタリ・線画・清書・塗り）で描く（利用者の決まり、2026-12-05）。

本物の窓（offscreen の Window）に、phases.draw が渡すのと同じ印の付いた工程の絵を順に流し、数で確かめる:
- レイヤーの名前と順。紙は前の絵があるキャンバスにだけ足す。新規レイヤーは一番上に足し、名前に工程の番号を入れない
- 各時点の不透明度と表示（アタリでラフ画 0.4、線画でアタリ 0.4・ラフ画 0.15、色でラフ画とアタリを隠す）
- 線のレイヤーは線だけ（透明な画素が大半。前は白い紙ごとの不透明な絵で塗っていた）
- 工程の絵は手本で、レイヤーには道具（atelier/paint/tool_queue.py）が描く。色の工程で見えている絵（canvas.flatten）は
  工程の絵に近い（道具で描くので同じにはならない。差の平均で見る）。模型の絵はレイヤーに貼らない
- 同じ種類の絵でレイヤーが増えない。描き終わりは Pro のレイヤーを残して前の絵を置き換え、元に戻すで戻る（工程 1 つぶんが 1 手）
- 工程の絵が届くたびに道具のストロークが 1 本以上描かれる。道具で描けないときは黙らずに知らせる
"""
from tests.test_pro_draw_with_tools import drain  # noqa: E402
import os
import sys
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
# 道具で描いた見えている絵と手本の、色の差の平均の上限（0〜255）。道具の線の太さ・塗りの筆の跡の分だけ違う
PAINT_MAD = 12.0
LINE_MAD = 6.0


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
        self.w.PRO_TOOL_THREADED = False   # 道具のコマは試験が進める（drain）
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
        """工程の絵を 1 枚、描いている途中の窓に渡し（Job の preview と同じ入口）、道具が描き終えるまでコマを進める。
        frames には、その工程で道具が描いたストロークの数を入れる"""
        img = img.copy()
        img.info[phases.PHASE_TAG] = {"phase": phase, "no": k, "need": len(SEQ), "total": k, "layer": LAYER.get(phase, "塗り")}
        self.w.thread = object()   # 描いている間だけ受け取る
        self.w.show_preview(img)
        drain(self.w)
        self.qapp.processEvents()
        if frames is not None:
            frames[f"{k}:{phase}"] = self.w._phase_player.log[-1]["strokes"]
        return img

    def undo_steps(self) -> int:
        """この窓の道具が描いた工程の数（工程 1 つぶんが元に戻すの 1 手）"""
        pl = getattr(self.w, "_phase_player", None)
        return 0 if pl is None else len(pl.log)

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
        # 5. 色の工程では、見えている絵は工程の絵に近い（道具で描くので同じにはならない）
        for key in ("5:下塗り", "6:影", "7:仕上げ"):
            _st, shown, img = seen[key]
            self.assertLess(mad(shown, img), PAINT_MAD, key)
        # 6. 線画の時点の見えている絵も線画の絵に近い（薄いラフ・アタリが透ける分と、道具の線の太さの分だけ違う）
        self.assertLess(mad(seen["4:線画"][1], SEQ[3][1]), LINE_MAD)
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
        # 9. 元に戻すは工程 1 つぶんが 1 手。工程の数だけ戻すと Pro のレイヤーは全部消え、前の大きさのキャンバスに戻る
        self.assertEqual(len(w.canvas.undo_stack) - undo0, self.undo_steps())
        self.assertEqual(self.undo_steps(), len(SEQ))
        w.canvas.undo()   # 最後の工程（仕上げ）の 1 手を戻しても、レイヤーの並びは残る
        self.assertIn("塗り", [l.name for l in w.canvas.layers])
        for _ in range(len(SEQ) - 1):
            w.canvas.undo()
        self.assertEqual([l.name for l in w.canvas.layers], base)
        # 10. 道具: 工程の絵が届くたびに、ストロークが 1 本以上描かれる（線画・塗りでも）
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
        drain(w)
        self.assertEqual(self.state(), [("紙", 1.0, True), ("ラフ画", 0.15, False), ("アタリ", 0.4, False), ("線画", 1.0, True),
                                        ("塗り", 1.0, True)])
        # キャンバスの大きさは変えない（道具で描いたレイヤーを引き伸ばすと、道具の経路の外で画素が変わる）。描き終わりの絵は
        # キャンバスの大きさに収めた手本として読み、道具で近づける。模型の絵は貼らない
        from atelier.paint import pro_layers as pro
        from atelier.paint.tool_ops import rgb_on_white
        self.assertEqual(w.canvas.size_px(), (150, 150))
        want = Image.fromarray(rgb_on_white(pro.fit(final, (150, 150))))   # 余りは透明（紙の白が見える）
        self.assertLess(mad(self.flat(), want), PAINT_MAD)   # 見えている絵は最後の絵に近い
        self.assertEqual(w.canvas.layers[w.canvas.current].name, "塗り")
        w.canvas.undo()   # 描き終わりの絵へ近づけた 1 手を戻す
        w.canvas.undo()   # 置き換える前（前の絵の上に Pro のレイヤー）
        self.assertEqual([l.name for l in w.canvas.layers][:2], [n for n, _v in before])
        self.assertIn("塗り", [l.name for l in w.canvas.layers])
        for _ in range(len(SEQ)):   # 描き始める前（工程 1 つぶんが 1 手）
            w.canvas.undo()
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
        drain(w)
        self.assertEqual(self.state(), [("紙", 1.0, True), ("ラフ画", 0.15, False), ("アタリ", 0.4, False), ("線画", 1.0, True)])
        self.assertLess(mad(self.flat(), final), LINE_MAD)

    def test_pencil_layers_have_no_color(self):
        """ラフ画のレイヤーは鉛筆の線だけ。色の付いた絵が届いても色を捨てて明るさだけにする。
        アタリは色鉛筆の線なので色を残す（2026-12-05 の設計。前はアタリも鉛筆として色を捨てていた）"""
        self.send("ラフ画", colored(0), 1)
        self.send("アタリ", colored(1), 2)
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        spreads = {}
        for name in ("ラフ画", "アタリ"):
            a = np.asarray(qimage_to_pil_rgba(self.layer(name).image)).astype(np.int16)
            inked = a[..., 3] > 0
            self.assertTrue(inked.any(), name)
            spreads[name] = (a[..., :3].max(axis=2) - a[..., :3].min(axis=2))[inked]
        self.assertLessEqual(int(spreads["ラフ画"].max()), 2, "ラフ画のレイヤーに色がある")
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
        self.assertIn("ラフ画・アタリ・線画", note)
        self.assertIn("元に戻すで消せます", note)

    def test_brush_failure_is_told(self):
        """道具の操作が作れなかったら、模型の絵を代わりに貼らず、描けなかったことを 1 行知らせ、次の工程は描く"""
        import atelier.paint.tool_player as tp
        real = tp.ToolJob.first_ops

        def broken(job, *a, **k):
            if job.tool == "pencil":
                raise ImportError("No module named 'scipy'")
            return real(job, *a, **k)
        with mock.patch.object(tp.ToolJob, "first_ops", broken):
            self.send("ラフ画", SEQ[0][1], 1)
            self.send("アタリ", SEQ[1][1], 2)
        told = [m for m in self.said if "道具で描けなかった所があります" in m]
        self.assertEqual(len(told), 1, self.said[-3:])
        self.assertIn("scipy", told[0])
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        rough = np.asarray(qimage_to_pil_rgba(self.layer("ラフ画").image))
        self.assertEqual(int((rough[..., 3] > 0).sum()), 0)   # 描けなかった工程のレイヤーに模型の絵を貼らない
        self.assertGreater(self.w._phase_player.log[-1]["strokes"], 0)   # 次の工程（アタリ）は描いた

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
                    # 余白（fit の透明）を紙と読まず、手本の線を道具の線で覆った（覆った割合は道具の記録の最後の近さ）
                    self.assertGreater(int((alpha > 0).sum()), 500, (size, phase))
                    self.assertGreaterEqual(self.w._phase_player.log[-1]["scores"][-1]["cover"], 0.9, (size, phase))
                self.assertGreater(frames["2:アタリ"], 0)   # アタリの道具のストローク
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
        drain(w)
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        alpha = np.asarray(qimage_to_pil_rgba(self.layer("線画").image))[..., 3]
        self.assertGreater(int((alpha > 0).sum()), 1000)
        self.assertEqual(w._phase_player.log[-1]["name"], "線画")   # 最後の線は線画のレイヤーに線の道具で描き足した
        self.assertGreaterEqual(w._phase_player.log[-1]["scores"][-1]["cover"], 0.9)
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
        drain(w)
        self.assertIn("塗り", [l.name for l in w.canvas.layers])
        rec = {"job": {"text": "x", "seeds": [1]}, "kind": "draw", "label": "x"}
        with mock.patch.object(pause_keep, "info", lambda k: rec), mock.patch.object(pause_keep, "clear", lambda k: None), \
                mock.patch.object(QThread, "start", lambda self_: None):
            self.assertTrue(w.resume_paused("k"))
        w.thread = None
        second = self.d / "b.png"
        Image.new("RGB", (200, 300), (10, 120, 60)).save(second)
        w.place(str(second))
        drain(w)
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
        self.kept = None
        if undone:
            w.thread = object()
            w.on_one("1girl", str(path))
            drain(w)
        else:
            from atelier.app.window.image_convert import qimage_to_pil_rgba
            self.kept = [(l, np.asarray(qimage_to_pil_rgba(l.image)).copy()) for l in w.canvas.layers]
            (keep / "progress.json").write_text(json.dumps(
                {"state": "running", "phase": "下塗り", "step": "下塗り／描く", "no": 4, "total": 5, "need": 9,
                 "left": ["手: 指の数が違います"], "images": [str(path)], "names": ["下塗り"], "image": str(path)},
                ensure_ascii=False), encoding="utf-8")
            w.studio.last_phase_keep = str(keep)
            w.thread = None
            got = w._put_stopped_phases()
            self.assertIsNotNone(got)
            self.assertFalse(w._phase_player.active())   # 止めたあとに道具を動かさない
            drain(w)
        self.qapp.processEvents()
        return path

    def test_undone_run_shows_the_last_picture(self):
        """崩れが残って終わった回: Pro のレイヤーを残したまま、見えている絵をその回で最後に描けた絵にそろえる。
        検品を通っていない模型の絵は、隠したレイヤーにも置かない（道具がまだ描いていない絵がレイヤーの欄に見えた）。「出来た」とは出さない"""
        final = colored(3)
        self._ended_with(final, undone=True)
        names = [l.name for l in self.w.canvas.layers]
        self.assertLess(mad(self.flat(), final), PAINT_MAD, names)   # 最後の絵へ道具で近づけた
        for k in ("ラフ画", "アタリ", "線画", "塗り"):   # この回で描いた工程のレイヤーは全部残る（SEQ に清書の工程は無い）
            self.assertIn(k, names)
        hidden = [l for l in self.w.canvas.layers if l.name == "検品を通っていない絵"]
        self.assertEqual([], hidden)
        self.assertFalse([m for m in self.said if "描けました" in m or "出来ました" in m], self.said[-5:])

    def test_stopped_run_keeps_what_the_tools_drew(self):
        """止めた回: 見えるレイヤーは道具が止めた所まで描いたまま（止めた所までの模型の絵を貼らない・描き足さない）。
        止めた所までの模型の絵は、隠したレイヤーにも置かない（工程の記録のフォルダーとライブラリーに残る）"""
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        final = colored(4)
        self._ended_with(final, undone=False)
        for layer, before in self.kept:
            self.assertTrue(np.array_equal(before, np.asarray(qimage_to_pil_rgba(layer.image))), layer.name)
        stopped = [l for l in self.w.canvas.layers if l.name.startswith("止めた所までの絵") or l.name.startswith("工程 ")]
        self.assertEqual([], stopped)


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
        # アタリの工程の鉛筆の下描きはラフ画のレイヤー（tool pencil）、色鉛筆の線はアタリのレイヤー（tool color_pencil）
        self.assertEqual([t["layer"] for t in early],
                         ["ラフ画" if t["tool"] == "pencil" else t["phase"] for t in early], early)
        self.assertEqual({(t["layer"], t["tool"]) for t in early}, {("ラフ画", "pencil"), ("アタリ", "color_pencil")}, early)
        # ラフ画は鉛筆の線だけ（色が無い）
        a = np.asarray(imgs[0].convert("RGB")).astype(np.int16)
        self.assertLess(float(((a.max(axis=2) - a.min(axis=2)) >= 15).mean()), 0.01)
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


class PhaseTagTest(unittest.TestCase):
    """phases.py が窓へ渡す印に、描くレイヤーが入る"""

    def test_layer_of(self):
        self.assertEqual([phases.layer_of(n) for n in phases.NAMES[1:]],
                         ["ラフ画", "アタリ", "線画", "清書", "塗り", "塗り", "塗り", "塗り", "塗り", "塗り"])
        self.assertEqual(phases.layer_of("線の仕上げ"), "線画")
        self.assertEqual(phases.layer_of("サムネイル"), "ラフ画")   # 前の名前の記録
        self.assertEqual(pro.kind_of({"phase": "影"}), "塗り")       # layer の無い前の版の印


if __name__ == "__main__":
    unittest.main()
