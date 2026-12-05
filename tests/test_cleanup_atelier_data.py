"""前の版が写した物の片付けで、AtelIer 自身が置き場に書く物を候補に出さず、付属としても動かさない試験。

片付けの窓（「ヘルプ」の「前の版が CharacterDesigner から写した物の片付け…」）は、AtelIer が使わない物だけを印付きで出し、
AtelIer が使っている物は一覧に出さず消さないと約束している。AtelIer が置き場の直下に自分で書く物（検品の記録、
参考の組の絵、学習の組、題材の確かめ、tools/gen の部品の置き場）が候補に出ると、そのままごみ箱へ移っていた。
CharacterDesigner を入れていない機械（src が無い）では、AtelIer が知らない名前が全部「使わない物」として出ていた。
また、ごみ箱は「名前.」で始まる兄弟のファイルを付属として一緒に動かすので、一覧に出ていない refsets.json まで動いていた。
CharacterDesigner の置き場が無い機械では、CharacterDesigner から写したと確かめる手がかりが無いので、確かに CharacterDesigner の
物と分かる cd の置き場のほかは出さない（拡張が書く設定資料集や、読めない設定の控えまで「使わない物」として出ていた）。
書く所はコードから取る（名前を試験に書き写すと、書く所が変わったときに試験だけが古いまま通る）。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]

# AtelIer が自分の置き場に書く所を、新しい処理で本物のコードから取る（tools/gen の部品は読み込みの最初に置き場を決めるため）
WRITERS = """
import json
from atelier.files import paths
paths.use_tools_gen()
from atelier.ai import finishers, own_style, references
from atelier.qc import research_check
import assets, demi, local_llm, normlearn, qcbench, refsearch, sheetlayout, tagger
print(json.dumps({
    "検品の記録（finishers.record_dir）": str(finishers.record_dir("picture.png")),
    "学習の組（own_style.dataset_root）": str(own_style.dataset_root()),
    "参考の組の定義（references.refsets_file）": str(references.refsets_file()),
    "題材の確かめ（research_check の置き場）": str(research_check._store()),
    "検品のタグの模型（tagger.DIR）": str(tagger.DIR),
    "LoRA（assets.LORA）": str(assets.LORA),
    "3D の素体（demi.CACHE）": str(demi.CACHE),
    "学んだ基準（normlearn.STORE）": str(normlearn.STORE),
    "参考の絵の控え（refsearch.REFS）": str(refsearch.REFS),
    "言葉の模型の設定（local_llm.settings_path）": str(local_llm.settings_path()),
    "設定資料の文字（sheetlayout.FONTS）": str(sheetlayout.FONTS),
    "検品の台の控え（qcbench.CACHE）": str(qcbench.CACHE),
    # 参考の組の絵は references の窓の「使う」が置き場の refsets に書く（呼べる関数が無いので道を組む）
    "参考の組の絵（references の使う）": str(paths.data_home() / "refsets" / "set.png"),
}))
"""


class CleanupAtelierDataTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        root = Path(self.tmp.name)
        self.home, self.cd = root / "atelier-home", root / "cd-home"
        self.home.mkdir()
        self.cd.mkdir()
        (self.home / "imported-from-CharacterDesigner.txt").write_text("", encoding="utf-8")   # 前の版が丸ごと写した印
        env = {**os.environ, "ATELIER_HOME": str(self.home)}
        out = subprocess.run([sys.executable, "-c", WRITERS], cwd=ROOT, env=env, capture_output=True, text=True, timeout=300)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.writers = {what: Path(p) for what, p in json.loads(out.stdout.strip().splitlines()[-1]).items()}
        self.tops = {}
        for what, place in self.writers.items():
            rel = place.relative_to(self.home)   # どれも AtelIer の置き場の下に書く
            self.tops[what] = rel.parts[0]
            for base in (self.home, self.cd):   # 丸ごと写した機械では、同じ名前が CharacterDesigner の置き場にもある
                target = base / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text('[{"name": "keep"}]' if target.name == "refsets.json" else "{}", encoding="utf-8")
        # AtelIer が使わない、CharacterDesigner から写した物（対照）。refsets.old は名前が「refsets.」で始まる
        for base in (self.home, self.cd):
            (base / "only-in-character-designer").mkdir()
            (base / "only-in-character-designer" / "a.txt").write_text("x", encoding="utf-8")
            (base / "refsets.old").write_text("[]", encoding="utf-8")
        (self.home / "cd").mkdir()
        (self.home / "cd" / "old.json").write_text("{}", encoding="utf-8")
        # CharacterDesigner の拡張が AtelIer の置き場に書く物。設定資料集は bible/、キャラクターファイルは characters/ に書く
        # （拡張の character_designer/chara_design.py の bible() と chara_file.py の library_dir。拡張は別のリポジトリなので
        # 道をここに書く）。単体の CharacterDesigner の置き場にも同じ名前がある
        self.extension_data = [Path("bible") / "characters" / "hero.json", Path("characters") / "hero.chara"]
        for rel in self.extension_data:
            for base in (self.home, self.cd):
                (base / rel).parent.mkdir(parents=True, exist_ok=True)
                (base / rel).write_text("{}", encoding="utf-8")
        # 読めない設定は、AtelIer が置き場の直下に控え（places.json.broken-<日時>）を残す。本物の読み込みの道で作る
        from atelier.files import paths
        (self.home / "places.json").write_text("{", encoding="utf-8")
        paths.read_json(self.home / "places.json", dict, {})
        self.broken = [p for p in self.home.iterdir() if ".broken-" in p.name]
        self.assertEqual(len(self.broken), 1, "読めない設定の控えが置き場の直下にできていない")

    def tearDown(self):
        self.tmp.cleanup()

    def _offered(self, src) -> set[str]:
        from atelier.app import migrate
        return {p.name for p, _size, _why in migrate.cleanup_candidates(self.home, src)}

    def test_places_atelier_writes_are_not_offered(self):
        for src in (self.cd, None):   # CharacterDesigner を外した機械・入れていない機械（src が無い）でも同じ
            offered = self._offered(src)
            for what, top in self.tops.items():
                self.assertNotIn(top, offered, f"{what} を書く {top} が片付けの候補に出た（src={src}）")
            for rel in self.extension_data:
                self.assertNotIn(rel.parts[0], offered, f"CharacterDesigner の拡張が書く {rel} が片付けの候補に出た（src={src}）")
            self.assertNotIn(self.broken[0].name, offered, f"読めない設定の控えが片付けの候補に出た（src={src}）")
            self.assertIn("cd", offered)   # cd の置き場は CharacterDesigner の前の版だけが書く
        # 片付けそのものは弱めない: CharacterDesigner の置き場にも同じ名前がある、AtelIer が使わない写しは候補に出す
        offered = self._offered(self.cd)
        self.assertIn("only-in-character-designer", offered)
        self.assertIn("refsets.old", offered)

    def test_without_character_designer_only_stray_is_offered(self):
        """CharacterDesigner の置き場が無いと、置き場の物が写した物かを確かめられない。AtelIer が知らない名前を
        「写した物」と決めつけず、CharacterDesigner の前の版だけが書く cd の置き場だけを出す"""
        self.assertEqual(self._offered(None), {"cd"})

    def _click_cleanup(self, src) -> tuple[list[str], list[str]]:
        """本物の片付けの窓を組み、印を全部付けたまま「ごみ箱へ移す」を押す。(一覧に出た名前, ごみ箱へ移った名前)"""
        from PySide6.QtWidgets import QApplication
        QApplication.instance() or QApplication([])
        from atelier.app import migrate_dialog
        from atelier.files.trash import Trash
        trash = Trash(self.home / "trash")
        with mock.patch.dict(os.environ, {"ATELIER_HOME": str(self.home)}), \
                mock.patch.object(migrate_dialog.QMessageBox, "information"):
            dlg = migrate_dialog.CleanupDialog(None, self.home, trash, src)
            listed = [dlg.tree.topLevelItem(i).text(0) for i in range(dlg.tree.topLevelItemCount())]
            self.assertTrue(listed)
            dlg.go.click()
            dlg.deleteLater()
        return listed, [Path(f["from"]).name for e in trash.entries() for f in e["files"]]

    def _assert_atelier_data_kept(self):
        for what, place in self.writers.items():
            self.assertTrue(place.exists(), f"{what}（{place.relative_to(self.home)}）が片付けで動いた")
        for rel in self.extension_data:
            self.assertTrue((self.home / rel).exists(), f"CharacterDesigner の拡張が書く {rel} が片付けで動いた")
        self.assertTrue(self.broken[0].exists(), "読めない設定の控えが片付けで動いた")
        self.assertEqual(json.loads((self.home / "refsets.json").read_text(encoding="utf-8")), [{"name": "keep"}])

    def test_cleanup_dialog_moves_only_listed_items(self):
        """窓の印を全部付けたまま「ごみ箱へ移す」を押しても、AtelIer の物は 1 つも動かない。動くのは一覧に出た物だけ。
        CharacterDesigner の置き場がある形で押す（refsets.old が一覧に出て、付属に見える refsets.json を拾うかを確かめられる）"""
        listed, moved = self._click_cleanup(self.cd)
        self.assertIn("refsets.old", listed)
        self._assert_atelier_data_kept()
        for name in listed:
            self.assertFalse((self.home / name).exists(), f"印を付けた {name} がごみ箱へ移っていない")
        self.assertEqual(sorted(moved), sorted(listed))   # 一覧に出ていない物（付属に見える兄弟のファイル）は動かさない

    def test_cleanup_dialog_without_character_designer_keeps_unknown(self):
        """CharacterDesigner の置き場が無い機械で押しても、拡張の設定資料集・読めない設定の控えなど、写した物と
        確かめられない物は動かない。動くのは cd の置き場だけ"""
        listed, moved = self._click_cleanup(None)
        self.assertEqual(listed, ["cd"])
        self._assert_atelier_data_kept()
        self.assertTrue((self.home / "only-in-character-designer").exists())
        self.assertFalse((self.home / "cd").exists())
        self.assertEqual(moved, ["cd"])


if __name__ == "__main__":
    unittest.main()
