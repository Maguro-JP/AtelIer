"""Plus の描く様子で、画面が変わらないコマ（止まって見える間）を縮めたことを止める試験（B-387）。

利用者の報告（2026-12-19）: 描く様子が「止まりすぎ」「長すぎ」。窓の経路で Plus の 1 回（336×416）を偽の時計で流すと、全体 186.9 秒の
うち 85.0 秒は画面が変わらなかった（直したあとは 139.7 秒のうち 37.2 秒。残りの多くは筆を上げるたびに見せる 1 コマ）。筆の道のりで進める再生（brush_reveal.Player._paced_step）が、
- 筆を上げて移る道のりを、次のストロークの最初の区切りで 1 度に払ってから待った（筆の印は出さないので、何も動かない）
- 紙に付けたまま画素を置かない区切り（滑らせる・塗り終えた所を通る）も描く速さで払った
- 線の工程（plus_reveal.InkTraceReplay）は 14 画素まで、塗りの残りをなぞる筆（ColorReplay._sweep）は 15〜55 画素を 1 区切りにし、
  区切りの画素が一度に現れたあと、その道のりの分だけ止まった
確かめること: 塗りと線の工程を窓と同じ再生（1 コマ 16 ミリ秒）で最後まで流し、筆を下ろしたまま絵の変わらないコマの割合が小さいこと、
筆を上げるたびに見せる、筆を上げたコマは 1 回に 1 コマまでのこと、
描き終わりの絵が採用した絵と 1 画素も違わないこと、画素を置く所の速さ（描く速さ）を追い越さないこと。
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

from PIL import Image, ImageDraw  # noqa: E402

SAMPLE = ROOT / "tests" / "fixtures" / "swordswoman-front.png"
TICK = 0.016


def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def play(replay, pace):
    """窓と同じ再生（Player._paced_step）で、1 コマ 16 ミリ秒の時計で最後まで流す。返すのは
    (全部のコマ, 筆を下ろしたまま絵の変わらないコマ, 筆を上げて見せたコマ, 筆を上げた回数, 画素を置いた区切りの道のり, 最後の絵)。
    絵の用意を待つコマ（waiting）は数えない。筆を上げて見せるコマ（筆先を消し、新しい画素を出さない 1 コマ）は、上げずに離れた所へ
    跳んで見えないように残す決まり（tests/test_plus_paint_lifts_between_strokes.py）なので、別に数える"""
    from atelier.paint.brush_reveal import Player
    p = object.__new__(Player)
    p._pace_budget, p._pace_last, p._pace_from, p._pace_lift = 0.0, None, None, None
    p._replay = replay
    inner, walked, lifts = replay.step, [0.0, None], [0]

    def step():
        before = replay._dirty
        tip = inner()
        here = None if tip is None else tip[:2]
        if here is not None and walked[1] is not None and replay._dirty is not before:
            walked[0] += math.dist(walked[1], here)
        if here is None and walked[1] is not None:
            lifts[0] += 1
        walked[1] = here
        return tip
    replay.step = step
    clock, real = [1000.0], time.monotonic
    frames = still = up = 0
    replay.take_dirty()
    try:
        for _ in range(200000):
            clock[0] += TICK
            time.monotonic = lambda: clock[0]
            try:
                got = p._paced_step(pace)
            except StopIteration:
                break
            finally:
                time.monotonic = real
            if getattr(replay, "waiting", False):
                # 裏の塗りを待つコマは数えない。窓では次のコマまで 16 ミリ秒空くので、ここでも本当の時間を少し譲る
                # （譲らずに回し続けると、裏の糸が GIL を取れないまま 20 万回を使い切り、遅い CI で 1 コマも出ない）
                time.sleep(0.001)
                continue
            frames += 1
            if replay.take_dirty() is None:
                if got is not None and got[1] is None:
                    up += 1
                else:
                    still += 1
    finally:
        time.monotonic = real
    return frames, still, up, lifts[0], walked[0], replay.picture()


class PlusStallTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app()
        with Image.open(SAMPLE) as im:
            cls.pic = im.convert("RGB").crop((0, 0, 285, 350))

    def check(self, replay, after, tool, most):
        from atelier.app.window.image_convert import qimage_to_pil
        from atelier.paint.tool_motion import plus_pace_px_s, plus_travel_px_s
        pace = plus_pace_px_s(tool, after.size)
        replay.pace_px_s, replay.travel_px_s = pace, plus_travel_px_s(after.size)
        frames, still, up, lifts, drawn, last = play(replay, pace)
        share = still / max(1, frames)
        print(f"\n{tool}: コマ {frames}、筆を下ろしたまま絵の変わらないコマ {still}（{share:.0%}）、"
              f"筆を上げて見せたコマ {up}（上げた回数 {lifts}）", file=sys.stderr)
        self.assertEqual(qimage_to_pil(last).convert("RGB").tobytes(), after.tobytes(), "描き終わりの絵が採用した絵と違う")
        self.assertGreater(frames, 100, "コマが少ない（試せていない）")
        self.assertLess(share, most, f"筆を下ろしたまま絵の変わらないコマが多い（止まって見える）: {still}/{frames}")
        self.assertLessEqual(up, lifts, "筆を上げるたびに 2 コマ以上止まった")
        # 画素を置く所は描く速さを追い越さない（速く運ぶのは画素を置かない所だけ）
        self.assertLessEqual(drawn, 1.05 * pace * frames * TICK, "画素を置く所が描く速さを追い越した")

    def test_paint_stage_keeps_the_picture_moving(self):
        """塗りの工程（ColorReplay）。筆を下ろしたまま絵の変わらないコマは、前は 17%（2,048 コマのうち 357）、今は 3%（1,470 コマのうち 39）。
        筆を上げて見せるコマは前も今も上げた回数（485）と同じ"""
        from atelier.paint.plus_reveal import ColorReplay
        replay = ColorReplay(Image.new("RGB", self.pic.size, "white"), self.pic)
        self.check(replay, self.pic, "brush", 0.1)

    def test_line_stage_keeps_the_picture_moving(self):
        """線の工程（InkTraceReplay）を細いペンで。筆を下ろしたまま絵の変わらないコマは、前は 65%（192 コマのうち 125）、今は 1%（177 コマのうち 1）"""
        from atelier.paint.plus_reveal import InkTraceReplay
        w, h = self.pic.size
        after = Image.new("RGB", (w, h), "white")
        draw = ImageDraw.Draw(after)
        strokes = []
        for k in range(14):   # 離れた所に引く曲がった線（筆を上げて移る所を作る）
            x0, y0 = 15 + (k * 97) % (w - 60), 15 + (k * 61) % (h - 60)
            pts = [(x0 + 40 * t, y0 + 25 * math.sin(3 * t + k)) for t in [i / 12 for i in range(13)]]
            draw.line(pts, fill=(20, 20, 20), width=2)
            strokes.append({"points": [(x, y, 1.0) for x, y in pts]})
        replay = InkTraceReplay(Image.new("RGB", (w, h), "white"), after, strokes, (w, h))
        self.check(replay, after, "pen", 0.1)


if __name__ == "__main__":
    unittest.main()
