"""Controlled real Qt Window+QThread, disk pause, and actual Resume button."""
import os
from contextlib import ExitStack
from unittest import main, mock
from PIL import ImageDraw
from PySide6.QtCore import QThread, QTimer, Qt
from PySide6.QtTest import QTest
from atelier.ai import phase_dirt, phase_tools as pt, phases
from atelier.app.settings import PRECISE
from atelier.app.window.image_convert import qimage_to_pil, qimage_to_pil_rgba
from atelier.files import pause_keep
from atelier.paint.brush_reveal import Player
from atelier.paint.pro_layers import LocalCorrectionReplay
from tests.test_draw import wait_bg, wait_idle
from tests.test_phase_tools import Clean, Rec
from tests.test_proposals import Flow, choose
from tests import pro_stop

def rgb(canvas):
    return qimage_to_pil(canvas.flatten()).convert("RGB").tobytes()

def rgba(layer):
    return qimage_to_pil_rgba(layer.image).tobytes()

def sha(data):
    from hashlib import sha256
    return sha256(data).hexdigest()[:16]

class ProShadowAckWindow(Flow):
    painter_class = Rec
    def setUp(self):
        scoped = mock.patch.dict(os.environ, {"ATELIER_CHECK":"off"})
        scoped.start()
        self.addCleanup(scoped.stop)
        super().setUp()

    def tearDown(self):
        self.w.closing_checked = True
        self.w.close()
        self.tmp.cleanup()

    def test_select_only_does_not_interrupt(self):
        self.exercise("select")

    def test_delete_and_manual_edit_hold_then_resume(self):
        self.exercise("delete")

    def test_premature_natural_exhaustion_holds(self):
        self.exercise("short")

    def test_explicit_stop_does_not_advance(self):
        self.exercise("stop")

    def exercise(self, action):
        w = self.w
        c = w.canvas
        w.feature_tour = lambda *_: None
        w.settings.set("result_place", "キャンバスに置く")
        w.settings.set("phase_confirm", False)
        w.pin_action.setChecked(False)
        w.size_pick.addItem("shadow-ack test", (64, 96))
        w.size_pick.setCurrentIndex(w.size_pick.count() - 1)
        choose(w, PRECISE)

        actual_show = w.show_phase_work
        actual_tick = Player._tick
        actual_local_frame = LocalCorrectionReplay.frame
        shadow_inputs, visited, shadow_outcomes = [], [], []
        state = {}
        errors = []

        def generated_shadow(src, _lit, _face=None, _subject=None):
            shadow_inputs.append(src.convert("RGB").tobytes())
            out = src.copy()
            d = ImageDraw.Draw(out)
            d.rectangle((3, 3, 17, 20), fill="#360e6f")
            d.rectangle((47, 69, 60, 92), fill="#294f34")
            return out, 606

        actual_snapshot = w._before_mandatory_pro_install
        def preexisting_manual(*args,**kw):
            if visited and visited[-1] == "下塗り":
                if "edit" not in state:
                    # Two independent blank user layers above the accepted art. The
                    # first is selected / later deleted; second receives a native edit.
                    c.add_layer()
                    c.layers[c.current].name = "独立の紙（削除する）"
                    state["delete"] = c.layers[c.current]
                    c.add_layer()
                    c.layers[c.current].name = "独立の手描き"
                    state["edit"] = c.layers[c.current]
                    state["delete_at_start"] = rgba(state["delete"])
                    state["edit_at_start"] = rgba(state["edit"])
            return actual_snapshot(*args,**kw)

        def during_stage(img, tag, **kw):
            stage = tag["phase"]
            visited.append(stage)
            if stage != "影":
                return actual_show(img, tag, **kw)
            assert isinstance(w.thread, QThread) and w.thread.isRunning(), type(w.thread)
            before = rgb(c)
            accepted = {l.name: (l, rgba(l)) for l in c.layers if l.name in ("線画","清書")}
            phase = {"before": before, "accepted": accepted, "triggered": False}
            state["shadow"] = phase
            result = actual_show(img, tag, **kw)
            player = w._phase_player
            phase["expected"] = player.final.convert("RGB").tobytes() if player.final is not None else None
            if state.get("resuming"):
                state["resume_begin"] = (before, accepted, rgba(state["edit"]))
            return result

        def choose_layer(layer):
            from atelier.panels.layer_panel import ROLE_INDEX
            i = next(i for i, l in enumerate(c.layers) if l is layer)
            w._refresh_layers()
            view = w.layer_panel.list
            row = next(r for r in range(view.count()) if view.item(r).data(ROLE_INDEX) == i)
            if view.currentRow() == row:
                view.setCurrentRow(-1)
            view.setCurrentRow(row)       # production LayerPanel row-selection handler
            if c.layers[c.current] is not layer:
                raise AssertionError("LayerPanel failed to select the requested layer")

        def perform():
            if action == "select":
                choose_layer(state["delete"])
            elif action == "delete":
                choose_layer(state["edit"])
                changed = c.draw_stroke([(24, 46), (39, 47)], color="#f40036", size=5)
                if not changed:
                    raise AssertionError("native independent edit did not reach canvas")
                state["played_edit"] = rgba(state["edit"])
                choose_layer(state["delete"])
                c.delete_layer(keep_file=True)
                choose_layer(state["edit"])
            elif action == "short":
                state["truncate"] = True
            else:
                QTest.mouseClick(w.stop_button, Qt.LeftButton)

        def guarded_action():
            try:
                perform()
                state["acted"] = True
            except Exception as err:
                errors.append(repr(err))

        def tick(player):
            result = actual_tick(player)
            phase = state.get("shadow")
            if not phase or phase["triggered"] or state.get("acted") or not player.active():
                return result
            current = rgb(c)
            if phase["expected"] is not None and current not in (phase["before"], phase["expected"]):
                phase["triggered"] = True
                state["actual_partial"] = current
                QTimer.singleShot(0, w, guarded_action)
            return result

        def local_frame(rep):
            if state.get("truncate") and not state.get("resuming"):
                raise StopIteration  # simulate natural-looking early exhaustion, not fault/Stop
            return actual_local_frame(rep)

        def completed():
            phase = state.get("shadow")
            if phase and not phase.get("recorded"):
                phase["recorded"] = True
                shadow_outcomes.append((rgb(c), phase["expected"], w._phase_player.failed))
        c.replay_finished.connect(completed)

        with ExitStack() as patches:
            for obj, name, kw in (
                (pause_keep, "ROOT", {"new": self.d / "paused"}),
                (Player, "PHASE_RATE", {"new": 20.0}),
                (Player, "_tick", {"new": tick}),
                (LocalCorrectionReplay, "frame", {"new": local_frame}),
                (w, "show_phase_work", {"new": during_stage}),
                (w, "_before_mandatory_pro_install", {"new": preexisting_manual}),
                # 偽の模型の絵は Pro の検品を通らない。直しの工程を足し始めたら利用者と同じく止める（tests/pro_stop.py）
                (phases, "draw", {"side_effect": lambda *a, **kw: pro_stop.draw(*a, **kw, checks=Clean)}),
                (phase_dirt, "admit", {"side_effect": lambda before, after, **kw: (after or before, [], {})}),
                (pt, "light", {"return_value": {"readable": True, "dx": 7.0, "dy": -8.0, "side": "右"}}),
                (pt, "shade_second", {"side_effect": generated_shadow}),
            ):
                patches.enter_context(mock.patch.object(obj, name, **kw))
            self.start("1girl, manga, red scarf")
            wait_idle(self.qapp,w,45)
            wait_bg(self.qapp,w)
            self.assertFalse(errors, errors)
            self.assertTrue(state.get("acted"), (visited,self.said[-18:]))
            self.assertTrue(shadow_outcomes, visited)
            print("FIRST", action, visited, "shadow", [(sha(a),sha(b) if b else None,why) for a,b,why in shadow_outcomes], flush=True)

            accepted = state["shadow"]["accepted"]
            self.assertIn("清書",accepted)
            if action == "select":
                shown, target, why = shadow_outcomes[0]
                self.assertFalse(why)
                self.assertEqual(shown, target)
                self.assertEqual(rgba(state["delete"]),state["delete_at_start"])
                self.assertEqual(rgba(state["edit"]),state["edit_at_start"])
                return
            if action == "stop":
                self.until(lambda: not any(t.isRunning() for t, *_ in getattr(w,"_zombies",())))
                self.assertNotIn("ディテール", visited)
                self.assertFalse(w.batch)
                for lay, pix in accepted.values():
                    self.assertTrue(any(l is lay for l in c.layers))
                    self.assertEqual(rgba(lay), pix)
                self.assertTrue(any("止めました" in str(s) for s in self.said), self.said[-15:])
                return

            self.assertEqual(visited.count("影"), 1)
            self.assertNotIn("ディテール", visited)
            self.assertFalse(w.batch)
            if action == "delete":
                self.assertFalse(any(l is state["delete"] for l in c.layers))
                expected_edit = state["played_edit"]
            else:
                self.assertTrue(any(l is state["delete"] for l in c.layers))
                self.assertEqual(rgb(c), state["shadow"]["before"])
                self.assertTrue(any("最後まで描かれていません" in str(s) for s in self.said))
                expected_edit = state["edit_at_start"]
            self.assertEqual(rgba(state["edit"]),expected_edit)
            for lay,pix in accepted.values():
                self.assertTrue(any(l is lay for l in c.layers))
                self.assertEqual(rgba(lay),pix)

            pending, = pause_keep.listing()
            key = pending["key"]
            p = pause_keep.root() / f"{key}.pickle"
            self.assertTrue(p.is_file())
            checkpoint = pause_keep.state(key)
            plan = checkpoint["plan"]
            step = plan["steps"][plan["pos"]]
            self.assertEqual((step["phase"],step["kind"],step["status"]),(7,"draw","todo"))
            self.assertEqual(checkpoint["st"]["image"].convert("RGB").tobytes(),shadow_inputs[0])
            self.assertTrue(w.activity.resume_tool.isVisible())
            before = tuple(visited)
            state["resuming"] = True
            QTest.mouseClick(w.activity.resume_tool, Qt.LeftButton)
            wait_idle(self.qapp,w,45)
            wait_bg(self.qapp,w)
            self.assertEqual(shadow_inputs[1],shadow_inputs[0])
            post = visited[len(before):]
            self.assertEqual(post[0],"影")
            self.assertFalse(any(x in ("線画","清書","下塗り") for x in post),post)
            self.assertEqual(sum(x["op"] == "paint" for x in self.painter.rec),1)
            _, prior_layers, edit = state["resume_begin"]
            self.assertEqual(edit,expected_edit)
            for name,(lay,pix) in accepted.items():
                self.assertIs(prior_layers[name][0],lay)
                self.assertEqual(prior_layers[name][1],pix)
            shown,target,why = shadow_outcomes[1]
            self.assertEqual(shown,target)
            self.assertFalse(why)
            print("RESUME", post, "paint calls", len(self.painter.rec), "accepted+manual layers preserved through resume start", flush=True)

if __name__ == "__main__":
    main(verbosity=2)
