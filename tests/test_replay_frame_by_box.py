"""筆の見せ方（Plus の塗り・線、Pro の色の工程）で、画面のスレッドがコマごとに変わった所だけを写すことを確かめる試験。

前は毎コマ、絵全体（768×1152 で 3.5 MB）を何回も写して差を取り、QImage を作り直してレイヤー全体を描き直していた。
Plus の実寸の絵では画面のスレッドがコマの間ずっと埋まり（120 秒の間の 86%）、筆の見せ方が窓の重さで遅れた。
いまは筆が画素を置いた所の箱（take_dirty・take_box）だけを、同じ決まりで写す。確かめること:
- 箱は、そのコマで変わった画素を全部囲む（囲みの外で変わった画素は 0）
- 配列から作る QImage（qimage_from_rgb_array）は、前の作り方（qimage_from_pil）と 1 バイトも違わない
- Plus の窓の経路で、筆の途中のレイヤーの画素は毎コマ、前の作り方（絵全体の差から作る）と 1 バイトも違わず、
  QImage は初めのコマのあとは作り直さない
- Pro の色の工程（ReplayJob を ToolPlayer で進める）で、工程のレイヤーの画素は毎コマ筆の画素と 1 バイトも違わない
"""
import os
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image, ImageChops, ImageDraw  # noqa: E402

SAMPLE = ROOT / "tests" / "fixtures" / "swordswoman-front.png"


def _guide(size=(200, 240)):
    with Image.open(SAMPLE) as im:
        return im.convert("RGB").crop((140, 0, 140 + size[0], size[1]))


def _app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def _bytes(img):
    from PySide6.QtGui import QImage
    img = img.convertToFormat(QImage.Format_RGBA8888)
    w, h = img.width(), img.height()
    return np.frombuffer(bytes(img.constBits()), np.uint8).reshape(h, img.bytesPerLine())[:, :w * 4].tobytes()


def _old_ink(before, current):
    """前の paint_into が毎コマ作っていた、筆の途中のレイヤーの絵"""
    from atelier.app.window.image_convert import qimage_from_pil
    fields = ImageChops.difference(before, current).split()
    ink = current.convert("RGBA")
    ink.putalpha(ImageChops.lighter(ImageChops.lighter(fields[0], fields[1]), fields[2]).point(lambda p: 255 if p else 0))
    return qimage_from_pil(ink)


def _same_light(layer_image, before, frame):
    """影・明暗の筆の途中のレイヤー（#449 から色ではなく明度の膜）が、前の作り方と同じ所に置かれ、同じ見え方になるか。
    置く所は前と同じく筆が変えた画素だけ。膜を筆を入れる前の見え方に重ねると、そのコマの絵と 2 以内でそろう
    （results_and_progress の light の判定と同じ幅。膜の丸めで 1 ずつ違う）"""
    from atelier.app.window.image_convert import qimage_to_pil, qimage_to_pil_rgba
    film = np.asarray(qimage_to_pil_rgba(layer_image)).astype(np.float32)
    b = np.asarray(before.convert("RGB")).astype(np.float32)
    f = np.asarray(qimage_to_pil(frame).convert("RGB")).astype(np.float32)
    drawn = (b != f).any(axis=2)
    if not np.array_equal(film[..., 3] > 0, drawn):
        return False
    a = film[..., 3:4] / 255.0
    over = b * (1.0 - a) + film[..., :3] * a
    return float(np.abs(over - f).max()) <= 2.0 if drawn.any() else True


class DirtyBoxTest(unittest.TestCase):
    def _walk(self, replay, now):
        """replay のコマを最後まで進め、コマごとに変わった画素が箱の外に無いかを数える。返りは (コマの数, 箱の外の画素)"""
        prev = now().copy()
        frames = outside = 0
        replay.take_dirty()
        for _ in replay.steps:
            cur = now()
            changed = (cur != prev).any(axis=2)
            box = replay.take_dirty()
            if changed.any():
                self.assertIsNotNone(box)
                x0, y0, x1, y1 = box
                changed[y0:y1, x0:x1] = False
                outside += int(changed.sum())
            prev = cur.copy()
            frames += 1
        return frames, outside

    def test_color_replay_box_covers_every_changed_pixel(self):
        _app()
        from atelier.ai import light_steps
        from atelier.paint import plus_reveal
        guide = _guide()
        after = light_steps.split(guide)["塗り"]
        replay = plus_reveal.ColorReplay(Image.new("RGB", guide.size, (250, 248, 244)), after)
        frames, outside = self._walk(replay, lambda: replay._now)
        self.assertGreater(frames, 50)
        self.assertEqual(outside, 0)
        self.assertEqual(replay._now.tobytes(), np.asarray(after).tobytes())

    def test_ink_trace_box_covers_every_changed_pixel(self):
        _app()
        from atelier.paint import plus_reveal
        before = Image.new("RGB", (160, 200), "white")
        after = before.copy()
        g = ImageDraw.Draw(after)
        g.ellipse((20, 20, 140, 180), outline=(10, 10, 10), width=3)
        g.line((30, 100, 130, 110), fill=(10, 10, 10), width=2)
        strokes = [{"points": [(20 + 60 * (1 + np.cos(t)), 100 + 80 * np.sin(t), 1.0) for t in np.linspace(0, 6.28, 40)]}]
        replay = plus_reveal.InkTraceReplay(before, after, strokes, after.size)
        frames, outside = self._walk(replay, lambda: np.asarray(replay.current))
        self.assertGreater(frames, 10)
        self.assertEqual(outside, 0)

    def test_ahead_gives_the_same_frames_as_painting_on_the_window_thread(self):
        """裏の糸で先に塗る形（ahead）のコマは、画面の糸で塗る形（_paint）と、筆先・置いた画素・最後の絵まで同じ"""
        import zlib
        _app()
        from atelier.ai import light_steps
        from atelier.paint import plus_reveal
        guide = _guide()
        after = light_steps.split(guide)["塗り"]
        before = Image.new("RGB", guide.size, (250, 248, 244))

        def frames(replay):
            out = []
            for tip in replay.steps:
                out.append((tip, zlib.crc32(replay._now.tobytes()), replay.color, replay.stage, replay.last_capsule))
            return out
        # 画面の糸の _paint は、色のまとめ（裏の糸）を待たずに筆を上げたままのコマ（None）を返す（#437）。まとまるのを待ってから
        # 受け取り、待つコマを挟まない形で比べる
        painting = plus_reveal.ColorReplay(before, after)
        self.assertTrue(painting._ready.wait(120), "色のまとめが終わらない")
        want = frames(painting)
        # 未表示のコマの上限（ahead_limit、#485）で裏の塗りは表示を待つので、先に塗り終えさせる形はこの比べの間だけ上限を外す
        with patch.object(plus_reveal.ColorReplay, "ahead_limit", 10 ** 9):
            ahead = plus_reveal.ColorReplay(before, after, ahead=True)
        self.assertTrue(ahead._ahead_done.wait(120), "裏の塗りが終わらない")
        got = frames(ahead)   # 裏の塗りが先に終わっているので、待つコマ（None）は挟まらない
        self.assertGreater(len(want), 50)
        self.assertEqual(got, want)
        self.assertEqual(ahead._now.tobytes(), np.asarray(after).tobytes())
        # 裏の塗りが追いつく前から受け取ると、待つコマ（None）が挟まる。待つコマは画素を変えず、それを除けば同じコマ
        racing = plus_reveal.ColorReplay(before, after, ahead=True)
        got, last = [], zlib.crc32(racing._now.tobytes())
        for tip in racing.steps:
            crc = zlib.crc32(racing._now.tobytes())
            if tip is None:
                self.assertEqual(crc, last, "待つコマで画素が変わった")
            got.append((tip, crc, racing.color, racing.stage, racing.last_capsule))
            last = crc
        self.assertEqual([f for f in got if f[0] is not None], [f for f in want if f[0] is not None])

    def test_ahead_frames_do_not_hold_the_window_thread(self):
        """実寸の人物の絵（570×700）の塗りで、1 コマを出す秒。画面の糸で塗る形は形の通り道を計算するコマが 1 秒を超えた
        （手元の測定で 2.8 秒）。裏の糸で先に塗る形は、並んだコマを写すだけ"""
        _app()
        from atelier.ai import light_steps
        from atelier.paint import plus_reveal
        with Image.open(SAMPLE) as im:
            guide = im.convert("RGB")
        after = light_steps.split(guide)["塗り"]
        replay = plus_reveal.ColorReplay(Image.new("RGB", guide.size, (250, 248, 244)), after, ahead=True)
        worst, frames = 0.0, 0
        steps = replay.steps
        while True:
            t0 = time.perf_counter()
            try:
                tip = next(steps)
            except StopIteration:
                break
            worst = max(worst, time.perf_counter() - t0)
            frames += 1
            if tip is None:
                time.sleep(0.004)   # 窓のコマの間（裏の塗りを待つコマで、画面の糸が回り続けない）
        print(f"\n1 コマの一番長い秒: {worst:.3f}（{frames} コマ）", file=sys.stderr)
        self.assertEqual(replay._now.tobytes(), np.asarray(after).tobytes())
        self.assertLess(worst, 0.5)

    def test_frame_image_is_byte_identical(self):
        _app()
        from atelier.app.window.image_convert import qimage_from_pil, qimage_from_rgb_array
        for h, w in ((1152, 768), (7, 5), (3, 1)):
            a = np.random.default_rng(h).integers(0, 256, (h, w, 3), dtype=np.uint8)
            old, new = qimage_from_pil(Image.fromarray(a.copy(), "RGB")), qimage_from_rgb_array(a)
            self.assertEqual(old.format(), new.format())
            self.assertEqual(bytes(old.constBits()), bytes(new.constBits()))


class ProReplayLayerTest(unittest.TestCase):
    def test_layer_matches_brush_pixels_every_frame(self):
        """Pro の色の工程: ToolPlayer が毎コマ写したレイヤーの画素は、筆が置いた画素（ReplayJob._layer）と同じ"""
        _app()
        from atelier.paint.canvas import Canvas
        from atelier.paint.replay_job import ReplayJob
        from atelier.paint.tool_player import ToolPlayer
        guide = _guide((160, 200))
        c = Canvas()
        c.resize(400, 400)
        c.new_canvas(*guide.size)
        c.add_layer()
        before = Image.new("RGB", guide.size, "white")
        existing = np.zeros((guide.height, guide.width, 4), np.uint8)
        job = ReplayJob(before, guide, existing, below=before, opaque=True)
        player = ToolPlayer(c, threaded=False)
        player.start(job, c.current)
        end = time.time() + 120
        while not job._planned and time.time() < end:
            time.sleep(0.01)
        frames = images = remade = 0
        last = None
        while player.active() and frames < 100000:
            player.step(1 / 60)
            frames += 1
            if player.active() and job._layer is not None:
                i = c.tool_work_layer()
                img = c.layers[i].image
                remade += img is not last   # 前のコマと別の QImage（参照を持つので、id の使い回しで見落とさない）
                last = img
                self.assertEqual(_bytes(img), job._layer.tobytes(), f"{frames} コマ目")
                images += 1
        self.assertFalse(player.active())
        self.assertIsNone(player.error)
        self.assertGreater(images, 20)
        # 途中のコマは同じ QImage に箱だけを写す（作り直すのは初めのコマだけ）
        self.assertLessEqual(remade, 2, remade)


class PlusWindowInkTest(unittest.TestCase):
    def test_brushed_layer_matches_old_full_frame_every_tick(self):
        """Plus の窓の経路: 筆の途中のレイヤーは毎コマ、前の作り方（絵全体の差）と同じ画素。QImage は作り直さない"""
        from atelier.ai.plus_pipeline import Inspection
        from atelier.app.settings import PLUS
        from atelier.app.window.image_convert import qimage_to_pil
        from atelier.paint import brush_reveal
        from atelier.paint import pro_layers as pro
        from tests.test_proposals import Flow, choose

        class T(Flow):
            def runTest(self):
                pass
        t = T()
        t.setUp()
        self.addCleanup(t.tearDown)
        w = t.w
        guide = _guide((160, 200))
        t.painter.paint = lambda prompt, seed, **kw: guide.copy()
        w.feature_tour = lambda *a: None
        w.size_pick.addItem("160×200 test", guide.size)
        w.size_pick.setCurrentIndex(w.size_pick.count() - 1)
        choose(w, PLUS)
        checked, wrong, remade, last = [0], [], [0], [None]
        tick = brush_reveal.Player._tick

        def watch(player):
            tick(player)
            replay = player._replay
            presented = getattr(replay, "plus_presented", None)   # 窓の見張り（Guard）が、見せたコマを持つ
            frame = getattr(getattr(presented, "__self__", None), "last_frame", None)
            if player._paint_into is None or frame is None or not player.active():
                return
            layer = w.canvas.layers[-1]
            before = qimage_to_pil(replay.paper)
            want = _old_ink(before, qimage_to_pil(frame))
            checked[0] += 1
            remade[0] += layer.image is not last[0]
            last[0] = layer.image
            if layer.name in pro.LIGHT_KINDS and not _same_light(layer.image, before, frame):
                wrong.append((layer.name, checked[0]))
            elif layer.name not in pro.LIGHT_KINDS and _bytes(layer.image) != _bytes(want):
                wrong.append((layer.name, checked[0]))
        # 筆の見せ方のタイマーは、作ったときの _tick に繋がっている。窓の 1 つの Player を、確かめる口に繋ぎ直す
        player = w._player()
        player.timer.timeout.disconnect()
        player.timer.timeout.connect(lambda: watch(player))
        with patch("atelier.ai.plus_pipeline.inspect", return_value=Inspection(unknown=("検品のテスト代替",))):
            t.draw("still life")
        w._player().finish()
        self.assertGreater(checked[0], 50)
        self.assertEqual(wrong, [])
        # 作り直すのは工程（筆の途中のレイヤー）ごとの初めのコマだけ。Plus の工程は 6 つ
        self.assertLessEqual(remade[0], 12, f"筆の途中のレイヤーの QImage を {remade[0]} 回作り直した（{checked[0]} コマ）")
        with Image.open(w.batch[0]) as im:
            self.assertEqual(im.convert("RGB").tobytes(), guide.tobytes())


if __name__ == "__main__":
    unittest.main()
