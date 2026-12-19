"""Regression test for per-result Pro completion metadata."""
import unittest
from unittest.mock import patch
import sys


class BatchCompletionTest(unittest.TestCase):
    def test_result_metadata_survives_queued_delivery(self):
        with patch.dict(sys.modules):
            from pathlib import Path
            win=Path(__file__).resolve().parents[1]/'atelier/app/window'
            handler=(win/'ai_results.py').read_text(encoding='utf-8')
            worker=(win/'jobs.py').read_text(encoding='utf-8')
            PHASES=handler
            SOURCES=[(True,handler,worker,worker)]
            import ast,types
            from pathlib import Path
            from types import SimpleNamespace as S
            from PySide6.QtCore import Signal, QObject, QCoreApplication, Qt
            from PySide6.QtWidgets import QApplication
            app=QApplication.instance() or QApplication([])
            ai=types.ModuleType('atelier.ai'); ai.finishers=None
            sys.modules['atelier']=types.ModuleType('atelier');sys.modules['atelier.ai']=ai
            def install(source,name,cls):
                tree=ast.parse(source)
                node=next(x for x in ast.walk(tree) if isinstance(x,ast.FunctionDef) and x.name==name)
                namespace={'Path':Path,'preload':lambda p: None}
                exec(compile(ast.Module([node],[]),'<exact source>','exec'), namespace)
                setattr(cls,name,namespace[name])
            class Worker(QObject):
                one=Signal(str,str)
                one_completed=Signal(str,str,object)
            class Receiver(QObject): pass
            ui=types.ModuleType('atelier.ui'); phase=types.ModuleType('atelier.ui.phase_display');phase.drawn=lambda rows:[r for r in rows if r['phase']!='目的']; phase.FIX_LINE='FIX'
            sys.modules['atelier.ui']=ui;sys.modules['atelier.ui.phase_display']=phase
            install(PHASES,'_put_phases',Receiver)
            for candidate, src, draw, emit in SOURCES:
              install(src,'on_one',Receiver)
              install(draw,'_draw_one',Worker)
              if candidate: install(emit,'_emit_one',Worker)
              for delayed,first,legacy_mode in [(x,y,z) for x in (False,True) for y in (1,2) for z in (False,True)]:
                if delayed and legacy_mode: continue
                r=Receiver();worker=Worker();s=S(way='phases',last_asked=None,last_passed=True)
                log=[];r.studio=s;r.job_kind='draw';r.images=[];r.batch=[];r.batch_items=[]
                r._stale=lambda:False;r._phases_asked=lambda:bool(s.last_asked);r._phases_undone=lambda:s.last_passed is not True
                r.pin_action=S(isChecked=lambda:False);r.settings={'result_place':'別ファイル'};r._record_result=lambda p: log.append(('history',p))
                r._pro_live=lambda:{};r.canvas=S(add_phase_layers=lambda pairs:log.append(('phase',pairs)));r._report_unfinished_pro_export=lambda *args:None;r._pro_keep_paused=lambda k:None
                r.say=lambda msg: log.append(('say',msg)); qc=types.ModuleType('atelier.qc.hand_check');qc.summary=lambda v:'QC '+v['labels'][0];sys.modules['atelier.qc.hand_check']=qc
                r.activity=S(status=lambda *a:None,add=lambda *a:None);r.place=lambda p,note: log.append(('place',note))
                r.history=S(setCurrentRow=lambda *a:None);r._entry_tip=r._record=r._keep_research=lambda:None
                r.library=S(add_work=lambda p:log.append(('library',p)));r.run_io=lambda *a:None
                signal=worker.one if legacy_mode else worker.one_completed
                signal.connect(r.on_one,Qt.QueuedConnection)
                worker.studio=s;worker.phase_resume=None;worker.reference=None
                worker._stopped=worker._say=worker._preview=worker._base=lambda *a:None
                worker.text=worker.base=worker.strength=worker.size=worker.style=worker.meta=worker.resume=None
                worker.checks=[]
                def draw(t, seed, **kw):
                  
                  if getattr(s,'last_check',None): s.last_check['labels'][0]='mutated'
                  s.last_phases=[{'phase':'目的','image':'hidden.png'}, {'phase':str(seed),'image':f'{seed}.png','fixed':True}];s.last_passed=seed==1
                  s.last_check={'labels':[str(seed)]};s.last_lost=[str(seed)]
                  return ("A","regular/A.png") if seed==1 else ("B","out/.stages/B/review-preview.png")
                s.draw=draw
                legacy=[];worker.one.connect(lambda p,path:legacy.append((p,path)))
                worker._draw_one(first)
                if not delayed: app.processEvents()
                worker._draw_one(3-first)
                assert worker.checks==[(first==1,[]),(first==2,[])]
                assert len(legacy)==2
                app.processEvents()
                assert len(r.batch)==2
                assert r.images==['regular/A.png'], log
                layers=[v for key,v in log if key=='phase']; expected=[(f'工程 1: {first}',f'{first}.png')]
                if first==2: expected.append(('検品を通っていない絵','out/.stages/B/review-preview.png'))
                assert layers==[expected], log
                assert [v for key,v in log if key=='say']==[f'FIX: {first}',f'模型に伝わらなかった言葉: {first}',f'QC {first}',f'模型に伝わらなかった言葉: {3-first}',f'QC {3-first}'],log
                print(delayed,first,legacy_mode,'ok')




