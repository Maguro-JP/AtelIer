"""色の工程の筆が、面ごとに塗り切ってから次へ移り、塗り漏れを残さず、無駄に動かないことを確かめる試験（B-790・B-791）。

報告は「塗り漏れや塗りむらがまだ残ってる」「効率の悪い動きも」。描き終わりは手本どおりでも、塗っている間の動きに次があった。
- Plus（plus_reveal.ColorReplay）: 色の境のぼけと模型の絵の粒を、1〜4 画素の別の色の所として色の番まで残した。塗った面の中に前の絵の
  点と筋が見え続け、あとの色の筆が絵じゅうを回って拾った。太い筆の残りは 1 画素ずつなぞった
- Pro（human_paint.plan）: 色と筆の太さの組ごとに絵じゅうを回り、色を選び直す 2 回目・3 回目に同じ所を塗り直した
下の上限は、直す前のコードの数と、直したあとの数の間に置く（試験の絵での数を、それぞれの所に書く）。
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
from PIL import Image, ImageFilter  # noqa: E402

BOX = (270, 60, 590, 440)   # 顔・髪・肩・背景の入る 320×380


def picture():
    """模型が描いた人物の絵の一部。面を 14 色にまとめてから、境のぼけと粒を足す（工程の手本と同じ性質）"""
    with Image.open(ROOT / "tests" / "fixtures" / "swordswoman-front.png") as im:
        part = im.convert("RGB").crop(BOX)
    flat = part.filter(ImageFilter.ModeFilter(7)).quantize(14, dither=Image.Dither.NONE).convert("RGB")
    soft = np.asarray(flat.filter(ImageFilter.GaussianBlur(0.8)), np.float32)
    soft += np.random.default_rng(3).normal(0, 2.0, soft.shape)
    return Image.fromarray(np.clip(soft, 0, 255).astype(np.uint8))


def left_behind(left, painted):
    """塗り漏れの画素の数: まわり 3 画素の半分以上を塗り終えたのに残っている、200 画素までの塊"""
    from atelier.paint.stroke_marks import dilate, label
    lab, n = label(left)
    if not n:
        return 0
    total = 0
    size = np.bincount(lab.reshape(-1), minlength=n + 1)
    ys, xs = np.nonzero((size[lab] <= 200) & left)
    v = lab[ys, xs]
    by = np.argsort(v, kind="stable")
    for part in np.split(by, np.flatnonzero(np.diff(v[by])) + 1) if len(by) else ():
        yy, xx = ys[part], xs[part]
        y0, x0 = max(0, int(yy.min()) - 3), max(0, int(xx.min()) - 3)
        sl = (slice(y0, int(yy.max()) + 4), slice(x0, int(xx.max()) + 4))
        me = np.zeros(left[sl].shape, bool)
        me[yy - y0, xx - x0] = True
        ring = dilate(me, 3) & ~me
        if painted[sl][ring].sum() >= 0.5 * ring.sum():
            total += len(part)
    return total


class PaintPlaceByPlaceTest(unittest.TestCase):
    def test_plus_leaves_no_leaks_behind_and_wastes_no_strokes(self):
        from tests.test_uifix import app
        app()
        from atelier.paint.plus_reveal import ColorReplay
        after = picture()
        replay = ColorReplay(Image.new("RGB", after.size, "white"), after)
        replay._ready.wait(120)
        need = replay._left.copy()
        drawn = lifted = 0.0
        strokes = small = here = before = 0
        last = up = None
        leaks, mark = [], 0
        for tip in replay.steps:
            done = int(need.sum() - replay._left.sum())
            if tip is None:
                if last is not None:
                    strokes += 1
                    small += done - before <= 4
                    up, last = last, None
                if done - mark >= need.sum() / 25:
                    mark = done
                    leaks.append(left_behind(replay._left, need & ~replay._left))
                continue
            if last is None:
                before = here
                if up is not None:
                    lifted += math.dist(up, tip[:2])
            else:
                drawn += math.dist(last, tip[:2])
            last, here = tip[:2], done
        self.assertEqual(replay.current.tobytes(), after.tobytes(), "描き終わりが手本と違う")
        numbers = {"塗り漏れ": float(np.mean(leaks)), "紙の上": drawn, "上げて移る": lifted, "筆": strokes, "4 画素まで": small}
        # 直す前: 塗り漏れ 611・紙の上 13,677・上げて移る 33,400・筆 768・4 画素まで 565。直したあと: 160・6,144・6,948・115・37
        for name, most in (("塗り漏れ", 300), ("紙の上", 8500), ("上げて移る", 14000), ("筆", 250), ("4 画素まで", 120)):
            with self.subTest(name):
                self.assertLess(numbers[name], most, numbers)

    def test_pro_paints_each_place_once_and_stays_near(self):
        from atelier.paint import human_paint
        after = picture()
        w, h = after.size
        out = np.full((h * w, 3), 255, np.int16)
        times = np.zeros(h * w, np.int32)
        need = human_paint.todo_of(np.full((h, w, 3), 255, np.int16), np.asarray(after, np.int16), True)
        drawn = lifted = 0.0
        strokes = done = mark = 0
        last, up, leaks, ink = None, True, [], None
        for e in human_paint.plan(Image.new("RGB", after.size, "white"), after, round(min(w, h) / 15), cover=True):
            if e[0] == "lift":
                up = True
                strokes += 1
                continue
            _kind, tip, idx, _caps, color = e
            if color != ink and done - mark >= need.sum() / 25:   # 1 つの面を離れるとき
                mark = done
                seen = times.reshape(h, w) > 0
                leaks.append(left_behind(need & ~seen, seen))
            ink = color
            if last is not None:
                gap = math.dist(last, tip[:2])
                lifted, drawn = lifted + gap * up, drawn + gap * (not up)
            last, up = tip[:2], False
            times[idx] += 1
            done += len(idx)
            out[idx] = color[:3]
        gone = np.abs(out - np.asarray(after, np.int16).reshape(-1, 3)).max(axis=1)
        numbers = {"塗り漏れ": float(np.mean(leaks)), "紙の上": drawn, "上げて移る": lifted, "筆": strokes,
                   "塗り直し": int((times > 1).sum()), "手本と 16 より違う": int((gone > 16).sum())}
        # 直す前: 塗り漏れ 2,109・紙の上 56,024・上げて移る 127,541・塗り直し 2,339。直したあと: 707・41,135・19,622・0
        for name, most in (("塗り漏れ", 1200), ("紙の上", 46000), ("上げて移る", 50000), ("塗り直し", 50), ("手本と 16 より違う", 1)):
            with self.subTest(name):
                self.assertLess(numbers[name], most, numbers)


if __name__ == "__main__":
    unittest.main()
