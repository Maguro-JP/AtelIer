"""アタリの関節の印が、手本の人物の絵の関節に乗ること（B-360）。Pro（模型の無い回の見当の道）と Plus（生成した絵をなぞる道）の両方。

手本は test_atari_fits_picture と同じ 9 体（tests/fixtures/people の 6 枚と、設定画の剣士の三面図 3 体）。目で打った関節の位置
（肩・肘・手首・股関節・膝・足首。右は絵の左側）と頭の枠（髪を含むてっぺんから顎まで）に対して、頭の丸の真ん中と大きさ、
関節の印の真ん中のずれを、頭の高さを 1 として測る。引かれていない関節と頭の高さより離れた印は 1 と数える
（引かないことを、ずれが小さいことにしない）。横向きの剣士は左右の関節が重なるので肘と手首を打っていない。

直す前（origin/main）は、平均のずれが Pro 0.468・Plus 0.528、頭の 0.25 倍以内の印が Pro 41.0%・Plus 36.9%。
原因は、足元が絵の下の端に届く絵で足を読まなかったこと、股の高さを帯の高さ用の範囲で切って本物の股を捨てたこと、
腰を帯の高さの比で置いたこと、腕を顔の肌の比で置いた肩からたどったこと、Plus が腕をたどる道を通らなかったこと。
直したあとは、どちらも 0.247・74.6%。胴に付いた腕を肌の色の塊でたどって 0.219・77.9%。

姿勢の違う 4 体（腕を上げた伸び、椅子に座って脚を組んだ人、横向きに歩く人、足を開いた構え）も同じ測り方で見る。直す前は
平均 0.785・12.5%（顔が首・胸・腕の肌と 1 つの塊で頭を読めず、開いた脚と曲げた脚の膝と足首が無かった）、直したあと 0.366・53.6%。
"""
import math
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from atelier.ai import atari_strokes, plus_pipeline  # noqa: E402
from test_atari_fits_picture import TRUTH, frame_of, picture  # noqa: E402

MEAN_MOST = 0.16    # 平均のずれ（頭の高さの倍）。直す前 0.468（Pro）・0.528（Plus）、B-360 で 0.247、胴に付いた腕を肌の色でたどって 0.219、頭のてっぺんと影・腰の腕を直して 0.189、すき間の消えた腕の先と鎧の下の膝を直して 0.165、手首を手の先の高さの腕の上に置いて 0.161、手首を手の付け根に置き・肘を腕が胴から離れ始める所で測って 0.152
NEAR_LEAST = 0.84   # 頭の 0.25 倍以内の割合。直す前 41.0%（Pro）・36.9%（Plus）、B-360 で 74.6%、腕を直して 77.9%、79.5%、83.6%、85.2%
ARMS_LEAST = 29     # 肘と手首の印のうち、頭の 0.25 倍以内に乗る数（全 32 個）。直す前は Pro 5 個・Plus 0 個、B-360 で 17 個、腕を直して 21 個、22 個、27 個、29 個
POSE_MEAN_MOST = 0.14   # 姿勢の違う 4 体の平均のずれ。直す前 0.785、顔を首と分け・脚をたどり・腕を肌でたどって 0.366、上げた腕を細い所でたどって 0.279、0.276、膝に置いた手の先で脚へ乗り移らずに 0.261、隠れた上腕を推し量り・上げた腕の肘を曲がりに置いて 0.227、組んだ手を塊の上の端で・座った人の隠れた脚を測って 0.178、左右の取り違えを数えて座った人の前の脚の膝を測って 0.164、肘で止まった前腕を輪郭で切った肌の帯として追って 0.143、上腕に重なった前腕を上腕の長さで測って 0.138
SEATED_MEAN_MOST = 0.14  # 脚を折った 2 体（しゃがみ、片膝立ち）の平均のずれ。頭を読み違えていたときは脚の印が 1 つも無く、頭を直し・折った脚の膝を測って 0.350、股の上の布の帯から腰を測り・重なった奥の膝と足首を測って 0.195、横から見た人の股関節を帯の膝の側に置いて 0.186、形の内側の上腕を輪郭で切った帯で追って 0.136
SEATED_NEAR_LEAST = 0.87  # 脚を折った 2 体の、頭の 0.25 倍以内の割合（50.0%、腰と奥の脚を測って 75.0%、横から見た人の腰を直して 79.2%、しゃがみの左腕を直して 87.5%）
POSE_NEAR_LEAST = 0.85  # 姿勢の違う 4 体の、頭の 0.25 倍以内の割合。直す前 12.5%、直したあと 53.6%、60.7%、64.3%、67.9%、78.6%、78.6%（左右の取り違えを数えて）、83.9%（肘で止まった前腕を帯として追って）、85.7%（上腕に重なった前腕を上腕の長さで測って）

GIRL = dict(head=(101, 8, 154, 58), 肩=((99, 78), (157, 78)), 肘=((95, 140), (162, 140)), 手首=((92, 192), (164, 192)),
            腰=((112, 168), (144, 168)), 膝=((116, 250), (140, 250)), 足首=((117, 335), (136, 335)))
# 手首の正解は、どの手本も手の付け根（前腕と手の境の一番細い所）に置く。太った人の右手・エルフの右手・剣士の正面の両手は、
# 前は手の甲の真ん中に置いていた（太った人の右は前腕の内の縁が手へ広がり始める 173 行、エルフの右は手首のしわの 171 行、
# 剣士の正面は袖の幅が一番細い 577・578 行）
JOINTS = {
    "body-plump-tan-male": dict(head=(113, 8, 160, 60), 肩=((80, 85), (165, 85)), 肘=((42, 145), (190, 150)), 手首=((43, 173), (205, 190)),
                                腰=((100, 215), (165, 215)), 膝=((88, 295), (152, 300)), 足首=((75, 350), (160, 345))),
    "race-elf-male": dict(head=(101, 8, 158, 58), 肩=((98, 80), (150, 75)), 肘=((78, 135), (168, 130)), 手首=((63, 171), (180, 165)),
                          腰=((108, 170), (142, 170)), 膝=((108, 258), (135, 245)), 足首=((110, 335), (135, 340))),
    "outfit-black-jeans": dict(head=(103, 12, 158, 66), 肩=((98, 90), (172, 88)), 肘=((90, 160), (193, 145)), 手首=((88, 210), (150, 177)),
                               腰=((108, 210), (152, 210)), 膝=((112, 275), (162, 273)), 足首=((115, 340), (170, 345))),
    "outfit-plaid-skirt": GIRL, "outfit-white-hoodie": GIRL, "skin-green-female": GIRL,
    "sword-front": dict(head=(170, 24, 400, 325), 肩=((140, 410), (415, 410)), 肘=((105, 520), (460, 520)), 手首=((103, 577), (459, 578)),
                        腰=((165, 920), (365, 920)), 膝=((121, 1357), (443, 1357)), 足首=((100, 1830), (455, 1830))),
    "sword-side": dict(head=(128, 34, 408, 320), 肩=((310, 440), (310, 440)), 腰=((280, 880), (280, 880)),
                       膝=((307, 1300), (307, 1300)), 足首=((329, 1814), (329, 1814))),
    "sword-back": dict(head=(118, 34, 398, 320), 肩=((150, 400), (440, 400)), 肘=((110, 520), (470, 520)), 手首=((100, 590), (480, 590)),
                       腰=((180, 910), (410, 910)), 膝=((135, 1370), (445, 1370)), 足首=((90, 1830), (470, 1830))),
}


# 姿勢の違う手本（tests/fixtures/people/poses-ideal-female.png の 1 枠ずつ。crop はその枠）。腕を上げた伸び、椅子に座って脚を組んだ人、
# 横向きに歩く人、足を開いた構え。目で打った関節の位置で、頭の枠は髪を含むてっぺん（ポニーテールの結び目より下）から顎まで
POSE_SHEET = ROOT / "tests/fixtures/people/poses-ideal-female.png"
POSES = {
    "stretch": dict(crop=(803, 441, 1028, 770), head=(68, 25, 100, 70), 肩=((67, 80), (100, 78)), 肘=((72, 32), (115, 26)),
                    手首=((128, 13), (125, 18)), 腰=((68, 150), (95, 150)), 膝=((68, 222), (95, 222)), 足首=((68, 312), (97, 312))),
    "chair": dict(crop=(127, 882, 352, 1211), head=(86, 15, 140, 72), 肩=((92, 83), (140, 85)), 肘=((80, 137), (145, 140)),
                  手首=((60, 167), (157, 180)), 腰=((100, 157), (132, 163)), 膝=((53, 180), (75, 202)), 足首=((58, 297), (77, 277))),
    "walk": dict(crop=(127, 441, 352, 770), head=(102, 10, 143, 62), 肩=((98, 67), (130, 70)), 肘=((77, 113), (132, 122)),
                 手首=((70, 82), (160, 137)), 腰=((90, 147), (115, 153)), 膝=((92, 218), (147, 218)), 足首=((90, 305), (82, 263))),
    "fight": dict(crop=(127, 1323, 352, 1652), head=(93, 18, 132, 70), 肩=((100, 80), (132, 82)), 肘=((62, 115), (160, 110)),
                  手首=((88, 83), (172, 82)), 腰=((97, 157), (130, 157)), 膝=((62, 217), (155, 223)), 足首=((32, 293), (172, 293))),
}
# 脚を折った人（しゃがむ・膝をつく。同じ絵の枠）。右は体の右（右を向いたしゃがみでは奥の脚。膝は奥の方が絵の左にあり、足は手前の方が
# 絵の左にある）。体と脚に隠れて見えない関節は None にして数えない（しゃがみの奥の腕、片膝立ちの背中へ回した手首と、立てた脚の足首）
# しゃがみの右（奥）の足首は、前は (150, 258) に置いていたが、そこは足の前の背景（主役の形の外）だった。奥の脛が足の甲へ折れる所に直した
SEATED = {
    "squat": dict(crop=(352, 882, 577, 1211), head=(78, 18, 135, 84), 肩=((74, 105), (119, 104)), 肘=(None, (140, 150)),
                  手首=(None, (168, 157)), 腰=((64, 200), (72, 210)), 膝=((180, 163), (196, 180)), 足首=((120, 264), (100, 262))),
    "kneel": dict(crop=(578, 882, 803, 1211), head=(82, 19, 130, 76), 肩=((82, 98), (128, 96)), 肘=((76, 152), (177, 112)),
                  手首=(None, (157, 65)), 腰=((88, 205), (125, 203)), 膝=((138, 298), (200, 172)), 足首=((68, 268), None)),
}


def pose_picture(name):
    from PIL import Image
    return Image.open(POSE_SHEET).convert("RGB").crop({**POSES, **SEATED}[name]["crop"])


def errors(strokes, t):
    """{部位: ずれ（頭の高さの倍、1 で止める）}"""
    hx0, hy0, hx1, hy1 = t["head"]
    hh = hy1 - hy0
    marks = {}
    for s in strokes:
        if s["what"].endswith("の印") and s["what"] not in marks:   # 十字の横の線の真ん中
            p = s["points"]
            marks[s["what"]] = ((p[0][0] + p[-1][0]) / 2, (p[0][1] + p[-1][1]) / 2)
    out = {}
    head = [s for s in strokes if s["what"] == "頭の形"]
    if head:
        xs = [q[0] for q in head[0]["points"]]
        ys = [q[1] for q in head[0]["points"]]
        out["頭の位置"] = min(1.0, math.hypot((min(xs) + max(xs) - hx0 - hx1) / 2, (min(ys) + max(ys) - hy0 - hy1) / 2) / hh)
        out["頭の大きさ"] = min(1.0, abs(math.log((max(ys) - min(ys)) / hh)))
    else:
        out["頭の位置"] = out["頭の大きさ"] = 1.0
    for j in ("肩", "肘", "手首", "腰", "膝", "足首"):
        if j not in t:
            continue

        def d(g, want):
            return 1.0 if g is None else min(1.0, math.hypot(g[0] - want[0], g[1] - want[1]) / hh)
        gr, gl = marks.get(f"右{j}の印"), marks.get(f"左{j}の印")
        # 右は絵の左の側（正解も印も、正面・背面とも絵の左を右と呼ぶ）。左右の取り違えもずれに数える。前は取り違えを数えず、
        # 椅子に座る人の右膝の印を左膝の正解と組んで、右膝が合っているように見えていた。正解が None の関節は見えないので数えない
        for side, g, want in (("右", gr, t[j][0]), ("左", gl, t[j][1])):
            if want is not None:
                out[side + j] = d(g, want)
    return out


_CACHE = {}


def measured(way, poses=False):
    """poses: False は手本の 9 体、True は姿勢の違う 4 体、"seated" は脚を折った人"""
    key = (way, poses)
    group = SEATED if poses == "seated" else POSES
    if key not in _CACHE:
        per = {}
        for name in (group if poses else TRUTH):
            base = pose_picture(name) if poses else picture(name)
            if way == "pro":
                st = atari_strokes.strokes(base, frame_of(base), person=True)[0]
            else:
                st = [x for x in plus_pipeline.sketch_progress(base, person=True) if x[2] == "アタリ"][0][1]
            per[name] = errors(st, group[name] if poses else JOINTS[name])
        _CACHE[key] = per
    return _CACHE[key]


class AtariJointsTest(unittest.TestCase):
    def _check_poses(self, way, group=True, most=POSE_MEAN_MOST, least=POSE_NEAR_LEAST):
        per = measured(way, poses=group)
        vals = [v for e in per.values() for v in e.values()]
        mean = sum(vals) / len(vals)
        near = sum(v <= 0.25 for v in vals) / len(vals)
        worst = sorted(((v, f"{n}:{k}") for n, e in per.items() for k, v in e.items()), reverse=True)[:6]
        self.assertLessEqual(mean, most, f"{way} 姿勢の平均のずれ {mean:.3f}、外れの大きい所 {worst}")
        self.assertGreaterEqual(near, least, f"{way} 姿勢の 0.25 頭以内 {near:.1%}、外れの大きい所 {worst}")

    def test_pro_atari_sits_on_joints_of_folded_legs(self):
        self._check_poses("pro", "seated", SEATED_MEAN_MOST, SEATED_NEAR_LEAST)

    def test_plus_atari_sits_on_joints_of_folded_legs(self):
        self._check_poses("plus", "seated", SEATED_MEAN_MOST, SEATED_NEAR_LEAST)

    def test_pro_atari_sits_on_joints_in_poses(self):
        self._check_poses("pro")

    def test_plus_atari_sits_on_joints_in_poses(self):
        self._check_poses("plus")

    def _check(self, way):
        per = measured(way)
        vals = [v for e in per.values() for v in e.values()]
        mean = sum(vals) / len(vals)
        near = sum(v <= 0.25 for v in vals) / len(vals)
        arms = sum(v <= 0.25 for e in per.values() for k, v in e.items() if k[1:] in ("肘", "手首"))
        worst = sorted(((v, f"{n}:{k}") for n, e in per.items() for k, v in e.items()), reverse=True)[:6]
        self.assertLessEqual(mean, MEAN_MOST, f"{way} 平均のずれ {mean:.3f}、外れの大きい所 {worst}")
        self.assertGreaterEqual(near, NEAR_LEAST, f"{way} 0.25 頭以内 {near:.1%}、外れの大きい所 {worst}")
        self.assertGreaterEqual(arms, ARMS_LEAST, f"{way} 肘と手首の乗った数 {arms}")

    def test_pro_atari_sits_on_joints(self):
        self._check("pro")

    def test_plus_atari_sits_on_joints(self):
        self._check("plus")


if __name__ == "__main__":
    unittest.main()
