"""道具で描く Pro の工程で描き手を待たせる _tool_drawing が窓にあること（無いと AttributeError で Pro の回が終わらなかった）"""
import ast
import os
import unittest

ROOT = os.path.join(os.path.dirname(__file__), "..", "atelier", "app", "window")


class _Queue:
    def __init__(self, busy):
        self.busy = busy

    def active(self):
        return self.busy


class ToolDrawingDefinedTest(unittest.TestCase):
    def test_tool_drawing_follows_the_queue(self):
        from atelier.app.window.pro_tool_draw import ProToolDrawMixin
        w = ProToolDrawMixin()
        self.assertFalse(w._tool_drawing())
        w._pro_tool_queue = _Queue(True)
        self.assertTrue(w._tool_drawing())
        w._pro_tool_queue = _Queue(False)
        self.assertFalse(w._tool_drawing())

    def test_every_self_tool_call_in_the_window_is_defined(self):
        """窓の部品が self._tool_* で呼ぶ物は、どれも窓のどこかで定義されている"""
        defined, called = set(), set()
        for name in os.listdir(ROOT):
            if not name.endswith(".py"):
                continue
            tree = ast.parse(open(os.path.join(ROOT, name), encoding="utf-8").read())
            for node in ast.walk(tree):
                if isinstance(node, ast.FunctionDef):
                    defined.add(node.name)
                if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                        and isinstance(node.func.value, ast.Name) and node.func.value.id == "self"
                        and node.func.attr.startswith("_tool")):
                    called.add(node.func.attr)
        self.assertEqual(sorted(called - defined), [])


if __name__ == "__main__":
    unittest.main()
