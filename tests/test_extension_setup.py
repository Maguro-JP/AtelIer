"""拡張を AtelIer から入れる（atelier/app/extension_setup.py）。

前の版は人物・服・ロゴ・3D の部品を中に持っていた。上げただけで使えなくならないこと、違う物や途中までの物を置かないこと、
拡張が無い窓でも、押せば何を入れればよいか分かることを見る。
"""
from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from atelier import specialties
from atelier.app import extension_setup as setup
from scripts import extensions
from tests.test_editing import app

ROOT = Path(__file__).resolve().parents[1]
NONE = {specialties.dir_env(f): "none" for f in specialties.FIELDS}


class Store(dict):
    def value(self, key, default=None):
        return self.get(key, default)

    def setValue(self, key, value):   # noqa: N802  QSettings と同じ名前
        self[key] = value


def repository(req, timeout=0):
    """GitHub の代わりに、取っておいた拡張（.cache/extensions）の同じファイルを返す"""
    _host, _owner, repo, _ref, source = req.full_url.split("//", 1)[1].split("/", 4)
    field = next(f for f, pin in extensions.pins().items() if pin["repo"].endswith("/" + repo))
    return io.BytesIO((extensions.PLACE / field / source).read_bytes())


class FetchTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        env = mock.patch.dict(os.environ, {"ATELIER_HOME": str(self.home)})
        env.start()
        self.addCleanup(env.stop)
        for name in NONE:
            os.environ.pop(name, None)

    def test_everything_fetched_works_in_a_new_start(self):
        """全部を取って置き、次に起動した AtelIer が、部品を全部そこから読み、メニューの拡張を全部登録する"""
        for field in setup.catalog():
            self.assertFalse(setup.installed(field), field)
            setup.fetch(field, opener=repository)
            self.assertTrue(setup.installed(field), field)
        code = ("import importlib; from pathlib import Path; from atelier import extensions, specialties as s\n"
                "from atelier.files.paths import data_home\n"
                "print(all(data_home() in Path(importlib.import_module(f'atelier.{f}.{m}').__file__).parents for f in s.FIELDS for m in s.FIELDS[f].modules))\n"
                "print(len(extensions.load_all_dropins(data_home())))")
        out = subprocess.run([sys.executable, "-c", code], cwd=self.home, env={**os.environ, "PYTHONPATH": str(ROOT)}, capture_output=True, text=True, check=True)
        self.assertEqual(out.stdout.split(), ["True", "7"], out.stderr)

    def test_a_half_placed_copy_is_not_an_extension(self):
        """入れている途中の仮の置き場を、入った拡張と見ない。別の窓が入れている間に描くと、消えた置き場を読んで 1 枚も描けなかった（B-630）"""
        from atelier import extensions as dropins
        for field in setup.catalog():
            done = setup.fetch(field, opener=repository)
            half = done.with_name(f".getting-{field}")
            done.rename(half)
            self.assertFalse(setup.installed(field), field)
            if field in specialties.FIELDS:
                self.assertIsNone(specialties.choose(field)[0], field)
            half.rename(done)
            self.assertTrue(setup.installed(field), field)
            done.rename(half)
        self.assertEqual(dropins.load_dropins(self.home / "extensions"), [])

    def test_what_atelier_placed_follows_the_new_version(self):
        """0.1.512 が置いた物（印が無く、人物は部品だけ）と、前の版の中身を、この版の物に替える。利用者の物には触らない"""
        home = self.home / "extensions"
        setup.fetch("person", opener=repository)
        (home / "CharacterDesigner").rename(home / "CharacterDesigner-parts")
        for name in ("extension.json", setup.MARK):
            (home / "CharacterDesigner-parts" / name).unlink()
        self.assertFalse(setup.installed("person"))   # 部品だけでは、キャラクターデザインのメニューが無い
        setup.fetch("logo", opener=repository)
        setup.fetch("stamp", opener=repository)
        core = home / "LogoDesigner" / "logo_core.py"
        want = core.read_bytes()
        mine = home / "StampMaker" / "stamp_core.py"
        mine.write_text("# 利用者が直した物", encoding="utf-8")
        gone = home / "LogoDesigner" / "logo_designer" / "gone.py"
        for path, body in ((core, b"old"), (gone, b"old")):
            path.write_bytes(body)
        mark = home / "LogoDesigner" / setup.MARK
        said = json.loads(mark.read_text(encoding="utf-8"))
        said["files"].update({"logo_core.py": setup._sha(core), "logo_designer/gone.py": setup._sha(gone)})
        mark.write_text(json.dumps(said), encoding="utf-8")
        with mock.patch.object(setup, "fetch", side_effect=OSError("offline")):
            self.assertEqual(setup.refresh(), [])
        with mock.patch.object(setup.fetch, "__defaults__", (None, repository)):
            self.assertEqual(setup.refresh(), ["CharacterDesigner", "LogoDesigner"])
            self.assertEqual(setup.refresh(), [])
        self.assertTrue(setup.installed("person"))
        self.assertEqual((core.read_bytes(), gone.exists()), (want, False))
        self.assertEqual(mine.read_text(encoding="utf-8"), "# 利用者が直した物")

    def test_wrong_or_broken_files_change_nothing(self):
        setup.fetch("logo", opener=repository)
        before = {p: p.read_bytes() for p in self.home.rglob("*") if p.is_file()}

        def swapped(req, timeout=0):
            return io.BytesIO(b"print('other')") if req.full_url.endswith("logo_core.py") else repository(req)

        def cut(req, timeout=0):
            if req.full_url.endswith("logo_core.py"):
                raise OSError("cut")
            return repository(req)
        for opener, error in ((swapped, RuntimeError), (cut, OSError)):
            with self.assertRaises(error):
                setup.fetch("logo", opener=opener)
            self.assertEqual({p: p.read_bytes() for p in self.home.rglob("*") if p.is_file()}, before)

    def test_an_update_keeps_what_the_user_had(self):
        """前の版から上げた人にだけ、1 回だけ入れる。届かなければ次の起動でまた試す"""
        got = []
        with mock.patch.object(setup, "fetch", side_effect=lambda f: got.append(f)):
            fresh = Store()
            self.assertEqual(setup.carry_over(fresh), [])
            updated = Store(update_checked="2026-12-23")
            with mock.patch.object(setup, "fetch", side_effect=OSError("offline")):
                self.assertEqual(setup.carry_over(updated), [])
            self.assertEqual(len(setup.carry_over(updated)), len(specialties.FIELDS))
            self.assertEqual(setup.carry_over(updated), [])
            self.assertEqual(got, list(specialties.FIELDS))
            # 0.1.512 で 4 つを入れ終えた人（印は "1"）には、そのあとの版で移した分野だけを入れる
            got.clear()
            self.assertEqual(setup.carry_over(Store(update_checked="2026-12-24", parts_carried="1")), ["MechanicalDesigner", "InteriorDesigner"])
            self.assertEqual(got, ["machine", "interior"])

    def test_the_list_matches_the_pinned_versions(self):
        """照合の一覧は、取っておいた版の中身と同じ（ずれると、利用者の所で必ず入らない）"""
        for field, pin in setup.catalog().items():
            self.assertEqual(pin["files"], extensions.files(field), field)


class PlaceFromExtensionTest(unittest.TestCase):
    """拡張が作った SVG を置く口（place_svg）。LogoDesigner・EmblemDesigner・StampMaker・VirtualDesigner が使う"""

    def test_it_lands_in_the_middle_of_a_new_top_layer(self):
        from atelier.app.window.image_editing import ImageEditingMixin
        from atelier.paint.canvas import Canvas
        app()

        class Host(ImageEditingMixin):
            def __init__(self):
                self.canvas, self.said = Canvas(), []

            def _refresh_layers(self):
                pass

            def say(self, text):
                self.said.append(text)

            def notify(self, *a, **_k):
                self.said.append(a[0])
        host = Host()
        host.canvas.new_canvas(200, 300)
        before = len(host.canvas.layers)
        svg = '<svg xmlns="http://www.w3.org/2000/svg" width="50" height="50" viewBox="0 0 50 50"><rect width="50" height="50" fill="#ff0000"/></svg>'
        self.assertTrue(host.place_svg(svg, "印影"))
        top = host.canvas.layers[-1]
        self.assertEqual((len(host.canvas.layers), host.canvas.current, top.name), (before + 1, before, "印影"))
        self.assertEqual([top.image.pixelColor(100, y).alpha() for y in (45, 55, 245, 255)], [0, 255, 255, 0])
        host.canvas.undo()
        self.assertEqual(len(host.canvas.layers), before)
        self.assertFalse(host.place_svg("<svg", "印影"))
        self.assertIn("置けませんでした", host.said[-1])


class WindowWithoutExtensionsTest(unittest.TestCase):
    def test_menus_say_what_to_add(self):
        """拡張の無い窓: ロゴのメニューと 3D は、落ちずに、何を入れればよいかを出す"""
        code = (
            "import tempfile; from pathlib import Path; from unittest import mock\n"
            "from tests.test_editing import app; from atelier.ai.engine import Studio; from atelier.app.main_window import Window\n"
            "from tests.test_draw import FakePainter, FakeWords\n"
            "q = app(); d = Path(tempfile.mkdtemp())\n"
            "w = Window(Studio(FakeWords(), FakePainter(), d)); w.show(); q.processEvents()\n"
            "print('|'.join(a.text() for a in w.logo_menu.actions()))\n"
            "print('|'.join(a.text() for a in w.extensions_menu.actions()))\n"
            "said = []; w.notify = lambda *a, **k: said.append(a[0])\n"
            "w.open_3d('x.png'); print(said)\n"
            "w.dirty = False; w.closing_checked = True; w.close()\n")
        with tempfile.TemporaryDirectory() as home:
            out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env={**os.environ, **NONE, "ATELIER_HOME": home, "PYTHONPATH": str(ROOT)},
                                 capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr[-3000:])
        lines = out.stdout.strip().split("\n")
        self.assertEqual(lines[0], "LogoDesigner を入れる")
        self.assertEqual(len(lines[1].split("|")), len(setup.catalog()))
        self.assertIn("3DDesigner の拡張が要ります", lines[2])

    def test_pro_brings_its_parts_and_goes_on_drawing(self):
        """拡張の無い窓: Plus は何も入れずに描く。Pro は要る拡張を入れ、開き直さずにその部品で描き始める。取れなくても 1 回だけ試して描く"""
        code = (
            "import json, os, tempfile, time; from pathlib import Path; from unittest import mock\n"
            "import tests\n"
            "for k in [k for k in os.environ if k.startswith('ATELIER_') and k.endswith('_DIR')]: del os.environ[k]\n"
            "from tests.test_editing import app; from atelier.ai.engine import Studio; from atelier.app.main_window import Window\n"
            "from atelier import specialties as s; from atelier.ai import atari_strokes, scene_strokes; from atelier.app import extension_setup as e\n"
            "from atelier.app.settings import PLUS, PRECISE\n"
            "from tests.test_draw import FakePainter, FakeWords; from tests.test_extension_setup import repository\n"
            "q = app(); d = Path(tempfile.mkdtemp()); real = e.fetch; asked = []\n"
            "def offline(f, *a): asked.append(f); raise OSError('offline')\n"
            "def draw(w, way, fetch):\n"
            "    begun = []; w.notify = lambda *a, **k: None; w.check_ai = lambda: {'image': True}; w._keep_original = lambda t: t\n"
            "    w._start_job = lambda t, **k: (begun.append([w.studio.way, [f for f in e.PRO if s.ready(f)]]), w._end(''))\n"
            "    w.way_pick.setCurrentIndex(w.way_pick.findData(way))\n"
            "    with mock.patch.object(e, 'fetch', side_effect=fetch):\n"
            "        w._draw_now('x'); end = time.time() + 60\n"
            "        while w.thread is not None and time.time() < end: q.processEvents(); time.sleep(.01)\n"
            "    print(json.dumps([begun, w.thread is None and w.button.isEnabled()]))\n"
            "def window(): return Window(Studio(FakeWords(), FakePainter(), d))\n"
            "w = window(); draw(w, PLUS, offline); draw(w, PRECISE, offline); draw(w, PRECISE, offline)\n"
            "w = window(); w.way_pick.setCurrentIndex(w.way_pick.findData(PLUS)); draw(w, PRECISE, lambda f, *a: real(f, *a, opener=repository))\n"
            "print(json.dumps([asked, atari_strokes.atari_body.__file__, scene_strokes.eye_strokes.__file__]))\n"
            "os._exit(0)\n")
        with tempfile.TemporaryDirectory() as home:
            env = {k: v for k, v in os.environ.items() if k not in NONE}
            out = subprocess.run([sys.executable, "-u", "-c", code], cwd=ROOT, env={**env, "ATELIER_HOME": home, "PYTHONPATH": str(ROOT)},
                                 capture_output=True, text=True)
            self.assertEqual(out.returncode, 0, out.stderr[-3000:])
            plus, cut, again, pro, (asked, *files) = [json.loads(x) for x in out.stdout.strip().split("\n")[-5:]]
            self.assertEqual(plus, [[["plus", []]], True])
            self.assertEqual([cut, again], [[[["phases", []]], True]] * 2)
            self.assertEqual(asked, ["person"])   # 届かないときに、残りの分も次の回も待たせない
            self.assertEqual(pro, [[["phases", list(setup.PRO)]], True])
            for name in files:
                self.assertTrue(name.startswith(str(Path(home).resolve())), name)


if __name__ == "__main__":
    app()
    unittest.main()
