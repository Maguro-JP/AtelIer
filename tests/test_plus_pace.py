"""Plus の描く様子の筆の速さと、筆の大きさの円の試験。

確かめること:
- Plus の再生（plus_reveal の InkTraceReplay・ColorReplay）は、どの工程も、工程の画材の人の手の速さ × 工程と直しの回数の
  速さの表（tool_motion.stage_speed）の筆の道のりで進む（brush_reveal.Player._paced_step）。前は 1 コマに 1 区切りで、区切りの大きい線の工程は速すぎ、
  区切りの小さい塗りの工程は遅すぎた
- 道のりで進めても、描き終わりの絵は採用した絵と 1 画素も違わない（Plus の確定は、見せた絵と採用した絵が同じことを確かめる）
- Plus の再生の間は、太い筆・広い塗りでも筆の大きさの円が出る（Pro の再生は前のまま、細かい所だけ）
手本は模型が描いた実寸の人物の絵（tests/fixtures/swordswoman-front.png）の頭から胸まで（試験の時間を抑えるため）。
"""
import math
import os
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))

from PIL import Image  # noqa: E402

SAMPLE = ROOT / "tests" / "fixtures" / "swordswoman-front.png"
TICK = 0.016


def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def sample():
    with Image.open(SAMPLE) as im:
        return im.convert("RGB").crop((0, 0, 285, 350))


def player():
    """窓を作らずに _paced_step だけを動かす Player（コマの時刻は試験が決める）"""
    from atelier.paint.brush_reveal import Player
    p = object.__new__(Player)
    p._pace_budget, p._pace_last, p._pace_from = 0.0, None, None
    return p


def play(replay, pace, most=200000, wait_s=120.0):
    """1 コマ 16 ミリ秒で最後まで流す。返すのは (筆を下ろしていたコマの数, 筆が画素を置きながら通った道のり, 最後の絵)。
    筆を上げたコマ（区切りが None のコマ）は数えない。道のりは見せたコマの間ではなく、区切りごとに足す。画素を置かない区切り
    （滑らせる・塗り終えた所を通る運び）は描く速さではなく速く運ぶ（B-387）ので、描く速さの物差しから外す。画素を置いたかを
    知らせない再生（_dirty を持たない）は、どの区切りも数える。
    再生が絵の用意（色のまとめ・裏の塗り）を待つだけのコマ（waiting）は most に数えず、窓と同じく本当の時間を譲る。前は待つコマも
    20 万回に数え、譲らずに回し続けたので、混んだ CI で裏の糸のまとめが終わる前に 20 万回を使い切り、1 コマも描いていない絵を
    「描き終わりの絵」として比べて落ちた（B-464）。最後まで流れなかったときは、描き終わりの絵として返さずに落とす"""
    from atelier.app.window.image_convert import qimage_to_pil
    p = player()
    p._replay = replay
    walked = [0.0, None]
    inner = replay.step
    unknown = object()

    def step():
        before = getattr(replay, "_dirty", unknown)
        tip = inner()
        if tip is None:
            walked[1] = None
        else:
            if walked[1] is not None and (before is unknown or replay._dirty is not before):
                walked[0] += math.dist(walked[1], tip[:2])
            walked[1] = tip[:2]
        return tip
    replay.step = step
    frames, picture, ended, counted = 0, None, False, 0
    deadline = time.monotonic() + wait_s
    while counted < most:
        p._pace_last = time.monotonic() - TICK
        try:
            got = p._paced_step(pace)
        except StopIteration:
            ended = True
            break
        if got is not None:
            picture = got[0]
            if got[1] is None:
                if getattr(replay, "waiting", False):
                    # 窓では次のコマまで 16 ミリ秒空き、その間に裏の糸が進む。ここでも本当の時間を少し譲る
                    if time.monotonic() > deadline:
                        raise AssertionError(f"再生が絵の用意を {wait_s:.0f} 秒待っても描き始めない")
                    time.sleep(0.001)
                    continue
                counted += 1
                continue
        counted += 1
        frames += 1
    if not ended:
        raise AssertionError(f"再生が {most} コマで描き終わらない（描いたコマ {frames}）")
    return frames, walked[0], qimage_to_pil(picture).convert("RGB")


class PlusPaceTest(unittest.TestCase):
    def setUp(self):
        from atelier.paint import tool_motion
        self._fast, tool_motion.FAST = tool_motion.FAST, False   # 速さを測る試験は、高速モード（ATELIER_FAST）でも表の倍率で流す

    def tearDown(self):
        from atelier.paint import tool_motion
        tool_motion.FAST = self._fast

    @classmethod
    def setUpClass(cls):
        app()
        from atelier.ai import plus_pipeline
        cls.guide = sample()
        cls.rows = []
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as folder:
            plus_pipeline.run(_Painter(cls.guide), "a swordswoman in armor, portrait", 7, cls.guide.size, Path(folder),
                              be_inspected=lambda *_a: plus_pipeline.Inspection(),
                              on_stage=lambda im, row: cls.rows.append((im.convert("RGB"), row)))

    def test_plus_is_paced_relative_to_the_human_hand_and_not_slower_than_pro(self):
        from atelier.paint.tool_motion import (PLUS_SPEED, PRO_SPEED, TOOLS, plus_pace_px_s, plus_travel_px_s, px_per_mm,
                                               stage_speed)
        self.assertGreaterEqual(PLUS_SPEED, PRO_SPEED, "Plus の筆が Pro の一番遅い速さより遅い")
        self.assertLessEqual(PLUS_SPEED, 2 * PRO_SPEED, "Plus の筆が Pro とつり合わないほど速い")
        size = (570, 700)
        for key in ("pencil", "color_pencil", "pen", "gpen", "brush"):
            mm_s = plus_pace_px_s(key, size) / px_per_mm(size)
            self.assertAlmostEqual(mm_s / TOOLS[key].speed_mm_s, PLUS_SPEED)
        # Plus の速さの表（2026-12-20 の利用者の指定）: 初回 4 倍・直しの 1 回目 6 倍・直しの 2 回目から 8 倍。Pro とは別の表。
        # Plus の筆は工程の画材の人の手の速さ × この表で進み、上げて移る筆も同じ倍率
        for kind in ("構図ラフ", "アタリ", "線画", "清書", "塗り", "仕上げ"):
            for rounds, x in enumerate((4, 6, 8, 8)):
                with self.subTest(kind=kind, rounds=rounds):
                    self.assertEqual(stage_speed(kind, rounds, plus=True), x)
                    mm_s = plus_pace_px_s("pen", size, kind, rounds) / px_per_mm(size)
                    self.assertAlmostEqual(mm_s / TOOLS["pen"].speed_mm_s, x)
                    self.assertAlmostEqual(plus_travel_px_s(size, kind, rounds) / plus_travel_px_s(size), x / PLUS_SPEED)
            # 直しは初回より遅くならず、回を重ねても遅くならない
            self.assertLessEqual(stage_speed(kind, 0, plus=True), stage_speed(kind, 1, plus=True))
            self.assertLessEqual(stage_speed(kind, 1, plus=True), stage_speed(kind, 2, plus=True))

    def test_every_stage_moves_at_its_pace_and_ends_on_the_accepted_picture(self):
        """構図ラフから仕上げまでの工程を、窓と同じ再生で流す。どの工程も、筆が通った道のり ÷ 筆を下ろしていた時間が工程の速さの
        0.6〜1.1 倍（筆を上げて移る道のりを含むので下は緩く、上は追い越さない）で、最後の絵は採用した絵と同じ"""
        from atelier.paint import pro_layers as pro
        from atelier.paint.plus_reveal import ColorReplay, InkTraceReplay
        from atelier.paint.tool_motion import plus_pace_px_s, plus_travel_px_s
        before = Image.new("RGB", self.guide.size, "white")
        seen = []
        for image, row in self.rows:
            layer = row["numbers"].get("display_layer")
            if not layer:
                continue
            after = image.resize(self.guide.size) if image.size != self.guide.size else image
            tool = row["numbers"]["tool"]
            if layer in pro.COLOR_KINDS:
                replay = ColorReplay(before, after)
            else:
                replay = InkTraceReplay(before, after, row["drawing_strokes"], image.size)
            # 窓と同じく、Plus の速さの表の初回の値で進める
            pace = plus_pace_px_s(tool, after.size, layer, 0)
            replay.pace_px_s = pace
            replay.travel_px_s = plus_travel_px_s(after.size, layer, 0)
            frames, path, last = play(replay, pace)
            with self.subTest(layer=layer):
                self.assertEqual(last.tobytes(), after.tobytes(), "描き終わりの絵が採用した絵と違う")
                if path > 0.5 * pace:   # 0.5 秒より短い道のりの工程は、筆を上げる間の割合が大きいので速さを測らない
                    speed = path / (frames * TICK)
                    self.assertLess(speed, 1.1 * pace, f"{layer} の筆が速すぎる（{speed:.0f} 画素／秒、速さ {pace:.0f}）")
                    self.assertGreater(speed, 0.6 * pace, f"{layer} の筆が遅すぎる（{speed:.0f} 画素／秒、速さ {pace:.0f}）")
            seen.append(layer)
            before = after
        from atelier.ai import plus_pipeline
        self.assertEqual(seen, list(plus_pipeline.PLUS_LINES + plus_pipeline.PLUS_COLORS))   # 細部は Plus でまだ描かない（PLUS_NOT_YET）

    def test_a_long_wait_for_the_color_groups_still_ends_on_the_accepted_picture(self):
        """色のまとめ（裏の糸）が、再生のコマの上限より長く終わらなくても、再生は待ってから塗り、描き終わりの絵は採用した絵と同じ
        （B-464）。CI で、ハイライトのまとめを待つコマだけで 20 万回を使い切り、1 コマも描いていない絵を比べて落ちた。ここでは
        まとめを、上限（most）を超えるコマを待つまで止めて、同じ形を毎回作る"""
        import threading
        from atelier.paint.plus_reveal import ColorReplay
        from atelier.paint.tool_motion import plus_pace_px_s, plus_travel_px_s
        most = 1000   # この絵を描き終えるのに 400 コマほど（待つコマを除く）
        gate = threading.Event()

        class Held(ColorReplay):
            def _groups(self):
                gate.wait(60)
                return super()._groups()

        after = self.guide.crop((80, 40, 200, 160))
        replay = Held(Image.new("RGB", after.size, "white"), after)
        waited = [0]
        inner = replay.step

        def step():
            tip = inner()
            if replay.waiting:
                waited[0] += 1
                if waited[0] > most:
                    gate.set()
            return tip
        replay.step = step
        pace = plus_pace_px_s("brush", after.size, "ハイライト", 0)
        replay.pace_px_s = pace
        replay.travel_px_s = plus_travel_px_s(after.size, "ハイライト", 0)
        frames, _path, last = play(replay, pace, most=most)
        self.assertEqual(last.tobytes(), after.tobytes(), "描き終わりの絵が採用した絵と違う")
        self.assertGreater(waited[0], most, "まとめを待ったコマが上限を超えていない（試験の形が崩れた）")
        self.assertGreater(frames, 0)

    def test_paint_uses_a_thick_brush_and_ends_on_the_same_picture(self):
        """塗りは、粒やぼけで散った同じ色の点ごとに筆を細らせず、太い筆で少ない道のりで塗る（ColorReplay.close_px）。
        前の塗り方（close_px = 0）と描き終わりの絵は 1 画素も違わない"""
        from atelier.paint.plus_reveal import ColorReplay
        image = next(im for im, row in self.rows if row["numbers"].get("display_layer") == "塗り")
        before = Image.new("RGB", image.size, "white")
        got = {}
        for close in (0, None):
            replay = ColorReplay(before, image)
            if close is not None:
                replay.close_px = close
            path, laid, last = 0.0, 0.0, None
            for tip in replay.steps:
                put = replay.take_dirty() is not None
                if tip is None:
                    last = None
                    continue
                if last is not None:
                    path += math.dist(last, tip[:2])
                    laid += math.dist(last, tip[:2]) * put
                last = tip[:2]
            got[close] = (path, replay.current.tobytes(), laid)
        self.assertEqual(got[None][1], image.tobytes())
        self.assertEqual(got[0][1], got[None][1], "太い筆にして描き終わりの絵が変わった")
        # 前は「close_px = 0 の 0.6 倍より短い」で見た（13,510 → 7,959 画素）。残りを幅に合う太さの筆で塗る直し（B-790）で、
        # close_px = 0 の側も 6,463 画素まで短くなり、比では測れなくなった。道のりそのものを、前の値より短い上限で見る
        self.assertLess(got[None][0], 7000, f"筆の道のりが長い（close_px = 0 は {got[0][0]:.0f}、今は {got[None][0]:.0f}）")
        self.assertLessEqual(got[None][2], got[0][2], "太い筆にして、色を置く道のりが延びた")

    def test_one_frame_never_jumps_far_ahead_of_the_pace(self):
        """大きな区切り（1 区切りで 60 画素）の再生も、1 コマに進む道のりは速さ × 16 ミリ秒ほどに抑え、足りない分は筆を止めて待つ"""
        class Jumpy:
            pace_px_s = 600.0

            def __init__(self):
                self.steps = iter([(60.0 * i, 10.0, 3) for i in range(20)])

            def step(self):
                return next(self.steps)

            def picture(self):
                from PySide6.QtGui import QImage
                return QImage(4, 4, QImage.Format_RGB32)

        frames, path, _ = play(Jumpy(), Jumpy.pace_px_s)
        self.assertAlmostEqual(path, 60.0 * 19)
        self.assertGreaterEqual(frames * TICK, 0.9 * path / Jumpy.pace_px_s, "大きな区切りの再生が速さを追い越した")


class PlusRingTest(unittest.TestCase):
    def setUp(self):
        from atelier.paint import tool_motion
        self._fast, tool_motion.FAST = tool_motion.FAST, False   # 速さを測る試験は、高速モード（ATELIER_FAST）でも表の倍率で流す

    def tearDown(self):
        from atelier.paint import tool_motion
        tool_motion.FAST = self._fast

    def test_plus_replay_shows_the_brush_ring_on_a_thick_brush(self):
        """Plus の塗りの筆（太い筆）でも、描いている間は筆の大きさの円が出る。枠と小窓は細かい所だけ"""
        from tests.test_detail_inset import make_canvas
        from atelier.paint.brush_reveal import Player
        from atelier.paint.plus_reveal import ColorReplay
        from atelier.paint.tool_motion import plus_pace_px_s
        c = make_canvas(285, 350)
        after = sample()
        replay = ColorReplay(Image.new("RGB", after.size, "white"), after)
        replay.pace_px_s = plus_pace_px_s("brush", after.size)
        # 色のまとめは裏の糸で動き、終わるまで筆は上げたまま待つ（#437）。窓では 16 ミリ秒ごとのコマの間に裏の糸が進むが、
        # この試験は間を空けずに _tick を呼ぶので、画面の糸が GIL を取り続けてまとめが 15 秒ほどに延び、20000 コマを
        # 待つだけで使い切って太い筆の所まで来なかった。見るのは筆の円なので、まとめが終わってから流す
        self.assertTrue(replay._ready.wait(60), "色のまとめが 60 秒で終わらない")
        p = Player(c)
        p.timer.stop()
        p._start_replay = replay
        p._start(None, after, False)
        p.timer.stop()
        drawn = ring = thick = 0
        for _ in range(20000):
            p._pace_last = time.monotonic() - TICK
            p._tick()
            if p._replay is None:
                break
            tip = c._detail.tip if getattr(c, "_detail", None) is not None else None
            if tip is not None and p.tip_item is not None and p.tip_item.isVisible():
                drawn += 1
                ring += int(c._detail.ring_visible())
                thick += int(2 * tip[2] * c._detail.scale() > 20)
        self.assertGreater(thick, 0, "太い筆の所を通っていない")
        self.assertEqual(ring, drawn, f"描いている {drawn} コマのうち {drawn - ring} コマで筆の円が出ていない")
        self.assertFalse(c._detail.ring_visible(), "描き終えたのに円が残った")

    def test_pro_thick_brush_shows_ring_but_no_frame(self):
        """ring を渡さない再生（Pro）も、太い筆の間は筆の大きさの円（外縁）だけを出し、枠と小窓は出さない（B-362）。
        前はこの試験が「Pro の太い筆では円も出さない」を確かめていて、Pro でどこを描いているか分からない形を止めなかった"""
        from tests.test_detail_inset import Clock, make_canvas
        from atelier.paint.detail_inset import DetailInset
        c = make_canvas(1200, 1200)
        c._detail = d = DetailInset(c, clock=Clock())
        for i in range(30):
            d.clock.t += TICK
            c.show_detail(100 + i * 30, 600, 60)
        self.assertTrue(d.ring_visible(), "Pro の太い筆で筆の円が出ていない")
        self.assertFalse(d.visible(), "太い筆で枠を出した")
        for i in range(30):
            d.clock.t += TICK
            c.show_detail(100 + i * 30, 600, 60, ring=True)
        self.assertTrue(d.ring_visible())
        self.assertFalse(d.visible(), "太い筆で枠を出した")
        self.assertTrue(d.widget is None or not d.widget.isVisible(), "太い筆で小窓を出した")
        d.hide()
        self.assertFalse(d.ring_visible())


class _Painter:
    model = "fake"

    def __init__(self, image):
        self.image = image

    def paint(self, *_a, **_k):
        return self.image.copy()


if __name__ == "__main__":
    unittest.main()
