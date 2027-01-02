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
        research._DOWN.clear()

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

    def prompt(self, text):
        self.words = engine.Words(Path(""))
        return [t.strip() for t in self.words.to_prompt(text).split(",")]

    def test_names_reach_the_model_as_it_learned_them(self):
        """ネットも言葉の模型も無しで、名前が絵の模型の学んだ書き方と作品で、人数のすぐ後ろに渡る"""
        for text, head in (("初音ミクが渋谷で歌っている", ["1girl", "hatsune miku", "vocaloid"]),
                           ("鬼滅の刃の炭治郎", ["1boy", "kamado tanjirou", "kimetsu no yaiba"]),
                           ("まどか☆マギカのほむら", ["1girl", "akemi homura", "mahou shoujo madoka magica"]),
                           ("ルフィが笑っている", ["1boy", "monkey d. luffy", "one piece"]),
                           ("レム（リゼロ）", ["1girl", "rem (re:zero)"]),
                           ("エヴァのアスカ", ["1girl", "souryuu asuka langley", "neon genesis evangelion"]),
                           ("となりのトトロ", ["totoro", "tonari no totoro"])):
            with self.subTest(text=text):
                self.assertEqual(self.prompt(text)[:len(head)], head)
                self.assertEqual(self.words.untranslated, [])

    def test_a_name_is_not_broken_into_other_things(self):
        """名前の中のかけらを別の物に訳さない（前は ドラゴンボールの悟空 → dragon, sky、ワンピースのナミ → dress）"""
        got = self.prompt("ドラゴンボールの悟空")
        self.assertIn("son goku", got)
        self.assertFalse({"dragon", "sky"} & set(got), got)
        self.assertIn("nami (one piece)", self.prompt("ワンピースのナミ"))

    def test_common_words_keep_their_meaning(self):
        """名前と同じ書き方の普通の語は、普通の語のまま訳す"""
        self.assertEqual(self.prompt("赤いワンピースの少女が桜の下で笑っている"), ["red dress", "1girl", "cherry blossoms", "smile"])
        for text in ("先生と生徒", "ミニスカートの女性", "雨と時雨", "静かに描いて", "レイヤー", "パステルで描いた花"):
            with self.subTest(text=text):
                from atelier.words.japanese_terms import _spans, names_read
                self.assertEqual(names_read(_spans(text)[0]), [])

    def test_the_request_wins_over_the_usual_looks(self):
        """頼みに書いた髪の色と服を、名前のいつもの見た目で消さない。2 人のときは見た目を混ぜない"""
        black = self.prompt("黒髪の初音ミク")
        self.assertIn("black hair", black)
        self.assertNotIn("aqua hair", black)
        dressed = self.prompt("綾波レイが赤いドレスを着ている")
        self.assertIn("red dress", dressed)
        self.assertNotIn("plugsuit", dressed)
        self.assertEqual(self.prompt("初音ミクと鏡音リン")[:3], ["2girls", "hatsune miku", "kagamine rin"])
        self.assertFalse([t for t in self.prompt("初音ミクと鏡音リン") if "hair" in t])
        self.assertEqual(self.prompt("初音ミクと少年")[:2], ["1girl", "1boy"])

    def test_a_denied_name_is_only_the_name(self):
        """描かない名前は名前だけを渡す（見た目まで渡すと、ほかの人の髪の色まで描かれなくなる）"""
        self.assertEqual(self.prompt("初音ミクなし、海"), ["ocean"])
        self.assertEqual(self.words.negative, ["hatsune miku"])

    def test_words_that_were_dropped_or_split_now_arrive(self):
        """表に無い物・色・合成語が、落ちたり別の物になったりせずに渡る"""
        for text, want, never in (("鳥居の前", "torii", "bird"), ("赤い風船", "red balloon", "wind"), ("青い車", "blue car", "car"),
                                  ("夜空の花火", "fireworks", "flower"), ("白い馬", "white horse", "white theme"), ("眼鏡の男", "1boy", ""),
                                  ("浮世絵風の富士山", "Mount Fuji", "wind"), ("白黒の猫", "cat", "black cat")):
            with self.subTest(text=text):
                got = self.prompt(text)
                self.assertIn(want, got)
                self.assertNotIn(never, got)

    def test_a_wrong_reading_remembered_before_is_replaced(self):
        """前の版が調べて覚えた誤った読み（登場人物の一覧の記事の題）を使い続けない。利用者が付けた読みは残す"""
        worddict.set_term("五条悟", "List of Jujutsu Kaisen characters", source="name")
        self.assertIn("gojou satoru", self.prompt("五条悟"))
        worddict.set_term("五条悟", "my own name", source="user")
        self.assertIn("my own name", self.prompt("五条悟"))

    def test_lookup_refuses_an_article_about_something_else(self):
        """転送の先の一覧の記事と、検索で出た関係の無い記事を、名前として渡さない"""
        def listing(lang, params, opener=None):
            return {"query": {"pages": [{"title": "呪術廻戦の登場人物", "langlinks": [{"title": "List of Jujutsu Kaisen characters"}]}]}}
        with mock.patch.object(research, "_api", side_effect=listing):
            self.assertIsNone(research.lookup("大観覧車"))

    def test_trained_name_is_looked_up_before_the_encyclopedia(self):
        """辞書に無い名前は、絵の模型が学んだ名前の一覧を先に調べる。似ているだけの名前は使わない"""
        def site(url, opener=None):
            if "related_tag" in url:
                return json.dumps({"related_tags": [{"tag": {"name": "some_work"}}]}).encode()
            return json.dumps([{"title": "near_miss", "other_names": ["大観覧車だんご"], "tag": {"category": 4, "post_count": 900}},
                               {"title": "ferris_(some_work)", "other_names": ["大観覧車"], "tag": {"category": 4, "post_count": 60}}]).encode()
        with mock.patch.object(research, "_get", side_effect=site):
            proper_names.resolve("大観覧車", None, web=True)
        self.assertEqual(worddict.terms()["大観覧車"], "ferris (some work), some work")

    def test_one_site_down_does_not_stop_the_other(self):
        """ウィキペディアが混み合って断っても、名前の一覧は引く"""
        research._DOWN["ja.wikipedia.org"] = (__import__("time").monotonic(), "429")
        with mock.patch.object(research, "_read", return_value=b"[]") as read:
            self.assertIsNone(research.trained_tag("大観覧車"))
        self.assertTrue(read.called)

    def test_the_language_model_adds_nothing_to_a_request_that_was_read(self):
        """読めた頼みに、言葉の模型が思いついた髪の色・場所・服を足さない。訳せない語が残ったときも、名前の見た目と食い違う語は足さない"""
        plain = self.prompt("初音ミクが渋谷で歌っている")
        w = FakeWords(sentence="1girl, blonde hair, city, dress")
        self.assertEqual(w.to_prompt("初音ミクが渋谷で歌っている").split(", "), plain)
        w = FakeWords(sentence="2girls, blonde hair, clipboard")
        with mock.patch.object(w, "_word", return_value=None):
            got = w.to_prompt("初音ミクが回覧板を持つ").split(", ")
        self.assertIn("clipboard", got)
        self.assertFalse({"blonde hair", "2girls"} & set(got), got)

    def test_the_book_is_read_once_even_when_two_threads_ask(self):
        """画面の糸と描く糸が同時に初めて引いても、辞書を読むのは 1 回（2 つで読むと画面が止まった）"""
        import threading
        import time
        from atelier.words import name_tags
        made = []

        def slow(lines):
            made.append(1)
            time.sleep(0.2)
            return mock.Mock()
        name_tags._load.cache_clear()
        self.addCleanup(name_tags._load.cache_clear)
        with mock.patch.object(name_tags, "Book", side_effect=slow):
            both = [threading.Thread(target=name_tags.book) for _ in range(2)]
            for t in both:
                t.start()
            for t in both:
                t.join()
        self.assertEqual(len(made), 1)

    def test_a_named_character_keeps_their_own_clothes(self):
        """名前を頼んだ人の服は「頼んでいない物」に数えない。持ち物と、頼みに服があるときの別の服は数える"""
        from atelier.qc.request_check import own_clothes
        self.assertTrue(own_clothes("1girl, hatsune miku, vocaloid", "pleated skirt"))
        self.assertFalse(own_clothes("1girl, hatsune miku, vocaloid", "sword"))
        self.assertFalse(own_clothes("1girl, hatsune miku, red dress", "jacket"))
        self.assertFalse(own_clothes("1girl, smile", "jacket"))


if __name__ == "__main__":
    unittest.main()
