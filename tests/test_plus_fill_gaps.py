"""Plus の塗りが、色の境目まで塗りきって、境目に線や塗り残しを残さないこと。

前は塗りの固有色を、色の境目をまたいで絵全体をぼかした明るさで割り出していた。隣り合う色（髪と肌、服と服）の明るさが
混ざり、境目に沿って明るい帯・暗い帯が残った。塗りの段では、線の際に塗り残しが、色と色の間に線があるように見え、
影・明暗の段まで消えなかった（手本の絵で、塗りの段に 971 画素、影・明暗の段に 438 画素）。

確かめること（手本は、外の線・線の無い色どうしの境目・尖った角を持つ、ぼけのある人物の絵）:
- 塗りの各段で、色の面の画素（境目から 3 画素の内）が、その面の色から 24 より離れていない（0 画素）
- 塗りの段で、境目のぼけの画素（色の面の 2 画素の内で、線の芯でない画素）が、どれかの面の色か紙の色になっている（0 画素）。
  塗りが線の芯の際まで届き、間に中途半端な色の筋を残さない
- 本物の窓で Plus を通したときも、塗りの段の見え方で同じ数が 0 で、描き終わりは生成の絵と 1 画素も違わない
- 本物の窓で Plus を通したとき、最後に画面に出ている絵が保存した絵と 1 画素も違わない。塗りの段の途中のコマで、
  塗った所と塗った所に挟まれた幅 4 画素までの塗り残し（色の境目や線の際に前の絵のまま残る筋。枠の線に見える）が
  どのコマでも 300 画素を超えない（前は色の番を待つ境目のぼけと線のまわりのぼけが残り、手本で 1,100 画素あった。
  直したあとは 173 画素で、残りは角の数画素ずつ。300 は私の推測の線）
許す数を 0 にしたのは、手本の面の色が単色で、ずれる理由が分け方の誤りしか無いため
"""
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from atelier.ai import light_steps  # noqa: E402
from tests.test_proposals import Flow, choose  # noqa: E402

PAPER = (250, 248, 240)
LINE = (40, 30, 35)
FILLS = ((70, 110, 190), (250, 214, 190), (120, 70, 40), (200, 60, 70), (190, 50, 45))


def figure(size=(240, 320), scale=4):
    """4 倍で描いて縮めた、ぼけのある人物。髪と肌、服とスカートは線無しで隣り合い、スカートの角は紙に接する"""
    s = scale
    im = Image.new("RGB", (size[0] * s, size[1] * s), PAPER)
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((60 * s, 170 * s, 180 * s, 300 * s), 20 * s, fill=FILLS[0], outline=LINE, width=3 * s)
    d.ellipse((75 * s, 60 * s, 165 * s, 175 * s), fill=FILLS[1], outline=LINE, width=3 * s)
    d.pieslice((70 * s, 50 * s, 170 * s, 150 * s), 180, 360, fill=FILLS[2])
    d.arc((70 * s, 50 * s, 170 * s, 150 * s), 180, 360, fill=LINE, width=3 * s)
    d.rectangle((62 * s, 260 * s, 178 * s, 298 * s), fill=FILLS[3])
    d.ellipse((185 * s, 220 * s, 230 * s, 265 * s), fill=FILLS[4], outline=LINE, width=3 * s)
    return im.resize(size, Image.LANCZOS)


def gaps(guide, shown):
    """(境目の近くで面の色からずれた画素の数, 境目のぼけで面の色にも紙の色にもなっていない画素の数)"""
    from scipy import ndimage
    g = np.asarray(guide.convert("RGB"), np.int16)
    c = np.asarray(shown.convert("RGB"), np.int16)
    pal = np.array((PAPER, *FILLS, LINE), np.int16)
    dist = np.abs(g[:, :, None] - pal[None, None]).max(axis=3)
    lab = dist.argmin(axis=2)
    same = sum((np.roll(lab, k, axis) == lab).astype(int) for k in (1, -1) for axis in (0, 1))
    pure = (dist.min(axis=2) <= 10) & (same >= 3)   # ぼけの画素が、たまたま別の色に近いだけの物は面に数えない
    fill = pure & (lab >= 1) & (lab <= len(FILLS))
    near = np.zeros_like(fill)
    for k in range(1, len(FILLS) + 1):
        near |= fill & (lab == k) & ndimage.binary_dilation(~(pure & (lab == k)), iterations=3)
    seam = near & (np.abs(c - pal[lab]).max(axis=2) > 24)
    lum = g @ np.array([.299, .587, .114])
    band = ~pure & ndimage.binary_dilation(fill, iterations=2) & (lum >= light_steps.LINE_DARK)
    between = np.abs(c[:, :, None] - pal[None, None, :-1]).max(axis=3).min(axis=2) > 24
    return int(seam.sum()), int((band & between).sum())


def sandwiched(done, left):
    """left（まだ見えていない画素）のうち、横か縦に 2 画素の内で done（筆が置いた画素）に両側から挟まれた画素"""
    h, w = left.shape
    p = np.pad(done, 2)

    def at(dy, dx):
        return p[2 + dy:2 + dy + h, 2 + dx:2 + dx + w]

    hor = (at(0, -1) | at(0, -2)) & (at(0, 1) | at(0, 2))
    ver = (at(-1, 0) | at(-2, 0)) & (at(1, 0) | at(2, 0))
    return left & (hor | ver)


class SplitFillsToTheBorderTest(unittest.TestCase):
    def test_each_color_step_reaches_every_border(self):
        im = figure()
        steps = light_steps.split(im)
        for name in ("塗り", "影", "明暗", "ハイライト"):
            seam, between = gaps(im, steps[name])
            self.assertEqual(seam, 0, name)
            if name == "塗り":
                self.assertEqual(between, 0, name)
        self.assertEqual(steps["ハイライト"].tobytes(), im.tobytes())


class PlusWindowFillsToTheBorderTest(Flow):
    def test_full_plus_run_leaves_no_seam_on_the_paint_step(self):
        from atelier.ai.plus_pipeline import Inspection
        from atelier.app.settings import PLUS
        from atelier.app.window.image_convert import qimage_to_pil

        guide = figure()
        self.painter.paint = lambda *a, **kw: guide.copy()
        self.w.feature_tour = lambda *a: None
        self.w.size_pick.addItem("240x320 test", guide.size)
        self.w.size_pick.setCurrentIndex(self.w.size_pick.count() - 1)
        choose(self.w, PLUS)
        player = self.w._player()
        show = self.w.show_phase_work
        seen = {}

        def watch(image, tag):
            got = show(image, tag)
            while player.active():
                player._tick()
            if tag["layer"] in ("塗り", "影", "明暗"):
                seen[tag["layer"]] = gaps(guide, qimage_to_pil(self.w.canvas.flatten()))
            return got

        self.w.show_phase_work = watch
        with patch("atelier.ai.plus_pipeline.inspect", return_value=Inspection(unknown=("test",))):
            self.draw("still life")
        self.assertEqual(seen["塗り"], (0, 0), seen)
        self.assertEqual(seen["影"][0], 0, seen)
        self.assertEqual(seen["明暗"][0], 0, seen)
        self.w._player().finish()
        self.assertEqual(qimage_to_pil(self.w.canvas.flatten()).convert("RGB").tobytes(), guide.tobytes())


    def test_last_frame_is_the_saved_picture_and_no_frame_lines_meanwhile(self):
        from atelier.ai.plus_pipeline import Inspection
        from atelier.app.settings import PLUS
        from atelier.app.window.image_convert import qimage_to_pil

        guide = figure()
        self.painter.paint = lambda *a, **kw: guide.copy()
        self.w.feature_tour = lambda *a: None
        self.w.size_pick.addItem("240x320 test", guide.size)
        self.w.size_pick.setCurrentIndex(self.w.size_pick.count() - 1)
        choose(self.w, PLUS)
        player = self.w._player()
        show = self.w.show_phase_work
        lines = {}

        def rgb():
            return np.asarray(qimage_to_pil(self.w.canvas.flatten()).convert("RGB"), np.int16)

        def watch(image, tag):
            start = rgb()
            got = show(image, tag)
            frames = []
            while player.active():
                player._tick()
                frames.append(rgb())
            end = rgb()
            changed = (start != end).any(axis=2)
            worst = 0
            for f in frames:
                # 見えて分かる違い（40 より大きい）だけを塗り残しに数える
                left = (np.abs(f - end).max(axis=2) > 40) & changed
                done = changed & ~left & (f != start).any(axis=2)
                if .2 < done.sum() / max(1, changed.sum()) < .999:
                    worst = max(worst, int(sandwiched(done, left).sum()))
            lines[tag["layer"]] = worst
            return got

        self.w.show_phase_work = watch
        with patch("atelier.ai.plus_pipeline.inspect", return_value=Inspection(unknown=("test",))):
            self.draw("still life")
        self.assertLessEqual(lines["塗り"], 300, lines)
        shown = qimage_to_pil(self.w.canvas.flatten()).convert("RGB")
        with Image.open(self.w.batch[0]) as saved:
            self.assertEqual(shown.tobytes(), saved.convert("RGB").tobytes())


if __name__ == "__main__":
    unittest.main()
