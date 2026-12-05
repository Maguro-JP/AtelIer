"""検品を一度通したあと（取らない設定 HF_HUB_OFFLINE が入ったあと）でも、2 段で描く部品を取れる。

検品の台本（tools/gen/edit.py）を読むと huggingface_hub.constants.HF_HUB_OFFLINE が True になる。
snapshot_download は本物の取る関数を差し替え、呼ばれた瞬間の取らない設定と、取ったあとに元へ戻ることを見る
（外へはつながない）。"""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


class TwoPartsOnlineTest(unittest.TestCase):
    def setUp(self):
        import huggingface_hub.constants as c
        self.c, self.was = c, c.HF_HUB_OFFLINE
        c.HF_HUB_OFFLINE = True   # 検品の台本を読んだあとと同じ状態

    def tearDown(self):
        self.c.HF_HUB_OFFLINE = self.was

    def test_fetch_parts_runs_with_hub_online(self):
        from atelier.ai import two_stage
        seen = []

        def fake(repo, **kw):
            seen.append((repo, self.c.HF_HUB_OFFLINE))
        with mock.patch("huggingface_hub.snapshot_download", fake):
            two_stage.fetch_parts(say=lambda m: None)
        self.assertEqual([r for r, _ in seen], [r for r, _ in two_stage.PARTS])
        self.assertTrue(seen and all(off is False for _, off in seen), seen)
        # 描く処理が勝手に取りに行かないよう、取ったあとは取らない設定に戻る
        self.assertTrue(self.c.HF_HUB_OFFLINE)

    def test_offline_restored_when_fetch_fails(self):
        from atelier.ai import two_stage
        with mock.patch("huggingface_hub.snapshot_download", side_effect=OSError("down")):
            with self.assertRaises(OSError):
                two_stage.fetch_parts(say=lambda m: None)
        self.assertTrue(self.c.HF_HUB_OFFLINE)


if __name__ == "__main__":
    unittest.main()
