"""Draw the narrow still-life route with separate shadows in its reference."""
import unittest

import numpy as np
from PIL import Image, ImageDraw
from atelier.ai import scene_still_forms, scene_strokes
from atelier.paint.stroke_render import render

PROMPT="still life, one glossy teal ceramic mug and one matte red apple on a pale wooden table"

def reference():
    im=Image.new("RGB",(360,440),(229,219,200))
    d=ImageDraw.Draw(im)
    d.rectangle((0,230,360,440),fill=(203,174,134))
    d.rounded_rectangle((98,270,321,314),radius=16,fill=(134,113,90)) # cast shadows
    d.rounded_rectangle((243,253,328,276),radius=10,fill=(159,120,102)) # detached color in background
    cx,cy,rx,ry=116,173,53,15
    d.ellipse((146,208,216,304),fill=(41,130,134))
    d.ellipse((158,222,202,290),fill=(203,174,134))
    d.rounded_rectangle((cx-rx,cy,cx+rx,337),radius=10,fill=(41,130,134))
    d.ellipse((cx-rx,cy-ry,cx+rx,cy+ry),fill=(41,130,134))
    d.ellipse((cx-rx+4,cy-ry+3,cx+rx-4,cy+ry-3),fill=(23,77,84))
    d.ellipse((244,281,308,347),fill=(175,39,25))
    return im

class SceneStillFormsTest(unittest.TestCase):
    def test_rough_and_ink_keep_two_objects_without_cast_shadow_lines(self):
        im=reference()
        got=scene_still_forms.composition(im,PROMPT)
        self.assertIsNotNone(got)
        paths,masses,ground,ink=got
        self.assertEqual(len(masses),2)
        self.assertEqual(len(paths),4) # outer silhouette, handle opening, apple, mug rim
        for strokes in (scene_strokes.pencil(im,paths,ground),
                        scene_strokes.ink(im,ink,"gpen",major_count=len(paths))):
            frame=render(strokes,im.size)
            px=np.asarray(frame.convert("L"))
            self.assertLess(px[278:350,239:315].min(),200)
            self.assertFalse(np.any(px[250:275,240:335]<245))
            self.assertFalse(np.any(px[272:312,218:235]<245))
        self.assertIsNone(scene_still_forms.composition(im,PROMPT+", a second apple"))
        self.assertIsNone(scene_still_forms.composition(Image.new("RGB", im.size,"blue"),PROMPT))
