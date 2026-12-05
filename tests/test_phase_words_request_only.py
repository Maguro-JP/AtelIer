"""Pro モードで模型に渡す言葉は、頼みの訳だけにする（頼んでいない言葉を足さない・変えない・消さない）。

アタリ・線画・線の仕上げ・工程の直しで、頼みの訳の後ろに画材の言葉（鉛筆のラフ、ペン、Gペン、水彩）や
「white background」を足すと、「教室の女の子」と頼んでも白い背景の言葉が模型に渡り、頼んだ場所と食い違う。
鉛筆・ペン・Gペンの見た目は画素の処理（phase_tools の rough_from、ink_levels、weight_lines）で作り、言葉では作らない。
ここでは、偽の描き手が受け取った言葉を全部集め、頼みの訳に無い語が 1 つも無いことを見る。
"""
import os
import re
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

from atelier.ai import phase_tools as pt  # noqa: E402
from atelier.ai import phases  # noqa: E402
from tests.test_phases import Painter, checks, hand_only_checks  # noqa: E402

# 囲みの直し（手・足・顔）に渡す直す内容の言葉（FIX_WORDS）は別の件で扱うので、この試験では判定しない。
# ここで見るのは、その後ろや頼みの訳の後ろに、線の画材の言葉と背景の言葉が付かないことだけ
FIX_TOKENS = {t.strip() for w in phases.FIX_WORDS.values() for t in w.split(",") if t.strip()}


def tokens(words):
    """言葉を語ごとに分ける。描かれていない物を強める重み（(red scarf:1.3)）は外して元の語にする"""
    plain = re.sub(r"\(([^():]+):[0-9.]+\)", r"\1", words or "")
    return {t.strip() for t in plain.split(",") if t.strip()}


class WordsPainter(Painter):
    """模型に渡した言葉を、描く・描き重ねる・囲みの中を描き直すの全部で集める描き手"""

    def __init__(self):
        super().__init__()
        self.prompts = []

    def paint(self, prompt, seed, on_step=None, **kw):
        self.prompts.append(prompt)
        return super().paint(prompt, seed, on_step=on_step, **kw)

    def refine(self, prompt, seed, image, strength=0.5, on_step=None, on_preview=None):
        self.prompts.append(prompt)
        self.log.append(("refine", seed, strength))
        return image.copy()

    def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
        self.prompts.append(prompt)
        return super().redraw(prompt, seed, image, mask, on_step=on_step, **kw)


def draw_words(prompt, C):
    """phases.draw を偽の描き手で最後まで流し、模型に渡った言葉を全部返す"""
    painter = WordsPainter()
    with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
        got = phases.draw(painter, prompt, 5, (64, 96), Path(d) / "k", checks=C)
    return got, painter.prompts


class RequestOnlyWordsTest(unittest.TestCase):
    def assert_request_only(self, prompt, sent):
        self.assertTrue(sent)
        asked = tokens(prompt)
        for words in sent:
            self.assertEqual(tokens(words) - asked - FIX_TOKENS, set(), words)
            self.assertNotIn("white background", words)

    def test_place_request_gets_no_background_or_brush_words(self):
        """場所を頼んだ絵で、アタリ・線画にも white background や鉛筆・ペンの言葉が渡らない"""
        prompt = "1girl, classroom"
        got, sent = draw_words(prompt, hand_only_checks(bad_times=0))
        rows = {r["phase"]: r for r in got["phases"]}
        self.assertIn("アタリ", rows)
        self.assertIn("線画", rows)
        self.assert_request_only(prompt, sent)
        for name in ("アタリ", "線画"):
            for words in rows[name]["words"]:
                self.assertEqual(tokens(words) - tokens(prompt), set(), (name, words))   # 記録と知らせの言葉も頼みの訳だけ

    def test_line_art_finish_gets_no_gpen_words(self):
        """線画で終わる頼みの線の仕上げにも、Gペンの言葉を足さない（Gペンの強弱は画素の処理で付ける）"""
        prompt = "1girl, classroom, lineart"
        got, sent = draw_words(prompt, hand_only_checks(bad_times=0))
        rows = {r["phase"]: r for r in got["phases"]}
        self.assertIn("線の仕上げ", rows)
        self.assert_request_only(prompt, sent)
        self.assertEqual(rows["線の仕上げ"]["numbers"].get("brush"), "gpen")   # 工程の道具は Gペンのまま（言葉だけを外す）

    def test_medium_request_gets_no_medium_words(self):
        """画材を頼んだときも、その画材の決まり文句（水彩の質感の言葉など）を足さない。頼みの訳に画材の語はもう入っている"""
        prompt = "1girl, beach, watercolor"
        got, sent = draw_words(prompt, hand_only_checks(bad_times=0))
        self.assert_request_only(prompt, sent)
        rows = {r["phase"]: r for r in got["phases"]}
        self.assertEqual(rows["線画"]["numbers"].get("brush"), "watercolor")   # 頼んだ画材で描くこと自体は変えない

    def test_mends_get_no_line_words(self):
        """アタリの直し（工程の言葉で描き重ねる直しと、手の囲みの直し）にも、線の画材の言葉と背景の言葉を足さない"""
        prompt = "1girl, red scarf, on the beach"
        # 偽の検品は「何回目で通るか」の回数で組んである。サムネイルで形を全部確かめると崩れの回をサムネイルで使い切り、
        # アタリの直しの経路を通らない（tests/test_phases.py の setUpModule と同じ理由）。描く処理では切らない
        for C, item in ((checks(always_bad=True)[0], "骨組みの比"), (hand_only_checks(bad_times=2), "手")):
            with self.subTest(item=item), mock.patch.object(phases, "THUMB_SHAPE", False):
                got, sent = draw_words(prompt, C)
                mended = {m.get("item") for r in got["history"] if r["phase"] == "アタリ" for m in r.get("mends", [])}
                self.assertIn(item, mended, got["history"])   # 直しの経路を通っている
                self.assert_request_only(prompt, sent)


if __name__ == "__main__":
    unittest.main()
