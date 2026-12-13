"""Plus の塗りの工程で、塗りの色が隣の物へ流れない（液漏れしない）ことを、模型の描いた実寸の人物の絵で確かめる試験。

Plus の塗り（plus_reveal.ColorReplay）が置く画素は、いつも工程の絵（塗りなら light_steps.split の「塗り」= base_colors）の
その画素の色で、筆を滑らせる運び（_slide）は画素を置かない。液漏れに見えたのは、工程の絵そのものが、隣り合う面を 1 つに
まとめて 1 色で塗っていたため。色の淡い面（白・灰・黒）は色味の割合がどれも同じになるので、明るさが大きく違っても
まとめられ（黒い袖が灰の鎧の色に、黒い髪が帽子の灰に）、黒い面の中の白い飾りはハイライトとして黒にまとめられて
面の色を明るい側へ引いた。

手本は、模型が描いた設定画の正面の全身の絵を、縮めずに頭から胸まで切り出した物（tests/fixtures/swordswoman-front.png）。
数えるもの（Lab の明るさ L で比べる）:
- 手本で暗い（L < 30）画素が、塗りで明るく（L > 50）なった数。直す前は 31,896 画素（袖と髪が鎧と帽子の灰になった）
- 手本で明るい（L > 85）画素が、塗りで暗く（L < 50）なった数。直す前は 608 画素（袖の白い飾りが黒になった）
直したあとは 618 画素と 40 画素。残りは線の縁のぼけと、髪の房の先の数画素ずつ。許す数の 2,000 と 200 は私の推測の線
"""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

SAMPLE = ROOT / "tests" / "fixtures" / "swordswoman-front.png"


class PlusPaintNoLeakTest(unittest.TestCase):
    def test_base_colors_keep_dark_and_light_objects_apart(self):
        from skimage.color import rgb2lab
        from atelier.ai import light_steps
        with Image.open(SAMPLE) as im:
            guide = im.convert("RGB")
        flat = light_steps.split(guide)["塗り"]
        gl = rgb2lab(np.asarray(guide) / 255.0)[..., 0]
        fl = rgb2lab(np.asarray(flat) / 255.0)[..., 0]
        dark_to_light = int(((gl < 30) & (fl > 50)).sum())
        light_to_dark = int(((gl > 85) & (fl < 50)).sum())
        self.assertLess(dark_to_light, 2000, (dark_to_light, light_to_dark))
        self.assertLess(light_to_dark, 200, (dark_to_light, light_to_dark))

    def test_color_replay_places_only_target_pixels_and_slides_without_paint(self):
        """ColorReplay の各コマで変わった画素は、工程の絵のその画素の色だけ。滑らせる運び（_slide）のコマは画素を変えない"""
        from PySide6.QtWidgets import QApplication
        QApplication.instance() or QApplication([])
        from atelier.ai import light_steps
        from atelier.paint import plus_reveal
        with Image.open(SAMPLE) as im:
            guide = im.convert("RGB").crop((0, 0, 285, 350))
        after = light_steps.split(guide)["塗り"]
        before = Image.new("RGB", guide.size, (250, 248, 244))
        replay = plus_reveal.ColorReplay(before, after)
        goal = np.asarray(after)
        sliding = []
        slide = plus_reveal.ColorReplay._slide

        def watch(rp, *a):
            # 滑らせる前に、置いたまま見せていない区切りのコマ（flush）を先に出す。そのコマは前の筆が置いた画素
            yield from rp.flush()
            for tip in slide(rp, *a):
                sliding.append(True)
                yield tip
        replay._slide = watch.__get__(replay)
        replay.steps = replay._paint()
        prev = np.asarray(before).copy()
        wrong = slid = 0
        for _ in replay.steps:
            now = replay._now
            ch = (now != prev).any(axis=2)
            wrong += int((ch & (now != goal).any(axis=2)).sum())
            if sliding:
                slid += int(ch.sum())
                sliding.clear()
            prev = now.copy()
        self.assertEqual((wrong, slid), (0, 0))
        self.assertEqual(replay.current.tobytes(), after.tobytes())


if __name__ == "__main__":
    unittest.main()
