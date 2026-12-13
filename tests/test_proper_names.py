"""固有名詞（キャラクター・作品・製品・建物の名前）が、訳を通っても絵の模型に渡す言葉に名前のまま残るか。

前は表に無い名前が読めなかった語になって落ち（東京タワーの夜景 → night）、言葉の模型があっても名前を一般の語に訳していた。
ここでは、表の名前・利用者が登録した名前・言葉の模型が名前と答えた語・ウェブで調べた名前のそれぞれで、
模型に渡す言葉に英語の名前が入ること、普通の語を名前にしないこと、ネットが無いときに黙らずに戻ることを見る。
見本の名前は広く知られた建物にする（atelier/words/proper_names.py の決まり）。
"""
import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from atelier.ai import engine
from atelier.words import dictionary as worddict
from atelier.words import proper_names, research


class FakeWords(engine.Words):
    """言葉の模型の偽物。問いの種類ごとに決めた答えを返し、受け取った文を残す"""

    def __init__(self, names=None, looks="", sentence=""):
        super().__init__(Path(""))
        self.names, self.looks, self.sentence, self.asked = names or {}, looks, sentence, []

    def ready(self):
        return True

    def ask(self, system, text, max_tokens=64, one_line=True):
        self.asked.append((system, text))
        if system == proper_names.ASK_NAME:
            return self.names.get(text, "no")
        if system == proper_names.ASK_LOOKS:
            return self.looks
        if system == engine.ASK_SENTENCE:
            return self.sentence
        if system == engine.ASK_EN_TAGS:
            return self.sentence.replace(" at ", ", ")
        return "none"


class ProperNames(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"ATELIER_HOME": self.tmp.name})
        self.env.start()
        worddict.set_option("research_web", False)   # 試験はネットに出ない（ウェブの経路は下で偽の相手を使う）
        proper_names._NOT_NAME.clear()
        research._DOWN.update(at=0.0, why="")

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_table_name_kept_without_words_model(self):
        """言葉の模型が無くても、表の名前は名前のまま渡り、読めなかった語に出ない（前は night だけだった）"""
        w = engine.Words(Path(""))
        for tags in (True, False):
            out = w.to_prompt("東京タワーの夜景", tags=tags)
            self.assertIn("Tokyo Tower", out)
            self.assertIn("night", out)
            self.assertNotIn("東京タワー", w.untranslated)
        self.assertTrue(w.to_prompt("富士山と桜").startswith("Mount Fuji"))

    def test_registered_name_wins_over_table(self):
        """利用者が登録した名前と見た目の説明を、表より先に使う"""
        worddict.set_name("東京タワー", "Tokyo Tower", "orange and white tower")
        out = engine.Words(Path("")).to_prompt("東京タワーの夜景")
        self.assertIn("orange and white tower", out)
        self.assertNotIn("red and white lattice steel tower", out)

    def test_words_model_name_and_looks_survive_translation(self):
        """言葉の模型が名前と答えた語は、英語の名前と見た目の説明を覚え、訳が名前を落としても渡す言葉に残る"""
        w = FakeWords(names={"ノートルダム大聖堂": "Notre-Dame de Paris"}, looks="gothic cathedral, twin bell towers, rose window",
                      sentence="a large church at sunset")
        studio = engine.Studio.__new__(engine.Studio)
        studio.words, studio.last_research = w, []
        lines = []
        studio.research_names("夕焼けのノートルダム大聖堂", lines.append)
        self.assertEqual(worddict.terms()["ノートルダム大聖堂"], "Notre-Dame de Paris, gothic cathedral, twin bell towers, rose window")
        for tags in (True, False):
            out = w.to_prompt("夕焼けのノートルダム大聖堂", tags=tags)
            self.assertIn("Notre-Dame de Paris", out)
        # 訳す文には日本語の名前ではなく英語の名前を渡す（模型が名前を言い換えないように）
        said = [t for s, t in w.asked if s == engine.ASK_SENTENCE]
        self.assertTrue(said and all("Notre-Dame de Paris" in t and "ノートルダム" not in t for t in said))
        # 進みの表示には調べた所だけを出し、模型に渡す言葉（見た目の説明）は出さない
        self.assertTrue(any("ノートルダム大聖堂" in x for x in lines))
        self.assertFalse(any("gothic" in x for x in lines))

    def test_common_word_is_not_made_a_name(self):
        """言葉の模型が普通の語と答えた語は覚えず、今までの訳に任せる"""
        w = FakeWords(names={})
        recs = proper_names.resolve("大観覧車のある公園", w, web=False)
        self.assertEqual(recs, [])
        self.assertNotIn("大観覧車", worddict.terms())

    def test_offline_falls_back_and_says_so(self):
        """ネットが無ければ調べ物を飛ばし、言葉の模型の知識に戻る。飛ばしたことを進みの表示に出す"""
        w = FakeWords(names={"ノートルダム大聖堂": "Notre-Dame de Paris"})
        lines = []
        with mock.patch.object(research, "_read", side_effect=research.Offline("つながりません（試験）")):
            recs = proper_names.resolve("ノートルダム大聖堂", w, lines.append, web=True)
        self.assertEqual(recs[0]["name"], "Notre-Dame de Paris")
        self.assertTrue(any("ネットで調べられませんでした" in x for x in lines))

    def test_web_lookup_keeps_material_outside_repository(self):
        """ウィキペディアで英語の名前・説明・絵を集め、利用者のデータの置き場に残す（言葉の模型が無くても名前は渡る）"""
        def api(lang, params, opener=None):
            if lang == "ja":
                return {"query": {"pages": [{"title": "ノートルダム大聖堂", "extract": "", "langlinks": [{"title": "Notre-Dame de Paris"}]}]}}
            return {"query": {"pages": [{"title": "Notre-Dame de Paris", "extract": "A medieval Catholic cathedral.",
                                         "thumbnail": {"source": "https://upload.example/notre.jpg"}}]}}
        with mock.patch.object(research, "_api", side_effect=api), mock.patch.object(research, "_read", return_value=b"\xff\xd8jpeg"):
            recs = proper_names.resolve("ノートルダム大聖堂", None, web=True)
        rec = recs[0]
        self.assertEqual(rec["name"], "Notre-Dame de Paris")
        self.assertTrue(Path(rec["image"]).is_file())
        self.assertTrue(Path(rec["image"]).resolve().is_relative_to(Path(self.tmp.name).resolve()))
        info = json.loads((Path(rec["folder"]) / "info.json").read_text(encoding="utf-8"))
        self.assertIn("medieval", info["extract"])
        self.assertIn("Notre-Dame de Paris", engine.Words(Path("")).to_prompt("ノートルダム大聖堂"))

    def test_reference_only_where_the_way_takes_it(self):
        """調べた絵は、工程に分けて描く流れ（参考画像を受け取らない）には渡さない"""
        studio = engine.Studio.__new__(engine.Studio)
        studio.last_research = [{"image": "x.jpg"}]
        studio.way = "phases"
        self.assertIsNone(studio.research_reference(None, None))
        studio.way = "auto"
        self.assertIsNone(studio.research_reference(object(), None))   # 利用者が付けた参考画像を先に使う

    def test_bench_requests_have_no_name_candidates(self):
        """頼んだ通りに描けたかを測る台の頼みでは名前の候補が出ない（前に伝わっていた言葉を変えない）"""
        from atelier.bench.adherence_bench import sentences
        self.assertEqual([t for t in sentences() if proper_names.candidates(t)], [])


if __name__ == "__main__":
    unittest.main()
