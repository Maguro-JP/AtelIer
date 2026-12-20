import unittest

from tests import fast_mode  # noqa: E402
fast_mode.use()   # 描く様子は高速モード（16 倍）で流す。見るのは筆の動き・レイヤー・出来た絵で、速さではない
from PIL import Image,ImageDraw
from atelier.ai import scene_strokes

class ProPaintPressureTest(unittest.TestCase):
    def test_highlight_brush_tapers_inside_detected_mark(self):
        painting=Image.new("RGB",(220,180),(72,85,96))
        reference=painting.copy()
        ImageDraw.Draw(reference).ellipse((76,78,147,96),fill=(226,238,249))
        strokes=scene_strokes.highlights(reference,painting,[(8,8,210,165)])
        self.assertEqual(len(strokes),1)
        pts=strokes[0]["points"]
        self.assertGreaterEqual(len(pts),3)
        self.assertGreater(max(p[2] for p in pts)-min(p[2] for p in pts),.25)
        self.assertLess(pts[0][2],max(p[2] for p in pts))
        self.assertLess(pts[-1][2],max(p[2] for p in pts))
