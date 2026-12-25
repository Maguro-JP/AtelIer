"""Pro の線画の影の斜線は、線を全部引き終えて形の検品と直しも済んでから、最後にまとめて引く（B-720）。

前は輪郭・髪・服の線を部位ごとに引く途中に斜線が混ざり、全体の形が決まる前に影が入った（下の人物では 113 本のうち
21 本目から 68 本目の間に 15 本。その後にも輪郭の線を 45 本引いた）。引く本数と場所は変えず、引く時期だけを変えた。
確かめること:
- 描く側: 線画の線の絵に斜線は混ざらず、線画の最後の絵が斜線だけを足す。先に引いた線の画素は変えない
- 本物の窓のキャンバスと道具: 線を引く間に斜線は 1 本も無く、斜線は一番最後に、描く側の並びのまま続けて引く。
  線を引き直さず、消しゴムを使わない。斜線からあとに届いた窓（開き直して再開した回）は、線を引いてから斜線を引く
- 線画で終わる頼みでは、線の仕上げの後に引く。影を断った頼みでは引かない。出口で止まって再開しても 1 回だけ引く
"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

from atelier.ai import phases  # noqa: E402
from atelier.files import pause_keep  # noqa: E402
from tests.test_shade_layers import H, SHADOW_WHAT, W, Seen, ShadedPainter, pro_run  # noqa: E402


def tag_of(im):
    return im.info[phases.PHASE_TAG]


def shades(tag) -> list:
    return [s.get("what") == SHADOW_WHAT for s in tag.get("strokes") or ()]


def dark(im):
    return np.asarray(im.convert("L"), np.int16)


def draw(prompt, work, **kw):
    """偽の描き手で Pro を 1 枚描き、(結果, 窓へ渡った線の工程の絵, 知らせ) を返す"""
    shown, said = [], []
    try:
        got = phases.draw(ShadedPainter(), prompt, 7, (W, H), Path(work) / "k", say=said.append, checks=Seen, prefer_quality=True,
                          on_preview=lambda im: shown.append(im.copy()) if phases.PHASE_TAG in im.info else None, **kw)
    except pause_keep.Paused as e:
        got = e
    return got, [im for im in shown if tag_of(im)["layer"] in ("線画", "清書")], said


class ShadeLastTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.got, cls.shown, cls.said = pro_run()
        cls.lines = [im for im in cls.shown if tag_of(im)["layer"] == "線画"]

    def test_line_art_draws_every_line_before_the_shade(self):
        drawn = [x for im in self.lines for x in shades(tag_of(im))]
        first = drawn.index(True)
        self.assertGreater(first, 50)
        self.assertTrue(all(drawn[first:]), f"斜線を引き始めたあとに線を {drawn[first:].count(False)} 本引いた")
        row = next(r for r in self.got["phases"] if r["phase"] == "線画")
        self.assertEqual(row["numbers"]["shadow_strokes"], sum(drawn))
        self.assertEqual(row["numbers"]["strokes"], len(drawn))

    def test_shade_only_adds_to_the_finished_lines(self):
        before, after = self.lines[-2:]
        self.assertEqual(tag_of(after)["added"].tobytes(), before.convert("RGB").tobytes())
        self.assertGreater(int((dark(after) < dark(before) - 8).sum()), 20, "斜線が見えない")
        self.assertEqual(int((dark(after) > dark(before) + 2).sum()), 0, "先に引いた線を薄くした")

    def window(self, images, drain_each):
        """本物の窓に工程の絵を渡し、線画のレイヤーに引いたストロークを順に返す: (絵の番号, 始点, ブラシ)。絵ごとの後のレイヤーも返す"""
        from atelier.ai.engine import Studio
        from atelier.app.main_window import Window
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        from tests.test_draw import FakePainter, FakeWords
        from tests.test_editing import app
        from tests.test_pro_draw_with_tools import drain

        qapp = app()
        w = Window(Studio(FakeWords(), FakePainter(), Path(self.enterContext(TemporaryDirectory()))))
        w.tour_first = lambda *a, **k: False
        w.show()
        qapp.processEvents()
        w.PRO_TOOL_THREADED = False
        w.canvas.new_canvas(W, H)
        c, begin = w.canvas, w.canvas.tool_stroke_begin
        log, states = [], []

        def record(x, y, brush, *a, **kw):
            log.append((c.layers[c.tool_work_layer()].name, x - .5, y - .5, brush))
            return begin(x, y, brush, *a, **kw)

        c.tool_stroke_begin = record
        w.thread = object()
        try:
            for im in images:
                w.show_preview(im)
                qapp.processEvents()
                if drain_each:
                    drain(w)
                    states.append(next(np.asarray(qimage_to_pil_rgba(x.image)).copy() for x in c.layers if x.name == "線画"))
            drain(w)
            states.append(next(np.asarray(qimage_to_pil_rgba(x.image)).copy() for x in c.layers if x.name == "線画"))
        finally:
            w.thread = None
            w.dirty = False
            w.close()
        return [x for x in log if x[0].startswith("線画")], states

    def assert_shade_last(self, log):
        marks = tag_of(self.lines[-1])["strokes"]
        tail = log[-len(marks):]
        for got, m in zip(tail, marks):
            self.assertLess(float(np.hypot(got[1] - m["points"][0][0], got[2] - m["points"][0][1])), 1.0, "描く側の並びと違う")
        self.assertGreater(len(log) - len(marks), 20, "線を引いていない")
        self.assertNotIn("消しゴム", {x[3] for x in log})
        starts = [m["points"][k][:2] for m in marks for k in (0, -1)]
        early = [x for x in log[:-len(marks)] if x[1:3] in [tuple(map(float, s)) for s in starts]]
        self.assertEqual(early, [], "線の途中に斜線を引いた")

    def test_window_draws_the_shade_after_all_lines(self):
        log, states = self.window(self.lines, True)
        self.assert_shade_last(log)
        self.assertEqual(int((states[-1][..., 3].astype(int) < states[0][..., 3].astype(int)).sum()), 0, "先に引いた線を消した")
        n = sum(len(tag_of(im)["strokes"]) for im in self.lines)
        self.assertEqual(len(log), n, "渡したストロークのほかに引き直した")

    def test_queued_pictures_keep_the_order(self):
        """筆が遅れて、線の絵と斜線の絵が順番待ちに溜まっても、順は変わらない"""
        self.assert_shade_last(self.window(self.lines, False)[0])

    def test_window_reopened_before_the_shade_draws_lines_first(self):
        log, states = self.window(self.lines[-1:], True)
        self.assert_shade_last(log)
        want = dark(self.lines[-1]) < 128
        self.assertGreater(float((states[-1][..., 3][want] > 40).mean()), .9)

    def test_shade_already_on_the_layer_is_not_drawn_twice(self):
        from atelier.paint import pro_layers
        from atelier.paint.added_line_job import AddedLineJob
        tag, im = tag_of(self.lines[-1]), self.lines[-1]
        plan = pro_layers.stroke_ops(tag, im.size, im.size, "pen")
        self.assertEqual(len(plan), len(tag["strokes"]))
        layer = np.zeros((H, W, 4), np.uint8)
        layer[..., 3] = 255 - dark(tag["added"])
        ops = AddedLineJob(im, "pen", tag["added"], plan, layer).first_ops()
        self.assertEqual(len(ops), len(plan))
        layer[..., 3] = np.where(dark(im) < 250, 255, 0)
        self.assertEqual(AddedLineJob(im, "pen", tag["added"], plan, layer).first_ops(), [])


class ShadeLastRequestsTest(unittest.TestCase):
    def test_line_only_request_shades_after_the_finish(self):
        with TemporaryDirectory() as d:
            got, shown, _said = draw("1girl, school uniform, lineart", d)
            layer = Image.open(Path(d) / "k" / "layer-05-清書.png").convert("RGB")
        self.assertEqual(got["phases"][-1]["phase"], "線の仕上げ")
        drawn = [(tag_of(im)["phase"], x) for im in shown for x in shades(tag_of(im))]
        first = [x for _p, x in drawn].index(True)
        self.assertTrue(all(x and p == "線の仕上げ" for p, x in drawn[first:]))
        self.assertEqual(shown[-1].convert("RGB").tobytes(), got["image"].convert("RGB").tobytes())
        self.assertEqual(layer.tobytes(), got["image"].convert("RGB").tobytes())
        self.assertGreater(got["phases"][-1]["numbers"]["shadow_strokes"], 0)

    def test_declined_shade_is_not_drawn(self):
        with TemporaryDirectory() as d:
            _got, shown, _said = draw("1girl, school uniform, lineart", d, original_request="女の子の線画、影なし")
        self.assertFalse(any(x for im in shown for x in shades(tag_of(im))))
        self.assertFalse(any(tag_of(im).get("added") is not None for im in shown))

    def test_stop_at_the_exit_and_resume_shades_once(self):
        """斜線の絵を保存できずに止まった回も、斜線を引いたあとの保存で止まった回も、再開すると斜線は 1 回だけ入る"""
        real = Image.Image.save
        for where in ("影の斜線", "layer-04-線画.png"):
            with self.subTest(where), TemporaryDirectory() as d, patch.object(pause_keep, "ROOT", Path(d) / "paused"):
                failed = []

                def save(img, fp, *a, **kw):
                    if where in str(fp) and not failed:
                        failed.append(fp)
                        raise PermissionError("試験のための書けない保存")
                    return real(img, fp, *a, **kw)

                with patch.object(Image.Image, "save", save):
                    got, before, _ = draw("1girl, school uniform", d, pause_key="shade")
                self.assertIsInstance(got, pause_keep.Paused)
                got, after, _ = draw("1girl, school uniform", d, pause_key="shade", resume=True)
                added = [im for im in before + after if tag_of(im).get("added") is not None]
                self.assertEqual(len(added), 1)
                row = next(r for r in got["phases"] if r["phase"] == "線画")
                self.assertEqual(row["numbers"]["shadow_strokes"], len(tag_of(added[0])["strokes"]))
                clean = [im for im in after if tag_of(im)["layer"] == "清書"]
                self.assertTrue(clean)
                self.assertFalse(any(x for im in clean for x in shades(tag_of(im))))


if __name__ == "__main__":
    unittest.main()
