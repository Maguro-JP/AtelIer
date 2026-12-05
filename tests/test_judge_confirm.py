"""検品の「頼みの一部か」（judge_belong・judge_inventory）の聞き方が、頼みと関係の無い物を一部として通す道を作らないこと。

挙げさせた語（頼みが含む物）に合わなかった物は、直す前（main）と同じ配列の問いを決まった答えで 1 回だけ聞き、
挙がった物だけを 1 件ずつの問いで確かめ、両方で はい の物だけを一部にする。1 件ずつだけで はい の物（頼みと一緒に
描かれがちな持ち物）や、逆の並びの配列にだけ挙がった物は通さない。思考の模型は偽物で、問いの種類ごとに答える"""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from atelier.ai import thinker  # noqa: E402

REQ = "1girl, solo, school uniform"


class Model:
    """listed: 挙げる語、array: 配列で挙げる物（並びごとの関数）、one: 1 件ずつ はい と答える物"""

    def __init__(self, listed=(), array=lambda items: [], one=()):
        self.listed, self.array, self.one = list(listed), array, set(one)
        self.asked = []

    def decide(self, system, text, max_tokens=8, penalties=False):
        q = json.loads(text)
        if system in (getattr(thinker, "LISTING_SYSTEM", None), getattr(thinker, "LISTING_PART_SYSTEM", None)):
            self.asked.append(("list", None, penalties))
            return json.dumps(self.listed)
        if "items" in q:
            self.asked.append(("array", tuple(q["items"]), penalties))
            return json.dumps(self.array(q["items"]))
        self.asked.append(("one", q["item"], penalties))
        return "yes" if q["item"] in self.one else "no"


class Confirm(unittest.TestCase):
    def setUp(self):
        thinker.forget()
        self.addCleanup(thinker.forget)

    def test_yes_only_one_by_one_is_not_part(self):
        # 1 件ずつで はい、配列で挙がらない物（頼んでいない持ち物）は通さない
        for judge in (thinker.judge_belong, thinker.judge_inventory):
            m = Model(listed=["skirt"], array=lambda items: [], one={"cat", "school bag"})
            got = judge(REQ, ["skirt", "cat", "school bag"], model=m)
            self.assertEqual(set(got or ()) & {"cat", "school bag"}, set(), judge.__name__)

    def test_reversed_order_alone_does_not_pass(self):
        # 逆の並びの配列にだけ挙がる物は通さない（配列は候補の並びで 1 回だけ聞く）
        m = Model(array=lambda items: ["school bag"] if items[0] == "school bag" else [], one={"school bag"})
        self.assertEqual(thinker.judge_belong(REQ, ["jacket", "school bag"], model=m), set())
        self.assertEqual([a for a in m.asked if a[0] == "array"], [("array", ("jacket", "school bag"), True)])

    def test_array_needs_the_one_by_one_yes_too(self):
        m = Model(array=lambda items: ["jacket", "umbrella"], one={"jacket"})
        self.assertEqual(thinker.judge_belong(REQ, ["jacket", "umbrella"], model=m), {"jacket"})

    def test_array_uses_the_main_penalties_and_lists_all_candidates(self):
        # 配列は直す前と同じ罰で決まった答えにし、挙げた語に合った物も含む候補の全部を並べる（並べる組で答えが変わるため）
        m = Model(listed=["skirt"], array=lambda items: [], one=())
        thinker.judge_belong(REQ, ["skirt", "loafers"], model=m)
        self.assertIn(("array", ("skirt", "loafers"), True), m.asked)
        self.assertNotIn("one", [a[0] for a in m.asked])   # 配列で挙がらない物は 1 件ずつ聞かない

    def test_question_texts_list_no_object_names(self):
        # 聞き方の文に特定の物の名前を見本として並べない（docs/knowledge/decisions.md の 2026-12-01・2026-12-02）
        for text in (thinker.BELONG_ONE, thinker.INVENTORY_ONE):
            self.assertNotIn("for example the", text)
            self.assertNotIn("desks", text)


if __name__ == "__main__":
    unittest.main()
