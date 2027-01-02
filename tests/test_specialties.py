"""分野の部品を担当の Designer の拡張から読む仕組み（atelier/specialties.py）。

AtelIer は道具だけを持つ。部品が戻ってきたら落とし、拡張が本当に読まれて使われることと、拡張が無くても止まらないことを見る。
"""
from __future__ import annotations

import importlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest import mock

from atelier import moved, person, specialties, without_parts
from scripts import extensions

ROOT = Path(__file__).resolve().parents[1]
PERSON = specialties.FIELDS["person"].modules
ENV = specialties.dir_env("person")


class SpecialtiesTest(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.TemporaryDirectory()
        self.addCleanup(self.home.cleanup)
        self.folder = Path(self.home.name) / "extensions" / "character_designer" / "character_designer" / specialties.PARTS_FOLDER

    def extension(self, api=specialties.FIELDS["person"].api, revision=person.REVISION, needs="0.1.0"):
        """拡張の置き場に、今の人物の部品を、版だけを変えて置く"""
        shutil.copytree(person.FOLDER, self.folder, ignore=shutil.ignore_patterns("__pycache__", "__init__.py"))
        (self.folder / "__init__.py").write_text(f'API = {api}\nREVISION = {revision}\nNEEDS = "{needs}"\n', encoding="utf-8")

    def choose(self):
        with mock.patch.dict(os.environ, {"ATELIER_HOME": self.home.name}), mock.patch.object(specialties, "_found", lambda package: [self.folder]), \
                redirect_stderr(io.StringIO()):
            os.environ.pop(ENV, None)
            return specialties.choose("person")

    def run_code(self, code, **env):
        env = {**os.environ, "ATELIER_HOME": self.home.name, "PYTHONPATH": str(ROOT), "PYTHONIOENCODING": "utf-8", **env}
        if ENV in env and not env[ENV]:
            del env[ENV]
        return subprocess.run([sys.executable, "-c", code], cwd=self.home.name, env=env, capture_output=True, text=True, encoding="utf-8", check=True).stdout.split("\n")

    def test_an_unfit_extension_is_not_used(self):
        """口の版違い・新しすぎる・部品が欠けた拡張は使わず、訳を言う（描く途中で落とさない）"""
        self.extension()
        self.assertEqual(self.choose(), (self.folder, person.REVISION, ""))
        for change, word in (({"api": specialties.FIELDS["person"].api + 1}, "口の版"), ({"needs": "999.0.0"}, "新しい版が要ります"), ({}, "eye_strokes")):
            with self.subTest(word=word):
                shutil.rmtree(self.folder)
                self.extension(**change)
                if not change:
                    (self.folder / "eye_strokes.py").unlink()
                folder, _revision, why = self.choose()
                self.assertIsNone(folder)
                self.assertIn(word, why)

    def test_an_older_extension_without_a_later_part_is_still_used(self):
        """あとから増えた部品（手の見比べ）が無い前の版の拡張も使う。ただし、足りないことは言う"""
        self.extension()
        (self.folder / "hand_judge.py").unlink()
        self.assertIn("hand_judge", specialties.FIELDS["person"].later)
        with mock.patch.object(specialties, "_found", lambda package: [self.folder]), mock.patch.dict(os.environ), \
                redirect_stderr(io.StringIO()) as err:
            os.environ.pop(ENV, None)
            self.assertEqual(specialties.choose("person")[0], self.folder)
        self.assertIn("hand_judge", err.getvalue())

    def test_a_new_process_reads_every_part_from_the_extension(self):
        """置き場に入れただけで、起動した AtelIer が全部の部品を拡張から読む"""
        self.extension()
        out = self.run_code("import importlib; from atelier.specialties import FIELDS\n"
                            "for m in FIELDS['person'].modules: print(importlib.import_module('atelier.person.' + m).__file__)\n"
                            "from atelier import figure; print(figure.summary())", **{ENV: ""})
        self.assertEqual([Path(p).resolve() for p in out[:len(PERSON)]], [(self.folder / f"{m}.py").resolve() for m in PERSON])
        self.assertIn("CharacterDesigner", out[len(PERSON)])

    def test_the_whole_split_holds(self):
        """定期の点検（scripts/extensions.py check）と同じ: 部品が拡張から読まれ、AtelIer に写しが無く、無い名前を読む所が無い"""
        self.assertEqual(extensions.check(), 0)

    def test_a_part_that_comes_back_is_found(self):
        """部品のファイルや、部品の関数の写しが AtelIer に戻ったら見つける"""
        source = (person.FOLDER / "eye_fit.py").read_text(encoding="utf-8")
        root = Path(self.home.name)
        for name in ("eye_fit.py", "eyes_again.py"):
            with self.subTest(name=name), mock.patch.object(extensions, "ROOT", root):
                shutil.rmtree(root / "atelier", ignore_errors=True)
                (root / "atelier" / "ai").mkdir(parents=True)
                self.assertEqual(extensions.strays(), [])
                (root / "atelier" / "ai" / name).write_text(source, encoding="utf-8")
                self.assertIn(name, " ".join(extensions.strays()))
        with mock.patch.object(extensions, "ROOT", root):   # あとから増えた部品も、名前だけで見つける
            (root / "atelier" / "ai" / "hand_judge.py").write_text("", encoding="utf-8")
            self.assertIn("hand_judge.py", " ".join(extensions.strays()))

    def test_changed_parts_need_a_raised_revision(self):
        """部品を変えて中身の版を上げ忘れた拡張は、固定できない。写しが 2 つある人に、直す前の部品が選ばれる（CharacterDesigner 0.5.56）"""
        folder = extensions.pins()["person"]["parts"] + "/"
        before = {"person": {folder + "__init__.py": "12", folder + "hand_solid.py": "a", "VERSION": "1"}}
        for changed, forgot in (({}, []), ({"VERSION": "2"}, []), ({folder + "hand_solid.py": "b"}, ["person"]), ({folder + "new.py": "c"}, ["person"]),
                                ({folder + "hand_solid.py": "b", folder + "__init__.py": "13"}, [])):
            with self.subTest(changed):
                self.assertEqual(forgot, extensions.not_raised(before, {"person": before["person"] | changed}))

    def test_without_an_extension_every_used_name_still_answers(self):
        """拡張が無いとき、AtelIer が部品から読む名前は全部答えがあり、検品は「していない」と言う（通ったことにしない）"""
        self.assertEqual(set(without_parts.ANSWERS), {m for f in ("person", "garment", "machine", "interior") for m in specialties.FIELDS[f].modules})
        code = ("import os; from pathlib import Path; from scripts import extensions as e; from atelier import specialties as s\n"
                f"print([x for x in e.lost_names([Path({str(ROOT / 'atelier')!r})])])\n"
                "from atelier.person import hand_check, sanity\n"
                "print(hand_check.check(None)['readable'], sanity.check(None)['readable'], s.ready('person'))")
        out = self.run_code(code, **{specialties.dir_env(f): "none" for f in ("person", "garment", "machine", "interior")})
        self.assertEqual(out[:2], ["[]", "False False False"])

    def test_the_old_names_give_the_same_part(self):
        """先に入っている拡張は、前の名前（atelier.qc.hand_check など）で読む。同じ物を返し、読んだ模型を 2 つ持たない"""
        for old, new in moved.MOVED.items():
            self.assertIs(importlib.import_module(old), importlib.import_module(new))
        from atelier.qc import hand_check
        self.assertEqual(hand_check.__spec__.name, "atelier.person.hand_check")


if __name__ == "__main__":
    unittest.main()
