"""Pro モード（工程に分けて描く）の本物に近い回で、描いた絵が画面に出て、筆で描き込む様子が見えるかを確かめる。

本物の模型の回は、偽物の理想の回と違う。
- 手の崩れが最後まで残り、回は検品を通らずに終わる（last_passed が偽）。検品の枠が主役に重ならないこともある。
- 拡散の途中の絵はノイズの多い絵で届き、筆の運びが長くなる。その運びが終わるまで、本当に描き上がった工程の絵が後ろに溜まる。

決まり: 崩れが残った絵も「検品を通った」とは出さないが、描いた絵そのものは一番上のレイヤーに置いて見せ、筆で描き込む。
隠したレイヤーだけに入れて画面から消さない。途中の絵（ノイズの絵）の運びは、描き上がった工程の絵より先に立たない。
窓・描き手（engine.Studio）・工程（phases）は本物で、絵の模型と検品の模型だけを偽物にする。
"""
import os
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

from PIL import Image  # noqa: E402

from tests import test_layout_entrances as LE  # noqa: E402
from tests import test_phases as TP  # noqa: E402
from tests import test_reveal_pro_only as RP  # noqa: E402
from tests.test_draw import wait_bg  # noqa: E402


def noise(size, seed: int) -> Image.Image:
    """拡散の早い段の途中の絵の代わり（全面にノイズがある絵）"""
    import numpy as np
    rng = np.random.default_rng(seed)
    return Image.fromarray(rng.integers(0, 256, (size[1], size[0], 3), dtype=np.uint8), "RGB")


class NoisyPreviewTest(RP.Base):
    """途中の絵（keep）の筆の運びが長いとき、描き上がった工程の絵が届いたら、そちらを先に見せる"""

    def test_phase_picture_cuts_the_noisy_preview(self):
        from atelier.paint.brush_reveal import Player
        w = self.w
        size = (256, 256)
        player = Player(w.canvas)
        player.show(Image.new("RGB", size, "white"), noise(size, 1), keep=True)
        self.wait(lambda: player.plan is not None, "途中の絵の筆の運びが始まらない", 120)
        self.assertGreater(player.seconds, 10.0, "ノイズの絵の運びが短く、この試験の場面になっていない")
        line, _col = RP.stages(size)
        player.show(noise(size, 1), line, keep=False, tool="gpen", mark=7)
        # 届いた工程の絵は待ちに積まず、すぐその絵の運びに移る（前は途中の絵の運びを描き切るまで待ち、数十秒遅れて出た）
        self.assertEqual(len(player._pending), 0, "工程の絵が、途中の絵の長い運びの後ろに溜まった")
        self.assertIs(player.final, line)
        self.assertFalse(player.keep)
        # 打ち切って始めた運びも、届いた絵の画材の筆で描き、描き終えたら印で知らせる（渡さないと既定の筆になり、縮小図にも出なかった）
        self.assertEqual(player.tool, "gpen")
        self.assertEqual(player.mark, 7)
        self.assertTrue(player.active())
        player.finish()


def hands_never_fixed():
    """偽の手の検品。主役に重ならない枠で、いつも「指が 6 本」を返す（本物の模型で崩れが最後まで残る回）"""
    def hands(image, prompt):
        return dict(TP.HAND)
    return hands


class UndoneTurnTest(RP.Base):
    """崩れが残ったまま終わった Pro モードの回でも、描いた絵を一番上に置いて筆で見せる"""
    painter_class = LE.GatePhasePainter

    def test_undone_picture_is_placed_and_shown_by_the_brush(self):
        from atelier.ai import phase_tools as pt
        from atelier.ai import phases
        from atelier.app.settings import PRECISE
        w = self.w
        self.way(PRECISE)
        C, _ = TP.checks(False)
        patches = [mock.patch.object(w, "_keep_original", lambda x: x),
                   mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0})]
        patches += [mock.patch.object(phases.Checks, k, staticmethod(getattr(C, k))) for k in ("request", "body", "points", "pose")]
        patches += [mock.patch.object(phases.Checks, "hands", staticmethod(hands_never_fixed()))]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        from atelier.paint import brush_reveal as br
        import inspect
        cut = []
        finish = br.Player.finish

        def spy_finish(player):
            # 結果の筆を見せている途中に、工程のレイヤーを足した知らせ（canvas.changed）で筆が打ち切られたか
            if player.active() and any(f.function == "_layers_changed" for f in inspect.stack()[1:3]):
                cut.append(1)
            return finish(player)
        patches.append(mock.patch.object(br.Player, "finish", spy_finish))
        patches[-1].start()
        self.addCleanup(patches[-1].stop)
        with RP.Watch(w) as seen:
            final_selection = []
            audited_put = w._put_pro_final
            def record_selection(*args, **kwargs):
                chosen = w.canvas.layers[w.canvas.current]
                result = audited_put(*args, **kwargs)
                if result:
                    final_selection.append((chosen, w.canvas.layers[w.canvas.current]))
                return result
            self.enterContext(mock.patch.object(w, "_put_pro_final", side_effect=record_selection))
            self.start()
            seen.clear()
            self.painter.gate.set()
            end = time.time() + 600
            while w.thread is not None and time.time() < end:
                self.pump(50)
            self.assertIsNone(w.thread, "Pro モードの回が終わらない")
            wait_bg(self.qapp, w)
            self.assertEqual(self.failed, [])
            self.assertIs(self.studio.last_passed, False, "崩れが残る回になっていない（この試験の場面ではない）")
            self.assertTrue(w._phases_asked())
            self.assertTrue(self.studio.last_asked["terminal_review"])
            self.assertEqual(len(w.batch), 1)
            self.assertEqual(Path(w.batch[0]).name, "review-preview.png")
            self.assertNotIn(w.batch[0], w.images)
            self.assertFalse(any(item["path"] == w.batch[0] for item in w.library.items))
            names = [n for n, _ov, _br in seen.put]
            # Pro モードの回は、工程を描いてきた Pro のレイヤー（ラフ画・アタリ・線画・清書・塗り）に描いた絵を置く（_put_pro_final。Watch.put には RP.PRO_FINAL の名前で控える）。
            # 検品を通っていないことは、見えている一番上のレイヤーの名前で見分ける（下で見る）。合成コピーは追加しない
            self.assertEqual(names, [RP.PRO_FINAL], f"崩れが残った回の絵をキャンバスに置いていない（置いた物 {names}）")
            self.assertFalse(any(l.name == "検品を通っていない絵" for l in w.canvas.layers))
            self.assertIn(("結果", False), seen.shows, "崩れが残った回の絵を筆で見せていない")
            self.assertEqual(cut, [], "工程のレイヤーを足したときに、結果の筆が打ち切られた")
            top = w.canvas.layers[-1]
            self.assertTrue(top.visible)
            self.assertIn("検品を通っていない", top.name, "見えている一番上のレイヤーの名前で、検品を通っていないことが分からない")
            self.assertIn(top.name.split("（")[0], w.PRO_LAYERS, "描いた絵を Pro のレイヤーの一番上に置いていない")
            self.assertEqual(len(final_selection), 1)
            self.assertIs(final_selection[0][0], final_selection[0][1], "作業中に選んだレイヤーが置き換わりました")
            player = w._phase_player
            player.timer.setInterval(1)
            self.wait(lambda: not player.active(), "筆の見せ方が終わらない", 300)
            self.pump(30)
            self.assertFalse(RP.overlay_on(w))
            self.assertIsNotNone(seen.last_result_stroke, "検品未通過の結果をレイヤーに描いていません")
            self.assertEqual(RP.flat(w).convert("RGB").tobytes(), seen.last_result_stroke,
                             "最後の筆跡を表示後に別の絵へ差し替えました")
        self.assertIsNone(w.project_path, "新しく描いた絵の保存先に、開いていた作業ファイルが残っている")
        wait_bg(self.qapp, w)   # 筆が終わった時点で始まる保存も待機表示へ戻るまで待つ
        self.assert_idle()


class StepNumberTest(RP.Base):
    """崩れが最後まで残る回でも、進みの見出しの「工程 i/N」で今の工程 i が要る工程の数 N を超えない。
    仕上げの手の直しが囲めずに飛ばされると（skipped）、その工程は数から外れ、待っていた確かめ直しも捨てられる。
    前は「要る工程 a→b」で N だけが減り、i は飛ばされた工程の番号のまま残って「工程 55/54　仕上げ／直す 手」と出た"""
    painter_class = LE.GatePhasePainter

    def test_current_step_never_exceeds_the_need(self):
        import re
        from atelier.ai import phase_tools as pt
        from atelier.ai import phases
        from atelier.app.settings import PRECISE
        w = self.w
        self.way(PRECISE)
        C, _ = TP.checks(False)
        patches = [mock.patch.object(w, "_keep_original", lambda x: x),
                   mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0})]
        patches += [mock.patch.object(phases.Checks, k, staticmethod(getattr(C, k))) for k in ("request", "body", "points", "pose")]
        patches += [mock.patch.object(phases.Checks, "hands", staticmethod(hands_never_fixed()))]
        heads = []
        status = type(w.activity).status

        def spy(panel, msg, step=None, total=None):
            out = status(panel, msg, step, total)
            heads.append((msg, panel.state.text()))
            return out
        patches.append(mock.patch.object(type(w.activity), "status", spy))
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.start()
        self.painter.gate.set()
        end = time.time() + 600
        while w.thread is not None and time.time() < end:
            self.pump(50)
        self.assertIsNone(w.thread, "Pro モードの回が終わらない")
        wait_bg(self.qapp, w)
        self.assertIs(self.studio.last_passed, False, "崩れが残る回になっていない（この試験の場面ではない）")
        shown = [(m, t, re.match(r"工程 (\d+)/(\d+)", t)) for m, t in heads]
        shown = [(m, t, int(g.group(1)), int(g.group(2))) for m, t, g in shown if g]
        self.assertTrue(shown, "工程の見出しが 1 度も出ていない")
        over = [(m, t) for m, t, i, n in shown if i > n]
        self.assertEqual(over, [], f"今の工程の番号が要る工程の数を超えた（{len(over)} 回）: {over[:3]}")
        # 飛ばされた工程（数から外れる）が実際にあった回か。無ければこの試験の場面になっていない
        self.assertTrue(any("要る工程" in m for m, _t, _i, _n in shown), "要る工程が変わる場面になっていない")


if __name__ == "__main__":
    unittest.main()
