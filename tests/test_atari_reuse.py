"""アタリの使い回し: 同じ状態（土台・ラフ・アタリの組）への同じ検品を 2 度回さない（速さのための使い回し。検品の結果は変えない）。

- W1: 土台の手・足・顔は、状態が変わらない間（直しを採るまで）は 1 回だけ読み、サムネイルとアタリの確かめが使い回す。
  直しを採って状態が変わったら（set_state）、新しい土台を測り直す（古い結果で次の直しを始めない）
- W2: 土台の体の検品は、サムネイルで体の形を見たときの結果を、土台の計測（measure_base）が使い回す
- W3: 下描きは、直し終えたラフに 1 回だけ描き重ねる（候補を何枚も描いて土台との重なりで選ばない）

どれも「同じ絵・同じ頼み・同じタグ」のときだけ使い回し、違えば読み直す"""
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


def run_draw(C, painter, say=lambda m: None, **kw):
    with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
        return phases.draw(painter, PROMPT, 5, (64, 96), Path(d) / "k", say=say, checks=C, **kw)


class BaseHandsReuseTest(unittest.TestCase):
    def test_base_hands_read_once(self):
        """W1: 土台の手・足・顔は 1 回だけ読む。状態が変わらない間（直しを採るまで）は、サムネイルとアタリの確かめが同じ結果を使い回す"""
        C, seen = counting_checks()
        run_draw(C, Painter())
        self.assertTrue(seen["hands"])
        base = seen["hands"][0]   # 最初の hands は土台（サムネイルで描いた 1 枚）の計測
        self.assertEqual(sum(1 for im in seen["hands"] if im is base), 1, seen["hands"])

    def test_changed_state_is_remeasured(self):
        """W1 の絞り: アタリで直しを採って状態が変わったら、新しい土台を測り直す（古い計測で次の直しを始めない）。
        前の土台は測り直さない（同じ組は 1 回だけ）。手の崩れは土台の計測とサムネイルの確かめ（通し 1〜2 回目）だけで、直した土台では消える"""
        C, seen = counting_checks(hands_bad={1, 2})
        got = run_draw(C, Painter())
        fixed = [e for e in got["edits"] if e["item"] == "手"]
        self.assertTrue(fixed, got["edits"])   # 手の直しを採った（状態が変わった）
        first = seen["hands"][0]
        self.assertEqual(sum(1 for im in seen["hands"] if im is first), 1, seen["hands"])
        self.assertTrue(any(im is not first and im.size == first.size and not pt.line_like(im) for im in seen["hands"]),
                        "直した土台を測り直していない")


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


class DraftOnceTest(unittest.TestCase):
    def test_draft_is_one_refine_not_candidates(self):
        """W3: 下描きは、直し終えたラフに refine を 1 回だけ掛ける（候補を描いて選ばない。くじ引きになる）。
        前は最大 4 枚の候補を描き、土台の主役マスクとの重なりで 1 枚を選んでいた（前の W3 は候補ごとのマスクの作り直しを見ていた）"""
        C, _seen = counting_checks(hands_bad={2, 3, 4, 5})
        painter = RefinePainter()
        said = []
        at_log = []   # 知らせを出したときの描き手の記録の長さ（どの工程で描き重ねたかを分ける）
        calls = []
        real = ag.mask_overlap

        def recording(a, b, *args, **kw):
            calls.append((a, b))
            return real(a, b, *args, **kw)
        with mock.patch.object(ag, "mask_overlap", recording):
            run_draw(C, painter, say=lambda m: (said.append(m), at_log.append(len(painter.log))))
        drafts = [m for m in said if "下描きを描いています" in m]
        self.assertEqual(len(drafts), 1, drafts)
        self.assertEqual(calls, [])   # 候補どうしを土台との重なりで比べない
        line_at = next(k for k, m in enumerate(said) if m.startswith("工程 ") and "「線画" in m)
        self.assertLess(said.index(drafts[0]), line_at)   # 下描きはアタリの中（線画の前）
        # 下描きと線画のペンなぞりの強さの描き重ねは、下描き 1 回と線画 1 回の 2 回だけ（前は下描きの候補だけで最大 4 回）。
        # 数えるのは下塗りの前まで。ディテールの工程の描き重ね（頼みの言葉だけで 1 回、強さ SHINE）は下描きの候補ではない
        paint_at = next(at_log[k] for k, m in enumerate(said) if m.startswith("工程 ") and "「下塗り" in m)
        lines = [x for x in painter.log[:paint_at] if x[0] == "refine" and x[2] in (phases.REFINE,) + phases.DRAFT_STRENGTHS]
        self.assertEqual(len(lines), 2, painter.log)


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
