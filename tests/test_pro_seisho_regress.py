"""Pro モード（道具で工程を描く既定の経路）が清書で未完成のまま終わる回のデグレを止める試験。

前に直した形（3eb2787、87278fd、6c4cfd6）の試験は PRO_TOOL_DRAW=False（前の見せ方）で流していたので、
既定の道具の経路（atelier/app/window/pro_tool_draw.py）では同じ崩れが戻っても落ちなかった。ここでは既定の経路で確かめる。
"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image, ImageDraw  # noqa: E402

from tests import test_pro_tool_layers as base  # noqa: E402  クラスを名前で取り込むと、向こうの試験までここで流れる

SEQ, W, H = base.SEQ, base.W, base.H


def broken() -> Image.Image:
    """検品に出す途中の絵（worker の写し）。描いたレイヤーとは違う色の面"""
    im = Image.new("RGB", (W, H), (30, 160, 60))
    ImageDraw.Draw(im).ellipse([10, 10, 60, 60], fill=(200, 0, 200))
    return im


class ProSeishoRegressTest(unittest.TestCase):
    # 窓の組み立てと工程の渡し方は test_pro_tool_layers と同じ物を使う（継ぐと向こうの試験までここで流れるので、関数だけ借りる）
    setUp = base.ProToolLayersTest.setUp
    _close = base.ProToolLayersTest._close
    flat = base.ProToolLayersTest.flat
    begin_run = base.ProToolLayersTest.begin_run
    drain = base.ProToolLayersTest.drain
    strokes = base.ProToolLayersTest.strokes
    send = base.ProToolLayersTest.send

    def _ink(self):
        return [(id(l), l.image.cacheKey()) for l in self.w.canvas.layers]

    def _to_seisho(self):
        self.begin_run()
        for k, row in enumerate(SEQ[:4], 1):   # ラフ画・アタリ・線画・清書まで
            self.send(row[0], row[1], k)
        self.w.batch, self.w.batch_items = [], []
        self.w.job_studio = self.w.studio

    def _review(self, name="review-preview.png"):
        path = self.d / ".stages" / "turn-phases" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        broken().save(path)
        return path

    def test_unfinished_review_does_not_repaint_drawn_layers(self):
        """3eb2787: 清書で未完成の検品の絵が届いても、道具で描いた工程のレイヤーを描き直さない・足さない"""
        w = self.w
        self._to_seisho()
        names = [l.name for l in w.canvas.layers]
        before = self.flat().tobytes()
        ink = self._ink()
        path = self._review()
        brushes = self.strokes(lambda: (w.on_one("example", str(path)), self.drain()))
        self.assertEqual(brushes, [], "未完成の検品の絵で道具が描き直した")
        self.assertEqual(self.flat().tobytes(), before)
        self.assertEqual([l.name.replace("（検品を通っていない）", "") for l in w.canvas.layers], names)
        self.assertEqual(self._ink(), ink, "描いたレイヤーの画素か並びが変わった")

    def test_unfinished_review_marks_seisho_layer(self):
        """3eb2787: 未完成の回は、見えている一番上の工程のレイヤー（清書）の名前で見分けられる"""
        w = self.w
        self._to_seisho()
        w.on_one("example", str(self._review()))
        self.drain()
        self.assertIn("清書（検品を通っていない）", [l.name for l in w.canvas.layers])
        self.assertNotIn("塗り", [l.name for l in w.canvas.layers])

    def test_unfinished_review_keeps_seisho_layer(self):
        """87278fd: 清書で止まった回の清書のレイヤーは残り、見えたまま（隠したり消したりしない）"""
        w = self.w
        self._to_seisho()
        w.on_one("example", str(self._review()))
        self.drain()
        layer = next(l for l in w.canvas.layers if l.name.startswith("清書"))
        self.assertTrue(layer.visible)
        self.assertEqual(layer.opacity, 1.0)

    def test_unfinished_review_keeps_lower_stages(self):
        """6c4cfd6: 清書で止まった回も、構図ラフ・アタリ・線画のレイヤーは消えずに残る"""
        w = self.w
        self._to_seisho()
        w.on_one("example", str(self._review()))
        self.drain()
        names = [l.name for l in w.canvas.layers]
        for kind in ("構図ラフ", "アタリ", "線画"):
            self.assertIn(kind, names)

    def test_unfinished_review_holds_drawn_layers_for_resume(self):
        """4ed2b05: 清書の検品で止まって保留した回は、道具で描いたレイヤーをそのまま保留の鍵に残す（再開で続きを描ける）"""
        w = self.w
        self._to_seisho()
        seisho = next(l for l in w.canvas.layers if l.name == "清書")
        w.studio.last_asked = {"phase": "清書", "key": "held-at-seisho", "left": ["指の線を確認できません"]}
        w.on_one("example", str(self._review()))
        self.drain()
        kept = (getattr(w, "_pro_paused", None) or {}).get("held-at-seisho")
        self.assertIsNotNone(kept, "保留した回の工程のレイヤーを残していない")
        self.assertIs(kept[0].get("清書"), seisho)
        self.assertNotIn("塗り", kept[0])


if __name__ == "__main__":
    unittest.main()
