"""丸ごと写した印の無い機械でも、前の版が CharacterDesigner から写した物を片付けの候補に出す試験。

0.1.1〜0.1.4 は、写せないファイルが 1 件でもあると印（imported-from-CharacterDesigner.txt）を書かなかった。そのため、
丸ごと写したのに印の無い機械がある。片付けるのは 0.1.1〜0.1.4 が利用者の機械に作った余計な物なので、印が無くても
「ヘルプ」から開いた窓には CharacterDesigner から来た AtelIer の使わない物を出す（印が無いと何も出さない形では、
写した物を窓から片付けられず『片付ける物は見つかりませんでした』になった）。AtelIer と拡張が使っている物は印の有無によらず出さない。
"""
from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

# CharacterDesigner の置き場にあり、0.1.1〜0.1.4 が丸ごと写した物。old-tool だけが AtelIer も拡張も使わない物
COPIED = ("old-tool/a.txt", "bible/characters/old-chara.json", "characters/old.chara", "app/llm.json",
          "fonts/noto-sans-jp-400.woff2", "records/r.json")


class CleanupWithoutCopyMarkTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        root = Path(self.tmp.name)
        self.home, self.cd = root / "atelier-home", root / "cd-home"
        for base in (self.cd, self.home):
            for rel in COPIED:
                (base / rel).parent.mkdir(parents=True, exist_ok=True)
                (base / rel).write_bytes(b"{}")
        (self.home / "cd").mkdir()
        (self.home / "cd" / "places.json").write_bytes(b"{}")

    def tearDown(self):
        self.tmp.cleanup()

    def test_copied_items_are_offered_without_the_mark(self):
        from atelier.app import migrate
        self.assertFalse(migrate.was_bulk_copied(self.home))
        offered = {p.name for p, _size, _why in migrate.cleanup_candidates(self.home, self.cd)}
        self.assertEqual(offered, {"old-tool", "cd"})


if __name__ == "__main__":
    unittest.main()
