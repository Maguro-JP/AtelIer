"""人物の部品の置き場（atelier/person）。CharacterDesigner の拡張に使える物があればそちらを、無ければ本体の基本の物を読むこと。

切り替えを間違えると、拡張を入れても絵が変わらないか、合わない版の部品で描く途中に落ちる。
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

from atelier import moved, person

ROOT = Path(__file__).resolve().parents[1]


class PersonPartsTest(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.TemporaryDirectory()
        self.addCleanup(self.home.cleanup)
        self.folder = Path(self.home.name) / "extensions" / "character_designer" / "character_designer" / "figure"

    def extension(self, api=person.API, revision=person.REVISION + 1, needs="0.1.0"):
        """拡張の置き場に、本体と同じ中身で版だけが違う人物の部品を置く"""
        shutil.copytree(person.BASE, self.folder, ignore=shutil.ignore_patterns("__pycache__", "__init__.py"))
        (self.folder / "__init__.py").write_text(f'API = {api}\nREVISION = {revision}\nNEEDS = "{needs}"\n', encoding="utf-8")

    def choose(self):
        with mock.patch.dict(os.environ, {"ATELIER_HOME": self.home.name}), mock.patch.object(person, "_found", lambda: [self.folder]), \
                redirect_stderr(io.StringIO()):
            os.environ.pop(person.DIR_ENV, None)
            return person.choose()

    def test_the_extension_is_read_when_it_fits(self):
        self.extension()
        self.assertEqual(self.choose(), (self.folder, person.REVISION + 1, ""))

    def test_an_unfit_extension_leaves_the_base(self):
        """口の版違い・新しすぎる・部品が欠けた拡張は使わず、訳を言って本体の物で動く"""
        for change, word in (({"api": person.API + 1}, "口の版"), ({"needs": "999.0.0"}, "新しい版が要ります"), ({}, "eye_strokes")):
            with self.subTest(word=word):
                shutil.rmtree(self.folder, ignore_errors=True)
                self.extension(**change)
                if not change:
                    (self.folder / "eye_strokes.py").unlink()
                folder, revision, why = self.choose()
                self.assertEqual((folder, revision), (person.BASE, person.REVISION))
                self.assertIn(word, why)

    def test_a_new_process_reads_every_part_from_the_extension(self):
        """置き場に入れただけで、起動した AtelIer が全部の部品を拡張から読む（一部だけ混ざらない）"""
        self.extension()
        code = ("import importlib, atelier.person as p\n"
                "for m in p.MODULES: print(importlib.import_module('atelier.person.' + m).__file__)\n"
                "from atelier import figure; print(figure.summary())")
        env = {**os.environ, "ATELIER_HOME": self.home.name, "PYTHONPATH": str(ROOT), "PYTHONIOENCODING": "utf-8"}
        env.pop(person.DIR_ENV, None)
        out = subprocess.run([sys.executable, "-c", code], cwd=self.home.name, env=env, capture_output=True, text=True, encoding="utf-8", check=True).stdout.split("\n")
        self.assertEqual([Path(p).resolve() for p in out[:len(person.MODULES)]], [(self.folder / f"{m}.py").resolve() for m in person.MODULES])
        self.assertIn("CharacterDesigner", out[len(person.MODULES)])

    def test_every_part_is_there(self):
        self.assertEqual(sorted(p.stem for p in person.BASE.glob("*.py") if p.stem != "__init__"), sorted(person.MODULES))

    def test_the_old_names_give_the_same_part(self):
        """先に入っている拡張は、前の名前（atelier.qc.hand_check など）で読む。同じ物を返し、読んだ模型を 2 つ持たない"""
        self.assertEqual({name.rsplit(".", 1)[1] for name in moved.MOVED}, set(person.MODULES))
        for old, new in moved.MOVED.items():
            self.assertIs(importlib.import_module(old), importlib.import_module(new))
        from atelier.qc import hand_check
        self.assertEqual(hand_check.__spec__.name, "atelier.person.hand_check")


if __name__ == "__main__":
    unittest.main()
