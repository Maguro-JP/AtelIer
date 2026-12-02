"""アタリの使い回し: 同じ土台の絵への同じ検品を 2 度回さない（速さのための使い回し。検品の結果は変えない）。

- W1: 土台の手・足・顔は、土台を描いたときの確かめ（base_parts）が読んだ結果を、アタリの確かめが使い回す。
  使い回すのは土台の計測に崩れが無かったときだけ。崩れのある計測は直しの起点なので、従来どおり測り直す
- W2: 土台の体の検品は、サムネイルで体の形を見たときの結果を、土台の計測（measure_base）が使い回す
- W3: 候補選びの土台との重なりは、土台の主役マスクを候補の数だけ作り直さず、1 回作って使い回す

どれも「同じ絵・同じ頼み・同じタグ」のときだけ使い回し、違えば従来どおり読み直す"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT / ".cache" / "simple" / "lib"))
sys.path.insert(0, str(ROOT))

from atelier.ai import atari_guides as ag  # noqa: E402
from atelier.ai import phase_tools as pt  # noqa: E402
from atelier.ai import phases  # noqa: E402
from tests.test_phases import CLEAN_HAND, HAND, Painter, figure  # noqa: E402

PROMPT = "1girl, red scarf"
POINTS = {"left_eye": (0.45, 0.15), "right_eye": (0.55, 0.15), "nose": (0.5, 0.18),
          "left_ear": (0.4, 0.15), "right_ear": (0.6, 0.15),
          "left_shoulder": (0.4, 0.27), "right_shoulder": (0.6, 0.27)}


def counting_checks(hands_bad=()):
    """呼び出しを数える偽の検品。全部合格。hands_bad に入れた通し番号の hands だけ手の崩れを返す"""
    seen = {"request": [], "body": [], "hands": [], "pose": [], "points": []}

    class C:
        @staticmethod
        def request(image, prompt):
            seen["request"].append(image)
            return {"readable": True, "missing": [], "extra": [], "people": [], "body": [],
                    "read": ["1girl", "red scarf"]}

        @staticmethod
        def body(image, prompt, tags=None):
            seen["body"].append(image)
            return {"readable": True, "bad": [], "avoid": []}

        @staticmethod
        def points(image):
            seen["points"].append(image)
            w, h = image.size
            return {"readable": True, "points": {k: (w * x, h * y) for k, (x, y) in POINTS.items()}}

        @staticmethod
        def pose(image):
            seen["pose"].append(image)
            return {"readable": True, "bad": [], "map": image}

        @staticmethod
        def hands(image, prompt):
            seen["hands"].append(image)
            bad = hands_bad == "all" or len(seen["hands"]) in hands_bad
            return dict(HAND) if bad else dict(CLEAN_HAND)

    return C, seen


def run_draw(C, painter):
    with TemporaryDirectory() as d, mock.patch.object(phases, "THUMB_SHAPE", True), \
            mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
        return phases.draw(painter, PROMPT, 5, (64, 96), Path(d) / "k", say=lambda m: None, checks=C)


class BaseHandsReuseTest(unittest.TestCase):
    def test_base_hands_read_once(self):
        """W1: 土台の手・足・顔は 1 回だけ読む。アタリの確かめ（と線画での再確かめ）は、
        土台と同じ構図の間は base_parts の結果を使い回す"""
        C, seen = counting_checks()
        run_draw(C, Painter())
        self.assertTrue(seen["hands"])
        base = seen["hands"][0]   # 最初の hands は土台の確かめ（base_parts）
        self.assertEqual(sum(1 for im in seen["hands"] if im is base), 1, seen["hands"])

    def test_flawed_base_hands_are_remeasured(self):
        """W1 の絞り: 土台の計測に崩れがあったら使い回さない。アタリの確かめは従来どおり土台を測り直す
        （崩れのある計測は直しの起点。使い回して古い結果で直し始めない）。
        手はずっと崩れている物差しにし、残った土台が base_parts とアタリの確かめの 2 回測られることを見る"""
        from collections import Counter
        C, seen = counting_checks(hands_bad="all")
        run_draw(C, Painter())
        self.assertTrue(seen["hands"])
        per_image = Counter(id(im) for im in seen["hands"])
        self.assertGreaterEqual(max(per_image.values()), 2, seen["hands"])


class BaseBodyReuseTest(unittest.TestCase):
    def test_base_body_not_remeasured_by_measure_base(self):
        """W2: 土台の体の検品は、体の形を見たとき（body_shape）の 1 回だけ。サムネイルの確かめ（m_thumbs）と
        土台の計測（measure_base）は、同じ絵・同じタグの結果を使い回し、読み直さない（0.1.93 の使い回しで 2 回目も消えた）"""
        C, seen = counting_checks()
        run_draw(C, Painter())
        self.assertTrue(seen["body"])
        base = seen["body"][0]   # 最初の body は土台の体の形（body_shape）
        self.assertEqual(sum(1 for im in seen["body"] if im is base), 1, seen["body"])


class RefinePainter(Painter):
    """描き重ねができる描き手。候補は全部同じ絵（重さが並ぶので、土台との重なりで順位が決まる）"""

    def refine(self, prompt, seed, image, strength=0.5, on_step=None, on_preview=None):
        self.log.append(("refine", seed, strength))
        return image.copy()


class DraftMaskReuseTest(unittest.TestCase):
    def test_base_mask_made_once_for_all_candidates(self):
        """W3: 候補選びで土台の主役マスクを候補ごとに作り直さない。mask_overlap へ同じマスクを渡す。
        ふるいの hands は候補 4 枚の計測（通し 2〜5 回目）だけ崩れを返し、重さが並ぶようにする"""
        C, _seen = counting_checks(hands_bad={2, 3, 4, 5})
        calls = []
        real = ag.mask_overlap

        def recording(a, b, *args, **kw):
            calls.append((a, b, args))
            return real(a, b, *args, **kw)

        with mock.patch.object(ag, "mask_overlap", recording):
            run_draw(C, RefinePainter())
        self.assertGreaterEqual(len(calls), 3, calls)   # 最初の候補 + 描き足した候補で、重なりを比べている
        for _a, _b, args in calls:
            self.assertEqual(len(args), 1, calls)   # 土台マスクを渡している
            self.assertIs(args[0], calls[0][2][0])   # 全部同じ 1 枚のマスク


class MaskOverlapTest(unittest.TestCase):
    def test_precomputed_base_mask_not_recomputed(self):
        """mask_overlap に土台マスクを渡すと、土台側は作り直さず、2 引数のときと同じ値を返す"""
        base, cand = figure((64, 96)), figure((64, 96))
        base_mask = pt.subject_mask(base)
        with mock.patch.object(pt, "subject_mask", wraps=pt.subject_mask) as sm:
            got = ag.mask_overlap(cand, base, base_mask)
        self.assertEqual(sm.call_count, 1)   # 候補の分だけ
        self.assertEqual(got, ag.mask_overlap(cand, base))


if __name__ == "__main__":
    unittest.main()
