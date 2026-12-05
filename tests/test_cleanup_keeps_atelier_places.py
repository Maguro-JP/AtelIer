"""前の版が写した物の片付けで、AtelIer 自身と CharacterDesigner の拡張が今使っている置き場の物を候補に出さない試験。

0.1.1〜0.1.4 は CharacterDesigner の置き場を丸ごと AtelIer の置き場へ写した。片付けの窓はそのうち AtelIer が使わない物だけを
一覧に出し、AtelIer が使っている物は出さず消さないと約束している。AtelIer が自分の置き場に書く物と同じ名前の物が
CharacterDesigner の置き場にもあると、AtelIer の記録・学習の組・参考の組・検品の模型まで「使わない物」として印付きで出していた。
places.json（AtelIer の模型の置き場の選び）は引き継ぐ組から外したので、組の名前からは守られない。AtelIer が自分で書く物として守る。
拡張の設定資料集（bible）とキャラクターファイル（characters）は、0.1.1〜0.1.4 が写したまま誰も書いていなくても、拡張が読んで
ライブラリーに並べている物なので出さない（写した時刻で見分けると、写したままの設定資料集が候補に出た）。
書く所はコードから取る（名前を試験に書き写すと、書く所が変わったときに試験だけが古いまま通る）。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]

# AtelIer が自分の置き場に書く所を、新しい処理で本物のコードから取る（tools/gen の部品は読み込みの最初に置き場を決めるため）
WRITERS = """
import json
from atelier.files import paths
paths.use_tools_gen()
from atelier.ai import finishers, own_style
import assets, demi, tagger
print(json.dumps({
    "places.json（模型の置き場の選び）": str(paths.config_file()),
    "検品の記録（finishers.record_dir）": str(finishers.record_dir("picture.png")),
    "自分の画風の学習の組（own_style.dataset_root）": str(own_style.dataset_root()),
    "参考の組の絵（references の use）": str(paths.data_home() / "refsets"),
    "検品のタグの模型（tagger.DIR）": str(tagger.DIR),
    "LoRA（assets.LORA）": str(assets.LORA),
    "姿勢の下絵（assets.POSE）": str(assets.POSE),
    "3D の素体（demi.CACHE）": str(demi.CACHE),
}))
"""
# CharacterDesigner の拡張が AtelIer の置き場に書いて読む物（拡張の character_designer/chara_design.py の bible() と
# chara_file.py の library_dir()。拡張は別のリポジトリなので道をここに書く）。単体の CharacterDesigner の置き場にも同じ名前がある
EXTENSION_DATA = (Path("bible") / "characters" / "old-chara.json", Path("characters") / "old.chara")


class CleanupKeepsAtelierPlacesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        root = Path(self.tmp.name)
        self.home, self.cd = root / "atelier-home", root / "cd-home"
        self.home.mkdir()
        env = {**os.environ, "ATELIER_HOME": str(self.home)}
        out = subprocess.run([sys.executable, "-c", WRITERS], cwd=ROOT, env=env, capture_output=True, text=True, timeout=120)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.writers = {what: Path(p) for what, p in json.loads(out.stdout.strip().splitlines()[-1]).items()}
        for what, place in self.writers.items():
            rel = place.relative_to(self.home)   # どれも AtelIer の置き場の下に書く
            for base in (self.home, self.cd):   # 丸ごと写した機械では、同じ名前が CharacterDesigner の置き場にもある
                target = base / rel
                if target.suffix:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_text("{}", encoding="utf-8")
                else:
                    target.mkdir(parents=True, exist_ok=True)
                    (target / "keep.bin").write_bytes(b"\0" * 16)
        for rel in EXTENSION_DATA:
            for base in (self.home, self.cd):
                (base / rel).parent.mkdir(parents=True, exist_ok=True)
                (base / rel).write_text("{}", encoding="utf-8")
        # AtelIer が使わない、CharacterDesigner から写した物（対照）
        for base in (self.home, self.cd):
            (base / "only-in-character-designer").mkdir()
            (base / "only-in-character-designer" / "a.txt").write_text("x", encoding="utf-8")
        (self.home / "cd").mkdir()
        (self.home / "cd" / "old.json").write_text("{}", encoding="utf-8")
        # 0.1.1〜0.1.4 と同じく、元の時刻のまま写し（copy2）、写し終えてから印を書いた形にする。写した物はどれも印より古く、
        # 写したあとに誰も書いていない
        now = time.time()
        for f in self.home.rglob("*"):
            if f.is_file():
                os.utime(f, (now - 3 * 24 * 3600, now - 3 * 24 * 3600))
        mark = self.home / "imported-from-CharacterDesigner.txt"   # 前の版が丸ごと写した印
        mark.write_text("", encoding="utf-8")
        os.utime(mark, (now - 2 * 24 * 3600, now - 2 * 24 * 3600))

    def tearDown(self):
        self.tmp.cleanup()

    def _offered(self, src) -> set[str]:
        from atelier.app import migrate
        return {p.name for p, _size, _why in migrate.cleanup_candidates(self.home, src)}

    def test_places_atelier_and_extension_use_are_not_offered(self):
        from atelier.app import migrate
        self.assertTrue(migrate.was_bulk_copied(self.home))
        for src in (self.cd, None):   # CharacterDesigner を外した機械（src が無い）でも同じ
            offered = self._offered(src)
            for what, place in self.writers.items():
                top = place.relative_to(self.home).parts[0]
                self.assertNotIn(top, offered, f"{what} を書く {top} が片付けの候補に出た（src={src}）")
            for rel in EXTENSION_DATA:
                self.assertNotIn(rel.parts[0], offered, f"拡張が読む {rel} が片付けの候補に出た（src={src}）")
            self.assertIn("cd", offered)   # cd の置き場は CharacterDesigner の前の版だけが書く
        # 片付けそのものは弱めない: CharacterDesigner の置き場にも同じ名前がある、AtelIer が使わない写しは候補に出す
        self.assertIn("only-in-character-designer", self._offered(self.cd))


if __name__ == "__main__":
    unittest.main()
