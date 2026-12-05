"""サムネイル工程で進まない症状の回帰試験（利用者の実機報告、2026-12-03）。

前は土台・サムネイルを種を替えて描き直し、見張り (stall.Stall) が崩れが 1 つでも減れば「進んだ」と数えて
辛抱を数え直していた。崩れが 8→7→6→…と少しずつ減る（消えはしない）相手では、何枚でも描き直し続け、
サムネイル工程だけで何十枚も描いて先へ進まなかった（実測: 崩れ 8→1 でサムネイル描き直し 9 回・描画 13 回。
土台の漏れと重なると描画 22 回）。

今はサムネイルも土台も白紙から 1 回だけ描き、種を替えて描き直さない（くじの引き直しにしない）。
サムネイルは測るだけで、崩れはアタリで確かめる物に入れ、アタリで土台の囲みの中だけを直す。
同じ絵の囲みの中の直しは新しい標本を引かないので、崩れが 1 つ減っただけでも進んだと数えて直しきる
（種を替える描き直しのための重さ stall.resample_weight は、呼ぶ所が無くなったので外した）。
"""
import unittest

from tests.test_atari_first import BasePainter, base_checks, run
from tests.test_phases import CLEAN_HAND


class ThumbnailSlowLeakTest(unittest.TestCase):
    def test_thumbnail_flaws_shrinking_slowly_moves_on(self):
        """崩れの多いサムネイルでも描き直さず、1 枚のままアタリへ進む。崩れはアタリで直す物として持ち越される"""
        painter = BasePainter()

        def nth(image):
            return next((k for k, b in enumerate(painter.bases) if image is b), None)

        class C(base_checks(lambda _im: dict(CLEAN_HAND))):
            @staticmethod
            def body(image, prompt, tags=None):
                k = nth(image)
                if k is None:
                    return {"readable": True, "bad": [], "avoid": []}
                n = max(1, 8 - k)   # 前は描き直すたびに 8,7,6,…,1 と 1 つずつ減った（消えはしない）
                return {"readable": True, "bad": [f"体の崩れ {j}" for j in range(n)], "avoid": []}

        got, said, _kept = run(painter, C)
        self.assertFalse([m for m in said if "サムネイルを描き直します" in m], said)
        self.assertEqual(len(painter.bases), 1, painter.log)
        checklist = next(m for m in said if m.startswith("アタリで確かめる物"))
        self.assertIn("体の崩れ 0", checklist)   # 崩れはアタリで確かめる物に入る
        self.assertTrue(any(s.get("name", "").startswith("アタリ") and s.get("kind") == "draw"
                            for s in got["plan"]), "アタリの描く工程に届いていない")

    def test_base_flaws_shrinking_slowly_moves_on(self):
        """土台の手の崩れが多くても、土台は描き直さず 1 枚だけで、アタリで手の枠の中を直して完走する。
        前は土台の漏れとサムネイルの漏れが重なると、工程 1 つで描画が 20 回を超えた"""
        painter = BasePainter()

        def hands(image):
            k = next((i for i, b in enumerate(painter.bases) if image is b), None)
            if k is None:
                return dict(CLEAN_HAND)   # 土台そのもの以外の絵（直した土台・アタリなど）は手が通る
            n = 8 - (k % 8)
            res = dict(CLEAN_HAND)
            res["bad"] = [f"手の崩れ {j}" for j in range(n)]
            # 本物の手の検品と同じく、崩れた手には枠を付ける。アタリの手は枠の中の直しで済ませる
            res["hands"] = [{"box": [10, 10, 30, 30], "bad": list(res["bad"]), "seen": True}]
            res["readable"] = True
            return res

        class C(base_checks(hands)):
            pass

        got, said, _kept = run(painter, C)
        self.assertFalse([m for m in said if "土台を描き直しています" in m], said)
        self.assertFalse([m for m in said if "サムネイルを描き直します" in m], said)
        scratch = [e for e in painter.log if e[0] == "paint" and not e[3]]
        self.assertEqual(len(scratch), 1, painter.log)   # 白紙から描くのは 1 回だけ
        self.assertTrue(any(s.get("name", "").startswith("アタリ") and s.get("kind") == "draw"
                            for s in got["plan"]), "アタリの描く工程に届いていない")
        self.assertTrue([e for e in got["edits"] if e["item"] == "手"], got["edits"])   # 手はアタリで枠の中を直した
        self.assertTrue(got["complete"], got["left"])


class SlowShrinkInPlaceTest(unittest.TestCase):
    def test_slow_shrink_in_place_is_progress_and_is_fixed_on_one_base(self):
        """同じ絵の囲みの中の直しでは、崩れが 1 つ減っただけでも進んだと数える。描かれていない物が 6→5→…→0 と 1 つずつしか
        減らない相手でも、手の表の手の数（4）で切らずに直しきって完成し、白紙から描くのは 1 回だけ。
        前は種を替える描き直しの見張りが、1 つ減っただけは標本のばらつきとして進んだうちに入れず（stall.resample_weight）、
        2 回続くと諦めて崩れの残った絵で先へ進んでいた。直しは新しい標本を引かないので、減った分は直しが効いた分として数える"""
        from atelier.ai import phase_items as items
        from atelier.ai import phase_tools as pt
        from tests.test_atari_first import UniquePainter
        painter = UniquePainter()
        things = ["hat", "bag", "ribbon", "glove", "belt", "boots"]
        self.assertGreater(len(things), len(items.HANDS["描かれていない物"]))   # 手の数より多く進む相手（試験の前提）

        def redraws():
            return len([x for x in painter.log if x[0] == "redraw"])

        class C(base_checks(lambda _im: dict(CLEAN_HAND))):
            @staticmethod
            def request(image, prompt):
                left = things[:max(0, len(things) - redraws())] if not pt.line_like(image) else []
                return {"readable": True, "missing": left, "extra": [], "people": [], "body": []}

        got, said, _kept = run(painter, C)
        self.assertEqual(len([x for x in painter.log if x[0] == "paint" and not x[3]]), 1, painter.log)
        mends = [m for r in got["history"] for m in r.get("mends", []) if m.get("item") == "描かれていない物"]
        self.assertGreaterEqual(len(mends), len(things), mends)
        self.assertEqual({m.get("result") for m in mends}, {"進んだ"}, mends)
        self.assertIsNone(got["asked"], got["asked"])   # 進んでいる間は、止めて聞かない
        self.assertTrue(got["complete"], got["left"])


if __name__ == "__main__":
    unittest.main()
