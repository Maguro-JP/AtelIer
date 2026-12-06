"""Pro モードの一時停止を再開したとき、途中保存の工程の並びが今の工程の並びと違っても、全部の工程を描いてから完成にする。

前の版（0.1.26 から）は、作風「アニメ」（clean lineart）やプリセット「モノクロ」の絵を線画の 5 工程（線の仕上げで終わる）で描いていた。
今は同じ頼みを 10 工程（仕上げまで）で描く。途中保存の鍵（頼み・種・作風・大きさ・模型）には工程の並びが入っていないので、
前の版で一時停止した途中保存を今の版で再開すると、5 工程の計画の表を 10 工程の名前で読み、
4 番目の工程が「下塗り」の名前で線の仕上げの項目を確かめ、光源から仕上げまでを描かずに終わっていた。
済んだ工程（線画まで）は残し、違う所から先を今の工程で組み直して、最後の工程まで描くことを確かめる。
偽の画家と、全部の検品が通る偽の検品で、本物の Studio の再開（resume_phases）と phases.draw を流す"""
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

from atelier.ai import phases  # noqa: E402
from atelier.ai import phase_tools as pt  # noqa: E402
from atelier.ai.engine import Studio  # noqa: E402
from atelier.ai.phase_items import PHASE_ITEMS  # noqa: E402
from atelier.files import pause_keep as pausekeep  # noqa: E402
from atelier.panels.ai_panel import STYLE_TAGS  # noqa: E402
from tests.test_draw import FakeWords  # noqa: E402
from tests.test_phases import Painter, hand_only_checks  # noqa: E402

LINE_FINISH = ["目的", "ラフ画", "アタリ", "線画", "線の仕上げ"]   # 作風「アニメ」の絵を線画の頼みとして描いた工程（前の版の工程の数と同じ 5）
NO_GAP = {"readable": True, "gap": 0.0}   # 外の輪郭の途切れは無い（線の検品で工程が増えないように）
OLD_LINE_ART_WORDS = ("線画", "モノクロ", "白黒", "線だけ", "monochrome", "greyscale", "grayscale", "line art", "lineart")


def old_wants_line_art(prompt):
    """前の版の決め方。作風を足したあとの言葉で、白黒・lineart も線画の頼みとして決めていた"""
    return any(w in (prompt or "").lower() for w in OLD_LINE_ART_WORDS)


class Trip:
    """止める工程に入ったら（armed）、次に模型か清書を呼んだ所で 1 回だけ打ち切る（時間切れ。一時停止になる）"""

    def __init__(self):
        self.armed = False

    def __call__(self):
        if self.armed:
            self.armed = False
            raise TimeoutError("時間切れ")


class TripPainter(Painter):
    def __init__(self, trip):
        super().__init__()
        self.trip = trip

    def paint(self, prompt, seed, on_step=None, **kw):
        self.trip()
        return super().paint(prompt, seed, on_step=on_step, **kw)

    def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
        self.trip()
        return super().redraw(prompt, seed, image, mask, on_step=on_step, **kw)


def watcher(trip, label, said):
    """知らせを集め、「工程 i/N「label」」に入ったら打ち切りの用意をする"""
    def say(msg):
        said.append(msg)
        if msg.startswith("工程 ") and f"「{label}」" in msg:
            trip.armed = True
    return say


def as_old_save(key):
    """途中保存を前の版の形にする（前の版は工程の並びを残していなかった）"""
    rec, state = pausekeep.info(key), pausekeep.state(key)
    state.pop("names", None)
    pausekeep.save(key, rec["kind"], rec["label"], rec["job"], state)
    return state


def max_phase(state):
    return max(s["phase"] for s in state["plan"]["steps"])


class KeepDir(unittest.TestCase):
    def setUp(self):
        self._d = TemporaryDirectory()
        self.d = Path(self._d.name)
        pausekeep.ROOT = self.d / "paused"
        p = mock.patch.object(pt, "lines", lambda _im: dict(NO_GAP))
        p.start()
        self.addCleanup(p.stop)
        # 偽の画家は灰色の人形しか描けないので、下塗りの「色が付いていない」は通す。止めずに描いた回も同じで、
        # 作風「アニメ」で色の検品を飛ばさないことは tests/test_line_art_request.py が見る
        c = mock.patch.object(pt, "colored_share", lambda *_a, **_k: 1.0)
        c.start()
        self.addCleanup(c.stop)
        # 灰色の人形は明るさが平たく、光源の「光の向きが決まらない」も必ず出る。再開の並びを見る試験なので、光の向きは決まった物にする
        lt = mock.patch.object(pt, "light", lambda *_a, **_k: {"readable": True, "dx": 10.0, "dy": -10.0, "side": "右"})
        lt.start()
        self.addCleanup(lt.stop)
        self.trip = Trip()
        real_dust = pt.dust

        def dust(*a, **k):   # 描き重ねのできない模型では、線の仕上げは模型を呼ばずに清書（ゴミの数え）から入る
            self.trip()
            return real_dust(*a, **k)
        q = mock.patch.object(pt, "dust", dust)
        q.start()
        self.addCleanup(q.stop)

    def tearDown(self):
        pausekeep.ROOT = None
        self._d.cleanup()

    def assert_every_phase(self, names, plan_rows, complete, said):
        """全部の工程を今の名前で描き、完成にしたか。計画の表の 5 番目の工程（今の並びの工程）で、線の仕上げの項目を確かめていないか"""
        self.assertEqual(names, phases.NAMES, said[-6:])
        self.assertTrue(complete, said[-6:])
        for row in plan_rows:
            if row["phase"] == 4 and row["kind"] in ("check", "recheck"):
                self.assertIn(row["item"], PHASE_ITEMS[4], row["name"])


class StudioResumeOfOldLineArtSaveTest(KeepDir):
    """前の版で作風「アニメ」の絵を線画の工程で一時停止し、今の版の「再開」で続ける（アプリと同じ Studio の経路）"""

    def run_case(self, stop_at):
        C = hand_only_checks(bad_times=0)   # 体・構図・依頼物・手の検品が全部通る
        patches = [mock.patch.object(phases.Checks, name, staticmethod(getattr(C, name)))
                   for name in ("request", "body", "points", "pose", "hands")]
        for p in patches:
            p.start()
        try:
            painter = TripPainter(self.trip)
            s = Studio(FakeWords(), painter, self.d / "out")
            s.way = "phases"
            said = []
            real_draw = phases.draw

            def old_draw(*a, line_art=None, **k):
                return real_draw(*a, line_art=old_wants_line_art(a[1]), **k)

            with mock.patch.object(phases, "draw", old_draw), self.assertRaises(pausekeep.Paused) as cm:
                s.draw("赤いマフラーの子", 7, watcher(self.trip, stop_at, said), style=STYLE_TAGS["アニメ"])
            key = cm.exception.key
            state = as_old_save(key)
            self.assertEqual(max_phase(state), len(LINE_FINISH) - 1, "前の版の線画の 5 工程で止まっていない")

            said2 = []
            s.resume_phases(key, on_status=said2.append)
            names = [r["phase"] for r in s.last_phases]
            self.assert_every_phase(names, s.last_plan, s.last_passed, said2)
            self.assertTrue([m for m in said2 if m.startswith("一時停止した工程 ")], said2[:6])
            self.assertIsNone(pausekeep.info(key))   # 描き終えたら途中保存は消す
            return said2
        finally:
            for p in reversed(patches):
                p.stop()

    def test_resume_stopped_at_line_drawing(self):
        """線画で止めた途中保存は、線画から続け、下塗りから仕上げまで描く"""
        said = self.run_case("線画／描く")
        first = next(m for m in said if m.startswith("工程 "))
        self.assertIn("「線画／描く」", first)

    def test_resume_stopped_at_line_finish(self):
        """線の仕上げで止めた途中保存は、線画までの済んだ工程を残し、線画の次の工程（清書）から今の工程で続ける"""
        said = self.run_case("線の仕上げ／描く")
        first = next(m for m in said if m.startswith("工程 "))
        self.assertIn(f"「{phases.NAMES[len(LINE_FINISH) - 1]}／描く」", first)


class SavedNamesTest(KeepDir):
    """今の版が残した途中保存（工程の並びを持つ）でも、並びが今と違えば今の工程で組み直す"""

    def test_saved_line_art_plan_resumed_without_line_art(self):
        prompt = "1girl, red scarf, " + STYLE_TAGS["アニメ"]
        C = hand_only_checks(bad_times=0)
        painter = TripPainter(self.trip)
        key = pausekeep.key("phases", "names", 5)
        said = []
        with self.assertRaises(pausekeep.Paused):
            phases.draw(painter, prompt, 5, (64, 96), self.d / "k", say=watcher(self.trip, "線の仕上げ／描く", said),
                        checks=C, pause_key=key, pause_job={"text": "t"}, line_art=True)
        self.assertEqual(max_phase(pausekeep.state(key)), len(LINE_FINISH) - 1)
        self.assertEqual(pausekeep.state(key).get("names"), LINE_FINISH)   # 途中保存が工程の並びを持っている
        said2 = []
        got = phases.draw(painter, prompt, 5, (64, 96), self.d / "k2", say=said2.append, checks=C,
                          pause_key=key, resume=True, line_art=False)
        self.assert_every_phase([r["phase"] for r in got["phases"]], got["plan"], got["complete"], said2)


if __name__ == "__main__":
    unittest.main()
