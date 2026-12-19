"""Plus の再生は、一度に 1 本・1 色・1 か所を描き、点を打たず、描き終えたら待たずに終える（#453 の設計）。

確かめること（どれも Issue の再現の形のまま）:
- 1 コマに現れる色は 1 色だけ。前は隣の別の色の細い筋を、今の色の筆が一緒に置いた（#436）。色を替えるときは筆を上げる
- 太い筆の残りを 1 画素の筆で 1 点ずつ打たない（#433）。模型の絵の塗りで、半径 1 画素より細い筆の区切りが 0
- 同じ広さの色は、今の筆先に近い色から塗る。前は番号の順で、絵の端から端へ筆を上げて往復した（#448）
- 線の再生は、描き終えたらそこで終える。前は 45 コマに届くまで、同じ絵を出し続けた（#460）
- 塗りの初めのコマで、裏の糸の色のまとめを画面の糸で待たない（#437）
どれも描き終わりの絵は採用した絵と 1 画素も違わない。
"""
import math
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from tests.test_plus_pace import app, play, sample  # noqa: E402


def frames_of(replay):
    """窓と同じ再生（16 ミリ秒のコマ、筆の道のりで進める）で、コマごとの絵（RGB の配列）を並べる"""
    from atelier.app.window.image_convert import qimage_to_pil
    from atelier.paint.tool_motion import plus_pace_px_s, plus_travel_px_s
    pictures = []
    picture = replay.picture

    def keep():
        q = picture()
        pictures.append(np.asarray(qimage_to_pil(q).convert("RGB")))
        return q
    replay.picture = keep
    replay.pace_px_s = plus_pace_px_s("brush", replay.after.size)
    replay.travel_px_s = plus_travel_px_s(replay.after.size)
    play(replay, replay.pace_px_s)
    return pictures


def colors_per_frame(before, pictures):
    """コマごとに、前のコマから新しく現れた画素の色（RGB）の数"""
    prev = np.asarray(before.convert("RGB"))
    out = []
    for cur in pictures:
        ch = (cur != prev).any(axis=2)
        out.append(len({tuple(c) for c in cur[ch].tolist()}))
        prev = cur
    return out


class OneColorAtATimeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app()

    def test_a_thin_neighbour_color_is_not_placed_by_another_colors_brush(self):
        """#436 の形: 白地 48×32 の赤、その隣に幅 2 画素の青、その横に緑。どのコマも、新しく現れる色は 1 色だけ"""
        from atelier.paint.plus_reveal import ColorReplay
        after = Image.new("RGB", (48, 32), "white")
        d = ImageDraw.Draw(after)
        d.rectangle((4, 4, 22, 27), fill=(200, 20, 20))
        d.rectangle((23, 4, 24, 27), fill=(20, 20, 200))
        d.rectangle((25, 4, 43, 27), fill=(20, 200, 20))
        before = Image.new("RGB", after.size, "white")
        for ahead in (False, True):
            with self.subTest(ahead=ahead):
                pictures = frames_of(ColorReplay(before, after, ahead=ahead))
                counts = colors_per_frame(before, pictures)
                self.assertEqual(max(counts), 1, f"2 色以上が同じコマに現れた（{sum(c > 1 for c in counts)} コマ）")
                self.assertEqual(pictures[-1].tobytes(), np.asarray(after).tobytes())

    def test_model_paint_has_one_color_per_frame_and_no_one_pixel_dots(self):
        """#433・#436 を模型の描いた絵（試験の手本の頭から胸）の塗りで。1 コマに 1 色、半径 1 画素より細い筆で置かない"""
        from atelier.paint.plus_reveal import ColorReplay
        after = sample()
        before = Image.new("RGB", after.size, "white")
        replay = ColorReplay(before, after)
        tiny = []
        dab = replay._dab

        def record(start, end, radius, allow, origin):
            put = dab(start, end, radius, allow, origin)
            if put and radius < 1.0:
                tiny.append((end, radius))
            return put
        replay._dab = record
        pictures = frames_of(replay)
        counts = colors_per_frame(before, pictures)
        # 1 色（芯の色から決まった差の内の画素の組）の中の画素は、手本の色のまま少しずつ違うので、色の組の番号で数える
        key = replay._grouped["value"][0]
        prev = np.asarray(before)
        mixed = 0
        for cur in pictures:
            ch = (cur != prev).any(axis=2)
            mixed += int(len(np.unique(key[ch])) > 1)
            prev = cur
        self.assertGreater(len(counts), 10)
        self.assertEqual(mixed, 0, f"別の色の組が同じコマに現れた（{mixed} コマ）")
        self.assertEqual(tiny, [], f"1 画素の筆で点を打った（{len(tiny)} 区切り）")
        self.assertEqual(pictures[-1].tobytes(), np.asarray(after).tobytes())


class NearColorFirstTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app()

    def test_equal_sized_colors_are_taken_nearest_first(self):
        """#448 の形: 72×58 の白地に、離れた 9×9 の 6 色。筆を上げて移る道のりが、番号の順（前）より短く、絵は同じ"""
        from atelier.paint.plus_reveal import ColorReplay
        corners = [(3, 3), (53, 4), (4, 43), (56, 43), (25, 38), (27, 5)]
        colors = [(190, 10, 25), (15, 35, 210), (10, 190, 35), (185, 75, 10), (150, 35, 170), (40, 165, 160)]
        after = Image.new("RGB", (72, 58), "white")
        d = ImageDraw.Draw(after)
        for (x, y), c in zip(corners, colors):
            d.rectangle((x, y, x + 8, y + 8), fill=c)
        before = Image.new("RGB", after.size, "white")
        got = {}
        for near in (False, True):
            replay = ColorReplay(before, after)
            replay.near_group = near
            air, lift, last = 0.0, None, None
            for tip in replay.steps:
                if tip is None:
                    lift = last if last is not None else lift
                    continue
                if lift is not None:
                    air += math.dist(lift, tip[:2])
                    lift = None
                last = tip[:2]
            got[near] = (air, replay.current.tobytes())
        self.assertEqual(got[True][1], after.tobytes())
        self.assertEqual(got[False][1], got[True][1])
        self.assertLess(got[True][0], got[False][0], f"近い色から塗っていない（{got[False][0]:.0f} → {got[True][0]:.0f} 画素）")


class NoWaitOnTheScreenThreadTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app()

    def test_first_paint_frame_does_not_wait_for_the_background(self):
        """#437: 色のまとめ（裏の糸）がまだ終わらない間、塗りの初めのコマは画面の糸を待たせずに、筆を上げたまま（None）返す。
        前は初めのコマで、先に塗る形は最大 0.1 秒、画面の糸で塗る形は最大 1 秒待った"""
        import threading
        import time
        from unittest.mock import patch
        from atelier.paint.plus_reveal import ColorReplay
        after = Image.new("RGB", (64, 48), "white")
        ImageDraw.Draw(after).rectangle((8, 8, 40, 30), fill=(200, 20, 20))
        before = Image.new("RGB", after.size, "white")
        release = threading.Event()
        group = ColorReplay._group_in_background

        def late(replay):
            release.wait(5)
            group(replay)
        with patch.object(ColorReplay, "_group_in_background", late):
            for ahead in (False, True):
                with self.subTest(ahead=ahead):
                    release.clear()
                    replay = ColorReplay(before, after, ahead=ahead)
                    t0 = time.monotonic()
                    tip = replay.step()
                    waited = time.monotonic() - t0
                    self.assertIsNone(tip)
                    self.assertLess(waited, 0.02, f"初めのコマで {waited * 1000:.0f} ミリ秒待った")
                    release.set()
                    end = time.monotonic() + 30
                    while time.monotonic() < end:   # 裏の塗りが追いつくまで、筆を上げたままのコマが続く
                        try:
                            replay.step()
                        except StopIteration:
                            break
                    self.assertEqual(replay.current.tobytes(), after.tobytes())


class LineEndsWhenDrawnTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app()

    def test_line_replay_does_not_repeat_the_finished_picture(self):
        """#460 の形: 白地に黒の短い線。最後の画素を置いたあとのコマは 1 つまで（前は 45 コマに届くまで 44 コマ同じ絵）"""
        from atelier.app.window.image_convert import qimage_to_pil
        from atelier.paint.plus_reveal import InkTraceReplay
        for size in ((240, 160), (832, 1216)):
            with self.subTest(size=size):
                after = Image.new("RGB", size, "white")
                after.putpixel((40, 40), (0, 0, 0))
                replay = InkTraceReplay(Image.new("RGB", size, "white"), after, [{"points": [(40, 40, .5)]}], size)
                shown = []
                while True:
                    try:
                        shown.append(qimage_to_pil(replay.frame()[0]).convert("RGB").tobytes())
                    except StopIteration:
                        break
                done = shown.index(after.tobytes())
                self.assertLessEqual(len(shown) - 1 - done, 1, f"描き終えたあとに {len(shown) - 1 - done} コマ同じ絵を出した")


if __name__ == "__main__":
    unittest.main()
