"""サムネイル工程で進まない症状の回帰試験（利用者の実機報告、2026-12-03）。

前は土台・サムネイルを種を替えて描き直し、崩れが 8→7→6→…と少しずつ減る相手では、見張りの数え方次第で
何枚でも描き直し続けた（実測: 崩れ 8→1 でサムネイル描き直し 9 回・描画 13 回）。今は土台もサムネイルも
1 回だけ描き、崩れはアタリで確かめる物に入れて先へ進む（docs/knowledge/tech/pro-time-restore.md）。
"""
import unittest

from tests.test_atari_first import BasePainter, base_checks, run
from tests.test_phases import CLEAN_HAND


class ThumbnailSlowLeakTest(unittest.TestCase):
    def test_thumbnail_flaws_shrinking_slowly_moves_on(self):
        """サムネイルの崩れが多くても描き直さずにアタリへ進む。崩れはアタリで直す物として持ち越される"""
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
        self.assertEqual(redo, [])
        self.assertEqual(len(painter.bases), 1, painter.log)
        self.assertTrue(any(s.get("name", "").startswith("アタリ") and s.get("kind") == "draw"
                            for s in got["plan"]), "アタリの描く工程に届いていない")

    def test_base_flaws_shrinking_slowly_moves_on(self):
        """土台の手の崩れが多くても、土台もサムネイルも描き直さない。
        前は土台の漏れとサムネイルの漏れが重なると、工程 1 つで描画が 20 回を超えた"""
        painter = BasePainter()

        def hands(image):
            k = next((i for i, b in enumerate(painter.bases) if image is b), None)
            if k is None:
                return dict(CLEAN_HAND)   # 土台以外の絵（アタリなど）は手が通る
            n = 8 - (k % 8)   # 8,7,6,…,1,8,7,… と 1 つずつ減っては戻る
            res = dict(CLEAN_HAND)
            res["bad"] = [f"手の崩れ {j}" for j in range(n)]
            res["readable"] = True
            return res

        class C(base_checks(hands)):
            pass

        got, said, _kept = run(painter, C)
        base_redo = [m for m in said if "土台を描き直しています" in m]
        thumb_redo = [m for m in said if "サムネイルを描き直します" in m]
        self.assertEqual(base_redo, [])
        self.assertEqual(thumb_redo, [])
        self.assertEqual(len(painter.bases), 1, painter.log)
        self.assertTrue(any(s.get("name", "").startswith("アタリ") and s.get("kind") == "draw"
                            for s in got["plan"]), "アタリの描く工程に届いていない")
        self.assertTrue(got["complete"], got["left"])


if __name__ == "__main__":
    unittest.main()
