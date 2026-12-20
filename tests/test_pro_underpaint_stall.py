"""下塗りの確かめが、同じ崩れを同じ直し方で直せないまま終わりなく塗り直さないこと（下塗りの無限ループ）と、
直せない下塗りのまま影・明暗へ進まないこと（#451）。

偽の模型の下塗りは、何度塗っても同じ絵で、同じ崩れ（頼んだ物が消える）を出す。利用者が止めなくても、
直し方を使い切って同じ絵と同じ崩れが出た所で進みが止まったとみる。そこで影へ進まずに保留として保存し、
再開したら清書までを残したまま下塗りを描く所から続けることを見る"""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tests import fast_mode  # noqa: E402
fast_mode.use()   # 描く様子は高速モード（16 倍）で流す。見るのは筆の動き・レイヤー・出来た絵で、速さではない
from unittest.mock import patch

from PIL import Image

from atelier.ai import phases, scene_strokes
from atelier.files import pause_keep
from tests.test_phase_tools import Clean, Rec
from tests import pro_stop


class ProUnderpaintStallTest(unittest.TestCase):
    def test_same_flaw_same_method_holds_underpaint_before_shadow(self):
        red = (221, 35, 41)
        corrected = (210, 39, 47)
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
            # 保留までの 4 回は同じ崩れた絵。再開後の 5 回目からは崩れの無い絵
            return Image.new("RGB", size, red if len(options) <= 4 else corrected), 1

        with TemporaryDirectory() as d, patch.object(scene_strokes, "flat_color", side_effect=fill), \
                patch.object(pause_keep, "ROOT", Path(d) / "paused"):
            keep = Path(d) / "k"
            with self.assertRaises(pause_keep.Paused) as paused:
                pro_stop.draw(Rec(), "red apple", 7, (64, 96), keep,
                              checks=ShapeCheck, prefer_quality=True, say=log.append, pause_key="stall")
            # 直し方 3 つ（そのまま・縁を守る・線を手がかりにする）を 1 回ずつ試し、同じ直し方で同じ絵と同じ崩れが出た所で止める
            self.assertEqual(options, [(False, False), (True, False), (True, True), (True, True)], log[-20:])
            self.assertEqual(paused.exception.key, "stall")
            steps = [m for m in log if m.startswith("工程 ")]
            self.assertFalse(any(k in m for m in steps for k in ("「影／", "「明暗／", "「光源／")), steps)
            self.assertTrue(any("下塗り" in m and "保留" in m for m in log), log[-10:])
            report = json.loads((keep / "progress.json").read_text(encoding="utf-8"))
            self.assertEqual((report["state"], report["phase"]), ("paused", "下塗り"))
            self.assertTrue(Path(report["image"]).is_file())   # 保留にした下塗りの絵を隠さずに残す
            saved = pause_keep.state("stall")
            current = saved["plan"]["steps"][saved["plan"]["pos"]]
            self.assertEqual((phases.NAMES[current["phase"]], current["kind"], current["status"]), ("下塗り", "draw", "todo"))
            self.assertIn("清書", saved["st"]["layers"])   # 清書までの線は残したまま

            log.clear()
            result = pro_stop.draw(Rec(), "red apple", 7, (64, 96), keep,
                                   checks=ShapeCheck, prefer_quality=True, say=log.append,
                                   pause_key="stall", resume=True)
        steps = [m for m in log if m.startswith("工程 ")]
        self.assertIn("「下塗り／描く」", steps[0])
        self.assertFalse(any(k in m for m in steps for k in ("「ラフ画／", "「アタリ／", "「線画／", "「清書／")), steps)
        shadow_at = next(i for i, m in enumerate(steps) if "「影／描く」" in m)
        self.assertGreater(shadow_at, 0)
        self.assertEqual(len(options), 5)   # 再開で下塗りを 1 回描き、崩れが無いので影へ進む
        self.assertTrue(any(s["name"].startswith("影／") and s["status"] == "done" for s in result["plan"]), log[-20:])

if __name__ == "__main__":
    unittest.main()
