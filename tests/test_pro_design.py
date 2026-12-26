"""Pro モード（精度優先）の設計を、道具の経路（PRO_TOOL_DRAW=True）で 1 項目ずつ確かめる試験。

設計（利用者の決めた形。docs/knowledge/decisions.md の Pro の行）:
- 工程は順に、構図ラフ（鉛筆、大きな形から描く）、アタリ（色鉛筆、線のつながりとパース、新しいレイヤー）、
  線画（ペン、新しいレイヤー、線画の前に白で塗りつぶさない）、清書（Gペンのペン入れ）、塗り、仕上げ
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
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from tests.test_pro_draw_with_tools import WindowDriver, window_measure  # noqa: E402

W, H = 128, 192
PHASES = ("構図ラフ", "アタリ", "線画", "清書", "塗り", "仕上げ")   # 設計の工程の順


def _rough():
    """構図ラフの手本: 大きな形（頭と胴）と、小さな印（目の位置の点）"""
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


SAMPLES = {"構図ラフ": _rough(), "アタリ": _atari(), "線画": _ink(1, (30, 30, 30)), "清書": _ink(3, (0, 0, 0)),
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

    def spy_begin(x, y, brush, color, size, pressure=1.0, **more):
        queue = w._pro_tool_queue
        pts[:] = [[(x, y)]]
        run.strokes.append([queue.current, _brush(brush), pts[0], None])
        begin(x, y, brush, color, size, pressure, **more)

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
    """設計の 1 項目を 1 つの試験で見る。描く 1 回（構図ラフ〜仕上げ）は setUpClass で 1 度だけ流す"""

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
        """工程は 構図ラフ → アタリ → 線画 → 清書 → 塗り → 仕上げ の順に、全部描く（仕上げも塗りとは別の自分のレイヤーに描く）"""
        from atelier.ai import phases
        got = [r["name"] for r in self.rec.log]
        self.assertEqual(got, [phases.layer_of(p) for p in PHASES], got)
        self.assertEqual(got, ["構図ラフ", "アタリ", "線画", "清書", "塗り", "仕上げ"])
        for r in self.rec.log:
            self.assertIsNone(r["error"], r)
            self.assertGreater(r["strokes"], 0, r)

    def test_rough_is_drawn_with_a_pencil(self):
        """構図ラフは鉛筆で描く"""
        self.assertEqual({s[1] for s in self.strokes_of(1)}, {"鉛筆"})

    def test_rough_starts_from_the_big_shapes(self):
        """構図ラフは大きな形から描く（最初の線は頭と胴の大きな形。目の位置の小さな印は、大きな形を引いてから）"""
        got = self.strokes_of(1)
        sizes = [s[2] for s in got]
        self.assertGreater(sizes[0], 100.0, sizes)
        eyes = [i for i, s in enumerate(got) if any(abs(s[3][0] - x) < 6 and abs(s[3][1] - 50) < 6 for x in (53, 75))]
        big = [i for i, v in enumerate(sizes) if v > 100.0]
        self.assertTrue(eyes, [(round(s[2]), s[3]) for s in got[:20]])
        self.assertGreaterEqual(len(big), 2, sizes)
        self.assertLess(big[1], eyes[0], sizes)   # 大きな形の線を引いてから小さな印

    def test_atari_is_colored_pencil_on_a_new_layer_with_connection_and_perspective(self):
        """アタリは色鉛筆で、構図ラフとは別の新しいレイヤーに、形のつながり（首）とパースの線を描く"""
        self.assertEqual({s[1] for s in self.strokes_of(2)}, {"色鉛筆"})
        rough, atari = self.layer_after(2, "構図ラフ"), self.layer_after(2, "アタリ")
        self.assertIsNotNone(atari)
        self.assertFalse(np.array_equal(rough[3], atari[3]))
        a = atari[3][..., 3] > 0
        self.assertTrue(a[97:108, 62:67].any(), "頭と胴のつながりの線が無い")
        # パースの線（左下から上の中ほどへ）の途中の点の近くに線がある
        for t in (0.3, 0.5, 0.7):
            x, y = int((W // 2) * t), int((H - 1) + (8 - (H - 1)) * t)
            self.assertTrue(a[max(0, y - 3):y + 4, max(0, x - 3):x + 4].any(), (x, y))

    def test_line_art_is_drawn_with_a_pen_on_a_new_layer(self):
        """線画はペンで描き、アタリとは別の新しいレイヤーに描く"""
        self.assertEqual({s[1] for s in self.strokes_of(3)}, {"細いペン"})
        names = [x[0] for x in self.rec.after[3]]
        self.assertEqual([n for n in names if n in ("構図ラフ", "アタリ", "線画")], ["構図ラフ", "アタリ", "線画"])

    def test_nothing_is_filled_white_before_the_line_art(self):
        """線画の前に白で塗りつぶさない（紙のほかのレイヤーは、線の所だけが不透明。白い面を置かない）"""
        for k in (1, 2, 3):
            for name, _op, _v, rgba in self.rec.after[k]:
                if name not in ("構図ラフ", "アタリ", "線画"):
                    continue   # 描き始める前からあったレイヤー（背景の紙）は見ない
                opaque = rgba[..., 3] > 200
                white = opaque & (rgba[..., :3].min(axis=2) > 235)
                self.assertLess(int(white.sum()), 20, f"工程 {k} のあと「{name}」に白い面が置かれた")
                self.assertLess(float(opaque.mean()), 0.25, f"工程 {k} のあと「{name}」が塗りつぶされた")

    def test_clean_line_is_drawn_with_a_g_pen(self):
        """清書は Gペンで描く"""
        self.assertEqual({s[1] for s in self.strokes_of(4)}, {"Gペン"})

    def test_paint_and_finish_put_color_with_a_brush(self):
        """塗りと仕上げは、線の道具ではなく、色の筆（atelier/paint/replay_job.py）で、1 色ずつ・面ごとに塗る"""
        for k in (5, 6):
            got = {s[1] for s in self.strokes_of(k)}
            self.assertFalse(got, (k, got))   # Canvas の線の道具も柔らかい筆も使わない
            r = self.rec.log[k - 1]
            self.assertGreater(r["strokes"], 0, r)

    def test_each_phase_has_its_own_layer(self):
        """工程ごとにレイヤーを 1 枚ずつ作る（同じ名前のレイヤーを 2 枚作らない）"""
        names = [x[0] for x in self.rec.layers]
        for kind in ("構図ラフ", "アタリ", "線画", "清書", "塗り"):
            self.assertEqual(names.count(kind), 1, names)

    def test_lower_phases_are_made_fainter(self):
        """新しい工程のレイヤーを置くと、下の工程のレイヤーを薄くする"""
        from atelier.paint import pro_layers as pro
        self.assertTrue({2, 3} <= set(self.rec.after), {k: [x[0] for x in v] for k, v in self.rec.after.items()})
        self.assertEqual(self.layer_after(2, "構図ラフ")[1], pro.FADE["アタリ"]["構図ラフ"])
        self.assertEqual(self.layer_after(3, "アタリ")[1], pro.FADE["線画"]["アタリ"])
        self.assertEqual(self.layer_after(3, "構図ラフ")[1], pro.FADE["線画"]["構図ラフ"])
        self.assertEqual(self.layer_after(3, "線画")[1], 1.0)
        for k, (kind, under) in ((2, ("アタリ", "構図ラフ")), (3, ("線画", "アタリ"))):
            self.assertLess(self.layer_after(k, under)[1], self.layer_after(k, kind)[1])   # 下の工程は今の工程より薄い

    def test_one_line_at_a_time(self):
        """線は 1 本ずつ置く（1 コマで進むストロークは 1 本だけ。道具の先の外で絵が変わらない）"""
        self.assertEqual(self.rec.n["N4"], 1, self.rec.n)
        self.assertEqual(self.rec.n["N1"], 0, self.rec.n)
        self.assertGreater(self.rec.n["under_px"], 0, self.rec.n)   # 下の工程の線は、ペンが通った所から薄くなる
        self.assertEqual(self.rec.n["under_far"], 0, self.rec.n)    # ペンが通っていない所の下の線は、薄くしない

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
        self.assertEqual(names[:5], ["構図ラフ", "アタリ", "線画", "清書", "塗り"])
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


class ProDesignTableTest(unittest.TestCase):
    """設計の表（atelier/ai/pro_design.py）があり、工程と順番を決める所がこの表を読む"""

    def test_table_is_a_frozen_tuple_in_the_designed_order(self):
        """表は凍結した dataclass のタプルで、順番・画材・レイヤーは利用者の設計のとおり"""
        from dataclasses import FrozenInstanceError, is_dataclass
        from atelier.ai import pro_design as d
        self.assertIsInstance(d.PHASES, tuple)
        self.assertTrue(all(is_dataclass(p) for p in d.PHASES))
        with self.assertRaises(FrozenInstanceError):
            d.PHASES[0].medium = "brush"
        self.assertEqual(d.NAMES, ("構図ラフ", "アタリ", "描き込みラフ", "線画", "清書", "下塗り", "細部", "影", "明暗", "ハイライト", "仕上げ"))   # #453
        self.assertEqual([p.order for p in d.PHASES], list(range(1, 12)))
        self.assertEqual([p.medium for p in d.PHASES[:5]], ["pencil", "color_pencil", "pencil", "pen", "gpen"])
        self.assertEqual({p.medium for p in d.PHASES[5:]}, {"brush"})
        # 影は影のレイヤーにだけ描く。線画にも清書にも影を一緒に描かない
        self.assertFalse(d.phase("線画").holds)
        self.assertFalse(d.phase("清書").holds)

    def test_each_phase_has_its_own_layer_and_lower_phases_as_underlay(self):
        """工程ごとに別のレイヤー。下敷きは前の工程だけ。清書から後に残さないのは構図ラフ・アタリ・描き込みラフだけ"""
        from atelier.ai import pro_design as d
        layers = [p.layer for p in d.PHASES]
        self.assertEqual(len(set(layers)), len(layers), layers)
        for p in d.PHASES:
            for under in p.underlay:
                self.assertLess(d.phase(under).order, p.order, (p.name, under))
            if p.order >= d.phase(d.CLEAN).order:
                self.assertFalse(set(p.underlay) & set(d.SKETCHES), p)
        self.assertEqual(d.SKETCHES, ("構図ラフ", "アタリ", "描き込みラフ"))

    def test_order_check_allows_fix_phases_without_a_limit(self):
        """工程の数に上限は無い。直しで同じ工程が何度続いても順番の違反にしない。戻る並びは違反にする"""
        from atelier.ai import pro_design as d
        self.assertEqual(d.order_problems(["構図ラフ", "アタリ"] + ["線画"] * 30 + ["清書", "塗り"] + ["仕上げ"] * 50), [])
        self.assertTrue(d.order_problems(["線画", "構図ラフ"]))
        self.assertTrue(d.order_problems(["構図ラフ", "知らない工程"]))

    def test_phases_and_layers_read_the_table(self):
        """描く側（phases.py）とレイヤーの計算（pro_layers.py）は、線の工程のレイヤーと画材を表から読む（書き写さない）"""
        from atelier.ai import phases, pro_design as d
        from atelier.paint import pro_layers
        self.assertIs(phases._design, d)
        for p in d.LINES:
            self.assertEqual(phases.layer_of(p.name), p.layer)
            self.assertEqual(phases.tool_of(p.name), p.medium)
            self.assertEqual(pro_layers.TOOL_OF[p.layer], p.medium)
        self.assertEqual(pro_layers.TOOL_OF["塗り"], d.medium_of("塗り"))
        self.assertEqual(tuple(phases.SKETCH_PHASES), d.SKETCHES)

    def test_drawing_phases_follow_the_designed_order(self):
        """描く側の工程の並び（phases.NAMES）は、設計の順番に反しない"""
        from atelier.ai import phases, pro_design as d
        self.assertEqual(d.order_problems(phases.NAMES), [], phases.NAMES)

    def test_every_phase_lands_on_its_own_layer(self):
        """描く側が工程の絵を置くレイヤーは、設計の表の工程ごとのレイヤー（色の工程も 1 つの「塗り」にまとめない）"""
        from atelier.ai import phases, pro_design as d
        got = {name: phases.layer_of(name) for name in phases.NAMES if d.phase(name) is not None}
        want = {name: d.layer_of(name) for name in got}
        self.assertEqual(got, want)


def _blank_canvas(w=32, h=32):
    from atelier.paint.canvas import Canvas
    from tests.test_editing import app
    app()
    c = Canvas()
    c.new_canvas(w, h)
    return c


class ProGuardTest(unittest.TestCase):
    """実行時の見張り（atelier/paint/pro_guard.py）: Pro が描いている間に設計に反する操作を例外にする"""

    def setUp(self):
        from atelier.paint import pro_guard
        self.g = pro_guard
        self.c = _blank_canvas()
        self.addCleanup(self.c.close)

    def test_visibility_toggle_raises_while_drawing_only(self):
        layer = self.c.layers[-1]
        with self.g.drawing(self.c):
            with self.assertRaises(self.g.ProDesignViolation):
                layer.visible = False
            layer.visible = True   # 値の変わらない代入は切り替えではない
        layer.visible = False      # 描いていない間（利用者の操作）は止めない
        layer.visible = True

    def test_replacing_layer_pixels_raises_but_resizing_blank_paper_passes(self):
        from PySide6.QtGui import QColor
        from atelier.paint.canvas import blank
        layer = self.c.layers[-1]
        with self.g.drawing(self.c):
            layer.image = blank(64, 64, layer.image.pixelColor(0, 0))   # 同じ一色の紙の大きさを合わせるだけ
            with self.assertRaises(self.g.ProDesignViolation):
                layer.image = blank(64, 64, QColor("red"))

    def test_paste_and_selection_change_raise(self):
        from atelier.paint.canvas import blank
        with self.g.drawing(self.c):
            with self.assertRaises(self.g.ProDesignViolation):
                self.c.paste_image(blank(8, 8))
            with self.assertRaises(self.g.ProDesignViolation):
                self.c.paste_layer()
            other = 0 if self.c.current else 1
            with self.assertRaises(self.g.ProDesignViolation):
                self.c.select(other)

    def test_paint_into_raises(self):
        from PIL import Image
        from atelier.paint.brush_reveal import Player
        player = Player(self.c)
        im = Image.new("RGB", self.c.size_px(), "white")
        with self.g.drawing(self.c):
            with self.assertRaises(self.g.ProDesignViolation):
                player.show(im, im, paint_into=lambda frame: None)

    def test_exit_checks_selection_and_user_pixels(self):
        """抜けるときに、利用者の選んだレイヤーがずれていないか、始めからあった絵が変わっていないかを見る"""
        from PySide6.QtGui import QColor, QPainter
        from atelier.paint.canvas import Layer, blank
        self.c.current = len(self.c.layers) - 1
        with self.assertRaises(self.g.ProDesignViolation):
            with self.g.drawing(self.c):
                self.c.layers.insert(0, Layer("構図ラフ", blank(*self.c.size_px())))   # 下に足して番号がずれ、選択が別のレイヤーを指す
        self.c.current = len(self.c.layers) - 1
        with self.assertRaises(self.g.ProDesignViolation):
            with self.g.drawing(self.c):
                p = QPainter(self.c.layers[-1].image)
                p.fillRect(0, 0, 4, 4, QColor("red"))   # 今ある絵に描く
                p.end()

    def test_pro_entry_points_are_guarded(self):
        """道具の順番待ち（用意と筆の進み）と、窓が工程の絵を受け取る口は、Pro が描いている間として見張る"""
        from atelier.paint.tool_queue import ToolQueue
        seen = []
        queue = ToolQueue(self.c, threaded=False)
        queue.add("構図ラフ", lambda: seen.append(self.g.active(self.c)))
        self.assertEqual(seen, [True])
        self.assertFalse(self.g.active(self.c))
        src = Path(__file__).resolve().parents[1] / "atelier" / "app" / "window" / "results_and_progress.py"
        self.assertIn("pro_guard.drawing(self.canvas if self._pro_tool_way() else None)", src.read_text(encoding="utf-8"))


class ProRunFollowsDesignTest(unittest.TestCase):
    """偽の模型で Pro を 1 回（phases.draw から窓まで）流し、設計が全部守られているかを見る。違反は見張りの記録から読む。
    見張りが例外にすることは ProGuardTest が見る。この 1 回は、直す人が違反を一度に全部見られるよう、記録だけにして最後まで流す"""
    maxDiff = None   # 違反した関数の一覧を、落ちたときに全部出す

    @classmethod
    def setUpClass(cls):
        from PySide6.QtGui import QColor, QPainter
        from atelier.ai import phases
        from atelier.ai.engine import Studio
        from atelier.app.main_window import Window
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        from atelier.paint import pro_guard
        from tests.test_design_lock import _RecChecks, _RecPainter, PROMPT, SIZE
        from tests.test_draw import FakePainter, FakeWords
        from tests.test_editing import app

        qapp = app()
        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        d = Path(tmp.name)
        w = Window(Studio(FakeWords(), FakePainter(), d))
        w.tour_first = lambda *a, **k: False
        w.PRO_TOOL_THREADED = False
        w.resize(1100, 760)
        w.show()
        qapp.processEvents()
        c = w.canvas
        c.new_canvas(*SIZE)
        mine = c.layers[-1]
        p = QPainter(mine.image)
        p.fillRect(4, 4, 10, 10, QColor(200, 30, 30))   # 利用者の今ある絵
        p.end()
        c.current = len(c.layers) - 1
        cls.user_layers = list(c.layers)
        cls.user_pixels = [np.asarray(qimage_to_pil_rgba(x.image)).copy() for x in c.layers]
        cls.selected = mine

        class Job:
            phased = True
        w.mode.setCurrentIndex(0)
        w._pro_reset()
        w.job = w._worker = Job()
        w.thread = object()
        w.job_kind = "draw"
        pro_guard.VIOLATIONS.clear()
        record_only = mock.patch.object(pro_guard, "RAISE", False)
        record_only.start()
        cls.addClassCleanup(record_only.stop)
        cls.sent = []

        def on_preview(img):
            tag = getattr(img, "info", {}).get(phases.PHASE_TAG)
            if tag:
                cls.sent.append(tag.get("phase"))
            try:
                w.show_preview(img)
            except pro_guard.ProDesignViolation:
                pass   # 見張りの記録に残る。残りの工程も流して、違反を全部集める
            player = getattr(w, "_phase_player", None)
            if player is not None and player.active():
                player.finish()
            queue = getattr(w, "_pro_tool_queue", None)
            for _ in range(20000):
                if queue is None or not queue.active():
                    break
                try:
                    queue.step(0.5)
                except pro_guard.ProDesignViolation:
                    pass
            qapp.processEvents()

        try:
            phases.draw(_RecPainter(), PROMPT, 5, SIZE, d / "keep", checks=_RecChecks, on_preview=on_preview, prefer_quality=True)
        finally:
            w.thread = None
        cls.violations = list(pro_guard.VIOLATIONS)
        cls.layers = [(x.name, round(x.opacity, 2), x.visible) for x in c.layers]
        cls.final = list(c.layers)
        cls.current = c.layers[c.current] if 0 <= c.current < len(c.layers) else None
        cls.pixels_now = {id(x): np.asarray(qimage_to_pil_rgba(x.image)).copy() for x in c.layers}
        queue = getattr(w, "_pro_tool_queue", None)
        if queue is not None:
            queue.finish()
        w.dirty = False
        w.close()

    def _violations(self, *words):
        return sorted({f"{v['where']}: {v['what']}" for v in self.violations if any(word in v["what"] for word in words)})

    def test_phases_arrive_in_the_designed_order(self):
        from atelier.ai import pro_design as d
        self.assertTrue(self.sent)
        self.assertEqual(d.order_problems(self.sent), [], self.sent)

    def test_pixels_are_only_brushed(self):
        """画素は筆で描いた分だけ（貼る・差し替える・出来た絵を写すことをしない）"""
        self.assertEqual(self._violations("paint_into", "setImage", "貼り付け"), [])

    def test_layers_are_not_hidden_or_shown(self):
        """確かめる間も含めて、レイヤーを隠したり出したりしない"""
        self.assertEqual(self._violations("表示"), [])

    def test_user_selection_and_picture_stay(self):
        """利用者の選んだレイヤーと並び、今ある絵を動かさない・白紙に戻さない"""
        self.assertEqual(self._violations("選択", "並び", "画素を変えました"), [])
        if any(x is self.selected for x in self.final):
            self.assertIs(self.current, self.selected)
        for layer, before in zip(self.user_layers, self.user_pixels):
            if id(layer) in self.pixels_now:
                self.assertTrue(np.array_equal(self.pixels_now[id(layer)], before), layer.name)

    def test_each_drawn_phase_has_its_own_layer(self):
        from atelier.ai import pro_design as d
        names = [x[0] for x in self.layers]
        drawn = {d.layer_of(p) for p in self.sent if d.phase(p) is not None}
        if d.CLEAN in {d.phase(p).name for p in self.sent if d.phase(p) is not None}:
            drawn -= set(d.SKETCHES)
        for layer in sorted(drawn):
            self.assertEqual(names.count(layer), 1, (layer, names))

    def test_sketches_are_not_kept_after_the_clean_line(self):
        """構図ラフとアタリは線画までの物で、清書から後は合成に入れない（隠す。消さないので、利用者はレイヤーの欄で出せる）"""
        from atelier.ai import pro_design as d
        if d.CLEAN not in {d.phase(p).name for p in self.sent if d.phase(p) is not None}:
            self.skipTest("清書まで描かなかった")
        shown = [name for name, _opacity, visible in self.layers if visible]
        self.assertFalse(set(shown) & set(d.SKETCHES), self.layers)

    def test_no_violation_at_all(self):
        """見張りの記録が空（ほかの試験が見ない種類の違反も含めて）"""
        self.assertEqual(self._violations(""), [])


if __name__ == "__main__":
    unittest.main()
