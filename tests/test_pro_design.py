"""Pro モード（精度優先）の設計を、道具の経路（PRO_TOOL_DRAW=True）で 1 項目ずつ確かめる試験。

設計（利用者の決めた形。docs/knowledge/decisions.md の Pro の行）:
- 工程は順に、ラフ画（鉛筆、大きな形から描く）、アタリ（色鉛筆、線のつながりとパース、新しいレイヤー）、
  線画（細いペン、新しいレイヤー、線画の前に白で塗りつぶさない）、清書（Gペン）、塗り、仕上げ
- 工程ごとにレイヤーを 1 枚ずつ作り、下の工程は薄くする
- 線は 1 本ずつ、色は 1 色ずつ置く。なぞって見せる描き方はしない
- 工程の数に上限は無く、検品に通るまで直しの工程を足す
- 画面（進み具合の欄の 1 か所）には 1 行で「工程 i/N 名前　累計 m 工程」を出し、直しで工程が足されたら N をその場で増やす

本物の窓（offscreen の Window）に、描く側（atelier/ai/phases.py）と同じ印（layer_of・tool_of）を付けた工程の絵を渡し、
道具の列（ToolQueue）をコマごとに進めて最後まで描かせる。描く 1 回は setUpClass で 1 度だけ流し（重いので）、
各試験はその記録から設計の 1 項目だけを見る。
"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from tests.test_pro_draw_with_tools import WindowDriver, window_measure  # noqa: E402

W, H = 128, 192
PHASES = ("ラフ画", "アタリ", "線画", "清書", "塗り", "仕上げ")   # 設計の工程の順


def _rough():
    """ラフ画の手本: 大きな形（頭と胴）と、小さな印（目の位置の点）"""
    im = Image.new("RGB", (W, H), "white")
    g = ImageDraw.Draw(im)
    g.line([(50, 50), (56, 50)], fill=(120, 120, 120), width=2)
    g.line([(72, 50), (78, 50)], fill=(120, 120, 120), width=2)
    g.ellipse([20, 15, 108, 100], outline=(120, 120, 120), width=2)
    g.rectangle([35, 100, 93, 180], outline=(120, 120, 120), width=2)
    return im


def _atari():
    """アタリの手本: 形のつながり（首の線）と、パースの線（消失点へ向かう線）"""
    im = Image.new("RGB", (W, H), "white")
    g = ImageDraw.Draw(im)
    g.ellipse([20, 15, 108, 100], outline=(200, 60, 60), width=2)
    g.rectangle([35, 100, 93, 180], outline=(200, 60, 60), width=2)
    g.line([(64, 95), (64, 110)], fill=(200, 60, 60), width=2)       # 頭と胴のつながり
    g.line([(0, H - 1), (W // 2, 8)], fill=(40, 90, 220), width=2)   # パース
    return im


def _ink(width, color):
    im = Image.new("RGB", (W, H), "white")
    g = ImageDraw.Draw(im)
    g.ellipse([20, 15, 108, 100], outline=color, width=width)
    g.rectangle([35, 100, 93, 180], outline=color, width=width)
    return im


def _paint(highlight=False):
    im = Image.new("RGB", (W, H), "white")
    g = ImageDraw.Draw(im)
    g.ellipse([20, 15, 108, 100], fill=(240, 200, 170), outline=(20, 20, 20), width=3)
    g.rectangle([35, 100, 93, 180], fill=(80, 90, 200), outline=(20, 20, 20), width=3)
    if highlight:
        g.ellipse([40, 30, 60, 45], fill=(255, 235, 215))
    return im


SAMPLES = {"ラフ画": _rough(), "アタリ": _atari(), "線画": _ink(1, (30, 30, 30)), "清書": _ink(3, (0, 0, 0)),
           "塗り": _paint(), "仕上げ": _paint(highlight=True)}


def _brush(name: str) -> str:
    return name.replace(" ", "")


class _Run:
    """窓で Pro の 1 回を流した記録"""


def _draw_once(phases_seq, extra_need=0):
    """phases_seq の工程の絵を、描く側と同じ印で窓に渡し、道具で最後まで描かせた記録を返す"""
    from unittest import mock
    from atelier.ai import phases
    from atelier.ai.engine import Studio
    from atelier.app.main_window import Window
    from atelier.app.window.image_convert import qimage_to_pil_rgba
    from atelier.paint import brush_reveal
    from tests.test_draw import FakePainter, FakeWords
    from tests.test_editing import app

    qapp = app()
    tmp = TemporaryDirectory()
    d = Path(tmp.name)
    w = Window(Studio(FakeWords(), FakePainter(), d))
    w.tour_first = lambda *a, **k: False
    w.PRO_TOOL_THREADED = False   # 試験がコマを進める
    w.resize(1100, 760)
    w.show()
    qapp.processEvents()

    class Job:
        phased = True
    w.mode.setCurrentIndex(0)
    w._pro_reset()
    w.job = w._worker = Job()
    w.thread = object()
    w.job_kind = "draw"

    run = _Run()
    run.strokes = []      # (工程, 筆の名前, 点の広がり) を引いた順に
    run.after = {}        # 工程（の番号）を描き終えたときのレイヤー: [(名前, 不透明度, 見えるか, RGBA)]
    run.traced = 0        # なぞって見せる部品（brush_reveal.Player.show）が呼ばれた回数
    drv = WindowDriver(w, qapp)
    c = w.canvas
    begin, to = c.tool_stroke_begin, c.tool_stroke_to
    pts = []

    def spy_begin(x, y, brush, color, size, pressure=1.0):
        queue = w._pro_tool_queue
        pts[:] = [[(x, y)]]
        run.strokes.append([queue.current, _brush(brush), pts[0], None])
        begin(x, y, brush, color, size, pressure)

    def spy_to(x, y, pressure=1.0):
        pts[0].append((x, y))
        to(x, y, pressure)
    c.tool_stroke_begin, c.tool_stroke_to = spy_begin, spy_to

    def on_frame(_i, _f):
        queue = w._pro_tool_queue
        k = len(queue.log)
        if k and k not in run.after:
            run.after[k] = [(l.name, round(l.opacity, 2), l.visible, np.asarray(qimage_to_pil_rgba(l.image)).copy())
                            for l in c.layers]

    need = len(phases_seq) + extra_need
    real_show = brush_reveal.Player.show

    def show(self, *a, **k):
        run.traced += 1
        return real_show(self, *a, **k)
    with mock.patch.object(brush_reveal.Player, "show", show):
        for k, (name, img) in enumerate(phases_seq, 1):
            img = img.copy()
            img.info[phases.PHASE_TAG] = {"phase": name, "no": k, "need": need, "total": k,
                                          "layer": phases.layer_of(name), "tool": phases.tool_of(name)}
            w.show_preview(img)
        w.thread = None   # 模型は描き終えた。道具は順番待ちの工程を描き続ける
        w._pro_tool_queue.rate = 50.0
        run.n = window_measure(drv, on_frame=on_frame)
    for s in run.strokes:
        p = np.asarray(s[2], np.float64)
        s[2] = float(np.ptp(p[:, 0]) + np.ptp(p[:, 1])) if len(p) else 0.0   # 点の広がり（横と縦の幅の和）
        s[3] = tuple(p.mean(axis=0)) if len(p) else (0.0, 0.0)               # 点の中ほど
    run.log = list(w._pro_tool_queue.log)
    run.layers = [(l.name, round(l.opacity, 2), l.visible) for l in c.layers]
    run.overlay = hasattr(c, "overlay")
    w._pro_tool_queue.finish()
    w.dirty = False
    w.close()
    tmp.cleanup()
    return run


class ProDesignTest(unittest.TestCase):
    """設計の 1 項目を 1 つの試験で見る。描く 1 回（ラフ画〜仕上げ）は setUpClass で 1 度だけ流す"""

    @classmethod
    def setUpClass(cls):
        cls.rec = _draw_once([(p, SAMPLES[p]) for p in PHASES])

    def strokes_of(self, k):
        """k 番目（1 から）に描いた工程のストローク（消しゴムを除く）"""
        name = self.rec.log[k - 1]["name"]
        seen = [s for s in self.rec.strokes if s[0] == name and s[1] != "消しゴム"]
        return seen

    def layer_after(self, k, name):
        return next((x for x in self.rec.after[k] if x[0] == name), None)

    def test_phases_are_drawn_in_the_designed_order(self):
        """工程は ラフ画 → アタリ → 線画 → 清書 → 塗り → 仕上げ の順に、全部描く（仕上げは影・明暗・ハイライトより上の「仕上げ」のレイヤーに描く）"""
        from atelier.ai import phases
        got = [r["name"] for r in self.rec.log]
        self.assertEqual(got, [phases.layer_of(p) for p in PHASES], got)
        self.assertEqual(got, ["ラフ画", "アタリ", "線画", "清書", "塗り", "仕上げ"])
        for r in self.rec.log:
            self.assertIsNone(r["error"], r)
            self.assertGreater(r["strokes"], 0, r)

    def test_rough_is_drawn_with_a_pencil(self):
        """ラフ画は鉛筆で描く"""
        self.assertEqual({s[1] for s in self.strokes_of(1)}, {"鉛筆"})

    def test_rough_starts_from_the_big_shapes(self):
        """ラフ画は大きな形から描く（最初の線は頭と胴の大きな形。目の位置の小さな印は、大きな形を引いてから）"""
        got = self.strokes_of(1)
        sizes = [s[2] for s in got]
        self.assertGreater(sizes[0], 100.0, sizes)
        eyes = [i for i, s in enumerate(got) if any(abs(s[3][0] - x) < 6 and abs(s[3][1] - 50) < 6 for x in (53, 75))]
        big = [i for i, v in enumerate(sizes) if v > 100.0]
        self.assertTrue(eyes, [(round(s[2]), s[3]) for s in got[:20]])
        self.assertGreaterEqual(len(big), 2, sizes)
        self.assertLess(big[1], eyes[0], sizes)   # 大きな形の線を引いてから小さな印

    def test_atari_is_colored_pencil_on_a_new_layer_with_connection_and_perspective(self):
        """アタリは色鉛筆で、ラフ画とは別の新しいレイヤーに、形のつながり（首）とパースの線を描く"""
        self.assertEqual({s[1] for s in self.strokes_of(2)}, {"色鉛筆"})
        rough, atari = self.layer_after(2, "ラフ画"), self.layer_after(2, "アタリ")
        self.assertIsNotNone(atari)
        self.assertFalse(np.array_equal(rough[3], atari[3]))
        a = atari[3][..., 3] > 0
        self.assertTrue(a[97:108, 62:67].any(), "頭と胴のつながりの線が無い")
        # パースの線（左下から上の中ほどへ）の途中の点の近くに線がある
        for t in (0.3, 0.5, 0.7):
            x, y = int((W // 2) * t), int((H - 1) + (8 - (H - 1)) * t)
            self.assertTrue(a[max(0, y - 3):y + 4, max(0, x - 3):x + 4].any(), (x, y))

    def test_line_art_is_a_fine_pen_on_a_new_layer(self):
        """線画は細いペンで、アタリとは別の新しいレイヤーに描く"""
        self.assertEqual({s[1] for s in self.strokes_of(3)}, {"細いペン"})
        names = [x[0] for x in self.rec.after[3]]
        self.assertEqual([n for n in names if n in ("ラフ画", "アタリ", "線画")], ["ラフ画", "アタリ", "線画"])

    def test_nothing_is_filled_white_before_the_line_art(self):
        """線画の前に白で塗りつぶさない（紙のほかのレイヤーは、線の所だけが不透明。白い面を置かない）"""
        for k in (1, 2, 3):
            for name, _op, _v, rgba in self.rec.after[k]:
                if name not in ("ラフ画", "アタリ", "線画"):
                    continue   # 描き始める前からあったレイヤー（背景の紙）は見ない
                opaque = rgba[..., 3] > 200
                white = opaque & (rgba[..., :3].min(axis=2) > 235)
                self.assertLess(int(white.sum()), 20, f"工程 {k} のあと「{name}」に白い面が置かれた")
                self.assertLess(float(opaque.mean()), 0.25, f"工程 {k} のあと「{name}」が塗りつぶされた")

    def test_clean_line_is_drawn_with_a_g_pen(self):
        """清書は Gペンで描く"""
        self.assertEqual({s[1] for s in self.strokes_of(4)}, {"Gペン"})

    def test_paint_and_finish_put_color_with_a_brush(self):
        """塗りと仕上げは、線の道具ではなく、色を置く筆で描く"""
        for k in (5, 6):
            got = {s[1] for s in self.strokes_of(k)}
            self.assertTrue(got, k)
            self.assertFalse(got & {"鉛筆", "色鉛筆", "細いペン", "Gペン"}, (k, got))

    def test_each_phase_has_its_own_layer(self):
        """工程ごとにレイヤーを 1 枚ずつ作る（同じ名前のレイヤーを 2 枚作らない）"""
        names = [x[0] for x in self.rec.layers]
        for kind in ("ラフ画", "アタリ", "線画", "清書", "塗り"):
            self.assertEqual(names.count(kind), 1, names)

    def test_lower_phases_are_made_fainter(self):
        """新しい工程のレイヤーを置くと、下の工程のレイヤーを薄くする"""
        from atelier.paint import pro_layers as pro
        self.assertTrue({2, 3} <= set(self.rec.after), {k: [x[0] for x in v] for k, v in self.rec.after.items()})
        self.assertEqual(self.layer_after(2, "ラフ画")[1], pro.FADE["アタリ"]["ラフ画"])
        self.assertEqual(self.layer_after(3, "アタリ")[1], pro.FADE["線画"]["アタリ"])
        self.assertEqual(self.layer_after(3, "ラフ画")[1], pro.FADE["線画"]["ラフ画"])
        self.assertEqual(self.layer_after(3, "線画")[1], 1.0)
        for k, (kind, under) in ((2, ("アタリ", "ラフ画")), (3, ("線画", "アタリ"))):
            self.assertLess(self.layer_after(k, under)[1], self.layer_after(k, kind)[1])   # 下の工程は今の工程より薄い

    def test_one_line_at_a_time(self):
        """線は 1 本ずつ置く（1 コマで進むストロークは 1 本だけ。道具の先の外で絵が変わらない）"""
        self.assertEqual(self.rec.n["N4"], 1, self.rec.n)
        self.assertEqual(self.rec.n["N1"], 0, self.rec.n)

    def test_one_color_at_a_time(self):
        """色は 1 色ずつ置く（1 本のストロークが置く色は 1 つ）"""
        self.assertEqual(self.rec.n["N5"], 1, self.rec.n)
        self.assertEqual(self.rec.n["N2"], 0, self.rec.n)

    def test_nothing_is_traced(self):
        """なぞって見せる描き方はしない（出来た絵を筆の形でのぞかせる部品も、重ね絵も使わない。道具が紙に付いていないコマで絵が変わらない）"""
        self.assertEqual(self.rec.traced, 0)
        self.assertFalse(self.rec.overlay)
        self.assertEqual(self.rec.n["overlays"], 0, self.rec.n)
        self.assertEqual(self.rec.n["N3"], 0, self.rec.n)


class ProFixPhasesTest(unittest.TestCase):
    def test_fix_phases_are_added_without_a_limit(self):
        """工程の数に上限は無い。検品に通るまで足した直しの工程（要る工程の数を超えて届く物も）を、捨てずに全部描く"""
        seq = [(p, SAMPLES[p]) for p in PHASES]
        fixes = []
        for i in range(6):   # 仕上げの直しを 6 回足す（要る工程の数は 6 → 12）
            im = _paint(highlight=True)
            ImageDraw.Draw(im).ellipse([44 + i * 3, 120, 52 + i * 3, 128], fill=(240 - i * 20, 80, 80))
            fixes.append(("仕上げ", im))
        run = _draw_once(seq + fixes)
        names = [r["name"] for r in run.log]
        self.assertEqual(len(names), len(seq) + len(fixes), names)
        self.assertEqual(names[:5], ["ラフ画", "アタリ", "線画", "清書", "塗り"])
        self.assertTrue(all(r["error"] is None for r in run.log), run.log)


class ProProgressDisplayTest(unittest.TestCase):
    def test_one_line_shows_phase_need_and_total_while_fixes_add_steps(self):
        """進み具合の欄の 1 か所に、1 行で「工程 i/N 名前　累計 m 工程」を出す（利用者の指示）。
        直しが 2 回入る偽の模型（手の検品が 1 回だけ崩れを返し、アタリで直しと確かめ直しが 2 組足される）で描く側から流し、
        N が直しの足された場で増えること、i が今の工程の番号、m が直しを含めて描いた工程の数であること、
        数が詳細の文や会話の知らせ（「直し n 回」「要る工程 a→b」）に重ねて出ないことを見る"""
        import re
        from unittest import mock
        from atelier.ai import phase_tools as pt
        from atelier.ai import phases
        from atelier.ai.engine import Studio
        from atelier.app.main_window import Window
        from tests.test_draw import FakePainter, FakeWords
        from tests.test_editing import app
        from tests.test_phases import Painter, hand_only_checks
        app()
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        keep = Path(tmp.name) / "k"
        said = []
        with mock.patch.object(phases, "THUMB_SHAPE", False), \
                mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(Painter(), "1girl, red scarf", 5, (64, 96), keep, say=said.append, checks=hand_only_checks(1))
        self.assertTrue(got["complete"])
        self.assertEqual(got["fixes"], 2, "直しが 2 回入る場面になっていない")
        # 数は COUNT_NOTE の知らせにだけ載る。ほかの知らせの文に「累計」「直し n 回」「要る工程」を書かない
        sentences = [m for m in said if not m.startswith(phases.COUNT_NOTE)]
        self.assertEqual([m for m in sentences if re.search(r"累計|直し \d+ 回|要る工程|今の工程 \d", m)], [])

        w = Window(Studio(FakeWords(), FakePainter(), Path(tmp.name)))
        self.addCleanup(lambda: (setattr(w, "dirty", False), w.close()))
        panel = w.activity
        panel.begin("1girl, red scarf", "Pro")
        line = re.compile(r"工程 (\d+)/(\d+) ([^\n　]+)　累計 (\d+) 工程")
        seen, head_no, want = [], None, None
        for msg in said:
            panel.status(msg)
            h = re.match(r"工程 (\d+)/(\d+)「", msg)
            if h and int(h.group(1)) > 0:
                head_no = int(h.group(1))
                if want:   # 工程の知らせで i と N が替わる。m は次の数の知らせまで前のまま
                    want = (head_no, int(h.group(2)), want[2])
            c = re.match(re.escape(phases.COUNT_NOTE) + r"(\d+)/(\d+)、累計 (\d+)", msg)
            if c:
                want = tuple(int(x) for x in c.groups())
                self.assertEqual(want[0], head_no, msg)   # i は直前の工程の知らせの番号
            if panel.phase is None or want is None:
                continue
            text = panel.state.text()
            g = line.fullmatch(text)
            self.assertIsNotNone(g, text)   # 1 行（改行も括弧の書き足しも無い）で、決めた形
            self.assertEqual(tuple(int(g.group(k)) for k in (1, 2, 4)), want, (msg, text))
            # 同じ数を欄のほかの所（詳細・担当編集者・時間・裏の処理）に出さない
            for other in (panel.detail.text(), panel.editor.text(), panel.time.text(), panel.alive.text()):
                self.assertNotRegex(other, r"累計|工程 \d+/\d+", (msg, other))
            seen.append(want)
        self.assertTrue(seen)
        ns = [n for _i, n, _m in seen]
        ms = [m for _i, _n, m in seen]
        self.assertEqual(ns, sorted(ns), "N が減った")   # この場面では工程は飛ばされず、N は増えるだけ
        self.assertGreaterEqual(len(set(ns)), 3, f"直しの 2 回で N が 2 回増えていない: {sorted(set(ns))}")
        self.assertEqual(ns[-1], got["need"])
        self.assertEqual(ms, sorted(ms), "累計が減った")
        self.assertEqual(ms[-1], got["total"])
        drawn = [f for f in keep.iterdir() if re.match(r"\d{3}-\d{2}-.*\.png$", f.name)]
        self.assertEqual(ms[-1], len(drawn))   # m は直しを含めて描いた（保存した）工程の絵の数
        self.assertEqual(seen[-1][0], ns[-1])   # 最後の工程まで行の番号が進む


if __name__ == "__main__":
    unittest.main()
