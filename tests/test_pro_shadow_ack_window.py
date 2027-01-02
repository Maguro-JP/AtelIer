"""精度優先（Pro）の影の工程を道具が描いている間に、利用者が操作したときの試験（本物の窓と QThread）。

Pro は工程を道具で描く（PRO_TOOL_DRAW、0.1.196）。道具は描いているレイヤーを物で追うので、利用者が別のレイヤーを
選ぶ・消す・描くのは、描いている影を止めない。道具が影を描き終えずに止まったときは、描き終えたことにして次へ
進まず、描き手を止めて影から再開できるようにする（途中保存と「再開」のボタン）。止めるを押したら、そこで止まる。
"""
import os
from contextlib import ExitStack
from unittest import main, mock

from PIL import ImageDraw
from PySide6.QtCore import QTimer, Qt
from PySide6.QtTest import QTest

from atelier.ai import base_paint, light_steps, phase_dirt, phase_tools as pt, phases, progress_watch
from atelier.app.settings import PRECISE
from atelier.app.window.image_convert import qimage_to_pil_rgba
from atelier.files import pause_keep
from atelier.paint import pro_guard
from tests import pro_stop
from tests.test_draw import wait_bg, wait_idle
from tests.test_phase_tools import Clean, Rec
from tests.test_proposals import Flow, choose


def rgba(layer):
    return qimage_to_pil_rgba(layer.image).tobytes()


class ProShadowAckWindow(Flow):
    painter_class = Rec

    def setUp(self):
        scoped = mock.patch.dict(os.environ, {"ATELIER_CHECK": "off"})
        scoped.start()
        self.addCleanup(scoped.stop)
        super().setUp()

    def tearDown(self):
        self.w.closing_checked = True
        self.w.close()
        self.tmp.cleanup()

    def test_select_only_does_not_interrupt(self):
        self.exercise("select")

    def test_delete_and_manual_edit_do_not_interrupt(self):
        self.exercise("delete")

    def test_tool_failure_holds_then_resume(self):
        self.exercise("short")

    def test_explicit_stop_does_not_advance(self):
        self.exercise("stop")

    def wait_run(self):
        # 回の全体の秒では切らない。工程・途中の絵・道具の筆のどれかが届けば数え直し、進みが 120 秒止まったときだけ落とす
        watch = progress_watch.StallClock(120.0)
        while self.w.thread is not None and not watch.stalled():
            wait_idle(self.qapp, self.w, 1)
        wait_bg(self.qapp, self.w)
        self.assertIsNone(self.w.thread, "回の進みが 120 秒止まった")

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
        queue = w._tool_queue()
        queue.rate = 50.0   # 道具は 1 工程 20 秒ほどで描く（0.1.250）。この試験が見るのは操作の扱いなので、速さだけを上げる
        player = queue.player
        real_step = player.step
        state = {"phases": []}
        errors, shadow_inputs = [], []

        def generated_shadow(src, _lit, _face=None, _subject=None):
            shadow_inputs.append(src.convert("RGB").tobytes())
            out = src.copy()
            d = ImageDraw.Draw(out)
            d.rectangle((3, 3, 17, 20), fill="#360e6f")
            d.rectangle((47, 69, 60, 92), fill="#294f34")
            # 影は 1 つのまとまりを 1〜2 本で描き切る。描いている途中で操作できるように、離れたまとまりを足す
            for box in ((47, 3, 60, 18), (3, 69, 17, 92), (3, 34, 14, 52), (49, 34, 60, 52), (26, 78, 38, 92)):
                d.rectangle(box, fill="#2a2030")
            return out, 606

        def user_layers():
            # 採用済みの絵とは別の、利用者の白紙のレイヤーを 2 枚。1 枚は選ぶ・消す、もう 1 枚には手で描く
            c.add_layer()
            c.layers[c.current].name = "独立の紙（削除する）"
            state["delete"] = c.layers[c.current]
            c.add_layer()
            c.layers[c.current].name = "独立の手描き"
            state["edit"] = c.layers[c.current]
            state["delete_at_start"] = rgba(state["delete"])
            state["edit_at_start"] = rgba(state["edit"])

        def choose_layer(layer):
            from atelier.panels.layer_panel import ROLE_INDEX
            i = next(i for i, x in enumerate(c.layers) if x is layer)
            w._refresh_layers()
            view = w.layer_panel.list
            row = next(r for r in range(view.count()) if view.item(r).data(ROLE_INDEX) == i)
            if view.currentRow() == row:
                view.setCurrentRow(-1)
            view.setCurrentRow(row)   # レイヤーの欄の行を選ぶ（本物の選ぶ処理）
            if c.layers[c.current] is not layer:
                raise AssertionError("レイヤーの欄で選べなかった")

        def perform():
            if action == "select":
                choose_layer(state["delete"])
            elif action == "delete":
                choose_layer(state["edit"])
                if not c.draw_stroke([(24, 46), (39, 47)], color="#f40036", size=5):
                    raise AssertionError("手で描いた線がキャンバスに届かない")
                state["played_edit"] = rgba(state["edit"])
                choose_layer(state["delete"])
                c.delete_layer(keep_file=True)
                choose_layer(state["edit"])
            elif action == "stop":
                QTest.mouseClick(w.stop_button, Qt.LeftButton)

        def act():
            try:
                perform()
                state["acted"] = True
            except Exception as err:   # noqa: BLE001
                errors.append(repr(err))

        def step(dt):
            cur = queue.current
            if cur and (not state["phases"] or state["phases"][-1] != cur):
                state["phases"].append(cur)
            if cur == "影" and "made" not in state:
                state["made"] = True
                QTimer.singleShot(0, w, user_layers)
            if cur == "影" and player.strokes_done >= 3 and "edit" in state and not state.get("fired"):
                state["fired"] = True
                state["accepted"] = {x.name: (x, rgba(x)) for x in c.layers if x.name in ("線画", "清書")}
                if action == "short":
                    raise RuntimeError("試験: 道具の故障")   # 画面のタイマーの中で落ちる（描いた所までは残る）
                QTimer.singleShot(0, w, act)
            return real_step(dt)
        player.step = step

        real_from_reference = light_steps.from_reference
        with ExitStack() as patches:
            for obj, name, kw in (
                (pause_keep, "ROOT", {"new": self.d / "paused"}),
                # 偽の模型の絵は Pro の検品を通らない。直しの工程を足し始めたら利用者と同じく止める（tests/pro_stop.py）
                (phases, "draw", {"side_effect": lambda *a, **kw: pro_stop.draw(*a, **kw, checks=Clean)}),
                (phase_dirt, "admit", {"side_effect": lambda before, after, **kw: (after or before, [], {})}),
                (pt, "light", {"return_value": {"readable": True, "dx": 7.0, "dy": -8.0, "side": "右"}}),
                (pt, "shade_second", {"side_effect": generated_shadow}),
                # Pro の影は手本の明るさの形から描く（light_steps.from_reference）。この試験が見るのは操作の扱いなので、影の中身は同じ偽物にする
                (light_steps, "from_reference", {"side_effect": lambda img, ref, kind, hold=None, keep_lines=True, ink=None: (
                    generated_shadow(img, None) if kind == "影" else real_from_reference(img, ref, kind, hold, keep_lines))}),
                # 偽物の影は手本に無い色なので、手本から遠ざかった所として塗り戻される。影の工程に届くよう、この見張りだけ外す
                (base_paint, "pushed_away", {"return_value": None}),
            ):
                patches.enter_context(mock.patch.object(obj, name, **kw))
            pro_guard.VIOLATIONS.clear()
            self.start("1girl, manga, red scarf")
            self.wait_run()
            self.assertFalse(errors, errors)
            self.assertTrue(state.get("fired"), (state["phases"], self.said[-10:]))
            self.assertFalse(pro_guard.VIOLATIONS, list(pro_guard.VIOLATIONS)[:5])
            accepted = state["accepted"]
            self.assertIn("清書", accepted)
            for lay, pix in accepted.values():   # 採用済みの線画・清書は、どの操作でもそのまま残る
                self.assertTrue(any(x is lay for x in c.layers))
                self.assertEqual(rgba(lay), pix)
            log = [(x["name"], x["error"]) for x in queue.log]

            if action in ("select", "delete"):
                self.assertTrue(state.get("acted"))
                # 別のレイヤーの操作は影を止めない。影は終わりまで描かれ、後の工程へ進む
                self.assertIn(("影", None), log, log)
                self.assertIn("仕上げ", [x[0] for x in log], log)
                self.assertFalse(pause_keep.listing())
                shadow = next(x for x in c.layers if x.name == "影")
                self.assertGreater(qimage_to_pil_rgba(shadow.image).getextrema()[3][1], 0)
                if action == "select":
                    self.assertTrue(any(x is state["delete"] for x in c.layers))
                    self.assertEqual(rgba(state["delete"]), state["delete_at_start"])
                    self.assertEqual(rgba(state["edit"]), state["edit_at_start"])
                else:
                    self.assertFalse(any(x is state["delete"] for x in c.layers))   # 消したレイヤーは戻らない
                    self.assertEqual(rgba(state["edit"]), state["played_edit"])     # 手で描いた線は残る
                return
            if action == "stop":
                self.until(lambda: not any(t.isRunning() for t, *_ in getattr(w, "_zombies", ())))
                self.assertTrue(state.get("acted"))
                self.assertEqual(log[-1][0], "影", log)   # 影のあとは描かない
                self.assertFalse(w.batch)
                self.assertTrue(any("止めました" in str(s) for s in self.said), self.said[-15:])
                return

            # 道具が影を描き終えずに止まった。次の工程（明暗）へ進まず、影から再開できる形で止まる
            self.assertEqual(log[-1][0], "影", log)
            self.assertTrue(log[-1][1], log)
            self.assertFalse(w.batch)
            self.assertEqual(rgba(state["edit"]), state["edit_at_start"])
            pending, = pause_keep.listing()
            checkpoint = pause_keep.state(pending["key"])
            plan = checkpoint["plan"]
            step_now = plan["steps"][plan["pos"]]
            # 影の絵は決まっていて、筆だけが描き終えていない。影の検品で止まり、描き終えていない影を、続きの初めに筆へ渡せる形で残す
            self.assertEqual((step_now["phase"], step_now["kind"], step_now["status"]), (phases.NAMES.index("影"), "check", "todo"))
            self.assertEqual([u["phase"] for u in checkpoint["unseen"]], [phases.NAMES.index("影")])
            self.assertTrue(w.activity.resume_tool.isVisible())
            paints = sum(x["op"] == "paint" for x in self.painter.rec)
            before = len(queue.log)
            QTest.mouseClick(w.activity.resume_tool, Qt.LeftButton)
            self.wait_run()
            post = [(x["name"], x["error"]) for x in queue.log[before:]]
            self.assertEqual(post[0], ("影", None), post)   # 再開は影から描き、線画・清書・塗りは描き直さない
            self.assertFalse(any(x[0] in ("構図ラフ", "アタリ", "線画", "清書", "塗り") for x in post), post)
            self.assertEqual(sum(x["op"] == "paint" for x in self.painter.rec), paints)   # 模型に描き直させない
            self.assertEqual(shadow_inputs[-1], shadow_inputs[0])   # 影の手本は止めた所の絵から作る
            for lay, pix in accepted.values():
                self.assertTrue(any(x is lay for x in c.layers))
                self.assertEqual(rgba(lay), pix)
            self.assertEqual(rgba(state["edit"]), state["edit_at_start"])


if __name__ == "__main__":
    main(verbosity=2)
