"""続けて描くうちに空きが減っても、模型が学んだ大きさより小さく描かない（小さく描いた SDXL は帯や格子に割れた）"""
import unittest

from atelier.ai import memory_budget as mb


class NoShrinkBelowTrained(unittest.TestCase):
    def tight(self):
        return mb.Budget(ram=9.0, vram=0.0, free_ram=11.0, free_vram=0.0)

    def test_tight_budget_keeps_trained_size(self):
        want = (1024, 1024)
        old = mb.choose(7.0, want, "sdxl", self.tight(), cuda=False, fp32=True)
        new = mb.choose(7.0, want, "sdxl", self.tight(), cuda=False, fp32=True, floor_area=1024 * 1024)
        self.assertGreaterEqual(new.size[0] * new.size[1], 1024 * 1024)
        self.assertLessEqual(old.size[0] * old.size[1], new.size[0] * new.size[1])

    def test_light_mode_keeps_trained_size(self):
        plan = mb.choose(7.0, (1024, 1024), "sdxl", self.tight(), cuda=False, fp32=True, light=True, floor_area=1024 * 1024)
        self.assertEqual(tuple(plan.size), (1024, 1024))

    def test_larger_than_trained_can_still_shrink_to_trained(self):
        plan = mb.choose(7.0, (1536, 1536), "sdxl", mb.Budget(ram=10.0, vram=0.0, free_ram=12.0, free_vram=0.0),
                         cuda=False, floor_area=1024 * 1024)
        self.assertGreaterEqual(plan.size[0] * plan.size[1], 1024 * 1024)


if __name__ == "__main__":
    unittest.main()
