"""下塗りの確かめが、同じ崩れを同じ直し方で直せないまま終わりなく塗り直さないこと（下塗りの無限ループ）と、
直せない下塗りのまま保留で止まらず、直し方の段を上げて直しきってから影・明暗へ進むこと（#451、0.1.384 の改悪の直し）。

偽の模型の下塗りは、何度塗っても同じ絵で、同じ崩れ（頼んだ物が消える）を出す。塗り分けの直し方を使い切って
同じ絵と同じ崩れが出たら、崩れの所に元絵の色を置く段へ上がる。崩れが消えたら、清書までを残したまま影へ進むことを見る"""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tests import fast_mode  # noqa: E402
fast_mode.use()   # 描く様子は高速モード（16 倍）で流す。見るのは筆の動き・レイヤー・出来た絵で、速さではない
from unittest.mock import patch

from PIL import Image

from atelier.ai import scene_strokes, underpaint_mend
from atelier.files import pause_keep
from tests.test_phase_tools import Clean, Rec
from tests import pro_stop


class ProUnderpaintStallTest(unittest.TestCase):
    def test_same_flaw_same_method_climbs_and_finishes_underpaint_before_shadow(self):
        red = (221, 35, 41)
        options, log = [], []

        class ShapeCheck(Clean):
            @staticmethod
            def request(image, prompt):
                missing = ["apple"] if image.getpixel((18, 36)) == red else []
                return {"readable": True, "missing": missing, "extra": [], "read": {}}

        def fill(_reference, size, *, stop, parts=None, figure=False, **kw):
            options.append((bool(kw.get("protect_edges")), kw.get("ink_guide") is not None))
            if len(options) > 20:
                raise AssertionError("下塗りの描き直しが終わりません")
            return Image.new("RGB", size, red), 1   # 何度塗っても同じ崩れた絵

        with TemporaryDirectory() as d, patch.object(scene_strokes, "flat_color", side_effect=fill), \
                patch.object(pause_keep, "ROOT", Path(d) / "paused"):
            keep = Path(d) / "k"
            result = pro_stop.draw(Rec(), "red apple", 7, (64, 96), keep,
                                   checks=ShapeCheck, prefer_quality=True, say=log.append, pause_key="stall")
            # 塗り分け 3 つ（面に分ける・縁を守る・線でも分ける）を 1 回ずつ。同じ塗り分けは同じ絵しか出さないので、崩れの所を直す段へ上げる
            self.assertEqual(options, [(False, False), (True, False), (True, True)], log[-20:])
            self.assertTrue(any(underpaint_mend.SAY["元の色を置く"] in m for m in log), log[-20:])
            self.assertFalse(any("保留" in m for m in log), [m for m in log if "保留" in m])
            report = json.loads((keep / "progress.json").read_text(encoding="utf-8"))
            self.assertNotEqual(report["state"], "paused")
            steps = [m for m in log if m.startswith("工程 ")]
            self.assertTrue(any("「影／描く」" in m for m in steps), steps[-10:])
            self.assertTrue(any(s["name"].startswith("影／") and s["status"] == "done" for s in result["plan"]), log[-20:])
            self.assertTrue(list(keep.glob("layer-*-清書.png")))   # 清書までの線は残したまま
            # 下塗りの崩れを後ろの工程へ持ち越さない
            self.assertFalse([f for fl in (result.get("left") or []) for f in [fl] if "下塗り" in str(f)], result.get("left"))


if __name__ == "__main__":
    unittest.main()
