"""精度優先（Pro）は、工程の数・直しの回数・時間で打ち切らず、検品を通っていない絵で描き終えない（atelier/ai/phases.py の again）。

利用者の決まり: 工程の数で打ち切らない。直しがあれば工程を足す。工程が無い、時間がかかった、という理由で、
通っていない絵で終えない。止めるのは利用者が止めたときだけ。
前は、全部の工程が済むと残った崩れを付けて未完成のまま返し、最終検品の描き直しは 2 回（FINAL_RETRIES）、
工程へ戻る直しは用意した直し方の数で打ち切っていた。ここでは、
- 検品がずっと落ちる偽の模型で流すと、上限や時間で終わらずに直しの工程が足され続け、止めのボタンでだけ止まること
を確かめる"""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from atelier.ai import phases, phase_dirt, phase_tools as pt
from atelier.files import pause_keep
from tests.test_phase_tools import Clean, Rec

MARK = (169, 19, 131)   # 線を戻すたびに付く印。印のある絵は、線が途切れていると測る


def restore(_line, after):
    out = after.copy()
    out.putpixel((0, 0), MARK)
    return out, 1


class Clock:
    """呼ぶたびに 1 時間進む時計。時間で打ち切る所が残っていれば、この時計で切れる"""

    def __init__(self):
        self.now = 0.0

    def __call__(self):
        self.now += 3600.0
        return self.now


class NoStepCapTest(TestCase):
    def run_job(self, line_check, stop_after=None):
        said, rounds = [], []
        painter = Rec()
        painter.stop = False

        def say(message):
            said.append(message)
            if "直しの工程を足して続けます" in message:
                rounds.append(message)
                if stop_after is not None and len(rounds) >= stop_after:
                    painter.stop = True   # 利用者が「止める」を押した

        clock = Clock()
        with TemporaryDirectory() as work, patch.object(pause_keep, "ROOT", Path(work) / "paused"), \
                patch.object(pt, "restore_missing_lines", side_effect=restore), \
                patch.object(pt, "lines", side_effect=line_check), \
                patch.object(phases.time, "time", side_effect=clock), \
                patch.object(phase_dirt, "admit", side_effect=lambda before, after, **_: (after, [], {})):
            try:
                got = phases.draw(painter, "1girl, manga, red scarf", 7, (64, 96), Path(work) / "work",
                                  say=say, checks=Clean, prefer_quality=True, pause_key="no-cap")
            except Exception as e:   # noqa: BLE001  止めのボタンで止まったかを、例外の名前で見る
                return None, e, said, rounds, clock
        return got, None, said, rounds, clock

    def test_failing_check_keeps_adding_steps_until_stop(self):
        """検品がずっと落ちる。工程の数・最終検品の描き直しの回数（前の 2 回）・進まなかった直しの数（3）・時間を
        超えて直しの工程が足され続け、止めのボタンでだけ止まる"""
        calls = [0]

        def still_bad_but_moving(_im):
            # 崩れは残るが、測るたびに数字が少しずつ動く（進みは止まっていない）。数字が動かない回は
            # 「進みが止まった」として終わる（test_unchanged_measure_ends_the_run）ので、ここでは動かす
            calls[0] += 1
            v = round(.90 - calls[0] * 1e-5, 5)
            return {"readable": True, "gap": v, "max_gap": v}

        stop_after = phases.NO_PROGRESS + 3
        got, err, said, rounds, clock = self.run_job(still_bad_but_moving, stop_after=stop_after)
        self.assertIsNone(got, "検品を通っていない絵で描き終えた")
        self.assertEqual(type(err).__name__, "Stopped", err)   # 止めたのは利用者の「止める」だけ
        self.assertEqual(len(rounds), stop_after)
        # 要る工程の数は、直しの工程を足すたびに増え続ける（「工程 i/N」の N）
        needs = [int(m.split("/", 1)[1].split("「", 1)[0]) for m in said if m.startswith("工程 ")]
        # 描き終えたあとの直しは仕上げから足す。前の工程（ラフ画など）の絵に戻して塗った絵を消さない
        self.assertTrue(all("「仕上げ」から" in m for m in rounds), rounds[:3])
        self.assertGreater(needs[-1], needs[0], needs[-5:])
        self.assertGreater(clock.now, 24 * 3600, "時計が 1 日進んでも打ち切らない")
        self.assertFalse(any("未完成" in m or "途中の絵として保存" in m for m in said), [m for m in said if "未完成" in m])

    def test_unchanged_measure_ends_the_run(self):
        """直しを足しても測った数字が 1 つも変わらない（進みが止まった）なら、回数ではなくそこで描き終える。
        前は清書で残った線の途切れ（0.278）が仕上げの直しで変わらないまま、仕上げの直しが足され続けて終わらなかった。
        止めのボタンは、終わらなかったときに試験を止めるためだけに押す（押されたら落ちる）"""
        stuck = lambda im: {"readable": True, "gap": .90, "max_gap": .90}   # noqa: E731
        got, err, said, rounds, _clock = self.run_job(stuck, stop_after=phases.NO_PROGRESS + 20)
        self.assertIsNone(err, f"進みが止まったのに直しが足され続けた（{len(rounds)} 回）")
        self.assertFalse(got["complete"])   # 通っていない絵を「出来た」にはしない
        self.assertTrue(any("進みが止まった" in m for m in said), said[-5:])
        self.assertLessEqual(len(rounds), 2, rounds)
