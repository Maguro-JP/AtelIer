import unittest
import numpy as np
from PIL import Image,ImageDraw
from atelier.ai.plus_retouch import repair_dark_mark

class PlusRetouchTest(unittest.TestCase):
    def setUp(self):
        x,y=np.meshgrid(np.arange(400),np.arange(400))
        background=(180+0.1*x+0.06*y).astype(np.uint8)
        self.image=Image.fromarray(np.stack((background,background-14,background-32),axis=2))
        self.box=(20,376,100,400)
        d=ImageDraw.Draw(self.image)
        d.line([(30,384),(33,397),(35,382)],fill=(185,165,145),width=2)
        d.line([(43,385),(45,391),(46,386)],fill=(185,165,145),width=2)

    def test_only_mark_changes_even_at_bottom(self):
        fixed,proof=repair_dark_mark(self.image,self.box)
        self.assertIsNotNone(proof)
        self.assertEqual(proof["marked_after"],0)
        changed=np.any(np.asarray(fixed)!=np.asarray(self.image),axis=2)
        self.assertGreater(changed.sum(),0)
        self.assertEqual(changed.sum(),changed[376:,20:100].sum())

    def test_unbounded_and_non_rgb_boxes_ignored(self):
        for box in [(0,0,400,400),(25,380,420,400),None]:
            self.assertEqual(repair_dark_mark(self.image,box),(self.image,None))
        luma=self.image.convert("L")
        self.assertEqual(repair_dark_mark(luma,self.box),(luma,None))

    def test_high_contrast_boundary_is_not_painted_over(self):
        ImageDraw.Draw(self.image).rectangle((73,373,108,399),fill=(20,21,20))
        self.assertEqual(repair_dark_mark(self.image,self.box),(self.image,None))

class FruitGlintTest(unittest.TestCase):
    def setUp(self):
        yy,xx=np.mgrid[:400,:400]
        base=np.clip(4+0.14*xx+0.09*yy,0,90)
        spark=55*np.exp(-((xx-207)**2+(yy-203)**2)/17)
        self.image=Image.fromarray(np.clip(np.stack((base+123+spark,base+19+spark,base+11+spark),2),
                                          0,255).astype(np.uint8))
        self.box=(186,184,230,224)

    def test_specular_dimmed_broad_tone_unchanged(self):
        from atelier.ai.plus_retouch import soften_fruit_glint
        image,proof=soften_fruit_glint(self.image,self.box,"glossy mug and matte red apple",fruit="apple")
        self.assertIsNotNone(proof)
        self.assertLess(proof["glint_after"],proof["glint_before"]*.53)
        changed=np.any(np.asarray(image)!=np.asarray(self.image),2)
        self.assertTrue(changed[203,207])
        self.assertFalse(changed[196,191])
        self.assertEqual(changed.sum(),changed[184:224,186:230].sum())

    def test_finish_does_not_bleed_between_materials(self):
        from atelier.ai.plus_retouch import soften_fruit_glint
        for prompt,fruit in [("matte mug and glossy apple","apple"),
                             ("matte pear and glossy red apple","apple"),
                             ("a matte apple, shiny apple","apple"),
                             ("not matte apple","apple"),("glossy mug and apple","apple"),
                             ("a matte apple","pear")]:
            self.assertEqual(soften_fruit_glint(self.image,self.box,prompt,fruit=fruit),(self.image,None))
