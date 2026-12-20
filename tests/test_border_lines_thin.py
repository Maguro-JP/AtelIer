"""Pro と Plus の線画・清書が、同じ物の中の色の境に、輪郭と同じ太く濃い線を引かないこと（border_lines）。

線の元は元絵の色の境目と周りより暗い所を合わせて取るので、前は、線の無い色の境（服とスカートの境）にも外の輪郭と同じ
墨の線が引かれた（手本の人物の絵 240×320 で、Pro は濃さ 29〜40、Plus は濃さ 21〜22 の線。外の輪郭と同じ濃さ）。
色の境は物の形の境でも輪郭でもないので、引かないか、輪郭の半分以下の太さの薄い線にする。

確かめること（手本は、外の線で囲んだ人物で、服とスカートは線無しで隣り合う。tests/test_plus_fill_gaps.figure）:
- 服とスカートの境（角を除いた横の帯）で、濃い画素（明るさ 128 より暗い）のある列が 2 割より少ない
- 同じ帯の列ごとの墨の量（太さと濃さを合わせた量）が、外の輪郭の線の墨の量の半分以下
- 外の輪郭（服の左の縁）は前のまま濃い線で、濃い画素のある行が 9 割より多い
"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402

from tests.test_plus_fill_gaps import figure  # noqa: E402


def measure(im):
    """(色の境の帯で濃い画素のある列の割合, 色の境の帯の列ごとの墨の量, 外の輪郭で濃い画素のある行の割合, 外の輪郭の行ごとの墨の量)。
    墨の量は、線を横切る向きに (255 − 明るさ) / 255 を足した物（太さと濃さを合わせた量。1 画素より細い線は描くと点線に割れるので、
    細さだけでなく薄さも合わせて測る）"""
    L = np.asarray(im.convert("L"), np.float32)
    inner = L[254:267, 95:145]   # 服とスカートの色の境（線の無い所。スカートの角を除く）
    outer = L[190:250, 52:70]    # 服の左の外の輪郭
    return (float((inner < 128).any(axis=0).mean()), float(((255 - inner) / 255).sum(axis=0).mean()),
            float((outer < 128).any(axis=1).mean()), float(((255 - outer) / 255).sum(axis=1).mean()))


class BorderLinesThinTest(unittest.TestCase):
    def check(self, name, im):
        dark, width, outline, outline_width = measure(im)
        self.assertGreater(outline, 0.9, f"{name}: 外の輪郭が消えています")
        self.assertLess(dark, 0.2, f"{name}: 色の境に濃い線があります（列の割合 {dark:.2f}）")
        self.assertLessEqual(width, 0.5 * outline_width, f"{name}: 色の境の線が太く濃いです（墨の量 {width:.2f} / 輪郭 {outline_width:.2f}）")

    def test_plus_line_stages(self):
        from atelier.ai import plus_pipeline
        got = {layer: frame for frame, _ops, layer, _tool in plus_pipeline.trace_progress(figure())}
        self.assertEqual(sorted(got), ["清書", "線画"])
        for layer, frame in got.items():
            self.check(f"Plus の{layer}", frame)

    def test_pro_line_stages(self):
        from atelier.ai import phases
        from tests.test_phases import checks
        guide = figure()

        class Painter:
            model = "fake"
            abilities = (True, True)
            steps = 20

            def paint(self, prompt, seed, on_step=None, **kw):
                size = kw.get("size") or guide.size
                return guide.resize(size) if size != guide.size else guide.copy()

            def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
                return image.convert("RGB").copy()

        C, _ = checks(False)
        sent = []
        with TemporaryDirectory() as d:
            phases.draw(Painter(), "a girl in a blue shirt and red skirt", 7, guide.size, Path(d) / "k", checks=C,
                        prefer_quality=True, on_preview=sent.append)
        got = {}
        for im in sent:
            layer = (im.info.get(phases.PHASE_TAG) or {}).get("layer")
            if layer in ("線画", "清書"):
                got[layer] = im
        self.assertEqual(sorted(got), ["清書", "線画"])
        for layer, im in got.items():
            self.check(f"Pro の{layer}", im)


if __name__ == "__main__":
    unittest.main()
