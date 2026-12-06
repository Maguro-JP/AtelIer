"""頼んだ通りに描けたかを測る台（atelier/bench/adherence_bench.py）が、アプリの Pro モード（工程に分けて描く）、
構図と仕上げを分けて描く形、絵の模型のおまかせでも、アプリと同じ入口（engine.Studio.draw）から描き、アプリと同じ言葉と
禁止ワードを模型に渡すかを見る。

改悪しない決まり（描く言葉・打ち消し・既定・検品に触る変更は、前の版と同じ頼み・同じ種で比べる）には、AI モードだけを
比べればよいという例外が無い。Pro モードの土台選び（atelier/ai/phases.py）や、2 段の仕上げのあとの手の直し
（atelier/ai/two_stage.py の fix_hands）を変えた版も比べられるように、台はその描き方でも描く。台が独自の経路で描くと、
その描き方を変えた版を比べても差が出ず、下がった変更を見逃す。
"""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = "cagliostrolab/animagine-xl-4.0"   # SDXL（タグで頼む）。Pro モードと 2 段の仕上げとおまかせで描く模型
COMPOSE = "black-forest-labs/FLUX.2-klein-4B"   # 文で頼む模型。2 段の構図を描く
# 「帽子なし」の禁止ワードと、意図の言葉（迫力）で足す構図の言葉が、どちらも模型に渡る言葉を変える頼み
TEXT = "帽子なしで迫力のある騎士が剣を持って城の前に立っている"


class FakePainter:
    """模型を読まずに、Painter.paint に渡った描く言葉と禁止ワードを覚える"""
    sent: list = []
    stop = False

    def __init__(self, model=REPO, steps=24, size=(832, 1216), guidance=5.0):
        self.model, self.steps, self.size, self.guidance = model, steps, size, guidance
        self.avoid = ""

    def paint(self, prompt, seed, **kw):
        FakePainter.sent.append({"prompt": prompt, "negative": self.avoid, "seed": seed})
        # 本物の Painter と同じく、模型を呼ぶ直前に渡した言葉を書く（atelier/files/sent.py。台はこの記録から渡った言葉を残す）
        from atelier.files import sent
        sent.record("描く", prompt, self.avoid)
        from PIL import Image
        return Image.new("RGB", (8, 8))

    def unload(self):
        pass


def _hands_ok(*a, **k):
    """描いたあとの手の検品（Studio._inspect）は、この試験の見る所ではない（検品の模型を取りに行かない）"""
    return {"readable": True, "bad": [], "hands": [], "feet": [], "faces": []}


class AdherenceBenchWays(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)
        env = mock.patch.dict(os.environ, {"ATELIER_HOME": str(self.home), "ATELIER_OUTPUT": str(self.home / "out")})
        env.start()
        self.addCleanup(env.stop)
        self.addCleanup(self.tmp.cleanup)
        hands = mock.patch("atelier.qc.hand_check.check", _hands_ok)
        hands.start()
        self.addCleanup(hands.stop)
        FakePainter.sent = []
        self.fetched = []

    def _app(self, setup) -> None:
        """アプリの窓と同じく、Studio の設定を変えてから Studio.draw で描く"""
        from atelier.ai.engine import Studio, Words
        studio = Studio(words=Words(Path("")), painter=FakePainter(REPO), out=self.home / "app")
        setup(studio)
        studio.draw(TEXT, 7)

    def _bench(self, way: str, compose: str = "") -> dict:
        from atelier.bench import adherence_bench as ab
        out = self.home / f"bench-{way}"
        with mock.patch("atelier.ai.engine.Painter", FakePainter), mock.patch.object(ab, "sentences", lambda texts="words": [TEXT]), \
                mock.patch.object(ab, "fetch", self.fetched.append):
            ab.draw(out, REPO, 0, 1, 7, way=way, compose=compose)
        self.assertTrue((out / "00-s7.png").exists(), f"{way}: 台が描いた絵を残していない")
        return json.loads((out / "00-s7.json").read_text(encoding="utf-8"))

    def test_pro_mode_reaches_the_phases_with_the_same_words(self):
        from atelier.ai import phases
        got = []

        left = ["線画: 手の指が 6 本"]

        def fake_phases(painter, prompt, seed, size, keep, **kw):
            got.append({"prompt": prompt, "negative": painter.avoid, "seed": seed, "size": size})
            # 工程は描き手で描く。最後の工程まで描いたが、囲みの中だけでは直らない崩れが残った回（完成ではない）
            return {"image": painter.paint(prompt, seed), "phases": [], "left": list(left), "checked": True, "complete": False,
                    "history": [], "total": 1, "plan": []}

        with mock.patch.object(phases, "draw", fake_phases):
            self._app(lambda s: setattr(s, "way", "phases"))   # 設定の「Pro モード」（atelier/app/settings.py の studio_way）
            meta = self._bench("pro")
        self.assertEqual(len(got), 2, "台が Pro モードの工程（phases.draw）を通っていない")
        # 試験が空振りしていないこと: 禁止ワードと構図の言葉が、工程に渡る言葉に入っている
        self.assertIn("hat", got[0]["negative"])
        self.assertIn("from below", got[0]["prompt"])
        self.assertEqual(got[1], got[0])
        self.assertEqual((meta["way"], meta["prompt"]), ("pro", got[0]["prompt"]))
        self.assertEqual(meta["negative"], got[1]["negative"], "記録の禁止ワードが、工程で模型に渡った物と違う")
        # 崩れが残った絵を、全部の工程が検品を通った絵と区別できる（C:91 全部の工程が終わるまで完了と出さない）
        self.assertIs(meta.get("complete"), False, "崩れが残った Pro モードの絵を、完成した絵と区別して記録していない")
        self.assertIs(meta.get("passed"), False)
        self.assertIs(meta.get("interim"), False)
        self.assertEqual(meta.get("left"), left)

    def test_two_stage_reaches_the_stages_with_the_same_words(self):
        from PIL import Image
        from atelier.ai import two_stage
        from atelier.models.catalog import image_model
        got = []

        def fake_stages(sentence, tags, seed, compose_model, render_model, size, keep, variant, say=print,
                        stopped=lambda: False, negative=""):
            keep.mkdir(parents=True, exist_ok=True)
            Image.new("RGB", (8, 8)).save(keep / "finish.png")
            got.append({"sentence": sentence, "tags": tags, "seed": seed, "compose": compose_model, "render": render_model,
                        "size": size, "variant": variant["name"], "negative": negative})
            return keep / "finish.png"

        have = [image_model(COMPOSE), image_model(REPO)]
        # 2 段の部品（約 2.9GB）は、Actions の機械には初めは無い。アプリは窓で「取る」を選ぶと fetch_two_parts を立てて描く裏で取り、
        # 台も同じく取ってから描く。部品を取らずに描くと、2 段で描けずに止まる（比べの絵が 1 枚も出来ない）
        parts = {"ready": False, "fetched": 0}

        def fetch_parts(say=print):
            parts["ready"], parts["fetched"] = True, parts["fetched"] + 1

        def two_way(studio):
            studio.way = "two"   # 設定の「構図と仕上げを分けて描く」
            studio.fetch_two_parts = True   # 部品を取るかの窓で「取る」を選んだ（atelier/app/window/ai_drawing.py）

        with mock.patch.object(two_stage, "run_stages", fake_stages), mock.patch.object(two_stage, "parts_ready", lambda: parts["ready"]), \
                mock.patch.object(two_stage, "fetch_parts", fetch_parts), \
                mock.patch.object(two_stage, "read_result", lambda keep, name: {"passed": True, "checked": True, "bad": [], "missing": []}), \
                mock.patch("atelier.ai.choose.installed_images", lambda: have):
            self._app(two_way)
            parts.update(ready=False, fetched=0)   # 台の回も、部品の無い機械から始める
            meta = self._bench("two", COMPOSE)
        self.assertEqual(parts["fetched"], 1, "台が 2 段の部品を取らずに描こうとしている")
        self.assertEqual(len(got), 2, "台が 2 段の構図と仕上げ（two_stage.run_stages）を通っていない")
        self.assertEqual((got[0]["compose"], got[0]["render"]), (COMPOSE, REPO))
        self.assertIn("hat", got[0]["negative"])
        self.assertEqual(got[1], got[0])
        # 2 段は別の処理で描くので、記録の禁止ワードは仕上げの処理に渡した物
        self.assertEqual(meta["negative"], got[1]["negative"], "記録の禁止ワードが、仕上げに渡した物と違う")
        # 2 段で描くには、構図の模型と仕上げの模型が手元にそろっている必要がある（アプリは手元の模型から選ぶ）
        self.assertEqual(sorted(self.fetched), sorted([REPO, COMPOSE]))
        self.assertEqual((meta["way"], meta["compose"]), ("two", COMPOSE))

    def test_omakase_paints_the_same_words(self):
        from atelier.ai import omakase
        from atelier.models.catalog import image_model
        have = [image_model(REPO)]
        no_flaws = lambda image, prompt: {"readable": True, "bad": [], "regions": [], "detail": [], "notes": []}   # noqa: E731
        with mock.patch.object(omakase, "_default_check", no_flaws), mock.patch("atelier.ai.choose.installed_images", lambda: have):
            self._app(lambda s: setattr(s, "image_auto", True))   # 絵の模型の「おまかせ」
            app = list(FakePainter.sent)
            FakePainter.sent = []
            meta = self._bench("omakase")
        bench = FakePainter.sent
        self.assertTrue(app, "アプリのおまかせが模型に描かせていない（試験の前提が崩れた）")
        self.assertIn("from below", app[0]["prompt"])   # 構図の言葉が入っている（試験が空振りしていない）
        self.assertEqual(bench, app)
        self.assertEqual(self.fetched, [REPO])
        self.assertEqual(meta["way"], "omakase")
        # 記録は模型に渡った言葉と禁止ワード（頼みの禁止ワードではない）。渡っていない物を渡ったと書かない
        self.assertEqual(meta["negative"], bench[0]["negative"], "記録の禁止ワードが、模型に渡った物と違う")
        self.assertEqual([(x["prompt"], x["negative"]) for x in meta["sent"]], [(x["prompt"], x["negative"]) for x in bench])

    def test_unknown_way_is_refused(self):
        """打ち間違えた描き方を AI モードとして黙って描くと、別の描き方を比べたつもりの表が出来る"""
        from atelier.bench import adherence_bench as ab
        with self.assertRaises(ValueError):
            ab.draw(self.home / "x", REPO, 0, 1, 7, way="phases")


if __name__ == "__main__":
    unittest.main()
