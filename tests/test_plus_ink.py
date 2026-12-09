import unittest
import numpy as np
from PIL import Image,ImageDraw,ImageFilter
from atelier.ai.plus_ink import separate_cast_lines

class PlusInkTest(unittest.TestCase):
    def setUp(self):
        self.source=Image.new("RGB",(400,600),(232,225,213))
        self.ink=Image.new("RGB",self.source.size,"white")
        c,l=ImageDraw.Draw(self.source),ImageDraw.Draw(self.ink)
        c.rectangle((0,365,399,599),fill=(182,157,129))
        l.line((0,365,399,365),fill=(94,94,94),width=2)
        c.rounded_rectangle((169,290,222,352),radius=10,fill=(167,150,128))
        l.line((170,291,220,291),fill=(124,124,124),width=3)
        c.rounded_rectangle((70,305,167,415),radius=10,fill=(20,116,119))
        l.rounded_rectangle((70,305,167,415),radius=10,outline="black",width=2)
        c.ellipse((250,385,320,457),fill=(166,38,33))
        l.ellipse((250,385,320,457),outline="black",width=2)
        l.line((278,387,282,379),fill="black",width=2)

    def test_shadow_removed_and_table_and_subject_unchanged(self):
        fixed,mask=separate_cast_lines(self.source,self.ink,"mug")
        self.assertIsNotNone(mask)
        self.assertGreater(fixed.getpixel((204,291))[0],240)
        for p in [(122,305),(283,385),(281,381),(204,365)]:
            self.assertEqual(fixed.getpixel(p),self.ink.getpixel(p))
        self.assertTrue(np.array_equal(np.asarray(fixed)[~mask],np.asarray(self.ink)[~mask]))

    def test_missing_or_duplicate_subject_disables_filter(self):
        self.assertEqual(separate_cast_lines(self.source,self.ink,"unknown"),(self.ink,None))
        self.assertEqual(separate_cast_lines(self.source.convert("L"),self.ink,"mug"),(self.ink,None))
        ImageDraw.Draw(self.source).ellipse((40,145,100,205),fill=(156,29,28))
        self.assertEqual(separate_cast_lines(self.source,self.ink,"mug"),(self.ink,None))
