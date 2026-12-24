"""Pro の最終検品・保留・再開の抜け（#402、#408、#456、#457、#467）。

- #402: 色鉛筆のアタリの線が作れない回は、アタリを済んだことにせず残った崩れに数え、作れたときだけアタリのレイヤーに載せる
- #408: 土台と最後の絵を比べられなかっただけの回も、最終検品の保留を残し、最後の検品から続けられる
- #456: 最終検品の欠陥の持ち主が清書・アタリなら、そのレイヤーだけを描き直す（塗った絵はそのまま）
- #457: 最終検品は、線のレイヤー（アタリ・線画・清書）の欠け・大きさの違いを完成と区別する
- #467: 工程の出口（工程の絵とレイヤーの保存）で落ちても、その工程の出口から再開できる"""
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from PIL import Image

from atelier.ai import atari_strokes, phase_dirt, phases, phase_tools as pt
from atelier.files import pause_keep
from tests.test_phase_tools import Clean, Rec

P = "1girl, manga, red scarf"


def judge_frame():
    """呼び出しの並びの中の、最終検品（phases.draw の judge）の枠。無ければ None"""
    f = sys._getframe(1)
    while f is not None:
        if f.f_code.co_name == "judge":
            return f
        f = f.f_back
    return None


class ProFinalHoldTest(TestCase):
    def run_draw(self, checks=Clean, line_check=None, resume=False, work=None, key="hold", painter=None):
        said = []
        work = work or self.work
        patches = [patch.object(pause_keep, "ROOT", Path(work) / "paused"),
                   patch.object(phase_dirt, "admit", side_effect=lambda before, after, **_: (after, [], {}))]
        if line_check is not None:
            patches.append(patch.object(pt, "lines", side_effect=line_check))
        for p in patches:
            p.start()
        try:
            got = phases.draw(painter or Rec(), P, 7, (64, 96), Path(work) / "work", say=said.append, checks=checks,
                              prefer_quality=True, pause_key=key, resume=resume)
        finally:
            for p in patches:
                p.stop()
        return got, said

    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.work = self.tmp.name
        self.addCleanup(self.tmp.cleanup)

    def in_judge(self, change):
        """最終検品（judge）の中で、絵を測る前に st を change(st) で変える。検品の結果は同じ絵で覚えて使い回されるので、
        judge が毎回呼ぶゴミの数え（pt.dust）の所で変える"""
        real = pt.dust

        def dust(img, *a, **kw):
            f = judge_frame()
            if f is not None:
                change(f.f_locals["st"])
            return real(img, *a, **kw)
        return patch.object(pt, "dust", side_effect=dust)

    def test_comparison_unreadable_keeps_a_final_hold(self):
        """#408: 土台の崩れの重さが読めず、土台と最後の絵を比べられない。未完成のまま、最終検品の保留と再開の鍵が残る"""
        def unreadable(st):
            if st.get("base"):
                st["base"] = {**st["base"], "severity": None}

        with self.in_judge(unreadable):
            got, _said = self.run_draw()
        self.assertFalse(got["complete"])
        self.assertIn("土台と最後の絵を検品で比較できなかった", got["left"])
        self.assertTrue((got["asked"] or {}).get("terminal_review"), got["asked"])
        with patch.object(pause_keep, "ROOT", Path(self.work) / "paused"):
            state = pause_keep.state("hold")
        self.assertIsNotNone(state, "再開の鍵が消えた")
        self.assertEqual(state["asked"]["item"], "最終検品")

    def test_missing_or_resized_layer_is_not_complete(self):
        """#457: 清書のレイヤーが無い・大きさが違う回を、完成と区別する"""
        for how, word in (("pop", "清書のレイヤーが無い"), ("resize", "清書のレイヤーの大きさが最後の絵と違う")):
            def broken(st, how=how):
                layers = st["layers"]
                if how == "pop":
                    layers.pop("清書", None)
                elif layers.get("清書") is not None:
                    layers["清書"] = layers["清書"].resize((32, 48))

            with self.subTest(how=how), self.in_judge(broken):
                got, _said = self.run_draw(key=f"layer-{how}")
                self.assertFalse(got["complete"])
                self.assertTrue(any(f.startswith(word) for f in got["left"]), got["left"])

    def test_layers_present_add_no_layer_flaw(self):
        """#457: レイヤーがそろっていれば、レイヤーの崩れは出さない"""
        got, _said = self.run_draw()
        self.assertFalse([f for f in got["left"] if "のレイヤー" in f], got["left"])

    def test_clean_line_flaw_redraws_only_the_clean_layer(self):
        """#456: 外の輪郭の切れ（持ち主は清書）は、清書のレイヤーだけを描き直す。仕上げまで塗った絵は入口の絵へ戻さない"""
        stuck = lambda im: {"readable": True, "gap": .90, "max_gap": .90}   # noqa: E731
        with patch.object(pt, "restore_missing_lines", side_effect=lambda _l, after: (after, 0)):
            got, said = self.run_draw(line_check=stuck, key="layer-mend")
        self.assertFalse(got["complete"])
        mended = [m for m in said if "清書のレイヤーだけを描き直しました" in m]
        self.assertTrue(mended, [m for m in said if "最終検品" in m][-5:])
        rounds = [m for m in said if "直しの工程を足して続けます" in m]
        self.assertTrue(rounds and all("「仕上げ」から" in m for m in rounds), rounds)

    def test_atari_without_pencil_lines_is_left_unfinished(self):
        """#402: アタリの線を作る処理が落ちる・線が空の回は、アタリのレイヤーを空のまま残った崩れに数える"""
        for how in ("raise", "empty"):
            def strokes(*_a, **_kw):
                if how == "raise":
                    raise RuntimeError("試験のための失敗")
                return [], {"count": 0, "drawn": [], "unread": [], "assumed": [], "perspective": None}

            with self.subTest(how=how), patch.object(atari_strokes, "strokes", side_effect=strokes):
                got, said = self.run_draw(key=f"atari-{how}")
                self.assertFalse(got["complete"])
                self.assertTrue(any("色鉛筆のアタリの線を作れなかった" in f for f in got["left"]), got["left"])
                self.assertTrue(any("アタリの工程は未完了" in m for m in said))

    def test_atari_retry_puts_lines_on_the_layer(self):
        """#402: 最初は線が作れず、最終検品のやり直しで作れたら、アタリのレイヤーに載せて崩れから外す"""
        real = atari_strokes.strokes
        calls = [0]

        def strokes(*a, **kw):
            calls[0] += 1
            if calls[0] <= 2:   # アタリの工程が線を作るのは 2 回（裏の直しの前と後。B-563）。両方で作れない回を作る
                raise RuntimeError("試験のための失敗")
            return real(*a, **kw)

        with patch.object(atari_strokes, "strokes", side_effect=strokes):
            got, said = self.run_draw(key="atari-retry")
        self.assertGreater(calls[0], 2)
        self.assertFalse(any("色鉛筆のアタリの線を作れなかった" in f for f in got["left"]), got["left"])
        self.assertTrue(any("アタリのレイヤーだけを描き直しました" in m for m in said))

    def test_exit_save_failure_resumes_at_the_phase_exit(self):
        """#467: 線画の出口でレイヤーの PNG を保存できない。保留を残して止め、再開すると線画の出口から続ける"""
        real_save = Image.Image.save
        failed = []

        def save(img, fp, *a, **kw):
            if str(fp).endswith("layer-04-線画.png") and not failed:
                failed.append(fp)
                raise PermissionError("試験のための書けない保存")
            return real_save(img, fp, *a, **kw)

        with patch.object(Image.Image, "save", save):
            with self.assertRaises(pause_keep.Paused) as cm:
                self.run_draw(key="exit")
        self.assertIn("出口", str(cm.exception))
        with patch.object(pause_keep, "ROOT", Path(self.work) / "paused"):
            state = pause_keep.state("exit")
        pending = state["plan"]["steps"][state["plan"]["pos"]]
        self.assertTrue(pending.get("exit_pending"))
        self.assertEqual(phases.NAMES[pending["phase"]], "線画")
        painter = Rec()
        got, said = self.run_draw(resume=True, key="exit", painter=painter)
        self.assertTrue((Path(self.work) / "work" / "layer-04-線画.png").exists())
        self.assertTrue(any("「線画」の検品" in m for m in said[:5]), said[:5])
        self.assertIn("phases", got)
