"""Pro の線画が、描き終わりの参照の絵（模型の絵）の輪郭と中の線を 1 本ずつなぞっているかを測る。

利用者の指摘（2026-12-12）: 「Pro の線画、せめてなぞってでも描けよ」。前の線画はアタリの近くに乗る長い線だけを残し、
顔・髪・服のしわと体の下半分が消えた（facebox-fox で再現率 0.39、適合率 0.67）。
library の本物の絵を土台にして Pro を線画まで 1 回流し（模型は呼ばない）、窓へ渡る線画の絵を
参照の絵の線（atelier/ai/trace_lines.source）と比べる。再現率は正解の線のうち線画の線から 2 画素の内にある割合、
適合率は線画の線のうち正解の線から 2 画素の内にある割合。どちらも 0.85 以上。"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

from PIL import Image  # noqa: E402

from atelier.ai import phases, trace_lines  # noqa: E402
from tests import line_layer_measure as lm  # noqa: E402
from tests.test_phase_tools import Clean  # noqa: E402

FOX = ROOT / "library" / "feedback" / "finish" / "2026-11-07" / "facebox" / "facebox-fox-s0.jpg"
FEMALE = ROOT / "library" / "samples" / "people" / "anime-ideal-female.png"


class _Enough(Exception):
    pass


def line_art(path, request, width):
    ref = Image.open(path).convert("RGB")
    ref = ref.resize((width, round(ref.height * width / ref.width)))

    class Painter:
        model = "fake"

        def paint(self, *_a, **_k):
            return ref.copy()

    shown = {}

    def preview(img):
        tag = img.info.get(phases.PHASE_TAG) or {}
        shown.setdefault(tag.get("layer"), (img.copy(), list(tag.get("strokes") or [])))
        if tag.get("phase") == "線画":
            raise _Enough

    with TemporaryDirectory() as folder:
        try:
            phases.draw(Painter(), request, 7, ref.size, Path(folder), checks=Clean, only_draw=True,
                        prefer_quality=True, original_request=request, on_preview=preview)
        except _Enough:
            pass
    assert "線画" in shown, list(shown)
    return ref, shown["線画"]


class LineArtTracesThePicture(unittest.TestCase):
    def check(self, path, request, width):
        ref, (img, strokes) = line_art(path, request, width)
        got = trace_lines.agreement(img, ref)
        got.update(lm.pieces(img), doubled=lm.doubled(strokes, img.size))
        self.assertGreater(got["truth"], 1000, got)   # 正解の線が十分にある（測る物がある）
        self.assertGreaterEqual(got["recall"], 0.85, got)
        self.assertGreaterEqual(got["precision"], 0.85, got)
        self.assertEqual(got["dots"], 0, got)
        self.assertLessEqual(got["fragments"], 2, got)
        self.assertLessEqual(got["doubled"], 2, got)

    def test_fox_girl_line_art_follows_the_picture(self):
        """着物の狐の子（顔・髪の束・着物のしわ・手・尻尾）: 再現率・適合率 0.85 以上（直す前 0.39・0.67）"""
        self.check(FOX, "a fox girl, full body", 512)

    def test_standing_girl_line_art_follows_the_picture(self):
        """立った人物: 再現率・適合率 0.85 以上（直す前 0.676・0.883）"""
        self.check(FEMALE, "a girl standing, full body", 384)

    def test_measure_tells_a_bare_outline_from_a_traced_line_art(self):
        """物差しが効くこと: 長い線（主の線）だけの絵は再現率が下がり、ずらした線は適合率が下がる"""
        from atelier.ai import stroke_shapes as sh
        from PIL import ImageDraw

        ref = Image.open(FOX).convert("RGB").resize((384, 576))
        paths, major = trace_lines.paths(ref)

        def drawn(chosen, shift=0):
            img = Image.new("RGB", ref.size, "white")
            d = ImageDraw.Draw(img)
            for p in chosen:
                d.line([(x + shift, y + shift) for x, y in sh.densify(p, 1.0)], fill="black", width=2)
            return img

        whole = trace_lines.agreement(drawn(paths), ref)
        self.assertGreaterEqual(whole["recall"], 0.85, whole)
        self.assertLess(trace_lines.agreement(drawn(paths[:max(1, major // 4)]), ref)["recall"], 0.7)
        self.assertLess(trace_lines.agreement(drawn(paths, shift=6), ref)["precision"], 0.6)


if __name__ == "__main__":
    unittest.main()
