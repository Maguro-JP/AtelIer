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


if __name__ == "__main__":
    unittest.main()
