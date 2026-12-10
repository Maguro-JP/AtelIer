import unittest
from unittest.mock import patch
from PIL import Image,ImageDraw
from atelier.ai.redpen_local import repair

class ProRedPenLocalTest(unittest.TestCase):
    def test_edit_intersects_detected_dark_mark_and_aperture(self):
        canvas=Image.new("RGB",(120,100),"white")
        ImageDraw.Draw(canvas).rectangle((22,18,90,74),outline="black",width=3)
        ImageDraw.Draw(canvas).point((7,4),fill="black")
        ImageDraw.Draw(canvas).point((110,7),fill="black")
        aperture=Image.new("L",canvas.size)
        ImageDraw.Draw(aperture).rectangle((0,0,12,10),fill=255)
        mask=Image.new("L",canvas.size)
        ImageDraw.Draw(mask).point((7,4),fill=255)
        ImageDraw.Draw(mask).point((110,7),fill=255)
        with patch("atelier.ai.phase_tools.dust_mask",return_value=mask):
            fixed,label=repair(canvas,aperture,defects=["ゴミがある"])
        self.assertEqual(label,"ゴミ")
        self.assertEqual(fixed.getpixel((7,4)),(255,255,255))
        self.assertEqual(fixed.getpixel((110,7)),(0,0,0))
        self.assertEqual(fixed.crop((22,18,90,74)).tobytes(), canvas.crop((22,18,90,74)).tobytes())
    def test_unclassified_edit_leaves_entire_canvas(self):
        canvas=Image.new("RGB",(90,110),"black")
        fixed,label=repair(canvas,Image.new("L",canvas.size,255),defects=["指が多い"])
        self.assertIs(fixed,canvas)
        self.assertIsNone(label)
