"""A new drawing never overwrites a prior drawing sharing timestamp and seed."""
import time
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from PySide6.QtGui import QColor

from atelier.ai.finishers import sidecar
from atelier.ai.plus_pipeline import Inspection
from atelier.app.settings import AI_MODE, PLUS
from tests.test_proposals import Flow, choose


class SequentialDrawingSave(Flow):
    def check_draw_twice(self, way):
        choose(self.w, way)
        self.w.feature_tour = lambda *a: None
        size = (112, 128)
        self.w.size_pick.addItem("archive test", size)
        self.w.size_pick.setCurrentIndex(self.w.size_pick.count()-1)
        outputs = []
        def paint(prompt, seed, **kw):
            color = [(127,48,39),(33,72,125)][len(outputs)]
            image = Image.new("RGB", size, color)
            image.paste((230,228,217),(24,22,70,78))
            outputs.append(image)
            return image
        self.painter.paint = paint
        show = self.w.show_phase_work
        def phase(image, tag):
            ans = show(image, tag)
            player = self.w._player()
            # 筆の手順は裏の線で組まれ、コマの進みは実際の秒で決まる。回数で回すと、遅い機械では裏の線が終わる前に
            # 回し終えて「描き終わらない」と落ちた（Actions の regression）。秒で区切って、裏の線を待ちながら回す
            deadline = time.monotonic() + 120
            while player.active() and time.monotonic() < deadline:
                player._tick()
                time.sleep(0.001)
            self.assertFalse(player.active(), tag)
            return ans
        self.w.show_phase_work = phase
        real = time.strftime
        def fixed(format, *args):
            return {"%Y-%m-%d":"2026-12-11","%Y%m%d-%H%M%S":"20261211-204512"}.get(format) or real(format, *args)
        with patch("time.strftime", side_effect=fixed), patch("atelier.ai.plus_pipeline.inspect",
                  return_value=Inspection(unknown=("archive test",))):
            self.draw("a matte cup")
            self.assertEqual(len(self.w.batch),1,self.said)
            first = Path(self.w.batch[0])
            first_bytes = first.read_bytes()
            self.w.canvas.layers[self.w.canvas.current].image.setPixelColor(7,7,QColor("#14d85a"))
            self.draw("a blue lamp")
            self.assertEqual(len(self.w.batch),1,self.said)
            second = Path(self.w.batch[0])
            self.assertEqual(len(outputs),2)
            self.assertNotEqual(first,second)
            self.assertEqual(first.read_bytes(),first_bytes)
            self.assertEqual(sidecar(first)["text"],"a matte cup")
            self.assertEqual(sidecar(second)["text"],"a blue lamp")
            self.assertIn(str(first),self.w.images)
            self.assertIn(str(second),self.w.images)
            with Image.open(first) as im:
                self.assertEqual(im.getpixel((15,15)),outputs[0].getpixel((15,15)))
            with Image.open(second) as im:
                self.assertEqual(im.getpixel((15,15)),outputs[1].getpixel((15,15)))
            self.w.show_history_image(str(first))
            self.assertEqual(str(first),self.w.work_key)
            self.assertEqual(self.w.canvas.layers[self.w.canvas.current].image.pixelColor(7,7),
                             QColor("#14d85a"))

    def test_plus_two_saved_drawings(self):
        self.check_draw_twice(PLUS)

    def test_ai_two_saved_drawings(self):
        self.check_draw_twice(AI_MODE)

    def test_same_seed_from_concurrent_workers(self):
        from concurrent.futures import ThreadPoolExecutor
        def draw(n):
            picture = Image.new("RGB",(8,8),(n,20,40))
            return self.w.studio._save(picture,100,{"drawing_route":"plus","text":str(n)})
        real = time.strftime
        def fixed(fmt,*args):
            return {"%Y-%m-%d":"2026-12-11","%Y%m%d-%H%M%S":"20261211-204512"}.get(fmt) or real(fmt,*args)
        with patch("time.strftime",side_effect=fixed), ThreadPoolExecutor(6) as pool:
            paths = list(pool.map(draw,range(12)))
        self.assertEqual(len(set(paths)),12)
        for n,path in enumerate(paths):
            self.assertEqual(sidecar(path)["text"],str(n))
            with Image.open(path) as im:
                self.assertEqual(im.getpixel((1,1)),(n,20,40))
