"""アタリで体から離れた物（位置ずれ）は、描き直さずに切り取って体のそばへ貼り直して直す。

利用者の決まり: アタリのずれは書き直さず、絵そのものをずらす・角度を変える・範囲指定で切り貼りして直す
（CLAUDE.md の「ユーザーの決めたこと」、docs/knowledge/decisions.md の 2026-11-28）。サムネイル・土台・アタリを
種を替えて描き直すのはくじの引き直しで、人の描き方（囲みの中だけを直す、ずらす・回す・切り貼り、消してから描く）
にする（2026-12-03 の依頼）。形・数の崩れはアタリより後へ持ち越さない（2026-12-01 の依頼）。

前は、離れた物の枠が分かる位置ずれが囲みの描き直しで直らないと、アタリで直さずに残った崩れとして線画へ持ち越していた。
今はアタリの手の表（phase_items.HANDS の位置ずれ: 欠片を消す・体へ寄せる）で直す。部位分けの模型が無いときは、
位置ずれの検品が数えた塊そのものを寄せる（phase_tools.detached_pull）。土台を直し、アタリの線も同じだけ動かす。
"""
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
from tests.test_phases import Painter, figure, hand_only_checks  # noqa: E402

PIECE = (45, 40, 55, 50)   # 体（右の縁は x = 41）から 3 画素だけ離れた塊。detached が位置ずれと数える近さ
PIECE_COLOR = (60, 60, 80)


def with_piece(size=(64, 96)):
    from PIL import ImageDraw
    im = figure(size)
    ImageDraw.Draw(im).rectangle(PIECE, fill=PIECE_COLOR)
    return im


class StuckPartPainter(Painter):
    """土台に体から離れた塊を描き、囲みの中を描き直しても何も変えられない模型（描き直しで離れた物を消せない）。
    描き重ねは入力の絵をそのまま返す（線画も下塗りもアタリと土台から作るので、アタリで直した物がそのまま後の工程に残る）"""

    def paint(self, prompt, seed, on_step=None, **kw):
        from PIL import ImageDraw
        im = super().paint(prompt, seed, on_step=on_step, **kw)
        ImageDraw.Draw(im).rectangle(PIECE, fill=PIECE_COLOR)
        return im

    def refine(self, prompt, seed, image, strength=0.5, on_step=None, on_preview=None):
        return image.convert("RGB").copy()

    def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
        self.log.append(("redraw", seed, kw.get("strength")))
        return image.convert("RGB").copy()


class PullToolTest(unittest.TestCase):
    """切り貼りの道具だけを確かめる（模型を使わない）"""

    def test_detached_piece_is_moved_to_touch_the_body_and_nothing_else_changes(self):
        import numpy as np
        from atelier.ai import phase_moves as mv
        im = with_piece()
        self.assertEqual(pt.detached(im)["boxes"], [PIECE[:2] + (PIECE[2] + 1, PIECE[3] + 1)])
        pulls = pt.detached_pull(im, pt.detached(im)["boxes"])
        self.assertEqual(len(pulls), 1)
        _box, piece, dx, dy = pulls[0]
        self.assertLess(dx, 0)   # 体は塊の左にある
        out, changed = mv.cut_place(im, piece, dx=dx, dy=dy)
        self.assertEqual(pt.detached(out)["count"], 0)   # 体に付いた
        a, b = np.asarray(im), np.asarray(out)
        outside = ~(np.asarray(changed) > 127)
        self.assertTrue((a[outside] == b[outside]).all())   # 変えた所（元の所と貼った所）の外は 1 画素も変えない
        # 元の所は紙の色で埋まり、塊の色は体のそばへ移った（上から重ねて元の物を残さない）
        self.assertNotEqual(tuple(b[45, 54]), PIECE_COLOR)
        self.assertEqual(tuple(b[45, int(PIECE[0] + dx)]), PIECE_COLOR)

    def test_nothing_to_pull_when_the_box_has_no_detached_piece(self):
        """枠の中に離れた塊が無ければ（検品の枠が今の絵と合わない）、何も動かさない"""
        self.assertEqual(pt.detached_pull(figure(), [(5, 5, 12, 12)]), [])


class AtariDetachedPulledInTest(unittest.TestCase):
    def run_draw(self, painter):
        said = []
        with TemporaryDirectory() as d, mock.patch.object(phases, "THUMB_SHAPE", False), \
                mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(painter, "1girl, red scarf", 5, (64, 96), Path(d) / "k",
                              say=said.append, checks=hand_only_checks(bad_times=0))
        return got, said

    def test_unfixed_boxed_position_is_pulled_in_at_atari(self):
        painter = StuckPartPainter()
        got, said = self.run_draw(painter)
        atari = [m for r in got["history"] if r["phase"] == "アタリ" for m in r.get("mends", []) if m.get("item") == "位置ずれ"]
        self.assertTrue(atari, got["history"])
        pulled = [m for m in atari if m.get("tool") == "pull_in"]
        self.assertTrue(pulled, atari)
        self.assertTrue(pulled[-1]["changed"], pulled)
        self.assertEqual(pulled[-1]["outside"], 0)   # 切り取った所と貼った所の外は変えない
        # 種を替えたサムネイルと土台の描き直し（くじの引き直し）はしない。白紙から描くのは 1 回だけ
        self.assertEqual(len([x for x in painter.log if x[0] == "paint" and not x[3]]), 1, painter.log)
        # アタリで直しきり、残った崩れとして線画へ持ち越さない
        self.assertFalse(any("体から離れている物がある" in f for f in got["left"]), got["left"])
        self.assertFalse(any("「アタリ」の「位置ずれ」は" in m and "直りませんでした" in m for m in said), said)
        # 下塗りは土台（色の絵）に描き重ねるので、土台の塊も同じだけ寄せないと、色の絵で元の所に戻ってくる
        self.assertEqual(pt.detached(got["image"].convert("RGB"))["count"], 0)


if __name__ == "__main__":
    unittest.main()
