"""陰と光でしか読めない頼んだ物を、下塗りには求めず、影・明暗・ハイライトの出口で求めること。

下塗りは陰を面ごとの 1 色にまとめる工程なので、目の光や眼鏡の光のような小さな明るい所は描けない。前は下塗りの出口の
検品がそれも求め、どう塗り直しても同じ崩れが出て、直し方の段が尽きて保留（0.1.384〜）や検品の読み違いの扱い
（0.1.433）になった。偽の検品は、顔の中の目の光の画素が顔の色に塗りつぶされていると「glasses」を読めない
（本物の検品で、眼鏡の光が下塗りで消えて読めなくなったのと同じ形）。描き手と塗り分けは本物の経路を通す。
塗り分けは細かい面まで残すので（B-494）、この小さな絵の目の光は下塗りでも残る。光が面の 1 色にまとまった下塗りは、
塗り分け（下塗りと、その物差しの unshaded が同じ物を使う）の出来上がりの目の光だけを顔の色にして作る"""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from atelier.ai import scene_strokes
from atelier.files import pause_keep
from tests.test_phase_tools import Clean, Rec
from tests import pro_stop

EYE = (28, 14)            # 偽の描き手の土台で、目の光（白い点）のある画素
FACE = (127, 107, 97)     # 偽の描き手の土台の顔の色


class LightCheck(Clean):
    @staticmethod
    def request(image, prompt):
        px = image.convert("RGB").getpixel(EYE)
        flat = all(abs(a - b) < 12 for a, b in zip(px, FACE))   # 目の光が顔の色に塗りつぶされた
        return {"readable": True, "missing": ["glasses"] if flat else [], "extra": [], "read": {}}


def lightless(real):
    """目の光（28,14 のまわり）を顔の色にまとめた塗り分け"""
    def flat_color(*args, **kwargs):
        layer, drawn = real(*args, **kwargs)
        layer = layer.copy()
        layer.paste(FACE, (EYE[0] - 3, EYE[1] - 3, EYE[0] + 4, EYE[1] + 4))
        return layer, drawn
    return flat_color


class ProUnderpaintLightWordsTest(unittest.TestCase):
    def test_light_word_is_asked_at_the_light_stages_not_at_the_underpaint(self):
        log = []
        with TemporaryDirectory() as d, patch.object(pause_keep, "ROOT", Path(d) / "paused"), \
                patch.object(scene_strokes, "flat_color", lightless(scene_strokes.flat_color)), \
                patch.object(scene_strokes, "_flat_color_body", lightless(scene_strokes._flat_color_body)):
            result = pro_stop.draw(Rec(), "glasses", 7, (64, 96), Path(d) / "k",
                                   checks=LightCheck, prefer_quality=True, say=log.append, pause_key="light")
        # 下塗りでは求めない: 下塗りへ戻る直しも、検品の読み違いの扱いも起きない
        self.assertTrue(any("下塗りでは求めず" in m for m in log), log[-20:])
        self.assertFalse([m for m in log if "「下塗り」へ戻り" in m or "読み違い" in m])
        # 影・明暗・ハイライトの出口で求め、手本の明るさへ寄せて読めるようにする
        self.assertTrue(any("読めるようになりました" in m and "glasses" in m for m in log), log[-20:])
        self.assertFalse([f for f in result.get("left") or [] if "glasses" in str(f)], result.get("left"))
        self.assertFalse([m for m in log if "寄せきっても" in m])


if __name__ == "__main__":
    unittest.main()
