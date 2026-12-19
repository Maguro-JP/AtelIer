"""Pro のアタリが、模型の描いた実寸の人物の絵に合い、絵に無い物の線（不要なアタリ）を引かないこと（B-203）。

手本は、模型が描いた人物の絵（tests/fixtures/people の 6 枚と、設定画の剣士の三面図を 1 体ずつ元の大きさで切り出した 3 枚）に、
目で打った枠（人物の全体・髪や帽子を含む頭・肩の高さから腰の高さまでの胴）。アタリは、姿勢の模型も部位分けの模型も無い回の
Pro と同じ道（phases.stroke_frame の、塊の目印から顔の肌と主役の形の見当に落ちる道）で作る。

前は、裸の肩の肌を顔と読んで頭の丸を肩に引き、スカートや短パンの裾を股と読んで腰の線を太ももに引き（合う割合 50%）、
壁と床の継ぎ目の帯・脚の間の床に物の当たりを付け、継ぎ目を地平線と読んで足元に目の高さの線を引いていた（不要なアタリ 21 本）。
確かめること:
- 頭の丸の中心が頭の枠、肩の線の真ん中が胴の上の端、腰の線の真ん中が胴の下の端、中心線の真ん中が胴の中にある割合が FIT_LEAST 以上
- 物の当たり・目の高さの線は 0 本で、地面のほかの線はどれも人物の枠の中にある
"""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))

from PIL import Image  # noqa: E402

from atelier.ai import atari_strokes, body_frame, figure_guess  # noqa: E402

FIT_LEAST = 0.75   # 直す前は 18/36（50%）、直したあとは 29/36（81%）、剣士の 3 体を直して 33/36（92%）。腰の線を股関節の高さで見るように直したとき（B-360）、直す前のコードは 26/36、直したあとは 33/36。残る外れは太った人と黒いジーンズの人の腰、エルフの肩
SWORD = ROOT / "library/feedback/settei/2026-10-18/swordswoman/swordswoman-1-main.jpg"
# 目で打った枠（その絵の画素）。crop は設定画から 1 体を切り出す枠。hip は股関節（脚の付け根）の高さ。腰の印は脚の棒の付け根で、
# 体の点の模型の腰の点と同じ所なので、腰の線は胴の枠の下の端（帯・くびれ）ではなく hip で見る（B-360）
TRUTH = {
    "body-plump-tan-male": dict(person=(30, 2, 222, 382), head=(110, 5, 160, 58), torso=(85, 58, 180, 175), hip=215),
    "race-elf-male": dict(person=(50, 2, 193, 380), head=(101, 8, 158, 62), torso=(94, 62, 160, 158), hip=170),
    "outfit-black-jeans": dict(person=(76, 2, 210, 382), head=(103, 5, 158, 62), torso=(88, 65, 178, 190), hip=210),
    "outfit-plaid-skirt": dict(person=(80, 3, 172, 376), head=(102, 8, 153, 68), torso=(92, 68, 163, 158), hip=168),
    "outfit-white-hoodie": dict(person=(84, 3, 172, 376), head=(101, 8, 154, 68), torso=(94, 68, 164, 158), hip=168),
    "skin-green-female": dict(person=(83, 3, 172, 376), head=(103, 8, 156, 68), torso=(93, 68, 168, 158), hip=168),
    "sword-front": dict(crop=(200, 216, 772, 2164), person=(30, 24, 550, 1914), head=(170, 24, 400, 334), torso=(80, 364, 490, 684), hip=920),
    "sword-side": dict(crop=(962, 216, 1502, 2164), person=(28, 34, 508, 1914), head=(128, 34, 408, 354), torso=(168, 384, 448, 694), hip=880),
    "sword-back": dict(crop=(1692, 216, 2280, 2164), person=(28, 34, 558, 1914), head=(118, 34, 398, 334), torso=(68, 364, 528, 684), hip=910),
}


def picture(name):
    t = TRUTH[name]
    if "crop" in t:
        return Image.open(SWORD).convert("RGB").crop(t["crop"])
    return Image.open(ROOT / f"tests/fixtures/people/{name}.png").convert("RGB")


def frame_of(base):
    """phases.stroke_frame の、体の点も部位分けも読めない回の道（塊の目印 → 顔の肌と主役の形の見当）"""
    fr = body_frame.measure(base, points={})
    if fr.get("kind") == "mass":
        guess = figure_guess.points(base)
        if guess:
            got = body_frame.measure(base, points=guess)
            if got.get("kind") == "figure":
                got.setdefault("measured", {})["points"] = "guess"
                fr = got
    return fr


def middle(stroke):
    xs = [p[0] for p in stroke["points"]]
    ys = [p[1] for p in stroke["points"]]
    return (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2


def inside(p, box):
    return box[0] <= p[0] <= box[2] and box[1] <= p[1] <= box[3]


_DRAWN = {}


def atari(name):
    if name not in _DRAWN:
        base = picture(name)
        _DRAWN[name] = atari_strokes.strokes(base, frame_of(base), person=True)[0]
    return _DRAWN[name]


class AtariFitsPictureTest(unittest.TestCase):
    def _fits(self, names):
        hit, total, miss = 0, 0, []
        for name in names:
            t = TRUTH[name]
            strokes = atari(name)
            tx0, ty0, tx1, ty1 = t["torso"]
            th = ty1 - ty0
            hh = t["head"][3] - t["head"][1]   # 股関節は胴の枠の外なので、許す幅は頭の高さで決める（胴の高さの倍では、頭の大きい剣士だけ狭かった）
            want = {"頭の形": t["head"], "肩の線": (tx0, ty0 - 0.12 * th, tx1, ty0 + 0.25 * th),
                    "腰の線": (tx0, t["hip"] - 0.3 * hh, tx1, t["hip"] + 0.3 * hh),
                    "中心線": (tx0, t["head"][3] - 0.1 * th, tx1, ty1 + 0.15 * th)}
            for what, box in want.items():
                total += 1
                got = [s for s in strokes if s["what"] == what]
                if got and inside(middle(got[0]), box):
                    hit += 1
                else:
                    miss.append(f"{name}:{what}")
        return hit, total, miss

    def test_parts_sit_on_the_matching_body_part(self):
        hit, total, miss = self._fits(TRUTH)
        self.assertGreaterEqual(hit / total, FIT_LEAST, f"合う {hit}/{total}、外れ {miss}")

    def test_swordswoman_three_views_all_fit(self):
        # 設定画の剣士の正面・横向き・背面は 12 本とも合う（B-206）。前は 8/12 で、横向きは肌の色の帽子を頭とみて肩の線を首の上に引き、
        # 正面は白い胸当ての穴で中心線が折れ、3 体とも腰の線が帯の下へ出ていた（背面は腰の線が穴の上で引かれなかった）
        hit, total, miss = self._fits([n for n in TRUTH if n.startswith("sword-")])
        self.assertEqual((hit, total), (12, 12), f"外れ {miss}")

    def test_no_atari_for_things_not_in_the_picture(self):
        extra = []
        for name, t in TRUTH.items():
            for s in atari(name):
                if s["what"].startswith("物") or s["what"] == "目の高さ":
                    extra.append(f"{name}:{s['what']}")
                elif s["what"] != "地面" and not inside(middle(s), t["person"]):
                    extra.append(f"{name}:{s['what']}（人物の外）")
        self.assertEqual(extra, [])


if __name__ == "__main__":
    unittest.main()
