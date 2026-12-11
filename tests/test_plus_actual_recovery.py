from pathlib import Path
from unittest.mock import patch
from PIL import Image
from PySide6.QtCore import Qt
from atelier.ai.engine import STOP
from atelier.ai.plus_pipeline import Inspection, Defect
from atelier.ai.finishers import sidecar
from atelier.app.settings import PLUS
from tests.test_proposals import Flow, choose
class PlusActualRecovery(Flow):
    def prepare(self):
        import os
        guide = Path(os.environ['PLUS_GUIDE']) if 'PLUS_GUIDE' in os.environ else Path(__file__).parent / 'fixtures' / 'yukionna.png'
        with Image.open(guide) as im:
            self.guide = im.convert("RGB")
        self.guide.thumbnail((160,224),Image.Resampling.LANCZOS)
        self.calls=[]
        def paint(prompt,seed,**kw):
            self.calls.append(seed)
            return self.guide.copy()
        self.painter.paint=paint
        self.w.feature_tour=lambda *a:None
        self.w.size_pick.addItem("fixed real guide", self.guide.size)
        self.w.size_pick.setCurrentIndex(self.w.size_pick.count()-1)
        choose(self.w,PLUS)
        self.addCleanup(STOP.clear)
    def test_stop_at_actual_plus_color_has_guide_but_no_saved_result(self):
        self.prepare()
        hit=[]
        orig=self.w.show_phase_work
        def watch(img,tag):
            ans=orig(img,tag)
            if tag["layer"]=="塗り":hit.append(True)
            else:self.w._player().finish()
            return ans
        self.w.show_phase_work=watch
        with patch('atelier.ai.plus_pipeline.inspect',return_value=Inspection(unknown=("isolated test",))):
            self.start("still life")
            self.until(lambda:hit or self.w.thread is None)
            self.assertTrue(hit)
            self.w.stop()
            self.until(lambda:not any(q.isRunning() for q,*_ in getattr(self.w,"_zombies",[])))
        self.assertEqual(len(self.calls),1)
        guide=self.w.studio.last_phase_keep/"01-生成した下敷き.png"
        with Image.open(guide) as im:self.assertEqual(im.convert('RGB').tobytes(),self.guide.tobytes())
        self.assertFalse(list(self.w.studio.out.glob('*/*.png')))
        self.assertFalse(self.w.batch)
        self.assertFalse(self.w.images)
        self.assertFalse(self.w.library.items)
        self.assertFalse(any(self.w.activity.list.item(i).data(Qt.UserRole) for i in range(self.w.activity.list.count())))
        self.assertTrue(any(str(guide) in msg and '完成PNGとは別に残っています' in msg for msg in self.said),self.said)
        print(f'STOP: same guide only under .stages={guide.is_file()}; regular PNG/history/index 0; explicit UI path yes')
    def test_simultaneous_seed_replay_has_distinct_archives(self):
        self.prepare()
        out=self.w.studio
        realimg=self.guide.copy()
        altered=realimg.copy()
        altered.putpixel((5,5),(100,200,5))
        with patch('time.strftime',side_effect=lambda fmt,*a: {'%Y-%m-%d':'2026-12-11','%Y%m%d-%H%M%S':'20261211-200000'}.get(fmt,'fixed')):
            a=out._save(realimg,100,{'drawing_route':'plus','text':'first'})
            b=out._save(altered,100,{'drawing_route':'plus','text':'second'})
        self.assertNotEqual(a,b)
        self.assertEqual(sidecar(a)['text'],'first')
        self.assertEqual(sidecar(b)['text'],'second')

    def check_finished(self,review,index_count):
        self.prepare()
        show=self.w.show_phase_work
        def paced_manual_frames(image,tag):
            output=show(image,tag)
            player=self.w._player()
            for i in range(10000):
                if not player.active():break
                player._tick()
            self.assertFalse(player.active(), tag["layer"])
            return output
        self.w.show_phase_work=paced_manual_frames
        with patch('atelier.ai.plus_pipeline.inspect',return_value=review):
            self.draw("still life")
        self.assertEqual(len(self.calls),1)
        self.assertEqual(len(self.w.batch),1)
        path=Path(self.w.batch[0])
        self.assertTrue(path.is_file())
        self.assertIn(str(path),self.w.images)
        self.assertTrue(any(self.w.activity.list.item(i).data(Qt.UserRole)==str(path) for i in range(self.w.activity.list.count())))
        self.assertEqual(len(self.w.library.items),index_count)
        with Image.open(path) as im:self.assertEqual(im.convert('RGB').tobytes(),self.guide.tobytes())
        print(f'FINISH: same PNG=True; history 1; index {index_count}')

    def test_actual_completed_plus_unknown_remains_in_history_and_library(self):
        self.check_finished(Inspection(unknown=('not checked',)),1)

    def test_actual_completed_plus_known_defect_remains_in_history_not_library(self):
        self.check_finished(Inspection(defects=(Defect('missing','known failure'),)),0)
