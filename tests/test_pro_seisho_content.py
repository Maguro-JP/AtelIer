"""Pro の清書のレイヤーの中身を、線画と比べて数で確かめる。

清書は、線画の線を G ペンで 1 本ずつなぞり、入り・抜きと強弱のある 1 本の線として絵全体に描き直す工程。
切れ端・点・二重線は描かない。前は線画を描いた道（元の色の絵から測った縁）をそのまま引き直したので、
線画の切れ端と色の境の短い縁まで清書に写り、清書が細切れの線だけの絵になった。
ここでは本物の描く道（phases.draw の Pro）を通し、窓に渡る「線画」と「清書」の絵を取って、次を測る。
- 覆った割合: 線画の線（切れ端を除いた骨）のうち、清書の線のすぐそばにある割合。下限を決める
- 切れ端・点・二重線の数: 清書の線の塊のうち、短い物と、別の線のすぐ脇を並んで走る物。上限を決める
- 行き渡り: 線画の線のある升（4×4）のうち、清書の線もある升の割合
"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from atelier.ai import phases  # noqa: E402
from tests.test_phase_tools import Clean  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
FOX = ROOT / "library/feedback/finish/2026-11-07/facebox/facebox-fox-s0.jpg"
INK = 160          # これより暗い画素を線とみる。G ペンの清書は黒い線で、これより薄い灰色の細切れは線として読めない（私の推測）
SHORT = 0.03       # 骨の長さが短辺のこの割合より短い塊を、切れ端・点とみる
NEAR = 0.012       # 線画の線から清書の線までがこの内なら、覆ったとみる（短辺の割合。少なくとも 2 画素）
DOUBLE = 0.015     # 別の線の骨からこの内を、骨の 6 割より多く並んで走る塊を二重線とみる
GRID = 4


def _figure():
    """人物の形の色の絵（肌・服・髪・目と、地面と空）"""
    ref = Image.new("RGB", (256, 384), "#cfe3f0")
    d = ImageDraw.Draw(ref)
    d.rectangle([0, 300, 256, 384], fill="#7a9a5a")
    d.ellipse([98, 40, 158, 104], fill="#f1d2b4", outline="#3a2a20", width=2)
    d.polygon([(92, 50), (164, 50), (170, 90), (150, 60), (106, 60), (86, 92)], fill="#5a3a28")
    d.polygon([(100, 108), (156, 108), (176, 230), (80, 230)], fill="#c84a5a", outline="#3a2020")
    d.line([(100, 115), (70, 200)], fill="#f1d2b4", width=12)
    d.line([(156, 115), (186, 200)], fill="#f1d2b4", width=12)
    d.rectangle([104, 230, 120, 320], fill="#f1d2b4")
    d.rectangle([136, 230, 152, 320], fill="#f1d2b4")
    d.ellipse([112, 66, 120, 74], fill="#202030")
    d.ellipse([136, 66, 144, 74], fill="#202030")
    return ref


def _fox():
    """本物の模型が描いた人物の絵（髪の筋・着物の柄・影があり、線画に切れ端が出やすい）"""
    ref = Image.open(FOX).convert("RGB")
    ref.thumbnail((384, 384))
    return ref.crop((0, 0, ref.width // 8 * 8, ref.height // 8 * 8))


def draw_lines(ref, request):
    """本物の Pro の描く道を通し、窓に渡った線画と清書の絵を返す"""
    class Painter:
        def paint(self, *_args, **_kwargs):
            return ref.copy()

    got = {}

    def keep(image):
        tag = image.info.get(phases.PHASE_TAG) or {}
        if tag.get("layer") in ("線画", "清書"):
            got[tag["layer"]] = image.copy()
            if tag["layer"] == "線画":
                got["斜線"] = [s for s in tag.get("strokes") or () if s.get("what") == "線で入れる影"]

    with TemporaryDirectory() as folder:
        phases.draw(Painter(), request, 7, ref.size, Path(folder), checks=Clean, only_draw=True,
                    prefer_quality=True, original_request=request, on_preview=keep)
    line = got.get("線画")
    if line is not None and got.get("斜線"):
        # 線画の影・明暗のペンの斜線（0.1.352 で戻した「線で入れる影」）は、清書がなぞらない線（清書は斜線を含まない線画の道を
        # なぞる。tests/test_shade_layers）。覆う相手から外すため、斜線の画素を白にした線画を返す
        from atelier.paint.stroke_render import render
        hatch = np.asarray(render(got["斜線"], line.size).convert("L")) < 250
        a = np.asarray(line.convert("RGB")).copy()
        a[hatch] = 255
        line = Image.fromarray(a)
    return line, got.get("清書")


def measure(line, clean) -> dict:
    """清書の中身の数: 覆った割合（cover）、切れ端・点（short）、二重線（double）、行き渡り（spread）"""
    from scipy import ndimage as ndi
    from skimage.morphology import skeletonize

    L = np.asarray(line.convert("L")) < INK
    C = np.asarray(clean.convert("L")) < INK
    u = min(L.shape)
    eight = np.ones((3, 3), bool)
    # 線画の線は、線画自身の切れ端を除いた骨で数える（清書が切れ端をなぞらないのは正しいので、覆う相手に入れない）
    lab_l, n_l = ndi.label(L, eight)
    sk_l = skeletonize(L)
    long_l = np.zeros(n_l + 1, bool)
    if n_l:
        long_l[1:] = ndi.sum(sk_l, lab_l, range(1, n_l + 1)) >= SHORT * u
    real = sk_l & long_l[lab_l]
    near = ndi.distance_transform_edt(~C) <= max(2.0, NEAR * u)
    cover = float(near[real].mean()) if real.any() else 0.0
    lab, n = ndi.label(C, eight)
    sk = skeletonize(C)
    lens = ndi.sum(sk, lab, range(1, n + 1)) if n else np.zeros(0)
    short = int((lens < SHORT * u).sum())
    double = 0
    for k in np.nonzero(lens >= SHORT * u)[0] + 1:
        own = sk & (lab == k)
        other = sk & (lab != k)
        if other.any() and (ndi.distance_transform_edt(~other)[own] <= DOUBLE * u).mean() > 0.6:
            double += 1
    h, w = L.shape
    cells = filled = 0
    for i in range(GRID):
        for j in range(GRID):
            part = (slice(i * h // GRID, (i + 1) * h // GRID), slice(j * w // GRID, (j + 1) * w // GRID))
            if real[part].sum() >= 0.02 * u:
                cells += 1
                filled += bool(near[part][real[part]].mean() >= 0.5)
    return {"cover": round(cover, 3), "short": short, "double": double, "parts": int(n),
            "spread": round(filled / cells, 3) if cells else 0.0}


class SeishoContentTest(unittest.TestCase):
    def check(self, ref, request, *, cover, junk):
        line, clean = draw_lines(ref, request)
        self.assertIsNotNone(line, "線画の絵が窓に渡っていない")
        self.assertIsNotNone(clean, "清書の絵が窓に渡っていない")
        got = measure(line, clean)
        self.assertGreaterEqual(got["cover"], cover, got)
        self.assertLessEqual(got["short"] + got["double"], junk, got)
        self.assertGreaterEqual(got["spread"], 0.95, got)
        return got

    def test_simple_figure_is_retraced_whole_without_scraps(self):
        """単純な人物: 線画の線をほぼ全部なぞり、切れ端・点・二重線を描かない"""
        self.check(_figure(), "a girl standing in a meadow", cover=0.97, junk=2)

    def test_model_picture_is_retraced_whole_without_scraps(self):
        """模型の描いた人物: 線画の切れ端を写さず、線画の線を絵全体でなぞる"""
        self.check(_fox(), "a girl", cover=0.95, junk=10)


if __name__ == "__main__":
    unittest.main()
