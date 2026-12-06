"""言葉の模型の生成を、進んでいる間は秒で切らず、進みが止まったときだけ止めることの試験。

利用者の決まり（回数・工程の数・秒では切らない。止めるのは、利用者が止めたとき、進みが止まったとき、
壊れそうなときだけ）を、言葉の模型の生成（Words.chat と Words.stream）で確かめる。
遅い機械では、進んでいる生成でも全体では何分もかかる。生成全体の秒で切ると、思考の模型の判断、
頼みの訳、チャットの返事が途中で失われる。固まった模型（進みが止まった模型）は止めて捨てる。
"""
import os
import sys
import time
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

QWEN = {"tokenizer.chat_template": "<|im_start|>{% if enable_thinking %}<think>{% endif %}"}


class WordsStallTest(unittest.TestCase):
    def setUp(self):
        from atelier.ai import engine
        self.engine = engine
        self.fake = types.ModuleType("llama_cpp")
        self.saved = sys.modules.get("llama_cpp")
        sys.modules["llama_cpp"] = self.fake
        engine._LOADED.clear()
        self.path = Path(__file__)

    def tearDown(self):
        self.engine._LOADED.clear()
        if self.saved is None:
            sys.modules.pop("llama_cpp", None)
        else:
            sys.modules["llama_cpp"] = self.saved

    def use(self, cls):
        self.fake.Llama = cls
        self.engine._LOADED.clear()

    def test_stream_keeps_going_while_fragments_arrive(self):
        """断片が届き続ける流れは、全体で何秒かかっても切らない。
        時計を偽にして、断片 1 つに 60 秒かかる遅い機械を作る。30 個で 1,800 秒になり、
        前の見切り（生成全体で 180〜900 秒）なら途中で切れていた長さ"""
        now = [10_000.0]

        class SlowStreamLlama:
            metadata = QWEN

            def __init__(self, **kw):
                pass

            def create_completion(self, prompt, **kw):
                def gen():
                    for i in range(30):
                        now[0] += 60.0   # 1 つの断片を作るのに 60 秒かかる機械
                        yield {"choices": [{"text": f"{i},"}]}
                return gen()
        self.use(SlowStreamLlama)
        from atelier.ai.engine import Words
        with mock.patch("time.monotonic", lambda: now[0]):
            out = list(Words(self.path).stream([{"role": "user", "content": "t"}], max_tokens=32))
        self.assertEqual(len(out), 30, "断片が届き続けているのに、途中で切った")
        self.assertIn(str(self.path), self.engine._LOADED, "進んでいた模型まで捨ててしまった")

    def test_stream_stops_when_fragments_stop(self):
        """断片が届いたあとに止まった流れは、止まった所から見て止め、模型を捨てる（一度進んだら見張りが外れる形にしない）"""
        class StallsAfterTwoLlama:
            metadata = QWEN

            def __init__(self, **kw):
                pass

            def create_completion(self, prompt, **kw):
                def gen():
                    yield {"choices": [{"text": "a"}]}
                    yield {"choices": [{"text": "b"}]}
                    time.sleep(10)   # ここで固まる
                    yield {"choices": [{"text": "late"}]}
                return gen()
        self.use(StallsAfterTwoLlama)
        from atelier.ai.engine import Words
        got = []
        started = time.monotonic()
        with mock.patch.object(self.engine, "GEN_STALL_SECONDS", 0.5):
            with self.assertRaises(TimeoutError):
                for piece in Words(self.path).stream([{"role": "user", "content": "t"}], max_tokens=32):
                    got.append(piece)
        self.assertEqual(got, ["a", "b"])
        self.assertLess(time.monotonic() - started, 5, "進みが止まったのに流れが返らなかった")
        self.assertNotIn(str(self.path), self.engine._LOADED, "固まった模型が残り、次回も同じ模型に触ってしまう")

    def test_chat_keeps_going_while_model_progresses(self):
        """模型の中の進み（llama_cpp の Llama.n_tokens。頼みを読む所は n_batch ごと、作る所は 1 トークンごとに変わる）
        が続いている間は、見張りの間より長くかかっても切らない"""
        class SlowButMovingLlama:
            metadata = QWEN

            def __init__(self, **kw):
                self.n_tokens = 0

            def create_completion(self, prompt, **kw):
                for _ in range(20):   # 0.1 秒ごとに 1 トークン、全体で 2 秒（見張りの間 0.5 秒の 4 倍）
                    time.sleep(0.1)
                    self.n_tokens += 1
                return {"choices": [{"text": "slow answer"}], "usage": {"completion_tokens": 20}}
        self.use(SlowButMovingLlama)
        from atelier.ai.engine import Words
        with mock.patch.object(self.engine, "GEN_STALL_SECONDS", 0.5):
            out = Words(self.path).chat([{"role": "user", "content": "t"}], max_tokens=32)
        self.assertEqual(out, "slow answer", "進んでいる生成を秒で切った")
        self.assertIn(str(self.path), self.engine._LOADED, "進んでいた模型まで捨ててしまった")

    def test_chat_stops_when_progress_stops(self):
        """少し進んだあとに止まった模型は、止まった所から見張りの間で止め、模型を捨てる"""
        class StallsAfterProgressLlama:
            metadata = QWEN

            def __init__(self, **kw):
                self.n_tokens = 0

            def create_completion(self, prompt, **kw):
                for _ in range(5):
                    time.sleep(0.1)
                    self.n_tokens += 1
                time.sleep(10)   # ここで固まる
                return {"choices": [{"text": "late"}], "usage": {"completion_tokens": 5}}
        self.use(StallsAfterProgressLlama)
        from atelier.ai.engine import Words
        started = time.monotonic()
        with mock.patch.object(self.engine, "GEN_STALL_SECONDS", 0.5):
            with self.assertRaises(TimeoutError):
                Words(self.path).chat([{"role": "user", "content": "t"}], max_tokens=32)
        self.assertLess(time.monotonic() - started, 5, "進みが止まったのに問いが返らなかった")
        self.assertNotIn(str(self.path), self.engine._LOADED, "固まった模型が残り、次回も同じ模型に触ってしまう")


if __name__ == "__main__":
    unittest.main()
