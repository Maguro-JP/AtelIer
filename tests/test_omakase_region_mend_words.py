"""おまかせ・お気に入り・選んだ模型 1 つの流れ（atelier/ai/omakase.py）の囲みの直しに渡す言葉。

囲みの直しに渡すのは、頼みの訳（と利用者が選んだ画風）だけにする。Pro モードの囲み（atelier/ai/phases.py）、
2 段の手の直し（atelier/ai/two_stage.fix_hands）、AI モードの直しの輪（Studio._fix_hands）と同じ決まり
（docs/knowledge/decisions.md の 2026-12-05 の 2 行）。決まった直しの言葉（five fingers など）を頼みの後ろに
足すと、利用者が書いていない言葉が模型に渡る。頼みの訳は消さない（囲みの中で頼みの服や持ち物が消えないように）。
"""
import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from PIL import Image

from atelier.ai import omakase
from atelier.models.catalog import ImageModel
from atelier.qc import hand_check as handcheck
from atelier.qc import original_qc as origqc

TEXT = "剣を持った騎士の女の子、夕暮れの城の前"


def model(repo, en):
    return ImageModel(repo, repo.upper(), "", "", 1.0, 20, 5.0, en=en, family="sdxl", score=70)


COMPOSE = model("c/compose", "anime illustration, strong prompt adherence")
HANDS = model("h/hands", "anime, good hands and anatomy")
FACES = model("f/faces", "anime, polished faces")


class FakeWords:
    def to_prompt(self, text, tags=True):
        return ("tags: " if tags else "sentence: ") + text


class RecordingPainter:
    """囲みの直し（絵全体ではない描き直し）に渡った言葉を覚える偽の描き手"""

    upscale = 1.5

    def __init__(self, repo, prompts):
        self.model, self.prompts, self.avoid, self.stop = repo, prompts, "", False

    def paint(self, prompt, seed, size=None, **kw):
        return Image.new("RGB", size or (64, 64), (200, 200, 200))

    def redraw(self, prompt, seed, image, mask, strength=0.5, **kw):
        if mask.getextrema() != (255, 255):   # 絵全体の描き直し（広げたあと）は囲みの直しではない
            self.prompts.append(prompt)
        return Image.new("RGB", image.size, (10, 10, 10))


class FakeStudio:
    REDRAW_TRIES, FIX_ROUNDS = 1, 1

    def __init__(self, out):
        self.words, self.painter, self.out = FakeWords(), RecordingPainter("x/now", []), out

    def _save(self, image, seed, meta):
        p = self.out / f"{seed}.png"
        image.save(p)
        p.with_suffix(".json").write_text(json.dumps(meta, ensure_ascii=False, default=str), encoding="utf-8")
        return p

    def _inspect(self, path, say):
        pass


ALL_KINDS = {"readable": True, "bad": ["指が 6 本", "顔の崩れ", "足の指", "髪の継ぎ目", "影の向き"],
             "regions": [([10, 10, 20, 20], "hand"), ([30, 10, 40, 20], "face"), ([10, 40, 20, 50], "foot"),
                         ([30, 40, 40, 50], "hair"), ([50, 50, 60, 60], "body")]}
OK = {"readable": True, "bad": [], "regions": []}


class OmakaseRegionMendWords(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"ATELIER_HOME": self.tmp.name})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def mend_prompts(self, style=""):
        prompts = []
        results = iter([ALL_KINDS, OK])
        omakase.draw(FakeStudio(Path(self.tmp.name)), TEXT, 1, lambda s: None, have=[COMPOSE, HANDS, FACES],
                     painter_for=lambda m: RecordingPainter(m.repo, prompts), check=lambda image, prompt: next(results),
                     size=(128, 192), style=style)
        return prompts

    def test_each_region_gets_the_request_translation_only(self):
        prompts = self.mend_prompts()
        self.assertEqual(len(prompts), 5, prompts)   # 手・顔・足・髪・人物の囲みを 1 回ずつ直した
        for p in prompts:
            self.assertEqual(p, "tags: " + TEXT)   # 頼みの訳をそのまま渡し、何も足さない

    def test_no_fixed_mend_words_are_added(self):
        fixed = list(handcheck.FIX_WORDS.values()) + list(origqc.FIX_WORDS.values())
        for p in self.mend_prompts():
            for words in fixed:
                for w in words.split(", "):
                    self.assertNotIn(w, p)   # five fingers・correct hand anatomy などを利用者の頼みに足さない

    def test_chosen_style_stays_with_the_request(self):
        # AI の欄で利用者が選んだ画風は頼みの一部として、構図と同じく囲みの直しにも渡す
        for p in self.mend_prompts(style="watercolor"):
            self.assertEqual(p, "tags: " + TEXT + ", watercolor")


if __name__ == "__main__":
    unittest.main()
