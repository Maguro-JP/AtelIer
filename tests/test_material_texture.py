import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")

import numpy as np
from PIL import Image, ImageDraw
from atelier.ai import draw_tools
from atelier.paint import material_texture as mt


class MaterialTextureTest(unittest.TestCase):
    def setUp(self):
        self.image = Image.new("RGBA", (256,160), (185,166,141,255))
        self.mask = Image.new("L", self.image.size)
        ImageDraw.Draw(self.mask).rectangle((37,19,201,129),fill=255)
        ImageDraw.Draw(self.image).line((0,75,255,75),fill=(18,18,18,255),width=7)
        ImageDraw.Draw(self.image).rectangle((50,50,55,63),fill=(60,70,80,120))

    def test_registered_presets_deterministic_and_confined(self):
        self.assertIn("material_texture", dict(draw_tools.tool_list()))
        unique=set()
        a=np.asarray(self.image)
        safe=(np.asarray(self.mask)==0)|(np.asarray(self.image.convert("L"))<72)|(a[...,3]!=255)
        for material in mt.PRESETS:
            options=dict(material=material, count=17, density=44)
            out=draw_tools.apply("material_texture", self.image, mask=self.mask, **options)
            self.assertTrue(np.array_equal(np.asarray(out)[safe],a[safe]),material)
            self.assertEqual(out.tobytes(),mt.apply(self.image,self.mask,**options).tobytes())
            unique.add(out.tobytes())
        self.assertEqual(len(unique), 16)

    def test_count_changes_frequency_density_only_scales_alpha(self):
        x=np.arange(256,dtype=float)[None,:]
        y=np.array([[31.]])
        counts=[]
        for n in (9,27):
            z=mt.relief("wood",x,y,count=n,angle=90)
            counts.append(np.count_nonzero(np.diff(np.sign(z),axis=-1)))
        self.assertGreater(counts[1], counts[0]*2)
        def layer(d):
            return np.asarray(mt.layer(self.image,self.mask, material="linen",count=18,density=d))
        low, high = layer(25), layer(75)
        self.assertTrue(np.array_equal(low[...,:3],high[...,:3]))
        self.assertTrue(np.abs(low[...,3].astype(float)*3-high[...,3]).max()<=2)
        self.assertFalse(layer(0).any())

    def test_selection_change_does_not_shift_origins(self):
        narrow=self.mask.copy()
        ImageDraw.Draw(narrow).rectangle((0,0,128,159),fill=0)
        for kind in ("paper","hammered_metal"):
            wide=mt.layer(self.image,self.mask,material=kind)
            part=mt.layer(self.image,narrow,material=kind)
            sel=np.asarray(narrow)>0
            np.testing.assert_array_equal(np.asarray(wide)[sel],np.asarray(part)[sel])

    def test_missing_selection_and_bounds(self):
        for args in ({"count":0},{"density":101},{"angle":182},{"seed":-1}):
            with self.assertRaises(ValueError):
                mt.layer(self.image,self.mask,material="paper",**args)
        with self.assertRaises(ValueError):
            mt.layer(self.image,None,material="paper")


class TextureWindowTest(unittest.TestCase):
    def test_real_menu_dialog_texture_layer_and_undo(self):
        from PySide6.QtCore import QRect
        from PySide6.QtWidgets import QDialog
        from atelier.ai.engine import Studio
        from atelier.app.main_window import Window
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        from atelier.app.window.texture_tool import MaterialDialog
        from tests.test_draw import FakePainter, FakeWords
        from tests.test_editing import app
        qapp=app()
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            src=root/"canvas.png"
            Image.new("RGB",(192,144),"#beac93").save(src)
            w=Window(Studio(FakeWords(),FakePainter(),root))
            try:
                w.edit_image(str(src))
                old=qimage_to_pil_rgba(w.canvas.flatten())
                def material_action():
                    menu=w.build_canvas_menu()
                    return menu,next(a for a in menu.actions() if a.objectName()=="material_texture")
                _,action=material_action()
                self.assertFalse(action.isEnabled())
                w.canvas.set_selection(QRect(31,27,100,80))
                menu,action=material_action()
                self.assertTrue(action.isEnabled())
                n=len(w.canvas.layers)
                with patch.object(MaterialDialog,"exec",return_value=QDialog.Rejected):
                    action.trigger()
                self.assertEqual(len(w.canvas.layers),n)
                def choose(dialog):
                    dialog.material.setCurrentIndex(dialog.material.findData("wood"))
                    self.assertEqual(dialog.material.currentData(),"wood")
                    dialog.count.setValue(21)
                    dialog.density.setValue(56)
                    self.assertFalse(dialog.preview.pixmap().isNull())
                    return QDialog.Accepted
                with patch.object(MaterialDialog,"exec",choose):
                    action.trigger()
                self.assertEqual(len(w.canvas.layers),n+1)
                self.assertEqual(w.canvas.layers[-1].name, "質感：木目")
                new=qimage_to_pil_rgba(w.canvas.flatten())
                self.assertNotEqual(new.tobytes(),old.tobytes())
                self.assertEqual(new.crop((0,0,30,144)).tobytes(),old.crop((0,0,30,144)).tobytes())
                w.canvas.undo()
                self.assertEqual(qimage_to_pil_rgba(w.canvas.flatten()).tobytes(),old.tobytes())
            finally:
                w.dirty=False
                w.closing_checked=True
                w.close()
                qapp.processEvents()
