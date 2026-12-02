"""Actions の試験の段（scripts/run_tests.py --shard I/4）の組の分け方を確かめる。
秒で組を分けると、名前の順に配っていたときと違って、どの単位がどの組に入るかが表で変わる。
表を書き換えたり試験を足したりしたときに、どの組にも入らない試験や、2 つの組で流れる試験が出ないようにする"""
import importlib.util
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("run_tests", ROOT / "scripts" / "run_tests.py")
run_tests = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(run_tests)

N = 4   # .github/workflows/atelier-e2e.yml の regression の組の数


def every_test_file():
    return sorted(p.stem for p in (ROOT / "tests").glob("test_*.py"))


class ShardTest(unittest.TestCase):
    def test_every_unit_runs_in_exactly_one_shard(self):
        names = every_test_file()
        want = [u for name in names for u in run_tests.units(name)]
        got = [u for i in range(1, N + 1) for u in run_tests.shard(names, i, N)]
        self.assertEqual(len(got), len(set(got)), "2 つの組で流れる単位がある")
        self.assertEqual(sorted(got), sorted(want))
        # モデルの部品が無い機械（Actions）と同じく、needs_models.txt のファイルを除いた一覧でも重なりと抜けが無い
        todo = [n for n in names if n not in run_tests.needs_models()]
        got = [u for i in range(1, N + 1) for u in run_tests.shard(todo, i, N)]
        self.assertEqual(sorted(got), sorted(u for name in todo for u in run_tests.units(name)))

    def test_split_files_keep_every_test_once(self):
        """分けたファイルは、組か試験の単位を合わせると、ファイルの試験の全部がちょうど 1 回ずつになる"""
        loader = unittest.TestLoader()

        def ids(suite):
            for t in suite:
                if isinstance(t, unittest.TestSuite):
                    yield from ids(t)
                else:
                    yield t.id()
        for name in run_tests.SPLIT:
            with self.subTest(name):
                whole = sorted(ids(loader.loadTestsFromName(f"tests.{name}")))
                parts = sorted(i for u in run_tests.units(name) for i in ids(loader.loadTestsFromName(f"tests.{u}")))
                self.assertTrue(whole)
                self.assertEqual(parts, whole)

    def test_shards_are_balanced_by_seconds(self):
        """重い順に軽い組へ配るので、組の秒の合計の差は一番重い単位より小さい"""
        names = [n for n in every_test_file() if n not in run_tests.needs_models()]
        seconds = run_tests.load_seconds()
        self.assertTrue(seconds, "tests/shard_seconds.json が読めない")
        known = sorted(seconds.values())
        middle = known[len(known) // 2]
        cost = lambda u: seconds.get(u, middle)
        totals = [sum(cost(u) for u in run_tests.shard(names, i, N, seconds)) for i in range(1, N + 1)]
        heaviest = max(cost(u) for name in names for u in run_tests.units(name))
        self.assertLessEqual(max(totals) - min(totals), heaviest, totals)

    def test_unknown_units_count_as_middle_weight(self):
        seconds = {"a": 100, "b": 10, "c": 1}
        names = ["a", "b", "c", "new1", "new2"]
        with unittest.mock.patch.object(run_tests, "units", lambda name: [name]):
            groups = [run_tests.shard(names, i, 2, seconds) for i in (1, 2)]
        # a(100) が 1 組目、残り（10、新しい物 2 つが各 10、1）は 2 組目に入る。組の中は重い順
        self.assertEqual(groups, [["a"], ["b", "new1", "new2", "c"]])

    def test_same_split_whatever_the_order(self):
        names = every_test_file()
        self.assertEqual(run_tests.shard(names, 2, N), run_tests.shard(list(reversed(names)), 2, N))


if __name__ == "__main__":
    unittest.main()
