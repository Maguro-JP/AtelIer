"""サムネイル工程で進まない症状の回帰試験（利用者の実機報告、2026-12-03）。

土台・サムネイルの描き直しは「種を替えた新しい標本」なのに、見張り (stall.Stall) は
崩れが 1 つでも減れば「進んだ」と数えて辛抱を数え直していた。そのため、崩れが
8→7→6→…と少しずつ減る（消えはしない）相手では、減るたびに数え直されて何枚でも
描き直し続け、サムネイル工程だけで何十枚も描いて先へ進まなかった（実測: 崩れ 8→1 で
サムネイル描き直し 9 回・描画 13 回。土台の漏れと重なると描画 22 回）。

描き直しの「進んだ」は、残りの崩れが目に見えて減ったときだけ数える（stall.resample_weight）。
少しずつ減るだけなら見張りが早く諦め、残った崩れはアタリで確かめる物に入れて先へ進む。
本当に半分ずつ減る描き直しは、進んだと数え続けてよい（回数の上限ではない）。
"""
import unittest

from tests.test_atari_first import BasePainter, base_checks, run
from tests.test_phases import CLEAN_HAND


class ThumbnailSlowLeakTest(unittest.TestCase):
    def test_thumbnail_flaws_shrinking_slowly_moves_on(self):
        """サムネイルの崩れが 8→7→…→1 と少しずつ減る（消えない）相手でも、描き直しは
        数回で止まり、アタリへ進む。残った崩れはアタリで直す物として持ち越される"""
        painter = BasePainter()

        def nth(image):
            return next((k for k, b in enumerate(painter.bases) if image is b), None)

        class C(base_checks(lambda _im: dict(CLEAN_HAND))):
            @staticmethod
            def body(image, prompt, tags=None):
                k = nth(image)
                if k is None:
                    return {"readable": True, "bad": [], "avoid": []}
                n = max(1, 8 - k)   # 8,7,6,…,1,1 と 1 つずつ減る（消えはしない）
                return {"readable": True, "bad": [f"体の崩れ {j}" for j in range(n)], "avoid": []}

        got, said, _kept = run(painter, C)
        redo = [m for m in said if "サムネイルを描き直します" in m]
        self.assertLessEqual(len(redo), 2, redo)
        self.assertTrue(any(s.get("name", "").startswith("アタリ") and s.get("kind") == "draw"
                            for s in got["plan"]), "アタリの描く工程に届いていない")

    def test_base_flaws_shrinking_slowly_moves_on(self):
        """土台（sound_base）の手の崩れが少しずつ減る相手でも、土台の描き直しは数回で止まる。
        土台の漏れとサムネイルの漏れが重なると、工程 1 つで描画が 20 回を超えた。
        崩れの数は土台の順番で 8→1 を繰り返す（1 つ減っては戻る。消えはしない）"""
        painter = BasePainter()

        def hands(image):
            k = next((i for i, b in enumerate(painter.bases) if image is b), None)
            if k is None:
                return dict(CLEAN_HAND)   # 土台以外の絵（アタリなど）は手が通る
            n = 8 - (k % 8)   # 8,7,6,…,1,8,7,… と 1 つずつ減っては戻る
            res = dict(CLEAN_HAND)
            res["bad"] = [f"手の崩れ {j}" for j in range(n)]
            # 本物の手の検品と同じく、崩れた手には枠を付ける。枠が無いと、アタリへ持ち越した手の崩れは囲めない崩れになり、
            # サムネイルと土台からの描き直しへ戻る（直しは崩れた所の囲みの中だけ）。この試験が見るのは土台とサムネイルの
            # 描き直しが暴走しないことで、アタリの手は枠の中の直しで済ませる
            res["hands"] = [{"box": [10, 10, 30, 30], "bad": list(res["bad"]), "seen": True}]
            res["readable"] = True
            return res

        class C(base_checks(hands)):
            pass

        got, said, _kept = run(painter, C)
        base_redo = [m for m in said if "土台を描き直しています" in m]
        thumb_redo = [m for m in said if "サムネイルを描き直します" in m]
        # 周期の後半では崩れが 8→1 と大きく減る（本当に良くなっている）ので、その分の描き直しは
        # 設計どおり続いてよい。数えるのは「暴走せず、アタリへ進んで完走するか」
        # （直す前は土台 9 回・サムネイル 9 回・描画 22 回で、完走もしなかった）
        self.assertLessEqual(len(base_redo), 5, base_redo)
        self.assertLessEqual(len(thumb_redo), 5, thumb_redo)
        paints = sum(1 for e in painter.log if e[0] == "paint")
        self.assertLessEqual(paints, 16, f"工程全体の描画が {paints} 回（サムネイル工程で食い尽くしている）")
        self.assertTrue(any(s.get("name", "").startswith("アタリ") and s.get("kind") == "draw"
                            for s in got["plan"]), "アタリの描く工程に届いていない")
        self.assertTrue(got["complete"], got["left"])


class ResampleWeightTest(unittest.TestCase):
    def test_slow_shrink_is_not_progress_but_halving_is(self):
        """stall.resample_weight: 8→7 は進んだうちに入らず、8→4 は入る"""
        from atelier.ai.stall import Stall, resample_weight
        w = Stall(2)
        self.assertTrue(w.step(resample_weight(8)))
        self.assertTrue(w.step(resample_weight(7)))    # 1 つ減っただけ: 進んだうちに入らない（辛抱 1）
        self.assertFalse(w.step(resample_weight(6)))   # また減っただけ: ここで諦める
        w2 = Stall(2)
        self.assertTrue(w2.step(resample_weight(8)))
        self.assertTrue(w2.step(resample_weight(4)))   # 半分に減った: 進んだ
        self.assertTrue(w2.step(resample_weight(2)))   # また半分: 進んだ
        self.assertTrue(w2.step(resample_weight(1)))   # また半分: 進んだ


if __name__ == "__main__":
    unittest.main()
