"""人物を描く部品の口（atelier/figure.py）。拡張があれば拡張の部品で、無ければ・落ちれば本体の部品で動くこと。

人物の描き方は CharacterDesigner の拡張が育てる。口が外れると、拡張を入れても絵が変わらないのに誰も気づけない。
"""
from __future__ import annotations

import importlib
import io
import unittest
from contextlib import redirect_stderr
from types import SimpleNamespace

from atelier import extensions, figure


class FigurePartsTest(unittest.TestCase):
    def setUp(self):
        self.extension = None
        self.troubles = list(figure._troubles)

    def tearDown(self):
        if self.extension is not None:
            extensions.unregister(self.extension)
        figure._troubles[:] = self.troubles

    def give(self, parts):
        self.extension = SimpleNamespace(name="figure-sample", attach=lambda w: None, figure_label="見本 1.0", figure_parts=lambda: parts)
        extensions.register(self.extension)

    def test_every_listed_part_is_wired(self):
        """PARTS に載せた部品は全部、呼び出しが口を通る（載せただけで、つながっていない部品が無い）"""
        self.give({name: (lambda base, *a, _n=name, **k: ("拡張", _n)) for name in figure.PARTS})
        for name, module in figure.PARTS.items():
            fn = getattr(importlib.import_module(module), name.split(".")[1])
            self.assertEqual(fn(), ("拡張", name))
        self.assertIn("見本 1.0 の部品", figure.summary())
        extensions.unregister(self.extension)
        self.assertEqual(figure.in_use(), {})
        self.assertNotIn("見本", figure.summary())   # 分野の部品（specialties）の知らせは残ってよい

    def test_a_part_can_build_on_the_base(self):
        from atelier.ai import trace_lines
        base = trace_lines.face_lines.__wrapped__
        self.give({"trace_lines.face_lines": lambda given, *a, **k: (given is base, a, k)})
        self.assertEqual(trace_lines.face_lines("絵", labels=1), (True, ("絵",), {"labels": 1}))

    def test_a_broken_part_falls_back_and_says_so_once(self):
        from atelier.ai import rough_strokes

        def broken(base, *a, **k):
            raise ValueError("見本の失敗")
        self.give({"rough_strokes.face_marks": broken})
        from PIL import Image
        paper, err = Image.new("RGB", (64, 96), "white"), io.StringIO()
        with redirect_stderr(err):
            got = [rough_strokes.face_marks(paper, 2.0) for _ in range(2)]
        self.assertEqual(got[0], rough_strokes.face_marks.__wrapped__(paper, 2.0))
        self.assertEqual(err.getvalue().count("[figure] 見本 1.0 の rough_strokes.face_marks"), 1)
        self.assertIn("見本の失敗", figure.troubles()[-1])

    def test_the_stop_of_the_user_is_not_swallowed(self):
        from atelier.ai import engine, rough_strokes

        def stopped(base, *a, **k):
            raise engine.Stopped()
        self.give({"rough_strokes.face_marks": stopped})
        with self.assertRaises(engine.Stopped):
            rough_strokes.face_marks(None)

    def test_an_unknown_part_does_not_lose_the_others(self):
        err = io.StringIO()
        with redirect_stderr(err):
            self.give({"tail.wag": lambda base: 1, "trace_lines.face_lines": lambda base, *a, **k: 2})
        self.assertEqual(list(figure.in_use()), ["trace_lines.face_lines"])
        self.assertIn("tail.wag", err.getvalue())


if __name__ == "__main__":
    unittest.main()
