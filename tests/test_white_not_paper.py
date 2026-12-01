"""透明は描かないが、白は描く（F59）。白い物（白い服・白い靴下・白目）を、紙（何も描いていない所）や透明と同じに扱わない。

- 下塗りの塗り残しの検品と、塗り残しを埋める直しが、白い服の面を塗り残しにしない（土台でも白い所は白く描いた物）
- 主役の形（subject_mask）から白い物が欠けない
- AI が描く様子で、紙の上に塗った白い面にも筆が通り、透明な所には通らない
"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from atelier.ai import phase_tools as pt  # noqa: E402

SKIN, HAIR, SKIRT = (230, 180, 150), (70, 50, 40), (60, 70, 160)
SHIRT = (60, 110, 160, 200)   # 白いシャツの所（x0, y0, x1, y1）
PATCH = (70, 205, 150, 240)   # 土台では色があるのに、下塗りで塗られていない所


def outline():
    """白い紙に、黒い輪郭で描いた人物（頭・シャツ・スカート）"""
    im = Image.new("RGB", (220, 300), "white")
    d = ImageDraw.Draw(im)
    d.ellipse((75, 10, 145, 60), outline=(0, 0, 0), width=3)
    d.rectangle(SHIRT, outline=(0, 0, 0), width=3)
    d.rectangle((60, 200, 160, 280), outline=(0, 0, 0), width=3)
    return im


def colored(skirt=True):
    """色の付いた絵。シャツは白（白く描いた物）。skirt=False はスカートの一部を塗っていない（本当の塗り残し）"""
    im = outline()
    d = ImageDraw.Draw(im)
    d.ellipse((78, 13, 142, 57), fill=SKIN)
    d.rectangle((63, 203, 157, 277), fill=SKIRT)
    if not skirt:
        d.rectangle(PATCH, fill=(255, 255, 255))
    d.ellipse((75, 10, 145, 60), outline=(0, 0, 0), width=3)
    d.rectangle(SHIRT, outline=(0, 0, 0), width=3)
    d.rectangle((60, 200, 160, 280), outline=(0, 0, 0), width=3)
    return im


def inside(box, pad=6):
    x0, y0, x1, y1 = box
    return slice(y0 + pad, y1 - pad), slice(x0 + pad, x1 - pad)


class CoverageTest(unittest.TestCase):
    def test_white_shirt_is_not_unpainted(self):
        """土台でも白いシャツは、白く描いた物。塗り残しの囲みに入れない（入れると、埋める直しがシャツを周りの色で塗った）"""
        base = colored()
        coat = colored(skirt=False)
        mask, share = pt.coverage_mask(coat, base)
        m = np.asarray(mask) > 0
        ys, xs = inside(SHIRT)
        self.assertFalse(m[ys, xs].any())          # 白いシャツは塗り残しではない
        ys, xs = inside(PATCH, 3)
        self.assertTrue(m[ys, xs].all())           # 本当に塗っていない所は塗り残し
        old_mask, old_share = pt.coverage_mask(coat)   # 土台が無いときは、今までどおり紙の色の所を全部数える
        self.assertGreater(old_share, share)

    def test_cover_mend_keeps_white_shirt_white(self):
        """塗り残しを埋める直し（area_fill）でも、白いシャツは白のまま"""
        base = colored()
        coat = colored(skirt=False)
        mask, _ = pt.coverage_mask(coat, base)
        out = np.asarray(pt.area_fill(coat, mask).convert("RGB"))
        ys, xs = inside(SHIRT)
        self.assertTrue((out[ys, xs] >= 250).all())

    def test_phases_pass_the_base_to_the_coverage_check(self):
        """下塗りの確かめと塗り残しの直しは、土台を ref として渡す"""
        import inspect
        from atelier.ai import phases
        src = inspect.getsource(phases.draw)
        self.assertNotIn("pt.coverage_mask(img)", src)
        self.assertNotIn("pt.coverage_mask(cur)", src)
        self.assertIn("pt.coverage_mask(img, base_img)", src)


class SubjectShapeTest(unittest.TestCase):
    def test_white_things_are_part_of_the_subject(self):
        """白いシャツは主役の一部（紙との差だけで取る silhouette では欠ける）。囲まれていない紙は入らない"""
        im = colored()
        ys, xs = inside(SHIRT)
        self.assertFalse(pt.silhouette(im)[ys, xs].any())
        self.assertTrue(pt.subject_mask(im)[ys, xs].all())
        self.assertFalse(pt.subject_mask(im)[:5, :5].any())

    def test_shadow_side_includes_white_shirt(self):
        im = colored()
        m = np.asarray(pt.shadow_side_mask(im, {"readable": True, "dx": 10.0})) > 0   # 光は右から。影の側は左
        ys, xs = inside(SHIRT)
        cx = (SHIRT[0] + SHIRT[2]) // 2
        self.assertTrue(m[ys, SHIRT[0] + 6:cx - 2].all())


class RevealWhiteTest(unittest.TestCase):
    def test_white_paint_on_paper_is_brushed(self):
        """線の絵（紙は白）から色の絵へ移るとき、白く塗ったシャツの面にも筆が通る（前と同じ白でも、紙ではなく塗った白）"""
        from atelier.paint.brush_reveal import Plan
        p = Plan(outline(), colored())
        ys, xs = inside(SHIRT)
        y0, y1 = int(ys.start * p.scale), int(ys.stop * p.scale)
        x0, x1 = int(xs.start * p.scale), int(xs.stop * p.scale)
        self.assertTrue(np.isfinite(p.t[y0:y1, x0:x1]).all())
        self.assertFalse(np.isfinite(p.t[:int(8 * p.scale), :int(8 * p.scale)]).any())   # 絵の縁につながる紙には通さない
        self.assertTrue((p.A_full == np.asarray(colored())).all())   # 見せ終えた絵は渡した絵と同じ

    def test_white_is_not_rebrushed_between_colored_pictures(self):
        """色の絵から色の絵への移りでは、もう塗ってある白い面に筆を通し直さない（全部描き直して見えない）"""
        from atelier.paint.brush_reveal import Plan
        after = colored()
        ImageDraw.Draw(after).rectangle((90, 20, 100, 30), fill=(30, 30, 200))
        p = Plan(colored(), after)
        ys, xs = inside(SHIRT)
        y0, y1 = int(ys.start * p.scale), int(ys.stop * p.scale)
        x0, x1 = int(xs.start * p.scale), int(xs.stop * p.scale)
        self.assertFalse(np.isfinite(p.t[y0:y1, x0:x1]).any())

    def test_transparent_is_not_brushed(self):
        """透明なレイヤーの透明な所には筆を通さない。見せ終えた絵では、透明な所は前の絵のまま"""
        from atelier.paint.brush_reveal import Plan
        before = colored()
        layer = Image.new("RGBA", before.size, (0, 0, 0, 0))
        ImageDraw.Draw(layer).rectangle((150, 100, 200, 150), fill=(255, 255, 255, 255))   # 白い四角だけを塗った透明なレイヤー
        p = Plan(before, layer)
        s = p.scale
        self.assertFalse(np.isfinite(p.t[int(5 * s):int(90 * s), int(5 * s):int(140 * s)]).any())
        self.assertTrue((p.A_full[5:90, 5:140] == np.asarray(before)[5:90, 5:140]).all())


if __name__ == "__main__":
    unittest.main()
