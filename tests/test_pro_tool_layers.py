"""Pro モードの工程ごとの画材とレイヤー（利用者の設計、2026-12-05）を、本物の窓（offscreen の Window）で確かめる。

設計: 頼みに画材の指定が無ければ、ラフ画は鉛筆、アタリは色鉛筆（線とパースを引く）、線画は細いペン、清書は G ペン、
そのあと色（筆）で描く。工程ごとに新しいレイヤーを立て、下のレイヤーの不透明度を下げる。線画の前にレイヤーを白で塗らない。

描く側（atelier/ai/phases.py）が付ける印 {"phase", "no", "need", "total", "layer", "tool"} の付いた絵を順に渡し、数で確かめる:
- レイヤーが下から ラフ画・アタリ・線画・清書・塗り の順に 1 枚ずつ立ち、同じ工程の描き直しではレイヤーが増えない
- 清書は線画とは別のレイヤーで、清書を置くと線画・アタリ・ラフ画が薄くなる。色を置くと清書の線を残して下描きを隠す（消さない）
- アタリのレイヤーは色を残す（色鉛筆）。色を捨てるのはラフ画（鉛筆）だけ
- 工程の絵ごとに、印の tool の筆（鉛筆・色鉛筆・細いペン・G ペン・筆。頼みの画材が watercolor なら水彩の筆）で描き込む
- tool や layer の無い前の版の印でも落ちず、工程の名前から種類と画材を決める
- 描き終わりの絵の置き方（_put_pro_final）と元に戻すが、清書のレイヤーがあっても今までどおり動く
"""
import os
import sys
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from atelier.ai import phases  # noqa: E402
from atelier.paint import pro_layers as pro  # noqa: E402

import importlib.util  # noqa: E402
HAVE_SCIPY = importlib.util.find_spec("scipy") is not None   # 筆の運び（brush_reveal.Plan）は scipy で作る

W, H = 128, 192


def figure(width: int, color, perspective=False) -> Image.Image:
    """白い紙の上の線の絵。perspective はアタリのパースの線（消失点へ向かう線）を足す"""
    im = Image.new("RGB", (W, H), "white")
    g = ImageDraw.Draw(im)
    g.ellipse([20, 15, 108, 100], outline=color, width=width)
    g.rectangle([35, 100, 93, 180], outline=color, width=width)
    if perspective:
        for x in (0, W - 1):
            g.line([(x, H - 1), (W // 2, 40)], fill=(40, 90, 220), width=1)
        g.line([(W // 2, 15), (W // 2, 180)], fill=(220, 60, 60), width=1)   # 中心線
    return im


def painted() -> Image.Image:
    im = Image.new("RGB", (W, H), "white")
    g = ImageDraw.Draw(im)
    g.ellipse([20, 15, 108, 100], fill=(240, 200, 170), outline=(20, 20, 20), width=3)
    g.rectangle([35, 100, 93, 180], fill=(80, 90, 200), outline=(20, 20, 20), width=3)
    return im


# (工程の名前, 絵, レイヤー, 画材, 筆の名前)
SEQ = [("ラフ画", figure(2, (150, 150, 150)), "ラフ画", "pencil", "鉛筆"),
       ("アタリ", figure(2, (200, 60, 60), perspective=True), "アタリ", "color_pencil", "色鉛筆"),
       ("線画", figure(1, (30, 30, 30)), "線画", "pen", "細いペン"),
       ("清書", figure(4, (0, 0, 0)), "清書", "gpen", "G ペン"),
       ("下塗り", painted(), "塗り", "brush", "筆")]


def mad(a: Image.Image, b: Image.Image) -> float:
    x = np.asarray(a.convert("RGB").resize(b.size), np.float32)
    return float(np.abs(x - np.asarray(b.convert("RGB"), np.float32)).mean())


class ProToolLayersTest(unittest.TestCase):
    def setUp(self):
        from atelier.ai.engine import Studio
        from atelier.app.main_window import Window
        from tests.test_draw import FakePainter, FakeWords
        from tests.test_editing import app
        self.qapp = app()
        self.d = Path(self.enterContext(TemporaryDirectory()))
        self.w = Window(Studio(FakeWords(), FakePainter(), self.d))
        self.w.tour_first = lambda *a, **k: False
        # この試験は筆（brush_reveal.Player と _phase_player）で工程を描き込む経路を測る。Pro の既定の道具で描く経路は
        # tests/test_pro_draw_with_tools.py が測る
        self.w.PRO_TOOL_DRAW = False
        self.w.resize(1100, 760)
        self.w.show()
        self.qapp.processEvents()
        self.addCleanup(self._close)

    def _close(self):
        pl = getattr(self.w, "_phase_player", None)
        if pl is not None:
            pl.finish()
        self.w.thread = None
        self.w.dirty = False
        self.w.close()

    def flat(self) -> Image.Image:
        from atelier.app.window.image_convert import qimage_to_pil
        return qimage_to_pil(self.w.canvas.flatten())

    def layer(self, name):
        return next((l for l in self.w.canvas.layers if l.name == name), None)

    def pro_state(self):
        return [(l.name, round(l.opacity, 2), l.visible) for l in self.w.canvas.layers if l.name in pro.KINDS]

    def send(self, phase, img, k, tag_extra=None, drop=()):
        """印の付いた工程の絵を、描いている途中の窓に渡す（Job の preview と同じ入口）。
        筆のこまが進むまで待ち、こまを描いた筆の名前を返す"""
        import atelier.paint.brush_reveal as br
        img = img.copy()
        row = next((r for r in SEQ if r[0] == phase), None)
        tag = {"phase": phase, "no": k, "need": len(SEQ), "total": k}
        if row is not None:
            tag.update(layer=row[2], tool=row[3])
        tag.update(tag_extra or {})
        for key in drop:
            tag.pop(key, None)
        img.info[phases.PHASE_TAG] = tag
        names = []
        real = br.Player._tick

        def counting(player):
            if player.plan is not None or player._replay is not None:
                names.append(player._brush("line").name)   # こまを描く本物の筆（Brush）の名前
            return real(player)
        self.w.thread = object()   # 描いている間だけ受け取る
        with mock.patch.object(br.Player, "_tick", counting):
            self.w.show_preview(img)
            t = time.time()
            while time.time() - t < 20 and len(names) < 2 and self.w._phase_player.active():
                self.qapp.processEvents()
                time.sleep(0.005)
        self.w._phase_player.finish()
        self.qapp.processEvents()
        return names

    def test_next_stage_keeps_opacity_set_in_layer_panel(self):
        w = self.w
        w._pro_put(SEQ[0][1], "ラフ画")
        w._pro_put(SEQ[1][1], "アタリ")
        w.canvas.select(next(i for i, layer in enumerate(w.canvas.layers) if layer.name == "ラフ画"))
        w.layer_panel.opacity.setValue(27)
        w._pro_put(SEQ[2][1], "線画")
        self.assertEqual(self.pro_state(),
                         [("ラフ画", 0.27, True), ("アタリ", 0.4, True), ("線画", 1.0, True)])

    def test_updated_stage_keeps_visibility_set_in_layer_panel(self):
        from PySide6.QtCore import Qt

        w = self.w
        w._pro_put(SEQ[0][1], "ラフ画")
        layer = self.layer("ラフ画")
        w.canvas.select(next(i for i, other in enumerate(w.canvas.layers) if other is layer))
        row = w.layer_panel.list.currentItem()
        row.setCheckState(Qt.Unchecked)
        self.assertFalse(layer.visible)
        w._pro_put(SEQ[0][1], "ラフ画")
        self.assertFalse(layer.visible)

    def test_each_phase_gets_its_own_layer_and_tool(self):
        """ラフ画・アタリ・線画・清書・塗りの順に届くと、工程ごとに新しいレイヤーが立ち、その工程の画材の筆で描き込む"""
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        w = self.w
        base = [l.name for l in w.canvas.layers]
        undo0 = len(w.canvas.undo_stack)
        states, brushes = {}, {}
        for k, (phase, img, _layer, _tool, _name) in enumerate(SEQ, 1):
            brushes[phase] = self.send(phase, img, k)
            states[phase] = self.pro_state()
            self.assertEqual([l.name for l in w.canvas.layers], base + [r[2] for r in SEQ[:k]], phase)
        self.assertEqual(states["アタリ"], [("ラフ画", 0.4, True), ("アタリ", 1.0, True)])
        self.assertEqual(states["線画"], [("ラフ画", 0.15, True), ("アタリ", 0.4, True), ("線画", 1.0, True)])
        # 清書: 線画とは別のレイヤー。線画を薄くし、アタリとラフ画を隠す
        # 清書を置くときは線画 0.3・アタリ 0.2・ラフ画 0.1（docs/knowledge/decisions.md 2026-12-05）
        self.assertEqual(states["清書"], [("ラフ画", 0.1, False), ("アタリ", 0.2, False), ("線画", 0.3, True), ("清書", 1.0, True)])
        # 塗り: 清書の線を残し、ラフ画・アタリ・線画は隠す（消さない）
        self.assertEqual(states["下塗り"], [("ラフ画", 0.1, False), ("アタリ", 0.2, False), ("線画", 0.3, False),
                                          ("清書", 1.0, True), ("塗り", 1.0, True)])
        self.assertLess(mad(self.flat(), SEQ[-1][1]), 1.0)   # 色の工程で見えている絵は工程の絵と同じ
        # 線のレイヤーは線だけ（白で塗らない）。清書と線画は別の中身
        for name in ("ラフ画", "アタリ", "線画", "清書"):
            self.assertGreater(pro.transparent_share(qimage_to_pil_rgba(self.layer(name).image)), 0.8, name)
        line = np.asarray(qimage_to_pil_rgba(self.layer("線画").image))[..., 3] > 0
        clean = np.asarray(qimage_to_pil_rgba(self.layer("清書").image))[..., 3] > 0
        self.assertGreater(int(clean.sum()), int(line.sum()) * 2)   # 清書の G ペンの線は線画の細いペンより太い
        # アタリは色鉛筆の線（色が残る）。ラフ画は鉛筆（色が無い）
        atari = np.asarray(qimage_to_pil_rgba(self.layer("アタリ").image)).astype(np.int16)
        inked = atari[..., 3] > 128
        spread = (atari[..., :3].max(axis=2) - atari[..., :3].min(axis=2))[inked]
        self.assertGreater(int((spread > 100).sum()), 200, "アタリのレイヤーの色が消えている")
        rough = np.asarray(qimage_to_pil_rgba(self.layer("ラフ画").image)).astype(np.int16)
        spread = (rough[..., :3].max(axis=2) - rough[..., :3].min(axis=2))[rough[..., 3] > 0]
        self.assertLessEqual(int(spread.max()), 2, "ラフ画のレイヤーに色がある")
        # 筆: 工程ごとに、その画材の筆で描き込む
        if HAVE_SCIPY:
            for phase, _img, _layer, _tool, name in SEQ:
                self.assertTrue(brushes[phase], f"{phase} で筆が動いていない")
                self.assertEqual(set(brushes[phase]), {name}, phase)
        # 元に戻す 1 回で Pro のレイヤーは全部消える
        self.assertEqual(len(w.canvas.undo_stack) - undo0, 1)
        w.canvas.undo()
        self.assertEqual([l.name for l in w.canvas.layers], base)

    def test_redraw_of_same_phase_reuses_its_layer(self):
        """清書の描き直し（同じ工程の絵がもう一度届く）は、清書のレイヤーを描き変え、レイヤーを増やさない"""
        for k, row in enumerate(SEQ[:4], 1):
            self.send(row[0], row[1], k)
        count = len(self.w.canvas.layers)
        self.send("清書", figure(6, (0, 0, 0)), 5)
        self.assertEqual(len(self.w.canvas.layers), count)
        self.assertEqual([n for n, _o, _v in self.pro_state()], ["ラフ画", "アタリ", "線画", "清書"])

    def test_old_tags_without_tool_or_layer(self):
        """tool の無い印（前の版の絵、一時停止の記録からの続き）でも落ちず、layer か工程の名前から種類と画材を決める"""
        got = {}
        got["ラフ画"] = self.send("ラフ画", SEQ[0][1], 1, drop=("tool",))
        got["アタリ"] = self.send("アタリ", SEQ[1][1], 2, drop=("tool", "layer"))
        got["線画"] = self.send("線画", SEQ[2][1], 3, drop=("tool", "layer"))
        got["清書"] = self.send("清書", SEQ[3][1], 4, drop=("tool", "layer"))
        got["影"] = self.send("影", SEQ[4][1], 5)
        self.assertEqual([n for n, _o, _v in self.pro_state()], ["ラフ画", "アタリ", "線画", "清書", "塗り"])
        if HAVE_SCIPY:
            want = {"ラフ画": "鉛筆", "アタリ": "色鉛筆", "線画": "細いペン", "清書": "G ペン", "影": "筆"}
            for phase, name in want.items():
                self.assertEqual(set(got[phase]), {name}, phase)
        self.assertEqual(pro.tool_of({"phase": "影"}), "brush")
        self.assertEqual(pro.tool_of({}), "brush")
        self.assertEqual(pro.kind_of({"phase": "清書"}), "清書")

    def test_requested_medium_names_the_brush(self):
        """頼みに画材の指定がある回は、線の工程の tool がその画材の名前（watercolor など）で届き、その筆で描く"""
        names = self.send("線画", SEQ[2][1], 1, tag_extra={"tool": "watercolor"})
        if HAVE_SCIPY:
            self.assertEqual(set(names), {"水彩の筆"})
        names = self.send("清書", SEQ[3][1], 2, tag_extra={"tool": "pencil"})
        if HAVE_SCIPY:
            self.assertEqual(set(names), {"鉛筆"})

    def tools_shown(self, act):
        """act の間に筆の見せ方（Player.show）へ渡った画材の一覧"""
        import atelier.paint.brush_reveal as br
        got, real = [], br.Player.show

        def spy(player, before, after, keep=False, max_seconds=None, tool=None, **kw):
            got.append(tool)
            return real(player, before, after, keep=keep, max_seconds=max_seconds, tool=tool, **kw)
        with mock.patch.object(br.Player, "show", spy):
            act()
        return got

    def test_progress_picture_uses_the_phase_tool(self):
        """Pro モードの拡散の途中の絵（工程の印の無い絵）は、描く側が付けた今の工程の画材（TOOL_TAG）の筆で描き込む。
        前は画材を渡さず、線画を描いている間に既定のペンと筆の筆が出ていた"""
        w = self.w
        img = figure(1, (30, 30, 30))
        img.info[phases.TOOL_TAG] = "pen"
        w.thread = object()
        with mock.patch.object(type(w), "_pro_drawing", lambda _self: True):
            got = self.tools_shown(lambda: w.show_preview(img))
        w._phase_player.finish()
        self.assertEqual(got, ["pen"])

    def test_final_reveal_uses_the_last_phase_tool(self):
        """描き終わりの絵を置くときの筆は、最後に届いた工程の画材（色の工程なら筆、線で終わる頼みなら G ペン）"""
        for k, row in enumerate(SEQ, 1):
            self.send(row[0], row[1], k)
        self.assertEqual(self.tools_shown(lambda: self._place_final(painted())), ["brush"])

    def test_final_reveal_of_line_ending_uses_gpen(self):
        for k, row in enumerate(SEQ[:4], 1):
            self.send(row[0], row[1], k)
        self.assertEqual(self.tools_shown(lambda: self._place_final(figure(4, (0, 0, 0)))), ["gpen"])

    def _place_final(self, final):
        w = self.w
        path = self.d / "final.png"
        final.save(path)
        w.thread = None
        w.job_kind = "draw"
        w.mode.setCurrentIndex(0)
        w.place(str(path))
        w._phase_player.finish()

    def test_final_keeps_the_clean_lines(self):
        """描き終わりの絵を置いても、清書のレイヤーは残り（見える）、見えている絵は最後の絵と同じ。元に戻すで戻る"""
        for k, row in enumerate(SEQ, 1):
            self.send(row[0], row[1], k)
        final = painted()
        final.paste((250, 120, 120), (40, 40, 60, 60))
        self._place_final(final)
        self.assertEqual(self.pro_state(), [("ラフ画", 0.1, False), ("アタリ", 0.2, False), ("線画", 0.3, False),
                                            ("清書", 1.0, True), ("塗り", 1.0, True)])
        self.assertLess(mad(self.flat(), final), 1.0)
        self.assertEqual(self.w.canvas.layers[self.w.canvas.current].name, "塗り")

    def test_one_undo_returns_to_the_picture_before_the_run(self):
        """描き終わりの絵を置いたあと、元に戻すを 1 回押すと、描く前の絵に戻る（履歴の欄の「元に戻すで前の絵に戻せます」のとおり）。
        前は初めの工程の絵を置いた 1 手と、描き終わりの置き換えの 1 手が別に積まれ、1 回目は置き換えだけが戻って、
        Pro のレイヤーと描いた絵が残った"""
        w = self.w
        base, before = [l.name for l in w.canvas.layers], self.flat()
        undo0 = len(w.canvas.undo_stack)
        for k, row in enumerate(SEQ, 1):
            self.send(row[0], row[1], k)
        self._place_final(painted())
        self.assertEqual(len(w.canvas.undo_stack) - undo0, 1)
        w.canvas.undo()
        self.assertEqual([l.name for l in w.canvas.layers], base)
        self.assertLess(mad(self.flat(), before), 1.0)
        w.canvas.redo()   # やり直すで描いた絵に戻る
        self.assertEqual([n for n, _o, _v in self.pro_state()], ["ラフ画", "アタリ", "線画", "清書", "塗り"])
        self.assertLess(mad(self.flat(), painted()), 1.0)

    def test_line_ending_puts_last_lines_on_clean_layer(self):
        """線で終わる頼みで清書まで描いた回: 最後の線は清書のレイヤーに置き、線画・アタリ・ラフ画は隠す。塗りは作らない"""
        for k, row in enumerate(SEQ[:4], 1):
            self.send(row[0], row[1], k)
        final = figure(5, (0, 0, 0))
        self._place_final(final)
        self.assertEqual(self.pro_state(), [("ラフ画", 0.1, False), ("アタリ", 0.2, False), ("線画", 0.3, False),
                                            ("清書", 1.0, True)])
        self.assertLess(mad(self.flat(), final), 1.0)


def _run_base():
    from tests import test_reveal_pro_only as RP
    return RP.Base


class ProRunReachesLayersTest(_run_base()):
    """描く側（phases.draw）が付けた印が窓まで届き、1 回の Pro モードで線画・清書・塗りの
    3 つのレイヤーが立つかを、偽の模型で窓の経路を通して確かめる（上の試験は印を自分で付けた絵を渡している）"""

    def setUp(self):
        from tests import test_layout_entrances as LE
        self.painter_class = LE.GatePhasePainter
        super().setUp()

    def test_tags_from_the_drawer_make_native_ink_clean_and_paint_layers(self):
        from atelier.ai import phase_tools as pt
        from atelier.app.settings import PRECISE
        from atelier.app.window.results_and_progress import ResultsAndProgressMixin as ResultsAndProgress
        from tests import test_phases as TP
        from tests.test_draw import wait_bg
        w = self.w
        self.way(PRECISE)
        C, _ = TP.checks(False)
        tags = []
        mandatory = set()
        real = ResultsAndProgress.show_phase_work

        def spy(win, img, tag, **kwargs):
            tags.append(dict(tag))
            if kwargs.get("require_install"):
                mandatory.add(tag.get("layer"))
            return real(win, img, tag, **kwargs)
        patches = [mock.patch.object(w, "_keep_original", lambda x: x),
                   mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}),
                   mock.patch.object(ResultsAndProgress, "show_phase_work", spy)]
        patches += [mock.patch.object(phases.Checks, k, staticmethod(getattr(C, k)))
                    for k in ("request", "body", "points", "pose", "hands")]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.start()
        self.painter.gate.set()
        end = time.time() + 900
        while w.thread is not None and time.time() < end:
            self.pump(50)
        self.assertIsNone(w.thread, "Pro モードの回が終わらない")
        wait_bg(self.qapp, w)
        player = getattr(w, "_phase_player", None)
        if player is not None:
            player.finish()
        self.assertEqual(self.failed, [])
        self.assertTrue({"線画", "清書"} <= mandatory, mandatory)
        # 描く側の印には layer と tool があり、約束の組（レイヤー → 画材）で届く
        self.assertTrue(tags, "工程の絵が窓に届いていない")
        for tag in tags:
            self.assertIn(tag.get("layer"), pro.KINDS, tag)
            self.assertIn("tool", tag, tag)
        want = {"線画": "pen", "清書": "gpen", "塗り": "brush"}
        got = {}
        for tag in tags:
            got.setdefault(tag["layer"], set()).add(tag["tool"])
        self.assertEqual(set(got), set(want), f"届いた印のレイヤー: {got}")
        for kind, tool in want.items():
            self.assertEqual(got[kind], {tool}, kind)
        self.assertIn("清書", [t["phase"] for t in tags])   # 清書は 1 つの工程として届く
        # 窓には 3 つのレイヤーが下から順に 1 枚ずつ立っている
        # 崩れが残って終わった回は、見えている一番上のレイヤーの名前に「（検品を通っていない）」が付くので、印の前の種類で数える
        names = [l.name.split("（")[0] for l in w.canvas.layers if l.name.split("（")[0] in pro.KINDS]
        self.assertEqual(names, list(want))
        if self.studio.last_passed is False:
            results = [layer for layer in w.canvas.layers if layer.name.split("（")[0] in pro.KINDS]
            self.assertIn("検品を通っていない", results[-1].name)


class ToolStyleTest(unittest.TestCase):
    """画材ごとの筆の見せ方の数: 細いペンは一定の太さ、G ペンは入り抜き、鉛筆は細かく往復する。画材の無い移りは今までの筆"""

    def test_pressure_shapes(self):
        from atelier.paint.brush_reveal import TOOL_STYLES, Player
        pen, gpen = TOOL_STYLES["pen"], TOOL_STYLES["gpen"]
        self.assertEqual({pen.pressure(u) for u in (0.0, 0.1, 0.5, 0.9, 1.0)}, {1.0})
        self.assertLessEqual(gpen.pressure(0.0), 0.15)
        self.assertEqual(gpen.pressure(0.5), 1.0)
        self.assertGreater(TOOL_STYLES["pencil"].wobble, 0)
        self.assertEqual(TOOL_STYLES["pen"].wobble, 0)
        # 画材の無い移り（途中の絵、描き終わりの絵）は今までの名前と筆圧のまま
        p = Player.__new__(Player)
        p.canvas, p._tool_brushes = None, {}   # 窓の筆の一覧が無いときは PRESETS の筆を使う

        def names(*kinds):   # 移りで実際に描く筆（_brush の Brush）の名前
            return tuple(p._brush(k).name for k in kinds)
        p.tool = None
        self.assertEqual(names("line", "fill", "erase"), ("ペン", "筆", "消しゴム"))
        self.assertEqual(p._press(0.0), Player.pressure(0.0))
        p.tool = "gpen"
        self.assertEqual(names("line", "erase"), ("G ペン", "消しゴム"))
        p.tool = "知らない画材"
        self.assertEqual(names("line"), ("ペン",))   # 知らない画材は落ちずに今までの筆


if __name__ == "__main__":
    unittest.main()
