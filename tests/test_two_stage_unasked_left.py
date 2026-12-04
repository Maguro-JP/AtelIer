"""2 段で描く回（構図と仕上げを分ける）の残った崩れに、頼んでいない物・棚卸しの物・物の重複・架空の物が入ること。

頼んでいない物は、読めた物を全部崩れとして数える（docs/knowledge/decisions.md 2026-12-02）。見つけた崩れは先に書いて
判断を利用者に渡す（CLAUDE.md の「ユーザーの決めたこと」）。仕上げの検品（two_stage.finish）はこれらで passed を偽にするのに、
結果の .json に書かず、engine._draw_two の残った崩れが手・足・顔の崩れと描かれていない物だけだった。
頼んでいない物だけが残った回は崩れ 0 件と数えられ、1 回描いただけで「崩れが減らなかった」と描き直しを止め、
残った崩れも知らせなかった。段の模型と検品の部品だけを偽物にし、仕上げの検品と _draw_two は本物を通す"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image  # noqa: E402

from atelier.ai.engine import Studio  # noqa: E402
from tests.test_draw import FakePainter, FakeWords  # noqa: E402

# 検品の結果の欄 → 残った崩れに出る書き方（1 つの模型で描く道の check_image と同じ書き方）
KINDS = {"extra": ("hat", "頼んでいない: hat"),
         "inventory": ("umbrella", "頼んでいない: umbrella"),
         "duplicates": ("sword", "物の重複: sword"),
         "fictional": ("dragonkin", "架空の物が描かれていない: dragonkin")}


class TwoStageUnaskedTest(unittest.TestCase):
    def draw(self, kind):
        from atelier.ai import engine
        from atelier.ai import two_stage as ts
        from atelier.qc import hand_check, request_check, sanity
        engine.STOP.clear()
        item = KINDS[kind][0]
        p = self.enterContext
        p(mock.patch.object(ts, "structure", lambda image, keep: {}))
        p(mock.patch.object(ts, "load_render", lambda model: object()))
        p(mock.patch.object(ts, "render", lambda *a, **k: Image.new("RGB", (64, 64), "white")))
        p(mock.patch.object(ts, "fix_hands", lambda pipe, out, *a, **k: out))
        p(mock.patch.object(ts, "refine", lambda pipe, out, *a, **k: out))
        # 手・足・顔と体は崩れ無し、頼んだ物は描けていて、kind の 1 件だけが残る
        p(mock.patch.object(hand_check, "check", lambda image, asked="", **k: {"readable": True, "bad": [], "hands": []}))
        p(mock.patch.object(request_check, "check",
                            lambda image, tags, **k: {"readable": True, "missing": [], "extra": [], "read": {"1girl": 0.9}, kind: [item]}))
        p(mock.patch.object(sanity, "check", lambda image, text, tags=None, **k: {"readable": True, "bad": [], "avoid": []}))
        drawn = []

        def run_stages(sentence, tags, seed, comp, render, size, keep, variant, say=print, stopped=lambda: False, negative=""):
            # 本物は段ごとに別の処理で two_stage を動かす。ここでは同じ処理で、仕上げの finish を本物のまま呼ぶ
            drawn.append(seed)
            keep.mkdir(parents=True, exist_ok=True)
            Image.new("RGB", (64, 64), "white").save(keep / "1-composition.png")
            ts.finish(tags, seed, render, size, keep / "1-composition.png", keep, [variant], negative)
            return keep / f"3-{variant['name']}-s{seed}.png"
        p(mock.patch.object(ts, "run_stages", run_stages))
        comp = SimpleNamespace(name="comp", repo="comp/repo")
        render = SimpleNamespace(name="render", repo="render/repo")
        p(mock.patch.object(Studio, "_two_stage_models", lambda self, *a, **k: (comp, render)))
        d = Path(self.enterContext(TemporaryDirectory()))
        st = Studio(FakeWords(), FakePainter(), d)
        st.way = "two"
        said = []
        _prompt, path = st.draw("赤いマフラーの女の子", 1, on_status=said.append, size=(64, 64))
        from atelier.ai.finishers import KEY
        import json
        meta = json.loads(Image.open(path).text[KEY])
        return said, meta, drawn

    def test_every_kind_is_a_left_flaw(self):
        for kind, (_item, label) in KINDS.items():
            with self.subTest(kind=kind):
                said, meta, drawn = self.draw(kind)
                self.assertTrue(any(s.startswith("2 段で描きます") for s in said), said)
                self.assertFalse(meta["passed"])
                # どの回の記録にも、その崩れが残る（崩れ 0 件の回として数えない）
                self.assertTrue(all(label in r["bad"] for r in meta["redraws"]), meta["redraws"])
                # 最後に残った崩れを先に知らせる
                last = [s for s in said if "残った崩れ" in s]
                self.assertTrue(last and label in last[-1], said)
                # 崩れが残った絵は描き直す。崩れ 0 件と数えて 1 回で「減らなかった」と止めない
                self.assertGreater(len(drawn), 1, said)


if __name__ == "__main__":
    unittest.main()
