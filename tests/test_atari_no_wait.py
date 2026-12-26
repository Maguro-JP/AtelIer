"""アタリの線は、裏の描き直し（元の絵の手・顔の直し）が終わる前に画面へ渡る（B-563）。

前は、描き直しが全部済むまでアタリの線を 1 本も渡さず、手 1 か所と顔で画面の筆が 2 時間近く止まって見えた。
直しを採ったら、直した所に掛かって形の変わった線だけを替える。元の絵が変わらなければ線は 1 本も変えない。
"""
import os
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402
from PySide6.QtCore import QRect  # noqa: E402
from PySide6.QtGui import QColor, QPainter  # noqa: E402

from atelier.ai import atari_follow, atari_strokes, phases  # noqa: E402
from atelier.files import pause_keep  # noqa: E402
from tests import pro_stop  # noqa: E402
from tests import test_pro_draw_with_tools as T  # noqa: E402
from tests.test_phase_tools import CLEAN_HAND, Clean, Rec  # noqa: E402

SIZE = (256, 384)
HAND = (180, 180, 220, 220)
SLOW = 1.0   # 遅い模型の、描き直し 1 回の秒


def line(what, *points, width=3.0):
    return {"what": what, "tool": atari_strokes.TOOL, "color": atari_strokes.COLOR, "width": width,
            "points": [(float(x), float(y), 0.9) for x, y in points]}


def figure_lines(hand_at):
    return [line("頭の丸", (100, 40), (150, 40), (150, 90), (100, 90), (100, 40)),
            line("体の中心線", (128, 90), (128, 300)),
            line("手の軸", (128, 130), (190, 200)),
            line("指の骨", (190, 200), (190 + hand_at, 215))]


def run(mended_by=None, stop_after=None, resume=False, folder=None, moved=0, rest=()):
    """アタリが済むまで Pro を流す。mended_by は手が直るまでの描き直しの回数（None は直らない）。stop_after 回目の描き直しで模型を落とす。
    moved は直した手で動く指の先、rest は直した手に残る軽い指摘。返すのは出来事の並び [(名前, 時刻, 中身)]"""
    log = []
    state = {"calls": 0}

    class Painter(Rec):
        def paint(self, prompt, seed, on_step=None, **kw):
            super().paint(prompt, seed, on_step=on_step, **kw)
            img = Image.new("RGB", SIZE, (238, 236, 230))
            draw = ImageDraw.Draw(img)
            draw.ellipse((90, 30, 166, 110), fill=(240, 200, 180), outline=(60, 40, 40), width=3)
            draw.rectangle((95, 110, 161, 380), fill=(90, 120, 190), outline=(40, 40, 60), width=3)
            draw.ellipse(HAND, fill=(240, 200, 180))
            return img

        def redraw(self, prompt, seed, image, mask, on_step=None, strength=None, **kw):
            state["calls"] += 1
            log.append(("redraw", time.monotonic(), strength))
            for i in (1, 2):
                time.sleep(SLOW / 2)
                if on_step is not None:
                    on_step(i, 2)
            if state["calls"] == stop_after:
                raise MemoryError("途中で止めた")
            out = image.convert("RGB")
            ImageDraw.Draw(out).ellipse((185, 185, 215, 215), fill=(200 + state["calls"], 160, 140))
            log.append(("redrawn", time.monotonic(), strength))
            return out

    def fixed(image):
        r = image.convert("RGB").getpixel((200, 200))[0]
        return mended_by is not None and 200 + mended_by <= r < 240

    class Checks(Clean):
        @staticmethod
        def hands(image, prompt):
            bad = list(rest) if fixed(image) else ["指が 6 本", "爪が無い"]
            return {**CLEAN_HAND, "readable": True, "hands": [{"box": list(HAND), "seen": True, "bad": bad}],
                    "bad": [f"手: {x}" for x in bad]}

    def strokes(base, frame, **kw):
        lines = figure_lines(12 + (moved if fixed(base) else 0))
        return lines, {"drawn": [x["what"] for x in lines], "unread": {}, "assumed": [], "count": len(lines), "perspective": {}}

    painter = Painter()

    def say(message):
        log.append(("say", time.monotonic(), message))
        if message.startswith("構図ラフ（種"):
            painter.stop = True

    def shown(img):
        tag = img.info.get(phases.PHASE_TAG) or {}
        if tag.get("wait_only"):
            log.append(("wait", time.monotonic(), tag))
        elif tag.get("layer") == "アタリ":
            log.append(("show", time.monotonic(), tag))

    with patch.object(pause_keep, "ROOT", Path(folder) / "paused"), patch.object(atari_strokes, "strokes", strokes):
        try:
            pro_stop.draw(painter, "1girl, red scarf", 7, SIZE, Path(folder) / "s", checks=Checks, prefer_quality=True, say=say,
                          on_preview=shown, pause_key="no-wait", resume=resume)
        except pause_keep.Paused:
            log.append(("paused", time.monotonic(), None))
    return log


def of(log, name):
    return [row for row in log if row[0] == name]


class AtariNoWaitTest(unittest.TestCase):
    def setUp(self):
        self.d = self.enterContext(TemporaryDirectory())

    def test_lines_reach_the_screen_before_the_first_redraw(self):
        """直らない手でも、線は 1 回目の描き直しの前に渡り、元の絵が変わらないので 2 度と渡らない"""
        log = run(folder=self.d)
        self.assertEqual(len(phases.FIXES), len(of(log, "redrawn")))
        first = of(log, "show")[0]
        self.assertLess(first[1], of(log, "redrawn")[0][1], "描き直しが終わるまで線を渡していない")
        self.assertTrue(first[2].get("go_on"), "描く側が筆を待つ印のまま")
        self.assertEqual(1, len(of(log, "show")), "元の絵が変わらないのに線を渡し直した")
        # 工程の終わりでは、線を渡し直さずに筆の描き終わりだけを待つ（引いている途中で確かめる工程へ進まない）
        self.assertEqual(1, len(of(log, "wait")))
        self.assertGreater(of(log, "wait")[0][1], of(log, "redrawn")[-1][1])

    def test_only_the_line_of_the_mended_hand_changes(self):
        log = run(mended_by=1, moved=9, folder=self.d)
        first, second = [row[2] for row in of(log, "show")]
        self.assertEqual({"gone": first["strokes"][3:], "new": second["strokes"][3:]}, second.get("line_mend"))
        same = [a == b for a, b in zip(first["strokes"], second["strokes"])]
        self.assertEqual([True, True, True, False], same)

    def test_a_resumed_run_keeps_the_mended_lines(self):
        """直しを採ったあとに止まった回は、続きの初めから直した線を渡す（前の線へ戻して見せない）"""
        more = dict(mended_by=1, moved=9, rest=["爪が無い"], folder=self.d)
        before = run(stop_after=2, **more)
        self.assertTrue(of(before, "paused"))
        self.assertEqual(2, len(of(before, "show")))
        after = run(resume=True, **more)
        mended = of(before, "show")[-1][2]["strokes"]
        self.assertNotEqual(of(before, "show")[0][2]["strokes"], mended)
        for row in of(after, "show"):
            self.assertEqual(mended, row[2]["strokes"])
        self.assertEqual(len(phases.FIXES) - 1, len(of(after, "redrawn")), "済んだ描き直しをやり直した")


class TellTest(unittest.TestCase):
    """筆が止まっている間も、進み具合の欄が 5 秒より短い間に変わる（B-563）"""
    setUp = T.ProWindowDrawsWithToolsTest.setUp
    _close = T.ProWindowDrawsWithToolsTest._close
    begin_run = T.ProWindowDrawsWithToolsTest.begin_run

    def test_every_redraw_says_the_part_the_try_and_the_step(self):
        with TemporaryDirectory() as d:
            said = [m for _n, _t, m in of(run(folder=d), "say") if m.startswith(phases.BEHIND_NOTE)]
        for k, strength in enumerate(phases.FIXES, 1):
            for tail in ("", "（1/2）", "（2/2）"):
                self.assertIn(f"{phases.BEHIND_NOTE}元の絵の手 1 か所の {k}/{len(phases.FIXES)} 回目、強さ {strength}{tail}", said)

    def test_the_window_changes_while_one_step_runs(self):
        self.begin_run()
        w = self.w
        act = w.activity
        act.begin("描いています", "新規")
        act.quiet = True
        note = phases.BEHIND_NOTE + "元の絵の手 1 か所の 2/4 回目、強さ 0.5"
        for title in ("アタリ", "線画／直す 手"):   # 描く工程でも、直す工程でも隠さない
            w.on_status(f"工程 5/60「{title}」")
            self.assertEqual(title, act.phase[2])
            w.on_status(note + "（3/20）")
            seen = []
            for ago in (0, 4, 80):
                act.behind_at = time.time() - ago
                act.last_step = time.time() - ago
                act._show_time()
                seen.append((act.detail.text(), w.statusBar().currentMessage()))
            for detail, bar in seen:
                self.assertEqual("手を描いています（3/20）", detail)   # 裏で描き直していることは言わない（B-757）
                self.assertEqual(detail, bar)
            w.statusBar().clearMessage()
            with patch.object(w, "thread", object()), patch.object(w, "_drop_empty_mends"), patch.object(w, "sync_library_picture"):
                w._tool_idle()   # 筆の順番待ちが空いたときの状態の帯も、同じ文にする
            self.assertEqual("手を描いています（3/20）", w.statusBar().currentMessage())
            times = []
            for took in (10, 14, 90):   # 動いていることは、1 秒ごとに変わる経過で分かる
                act.started = time.time() - took
                act._show_time()
                times.append(act.time.text())
            self.assertEqual(3, len(set(times)), times)
            self.assertNotIn("長く進んでいません", act.alive.text(), "1 段が 80 秒の模型で、進んでいるのに止まったと言った")
        # 1 段の長さが分かったあと、その 3 倍を過ぎたら言う
        act.behind_at = time.time() - 80
        w.on_status(note + "（4/20）")
        act.last_step = time.time() - 200
        act._show_time()
        self.assertNotIn("長く進んでいません", act.alive.text())
        act.last_step = time.time() - 300
        act._show_time()
        self.assertIn("長く進んでいません", act.alive.text())
        # 裏の描き直しが終わったら、秒を足し続けない
        w.on_status("アタリ: 元の絵を 1 か所直しました")
        self.assertIsNone(act.behind)


class WindowTest(unittest.TestCase):
    """本物の窓の受け取り。go_on の印の絵では描き手を待たせず、直した線の絵では変わった線だけを引き直す"""
    setUp = T.ProWindowDrawsWithToolsTest.setUp
    _close = T.ProWindowDrawsWithToolsTest._close
    begin_run = T.ProWindowDrawsWithToolsTest.begin_run

    def give(self, lines, layer="アタリ", tool="color_pencil", **marks):
        from atelier.app.window.jobs import DraftAck
        from atelier.paint import stroke_render
        img = stroke_render.render(lines, SIZE)
        img.info[phases.PHASE_TAG] = {"phase": layer, "no": 1, "need": 5, "total": 1, "layer": layer, "tool": tool, "strokes": lines,
                                      "draw_on_layer": True, **marks}
        ack = DraftAck()
        self.w.show_draft_preview(self.w._worker, img, ack)
        return img, ack

    def pixels(self, name):
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        layer = next((x for x in self.w.canvas.layers if x.name == name), None)
        return None if layer is None else np.asarray(qimage_to_pil_rgba(layer.image)).copy()

    def test_the_painter_is_not_held_and_only_the_changed_line_is_redrawn(self):
        self.begin_run()
        w = self.w
        w._worker.phase_document_epoch = w.canvas.document_epoch
        rough = [dict(line("頭の丸", (60, 60), (200, 60)), tool="pencil", color=(90, 90, 90))]
        self.give(rough, layer="構図ラフ", tool="pencil", go_on=True)
        old, new = figure_lines(12), figure_lines(30)
        _img, ack = self.give(old, go_on=True)
        self.assertTrue(w._tool_drawing())
        self.assertTrue(ack.event.is_set(), "筆が引き終わるまで描き手を待たせた")
        T.drain(w)
        before, rough_before = self.pixels("アタリ"), self.pixels("構図ラフ")
        # 工程の終わりの合図は、線を足さずに筆の描き終わりだけを待つ
        steps = len(w._pro_tool_queue.log)
        _img, ack = self.give(old, wait_only=True)
        self.assertEqual(steps, len(w._pro_tool_queue.log))
        self.assertFalse(w._tool_drawing())
        self.assertTrue(ack.event.is_set())
        now, ack = self.give(old[:3] + new[3:], go_on=True, line_mend={"gone": old[3:], "new": new[3:]})
        self.assertTrue(ack.event.is_set())
        T.drain(w)
        self.assertTrue((rough_before == self.pixels("構図ラフ")).all())
        after = self.pixels("アタリ")
        self.assertEqual(["アタリ"], self.atari_names(), "手を直すたびにレイヤーが増える")
        self.assertGreater(self.shows(new[3], beside=old), 0.95)
        self.assertEqual(0, self.shows(old[3], beside=old[:3] + new[3:]), "直した線が 2 重になった")
        ys, xs = np.nonzero((before != after).any(axis=2))
        self.assertGreaterEqual(ys.min(), 190, "直していない線の所まで触った")
        self.assertGreaterEqual(xs.min(), 180)
        self.assertFalse(w._pro_tool_queue.failures)
        # 印の無い次の工程の絵は、前の筆が全部済むまで今まで通り待つ
        _img, ack = self.give(rough, layer="描き込みラフ", tool="pencil")
        self.assertFalse(ack.event.is_set())

    def shows(self, one, beside=()):
        """線 one の点のうち、アタリのレイヤーのどれかに見えている割合（マスクで隠した所は見えていない）。
        beside の線のすぐ隣の点は、どちらの線か見分けられないので数えない"""
        from atelier.paint.stroke_marks import dilate
        w = self.w
        seen = dilate(w._atari_seen([x for x in w.canvas.layers if x.name == "アタリ" or x.name.startswith("アタリ（直し")]), 2)
        ys, xs = w._atari_points(one, SIZE)
        alone = ~w._atari_area(beside, SIZE, 3)[ys, xs]
        ys, xs = ys[alone], xs[alone]
        self.assertGreater(len(ys), 5)
        return float(seen[ys, xs].mean())

    def atari_names(self):
        return [x.name for x in self.w.canvas.layers if x.name.startswith("アタリ")]

    def start_with(self, lines):
        self.begin_run()
        self.w._worker.phase_document_epoch = self.w.canvas.document_epoch
        self.give(lines, go_on=True)
        T.drain(self.w)

    def test_a_cut_brush_never_leaves_the_hand_without_a_line(self):
        """直しの線を引く前・引く途中で筆を切っても、前の線は見えたまま残り、続きで新しい線を引き終えてから前の線を隠す"""
        old, new = figure_lines(12), figure_lines(30)
        want = old[:3] + new[3:]
        cut = set()
        for steps in (0, 40, 44):   # 直しの線を引き始める前と、引いている途中（1 倍の速さのコマ）
            with self.subTest(steps=steps):
                if steps:
                    self._close()
                    self.setUp()
                self.start_with(old)
                queue = self.w._pro_tool_queue
                queue.rate = 1
                self.give(want, go_on=True, line_mend={"gone": old[3:], "new": new[3:]})
                for _ in range(steps):
                    queue.step(T.DT)
                queue.finish()
                cut.add(0 < self.shows(new[3], beside=old) < 0.95)
                self.assertGreater(self.shows(old[3]), 0.95, "新しい線を引き終える前に、前の線を隠した")
                self.give(want, go_on=True)   # 続きの初めは、直した線を印なしで渡す
                T.drain(self.w)
                for one in want:
                    self.assertGreater(self.shows(one), 0.95, one["what"])
                self.assertEqual(0, self.shows(old[3], beside=want), "引き終えたあとも前の線が残った")
                self.assertEqual(["アタリ"], self.atari_names(), "直しのレイヤーが残った")
                self.assertFalse(queue.failures)
        self.assertIn(True, cut, "引いている途中で切れていない")

    def test_a_finger_moved_a_few_pixels_is_drawn_before_the_old_one_hides(self):
        """指の先が数画素だけ動いた線も、引けている線と見誤らない（見誤ると、新しい線を引かずに前の指だけを隠す）"""
        for at in (15, 18, 21, 24):
            with self.subTest(at=at):
                if at != 15:
                    self._close()
                    self.setUp()
                old, new = figure_lines(12), figure_lines(at)
                self.start_with(old)
                self.give(new, go_on=True)
                T.drain(self.w)
                from atelier.paint.stroke_marks import dilate
                ys, xs = self.w._atari_points(new[3], SIZE)
                seen = self.w._atari_seen([x for x in self.w.canvas.layers if x.name.startswith("アタリ")])
                self.assertGreater(dilate(seen, 1)[ys, xs].mean(), 0.95, "新しい指の線を引いていない")

    def test_a_redraw_without_the_mend_mark_leaves_one_set_of_lines(self):
        """手の線を替えたあとに、替わった線の印の無い引き直し（確かめのあとの直し）が来ても、今の線だけが見える"""
        old, new = figure_lines(12), figure_lines(30)
        self.start_with(old)
        self.give(old[:3] + new[3:], go_on=True, line_mend={"gone": old[3:], "new": new[3:]})
        T.drain(self.w)
        self.give(old)
        T.drain(self.w)
        for one in old:
            self.assertGreater(self.shows(one), 0.95, one["what"])
        self.assertEqual(0, self.shows(new[3], beside=old), "替わる前の手の線が残った")
        # 同じ線がもう一度来ても、何も描かず、レイヤーも元に戻すの 1 手も増やさない
        w = self.w
        before = [(x.name, x.image.copy()) for x in w.canvas.layers], len(w.canvas.undo_stack)
        self.give(old, go_on=True)
        T.drain(w)
        self.assertEqual(before, ([(x.name, x.image) for x in w.canvas.layers], len(w.canvas.undo_stack)))


    def cut_mend(self, old, new, steps=44):
        """直しの線を引いている途中で筆を切り、直しのレイヤーが残った所で止める"""
        self.start_with(old)
        queue = self.w._pro_tool_queue
        queue.rate = 1
        self.give(old[:3] + new[3:], go_on=True, line_mend={"gone": old[3:], "new": new[3:]})
        for _ in range(steps):
            queue.step(T.DT)
        queue.finish()
        self.assertEqual(["アタリ", "アタリ（直し）"], self.atari_names())

    def test_the_mend_layer_hides_with_the_sketches_at_the_clean_stage(self):
        """途中で切って残った直しのレイヤーも、清書に入るときに「アタリ」と一緒に隠す"""
        self.cut_mend(figure_lines(12), figure_lines(30))
        ink = [dict(x, tool="pen", color=(20, 20, 20)) for x in figure_lines(12)[:3]]
        self.give(ink, layer="清書", tool="pen")
        T.drain(self.w)
        self.assertFalse(self.w._pro_tool_queue.failures)
        self.assertEqual([], [x.name for x in self.w.canvas.layers if x.name.startswith("アタリ") and x.visible])

    def test_lines_the_user_hid_do_not_count_as_shown(self):
        """直しのあと、利用者がアタリのレイヤーを全部隠してから再開すると、手の線も含めて全部を引き直す"""
        for steps in (0, 44):   # 直しを引き終えた回と、途中で切れた回
            with self.subTest(steps=steps):
                if steps:
                    self._close()
                    self.setUp()
                old, new = figure_lines(12), figure_lines(30)
                want = old[:3] + new[3:]
                self.cut_mend(old, new)
                self.w.canvas.select(next(i for i, x in enumerate(self.w.canvas.layers) if x.name == "アタリ（直し）"))
                if not steps:
                    self.give(want, go_on=True)   # 利用者が選んでいる直しのレイヤーは、まとめずに残す
                    T.drain(self.w)
                    self.assertEqual(["アタリ", "アタリ（直し）"], self.atari_names())
                    self.w.canvas.select(0)
                chosen = self.w.canvas.layers[self.w.canvas.current]
                hid = [x for x in self.w.canvas.layers if x.name.startswith("アタリ")]
                for x in hid:
                    x.visible = False
                self.give(want, go_on=True)
                T.drain(self.w)
                self.assertFalse(any(x.visible for x in hid), "利用者が隠したレイヤーを出した")
                fresh = [x for x in self.w.canvas.layers if x.name.startswith("アタリ") and x.visible]
                self.assertEqual(["アタリ"], [x.name for x in fresh])
                self.assertIs(chosen, self.w.canvas.layers[self.w.canvas.current], "利用者の選んだレイヤーが動いた")
                from atelier.paint.stroke_marks import dilate
                seen = dilate(self.w._atari_seen(fresh), 2)
                for one in want:
                    ys, xs = self.w._atari_points(one, SIZE)
                    self.assertGreater(seen[ys, xs].mean(), 0.95, one["what"])

    def test_undo_after_the_mend_brings_back_the_lines_before_it(self):
        """直しのレイヤーをまとめても、元に戻すで、直す前の線と利用者が別のレイヤーに描いた線がそのまま戻る"""
        from PySide6.QtGui import QColor
        from atelier.paint.canvas import Layer, blank
        old, new = figure_lines(12), figure_lines(30)
        self.start_with(old)
        canvas = self.w.canvas
        canvas.layers.append(Layer("自分の線", blank(*SIZE)))
        canvas.select(len(canvas.layers) - 1)
        before, steps = self.pixels("アタリ"), len(canvas.undo_stack)
        queue = self.w._pro_tool_queue
        queue.rate = 1
        self.give(old[:3] + new[3:], go_on=True, line_mend={"gone": old[3:], "new": new[3:]})
        for _ in range(44):
            queue.step(T.DT)
        canvas.snapshot()   # 筆が直している間に、利用者が自分のレイヤーに描く
        canvas.layers[canvas.current].image.fill(QColor("red"))
        T.drain(self.w)
        self.assertEqual(["アタリ"], self.atari_names())
        self.assertEqual("自分の線", canvas.layers[canvas.current].name, "利用者の選んだレイヤーが動いた")
        canvas.undo()   # 1 回目で、利用者の線だけが消える
        self.assertFalse(self.pixels("自分の線")[..., 3].any(), "元に戻す 1 回で、利用者の線が消えない")
        self.assertEqual(["アタリ"], self.atari_names())
        self.assertIn("アタリ", self.w._pro_live(), "窓が工程のレイヤーを見失った")
        canvas.undo()
        self.assertEqual(steps, len(canvas.undo_stack), "まとめた手を余計に積んだ")
        self.assertIsNone(next(x for x in canvas.layers if x.name == "アタリ").mask)
        self.assertTrue((self.pixels("アタリ") == before).all())
        self.assertFalse(self.pixels("自分の線")[..., 3].any(), "別のレイヤーの絵を戻した")

    def mend_while(self, act):
        """手の線を直す筆の途中で act() をして、引き終えるまで進める"""
        old, new = figure_lines(12), figure_lines(30)
        queue = self.w._pro_tool_queue
        queue.rate = 1
        self.give(old[:3] + new[3:], go_on=True, line_mend={"gone": old[3:], "new": new[3:]})
        for _ in range(44):
            queue.step(T.DT)
        while self.w.canvas._tool_live is not None:   # 線を 1 本引き終えた所（draw_stroke は、道具の線の途中では引けない）
            queue.step(T.DT)
        self.assertTrue(queue.active(), "筆の途中になっていない")
        act()
        T.drain(self.w)
        self.assertEqual([], queue.failures)

    def test_lines_the_user_draws_during_the_mend_keep_their_undo_and_redo(self):
        """筆が直している間に利用者が 2 本描いて 1 本戻す。直しのあとも、やり直すと元に戻すが利用者の線に効き、清書で絵が隠れない"""
        from PySide6.QtCore import QRect
        from PySide6.QtGui import QColor, QPainter
        from atelier.paint.canvas import Layer, blank
        self.start_with(figure_lines(12))
        canvas = self.w.canvas
        mine = Layer("自分の線", blank(*SIZE))
        p = QPainter(mine.image)
        p.fillRect(QRect(10, 300, 40, 40), QColor(0, 0, 255))
        p.end()
        canvas.layers.append(mine)
        canvas.rebuild()
        canvas.select(len(canvas.layers) - 1)

        def red():
            return int((self.pixels("自分の線")[..., 0] > 200).sum())

        def draw():
            for x in (20, 60):
                canvas.draw_stroke([(x, 350), (x + 20, 370)], color="#ff0000", size=8)
            canvas.undo()
        self.mend_while(draw)
        one = red()
        self.assertGreater(one, 0)
        self.assertEqual(1, len(canvas.redo_stack), "直しをまとめると、やり直すが消えた")
        canvas.redo()
        self.assertGreater(red(), one)
        canvas.undo()
        canvas.undo()
        self.assertEqual(0, red())
        self.give([dict(x, tool="pen", color=(20, 20, 20)) for x in figure_lines(30)], layer="清書", tool="pen")
        T.drain(self.w)
        self.assertNotIn("紙", [x.name for x in canvas.layers], "描いている途中に白い紙を足した")
        self.assertFalse(next(x for x in canvas.layers if x.name == "アタリ").visible)
        self.assertEqual((0, 0, 255), canvas.flatten().pixelColor(30, 320).getRgb()[:3], "利用者の絵が隠れた")

    def test_undoing_the_mend_itself_does_not_hide_the_users_picture(self):
        """直しの筆の途中で、直しを引き始めた手まで元に戻す。窓が工程のレイヤーを見失わず、次の直しで白い紙を足さない"""
        from PySide6.QtCore import QRect
        from PySide6.QtGui import QColor, QPainter
        from atelier.paint.canvas import Layer, blank
        self.start_with(figure_lines(12))
        canvas = self.w.canvas
        mine = Layer("自分の絵", blank(*SIZE))
        p = QPainter(mine.image)
        p.fillRect(QRect(10, 300, 40, 40), QColor(0, 0, 255))
        p.end()
        canvas.layers.append(mine)
        canvas.rebuild()
        queue = self.w._pro_tool_queue
        queue.rate = 1
        lines = [figure_lines(k) for k in (12, 30, 50)]
        self.give(lines[0][:3] + lines[1][3:], go_on=True, line_mend={"gone": lines[0][3:], "new": lines[1][3:]})
        for _ in range(3):
            queue.step(T.DT)
        self.assertIn("アタリ（直し）", [x.name for x in canvas.layers], "直しを引き始めていない")
        canvas.undo()
        self.assertNotIn("アタリ（直し）", [x.name for x in canvas.layers])
        self.assertIn("アタリ", self.w._pro_live(), "窓が工程のレイヤーを見失った")
        for _ in range(2000):   # 本物の回と同じ口（画面のタイマー）で進める。描くレイヤーの無くなった工程は、訳を残して終わる
            if queue.current is None:
                break
            queue.player._last = None   # 1 コマぶんの秒だけ進める
            queue.player._tick()
        self.assertIsNone(queue.current, "無くなったレイヤーの工程が終わらない")
        self.give(lines[1][:3] + lines[2][3:], go_on=True, line_mend={"gone": lines[1][3:], "new": lines[2][3:]})
        T.drain(self.w)
        self.assertNotIn("紙", [x.name for x in canvas.layers], "描いている途中に白い紙を足した")
        self.assertEqual((0, 0, 255), canvas.flatten().pixelColor(30, 320).getRgb()[:3], "利用者の絵が隠れた")

    def test_a_deleted_stage_layer_brought_back_by_undo_is_still_the_stage_layer(self):
        """工程のレイヤーを消し、窓が消えたと見たあとに元に戻す。次の直しで、同じ工程のレイヤーを 2 枚にせず、白い紙も足さない"""
        lines = [figure_lines(k) for k in (12, 30)]
        self.start_with(lines[0])
        canvas = self.w.canvas
        canvas.add_layer()
        mine = canvas.layers[canvas.current].uid
        canvas.draw_stroke([(20, 300), (60, 320)], color="#0000ff", size=12)
        for name in ("構図ラフ", "アタリ"):
            at = next((i for i, x in enumerate(canvas.layers) if x.name == name), None)
            if at is None:
                continue
            canvas.select(at)
            canvas.delete_layer()
            self.w._pro_live()
        while not any(x.name == "アタリ" for x in canvas.layers):
            canvas.undo()
        before = [x.name for x in canvas.layers]
        self.give(lines[0][:3] + lines[1][3:], go_on=True, line_mend={"gone": lines[0][3:], "new": lines[1][3:]})
        T.drain(self.w)
        self.assertEqual(before, [x.name for x in canvas.layers])
        self.assertIn(mine, [x.uid for x in canvas.layers])
        self.assertEqual((0, 0, 255), canvas.flatten().pixelColor(40, 310).getRgb()[:3], "利用者の絵が隠れた")

    def test_a_stage_layer_deleted_while_paused_is_mended_after_undo(self):
        """止めている間にアタリを消し、再開してから元に戻す。戻ったアタリを利用者のレイヤーとみて、次の直しを断らない"""
        lines = [figure_lines(k) for k in (12, 30)]
        self.start_with(lines[0])
        canvas, said = self.w.canvas, []
        self.w._brush_failed = said.append
        self.w._pro_keep_paused("鍵")
        canvas.select(next(i for i, x in enumerate(canvas.layers) if x.name == "アタリ"))
        canvas.delete_layer()
        self.w._pro_paused_more("鍵")
        self.w._pro_reset()
        self.w._pro_resume("鍵")
        canvas.undo()
        self.give(lines[0][:3] + lines[1][3:], go_on=True, line_mend={"gone": lines[0][3:], "new": lines[1][3:]})
        T.drain(self.w)
        self.assertEqual([], said)
        self.assertEqual([], self.w._pro_tool_queue.failures)
        self.assertEqual(1, sum(x.name.startswith("アタリ") for x in canvas.layers))

    def test_paint_the_user_added_to_the_atari_layer_stays(self):
        """利用者がアタリのレイヤーに描き足した物は、前の線に重なる所も消えず、隠れない"""
        from PySide6.QtCore import QRect
        from PySide6.QtGui import QColor, QPainter
        self.start_with(figure_lines(12))
        canvas = self.w.canvas
        p = QPainter(next(x for x in canvas.layers if x.name == "アタリ").image)
        p.fillRect(QRect(192, 200, 12, 16), QColor(200, 0, 0))
        p.end()
        canvas.rebuild()
        self.mend_while(lambda: None)
        self.assertEqual(["アタリ"], self.atari_names())
        self.assertTrue((self.pixels("アタリ")[200:216, 192:204, 3] == 255).all(), "描き足した所が欠けた")

    def atari(self):
        return next(x for x in self.w.canvas.layers if x.name == "アタリ")

    def seen_ink(self):
        return self.w._atari_seen([x for x in self.w.canvas.layers if x.name.startswith("アタリ")])

    def test_paint_of_any_color_the_user_added_stays(self):
        """描き足した色が、筆の線と同じ色・近い色・重なりの色でも、直しのあとに 1 画素も見えなくならない"""
        for name, color in {"筆の色": atari_strokes.COLOR, "紺": (0, 0, 128), "水色": (135, 206, 235), "薄い青": (173, 216, 230),
                            "赤": (220, 40, 40)}.items():
            with self.subTest(name):
                self._close()
                self.setUp()
                self.start_with(figure_lines(12))
                canvas = self.w.canvas
                canvas.select(next(i for i, x in enumerate(canvas.layers) if x.name == "アタリ"))
                canvas.color = QColor(*color)
                canvas.set_selection(QRect(192, 200, 12, 16))
                self.assertTrue(canvas.fill_selection())
                canvas.set_selection(None)
                self.mend_while(lambda: None)
                self.assertEqual(0, int((~self.seen_ink()[200:216, 192:204]).sum()), "描き足した所が欠けた")

    def test_the_users_stroke_over_the_old_line_stays(self):
        """筆と同じ色鉛筆・同じ色で前の線をなぞった線も、なぞった所が 1 画素も欠けない。描いている途中の直しでも同じ"""
        for during in (False, True):
            with self.subTest(during=during):
                self._close()
                self.setUp()
                self.start_with(figure_lines(12))
                canvas = self.w.canvas
                canvas.select(next(i for i, x in enumerate(canvas.layers) if x.name == "アタリ"))
                drawn = []

                def trace():
                    was = self.pixels("アタリ")
                    canvas.draw_stroke([(192, 202), (202, 214)], color="#2878d2", size=5, brush="色鉛筆")
                    drawn.append((was != self.pixels("アタリ")).any(axis=2))
                if not during:
                    trace()
                self.mend_while(trace if during else lambda: None)
                self.assertGreater(int(drawn[0].sum()), 30)
                self.assertEqual(0, int((drawn[0] & ~self.seen_ink()).sum()), "なぞった線が欠けた")

    def test_the_memory_of_the_users_paint_follows_undo_and_redo(self):
        """描き足しを元に戻すと前の線は今まで通り隠れ、やり直すと描き足した所は残る。消しゴムで薄くした線は描き足しとみない"""
        old, new = figure_lines(12), figure_lines(30)
        for act, kept in (("戻す", False), ("やり直す", True), ("消しゴム", False)):
            with self.subTest(act):
                self._close()
                self.setUp()
                self.start_with(old)
                canvas = self.w.canvas
                canvas.select(next(i for i, x in enumerate(canvas.layers) if x.name == "アタリ"))
                was = self.pixels("アタリ")
                if act == "消しゴム":
                    canvas.snapshot()
                    p = QPainter(self.atari().image)
                    p.setCompositionMode(QPainter.CompositionMode_DestinationOut)
                    p.setOpacity(0.3)
                    p.fillRect(QRect(190, 196, 20, 24), QColor("black"))
                    p.end()
                else:
                    canvas.draw_stroke([(192, 204), (203, 212)], color="#2878d2", size=9)
                    canvas.undo()
                    self.assertTrue((was == self.pixels("アタリ")).all())
                    if kept:
                        canvas.redo()
                mine = (was != self.pixels("アタリ")).any(axis=2)
                self.mend_while(lambda: None)
                if kept:
                    self.assertGreater(int(mine.sum()), 50)
                    self.assertEqual(0, int((mine & ~self.seen_ink()).sum()), "やり直した線が欠けた")
                else:
                    self.assertEqual(0, self.shows(old[3], beside=old[:3] + new[3:]), "前の線が残った")
                self.assertEqual(["アタリ"], self.atari_names())

    def test_a_full_figure_mended_three_times_leaves_one_layer(self):
        """35 本の人物を 3 回直しても、前の線が 1 画素も残らず、直しのレイヤーも残らない（描き足しが無いとき）"""
        from tests import test_atari_no_shapes as shapes
        from atelier.paint import stroke_render
        from atelier.paint.stroke_marks import dilate
        size = (832, 1216)
        k = min(size[0] / shapes.W, size[1] / shapes.Hh)
        wide = max(atari_strokes.MIN_WIDTH, min(size) * atari_strokes.WIDTH_SHARE)
        got, _ = atari_strokes.strokes(Image.new("RGB", (shapes.W, shapes.Hh), "white"), shapes.figure_frame())
        lines = [dict(x, width=wide, points=[(p[0] * k, p[1] * k, *p[2:]) for p in x["points"]]) for x in got]
        self.begin_run()
        with patch(f"{__name__}.SIZE", size):
            self.w._worker.phase_document_epoch = self.w.canvas.document_epoch
            self.give(lines, go_on=True)
            T.drain(self.w)
            for turn in range(3):
                at = (3 + turn, 9 + turn, 20 + turn, 30 + turn)
                now = [dict(x, points=[(p[0] + 8, p[1] + 8, *p[2:]) for p in x["points"]]) if i in at else x
                       for i, x in enumerate(lines)]
                self.give(now, go_on=True, line_mend={"gone": [lines[i] for i in at], "new": [now[i] for i in at]})
                T.drain(self.w)
                lines = now
            ink = np.asarray(stroke_render.render(lines, size).convert("L")) < 250
        seen = self.seen_ink()
        self.assertEqual(["アタリ"], self.atari_names())
        self.assertEqual(0, int((seen & ~dilate(ink, 2)).sum()), "前の線が残った")
        self.assertEqual(0, int((ink & ~dilate(seen, 2)).sum()), "今の線が欠けた")

    def test_a_mend_layer_the_user_renamed_is_kept(self):
        """筆の途中で利用者が名前を変えた直しのレイヤーは、まとめて消さない"""
        self.start_with(figure_lines(12))
        canvas = self.w.canvas

        def rename():
            next(x for x in canvas.layers if x.name == "アタリ（直し）").name = "私の手"
        self.mend_while(rename)
        self.assertIn("私の手", [x.name for x in canvas.layers])


class MergeTest(unittest.TestCase):
    def area(self):
        a = np.zeros((SIZE[1], SIZE[0]), bool)
        a[180:220, 180:220] = True
        return a

    def test_unchanged_lines_are_the_same_objects(self):
        old = figure_lines(12)
        new = [dict(x, points=[(p[0] + 1, p[1], p[2]) for p in x["points"]]) for x in figure_lines(12)]
        got, gone, fresh = atari_follow.merge(old, new, self.area())
        self.assertEqual(([], []), (gone, fresh), "測り直しの 1 画素の揺れで線を替えた")
        self.assertTrue(all(a is b for a, b in zip(old, got)))

    def test_lines_away_from_the_mend_stay_even_if_measured_differently(self):
        old, new = figure_lines(12), figure_lines(25)
        new[0] = line("頭の丸", (80, 30), (160, 30), (160, 95), (80, 95), (80, 30))
        got, gone, fresh = atari_follow.merge(old, new, self.area())
        self.assertEqual(([old[3]], [new[3]]), (gone, fresh))
        self.assertIs(got[0], old[0])
        self.assertIs(got[3], new[3])

    def test_lines_added_or_gone_in_the_mend_follow(self):
        old = figure_lines(12)
        got, *_ = atari_follow.merge(old, old[:3], self.area())
        self.assertEqual(old[:3], got)
        got, *_ = atari_follow.merge(old[:3], old, self.area())
        self.assertEqual(old, got)

    def test_a_long_two_point_line_is_seen_between_its_ends(self):
        self.assertTrue(atari_follow.touches(line("地面", (0, 200), (255, 200)), self.area()))


if __name__ == "__main__":
    unittest.main()
