"""進み具合の欄・状態の帯・会話・ツールチップに、元の絵を写しているように読める言葉（なぞる・トレース・下絵など）を出さない。

Plus の段の内部の名前（「下絵なぞり・線画」「修正後なぞり・補修」「生成した下敷き」）は、窓・記録が段を見分けるのに使うので
変えない。見せるときだけ atelier/ai/plus_pipeline.py の stage_label で人の絵描きの工程の言葉に直す。
ここでは、見せる文に語が出ないことと、内部の名前で決まる印（presentation_only）が前と同じに付くことを見る。
"""
import ast
import re
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
WORDS = ("なぞ", "トレース", "下絵", "下敷き", "写す", "写して", "透過で")


def leaked(text: str) -> list[str]:
    return [w for w in WORDS if w in str(text)]


def said_literals(path: Path):
    """say(...) と .say(...) に渡す文字列（f 文字列の地の文を含む）を (行, 文) で返す"""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not node.args:
            continue
        f = node.func
        name = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else ""
        if name != "say":
            continue
        for part in ast.walk(node.args[0]):
            if isinstance(part, ast.Constant) and isinstance(part.value, str):
                yield node.lineno, part.value


class ProgressWordsTest(unittest.TestCase):
    def test_said_text_has_no_tracing_words(self):
        bad = []
        for folder in ("atelier/ai", "atelier/app", "atelier/panels", "atelier/ui"):
            for path in sorted((ROOT / folder).rglob("*.py")):
                for line, text in said_literals(path):
                    if leaked(text):
                        bad.append(f"{path.relative_to(ROOT)}:{line}: {text}")
        self.assertEqual(bad, [])

    def test_phase_descriptions_have_no_tracing_words(self):
        from atelier.ai.phases import PHASES
        self.assertEqual([row[:2] for row in PHASES if leaked(row[1])], [])
        # 線画だけの頼みで差し替える説明（phases.py の中の 1 行）も見る
        src = (ROOT / "atelier/ai/phases.py").read_text(encoding="utf-8")
        for m in re.finditer(r'\("線画", "([^"]*)"\)', src):
            self.assertEqual(leaked(m.group(1)), [], m.group(1))

    def test_plus_way_texts_have_no_tracing_words(self):
        """描き方の選び（窓・設定・ツアー）の Plus の説明。保存値の PLUS（設定の互換のため変えない）は見せない"""
        from atelier.app import settings
        tip = next(f[5] for f in settings.FIELDS if f[0] == "draw_way")
        self.assertEqual(leaked(tip), [], tip)
        for rel in ("atelier/app/main_window.py", "atelier/app/settings.py", "atelier/ui/tours.py"):
            for n, line in enumerate((ROOT / rel).read_text(encoding="utf-8").splitlines(), 1):
                if "Plus" in line and not line.startswith("PLUS = "):
                    self.assertEqual(leaked(line), [], f"{rel}:{n}: {line.strip()}")

    def test_the_window_never_says_it_redraws_behind(self):
        """B-757: 「裏で描き直しています」「採りません」「やり直します」のような作る側の都合を、進み具合の欄に出さない"""
        from tests.test_editing import app
        app()
        from atelier.ai.phases import BEHIND_NOTE
        from atelier.panels.activity_panel import ActivityPanel
        from atelier.ui.phase_display import ASKED, REDO
        texts = [t for path in sorted((ROOT / "atelier/ai").rglob("*.py")) for _line, t in said_literals(path)]
        told = [t for t in texts if REDO.search(t) and not any(a in t for a in ASKED)]
        self.assertGreater(len(told), 20)
        for quiet in (False, True):
            panel = ActivityPanel()
            self.addCleanup(panel.progress_view.close)
            panel.begin("女の子", "Pro")
            panel.quiet = quiet
            panel.status("工程 4/11「線画」: 線を引いています")
            for t in [*told, BEHIND_NOTE + "元の絵の手 1 か所の 2/4 回目、強さ 0.5（3/20）"]:
                panel.status(t)
                panel._show_time()
                for shown in (panel.detail.text(), panel.state.text(), panel.alive.text(), panel.progress_view.toolTip()):
                    self.assertIsNone(re.search(r"裏|描き直|やり直|採りません|採用しません", shown), (t, shown))
        panel.status("赤ペンで囲んだ所の中だけを直します（利用者が選びました）")
        self.assertIn("赤ペン", panel.detail.text())

    def test_mending_the_source_never_reaches_the_screen(self):
        """元の絵の直しは筆の仕事ではない。「手を描いています（3/20）」も、残りの時間も、画面のどこにも出さない"""
        from tests.test_editing import app
        app()
        from atelier.ai.phases import BEHIND_NOTE
        from atelier.panels.activity_panel import ActivityPanel
        from atelier.ui.phase_display import plain
        panel = ActivityPanel()
        self.addCleanup(panel.progress_view.close)
        panel.begin("女の子", "Pro")
        panel.status("工程 4/11「線画」: 線を引いています")
        seen = (panel.detail.text(), panel.state.text(), panel.bar.value())
        for step in range(1, 21):
            panel.status(f"描いています（{step}/20）", step, 20) if step > 1 else None
            panel.status(f"{BEHIND_NOTE}元の絵の手 1 か所の 2/4 回目、強さ 0.5（{step}/20）", step, 20)
            self.assertEqual(seen, (panel.detail.text(), panel.state.text(), panel.bar.value()))
            self.assertNotIn("残り", panel.time.text() + panel.alive.text())
        panel.status("線を足しています")   # 筆の仕事の知らせは、また出す
        self.assertEqual("線を足しています", panel.detail.text())
        self.assertEqual(plain("そのまま: メモリが足りません。小さい大きさで描きます", "前"), "そのまま: メモリが足りません。小さい大きさで描きます")

    def test_stage_label(self):
        from atelier.ai.plus_pipeline import PLUS_STAGE, stage_label
        self.assertEqual(stage_label(PLUS_STAGE + "線画"), "線画")
        self.assertEqual(stage_label("修正後なぞり・補修"), "補修")
        self.assertEqual(stage_label("生成した下敷き"), "構想")
        self.assertEqual(stage_label("仕上がりの確認"), "仕上がりの確認")
        self.assertEqual(stage_label(None), "")

    def test_plus_run_shows_no_tracing_words_and_keeps_internal_names(self):
        from tests.test_plus_pipeline import Painter
        from atelier.ai import plus_pipeline
        from atelier.ai.plus_pipeline import Defect, Inspection, HandObservation, stage_label
        from atelier.ui.phase_display import FIX_LINE, quiet
        p = Painter()
        unedited = p.base.getpixel((60, 66))

        def check(im, _prompt):   # 手の崩れを 1 度見つけて直させ、「修正後なぞり・補修」の段まで通す
            if im.getpixel((60, 66)) == unedited:
                return Inspection((Defect("hand", "hand regions", (47, 50, 79, 89)),))
            return Inspection(hands=(HandObservation((47, 50, 79, 89), True),))

        def trace(im, _stop):
            for kind, tool in (("アタリ", "pencil"), ("線画", "pen"), ("清書", "pen")):
                yield im, [{"tool": "pen", "what": "test", "points": [(10, 30, .5), (40, 43, .6)]}], kind, tool

        said = []
        with TemporaryDirectory() as folder:
            r = plus_pipeline.run_processing(p, "ink drawing", 1, p.base.size, Path(folder), say=said.append,
                                             on_stage=None, trace=trace, be_inspected=check)
        names = [row["phase"] for row in r["phases"]]
        # 内部の名前と、それで決まる印は前のまま
        self.assertEqual(names[0], "生成した下敷き")
        self.assertIn("下絵なぞり・線画", names)
        self.assertIn("修正後なぞり・補修", names)
        for row in r["phases"]:
            self.assertEqual(row["presentation_only"], row["phase"].startswith(("下絵なぞり", "修正後なぞり")), row["phase"])
        self.assertTrue(any(row["presentation_only"] for row in r["phases"]))
        # 見せる文には出ない。見出しは見せる名前で出る
        self.assertEqual([m for m in said if leaked(m)], [])
        self.assertTrue(any("「線画」" in m for m in said), said)
        self.assertTrue(any("「構想」" in m for m in said), said)
        self.assertEqual([stage_label(n) for n in names if leaked(stage_label(n))], [])
        # 直しの段の短い 1 行も見せる名前で出す（判定は内部の名前でも見せる名前でも同じ）
        self.assertEqual(quiet("修正後なぞり・補修", "", True), f"{FIX_LINE}（補修）")
        self.assertEqual(quiet("補修", "", True), f"{FIX_LINE}（補修）")


class ProgressWordsWindowTest(unittest.TestCase):
    def test_status_bar_during_plus_playback_uses_shown_name(self):
        from atelier.ui.popup import ProgressPopup
        bar = []

        class Bar:
            def showMessage(self, text, *_):
                bar.append(text)

        class Win:
            def statusBar(self):
                return Bar()

        class Fake:
            anim = pulse = type("T", (), {"stop": lambda self: None})()
            w = Win()

            def hide(self):
                pass

            def heading(self):
                return "工程 4/14"

        ProgressPopup.keep_canvas_visible(Fake(), "下絵なぞり・線画")
        self.assertEqual(bar, ["工程 4/14  |  線画"])


if __name__ == "__main__":
    unittest.main()
