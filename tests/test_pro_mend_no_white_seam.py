"""確かめのあとの塗りの直し（「塗り（直し）」のレイヤー）が、色の境と人物の外の縁に白い筋を置かないこと（B-402）。

直しの手本は、直した囲みの中だけを塗りの手本（pro_layers.layer_target）にする。前は直しの手本を、下塗りのレイヤーを含めた
下の見え方で求めた。塗りの手本の決まり（B-363・B-369）は「下の見え方が紙か」で、外の縁の紙のぼけを面の色で埋めるか、
線の下を何で埋めるかを分けるので、下塗りの色が下にあると、外の縁と面の間の紙のぼけが紙の白のまま、外の線の下が紙と面の
混ざった白っぽい色のまま手本に残った。直しのレイヤーは下の見え方を残す半透明の画素で重ねるので、そこへ白い膜を置き、
塗った色の境に白い線が現れた（240×320 の人物の絵で、肌とスカートの色を直すと 9 画素）。

確かめること（本物の窓の工程の立て方 _tool_prepare と Canvas・ToolPlayer で、清書 → 塗り → 塗りの直し を描く）:
- 直しの前と後の見え方で、直しのあとに 12 より明るくなり、まわり（5×5 の中央値）より 12 より明るく、白に近い（明るさ 200 以上で
  色味 40 以下）画素が 0
- 直した所（肌とスカート）は直しの色になる（直しが何もしないことで通らない）
- 直しの囲みの外の見え方は 1 画素も変わらない
"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests import fast_mode  # noqa: E402
fast_mode.use()

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from tests import test_pro_draw_with_tools as T  # noqa: E402
from tests.test_plus_fill_gaps import FILLS, LINE, PAPER, figure  # noqa: E402

SIZE = (240, 320)
SKIN = (235, 190, 165)    # 直しの絵の肌
SKIRT = (150, 40, 60)     # 直しの絵のスカート


def mended(size):
    """figure と同じ形で、肌とスカートの色だけを直した絵"""
    s = 4
    im = Image.new("RGB", (size[0] * s, size[1] * s), PAPER)
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((60 * s, 170 * s, 180 * s, 300 * s), 20 * s, fill=FILLS[0], outline=LINE, width=3 * s)
    d.ellipse((75 * s, 60 * s, 165 * s, 175 * s), fill=SKIN, outline=LINE, width=3 * s)
    d.pieslice((70 * s, 50 * s, 170 * s, 150 * s), 180, 360, fill=FILLS[2])
    d.arc((70 * s, 50 * s, 170 * s, 150 * s), 180, 360, fill=LINE, width=3 * s)
    d.rectangle((62 * s, 260 * s, 178 * s, 298 * s), fill=SKIRT)
    d.ellipse((185 * s, 220 * s, 230 * s, 265 * s), fill=FILLS[4], outline=LINE, width=3 * s)
    return im.resize(size, Image.LANCZOS)


def white_streaks(before, after) -> np.ndarray:
    """直しのあとに明るくなり、まわりより明るく、白に近い画素（bool）"""
    from scipy import ndimage
    w8 = np.array([0.299, 0.587, 0.114], np.float32)
    a = np.asarray(before.convert("RGB"), np.float32) @ w8
    b = np.asarray(after.convert("RGB"), np.float32) @ w8
    c = np.asarray(after.convert("RGB"), np.int16)
    med = ndimage.median_filter(b, size=5)
    return (b - a > 12) & (b - med > 12) & (b >= 200) & ((c.max(axis=2) - c.min(axis=2)) <= 40)


class ProMendNoWhiteSeamTest(unittest.TestCase):
    setUp = T.ProWindowDrawsWithToolsTest.setUp
    _close = T.ProWindowDrawsWithToolsTest._close

    def _run(self, img, kind, tool, **kw):
        from atelier.paint.tool_player import ToolPlayer
        index, job = self.w._tool_prepare(img, kind, tool, **kw)
        p = ToolPlayer(self.w.canvas, threaded=False)
        p.rate = 50.0
        p.start(job, index)
        while p.active():
            p.step(0.05)
        self.assertIsNone(p.error)
        return index

    def _shown(self):
        from atelier.app.window.image_convert import qimage_to_pil
        return qimage_to_pil(self.w.canvas.flatten()).convert("RGB")

    def test_mend_leaves_no_white_seam(self):
        from atelier.app.window.image_convert import qimage_from_pil
        w = self.w
        w.canvas.new_canvas(*SIZE)
        first, again = figure(SIZE), mended(SIZE)
        lines = np.zeros((SIZE[1], SIZE[0], 4), np.uint8)
        lines[np.asarray(first.convert("L")) < 128] = (*LINE, 255)
        w._tool_prepare(first, "清書", "gpen")
        w._run_layers()["清書"].image = qimage_from_pil(Image.fromarray(lines))   # 清書は描き終えた形で置く
        w.canvas.rebuild()
        self._run(first, "塗り", "brush")
        before = self._shown()
        index = self._run(again, "塗り", "brush", previous=first)
        self.assertEqual("塗り（直し）", w.canvas.layers[index].name)
        after = self._shown()
        streak = white_streaks(before, after)
        ys, xs = np.nonzero(streak)
        self.assertEqual(0, int(streak.sum()), f"直しが白い筋を置いた: {list(zip(ys[:10].tolist(), xs[:10].tolist()))}")
        shown = np.asarray(after, np.int16)
        self.assertLessEqual(int(np.abs(shown[120, 120] - SKIN).max()), 8, "肌の色を直していない")
        self.assertLessEqual(int(np.abs(shown[280, 120] - SKIRT).max()), 8, "スカートの色を直していない")
        same = (np.asarray(first, np.int16) == np.asarray(again, np.int16)).all(axis=2)
        for _ in range(6):   # _mend_box が直した所をならして広げる幅の外
            same[1:-1, 1:-1] &= same[:-2, 1:-1] & same[2:, 1:-1] & same[1:-1, :-2] & same[1:-1, 2:]
        moved = (np.asarray(after, np.int16) != np.asarray(before, np.int16)).any(axis=2)
        self.assertEqual(0, int((moved & same).sum()), "直しの囲みの外の見え方が変わった")


if __name__ == "__main__":
    unittest.main()
