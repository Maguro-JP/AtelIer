"""ディテールの工程は、工程として数える以上、絵を描き足す（空の工程にしない）。

描き足すときは、読めた部位ごとに囲みの中だけを模型に描き直させ（囲みの描き直し）、頼みの言葉だけを渡し（質感の言葉も新しい物も足さない）、
線と顔の枠は前の工程の絵のまま残し、前より汚した描き込みは採らない。仕上げとディテールで絵を汚さない、と、汚さなければ工程が進むほど奇麗になる、の両方を守る形。
前は汚さないために描くこと自体をやめ、「工程 i/N ディテール」と数えるのに絵が 1 画素も変わらなかった"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

from atelier.ai import phases  # noqa: E402
from atelier.ai import phase_tools as pt  # noqa: E402
from tests import test_phases as tp  # noqa: E402
from tests.test_pro_time_budget import figure_parts  # noqa: E402

PROMPT = "1girl, red scarf"


def soft_texture(image):
    """面に柔らかい質感（明るさのゆるい波）を足した絵。新しい線・点・斑点は足さない（本物の描き重ねの良い方の役）"""
    import numpy as np
    from PIL import Image
    a = np.asarray(image.convert("RGB"), dtype=np.float32)
    h, w = a.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w]
    wave = 6.0 * np.sin(xx / 5.0) * np.cos(yy / 7.0)
    return Image.fromarray(np.clip(a + wave[..., None], 0, 255).astype("uint8"))


def specks(image):
    """明るい所に暗い点を 60 個まいた絵（前に描き重ねが絵を汚した形）"""
    from PIL import ImageDraw
    out = image.convert("RGB").copy()
    d = ImageDraw.Draw(out)
    w, h = out.size
    for k in range(60):
        x, y = 2 + (k * 7) % (w - 4), 2 + (k * 13) % (h - 4)
        d.rectangle([x, y, x + 1, y + 1], fill=(20, 20, 20))
    return out


class DetailPainter(tp.Painter):
    """ディテールの工程の間だけ、囲みの描き直しで絵を変える画家（ほかの工程は tests.test_phases.Painter のまま）。
    ディテールの工程だけを見るため、描き込みの呼び出しを detail_calls に残す"""
    touch = staticmethod(soft_texture)

    def __init__(self):
        super().__init__()
        self.in_detail = False
        self.detail_calls = []   # (言葉, 強さ, 入り口の絵)

    def hear(self, line):
        if line.startswith("工程 "):
            self.in_detail = "「ディテール／描く」" in line

    def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
        if not self.in_detail:
            return super().redraw(prompt, seed, image, mask, on_step=on_step, **kw)
        self.log.append(("redraw", seed, kw.get("strength"), prompt))
        self.detail_calls.append((prompt, kw.get("strength"), image.copy()))
        return self.touch(image)   # 本物の模型と同じく絵全体を返す（囲みの外を元に戻すのは phases の役目）


class SpeckPainter(DetailPainter):
    touch = staticmethod(specks)


def run(painter):
    """phases.draw を回し、(結果, 知らせ, ディテールの工程で保存された絵か None) を返す"""
    from PIL import Image
    said = []

    def say(line):
        painter.hear(line)
        said.append(line)
    # 部位分けは偽物（本物は SegFormer）。部位分けが読めないとディテールは描き込む部位が無く、模型を呼ばない
    with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}), \
            mock.patch.object(pt, "parts", figure_parts):
        keep = Path(d) / "k"
        got = phases.draw(painter, PROMPT, 5, (64, 96), keep, checks=tp.hand_only_checks(bad_times=0), say=say)
        saved = sorted(keep.glob("*-09-ディテール*.png"))
        out = Image.open(saved[-1]).convert("RGB") if saved else None
    return got, said, out


def kept_mask(entry):
    """前の工程の絵のまま残す所（線: 暗い画素とそのすぐ外の 1 画素、と顔の枠）"""
    import numpy as np
    lum = np.asarray(entry.convert("L"))
    dark = lum < 80
    keep = dark.copy()
    keep[1:, :] |= dark[:-1, :]
    keep[:-1, :] |= dark[1:, :]
    keep[:, 1:] |= dark[:, :-1]
    keep[:, :-1] |= dark[:, 1:]
    pts = tp.hand_only_checks().points(entry)["points"]
    fb = pt.face_box(pts)
    x0, y0, x1, y1 = (int(max(0, c)) for c in fb)
    keep[y0:y1, x0:x1] = True
    return keep


class DetailDrawsTest(unittest.TestCase):
    def test_detail_phase_adds_to_the_picture(self):
        """囲みの中を描き直せる模型なら、ディテールの工程で模型に部位ごとに描き足させ、絵が変わる（工程の数に入るのに空にしない）"""
        painter = DetailPainter()
        got, said, out = run(painter)
        self.assertTrue(got["complete"], got["left"])
        self.assertTrue(painter.detail_calls, "ディテールの工程で模型に描き足させていません: " + repr(said[-20:]))
        self.assertIsNotNone(out, "ディテールの工程の絵が変わっていません（工程として数えるだけの空の工程）")
        entry = painter.detail_calls[0][2]
        self.assertGreater(tp.mean_diff(entry, out), 0)   # 部位の囲みの中だけなので、絵全体の差は小さくてよい

    def test_detail_words_are_only_the_request(self):
        """模型に渡す言葉は頼みの言葉だけ。質感の言葉（DETAIL_WORDS）も、頼んでいない言葉も足さない"""
        painter = DetailPainter()
        run(painter)
        self.assertTrue(painter.detail_calls)
        for prompt, _strength, _img in painter.detail_calls:
            self.assertEqual(prompt, PROMPT)

    def test_lines_and_face_stay_as_before(self):
        """描き足しても、線（暗い画素と外の 1 画素）と顔の枠の中は、前の工程の絵と 1 画素も変わらない"""
        import numpy as np
        painter = DetailPainter()
        _got, _said, out = run(painter)
        self.assertIsNotNone(out)
        entry = painter.detail_calls[0][2]
        keep = kept_mask(entry)
        a = np.asarray(entry.convert("RGB"), dtype=np.int16)
        b = np.asarray(out, dtype=np.int16)
        self.assertEqual(int(np.abs(a - b).max(axis=2)[keep].max()), 0)
        self.assertGreater(int(np.abs(a - b).max(axis=2)[~keep].max()), 0)   # 足したのは線と顔の外

    def test_dirty_overpaint_is_not_taken(self):
        """描き込みが斑点をまいて絵を汚したら採らず、前の工程の絵のまま進む（汚した絵を次へ渡さない）"""
        painter = SpeckPainter()
        got, said, out = run(painter)
        self.assertTrue(painter.detail_calls)
        self.assertIsNone(out, "斑点をまいた描き込みを採りました")
        self.assertTrue([s for s in said if s.startswith("「ディテール」: ") and "採りません" in s], said[-20:])   # 採らなかった訳を知らせる


if __name__ == "__main__":
    unittest.main()
