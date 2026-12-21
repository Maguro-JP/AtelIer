"""Pro の形・線の確かめ（phases の shape_guard・line_guard、捨てた理由を直しへ渡す keep_guarded_lines、線の完全性）が、
色の工程の絵に清書の線の切れ端を焼き付けて、黒い斑点と白い線を作らないことを数える試験（B-430）。

Pro は線を清書のレイヤーに持ち、線を強調する画風では窓の「線の重ね」が線を見せる。下塗りが線の下を塗った所へ、線の切れ端を戻さない。
前は線を強調する画風（manga など）で、下塗りが色で線の下を塗ると、線の見張りが「線画の線が消えた」と読み、消えたと読んだ所だけ
清書の線を色の絵へ暗い方を採って戻した（phase_tools.keep_lines_at。線の完全性の restore_missing_lines も同じ形）。戻るのは線の切れ端なので、窓の塗りのレイヤーが
それを不透明な暗い色で塗り、黒い斑点と短い黒い筋が仕上げまで残った（剣士 228×280 の窓の経路で、戻す前 12 画素 → 戻した後 358 画素、
描き終わりの絵で 486 画素）。

数えるのは、見張りの直し（keep_lines_at、restore_boxes_from_reference と、線の完全性の restore_missing_lines）が色の工程の絵に足した、
元の絵（模型の絵）より 100 以上暗く、周りの 7×7 の中央値より 60 以上暗い画素（黒い斑点）と、元の絵より 60 以上明るい
紙のような画素（白い線）。どちらも 0 であること。

0.1.479 のあとも窓の描き終わりに黒い斑点 4 画素と白い点 1 画素が残った。その 3 つの元を、同じ物差しで小さく数える（B-436〜B-438）。
- 影・明暗・ハイライトの線の芯の守り（light_steps.from_reference の keep_lines）が、下塗りが暗い面の縁を 1 画素外へ塗った所
  （清書にも手本にも線の無い所）まで線の芯とみて明るくしなかった（B-436）
- 最終チェックの線の戻し（restore_missing_lines）が、線の見え方（over_lines）がゴミとして重ねない清書のゴミの塊を、
  「消えた線」とみて仕上げの上に戻した（B-437）
- 目の光の直し（add_catchlights）が、瞳の暗い色の中に 3 色とも 250 の紙の白の点を置いた（B-438）
"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

SIZE = (228, 280)
W8 = np.array([0.299, 0.587, 0.114], np.float32)


def source():
    return Image.open(ROOT / "tests" / "fixtures" / "swordswoman-front.png").convert("RGB").resize(SIZE, Image.LANCZOS)


def specks(img, src):
    """元の絵 src より 100 以上暗く、周りの 7×7 の中央値より 60 以上暗い画素（bool）"""
    from scipy import ndimage
    a = np.asarray(img.convert("RGB").resize(src.size), np.float32) @ W8
    s = np.asarray(src, np.float32) @ W8
    return (a < s - 100) & (a < ndimage.median_filter(a, size=7) - 60)


def whites(img, src):
    """元の絵 src より 60 以上明るい、紙のような明るい画素（明るさ 200 以上で色味 40 以下。bool）"""
    p = np.asarray(img.convert("RGB").resize(src.size), np.int16)
    s = np.asarray(src, np.int16)
    lp, ls = p @ np.array([299, 587, 114]) // 1000, s @ np.array([299, 587, 114]) // 1000
    return (lp >= 200) & (p.max(axis=2) - p.min(axis=2) <= 40) & (lp > ls + 60)


class ProGuardNoLineSpecksTest(unittest.TestCase):
    def test_guards_do_not_burn_line_bits_into_color(self):
        from atelier.ai import phase_tools as pt
        from atelier.files import pause_keep
        from atelier.ai import phases
        from tests.test_phase_tools import Clean, Rec
        src = source()
        added = []   # (直し, 足した黒い斑点, 足した白い線)
        keep, restore, refill = pt.keep_lines_at, pt.restore_boxes_from_reference, pt.restore_missing_lines

        def note(name, before, after):
            if before is None or after is None or pt.line_like(before):
                return   # 線の工程（清書）で線を戻すのは線の直し。見るのは色の工程の絵だけ
            added.append((name, int((specks(after, src) & ~specks(before, src)).sum()),
                          int((whites(after, src) & ~whites(before, src)).sum())))

        def kept(image, source_, lost, reach=1):
            out, n = keep(image, source_, lost, reach)
            if n:
                note("keep_lines_at", image, out)
            return out, n

        def restored(image, reference, boxes):
            out, n = restore(image, reference, boxes)
            if n:
                note("restore_boxes_from_reference", image, out)
            return out, n

        paint = Rec.paint

        def refilled(line, image, *a, **kw):
            out, n = refill(line, image, *a, **kw)
            caller = sys._getframe(1).f_code.co_name
            if n and caller != "judge":
                # 色の工程の出口の線の完全性（line_integrity）。最終チェック（judge）は Pro では清書の線を重ねた見え方を渡し、
                # 見え方でも途切れた線分だけを戻す（B-389 の線の途切れの直し）ので、ここでは数えない。描き終わりの数は窓の経路で測る
                note(f"restore_missing_lines（{caller}）", image, out)
            return out, n

        def painted(painter, *a, **kw):
            paint(painter, *a, **kw)   # 呼び出しの記録はそのまま。模型の絵は剣士の絵にする
            return src.copy()

        with TemporaryDirectory() as d, mock.patch.object(pause_keep, "ROOT", Path(d) / "paused"), \
                mock.patch.object(Rec, "paint", painted), \
                mock.patch.object(pt, "keep_lines_at", kept), \
                mock.patch.object(pt, "restore_boxes_from_reference", restored), \
                mock.patch.object(pt, "restore_missing_lines", refilled):
            # 検品が崩れを返さない回でも、確かめが「検品できない」を残して仕上げで保留になって終わる（窓の経路と同じ流れ）
            phases.draw(Rec(), "1girl, swordswoman, manga", 100, SIZE, Path(d) / "stage", checks=Clean, prefer_quality=True)
        bad = [a for a in added if a[1] or a[2]]
        self.assertEqual(bad, [], "形・線の確かめの直しが、色の工程の絵に黒い斑点か白い線を足した")



class ProSpeckSourcesTest(unittest.TestCase):
    """描き終わりに残った斑点と白い点の元を 1 つずつ数える（B-436〜B-438）"""

    def test_light_steps_keep_only_clean_line_cores(self):
        from atelier.ai import light_steps
        ref = np.full((80, 80, 3), 235, np.uint8)
        ref[:, :40] = (30, 30, 40)
        cur = np.full((80, 80, 3), 180, np.uint8)
        cur[:, :41] = (30, 30, 40)    # 下塗りが暗い面を 1 画素外へ塗った列（清書にも手本にも線が無い）
        cur[:, 60] = (25, 25, 25)     # 清書の線（手本には無い所。線を強調する画風では守る）
        ink = np.full((80, 80, 3), 255, np.uint8)
        ink[:, 60] = (20, 20, 20)
        src = Image.fromarray(ref)
        im = Image.fromarray(cur)
        for kind in ("影", "明暗", "ハイライト"):
            im, _ = light_steps.from_reference(im, src, kind, keep_lines=True, ink=Image.fromarray(ink))
        self.assertEqual(int(specks(im, src)[:, 40].sum()), 0, "暗い面の縁のはみ出しが黒い斑点で残った")
        self.assertLess(int(np.asarray(im)[40, 60].max()), 70, "清書の線の芯を明るくした")

    def test_final_restore_skips_line_dust(self):
        from PIL import ImageDraw
        from atelier.ai import phase_tools as pt
        line = Image.new("RGB", (200, 240), "white")
        d = ImageDraw.Draw(line)
        d.ellipse((50, 40, 150, 200), outline=(20, 20, 20), width=3)
        d.rectangle((168, 30, 169, 31), fill=(20, 20, 20))   # 主役の外のゴミの塊（over_lines は重ねない）
        color = Image.new("RGB", line.size, (230, 200, 180))
        ImageDraw.Draw(color).rectangle((170, 20, 199, 60), fill=(30, 30, 40))   # ゴミのすぐ隣の暗い面
        view = pt.over_lines(color, line)
        out, n = pt.restore_missing_lines(line, view)
        self.assertEqual(n, 0, "清書のゴミの塊を線として仕上げへ戻した")
        self.assertEqual(out.tobytes(), view.tobytes())

    def test_catchlight_is_not_paper_white(self):
        from PIL import ImageDraw
        from atelier.ai import phase_tools as pt
        im = Image.new("RGB", (60, 60), (180, 150, 130))   # 目の囲みに 200 を超える画素が無い（検品が目の光が無いと言う絵）
        ImageDraw.Draw(im).ellipse((20, 18, 40, 42), fill=(24, 38, 55))   # 暗い青の瞳（光が無い）
        out, hit = pt.add_catchlights(im, [(15, 12, 45, 48)])
        self.assertGreater(hit, 0)
        white = pt._whiteness(out)[12:48, 15:45]
        self.assertGreaterEqual(int(white.max()), pt.CATCHLIGHT, "置いた目の光を検品が見つけない")
        self.assertEqual(int(whites(out, im).sum()), 0, "瞳の中に紙の白の点を置いた")

    def test_catchlight_on_iris_not_brow(self):
        """B-439: 剣士をアプリの既定の大きさ 832×1216 に広げた絵で、絵の左の目は茶色の瞳が太い上のまつげと一つながりで、
        瞳の探し方（_seek_eye）が瞳を採れず、上の紺の眉の塊を瞳とみて光の点を置いた。光の点は瞳の茶色の上に置く"""
        from atelier.ai import phase_tools as pt
        src = Image.open(ROOT / "tests" / "fixtures" / "swordswoman-front.png").convert("RGB")
        nh = round(src.height * 832 / src.width)
        im = Image.new("RGB", (832, 1216), (255, 255, 255))
        im.paste(src.resize((832, nh), Image.LANCZOS), (0, (1216 - nh) // 2))
        points = {"left_eye": (463.97, 432.05), "right_eye": (346.11, 431.51)}   # VitPose がこの絵で読んだ体の点
        eyes = pt.eyes_on(im, points, person=True)
        self.assertEqual([f for _b, f in eyes], [True, True], "瞳を見つけられない目がある")
        out, hit = pt.add_catchlights(im, [b for b, _f in eyes], sure=True, person=True)
        self.assertGreater(hit, 0)
        a, b = np.asarray(im, np.int16), np.asarray(out, np.int16)
        changed = np.abs(b - a).max(axis=2) > 0
        for (x0, y0, x1, y1), _f in eyes:
            ys, xs = np.nonzero(changed[y0:y1, x0:x1])
            self.assertTrue(len(ys), "目に光の点を置いていない")
            cy, cx = int(ys.mean()) + y0, int(xs.mean()) + x0
            self.assertGreaterEqual(cy, 412, f"光の点 ({cx},{cy}) が目より上（眉の塊）にある")
            under = a[cy - 6:cy + 7, cx - 6:cx + 7].reshape(-1, 3)
            under = under[~changed[cy - 6:cy + 7, cx - 6:cx + 7].ravel()]
            r, g, bl = np.median(under, axis=0)
            self.assertGreater(r, bl, f"光の点 ({cx},{cy}) の周りが瞳の茶色でない（{r},{g},{bl}）")
        self.assertGreaterEqual(int(pt.catchlights(out, points)["eye_max"][1]), pt.CATCHLIGHT, "置いた目の光を検品が見つけない")


if __name__ == "__main__":
    unittest.main()
