"""暗い物のまわりの白い光の縁（輪郭を強めた絵に付く後光）を、物から離れた線として線画と清書に引かないか（B-661）。

線画の段で外しても、清書の足す線が別の決まりで測り直して足し戻したので、工程を通した清書の絵で見る。"""
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw, ImageFilter  # noqa: E402
from scipy.ndimage import distance_transform_edt  # noqa: E402

from atelier.ai import phases  # noqa: E402
from atelier.files import pause_keep  # noqa: E402
from tests.test_phase_tools import Clean  # noqa: E402

SIZE = (512, 512)
BODY = [130, 110, 370, 330]
PAPER = [60, 380, 200, 470]      # 白い紙の上に黒い四角。紙の縁はくっきりしているので、光の縁ではない


def picture():
    """灰色の壁の前の黒い動物。体のまわりだけが白く光る"""
    glow = Image.new("L", SIZE, 0)
    ImageDraw.Draw(glow).ellipse([BODY[0] - 18, BODY[1] - 18, BODY[2] + 18, BODY[3] + 18], fill=255)
    im = Image.new("RGB", SIZE, (205, 200, 192))
    im.paste((255, 255, 255), (0, 0), glow.filter(ImageFilter.GaussianBlur(4)))
    pen = ImageDraw.Draw(im)
    pen.ellipse(BODY, fill=(22, 20, 20))
    pen.rectangle(PAPER, fill=(255, 255, 255))
    pen.rectangle([PAPER[0] + 15, PAPER[1] + 15, PAPER[2] - 15, PAPER[3] - 15], fill=(22, 20, 20))
    return im


class SceneHaloLinesTest(unittest.TestCase):
    def test_glow_around_a_dark_thing_gets_no_line(self):
        ref, shown = picture(), {}

        class Painter:
            def paint(self, *_args, **_options):
                return ref.copy()

        def observe(image):
            tag = image.info.get(phases.PHASE_TAG)
            if tag:
                shown[tag["phase"]] = image.convert("L").resize(SIZE)

        with TemporaryDirectory() as folder, patch.object(pause_keep, "ROOT", Path(folder) / "paused"):
            phases.draw(Painter(), "no humans, capybara, full body", 7, SIZE, Path(folder) / "out",
                        checks=Clean, only_draw=True, prefer_quality=True, on_preview=observe)
        body = Image.new("L", SIZE, 0)
        ImageDraw.Draw(body).ellipse(BODY, outline=255)
        paper = Image.new("L", SIZE, 0)
        ImageDraw.Draw(paper).rectangle(PAPER, outline=255)
        off = distance_transform_edt(np.asarray(body) == 0)
        y, x = np.mgrid[:SIZE[1], :SIZE[0]]
        outside = ((x - 250) / 120) ** 2 + ((y - 220) / 110) ** 2 > 1
        for phase in ("線画", "清書"):
            ink = np.asarray(shown[phase]) < 170
            near = distance_transform_edt(~ink) <= 3
            self.assertGreater(near[np.asarray(body) > 0].mean(), 0.95, f"{phase}: 体の輪郭")
            self.assertGreater(near[np.asarray(paper) > 0].mean(), 0.95, f"{phase}: 紙の縁")
            self.assertLess(int((ink & outside & (off > 6) & (off < 36)).sum()), 20, f"{phase}: 光の縁の線")


if __name__ == "__main__":
    unittest.main()
