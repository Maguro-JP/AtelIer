"""頼んだ通りに描けたかを測る台（atelier/bench/adherence_bench.py）が、アプリの AI モード（模型を 1 つ選んで描く）と
同じ描く言葉と禁止ワードを模型に渡すかを見る。

改悪しない決まり（描く言葉を変える変更は、前の版と同じ頼み・同じ種で台を流して比べる）は、台が今の描く経路を通って
初めて効く。台が別の経路で描くと、学びの並べ替え（atelier/words/learning.py）や構図の言葉（atelier/ai/composition.py）を
変えた版を比べても差が出ず、下がった変更を見逃す。
"""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = "cagliostrolab/animagine-xl-4.0"   # タグで頼む模型
SENTENCE_REPO = "black-forest-labs/FLUX.2-klein-4B"   # 文で頼む模型（構図の言葉が文の形で渡る）
# 学びの並べ替え・構図の言葉・禁止ワードの 3 つが、どれも模型に渡る言葉を変える頼み（細かい指示ではないので AI モードの経路を通る）
TEXT = "帽子なしで迫力のある騎士が剣を持って城の前に立っている"
HARD = "castle"   # 学びの記録で、描かれにくいとするタグ（頼みの言葉では後ろの方にある）


class _Stop(Exception):
    """アプリの経路は、模型に言葉が渡ったところで止める（その先の検品は、この試験の見る所ではない）"""


class FakePainter:
    """模型を読まずに、Painter.paint に渡った描く言葉と禁止ワードを覚える"""
    sent: list = []
    stop = False

    def __init__(self, model=REPO, steps=24, size=(832, 1216), guidance=5.0):
        self.model, self.steps, self.size, self.guidance = model, steps, size, guidance
        self.avoid = ""

    def paint(self, prompt, seed, **kw):
        FakePainter.sent.append({"prompt": prompt, "negative": self.avoid, "seed": seed})
        if FakePainter.stop:
            raise _Stop()
        from PIL import Image
        return Image.new("RGB", (8, 8))


class _NoGlobalRandom:
    """台が種を決めずに学びの「使わない回」を選ぶと、前と後の比べが回ごとに揺れる。全体の乱数に触ったら落とす"""

    def random(self):
        raise AssertionError("台が全体の乱数で学びを使うかを選んでいます（種を決めた乱数を渡していません）")


class AdherenceBenchPath(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)
        # 描くたびに HARD が描かれなかった記録。学びを使う回は HARD を描く言葉の前に出す
        rows = [{"path": f"x{i}.png", "tags": ["knight", "sword", HARD], "model": REPO, "flaws": 0,
                 "missing": [HARD], "passed": False, "explored": False, "verdict": ""} for i in range(12)]
        (self.home / "draw_log.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
        env = mock.patch.dict(os.environ, {"ATELIER_HOME": str(self.home)})
        env.start()
        self.addCleanup(env.stop)
        self.addCleanup(self.tmp.cleanup)
        FakePainter.sent = []

    def _app(self, repo=REPO) -> dict:
        from atelier.ai.engine import Studio, Words
        FakePainter.stop = True
        studio = Studio(words=Words(Path("")), painter=FakePainter(repo), out=self.home / "app")
        with self.assertRaises(_Stop):
            studio.draw(TEXT, 7)
        return FakePainter.sent[-1]

    def _bench(self, texts, out: str, repo=REPO) -> list[dict]:
        from atelier.bench import adherence_bench as ab
        FakePainter.stop = False
        start = len(FakePainter.sent)
        with mock.patch("atelier.ai.engine.Painter", FakePainter), mock.patch.object(ab, "sentences", lambda: list(texts)):
            ab.draw(self.home / out, repo, 0, 1, 7)
        return FakePainter.sent[start:]

    def test_bench_sends_the_same_words_as_ai_mode(self):
        from atelier.words import learning
        # アプリは全体の乱数で学びを使わない回を選ぶので、この試験では毎回学びを使うようにして、両方を同じ条件にする
        for repo, comp in ((REPO, "from below"), (SENTENCE_REPO, "seen from a low angle")):
            with self.subTest(repo=repo), mock.patch.object(learning, "EXPLORE", 0.0):
                app = self._app(repo)
                bench = self._bench([TEXT], repo.replace("/", "_"), repo)[0]
                # 試験が空振りしていないこと: 構図の言葉と禁止ワードが、模型に渡る言葉を変えている
                # 学んだ記録では並べ替えない（頼みの言葉は書かれた順のまま渡す）。HARD は前に出ない
                self.assertIn(HARD, app["prompt"])
                self.assertFalse(app["prompt"].startswith(HARD + ","), app["prompt"])
                self.assertIn(comp, app["prompt"])                                      # 構図の言葉（模型の頼み方の形で）
                self.assertEqual(app["negative"], "hat")                                # 「帽子なし」の禁止ワード
                self.assertEqual((bench["prompt"], bench["negative"], bench["seed"]),
                                 (app["prompt"], app["negative"], app["seed"]))
                meta = json.loads((self.home / repo.replace("/", "_") / "00-s7.json").read_text(encoding="utf-8"))
                self.assertEqual((meta["prompt"], meta["negative"]), (app["prompt"], app["negative"]))

    def test_bench_draws_the_same_words_every_run(self):
        from atelier.bench import adherence_bench as ab
        from atelier.words import learning
        texts = ab.sentences()
        with mock.patch.object(learning, "random", _NoGlobalRandom()):
            first = self._bench(texts, "a")
            second = self._bench(texts, "b")
        self.assertEqual(len(first), len(texts))
        self.assertEqual([s["prompt"] for s in first], [s["prompt"] for s in second])
        # 学びを使ったか（使わない回か）を、絵ごとの記録に残す。前と後の差が学びの回の違いから来ていないかを見られるように
        metas = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((self.home / "a").glob("*-s7.json"))]
        self.assertEqual(len(metas), len(texts))
        self.assertTrue(all(isinstance(m.get("explored"), bool) for m in metas))
        # 台は学びの記録が読めなくても描き、読めなかった訳を記録に残す。全体の乱数に触った回もここに出る
        self.assertEqual([m.get("learn_error") for m in metas], [""] * len(texts))


if __name__ == "__main__":
    unittest.main()
