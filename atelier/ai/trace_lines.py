"""Pro の線画の線の元: 描き終わりの参照の絵（模型の絵）の輪郭と中の線を測り、1 本ずつなぞる道にする。

前の線画（figure_ink.paths の folds=False）は、アタリの近く（4〜5 画素）に 45% 以上乗る長い線だけを残した。
アタリは形の目安なので、顔・目・口・髪の束・服のしわ・指のような中の線はアタリの近くに無く、ほとんど捨てられた。
残った線も 480 画素に縮めた絵から測り、ならしと間引きを掛けてから元の大きさへ戻していたので、元の線から
数画素ずれた。参照の絵の線（正解）に対して、線画の線が重なる割合（再現率）は 0.44〜0.71 だった（tests/test_trace_lines.py）。

ここでは参照の絵を元の大きさのまま測る。描かれた線は、周りより暗い細い谷の芯を 1 本ずつたどり（valley_lines）、
線の無い所の色の境（各色のエッジ検出）だけをそこへ足す。線画は線の太さと色以外ほぼ完成した絵なので、目・鼻・口・
髪の 1 本 1 本・指先まで線画で引き終える。清書は同じ道の太さと色だけを変える。
ラフ画とアタリの線は参照の絵に無いので、線画に入らない。"""
from __future__ import annotations

import math

from atelier import figure

SMALL = 500           # 短い辺がこれ（画素）より小さい絵は、整数倍に大きくしてからなぞる。200 では、256 画素の絵で、塊で描かれた目が棒と弧に
#                      崩れ、短い切れ端が 16 本出た（私の推測。描く絵は短い辺 512 以上なので、元の大きさのままなぞる）
EDGE_NEAR = 4         # 描かれた線の芯からこの画素の内の色の境は、同じ線の縁なので引かない
EDGE_LEAST = 0.03     # 芯の無い所の色の境は、この割合（短い辺）より長い物だけを引く（私の推測）
CORE_GAP = 0.008      # 描かれた線の切れをつなぐ距離の上限（割合、短い辺。832 画素の絵で 6.7 画素。0.014 では隣の別の線へつながり、鎧の角と足の指が崩れた）
LAST_GAP, LAST_TURN = 0.021, 0.9   # 最後につなぐ、向かい合う端の距離（割合、短い辺）と向きの揃い。間をほかの線が横切る端はつながない（私の推測）
CORE_TURN = 0.9      # つなぐ所の向きの揃い（cos）の下限（私の推測）
CORE_LEAST = 5        # 描かれた線の、これより短い物（画素）は引かない（全身の絵の鼻と口は 6〜12 画素）
CORE_ALONG = 0.9      # 大きくしてなぞる小さい絵で、2 本目とみる向きの近さ（内積。25 度まで。私の推測）
CORE_DOUBLE = 2       # 描かれた線のこの画素の内を並んで走る所だけを 2 本目として切る（指の間や格子の隣の線は切らない）
REACH_TURN = 0.8      # 端を延ばす向きと、端の向きの揃い（cos）の下限（私の推測）
LOOSE = 0.03          # どの線にも触れない線を、浮いた短い線とみる長さ（割合、短い辺。私の推測）
LOOSE_FAR = 5.0       # 顔の外の浮いた短い線は、両脇よりこれ以上暗い物だけを引く（髪と布の中の濃淡のむらが、離れた切れ端になった。私の推測）
CLEAR_STEP = 36.0     # 両脇の明るさの差（Lab の L）がこれより大きい縁は、短くても、離れていても、物の形（紺の襟の白い線 37〜44、髪と瓶の照り 34 まで。私の推測）
CLEAR_SIDE = 2.5      # 明るさの差を読む、線からの距離（画素。私の推測）
CLEAR_SURE = 50.0     # 小さな輪でも照りとみない明るさの差（スカートの裾の先 53、靴の照り 48。私の推測）
CLEAR_GLINT = 70.0   # 中が白く飛んだ（明るさ CLEAR_WHITE 以上）小さな輪を、照りでなく物の形とみる明るさの差（鎧の照り 63、服の白い星 80。私の推測）
CLEAR_WHITE = 90.0
CLEAR_LONG = 0.06     # CLEAR_STEP の輪を形とみる長さの下限（割合、短い辺。髪の照りは 45 画素まで。私の推測）
LOOSE_DARK = 1.5      # 浮いた短い線は、両脇よりこれ（Lab の L）以上暗い物だけを引く（顔の見本の口 3.9・鼻 5.9。私の推測）
CORE_BESIDE = 0.45    # 点のこの割合より多くが、置いた線の CORE_SCRAP 画素の内を走る線は 2 本目として引かない（私の推測）
SHORT_DARK = 15.0     # はっきり描かれた短い線とみる暗さ（両脇との差、Lab の L。私の推測）
CORE_SHORT = 0.3      # STUB より短い線は、この割合が脇にあれば引かない（触れるだけの短い線は、瞳や指の節の線なので残す。私の推測）
CORE_SCRAP = 2        # ほかの長い線からこの画素の内にある、STUB より短い線は、線の脇の切れ端なので引かない（離れた鼻と口は残る）
EDGE_SIGMA = 1.4      # 色の境目を測るぼかしの幅（画素）。jpg のむらを境目にしない（私の推測）
EDGE_LOW, EDGE_HIGH = 0.07, 0.16   # 色の境目の強さ（0〜1 の色の差）。背景のなだらかな色の移りを境目にしない（私の推測）
DARK = 100            # 暗い線: lines_from の絵でこれより暗い画素を線とみる（私の推測）
HOLE = 10             # 線に囲まれたこれ以下の画素の穴は埋める（境目と暗い線が 1〜2 画素ずれて並んだ所の小さな輪を 1 本にする）
MIN_PIECE = 0.025     # つながった線の長さがこの割合（短い辺）より短い物は点・切れ端として描かない
SPUR = 0.012          # 分かれ目から出るこれより短い枝は縁の毛羽として払う
STUB = 0.02          # 片方の端が浮いた（どこにもつながらない）これより短い線（割合、短い辺）は、線から生えた切れ端なので描かない
                      # （0.035 では鎧の継ぎ目・指・髪の束の短い内側の線まで落ちた。2026-12-12）
SMOOTH = 1            # 画素の並びをならす幅（画素）。1 画素の段を消すだけで、形の曲がりは変えない
MAJOR = 0.075         # この割合より長い線を主の線（濃い線）にする。ほかは形の補足
DOUBLE = 3            # 長い線のこの画素の内を並んで走る短い線は、同じ線の 2 本目として描かない（境目と暗い線が並んだ所）
DOUBLE_SHARE = 0.5    # 短い線の点のこの割合より多くが長い線の近くなら 2 本目とみる
TOLERANCE = 2         # 測るときの許し（画素）。なぞった道が元の線からこの内にあれば重なったとみる

# 線を 1 本の長い線にする（2026-12-12、利用者の指摘「線画はまだ落書きでラフレベル」）。画素の並びを分かれ目ごとに切った道は、
# 1 本の輪郭を 2〜10 本の短いストロークで描き、継ぎ目と 3〜12 画素の切れが残り、画素の段で揺れた（実寸の人物 2 枚で
# 739 本、切れ 101 か所、曲率の乱れの 90 分位 14.7〜18.2 度）。人がペンで引くように、向きの続く線を 1 本につなぎ、
# 並んだ 2 本目の所だけを切り、なめらかな曲線（スプライン）に合わせ直す
LINK_GAP = 0.012      # 端と端がこの割合（短い辺）より近く、向きが続く線は 1 本につなぐ（切れを埋める。私の推測）
LINK_TURN = 0.6       # つなぐ所の向きの揃い（cos）。これより曲がる所はつながない（別の線の分かれ目。私の推測）
FIT_RMS = 0.6         # スプラインが画素の並びから離れてよい平均の距離（画素）。画素の段だけを消す（私の推測）
FIT_KEEP = 1.5        # 合わせた曲線が元の線から離れてよい距離の上限（画素）。形を変えない
TRIM_MIN = 0.024      # 2 本目の所を切った残りが、この割合（短い辺）より短ければ捨てる（私の推測。0.028 では内側の線が減った）
# 影と光の境: 同じ物（同じ色相・同じ部位）の中の明るさの段だけの境。人の線画は形の輪郭・部位の境・意味のある内側の線
# （髪の流れ、しわ、目鼻口）だけを引き、影の境は塗りの工程が別のレイヤーに描く。色の境目をそのまま線にすると、髪の影・
# 服の明暗・瞳の中の段を塊の形に囲んだ線が残った（2026-12-12）。線の両脇の色が「同じ色相で明るさだけ違う」所を影の境とみて、
# その所だけを線から切る。描いた線（周りより暗い谷）・色相の違う境・人物と背景の境・部位分けで部位の違う境は残す
LIGHT_SIDE = 4.0      # 線の両脇を測る距離（画素）。影の境のぼけ（2〜3 画素）の外の色を読む（私の推測）
LIGHT_VALLEY = 6.0    # 真ん中が両脇よりこれ（Lab の L）以上暗い所は描いた線とみて残す（私の推測）
LIGHT_HUE = 30.0      # 両脇の色相の差（度）がこれより小さければ同じ色相（私の推測）
LIGHT_GRAY = 6.0      # 彩度（Lab の a・b の長さ）がこれより小さい色は色味の無い色（白・灰・黒。私の推測）
LIGHT_CHROMA = 0.5    # 色味のある両脇の彩度の比（小÷大）がこれより小さい境は、色の濃さの違う別の物（金髪とくすんだ背景。私の推測）
LIGHT_TINT = 25.0     # 色味の無い色の影は、彩度がこれより小さい寒色（青・紫・灰）とみる（白い髪・白い服の影。私の推測）
LIGHT_BLUE = -10.0    # 影とみない寒色は、b がこれより小さいはっきりした青だけ（頬の赤みの縁を線にしない。私の推測）
BLUSH_LIGHT = 78.0   # 肌の赤みとみる暗い側の明るさ（Lab の L）の下限（私の推測）
LIMBS = (12, 13, 14, 15)   # 部位分け（part_labels.seg）の脚と腕の番号
GLOSSY = (2, 11, *LIMBS)  # 照りの出る所（部位分けの髪・顔・手足の番号）
GLOSS_LIGHT = 35.0   # 照りの外側を肌とみる明るさ（Lab の L）と彩度の下限。灰色の壁は彩度 9〜10、暗い棚は明るさ 8〜27 だった（私の推測）
GLOSS_SKIN = 20.0
LIMB_LIGHT = 74.0    # 光の当たった所の縁とみる、暗い側の肌の明るさ（Lab の L）の下限（私の推測）
LIMB_SHADE = 64.0    # 照りの側にも黄みが残っていて肌と分かるときの、暗い側の下限。落ちた影の中の肌は 65〜73 だった（絵 19 枚からの私の推測）
LIMB_FAR = 10.0      # 同じ手足の中かを確かめる、線から両脇への距離（画素。部位分けのはみ出しは 4〜8 画素だった。私の推測）
LIMB_STEP = 8.0      # 手足に落ちた影の境とみる、両脇の明るさの差（Lab の L）の下限。膝のしわは、両脇がほとんど同じ明るさ（私の推測）
LIMB_LEAST = (0.027, 0.045)   # これより小さい線（割合、短い辺。脚、腕）は触らない。腕には手も入り、手のひらと親指の付け根のしわは形の線（私の推測）
BLUSH_TINT = 25.0     # 肌の赤みとみる両脇の色の差（a・b）の上限（私の推測）
LIGHT_ONLY = 8.0      # 色味の無い色と寒色の境で、色の差（a・b）が明るさの差よりこれ以上大きければ影とみない（私の推測）
LIGHT_RATIO = 0.62    # 暗い側と明るい側の明るさの比（L+5 の比）がこれより大きい段だけを影とみる。もっと大きな段は物の境
                       # （茶色の髪と肌の比は 0.5 前後。肌の影は 0.85 前後。私の推測）
LIGHT_INK = 35.0      # 明るい所（明るい側が LIGHT_LIT より明るい）で、LIGHT_NEAR 画素の内にこれより暗い（Lab の L）画素がある所は、
LIGHT_LIT = 55.0      # 目・口・鼻の穴のような描き込みの縁とみて残す（白目と瞳の縁、まつ毛のそば。影の境の近くには濃い墨が無い。私の推測）
LIGHT_NEAR = 6
LIGHT_BACK = 12.0     # 背景: 各行の左右の端の色（行ごとに左右の間を補う）から Lab でこの内の、端につながる画素（私の推測）
LIGHT_RUN = 12        # これより短い（画素）影の境の続きは切らない（線の中の測りのむら）。つなぐ距離（LINK_GAP、832 画素の絵で
                       # 10 画素）より長くし、切ったあとにつなぎ直しても、切った所を跨いではつながらないようにする（私の推測）
# 人物の写らない場面（部屋・廊下・風景）の影の境（_cut_light の scene）。家具は、同じ木や同じ布の明るい面と暗い面の境がそのまま物の角なので、
# 人物と同じに「同じ色相で明るさだけの段」を全部切ると、寝台の角・引き出し・カーテンの縁・棚の輪郭が線画から消えた（B-543）。
# 場面では、日差しの溜まりや灯りのにじみのような、ゆっくり移るぼけた段だけを影と光の境として切る
SOFT_NEAR, SOFT_WIDE = 2.0, 6.0   # 境の両脇の明るさの差を測る近い所と遠い所（境からの画素。私の推測）
SOFT_SHARE = 0.45        # 近い所の差が遠い所の差のこの割合より小さい段を、ぼけた段とみる（まっすぐな坂なら 0.33、切り立った段なら 1。私の推測）
ROOM_LEAST = 8.0         # 人物の絵の部屋で、同じ色相の段を物の角とみる明るさの差の下限（Lab の L。壁に差した薄い光の縁を引かない。私の推測）
# 迷いの無い線（2026-12-12、利用者の指摘「ナメクジが描いた絵」）。fit は画素の段だけを消し、元の線から 1.5 画素より離れないので、
# 色の塊の縁の波打ち（10〜40 画素おきに曲がりの向きが変わる揺れ）がそのまま残った。人の線画は、真っ直ぐな縁を真っ直ぐに、
# 曲がる所をなめらかな弧に引く。角（向きが短い間で大きく変わる所）で線を区切り、区切りの間を弧の長さに沿ってならし、
# ほぼ真っ直ぐな区切りは直線にする。色の段の縁から生まれた小さな閉じた輪・雫も描かない
CORNER_ARM = 0.012    # 角を測る腕の長さ（割合、短い辺）。この前後の点を結ぶ向きの差で角を見る（私の推測）
CORNER_TURN = 60.0    # 腕の前後で向きがこれ（度）より大きく変わる所を角とみて、区切る（私の推測）
CALM = 0.008          # 区切りの間をならす幅（ガウスの標準偏差、割合、短い辺）。これより短い波の揺れを消す（私の推測）
CALM_KEEP = 0.006     # ならした線が元の線から離れてよい距離の上限（割合、短い辺。832 画素の絵で 5 画素。私の推測）
STRAIGHT = 0.012      # 区切りの弦からの離れの最大が、区切りの長さのこの割合（かつ 2.5 画素）より小さければ直線にする（私の推測）
LOOP = 0.2            # 端と端が LOOP_GAP より近い（閉じた・閉じかけた）線で、長さがこの割合（短い辺）より短い物を小さな輪とみる
LOOP_GAP = 0.02       # （色の段の縁の小さな輪と雫。私の推測）
HOLE_DARK = 12.0      # 小さな輪の中が、輪のすぐ外よりこれ（明るさ 0〜100）以上明るければ照りの塊の縁とみて描かない（私の推測）
LOOP_FLAT = 15.0      # 小さな輪の中の明るさの幅（95 分位 − 5 分位）がこれより小さく、中が外より暗くもない輪は、色の段の塊の縁とみて描かない。
                      # 中に濃い所と明るい所のある輪（目、装飾）と、中が暗い穴（瞳、覗き穴）は形の線なので残す（私の推測）
WIGGLE_STEP = 0.0075  # 波打ちを数える点の間（割合、短い辺。832 画素の絵で 6 画素）
WIGGLE_BEND = 12.0    # 同じ向きに続けて曲がった角度の和がこれ（度）以上の曲がりだけを数える（画素の段の揺れは数えない）
# 途切れ（2026-12-13、利用者の指摘「線画のクオリティが低すぎる」）。実寸の剣士の絵で、前髪の下の縁・服の縁が 8〜15 画素の切れで
# 点線になり、清書の G ペンが切れ端ごとに入り抜きを付けて、なおさら点線に見えた。人は 1 本の線で引く。向きのよく揃った端どうしは、
# 間が人の線の上にあるときだけ、LINK_GAP より遠くてもつなぐ
CLEAR_END = 3         # つなぐ間にほかの線があるかを見るとき、端からこの画素は見ない（自分の線の端が入る）
BRIDGE_GAP = 0.03     # つなぐ端どうしの距離の上限（割合、短い辺。私の推測）
BRIDGE_TURN = 0.9     # 向きの揃い（cos）の下限。LINK_TURN より厳しくし、別の線どうしをつながない（私の推測）
BRIDGE_ON = 0.6       # つなぐ間の点のこの割合より多くが、人の線から TOLERANCE 画素の内にあること（私の推測）
# 顔の目・眉・口・鼻の印（2026-12-13、利用者の指摘「顔の線が薄い・目が見つからない」）。全身の絵では目は短い辺の 2〜3% の小さな形で、
# 線の道（paths）は点・切れ端・小さな輪・影の境を落とす決まりに当たり、yukionna と base-female の線画と清書に目鼻口が 1 本も無かった。
# 主役の上の方（頭の高さ）を元の大きさのまま、暗い形の縁と白目と瞳の境の等高線でなぞり、道から離れた物だけを顔の線として足す（face_lines）
MARK_TOP = 0.2        # 印を探すのは、主役の高さの上からこの割合の内（全身の絵の頭。私の推測）
FACE_SIGMA = 0.8      # 顔の線を測る前のぼかし（画素）。jpg のむらを線にしない（私の推測）
FACE_DARK = 34.0      # 暗い形（まつ毛・眉・瞳孔）の縁の明るさ（Lab の L）。肌 86・瞳 45〜55 と、髪とまつ毛 10〜25 の間（剣士の設定画で測った。私の推測）
FACE_IRIS = 72.0      # 瞳の輪とハイライトの抜きの明るさ（Lab の L）。白目 95〜100 と瞳 45〜55 の間（私の推測）
FACE_LIGHT = 45.0     # 暗い形の縁の明るい側とみる明るさ（Lab の L）。55 では、影の掛かった白目（L 48〜56）の上のまぶたの線が落ちた
FACE_BLUE = -6.0      # 明るい側の青み（Lab の b）の下限。髪の青い照りと黒髪の境を目の線にしない（私の推測）
FACE_WHITE = 90.0     # 白目・ハイライトとみる明るさ（Lab の L）。肌（86）より明るい
FACE_GRAY = 10.0      # 白目・ハイライトとみる色の薄さ（Lab の彩度）の上限
FACE_NEAR = 3         # 長い道・置いた顔の線からこの画素の内は、同じ線の 2 本目として引かない（縮めた絵の道は元の線から 2 画素ほどずれる）
FACE_SIDE = 7         # 点の 6 割より多くが長い道からこの画素の内を、間を変えずに走る顔の線は、髪の束の縁に並ぶ 2 本目として引かない（私の推測）
FACE_JOIN = 3         # 顔の線の端を、FACE_NEAR にこれ（画素）を足した距離の内の線までつなぐ（私の推測）
FACE_JOIN_TURN = 0.3  # つなぐ向きと端の向きの揃い（cos）の下限。横に並ぶ線へは曲げない（私の推測）
FACE_DOT = 0.03       # ほかの線のそばの、これより短い（割合、短い辺）閉じた顔の線は、切れ端の点として引かない。横の剣士の目の先の輪（0.033）は
#                      手本の暗い先なので残す（0.04 で消すと横の目と眉の枠の一致が線画 0.775→0.726 に下がった。私の推測）
FACE_LEAST = 0.02     # 顔の線とみる長さの下限（割合、短い辺）。0.012 では目のまわりに切れ端が浮いた（試験の切れ端と同じ 2%）



def _work(reference):
    # 測る絵は縮めない。前は長い辺 1024 画素に縮めて測り、なぞる道が元の線から数画素ずれた。設定画の剣士（長い辺 2000 画素の人物）で
    # 線の一致（F1）は 0.793・0.788 から 0.870・0.885 になった（tests/test_line_resolution.py）。時間は 2 倍ほどになるが、
    # Pro の工程は描く仕事の裏の糸（QThread）で動くので、画面は止まらない
    return reference.convert("RGB"), 1.0


_SOURCE = {}   # 同じ参照の絵の線の元は 1 回だけ測る（1 枚 5 秒ほど。線画・清書のつなぎ・清書の足す線が同じ絵で測る）


def _key(reference):
    import hashlib
    rgb = reference.convert("RGB")
    return rgb.size, hashlib.blake2b(rgb.tobytes(), digest_size=16).digest()


def source(reference):
    """参照の絵の色の境目と暗い線を合わせて細線化し、点・切れ端・毛羽を落とした 1 画素の線（bool の配列、測った大きさ）。
    影と光の境も入る（線の元の候補）。人が引く線（正解）は drawn_truth"""
    from atelier.ai import phase_tools as pt

    key = _key(reference), pt.parts_known(reference) is not None
    got = _SOURCE.get(key)
    if got is None:
        got = _source(reference)
        _SOURCE.clear()   # 持つのは最後の 1 枚だけ（大きな絵の配列を溜めない）
        _SOURCE[key] = got
    return got.copy()


def _source(reference):
    """描かれた線の芯（valley_lines）と、芯の無い所の色の境を合わせた線"""
    core, edges, _ = drawn_and_edges(reference)
    return core | edges


_PARTS = {}   # 同じ参照の絵の（描かれた線の芯、芯の無い所の色の境）。持つのは最後の 1 枚だけ
_MEASURED = {}   # 同じ参照の絵の（描かれた線の道、芯、全部の色の境）。倍率（scale）によらないので、なぞりと正解の線で 1 回だけ測る


def _measured(reference):
    """描かれた線の道・その芯・全部の色の境。小さい絵のなぞりは、同じ絵を倍率だけ替えて 2 回測り、時間の半分を同じ計算に使っていた"""
    from atelier.ai import valley_lines
    from atelier.person import hair_gloss
    from atelier.ai import phase_tools as pt

    labels = pt.parts_known(reference)
    key = _key(reference), labels is not None   # 部位分けを読んだあとは、髪のつやを除いて測り直す
    got = _MEASURED.get(key)
    if got is None:
        rgb, _ = _work(reference)
        edges = _color_edges(reference)
        strokes = valley_lines.strokes(rgb, edges)
        gloss = hair_gloss.spots(rgb, labels)
        if gloss.any():
            strokes, edges = hair_gloss.without(strokes, gloss), edges & ~gloss
        got = strokes, valley_lines.skeleton(rgb, strokes), edges
        _MEASURED.clear()
        _MEASURED[key] = got
    return [list(p) for p in got[0]], got[1].copy(), got[2].copy()


def drawn_and_edges(reference, scale=1):
    """描かれた線の芯（周りより暗い細い谷）と、芯が無い所だけの色の境（どちらも bool の配列）。
    前は色の境目と暗い所を合わせて細線化し、描かれた 1 本の線を両脇の 2 本の境目から作っていたので、
    全身の絵の目・鼻・口が切れ端になり、指の間の線が消えた"""
    import numpy as np
    from scipy import ndimage

    from atelier.ai import valley_lines

    from atelier.ai import phase_tools as pt

    key = _key(reference), scale, pt.parts_known(reference) is not None
    got = _PARTS.get(key)
    if got is None:
        rgb, _ = _work(reference)
        strokes, core, edges = _measured(reference)
        if core.any():
            # 短い毛筋のそばを通る長い輪郭まで消さない（髪の外の輪郭が、内側の 10 画素の毛筋のせいで切れた）
            least = EDGE_LEAST * min(edges.shape)
            wide = valley_lines.skeleton(rgb, [p for p in strokes if sum(math.dist(a, b) for a, b in zip(p, p[1:])) >= least])
            if wide.any():
                edges = edges & (ndimage.distance_transform_edt(~wide) > EDGE_NEAR * scale)
            edges &= ndimage.distance_transform_edt(~core) > CORE_SCRAP * scale
        label, n = ndimage.label(edges, structure=np.ones((3, 3), bool))
        if n:
            size = np.bincount(label.ravel())
            size[0] = 0
            edges = np.isin(label, np.flatnonzero(size >= EDGE_LEAST * min(edges.shape)))
        got = (core, edges, strokes)
        _PARTS.clear()
        _PARTS[key] = got
    return got[0].copy(), got[1].copy(), [list(p) for p in got[2]]


def _color_edges(reference):
    import numpy as np
    from scipy import ndimage
    from skimage.feature import canny
    from skimage.morphology import skeletonize

    from atelier.ai import figure_ink
    from atelier.ai import phase_tools as pt

    rgb, _ = _work(reference)
    a = np.asarray(rgb, np.float32) / 255.0
    edges = np.logical_or.reduce([
        canny(a[..., c], sigma=EDGE_SIGMA, low_threshold=EDGE_LOW, high_threshold=EDGE_HIGH) for c in range(3)])
    dark = np.asarray(pt.lines_from(rgb).convert("L")) < DARK
    # 太らせてから細線化すると、近くを並ぶ線どうしが梯子と網になり、目と口が塊に潰れた。太らせず、小さな穴だけを埋める
    lines = edges | dark
    holes, _ = ndimage.label(ndimage.binary_fill_holes(lines) & ~lines)
    small = np.bincount(holes.ravel()) <= HOLE   # scikit-image の版で remove_small_holes の引数が変わったので自分で数える
    small[0] = False
    lines |= small[holes]
    skeleton = skeletonize(lines)
    u = min(skeleton.shape)
    skeleton = figure_ink._prune_spurs(skeleton, SPUR * u)
    label, n = ndimage.label(skeleton, structure=np.ones((3, 3), bool))
    if not n:
        return skeleton
    size = np.bincount(label.ravel())
    size[0] = 0
    return np.isin(label, np.flatnonzero(size >= MIN_PIECE * u))


def _enlarged(reference, k):
    """絵を k 倍に大きくする。なめらかに大きくすると、色の境の脇に元の絵に無い暗い筋（行き過ぎ）が出て、描かれた線と読まれた
    （服の色の境が濃い線になり、輪郭が 2 本になった）。周り 3×3 画素の明るさの幅から出ないようにする"""
    import numpy as np
    from PIL import Image, ImageFilter
    im = reference.convert("RGB")
    size = (im.width * k, im.height * k)
    low, high = (np.asarray(im.filter(f(3)).resize(size, Image.NEAREST)) for f in (ImageFilter.MinFilter, ImageFilter.MaxFilter))
    return Image.fromarray(np.clip(np.asarray(im.resize(size, Image.BICUBIC)), low, high))


def paths(reference, figure=True, scale=None, scene=False, carry=True):
    """参照の絵の線を 1 本ずつなぞる道（元の大きさの (x, y) の点の列）と、主の線の数。主の線（長い線）を先に並べる。
    描かれた線（valley_lines）は、目・鼻・口・指先まで全部引き、色の境（描かれた線の無い所の補い）は影と光の境を除いて引く。
    線画と清書は同じ道をなぞる（形は線画で終え、清書は線の太さと色だけを変える）。
    figure が偽（人物の写らない絵）のときは、小さな目の補い（face_lines）を足さない。
    scale は、もう大きくしてある絵の倍率（渡した絵は、小さくても重ねて大きくしない）。
    scene が真（人物の写らない場面）のときは、色の境のうち、ぼけた影の境だけを除く（SOFT_SHARE）。
    carry が偽なら、止まった端を延ばさない（薄い境目を足してから、呼ぶ側が _carry_on で延ばす）"""
    from atelier.ai import figure_ink

    w, h = reference.size
    unit = min(w, h)
    if scale is None and unit < SMALL:
        # 小さい絵は大きくしてからなぞり、道を元の大きさへ戻す（形の間が数画素しか無く、隣の輪郭どうしが 1 本につながった）
        k = math.ceil(SMALL / unit)
        lines, major = paths(_enlarged(reference, k), figure, k, scene, carry)
        return [type(p)(((q[0] + 0.5) / k - 0.5, (q[1] + 0.5) / k - 0.5) for q in p) for p in lines], major

    scale = scale or 1

    def pieces(skeleton):
        for pixels in figure_ink._chains(skeleton):
            if len(pixels) >= 2:
                yield [(float(x), float(y)) for y, x in figure_ink._smooth(pixels, SMOOTH)]

    _, edges, strokes = drawn_and_edges(reference, scale)
    # 描かれた線は、画素の段を消すだけでそのまま引く。前は、長さで捨てる・影の境として切る・揺れをならすの 3 つを描かれた線にも掛け、
    # 鼻と口を捨て、髪の線を切り、指先を角の間の直線にして尖らせていた
    lines = _link(_without_limb_light(reference, strokes) if figure else strokes, CORE_GAP * unit, CORE_TURN)
    along = CORE_ALONG if scale > 1 else None
    lines = _link(_trim_doubles(lines, (w, h), near=CORE_DOUBLE * scale, shortest=CORE_LEAST,
                                along=along), CORE_GAP * unit, CORE_TURN)   # 1 本の線の脇を並んで走る 2 本目を切る
    lines = _bridge(reference, lines, scene)   # 人の線の上で切れた、向きの揃った線を 1 本にする（点線に見える途切れ）
    drawn = [fit(p) for p in _reach(lines, CORE_GAP * unit)]
    # 色の境は、描かれた線の無い所の補い。影と光の境は塗りの工程が描くので引かない
    rest = _cut_light(reference, _link(list(pieces(edges)), LINK_GAP * unit), scene=scene)
    rest = [fit(p) for p in _link(rest, min(LINK_GAP * unit, LIGHT_RUN - 1))]
    # 色の境は、続きの向きにある描かれた線の端まで延ばしてつなぐ（1 本の輪郭が、描かれた線と色の境に分かれて切れて見えた）
    rest = [p for p in rest if sum(math.dist(a, b) for a, b in zip(p, p[1:])) >= EDGE_LEAST * unit]   # 延ばす前の長さで選ぶ（頬の赤みの縁が残った）
    count = len(drawn)
    rest = _reach(drawn + rest, LINK_GAP * unit)[count:]
    found = []
    for points, least in [(p, CORE_LEAST) for p in drawn] + [(p, EDGE_LEAST * unit) for p in rest]:
        length = sum(math.dist(a, b) for a, b in zip(points, points[1:]))
        if len(set(points)) < 2 or length < least:
            continue
        if _loop(points, length, unit) and _color_step(reference, points):
            height = _step_height(reference, points)
            white = _inside(reference, points)[2][0] >= CLEAR_WHITE
            if height < CLEAR_STEP or (height < CLEAR_SURE and length < CLEAR_LONG * unit) or (white and height < CLEAR_GLINT):
                continue   # 照り・色の段の縁から生まれた小さな輪
        found.append((length >= MAJOR * unit, length, points))
    found = _without_scraps(reference, found, STUB * unit, along)
    found = _without_loose_steps(reference, found, LOOSE * unit, figure)
    # 切れ端を除いたあとに向かい合って残った端をつなぐ
    left = [p for _, _, p in found]
    joined = _link(left, LAST_GAP * unit, LAST_TURN, accept=_clear_between(left, (w, h)))
    # 止まった端は、元の絵で同じ境が続く所まで延ばし、出会った端どうしを 1 本にする
    if carry:
        joined = _link(_carry_on(reference, joined, scene), CARRY_NEAR + 1.0, LAST_TURN)
        if not scene:
            joined = _over_gaps(reference, joined)
    found = [(length >= MAJOR * unit, length, p) for p in joined for length in [sum(math.dist(a, b) for a, b in zip(p, p[1:]))]]
    found.sort(key=lambda item: (not item[0], -item[1], item[2][0][1], item[2][0][0]))
    out = [p for _, _, p in found]
    if figure:
        # 小さく写った目は、瞳とまつ毛が 1 つの暗い塊で、線の芯が取れない。芯の線が無い所だけ、塊の縁を目の線として足す
        out += [m for m in face_lines(reference, out, protect_least=0.0)
                if not (_loop(m, sum(math.dist(a[:2], b[:2]) for a, b in zip(m, m[1:])), unit) and _color_step(reference, m))]
    return out, sum(major for major, _, _ in found)


# 線の続き。線の元は色の境を 1 つの強さで選ぶので、同じ物の縁でも、境の色が薄くなる所と、描かれた線の芯が色の境へ替わる所で線が途中で
# 終わり、窓の枠・巾木・カーテンの縁が切れて、同じ縁に短い線が並んだ。止まった端の先に、同じ向き・同じ色の境が元の絵で続いているかを
# 1 画素ずつ測り、続いている所だけ線を延ばす。続きの無い所へは延ばさない（形を推し量って足さない）
CARRY_SIGMA = 1.4     # 色の境を測るぼかし（画素。EDGE_SIGMA と同じ）
CARRY_BACK = 12       # 端から戻ってこの長さ（画素）の境の色の差を、続きの見本にする（私の推測）
CARRY_LEAST = 0.6     # 続きとみる色の差の下限（Lab、1 画素あたり。私の推測）
CARRY_SHARE = 0.3     # 続きとみる色の差の、見本に対する割合の下限（私の推測）
CARRY_ALIKE = 0.8     # 続きとみる、色の差の向きの揃い（cos。私の推測）
CARRY_CREST = 1.15    # 3 画素脇の色の差が、線の所のこの倍より大きければ、隣の別の境に寄っているので止める（私の推測）
CARRY_MISS = 3        # 続きが見えない所をまたぐ長さの上限（画素。私の推測）
CARRY_MOST = 2.0      # 1 つの端から延ばす長さの上限（割合、短い辺。続きを測りながら進むので、回り続けないための止め）
CARRY_ALONE = 0.02    # ほかの線に届かない続きは、これより長いときだけ延ばす（割合、短い辺。私の推測）
CARRY_NEAR = 2.5      # ほかの線からこの画素の内に来たら、そこへ届いたとみて止める（並んで走る 2 本目にしない。私の推測）
CARRY_ROUND = 36      # 自分の線でも、端から道のりでこれ（画素）より離れた所へ戻ったら、輪が閉じたとみて止める（私の推測）
CARRY_SOFT = 0.015    # ぼけた縁・淡い縁の上を、ほかの線に届くまで延ばす長さの上限（割合、短い辺。私の推測）
ROUND_BACK = 0.75     # 両端の間が、道のりのこれ倍より近い線を、回り込む線とみる（私の推測）
CARRY_BEND = 0.25     # 1 画素ごとに、続きの向きへ寄せる割合（私の推測）
CARRY_TURN, CARRY_TURN_RUN = 0.77, 10   # 人の絵で、この長さ（画素）の内に向きがこれ（cos、40 度）より曲がる続きは、照りや髪の隙間の先を回り込む所なので、曲がる前で止める（私の推測）


# 窓の枠や板の継ぎ目のような長い直線は、光の当たり方で両脇の明るさが入れ替わる所で、色の差の向きが変わり、_carry_on が止まる
GAP_MOST = 0.045      # つなぐ隙間の上限（割合、短い辺。私の推測）
GAP_LINE = 0.06       # 両側の線の長さの下限（割合、短い辺。短い木目や汚れには効かせない。私の推測）
GAP_OFF = 2.0         # 両側の線の延長からの、相手の端のずれの上限（画素。私の推測）
GAP_LEAST = 0.35      # 隙間の縁とみる色の差の下限（Lab、1 画素あたり。私の推測）
GAP_SHARE = 0.75      # 隙間の点の、縁が測れる割合の下限（私の推測）


def _over_gaps(reference, lines):
    """同じ直線の上で向かい合って止まった 2 本を、間にも元の絵の縁が測れるときだけ 1 本にする（色の差の向きは問わない）。
    部位分けで人の外と分かる所だけに使う（色の差の向きを問わないので、人の中では、鼻筋の明暗の境のような線まで長くつながる）"""
    import numpy as np
    from scipy.ndimage import gaussian_filter, map_coordinates
    from skimage.color import rgb2lab

    from atelier.ai import phase_tools as pt

    labels = pt.parts_known(reference)
    if labels is None or np.asarray(labels).shape != (reference.height, reference.width):
        return lines
    outside = np.asarray(labels) == 0
    unit = min(reference.size)

    def out_of_figure(spot):
        x, y = np.rint(spot).astype(int).T
        return outside[y.clip(0, outside.shape[0] - 1), x.clip(0, outside.shape[1] - 1)].all()

    def end(points, last):
        """端の点と、外へ向かう向き。端の近くがまっすぐでなければ None"""
        d = _dense([p[:2] for p in points])
        d = np.asarray(d if last else d[::-1], np.float64)
        if len(d) < GAP_LINE * unit:
            return None
        tail = d[-int(GAP_LINE * unit):]
        way = tail[-1] - tail[0]
        size = float(np.hypot(*way))
        if size < 1.0:
            return None
        way /= size
        off = (tail - tail[0]) @ np.array([-way[1], way[0]])
        return (tail[-1], way) if np.abs(off).max() <= GAP_OFF and out_of_figure(tail) else None

    ends = [(i, last, *got) for i, p in enumerate(lines) for last in (True, False) for got in [end(p, last)] if got is not None]
    pairs = []
    for k, (i, li, a, u) in enumerate(ends):
        for j, lj, b, v in ends[k + 1:]:
            gap = b - a
            far = float(np.hypot(*gap))
            if i == j or not 1.0 < far <= GAP_MOST * unit or gap @ u <= 0 or gap @ v >= 0:
                continue
            if max(abs(gap[0] * u[1] - gap[1] * u[0]), abs(gap[0] * v[1] - gap[1] * v[0])) <= GAP_OFF:
                pairs.append((far, i, li, a, j, lj, b))
    if not pairs:
        return lines
    lab = rgb2lab(np.asarray(reference.convert("RGB"), np.float32) / 255.0)
    slope = np.stack([[gaussian_filter(lab[..., c], CARRY_SIGMA, order=o) for c in range(3)] for o in ((0, 1), (1, 0))])
    out = {i: list(p) for i, p in enumerate(lines)}
    used = set()
    for far, i, li, a, j, lj, b in sorted(pairs, key=lambda q: q[0]):
        if (i, li) in used or (j, lj) in used or i not in out or j not in out:
            continue   # つないだ先の線は、次に呼ばれたときの 1 本として扱う
        n = np.array([a[1] - b[1], b[0] - a[0]]) / far
        along = a + np.linspace(0, 1, int(far) + 2)[:, None] * (b - a)
        if not out_of_figure(along):
            continue
        best = np.zeros(len(along))
        for s in (-1.0, 0.0, 1.0):
            q = along + s * n
            step = sum(n[d] * np.stack([map_coordinates(slope[d, c], [q[:, 1], q[:, 0]], order=1, mode="nearest") for c in range(3)]) for d in (0, 1))
            best = np.maximum(best, np.hypot(np.hypot(step[0], step[1]), step[2]))
        if (best >= GAP_LEAST).mean() < GAP_SHARE:
            continue
        used |= {(i, li), (j, lj)}
        first = out[i] if li else out[i][::-1]
        second = out[j][::-1] if lj else out[j]
        out[i] = [tuple(p[:2]) for p in first] + [tuple(p[:2]) for p in second]
        del out[j]
        used |= {(i, True), (i, False)}
    return [out[i] for i in sorted(out)]


def _rooms(reference, lines):
    """線ごとの、半分より多くが部位分けで人の外と分かる所か（部位分けの無い絵では、どれも偽）"""
    import numpy as np

    from atelier.ai import phase_tools as pt

    labels = pt.parts_known(reference)
    if labels is None or np.asarray(labels).shape != (reference.height, reference.width):
        return [False] * len(lines)
    outside = np.asarray(labels) == 0
    out = []
    for line in lines:
        x, y = np.rint(np.asarray([p[:2] for p in line])).astype(int).T
        out.append(bool(outside[y.clip(0, outside.shape[0] - 1), x.clip(0, outside.shape[1] - 1)].mean() > 0.5))
    return out


def _carry_on(reference, lines, scene=False):
    """線の止まった端を、元の絵で同じ色の境が続いている所まで延ばす。ほかの線に届いたら、そこで止める。影と光の境の続きへは延ばさない"""
    import numpy as np
    from scipy import ndimage
    from skimage.color import rgb2lab

    if not lines:
        return lines
    w, h = reference.size
    unit = min(w, h)
    lab = rgb2lab(np.asarray(reference.convert("RGB"), np.float32) / 255.0)
    slope = np.stack([[ndimage.gaussian_filter(lab[..., c], CARRY_SIGMA, order=o) for c in range(3)] for o in ((0, 1), (1, 0))]).astype(np.float32)
    owner = np.full((h, w), -1, np.int32)   # 画素ごとの、通っている線の番号
    order = np.zeros((h, w), np.int32)      # 画素ごとの、その線の始まりからの道のり
    reach = math.ceil(CARRY_NEAR)
    disk = [(dy, dx) for dy in range(-reach, reach + 1) for dx in range(-reach, reach + 1) if math.hypot(dy, dx) <= CARRY_NEAR]
    disk.sort(key=lambda d: math.hypot(*d))

    def lay(points, name):
        x, y = np.rint(np.asarray(points)).astype(int).T
        owner[y.clip(0, h - 1), x.clip(0, w - 1)] = name
        order[y.clip(0, h - 1), x.clip(0, w - 1)] = np.arange(len(x))
    dense = [_dense([tuple(p[:2]) for p in line]) for line in lines]
    for i, d in enumerate(dense):
        lay(d, i)

    def step(x, y, nx, ny):
        """点 (x, y) の、向き (nx, ny) の色の差（Lab の 3 つ組）"""
        x0, y0 = min(max(int(x), 0), w - 2), min(max(int(y), 0), h - 2)
        fx, fy = min(max(x - x0, 0.0), 1.0), min(max(y - y0, 0.0), 1.0)
        near = slope[:, :, y0:y0 + 2, x0:x0 + 2]
        got = (near[..., 0, 0] * (1 - fx) + near[..., 0, 1] * fx) * (1 - fy) + (near[..., 1, 0] * (1 - fx) + near[..., 1, 1] * fx) * fy
        return got[0] * nx + got[1] * ny

    def other(x, y, own, tip=None):
        """そばを通る、ほかの線の点。tip（端の道のり）を渡すと、自分の線のうち端から離れた所も数える"""
        for dy, dx in disk:
            yy, xx = int(round(y)) + dy, int(round(x)) + dx
            if 0 <= yy < h and 0 <= xx < w and owner[yy, xx] >= 0 and (
                    owner[yy, xx] != own or (tip is not None and abs(int(order[yy, xx]) - tip) > CARRY_ROUND)):
                return xx, yy
        return None

    def walk(i, at_end):
        d = dense[i] if at_end else dense[i][::-1]
        x, y = d[-1]
        tip = len(d) - 1 if at_end else 0
        if other(x, y, i, tip) is not None:
            return [], False   # もうほかの線に届いている
        tx, ty = _tangent(d, True, reach=10.0)
        back = d[-CARRY_BACK:]
        sample = np.mean([step(px, py, -ty, tx) for px, py in back], axis=0)
        strong = float(np.linalg.norm(sample))
        if strong < CARRY_LEAST:
            return [], False   # 色の境ではない線（同じ色の中の細い線）の先は測れない
        sample /= strong
        least = max(CARRY_LEAST, CARRY_SHARE * strong)
        out, good, touched, ways = [], 0, False, [(tx, ty)]
        for _ in range(int(CARRY_MOST * unit)):
            nx, ny = -ty, tx
            best = None
            for off in (0.0, 0.5, -0.5, 1.0, -1.0):
                px, py = x + tx + off * nx, y + ty + off * ny
                power = float(step(px, py, nx, ny) @ sample)
                if best is None or power > best[0] + 0.02 * strong:
                    best = (power, px, py)
            power, px, py = best
            if not (0 <= px <= w - 1 and 0 <= py <= h - 1):
                touched = True   # 絵の端まで届いた
                break
            size = float(np.linalg.norm(step(px, py, nx, ny)))
            side = max(float(step(px + s * nx, py + s * ny, nx, ny) @ sample) for s in (-3.0, 3.0))
            run = math.hypot(px - x, py - y) or 1.0
            tx, ty = tx * (1 - CARRY_BEND) + CARRY_BEND * (px - x) / run, ty * (1 - CARRY_BEND) + CARRY_BEND * (py - y) / run
            run = math.hypot(tx, ty)
            tx, ty, x, y = tx / run, ty / run, px, py
            out.append((x, y))
            ways.append((tx, ty))
            back = ways[max(0, len(ways) - 1 - CARRY_TURN_RUN)]
            if not scene and tx * back[0] + ty * back[1] < CARRY_TURN:
                # 曲がり始めた所まで戻って止める
                bend = next(k for k, q in enumerate(ways) if tx * q[0] + ty * q[1] < CARRY_ALIKE and k >= len(ways) - 1 - CARRY_TURN_RUN)
                return out[:min(good, bend)], False
            hit = other(x, y, i, tip)
            if hit is not None:
                out.append((float(hit[0]), float(hit[1])))
                touched, good = True, len(out)
                break
            if power >= least and power >= CARRY_ALIKE * size and side <= CARRY_CREST * power:
                good = len(out)
            elif len(out) - good >= CARRY_MISS:
                break
        return out[:good], touched and good == len(out)

    grown = [[tuple(p) for p in line] for line in lines]
    ways = [(i, e) for i in sorted(range(len(lines)), key=lambda i: -len(dense[i]))
            if len(dense[i]) >= CARRY_BACK and math.dist(dense[i][0], dense[i][-1]) >= 1.0 for e in (True, False)]
    found = [(i, e, *walk(i, e)) for i, e in ways]
    found = [f for f in found if len(f[2]) >= 2 and (f[3] or len(f[2]) >= CARRY_ALONE * unit)]
    if found:
        from atelier.ai import focus_lines
        # ぼけた色の移り変わり（玉ぼけ、日だまりの縁、床の影、布の照り）は、続いていても物の線にならない。くっきりした縁の先の、
        # ほかの線まであと少しの所か、まっすぐ届く所（巾木の上の縁）だけは、柔らかくても届かせる。人の外では、淡い縁（木漏れ日、壁と床の影）の先へも延ばさない
        known, ahead = focus_lines.widths(reference, lines), focus_lines.widths(reference, [f[2] for f in found])
        near = CARRY_SOFT * unit
        room = _rooms(reference, [f[2] for f in found]) if not scene else [False] * len(found)

        def fades(line, more, reaches, got, outside):
            soft = focus_lines.blurred(got, known)
            if scene:   # 人のいない場面では、ぼけた続きも、元の線の半分までで届くなら物の縁（廊下の角、車の屋根）
                return soft and (not reaches or 2 * len(more) > len(dense[line]))
            far = not reaches or len(more) > near
            return (soft and far and (not reaches or focus_lines._bow(more) > focus_lines.STRAIGHT)) or (outside and far and focus_lines.pale(got))
        found = [f for f, g, outside in zip(found, ahead, room)
                 if not (focus_lines.blurred(known[f[0]], known) or fades(f[0], f[2], f[3], g, outside))]
        if not scene:
            # ぼけた線（このあと focus_lines.sharp が外す）へはつながない。鼻筋の陰の境が、鼻の先の短い線と 1 本になって残った
            soft = {i for i, g in enumerate(known) if focus_lines.blurred(g, known)}
            met = [other(*f[2][-1], f[0]) if f[3] else None for f in found]
            found = [f for f, q in zip(found, met) if q is None or owner[q[1], q[0]] not in soft]
    if found:
        shade = _shade_of(reference, [f[2] if len(f[2]) >= 3 else f[2] + [f[2][-1]] for f in found], scene)
        closed = set()
        for (i, at_end, more, _), dark in zip(found, shade):
            if len(more) >= 6 and dark.mean() > 0.5:
                continue   # 影と光の境の続き
            free = [q for q in more[:-1] if other(*q, i) is None]   # 先に延ばした線がもう通っている
            if len(free) < 0.5 * (len(more) - 1):
                continue
            more = [tuple(map(float, q)) for q in more]
            at = tuple(int(round(v)) for v in more[-1])
            if owner[min(max(at[1], 0), h - 1), min(max(at[0], 0), w - 1)] == i:   # 輪が閉じる線は、片方の端だけを延ばす（同じ縁を 2 周しない）
                if i in closed:
                    continue
                closed.add(i)
            longer = grown[i] + more if at_end else more[::-1] + grown[i]
            if not scene and _rounds_light(reference, longer) and not _rooms(reference, [longer])[0]:
                continue   # 人の外では、明るい窓の小窓のような物の縁も回り込む
            grown[i] = longer
            lay(more[:-1] or more, i)
    return [type(line)(p) if type(line) is not list else p for line, p in zip(lines, grown)]


CLOSER_ZOOM = 2        # 目と口の周りを大きくしてなぞる倍率。模型の絵 2 枚と library の絵 8 枚の目の周りで、元絵の縁に線がある割合が 0.53 から 0.86 に、
#                      線が縁に乗る割合が 0.61 から 0.72 に上がった。3 倍（0.93・0.74）は、瞳と白目の中に細かい切れ端が増えた
CLOSER_SIDE = 500      # 大きくした切り出しの辺の下限（画素）。短い線を選ぶ長さは絵の辺の割合なので、切り出しが小さいと切れ端が残る（私の推測）
CLOSER_FACE = 0.2      # 目の間がこの割合（短い辺）より広い顔は、元の大きさで目の形が取れるので、大きくしない（私の推測）
CLOSER_LEAST = 16      # 目の間がこれ（画素）より狭い顔は、大きくしても形が無い（私の推測）
CLOSER_EYE = (0.42, 0.62, 0.32)     # 目の囲みの、中心から縁まで（横、上、下。目の間の倍）。上は眉まで入れる（目の点から眉の上の端まで、見本で 0.40〜0.50。私の推測）
CLOSER_LID = 0.30             # 目より下で、目の形がある所の中心から縁まで（横。目の間の倍。私の推測）
CLOSER_BROW = 0.25            # 目より上で、これ（目の間の倍）より短い線は引かない（私の推測）
CLOSER_MOUTH = (0.65, 0.40, 0.25)   # 口の囲みの、目の間の真ん中から下への距離と、中心から縁まで（横、縦。目の間の倍。私の推測）
CLOSER_BESIDE = 2.5    # 替えない線からこの画素の内を並んで走る、大きくしてなぞった線は、2 本目として引かない（私の推測）
CLOSER_LOST = 4.0     # 大きくしてなぞったどの線からも、これ（画素）より離れている元の線は、拾えなかった別の線とみる（私の推測）
CLOSER_IRIS = 0.24     # 目の中心から、瞳とまぶたの形がある所の縁まで（横。目の間の倍。私の推測）
CLOSER_SURE = 0.3      # これ（目の間の倍）より長く続く線を、まぶた・瞳・眉の形になっている線とみる（私の推測）
CLOSER_ENOUGH = 0.8    # 元のなぞりの長い線が、大きくしたなぞりのこれ倍あれば足りている（私の推測）
CLOSER_BROWS = 0.5     # これ（目の間の倍）より長い、横に渡る線を眉とみる（私の推測）
CLOSER_WHOLE = 0.3     # 囲みから出る所がこれ（目の間の倍）より短い線は、縁で切らない（私の推測）
MOUTH_GAP = 0.2          # 口の線の切れ目としてつなぐ長さの上限（2 つの目の間の倍。私の推測）
MOUTH_CORNER = 15.0    # 口の端の点とみる、上下の肌との明るさの差（私の推測）
MOUTH_WIDE = 0.4         # 口の端の点までつなぐ長さの上限（2 つの目の間の倍。口の幅ほど。筋があることは肌と比べて確かめる。私の推測）
MOUTH_FAINT = 0.8      # 口の端の点へ続く薄い筋とみる、何も無い肌との深さの差の下限（測った絵では筋が 1.3、肌が 0.1。値は私の推測）
MOUTH_DIP, MOUTH_SIDE = 1.5, 2.5   # 切れ目に線が続いているとみる、両脇（この画素だけ離れた所）との明るさの差の下限（私の推測）
RING_SIGMA = 0.8       # 開いた輪を閉じるときに、色の境を測るぼかし（画素。私の推測）
RING_BEND = 1.4        # 輪になりかけた線とみる、線の長さの下限（両端の間の倍。閉じた口の弧は 1.1 ほど。私の推測）
RING_STEP = 3.0        # 縁が続いているとみる、色の差の下限（Lab、1 画素あたり。私の推測）
RING_LONG = 3.0        # 閉じる線の長さの上限（両端の間の倍。私の推測）
CLOSER_SNAP = 5.0      # 囲みの縁で切れた線の端どうしをつなぐ距離の上限（画素。私の推測）


def closer_boxes(points, size):
    """体の点（left_eye、right_eye）から、大きくしてなぞる囲み（目 2 つと口）を返す。点がそろわない絵・大きな顔では空"""
    a, b = (points or {}).get("left_eye"), (points or {}).get("right_eye")
    if a is None or b is None:
        return []
    a, b = sorted(((float(a[0]), float(a[1])), (float(b[0]), float(b[1]))))
    gap = math.dist(a, b)
    if not CLOSER_LEAST <= gap <= CLOSER_FACE * min(size):
        return []
    tx, ty = (b[0] - a[0]) / gap, (b[1] - a[1]) / gap
    down, mw, mh = CLOSER_MOUTH
    ew, eu, ed = CLOSER_EYE
    mouth = ((a[0] + b[0]) / 2 - ty * down * gap, (a[1] + b[1]) / 2 + tx * down * gap)
    out = []
    for (x, y), (hw, up, low) in ((a, (ew, eu, ed)), (b, (ew, eu, ed)), (mouth, (mw, mh, mh))):
        box = (max(0.0, x - hw * gap), max(0.0, y - up * gap), min(size[0] - 1.0, x + hw * gap), min(size[1] - 1.0, y + low * gap))
        if box[2] - box[0] >= 4 and box[3] - box[1] >= 4:
            out.append(box)
    return out


def _split_at(path, boxes, inside):
    """道を囲みの縁で切り、囲みの内（inside が偽なら外）の所だけを (点の列, 始めが切り口か, 終わりが切り口か) で返す"""
    import numpy as np
    dense = _dense(path)
    keep = [any(b[0] <= x <= b[2] and b[1] <= y <= b[3] for b in boxes) == inside for x, y in dense]
    if all(keep):
        return [(path, False, False)]
    if not any(keep):
        return []
    return [([tuple(q) for q in dense[i:j]], i > 0, j < len(dense)) for i, j in _runs(np.array(keep)) if j - i >= 2]


def _enough(lines, fine, box, apart):
    """元の大きさのなぞり（lines）で、目の囲み（box）の形が足りているか。まぶたと瞳が長い線で取れている目を、大きくしたなぞり（fine）の
    短い線に替えると、画素の粗い絵では、まぶたと瞳の丸が斜めの切れ端の絡まりになった。大きくしたなぞりだけが拾った、横に渡る長い線
    （眉。縦の線は前髪の筋）が 1 本でもあれば、足りていない"""
    import numpy as np
    from scipy.spatial import cKDTree

    def runs(paths, zone, least=CLOSER_SURE):
        found = [_dense(run) for p in paths for run, _, _ in _split_at(p, [zone], True)]
        return [run for run in found if len(run) > least * apart]
    x, y = (box[0] + box[2]) / 2, box[3] - CLOSER_EYE[2] * apart
    core = (x - CLOSER_EYE[0] * apart, y - CLOSER_EYE[2] * apart, x + CLOSER_EYE[0] * apart, box[3])
    if sum(map(len, runs(lines, core))) < CLOSER_ENOUGH * sum(map(len, runs(fine, core))):
        return False
    near = cKDTree([q[:2] for p in lines for q in _dense(p)])
    across = [run for run in runs(fine, box, CLOSER_BROWS) if abs(run[-1][0] - run[0][0]) > abs(run[-1][1] - run[0][1])]
    return all((near.query(np.asarray(run)[:, :2])[0] <= CLOSER_LOST).mean() > 0.5 for run in across)


def _whole_or_split(path, boxes, reach):
    """囲みの中が半分より多く、囲みの外へ出る所が reach より短い線は、切らずに 1 本のまま返す。ほかは _split_at と同じ。まぶたの線は
    囲みの段（目の高さ）のちょうど上を渡るので、縁で切ると 1 本のまぶたが短い切れ端に割れた"""
    runs = _split_at(path, boxes, True)
    if not runs or not (runs[0][1] or runs[0][2]):
        return runs
    out = [len(run) for run, _, _ in _split_at(path, boxes, False)]
    if max(out, default=0) <= reach and sum(len(run) for run, _, _ in runs) > sum(out):
        return [(path, False, False)]
    return runs


def close_up(points, eyes, size, paper=None):
    """小さく写った顔の (中心の横, 縦, 2 つの目の間, 大きさの比)。paper（線画の紙の大きさ）の座標で返す。比は、目の間が
    CLOSER_FACE（元の大きさで目の形が取れる顔）の何倍か。目の場所は、測れた瞳（eyes）、無ければ体の点から読む。
    どちらも無い絵・大きな顔では None"""
    spots = [e["iris"][:2] for e in eyes or []]
    if len(spots) != 2:
        spots = [(points or {}).get("left_eye"), (points or {}).get("right_eye")]
    if any(p is None for p in spots):
        return None
    a, b = spots
    gap = math.dist(a[:2], b[:2])
    ratio = gap / (CLOSER_FACE * min(size))
    if not 0 < ratio < 1:
        return None
    sx, sy = (paper[0] / size[0], paper[1] / size[1]) if paper else (1.0, 1.0)
    return float((a[0] + b[0]) / 2 * sx), float((a[1] + b[1]) / 2 * sy), float(gap * sx), float(ratio)


def _closed_rings(reference, inner, box):
    """口の囲みの中で、輪になりかけて片側が開いた線を、残りの縁の上で閉じる。開いた口の下の縁は、口の中と肌の色が近く、
    影と光の境とみて切られるので、口が「⊃」の形に割れて見えた（B-544）。両端の間に、色の境が続いて見える所だけを通す"""
    import numpy as np
    from scipy import ndimage
    from skimage import color
    from skimage.graph import route_through_array

    from atelier.ai import stroke_shapes as sh
    k = 2
    x0, y0, x1, y1 = (int(v) for v in (box[0] - 2, box[1] - 2, box[2] + 3, box[3] + 3))
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(reference.width, x1), min(reference.height, y1)
    part = reference.convert("RGB").crop((x0, y0, x1, y1))
    lab = color.rgb2lab(np.asarray(part.resize((part.width * k, part.height * k), 3)))
    step = np.sqrt(sum(ndimage.gaussian_gradient_magnitude(lab[..., c], RING_SIGMA * k) ** 2 for c in range(3))) * k   # 1 画素あたりの色の差
    out = []
    for path, start, end in inner:
        dense = np.asarray(_dense(path))
        length = sum(math.dist(a[:2], b[:2]) for a, b in zip(path, path[1:]))
        far = math.dist(path[0][:2], path[-1][:2])
        if start or end or far < 2 or length < RING_BEND * far or not (
                (dense >= (box[0], box[1])).all() and (dense <= (box[2], box[3])).all()):
            out.append([path, start, end])
            continue
        cells = np.clip(np.rint((dense - (x0, y0) + 0.5) * k - 0.5).astype(int), 0, (step.shape[1] - 1, step.shape[0] - 1))
        line = np.ones(step.shape, bool)
        line[cells[:, 1], cells[:, 0]] = False
        away = ndimage.distance_transform_edt(line)
        ends = [tuple(int(v) for v in cells[i][::-1]) for i in (-1, 0)]
        near = np.minimum(*(np.hypot(*(np.indices(step.shape) - np.reshape(e, (2, 1, 1)))) for e in ends))
        back = (away < 1.5 * k) & (near > 2 * k)   # 引いてある線の上を戻らない
        route, _cost = route_through_array(np.where(back, 1e4, 1 / (0.3 + step)), *ends, geometric=True)
        route = np.asarray(route)
        on = step[route[:, 0], route[:, 1]]
        if back[route[:, 0], route[:, 1]].any() or np.percentile(on, 20) < RING_STEP or len(route) > RING_LONG * far * k:
            out.append([path, start, end])
            continue
        xy = np.stack([(ndimage.gaussian_filter1d(route[:, a].astype(float), k, mode="nearest") + 0.5) / k - 0.5 + o for a, o in ((1, x0), (0, y0))], 1)
        whole = [tuple(q[:2]) for q in path] + [tuple(float(v) for v in q) for q in xy[1:-1]] + [tuple(path[0][:2])]
        out.append([type(path)(sh.rdp(whole, 0.3)), False, False])
    return out


def _eye_parts(boxes):
    """目の囲みを、目の高さより上（まぶたの端と眉まで入る幅）と、下（CLOSER_LID の幅）の 2 つずつに分ける。
    目より下の左右の脇は耳と頬の髪なので、元の線のままにする（囲みの縁で耳が細かく切れて、ぎざぎざの線の塊になった）"""
    apart = max(b[2] - b[0] for b in boxes) / (2 * CLOSER_EYE[0])   # 2 つの目の間
    out = []
    for x0, y0, x1, y1 in boxes:
        middle, across = y1 - CLOSER_EYE[2] * apart, (x0 + x1) / 2
        out += [(x0, y0, x1, middle), (across - CLOSER_LID * apart, middle, across + CLOSER_LID * apart, y1)]
    return out, apart


@figure.part("trace_lines.closer")
def closer(reference, lines, major, boxes):
    """目と口の囲みの中だけを、CLOSER_ZOOM 倍に大きくしてなぞった線に替える。小さく写った目と口は、線と線の間が数画素しか無く、
    元の大きさのなぞりでは瞳が切れ端になり、まぶたの線が落ちた。囲みの外の道は変えず、縁で切れた端どうしだけをつなぐ"""
    import numpy as np
    from PIL import Image
    from scipy.spatial import cKDTree

    from atelier.ai import stroke_shapes as sh
    if not boxes:
        return lines, major
    w, h = reference.size
    gap = max(b[2] - b[0] for b in boxes)
    # 囲みの周りも一緒になぞる（縁の線の向きと暗さを、囲みの外まで見て決める）
    half = CLOSER_SIDE / CLOSER_ZOOM / 2
    cx, cy = (min(b[0] for b in boxes) + max(b[2] for b in boxes)) / 2, (min(b[1] for b in boxes) + max(b[3] for b in boxes)) / 2
    hw = max(half, (max(b[2] for b in boxes) - min(b[0] for b in boxes)) / 2 + gap / 2)
    hh = max(half, (max(b[3] for b in boxes) - min(b[1] for b in boxes)) / 2 + gap / 2)
    x0, y0, x1, y1 = int(max(0, cx - hw)), int(max(0, cy - hh)), int(min(w, cx + hw)), int(min(h, cy + hh))
    k = CLOSER_ZOOM
    part = reference.convert("RGB").crop((x0, y0, x1, y1)).resize(((x1 - x0) * k, (y1 - y0) * k), Image.BICUBIC)
    fine, _ = paths(part, scale=1)   # もう大きくしてあるので、絵の端で小さく切れた囲みも重ねて大きくしない
    # 元の大きさへ戻してから、線の合わせ直しをもう一度掛ける。大きくした絵の 0.6 画素は元の 0.3 画素なので、画素の段がそのまま線に残り、
    # 前髪・頬・耳がぎざぎざの線になった
    fine = [type(p)(fit([((q[0] + 0.5) / k - 0.5 + x0, (q[1] + 0.5) / k - 0.5 + y0) for q in p])) for p in fine]
    least = CORE_LEAST / k
    # 口の囲みの縁を横切る線（あご・マフラーの縁・髪）は口の線ではないので、元のまま残す。目の囲みでは、まぶたや瞳が
    # 顔や髪の線と 1 本につながってなぞられているので、縁で切って替える
    mouth = boxes[-1:]
    apart = max(b[2] - b[0] for b in boxes[:-1]) / (2 * CLOSER_EYE[0])
    asked = [b for b in boxes[:-1] if not _enough(lines, fine, b, apart)]
    eyes = _eye_parts(asked)[0] if asked else []
    roof = min(b[3] for b in boxes[:-1]) - 2 * CLOSER_EYE[2] * apart   # 目の形がある所の上の端（2 つの目の高い方）
    boxes = eyes + mouth
    passing = set()
    for i, p in enumerate(lines):
        in_mouth = [any(b[0] <= x <= b[2] and b[1] <= y <= b[3] for b in mouth) for x, y in _dense(p)]
        if any(in_mouth) and not all(in_mouth):
            passing.add(i)
    kept = [q for i in passing for run, _, _ in _split_at(lines[i], eyes, False) for q in _dense(run)]
    kept = cKDTree(np.asarray(kept)) if kept else None
    inner = []
    for p in fine:
        for run, start, end in _whole_or_split(p, boxes, CLOSER_WHOLE * apart):
            length = sum(math.dist(a, b) for a, b in zip(run, run[1:]))
            if length < CLOSER_BROW * apart and all(q[1] < roof for q in run):
                continue   # 目より上の短い切れ端（前髪の中の筋）。眉はこれより長い
            if kept is not None and np.mean(kept.query(np.asarray(_dense(run)))[0] <= CLOSER_BESIDE) > 0.5:
                continue
            if length >= least:
                inner.append([type(p)(sh.rdp(run, 0.3)) if (start or end) else p, start, end])
    if not inner:
        return lines, major
    inner = _closed_rings(reference, mouth_lines(reference, inner, mouth[0], gap), mouth[0])
    # 口の囲みに掛かり、囲みの中で終わっていて、大きくしたなぞりでは拾えなかった線（鼻の短い線）は、元のまま残す。
    # 鼻は目の囲みと口の囲みの境に来るので、2 つにまたがる線も、囲みの中の線とみる。目の上の眉も同じ
    traced = cKDTree(np.asarray([q for p, _, _ in inner for q in _dense(p)]))
    wide = [(b[0] - 1, b[1] - 1, b[2] + 1, b[3] + 1) for b in boxes]
    lost = {i for i, p in enumerate(lines) if (_split_at(p, mouth, True) or all(q[1] < roof for q in p)) and _split_at(p, wide, True) == [(p, False, False)]
            and np.median(traced.query(np.asarray(_dense(p)))[0]) > CLOSER_LOST}

    def outer(p, boxes):
        """囲みの外の所と、目の形より上（眉と前髪）で、大きくしたなぞりが半分も拾えなかった所。短い切れ端を引かない高さなので、
        元の線をただ切ると、太い眉の縁と、その上の髪の束の線が消える（B-746）"""
        cut = _split_at(p, boxes, False)
        if cut == [(p, False, False)]:
            return cut
        dense = np.asarray([q[:2] for q in _dense(p)])
        keep = ~np.array([any(b[0] <= x <= b[2] and b[1] <= y <= b[3] for b in boxes) for x, y in dense])
        keep &= traced.query(dense)[0] > CLOSER_BESIDE   # 囲みの縁で切らなかった線が、外でも同じ所を引いている
        for a, b in _runs(~keep & (dense[:, 1] < roof)):
            if (traced.query(dense[a:b])[0] > CLOSER_BESIDE).mean() > 0.5:
                keep[a:b] = True
                above.extend(dense[a:b])
        return [([tuple(q) for q in dense[a:b]], a > 0, b < len(dense)) for a, b in _runs(keep) if b - a >= 2]

    above = []   # 元の線のまま残した、目の形より上の点
    rest = {i: outer(p, eyes if i in passing else boxes) for i, p in enumerate(lines) if i not in lost}
    if above:   # そこを並んで走る、大きくしてなぞった線は、2 本目として引かない
        above = cKDTree(np.asarray(above))
        inner = [e for e in inner if not all(q[1] < roof for q in e[0]) or (above.query(np.asarray(_dense(e[0]))[:, :2])[0] <= CLOSER_BESIDE).mean() <= 0.5]
    gates = [q for p, start, end in inner for q, cut in ((p[0], start), (p[-1], end)) if cut]
    first, second = [], []
    for i, p in enumerate(lines):
        if i in lost:
            (first if i < major else second).append(p)
            continue
        for run, start, end in rest[i]:
            if not (start or end):
                (first if i < major else second).append(p)
                continue
            if sum(math.dist(a, b) for a, b in zip(run, run[1:])) < CORE_LEAST:
                continue
            run = sh.rdp(run, 0.4)
            for cut, at_end in ((start, False), (end, True)):
                if not cut or not gates:
                    continue
                tip = run[-1 if at_end else 0]
                to = min(gates, key=lambda q: math.dist(q[:2], tip))
                if math.dist(to[:2], tip) <= CLOSER_SNAP:
                    run = run + [tuple(to[:2])] if at_end else [tuple(to[:2])] + run
            (first if i < major else second).append(type(p)(run))
    # 頬・耳・前髪の束のように囲みを通り抜ける 1 本の線は、大きくしたなぞりが拾わなかった所で穴にしない
    lids = [((b[0] + b[2]) / 2 - CLOSER_IRIS * apart, roof, (b[0] + b[2]) / 2 + CLOSER_IRIS * apart, b[3]) for b in asked]
    second += unbroken(lines, first + second + [p for p, _, _ in inner], lids)
    # 目と口の線は印を付け、主の線の濃さのまま一番細いペンで引く
    return first + second + [ClosePath(p) for p, _, _ in inner], len(first)


def within(before, after, major, box):
    """after（before の一部を替えた道）のうち、替えた所を box の中だけにした (道, 主の線の数)。box の外では before の線を残す。
    前髪の毛先を測る部品は、肌と髪の境をたどるので、目の脇まで見ると、耳と頬の輪郭まで毛先として引き直して切った"""
    same = {id(p) for p in before}
    kept = {id(p) for p in after}
    out = []   # (主の線か, 道)
    for i, path in enumerate(after):
        if id(path) in same:
            out.append((i < major, path))
            continue
        out += [(i < major, type(path)(run)) for run, _, _ in _split_at(path, [box], True)]
    first = [p for m, p in out if m]
    second = [p for m, p in out if not m]
    ends = [q for p in first + second if id(p) not in same for q in (p[0], p[-1])]
    for path in before:
        if id(path) in kept:
            continue
        for run, start, end in _split_at(path, [box], False):
            run = [tuple(q[:2]) for q in run]
            if len(run) < 2:
                continue
            for cut, at_end in ((start, False), (end, True)):
                tip = run[-1 if at_end else 0]
                to = min(ends, key=lambda q: math.dist(q[:2], tip)) if cut and ends else None
                if to is not None and 0 < math.dist(to[:2], tip) <= CLOSER_SNAP:
                    run = run + [tuple(to[:2])] if at_end else [tuple(to[:2])] + run
            second.append(type(path)(run))
    return first + second, len(first)


def refringe(before, after, major, points, size):
    """前髪を引き直した道（after）を、前髪の所だけに収めた (道, 主の線の数)。points と size は道と同じ紙の座標。目の点が無い絵では
    after のまま"""
    box = brow_box(points, size)
    if box is None:
        return after, major
    kept, first = within(before, after, major, box)
    return kept + unbroken(before, kept), first


def brow_box(points, size):
    """前髪を引き直してよい囲み（目の高さから上、両目の外の端まで）。点がそろわない絵では None"""
    a, b = (points or {}).get("left_eye"), (points or {}).get("right_eye")
    if a is None or b is None:
        return None
    gap = math.dist(a[:2], b[:2])
    left, right = min(a[0], b[0]) - CLOSER_EYE[0] * gap, max(a[0], b[0]) + CLOSER_EYE[0] * gap
    return (max(0.0, left), 0.0, min(size[0] - 1.0, right), float(max(a[1], b[1])))


def unbroken(before, after, skip=()):
    """before の線のうち、両側は after の線に残っているのに、途中だけどの線も通らなくなった所を、元の道のまま返す。
    線の一部を替える処理は、替えた先が拾わなかった所で 1 本の輪郭を切る。skip の囲みの中（目の形のように、作り直した所）は戻さない"""
    import numpy as np
    from scipy.spatial import cKDTree

    if not before or not after:
        return []
    drawn = cKDTree(np.concatenate([np.asarray([q[:2] for q in _dense(p)]) for p in after if len(p) >= 2]))
    out = []
    for path in before:
        if len(path) < 2:
            continue
        dense = np.asarray([q[:2] for q in _dense(path)])
        far = drawn.query(dense)[0]
        lost = far > CLOSER_BESIDE
        if not lost.any() or lost.all():
            continue
        shut = math.dist(dense[0], dense[-1]) < 2.0
        for a, b in _runs(lost):
            if b - a < 2 or ((a == 0 or b == len(dense)) and not shut):
                continue
            if far[a:b].max() <= 2 * CLOSER_BESIDE < (b - a) / 4:
                continue   # すぐ脇を、替えた線がずっと並んで走っている（同じ縁を 2 本にしない）
            run = dense[a:b]
            if any(((run >= s[:2]) & (run <= s[2:])).all(1).mean() > 0.5 for s in skip):
                continue
            # 残っている線に触れる所まで、両側へ延ばす
            hole = b - a
            while a > 0 and far[a] > 1.0 and far[a - 1] <= far[a]:
                a -= 1
            while b < len(dense) and far[b - 1] > 1.0 and far[b] <= far[b - 1]:
                b += 1
            if b - a - hole > max(hole, 4 * CLOSER_BESIDE):
                continue   # 触れるまでが穴より長いのは、切れ目でなく、替えた線がすぐ脇を並んで走る途中で少し離れただけの所
            run = [tuple(map(float, q)) for q in dense[a:b]]
            ends = [tuple(map(float, drawn.data[drawn.query(q)[1]])) for q in (run[0], run[-1])]
            out.append([ends[0]] + run + [ends[1]])
    return out


@figure.part("trace_lines.mouth_lines")
def mouth_lines(reference, inner, box, gap):
    """口の線の切れ目をつなぐ。閉じた口は真ん中が細く薄く、なぞりが 2 本に切れて口が割れて見えた。
    向かい合う端の間に、両脇より暗い筋が元の絵で続いているときだけ、その筋の上をつなぐ（筋が無い口の隙間は、つながない）"""
    import numpy as np
    from scipy import ndimage

    from atelier.ai import stroke_shapes as sh
    lum = ndimage.gaussian_filter(np.asarray(reference.convert("L"), np.float32), 0.6)

    def at(q):
        return ndimage.map_coordinates(lum, [q[:, 1], q[:, 0]], order=1, mode="nearest")

    def follow(p, q):
        """端 p から端 q まで一番暗い所をたどった点と、点ごとの、両脇より暗い深さ"""
        n = max(3, int(math.dist(p, q)) + 1)
        t = np.linspace(0, 1, n)[:, None]
        way = np.asarray(p) * (1 - t) + np.asarray(q) * t
        d = (np.asarray(q) - p) / math.dist(p, q)
        side = np.array([-d[1], d[0]])
        steps = np.arange(-1.5, 1.51, 0.25)
        rows = np.stack([at(way + s * side) for s in steps]) + 0.5 * np.abs(steps)[:, None]
        off = ndimage.gaussian_filter1d(steps[rows.argmin(0)], 1.0)
        off[0] = off[-1] = 0.0
        line = way + off[:, None] * side
        return line, np.minimum(at(line + MOUTH_SIDE * side), at(line - MOUTH_SIDE * side)) - at(line)

    def seam(p, q, corner):
        """端 p から端 q までの筋の点。両脇より暗い筋が続いていなければ None。端の点とつなぐ所（corner）は、薄い筋でも、
        上下の何も無い肌を同じようにたどった深さより確かに深ければ、続いているとみる"""
        line, dip = follow(p, q)
        good = (dip >= MOUTH_DIP).mean() >= 0.8
        if not good and corner and len(dip) > 8:
            skin = [np.median(follow((p[0], p[1] + k), (q[0], q[1] + k))[1][3:-3]) for k in (-7, -6, -5, 5, 6, 7)]
            good = np.median(dip[3:-3]) >= max(0.0, *skin) + MOUTH_FAINT and (dip[3:-3] > 0).all()
        return [tuple(float(v) for v in z) for z in line] if good else None

    def inside(p):
        return all(box[0] <= x <= box[2] and box[1] <= y <= box[3] for x, y in (q[:2] for q in p))

    whole = [e for e in inner if not (e[1] or e[2]) and e[0][0] != e[0][-1] and inside(e[0])]
    rest = [e for e in inner if not any(e is m for m in whole)]
    corners = [[type(whole[0][0])(c), False, False] for c in _mouth_corners(lum, [e[0] for e in inner], box)] if whole else []
    whole += corners   # 線として拾えないほど短い口の端。ほかの線とつながらなければ、最後に外す
    while True:
        best = None
        for i, (a, _, _) in enumerate(whole):
            for j, (b, _, _) in enumerate(whole):
                if i == j:
                    continue
                # 左の線の右端から、右の線の左端へ
                left = a if a[0][0] <= a[-1][0] else type(a)(a[::-1])
                right = b if b[0][0] <= b[-1][0] else type(b)(b[::-1])
                p, q = tuple(left[-1][:2]), tuple(right[0][:2])
                far = math.dist(p, q)
                corner = any(a is c[0] or b is c[0] for c in corners)
                if not 0 < q[0] - p[0] or far > (MOUTH_WIDE if corner else MOUTH_GAP) * gap or abs(q[1] - p[1]) > 0.6 * (q[0] - p[0]):
                    continue
                if (best is None or far < best[0]) and (line := seam(p, q, corner)) is not None:
                    best = (far, i, j, left, line, right)
        if best is None:
            return rest + [e for e in whole if not any(e is c for c in corners)]
        _, i, j, left, line, right = best
        joined = type(left)(sh.rdp([tuple(q[:2]) for q in left] + line[1:-1] + [tuple(q[:2]) for q in right], 0.3))
        whole = [e for k, e in enumerate(whole) if k not in (i, j)] + [[joined, False, False]]


def _mouth_corners(lum, lines, box):
    """口の囲みの中の、線になっていない濃い点を [左端, 右端] の短い線で返す。小さく写った口は、端の点だけが濃く、真ん中は薄い。
    点は線として拾うには短く、なぞりから落ちて、口が片側の短い線 1 本になった（B-520）"""
    import numpy as np
    from scipy import ndimage

    y0, y1 = max(0, int(box[1])), int(box[3]) + 1
    x0, x1 = max(0, int(box[0])), int(box[2]) + 1
    part = lum[y0:y1, x0:x1]
    # 上下の両方より暗い所（あごの線やマフラーの縁は、片側だけが明るい）
    up, down = (ndimage.shift(part, (k, 0), order=0, mode="nearest") for k in (3, -3))
    spots, count = ndimage.label(np.minimum(up, down) - part >= MOUTH_CORNER, np.ones((3, 3)))
    placed = np.asarray([q for p in lines for q in _dense(p)], np.float64).reshape(-1, 2)
    out = []
    for k in range(1, count + 1):
        ys, xs = np.nonzero(spots == k)
        a, b = xs.argmin(), xs.argmax()
        if xs[a] == xs[b] or xs[a] == 0 or xs[b] == part.shape[1] - 1:
            continue
        ends = [(float(xs[i] + x0), float(ys[xs == xs[i]].mean() + y0)) for i in (a, b)]
        mid = np.asarray(ends).mean(0)
        if len(placed) and np.hypot(*(placed - mid).T).min() <= CLOSER_BESIDE:
            continue   # もう線がある
        out.append(ends)
    return out


def _reach(lines, gap):
    """線の端を、端の向きの先 gap 画素の内にあるほかの線まで延ばす。描かれた線の芯は分かれ目の手前で抜けやすく、
    そのままでは、触れているはずの髪の束・服の縁・指の付け根に隙間が空く"""
    import numpy as np
    from scipy.spatial import cKDTree

    dense = [np.asarray(_dense(p), np.float64) for p in lines]
    if len(dense) < 2:
        return lines
    spots = np.concatenate(dense)
    owner = np.repeat(np.arange(len(dense)), [len(d) for d in dense])
    tree = cKDTree(spots)
    out = []
    for i, line in enumerate(lines):
        line = [tuple(p[:2]) for p in line]
        if math.dist(line[0], line[-1]) >= 1.0:
            for at_end in (False, True):
                end, toward = np.asarray(line[-1 if at_end else 0]), _tangent(line, at_end)
                near = np.asarray(tree.query_ball_point(end, gap), int)
                near = near[owner[near] != i]
                if not len(near):
                    continue
                step = spots[near] - end
                far = np.hypot(*step.T)
                if far.min() < 1.0:
                    continue   # もう触れている
                ahead = (step @ np.asarray(toward)) / far
                good = ahead >= REACH_TURN
                if good.any():
                    k = near[good][np.argmin(far[good] * (2.0 - ahead[good]))]
                    line.insert(len(line) if at_end else 0, tuple(map(float, spots[k])))
        out.append(line)
    return out


def _stamp(near, heading, x, y, disk, way):
    """線の点ごとに disk（ずれの並び）の形を押して near を真にし、way があれば線の向きも書く。重なる所は後の点の向きが残る。
    ずれ 1 つずつ書くと 1 枚で 20 万回を超え、表が筆を動かしている間は 1 回ごとに画面の側と順番待ちになって裏が止まって見えた"""
    import numpy as np

    h, w = near.shape
    dy, dx = np.asarray(disk).T[:, :, None]
    rows, cols = (y[None] + dy).clip(0, h - 1).ravel(), (x[None] + dx).clip(0, w - 1).ravel()
    near[rows, cols] = True
    if way is not None:
        heading[rows, cols] = np.tile(way, (len(disk), 1))


def _without_scraps(reference, found, short, along=None):
    """(主か, 長さ, 道) の並びから、長い線のすぐ脇の短い切れ端と、置いた線に並んで走る 2 本目を除いた物。
    どの長い線からも離れた短い線（鼻・口・へそ）は残す。along は _trim_doubles と同じ（向きの内積がそれ以上の所だけを脇とみる）"""
    import numpy as np

    from atelier.ai import valley_lines

    w, h = reference.size
    near = np.zeros((h, w), bool)
    heading = np.zeros((h, w, 2), np.float32) if along is not None else None
    disk = [(dy, dx) for dy in range(-CORE_SCRAP, CORE_SCRAP + 1) for dx in range(-CORE_SCRAP, CORE_SCRAP + 1)]
    kept = []
    for item in sorted(found, key=lambda item: -item[1]):
        dense = _dense(item[2])
        x, y = np.rint(np.asarray(dense)).astype(int).T
        x, y = x.clip(0, w - 1), y.clip(0, h - 1)
        beside = near[y, x]
        if along is not None:
            way = _headings(dense)
            beside = beside & (np.abs((heading[y, x] * way).sum(1)) >= along)
        if item[1] < short and beside.mean() >= CORE_SHORT:
            # 端の数画素はほかの線に触れるのが当たり前。はっきり描かれた短い線は、端を除いて数える（鼻の先の折れた短い線が消えた）
            inner = beside[CORE_SCRAP + 1:-(CORE_SCRAP + 1)]
            if not len(inner) or inner.mean() >= CORE_SHORT or valley_lines.darkness(reference, [item[2]])[0] < SHORT_DARK:
                continue
        elif beside.mean() >= CORE_BESIDE:
            continue
        kept.append(item)
        _stamp(near, heading, x, y, disk, way if along is not None else None)
    return kept


def _without_loose_steps(reference, found, short, figure=True):
    """どの線にも触れない short より短い線のうち、描かれた線ではない物（色の段、照りの縁）を除いた物。鼻・口・へそは描かれた線なので残る"""
    import numpy as np
    from scipy.spatial import cKDTree

    from atelier.ai import valley_lines

    little = [k for k, item in enumerate(found) if item[1] < short]
    if not little or len(found) < 2:
        return found
    dense = [np.asarray(_dense(item[2]), np.float64) for item in found]
    owner = np.repeat(np.arange(len(dense)), [len(d) for d in dense])
    tree = cKDTree(np.concatenate(dense))
    dark = valley_lines.darkness(reference.convert("RGB"), [found[k][2] for k in little])
    zone = _mark_zone(_work(reference)[0]) if figure else None
    drop = set()
    for k, depth in zip(little, dark):
        least = LOOSE_FAR
        if zone is not None:
            x, y = np.mean(dense[k], axis=0)
            if zone[min(int(y * zone.shape[0] / reference.height), zone.shape[0] - 1), min(int(x * zone.shape[1] / reference.width), zone.shape[1] - 1)]:
                least = LOOSE_DARK
        around = {int(owner[j]) for near in tree.query_ball_point(dense[k], CORE_SCRAP + 1) for j in near}
        ring = math.dist(found[k][2][0], found[k][2][-1]) < 4.0   # ボタンや瞳のような閉じた小さな輪は形の線
        if depth < least and around == {k} and not ring and _step_height(reference, found[k][2]) < CLEAR_STEP:
            drop.add(k)
    return [item for k, item in enumerate(found) if k not in drop]


def _dense(points):
    from atelier.ai import stroke_shapes as sh

    return sh.densify(points, 1.0) + [tuple(points[-1])]


def _mark_zone(rgb):
    """顔の印を探してよい所（bool の配列、rgb の大きさ）: 主役の形の中で、主役の高さの上から MARK_TOP の内。主役が取れなければ None。
    主役はラフ画と同じ取り方（縁の色と行ごとの左右の縁の色から離れた所）。紙との差の取り方（phase_tools.subject_mask）は、
    上から下へ色の変わる背景（夜空から雪の床）で絵の全部を主役にした"""
    import numpy as np
    from PIL import Image
    from skimage import color
    from atelier.ai import rough_strokes
    edges, _k = rough_strokes.outline_edges(rgb)
    small, _k = rough_strokes._work_image(rgb)
    sub = rough_strokes.subject_mask(color.rgb2lab(np.asarray(small, np.float32) / 255.0), edges)
    if sub is None:
        return None
    m = np.asarray(Image.fromarray(sub.astype(np.uint8) * 255).resize(rgb.size, Image.NEAREST)) > 0
    rows = np.flatnonzero(m.any(axis=1))
    if not len(rows):
        return None
    zone = m.copy()
    zone[int(rows[0] + MARK_TOP * (rows[-1] - rows[0] + 1)):] = False
    return zone


@figure.part("trace_lines.face_lines")
def face_lines(reference, paths, protect_least=None) -> list:
    """顔の目・眉の形の線（元の大きさの道。MarkPath）。顔の中の暗い形（まつ毛の塊・眉）の縁と、白目と瞳の境（瞳の輪とハイライトの抜き）を、
    元の画素のまま等高線でなぞる。paths のうち長い線（protect_least より長い。顔と髪の輪郭）の近くは、その線が受け持つので引かない。
    前の測る大きさ（長い辺 1024 画素）に縮めた絵では、全身の絵の目は 20 画素ほどの塊になり、細線化すると眉が点に、目が数本の切れ端の落書きになった"""
    import numpy as np
    from PIL import Image, ImageDraw
    from scipy import ndimage
    from skimage import color, measure

    from atelier.ai import stroke_shapes as sh

    rgb, _scale = _work(reference)
    zone = _mark_zone(rgb)
    if zone is None or not zone.any():
        return []
    w, h = reference.size
    u = min(w, h)
    zone = np.asarray(Image.fromarray(zone.astype(np.uint8) * 255).resize((w, h), Image.NEAREST)) > 0
    rows, cols = np.flatnonzero(zone.any(axis=1)), np.flatnonzero(zone.any(axis=0))
    pad = FACE_NEAR + 2
    X0, X1 = max(0, cols[0] - pad), min(w, cols[-1] + pad + 1)
    Y0, Y1 = max(0, rows[0] - pad), min(h, rows[-1] + pad + 1)
    lab = color.rgb2lab(np.asarray(reference.convert("RGB").crop((X0, Y0, X1, Y1)), np.float32) / 255.0)
    L = ndimage.gaussian_filter(lab[..., 0], FACE_SIGMA)
    chroma = np.hypot(lab[..., 1], lab[..., 2])
    inside = zone[Y0:Y1, X0:X1]
    # 引かない所: 長い道（顔と髪の輪郭）の近く
    least = (MAJOR * u) if protect_least is None else protect_least
    sheet = Image.new("L", (X1 - X0, Y1 - Y0), 0)
    pen = ImageDraw.Draw(sheet)
    for path in paths:
        if len(path) >= 2 and sum(math.dist(a[:2], b[:2]) for a, b in zip(path, path[1:])) >= least:
            pen.line([(p[0] - X0, p[1] - Y0) for p in path], fill=255, width=1)
    taken = np.asarray(sheet) > 0
    gap = ndimage.distance_transform_edt(~taken) if taken.any() else np.full(inside.shape, np.inf)
    far = gap > FACE_NEAR
    disk = ndimage.generate_binary_structure(2, 1)
    # 暗い形の縁は、明るい側が肌・白目・明るい髪（青みの強い髪の照りは除く）のときだけ引く（髪の中の濃淡を目の線にしない）
    light = ndimage.binary_dilation((lab[..., 0] > FACE_LIGHT) & (lab[..., 2] > FACE_BLUE), disk, iterations=FACE_NEAR)
    # 瞳の輪は、明るい側が白目・ハイライト（肌より明るく色の無い所）のときだけ引く（肌の影の境を瞳にしない）
    white = ndimage.binary_dilation((lab[..., 0] > FACE_WHITE) & (chroma < FACE_GRAY), disk, iterations=FACE_NEAR)
    H, W = inside.shape
    placed = np.zeros_like(inside)   # 置いた顔の線から FACE_NEAR の内（置くたびに円を押して広げる）
    ring = [(dy, dx) for dy in range(-FACE_NEAR, FACE_NEAR + 1) for dx in range(-FACE_NEAR, FACE_NEAR + 1)
            if dy * dy + dx * dx <= FACE_NEAR * FACE_NEAR]
    out = []

    def at(run):
        ry, rx = np.rint(run).astype(int).T
        return ry.clip(0, H - 1), rx.clip(0, W - 1)

    def length_of(run):
        return float(np.hypot(*np.diff(run, axis=0).T).sum()) if len(run) > 1 else 0.0

    # 暗い形の縁を先に置き、瞳の輪のうち置いた線に並ぶ所（まつ毛と白目の境）は 2 本目として引かない。
    # 同じ高さの中でも長い線から置き、細い暗い線（まぶたの線）の上の縁と下の縁のような、並んだ 2 本目は引かない
    for level, side in ((FACE_DARK, light), (FACE_IRIS, white)):
        ok = inside & far & side
        found = []
        for c in measure.find_contours(L, level):
            good = ok[at(c)]
            closed = bool(good.all()) and np.allclose(c[0], c[-1])
            for run in ([c] if closed else [c[i:j] for i, j in _runs(good)]):
                if length_of(run) < FACE_LEAST * u:
                    continue
                if _alongside(run, gap, at):
                    continue   # 長い道（髪の束の縁）に間を変えずに並んで走る線は、髪の縁の 2 本目（道へ向かって入る線は残す）
                found.append((closed, run))
        found.sort(key=lambda item: -length_of(item[1]))
        for closed, run in found:
            free = ~placed[at(run)]
            if not free.all():
                closed = False
            for i, j in ([(0, len(run))] if free.all() else _runs(free)):
                piece = run[i:j]
                if length_of(piece) < FACE_LEAST * u:
                    continue
                points = sh.rdp([(float(x + X0), float(y + Y0)) for y, x in piece], 0.4)
                if closed and points[0] != points[-1]:
                    points.append(points[0])
                if len(set(points)) < 2:
                    continue
                out.append(MarkPath(points))
                ys, xs = at(np.asarray(sh.densify([(y, x) for y, x in piece], 1.0)))
                for dy, dx in ring:
                    placed[(ys + dy).clip(0, H - 1), (xs + dx).clip(0, W - 1)] = True
    return _join_face_ends(out, paths, least, u)


def _join_face_ends(marks, paths, least, u):
    """顔の線の端を、すぐ先にある線（長い道・ほかの顔の線）までつなぐ。顔の線は、長い道と置いた顔の線から FACE_NEAR 画素の内を
    引かないので、目尻のまぶたの線が髪の輪郭や二重の線に突き当たる所で 3〜6 画素切れ、G ペンの抜きで切れ目が広がって、横顔の目の線が
    切れて見えた（剣士の横の人物）。端の向きの先（FACE_JOIN_TURN）にある線だけにつなぎ、横に並ぶ線へは曲げない。
    ほかの顔の線のすぐそばの小さな輪（FACE_DOT より短い閉じた線）は、太い暗い形の先の切れ端で、線の横に浮く点になったので引かない"""
    import numpy as np
    from atelier.ai import stroke_shapes as sh
    reach = FACE_NEAR + FACE_JOIN
    others = []   # (線の番号, 点の並び)。長い道は -1
    for path in paths:
        if len(path) >= 2 and sum(math.dist(a[:2], b[:2]) for a, b in zip(path, path[1:])) >= least:
            others.append((-1, np.asarray(sh.densify([tuple(p[:2]) for p in path], 1.0), float)))
    for i, mark in enumerate(marks):
        others.append((i, np.asarray(sh.densify([tuple(p[:2]) for p in mark], 1.0), float)))

    def near_other(i, x, y):
        best = None
        for j, pts in others:
            if j == i or not len(pts):
                continue
            d = np.hypot(pts[:, 0] - x, pts[:, 1] - y)
            k = int(np.argmin(d))
            if best is None or d[k] < best[0]:
                best = (float(d[k]), pts[k])
        return best

    out = []
    for i, mark in enumerate(marks):
        pts = [tuple(p[:2]) for p in mark]
        closed = len(pts) > 2 and pts[0] == pts[-1]
        length = sum(math.dist(a, b) for a, b in zip(pts, pts[1:]))
        if closed:
            if length < FACE_DOT * u:
                hit = near_other(i, *np.mean(pts, axis=0))
                if hit is not None and hit[0] <= reach + length / (2 * math.pi):
                    continue
            out.append(mark)
            continue
        for at_end in (False, True):
            end = pts[-1] if at_end else pts[0]
            back = sh.densify(pts[::-1] if at_end else pts, 1.0)
            prev = back[min(len(back) - 1, FACE_JOIN)] if len(back) > 1 else end
            hit = near_other(i, *end)
            if hit is None or not 0.5 < hit[0] <= reach:
                continue
            tx, ty = end[0] - prev[0], end[1] - prev[1]
            vx, vy = hit[1][0] - end[0], hit[1][1] - end[1]
            if (tx * vx + ty * vy) / max(1e-6, math.hypot(tx, ty) * math.hypot(vx, vy)) < FACE_JOIN_TURN:
                continue
            joint = (float(hit[1][0]), float(hit[1][1]))
            pts = pts + [joint] if at_end else [joint] + pts
        out.append(MarkPath(pts))
    return out


def _alongside(run, gap, at):
    """線の点の 6 割より多くが、長い道から FACE_SIDE 画素の内を、道と同じ向きに走るか（道までの距離の勾配が線の向きと直角に近い）"""
    import numpy as np
    pos = at(run)
    g = gap[pos]
    near = g <= FACE_SIDE
    if near.mean() <= 0.6 or not np.isfinite(g).all():
        return False
    gy, gx = np.gradient(np.minimum(gap, 4.0 * FACE_SIDE))
    ty, tx = np.gradient(run, axis=0).T
    norm = np.hypot(ty, tx) + 1e-6
    gn = np.hypot(gy[pos], gx[pos]) + 1e-6
    across = np.abs((ty * gy[pos] + tx * gx[pos]) / norm / gn)
    return float((near & (across < 0.5)).mean()) > 0.6


def _runs(good):
    """bool の列の True の続く所の (始め, 終わり) の並び"""
    import numpy as np
    edge = np.diff(np.concatenate([[0], good.astype(np.int8), [0]]))
    return list(zip(np.flatnonzero(edge == 1), np.flatnonzero(edge == -1)))


class MarkPath(list):
    """顔の印の道（点の列）。scene_strokes.ink が見分けて、補足の線の薄い灰でなく主の線の濃さで引く（顔の線が薄く、目が読めなかった）"""
    mark = True


class ClosePath(MarkPath):
    """目と口の囲みの中を大きくしてなぞった道（closer）。線の間が狭いので、scene_strokes.ink が一番細いペンで引く
    （主の線の太さでは、瞳とまぶたの線の間が埋まって黒く込み合った）"""
    fine = True


def _drop_doubles(found, size):
    """長い線から順に置き、点の半分より多くが置いた線の DOUBLE 画素の内を走る線は捨てる（同じ線を 2 本で引かない）"""
    import numpy as np

    from atelier.ai import stroke_shapes as sh

    w, h = size
    near = np.zeros((h, w), bool)   # 置いた線から DOUBLE 画素の内（線を置くたびに円を押して広げる。絵全体を測り直さない）
    disk = [(dy, dx) for dy in range(-DOUBLE, DOUBLE + 1) for dx in range(-DOUBLE, DOUBLE + 1) if dy * dy + dx * dx <= DOUBLE * DOUBLE]
    kept = []
    for item in sorted(found, key=lambda item: -item[1]):
        p = np.rint(sh.densify(item[2], 1.0) + [item[2][-1]]).astype(int)
        xs, ys = p[:, 0].clip(0, w - 1), p[:, 1].clip(0, h - 1)
        if kept and float(near[ys, xs].mean()) > DOUBLE_SHARE:
            continue
        kept.append(item)
        for dy, dx in disk:
            near[(ys + dy).clip(0, h - 1), (xs + dx).clip(0, w - 1)] = True
    return kept


def _tangent(points, at_end, reach=6.0):
    """端から外へ向く単位の向き。端から reach 画素ほど戻った点との差で測る（画素の段で向きが跳ばない）"""
    seq = points[::-1] if at_end else points
    a = seq[0]
    b = seq[-1]
    run = 0.0
    for p, q in zip(seq, seq[1:]):
        run += math.dist(p, q)
        if run >= reach:
            b = q
            break
    d = math.dist(a, b) or 1.0
    return ((a[0] - b[0]) / d, (a[1] - b[1]) / d)


def _link(lines, gap, turn=LINK_TURN, accept=None):
    """向きの続く端どうしを 1 本につなぐ。近い組から順に、端 1 つにつき 1 回だけつなぎ、輪にはしない。
    端が同じ点（分かれ目）でも離れていても、つなぐ向きが両方の線の向きと LINK_TURN より揃うときだけつなぐ"""
    import numpy as np
    from scipy.spatial import cKDTree

    lines = [list(p) for p in lines if len(p) >= 2]
    long = [sum(math.dist(a[:2], b[:2]) for a, b in zip(p, p[1:])) for p in lines]
    ends, tans, who = [], [], []
    for i, p in enumerate(lines):
        if math.dist(p[0], p[-1]) < 1.0:
            continue   # 閉じた輪はつながない
        for at_end in (False, True):
            ends.append(p[-1] if at_end else p[0])
            tans.append(_tangent(p, at_end))
            who.append((i, at_end))
    if len(ends) < 2:
        return lines
    pts = np.asarray(ends, np.float64)
    pairs = []
    for a, b in cKDTree(pts).query_pairs(max(gap, 1.5)):
        if who[a][0] == who[b][0]:
            continue
        d = float(np.hypot(*(pts[a] - pts[b])))
        if d > 1.5 and min(long[who[a][0]], long[who[b][0]]) < min(d, CORE_LEAST):
            continue   # 数画素の切れ端は向きが当てにならない（ボタンの輪が、隣のボタンの切れ端まで伸びた）
        ta, tb = tans[a], tans[b]
        if d > 1.5:
            v = ((pts[b][0] - pts[a][0]) / d, (pts[b][1] - pts[a][1]) / d)
            fit_ = min(ta[0] * v[0] + ta[1] * v[1], -(tb[0] * v[0] + tb[1] * v[1]))
        else:
            fit_ = -(ta[0] * tb[0] + ta[1] * tb[1])
        if fit_ >= turn and (accept is None or d <= 1.5 or accept(pts[a], pts[b])):
            pairs.append((d + 4.0 * (1.0 - fit_), a, b))
    pairs.sort()
    group = list(range(len(lines)))

    def root(i):
        while group[i] != i:
            group[i] = group[group[i]]
            i = group[i]
        return i
    mate = {}
    for _, a, b in pairs:
        if a in mate or b in mate:
            continue
        ra, rb = root(who[a][0]), root(who[b][0])
        if ra == rb:
            continue   # 輪になる（同じ線の両端をつなぐ）つなぎはしない
        group[ra] = rb
        mate[a], mate[b] = b, a
    end_of = {w: k for k, w in enumerate(who)}
    used, out = set(), []
    for i, p in enumerate(lines):
        if i in used:
            continue
        # つながった列の片方の端（ほかの線につながっていない端）まで戻ってから、順に足していく
        start, at_end = i, False
        seen = {i}
        while True:
            k = end_of.get((start, at_end))
            if k is None or k not in mate:
                break
            j, j_end = who[mate[k]]
            if j in seen:
                break
            seen.add(j)
            start, at_end = j, not j_end
        chain, cur, enter_end = [], start, at_end
        while True:
            used.add(cur)
            seg = lines[cur][::-1] if enter_end else lines[cur]
            chain.extend(seg if not chain or math.dist(chain[-1], seg[0]) > 0.5 else seg[1:])
            k = end_of.get((cur, not enter_end))
            if k is None or k not in mate:
                break
            nxt, n_end = who[mate[k]]
            if nxt in used:
                break
            cur, enter_end = nxt, n_end
        out.append(chain)
    return out


def _clear_between(lines, size):
    """端 a と b の間に、ほかの線が横切っていないかを答える関数。横切る線を跨いでつなぐと、前髪の線がまぶたを越えて瞳の中まで伸びた"""
    import numpy as np

    w, h = size
    drawn = np.zeros((h + 2, w + 2), bool)
    for line in lines:
        x, y = np.rint(np.asarray(_dense(line))).astype(int).T
        drawn[y.clip(0, h - 1) + 1, x.clip(0, w - 1) + 1] = True
    drawn[1:, :] |= drawn[:-1, :].copy()   # 斜めの線の隙間を抜けないよう 1 画素太らせる
    drawn[:, 1:] |= drawn[:, :-1].copy()

    def clear(a, b):
        n = int(math.dist(a, b) * 2)
        t = np.linspace(0.0, 1.0, n + 1)[CLEAR_END * 2:-CLEAR_END * 2]
        if not len(t):
            return True
        x = np.rint(a[0] + (b[0] - a[0]) * t).astype(int).clip(0, w - 1) + 1
        y = np.rint(a[1] + (b[1] - a[1]) * t).astype(int).clip(0, h - 1) + 1
        return not drawn[y, x].any()
    return clear


def _bridge(reference, lines, scene=False):
    """向きのよく揃った端どうしを、間が人の線（drawn_truth）の上にあるときだけ、BRIDGE_GAP まで離れていても 1 本につなぐ。
    影と光の境で切った所は人の線に無いので跨がない。scene は drawn_truth と同じ"""
    import numpy as np
    from scipy.ndimage import distance_transform_edt

    truth = drawn_truth(reference, scene)
    if not truth.any():
        return lines
    th, tw = truth.shape
    w, h = reference.size
    sx, sy = tw / w, th / h
    near = distance_transform_edt(~truth) <= TOLERANCE

    clear = _clear_between(lines, (w, h))

    def accept(a, b):
        if not clear(a, b):
            return False
        n = max(2, int(math.dist(a, b)))
        t = np.linspace(0.0, 1.0, n + 1)[1:-1]
        xs = np.clip(np.rint((a[0] + (b[0] - a[0]) * t) * sx).astype(int), 0, tw - 1)
        ys = np.clip(np.rint((a[1] + (b[1] - a[1]) * t) * sy).astype(int), 0, th - 1)
        return bool(len(t) == 0 or near[ys, xs].mean() >= BRIDGE_ON)
    return _link(lines, BRIDGE_GAP * min(w, h), turn=BRIDGE_TURN, accept=accept)


def _headings(dense):
    """1 画素おきの点の列の、点ごとの向き（長さ 1）。前後 3 点の幅で読む（画素の段の向きを読まない）"""
    import numpy as np

    q = np.asarray(dense, float)
    at = np.arange(len(q))
    t = q[np.minimum(at + 3, len(q) - 1)] - q[np.maximum(at - 3, 0)]
    return t / np.maximum(np.hypot(*t.T), 1e-9)[:, None]


def _trim_doubles(lines, size, near=DOUBLE, shortest=None, along=None):
    """長い線から順に置き、置いた線の DOUBLE 画素の内を並んで走る所だけを切る（並んだ 2 本目の所を消し、残りの線は残す）。
    along を渡すと、向きの内積がそれ以上の所だけを並んで走るとみる（小さな瞳の丸の下半分が、上半分の 2 本目として消えた）"""
    import numpy as np

    from atelier.ai import stroke_shapes as sh

    w, h = size
    reach, near = near, np.zeros((h, w), bool)
    heading = np.zeros((h, w, 2), np.float32) if along is not None else None
    disk = [(dy, dx) for dy in range(-reach, reach + 1) for dx in range(-reach, reach + 1) if dy * dy + dx * dx <= reach * reach]
    shortest = TRIM_MIN * min(w, h) if shortest is None else shortest

    def length(p):
        return sum(math.dist(a, b) for a, b in zip(p, p[1:]))
    kept = []
    for line in sorted(lines, key=length, reverse=True):
        dense = sh.densify(line, 1.0) + [tuple(line[-1])]
        q = np.rint(np.asarray(dense)).astype(int)
        xs, ys = q[:, 0].clip(0, w - 1), q[:, 1].clip(0, h - 1)
        on = near[ys, xs]
        if along is not None:
            on = on & (np.abs((heading[ys, xs] * _headings(dense)).sum(1)) >= along)
        # 端の数画素は分かれ目でほかの線に触れるのが当たり前なので、2 本目と数えない
        on[:reach + 2] = False
        on[-(reach + 2):] = False
        if on.any():
            runs = np.split(np.arange(len(dense)), np.flatnonzero(np.diff(on.astype(int)) != 0) + 1)
            pieces = [[dense[k] for k in r] for r in runs if not on[r[0]]]
            pieces = [p for p in pieces if len(p) >= 2 and length(p) >= shortest]
        else:
            pieces = [line]
        for piece in pieces:
            kept.append(piece)
            laid = sh.densify(piece, 1.0) + [tuple(piece[-1])]
            d = np.rint(np.asarray(laid)).astype(int)
            px, py = d[:, 0].clip(0, w - 1), d[:, 1].clip(0, h - 1)
            way = _headings(laid) if along is not None else None
            _stamp(near, heading, px, py, disk, way)
    return kept


def _light_points(lines, lab, body, labels, ink=None):
    """線ごとの、点（1 画素おき。どの線も 3 点以上）が影と光の境（同じ物の中の明るさだけの段）かどうかの並び。
    色は全部の線の点をまとめて 1 回で読む"""
    import numpy as np
    from scipy.ndimage import map_coordinates

    if not lines:
        return []
    each = [np.asarray(line, np.float64) for line in lines]
    r = np.concatenate(each)
    t = np.concatenate([np.gradient(e, axis=0) for e in each])
    t /= np.maximum(np.hypot(*t.T), 1e-9)[:, None]
    n = np.stack([-t[:, 1], t[:, 0]], 1)
    h, w = body.shape

    def at(q):
        return np.stack([map_coordinates(lab[..., c], [q[:, 1], q[:, 0]], order=1, mode="nearest") for c in range(3)], -1)

    def cell(q):
        return np.rint(q[:, 1]).astype(int).clip(0, h - 1), np.rint(q[:, 0]).astype(int).clip(0, w - 1)
    qa, qb = r + LIGHT_SIDE * n, r - LIGHT_SIDE * n
    c, a, b = at(r), at(qa), at(qb)
    valley = np.minimum(a[:, 0], b[:, 0]) - c[:, 0]
    ridge = c[:, 0] - np.maximum(a[:, 0], b[:, 0])   # 周りより明るい細い筋（暗い背景の上の髪の毛先）。両脇が同じ色でも形の線
    first = (a[:, 0] >= b[:, 0])[:, None]
    hi, lo = np.where(first, a, b), np.where(first, b, a)
    ratio = (lo[:, 0] + 5.0) / (hi[:, 0] + 5.0)
    ch, cl = np.hypot(hi[:, 1], hi[:, 2]), np.hypot(lo[:, 1], lo[:, 2])
    turn = np.degrees(np.abs(np.angle(np.exp(1j * (np.arctan2(hi[:, 2], hi[:, 1]) - np.arctan2(lo[:, 2], lo[:, 1]))))))
    gray = np.minimum(ch, cl) < LIGHT_GRAY
    other = np.where(ch < cl, lo[:, 2], hi[:, 2])   # 色味のある側の b（負なら青・紫の寒色）
    tint = (np.maximum(ch, cl) < LIGHT_GRAY) | ((np.maximum(ch, cl) < LIGHT_TINT) & (other < 2.0))
    # 影は暗くなる分だけ寒色に寄る。明るさがほぼ同じで色だけが違う境（茶色の髪と紺の壁）は物の境
    tint &= (other > LIGHT_BLUE) | (np.hypot(hi[:, 1] - lo[:, 1], hi[:, 2] - lo[:, 2]) <= hi[:, 0] - lo[:, 0] + LIGHT_ONLY)
    same = np.where(gray, tint, (turn < LIGHT_HUE) & (np.minimum(ch, cl) > LIGHT_CHROMA * np.maximum(ch, cl)))
    # 肌の赤み（頬、膝、指先）: 両脇とも明るい暖色で、色が少し赤いだけの所は塗りの色の移り
    same |= ((lo[:, 0] > BLUSH_LIGHT) & (np.minimum(ch, cl) > LIGHT_GRAY) & (np.minimum(hi[:, 1:], lo[:, 1:]).min(axis=1) > -LIGHT_GRAY)
             & (np.hypot(hi[:, 1] - lo[:, 1], hi[:, 2] - lo[:, 2]) < BLUSH_TINT))
    ya, xa = cell(qa)
    yb, xb = cell(qb)
    level = body[ya, xa] == body[yb, xb]
    if labels is not None:
        # 両脇とも人と分かっている所は、色から分けた形（_figure）で決めない。白く光った太ももを背景に数えて、
        # スカートの落ちた影の境を、人の輪郭と読んだ
        level |= (labels[ya, xa] > 0) & (labels[yb, xb] > 0)
    same &= level   # 人物と背景の境は形の輪郭
    if labels is not None:
        # 部位分けは数画素だけ背景へはみ出すので、暗い影まで認めるのは、もっと離れた両脇も同じ手足の所だけ（手足の外の輪郭を切らない）
        fa, fb = labels[cell(r + LIMB_FAR * n)], labels[cell(r - LIMB_FAR * n)]
        sure = body[ya, xa] & body[yb, xb] & np.isin(fa, LIMBS) & (fa == fb)
        # 腕と脚の肌の、光の当たった所の縁。白く飛んだ肌は色味が無いので、色相を比べる見方では別の物の境に見える
        same |= np.isin(labels[ya, xa], LIMBS) & np.isin(labels[yb, xb], LIMBS) & (
            lo[:, 0] > np.where((np.minimum(hi[:, 2], lo[:, 2]) > LIGHT_GRAY) & sure, LIMB_SHADE, LIMB_LIGHT))
        same &= labels[ya, xa] == labels[yb, xb]   # 部位の違う境（顔と髪、服の重なり）は線
    if ink is not None:
        yc, xc = cell(r)
        same &= ~(ink[yc, xc] & (hi[:, 0] > LIGHT_LIT))
    found = same & (valley < LIGHT_VALLEY) & (ridge < LIGHT_VALLEY) & (ratio > LIGHT_RATIO)
    return np.split(found, np.cumsum([len(e) for e in each])[:-1])


def _figure(lab):
    """人物（背景でない所）の真偽の配列。背景は、各行の左右の端の色を行ごとに左右の間で補った色から LIGHT_BACK の内にあり、
    絵の端につながる画素。四隅の色 1 つを背景にすると、上から下へ色の移る背景や端に模様のある背景で人物の形を取り違え、
    白い髪と白い背景・金髪とくすんだ背景の境を影の境と読んで切った"""
    import numpy as np
    from scipy import ndimage

    h, w, _ = lab.shape
    b = max(2, w // 50)
    left, right = np.median(lab[:, :b], axis=1), np.median(lab[:, -b:], axis=1)
    t = np.linspace(0.0, 1.0, w)[None, :, None]
    back = np.linalg.norm(lab - (left[:, None, :] * (1 - t) + right[:, None, :] * t), axis=2) <= LIGHT_BACK
    parts, _ = ndimage.label(back)
    edge = np.unique(np.concatenate([parts[0], parts[-1], parts[:, 0], parts[:, -1]]))
    return ~np.isin(parts, edge[edge > 0])


def _step_across(line, light, away):
    """線の点ごとの、両脇（away 画素ずつ離れた所）の明るさの差の大きさ。境に沿ってならす"""
    import numpy as np
    from scipy.ndimage import gaussian_filter1d, map_coordinates

    r = np.asarray(line, np.float64)
    t = np.gradient(gaussian_filter1d(r, 2.0, axis=0, mode="nearest"), axis=0)   # 画素の段で向きが揺れないようにする
    t /= np.maximum(np.hypot(*t.T), 1e-9)[:, None]
    n = np.stack([-t[:, 1], t[:, 0]], 1)
    a, b = (map_coordinates(light, [q[:, 1], q[:, 0]], order=1, mode="nearest") for q in (r + away * n, r - away * n))
    return np.abs(gaussian_filter1d(a - b, 3.0, mode="nearest"))   # 1 点ずつの塗りのむらでなく、境に沿った続きで見る


def _step_height(reference, points):
    """線の両脇の明るさの差（Lab の L、線の点の中央の値）"""
    import numpy as np
    from skimage.color import rgb2lab

    dense = _dense([tuple(p[:2]) for p in points])
    if len(dense) < 3:
        return 0.0
    pad = 12
    xs, ys = zip(*dense)
    x0, y0 = max(0, int(min(xs)) - pad), max(0, int(min(ys)) - pad)
    box = (x0, y0, min(reference.width, int(max(xs)) + pad + 1), min(reference.height, int(max(ys)) + pad + 1))
    light = rgb2lab(np.asarray(reference.convert("RGB").crop(box), np.float32) / 255.0)[..., 0]
    return float(np.median(_step_across([(x - x0, y - y0) for x, y in dense], light, CLEAR_SIDE)))


def _soft_points(lines, light):
    """線ごとの、点（1 画素おき）がぼけた段（近い両脇の明るさの差が、遠い両脇の差よりずっと小さい所）かどうかの並び。light は明るさ（Lab の L）"""
    return [_step_across(line, light, SOFT_NEAR) < SOFT_SHARE * _step_across(line, light, SOFT_WIDE) for line in lines]


def _shade_of(reference, spots, scene=False):
    """1 画素おきの点の列ごとの、点が影と光の境かどうか。scene が真なら、ぼけた段だけを影と光の境とみる（切り立った段は、同じ材の面どうしが
    出会う物の角）。人物の絵でも、部位分けで人の外と分かっている所（部屋の窓・巾木・家具）は場面と同じに読む"""
    import numpy as np
    from scipy.ndimage import gaussian_filter, minimum_filter
    from skimage.color import rgb2lab

    from atelier.ai import phase_tools as pt

    if not spots:
        return []
    lab = rgb2lab(np.asarray(reference.convert("RGB"), np.float32) / 255.0)
    sharp = lab[..., 0]
    lab = np.stack([gaussian_filter(lab[..., c], 1.0) for c in range(3)], -1)
    body = _figure(lab)
    labels = pt.parts_known(reference)
    ink = minimum_filter(lab[..., 0], size=2 * LIGHT_NEAR + 1) < LIGHT_INK
    if labels is not None and np.asarray(labels).shape != body.shape:
        labels = None
    lit = _light_points(spots, lab, body, labels, ink)
    if scene:
        return [light & soft for light, soft in zip(lit, _soft_points(spots, sharp))]
    if labels is None or not (np.asarray(labels) > 0).any():
        return lit
    h, w = body.shape
    out = []
    for light, soft, spot in zip(lit, _soft_points(spots, sharp), spots):
        x, y = np.rint(np.asarray(spot, np.float64)).astype(int).T
        room = np.asarray(labels)[y.clip(0, h - 1), x.clip(0, w - 1)] == 0
        out.append(light & (soft | ~room | (_step_across(spot, sharp, SOFT_WIDE) < ROOM_LEAST)))
    return out


def _without_limb_light(reference, lines):
    """描かれた線と読んだ物から、手足の肌に落ちた影と光の境だけを除く。濃い影の縁は、影の側がわずかに暗い筋になるので、描かれた線と
    読まれ、太ももに落ちたスカートの影の形が線画に残った。髪や布の中は、しわや毛の束と見分けられないので触らない"""
    import numpy as np
    from scipy.ndimage import gaussian_filter, map_coordinates
    from skimage.color import rgb2lab

    from atelier.ai import phase_tools as pt

    labels = pt.parts_known(reference)
    if labels is None or not np.isin(labels, LIMBS).any():
        return lines
    labels = np.asarray(labels)
    lab = rgb2lab(np.asarray(reference.convert("RGB"), np.float32) / 255.0)
    if labels.shape != lab.shape[:2]:
        return lines
    lab = np.stack([gaussian_filter(lab[..., c], 1.0) for c in range(3)], -1)
    h, w = labels.shape
    out = []
    for line in lines:
        spot = np.asarray(_dense([p[:2] for p in line]), np.float64)
        x, y = np.rint(spot).astype(int).T
        at = labels[y.clip(0, h - 1), x.clip(0, w - 1)]
        size = LIMB_LEAST[int(np.isin(at, LIMBS[2:]).mean() >= 0.5)] * min(h, w)
        if math.dist(spot.min(0), spot.max(0)) < size or np.isin(at, LIMBS).mean() < 0.5:
            out.append(line)
            continue
        t = np.gradient(gaussian_filter(spot, (2.0, 0), mode="nearest"), axis=0)
        t /= np.maximum(np.hypot(*t.T), 1e-9)[:, None]
        n = np.stack([-t[:, 1], t[:, 0]], 1)

        def color(q):
            return np.stack([map_coordinates(lab[..., c], [q[:, 1], q[:, 0]], order=1, mode="nearest") for c in range(3)], -1)

        def part(q):
            return labels[np.rint(q[:, 1]).astype(int).clip(0, h - 1), np.rint(q[:, 0]).astype(int).clip(0, w - 1)]
        a, b, c = color(spot + LIGHT_SIDE * n), color(spot - LIGHT_SIDE * n), color(spot)[:, 0]
        fa, fb = part(spot + LIMB_FAR * n), part(spot - LIMB_FAR * n)
        low, high = np.minimum(a[:, 0], b[:, 0]), np.maximum(a[:, 0], b[:, 0])
        light = ((high - low > LIMB_STEP) & (low > LIMB_SHADE) & (np.minimum(a[:, 2], b[:, 2]) > LIGHT_GRAY) & (low - c < LIGHT_VALLEY)
                 & (np.minimum(a[:, 1], b[:, 1]) > 0) & np.isin(fa, LIMBS) & (fa == fb))
        if light.mean() < 0.5:
            out.append(line)
    return out


def _cut_light(reference, lines, shortest=None, scene=False):
    """影と光の境の所（LIGHT_RUN 画素より長い続き）を線から切り、残りの shortest（既定は TRIM_MIN の割合）より長い所だけを線にする。
    scene は _shade_of と同じ"""
    import numpy as np
    from scipy.ndimage import median_filter

    from atelier.ai import stroke_shapes as sh

    if shortest is None:
        shortest = TRIM_MIN * min(reference.size)

    def length(p):
        return sum(math.dist(a, b) for a, b in zip(p, p[1:]))
    out = []
    spots = [sh.densify(line, 1.0) + [tuple(line[-1])] for line in lines]
    lit = iter(_shade_of(reference, [[p[:2] for p in dense] for dense in spots if len(dense) >= LIGHT_RUN], scene=scene))
    for line, dense in zip(lines, spots):
        if len(dense) < LIGHT_RUN:
            out.append(line)
            continue
        light = median_filter(next(lit).astype(np.uint8), 5, mode="nearest") > 0
        runs = np.split(np.arange(len(dense)), np.flatnonzero(np.diff(light.astype(int)) != 0) + 1)
        for r in runs:
            if light[r[0]] and len(r) < LIGHT_RUN:
                light[r] = False
        if not light.any():
            out.append(line)
            continue
        runs = np.split(np.arange(len(dense)), np.flatnonzero(np.diff(light.astype(int)) != 0) + 1)
        out.extend(p for p in ([dense[k] for k in r] for r in runs if not light[r[0]]) if len(p) >= 2 and length(p) >= shortest)
    return out


def fit(points):
    """点の並びを、なめらかな 1 本の曲線（3 次のスプライン）に合わせ直した点の並び（2 画素おき）。
    元の線から FIT_KEEP 画素より離れた所はその距離まで戻し、端の点は動かさない（つなぎ目がずれない）"""
    import numpy as np
    from scipy.interpolate import splev, splprep

    pts = np.asarray([p[:2] for p in points], np.float64)
    if len(pts) < 5:
        return [tuple(p) for p in points]
    arc = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(pts, axis=0).T))])
    if arc[-1] < 6:
        return [tuple(p) for p in points]
    closed = math.dist(pts[0], pts[-1]) < 1.0
    s = np.linspace(0.0, arc[-1], int(math.ceil(arc[-1])) + 1)
    r = np.stack([np.interp(s, arc, pts[:, 0]), np.interp(s, arc, pts[:, 1])], 1)
    if closed:
        r[-1] = r[0]
    try:
        tck, _ = splprep([r[:, 0], r[:, 1]], u=s / s[-1], s=len(r) * FIT_RMS ** 2, k=3, per=1 if closed else 0)
        n = max(4, int(math.ceil(arc[-1] / 2.0)) + 1)
        t = np.linspace(0.0, 1.0, n)
        sm = np.stack(splev(t, tck), 1)
    except Exception:   # noqa: BLE001  合わせられない並び（重なった点など）は、元の点の並びのまま描く
        return [tuple(p) for p in points]
    ref = np.stack([np.interp(t * s[-1], s, r[:, 0]), np.interp(t * s[-1], s, r[:, 1])], 1)
    d = sm - ref
    far = np.hypot(*d.T)
    over = far > FIT_KEEP
    sm[over] = ref[over] + d[over] * (FIT_KEEP / far[over])[:, None]
    if closed:
        sm[-1] = sm[0]
    else:
        sm[0], sm[-1] = pts[0], pts[-1]
    return [(float(x), float(y)) for x, y in sm]


def _corners(r, k):
    """点の並び（1 画素おき）の角の番号。腕 k と腕 2k のどちらで測っても向きが CORNER_TURN（腕 2k は 7 割）より変わる所の、
    いちばん大きく曲がる点。腕 k だけで測ると、波打ちの山の 1 つ 1 つを角と読んで、揺れを区切りとして残した"""
    import numpy as np

    n = len(r)
    if n < 4 * k + 3:
        return []

    def turn(arm):
        idx = np.arange(arm, n - arm)
        a, b = r[idx] - r[idx - arm], r[idx + arm] - r[idx]
        c = (a * b).sum(1) / np.maximum(np.hypot(*a.T) * np.hypot(*b.T), 1e-9)
        out = np.zeros(n)
        out[idx] = np.degrees(np.arccos(np.clip(c, -1.0, 1.0)))
        return out
    near, far = turn(k), turn(2 * k)
    hit = (near > CORNER_TURN) & (far > 0.7 * CORNER_TURN)
    found = []
    for i in np.flatnonzero(hit):
        lo, hi = max(0, i - k), min(n, i + k + 1)
        if near[i] >= near[lo:hi].max() and (not found or i - found[-1] > k):
            found.append(int(i))
    return found


def calm(points, unit):
    """線を迷いの無い線に引き直した点の並び（2 画素おき）: 角で区切り、区切りの間を弧の長さに沿ってならし（CALM）、
    ほぼ真っ直ぐな区切りは直線にする。ならした線は元の線から CALM_KEEP より離さず、端と角の点は動かさない"""
    import numpy as np
    from scipy.ndimage import gaussian_filter1d

    pts = np.asarray([p[:2] for p in points], np.float64)
    if len(pts) < 3:
        return [tuple(p) for p in points]
    arc = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(pts, axis=0).T))])
    if arc[-1] < 8:
        return [tuple(p) for p in points]
    closed = math.dist(pts[0], pts[-1]) < 1.0
    s = np.linspace(0.0, arc[-1], int(math.ceil(arc[-1])) + 1)
    r = np.stack([np.interp(s, arc, pts[:, 0]), np.interp(s, arc, pts[:, 1])], 1)
    sigma, keep = max(1.0, CALM * unit), max(1.5, CALM_KEEP * unit)
    k = max(3, round(CORNER_ARM * unit))
    cuts = [0] + _corners(r, k) + [len(r) - 1]
    out = []
    for a, b in zip(cuts, cuts[1:]):
        piece = r[a:b + 1]
        m = len(piece)
        if m < 3:
            sm = piece.copy()
        elif closed and len(cuts) == 2:
            sm = np.stack([gaussian_filter1d(piece[:-1, c], min(sigma, m / 4), mode="wrap") for c in range(2)], 1)
            sm = np.vstack([sm, sm[:1]])
        else:
            # 端の外を点対称に折り返してならす（端の向きと位置を保ち、端で線が縮まない）
            pad = min(m - 1, int(3 * sigma))
            ext = np.vstack([2 * piece[0] - piece[pad:0:-1], piece, 2 * piece[-1] - piece[-2:-pad - 2:-1]])
            sm = np.stack([gaussian_filter1d(ext[:, c], min(sigma, m / 4), mode="nearest") for c in range(2)], 1)[pad:pad + m]
            sm[0], sm[-1] = piece[0], piece[-1]
        d = sm - piece
        far = np.hypot(*d.T)
        over = far > keep
        sm[over] = piece[over] + d[over] * (keep / far[over])[:, None]
        chord = piece[-1] - piece[0]
        span = float(np.hypot(*chord))
        if span > 1.0 and m >= 3 and not (closed and len(cuts) == 2):
            v = sm - piece[0]
            off = np.abs(chord[0] * v[:, 1] - chord[1] * v[:, 0]) / span
            if float(off.max()) < max(2.5, STRAIGHT * (m - 1)):
                t = np.linspace(0.0, 1.0, m)[:, None]
                sm = piece[0] + t * chord
        out.append(sm if not out else sm[1:])
    r = np.vstack(out)   # 1 画素おきのまま（区切りの点の番号は cuts と同じ）
    pick = sorted(set(range(0, len(r), 2)) | set(cuts) | {len(r) - 1})
    return [(float(x), float(y)) for x, y in r[pick]]


def _bends(points, unit):
    """線の、有意な曲がり（同じ向きに WIGGLE_BEND 度以上続けて曲がる所）の向きが入れ替わった回数"""
    import numpy as np

    p = np.asarray([q[:2] for q in points], np.float64)
    if len(p) < 2:
        return 0
    arc = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(p, axis=0).T))])
    step = max(3.0, WIGGLE_STEP * unit)
    if arc[-1] < 4 * step:
        return 0
    s = np.arange(0.0, arc[-1] + 1e-9, step)
    r = np.stack([np.interp(s, arc, p[:, 0]), np.interp(s, arc, p[:, 1])], 1)
    d = np.diff(r, axis=0)
    t = np.degrees(np.angle(np.exp(1j * np.diff(np.arctan2(d[:, 1], d[:, 0])))))
    runs = []
    for v in t:
        sign = 1 if v > 0 else -1
        if runs and runs[-1][0] == sign:
            runs[-1][1] += abs(v)
        else:
            runs.append([sign, abs(v)])
    big = [run[0] for run in runs if run[1] >= WIGGLE_BEND]
    return sum(1 for x, y in zip(big, big[1:]) if x != y)


def wiggle(paths, size) -> dict:
    """線画の波打ちの物差し: 線の長さ 100 画素あたりの、曲がりの向きの入れ替わりの数（flips_per_100px）と、
    小さな閉じた輪・雫の数（small_loops: 端と端が LOOP_GAP より近く、長さが LOOP より短い線）。どちらも小さいほど良い"""
    u = min(size)
    total, flips, loops = 0.0, 0, 0
    for p in paths:
        if len(p) < 2:
            continue
        length = sum(math.dist(a[:2], b[:2]) for a, b in zip(p, p[1:]))
        total += length
        flips += _bends(p, u)
        loops += _loop(p, length, u)
    return {"flips_per_100px": round(100.0 * flips / max(total, 1.0), 3), "small_loops": loops, "length": round(total)}


def _color_step(reference, points):
    """小さな輪が、同じ物の中の色の段・照りの縁か: 輪の中とすぐ外（3 画素の帯）が同じ色味で明るさだけが違い（_same_color）、
    中が外より HOLE_DARK 以上明るい（照り）か、中の明るさの幅が LOOP_FLAT より小さく中が外より暗くない（平らな色の塊）。
    色味の違う輪（肌の中の白目、服の上の色の違うボタン）、中に濃淡のある輪（瞳と白目のある目、装飾）、中が暗い穴（瞳、覗き穴）は False"""
    got = _inside(reference, points)
    if got is None:
        return False
    dark, spread, core, ring = got
    if not _same_color(core, ring):
        return False
    return dark <= -HOLE_DARK or (spread < LOOP_FLAT and dark < HOLE_DARK)


def _same_color(a, b):
    """2 つの Lab の色が、同じ物の明るさ違い（同じ色相・同じくらいの彩度、または色味の無い色と寒色の淡い色）か。_light_points と同じ物差し"""
    ca, cb = math.hypot(a[1], a[2]), math.hypot(b[1], b[2])
    if min(ca, cb) < LIGHT_GRAY:
        other = a if ca > cb else b
        return max(ca, cb) < LIGHT_GRAY or (max(ca, cb) < LIGHT_TINT and other[2] < 2.0)
    turn = abs(math.degrees(math.atan2(a[2], a[1]) - math.atan2(b[2], b[1]))) % 360.0
    return min(turn, 360.0 - turn) < LIGHT_HUE and min(ca, cb) > LIGHT_CHROMA * max(ca, cb)


def _inside(reference, points):
    """線（開いた線は端と端を結んで閉じる）の中と、すぐ外（3 画素の帯）を比べる。返りは (中が外よりどれだけ暗いか（明るさ 0〜100 の差。
    負なら中が明るい）, 中の明るさの幅（95 分位 − 5 分位）, 中の Lab の平均, 外の Lab の平均)。小さすぎて測れなければ None"""
    import numpy as np
    from PIL import Image, ImageDraw
    from scipy.ndimage import binary_dilation, binary_erosion
    from skimage.color import rgb2lab

    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    x0, y0 = max(0, int(min(xs)) - 6), max(0, int(min(ys)) - 6)
    x1, y1 = min(reference.width, int(max(xs)) + 7), min(reference.height, int(max(ys)) + 7)
    if x1 - x0 < 3 or y1 - y0 < 3:
        return None
    sheet = Image.new("L", (x1 - x0, y1 - y0), 0)
    ImageDraw.Draw(sheet).polygon([(x - x0, y - y0) for x, y in zip(xs, ys)], fill=255)
    inside = np.asarray(sheet) > 0
    core = binary_erosion(inside, iterations=1)
    ring = binary_dilation(inside, iterations=4) & ~binary_dilation(inside, iterations=1)
    if not core.any() or not ring.any():
        return None
    lab = rgb2lab(np.asarray(reference.convert("RGB").crop((x0, y0, x1, y1)), np.float32) / 255.0)
    light = lab[..., 0]
    lo, hi = np.percentile(light[inside], [5, 95])
    return (float(light[ring].mean() - light[core].mean()), float(hi - lo),
            lab[core].mean(axis=0).tolist(), lab[ring].mean(axis=0).tolist())


def _bulge(points, unit):
    """小さな塊を回り込む弧か（輪になりかけた短い線）"""
    length = sum(math.dist(a[:2], b[:2]) for a, b in zip(points, points[1:]))
    return len(points) > 2 and length < LOOP * unit and length >= RING_BEND * math.dist(points[0][:2], points[-1][:2])


def _lit_inside(reference, points):
    """弧の中が、すぐ外と同じ物の、明るいだけの所（肌の照り。部位分けがあれば髪の照りも）か。灰色の壁の前の指や、暗い棚の前の瓶も、
    背景と同じ色味で中が明るいので、部位分けが肌か髪の所、部位分けが無ければ外側が肌の色（明るく色味の濃い暖色）の所だけにする"""
    import numpy as np

    from atelier.ai import phase_tools as pt

    got = _inside(reference, points)
    if got is None or got[0] > -HOLE_DARK or not _same_color(got[2], got[3]):
        return False
    labels = pt.parts_known(reference)
    if labels is not None and np.asarray(labels).shape == (reference.height, reference.width):
        x, y = np.rint(np.asarray([p[:2] for p in points])).astype(int).T
        at = np.asarray(labels)[y.clip(0, reference.height - 1), x.clip(0, reference.width - 1)]
        return bool(np.isin(at, GLOSSY).mean() > 0.8)
    light, red, yellow = got[3]
    return light >= GLOSS_LIGHT and min(red, yellow) > 0 and math.hypot(red, yellow) >= GLOSS_SKIN


def _rounds_light(reference, points):
    """ぐるりと回って、中が外と同じ色味で明るいだけの所（布や鎧の照り）を囲む線か。照りの縁の短い弧を延ばすと、胸の照りが
    閉じた輪になり、付いた物の形に見えた"""
    length = sum(math.dist(a[:2], b[:2]) for a, b in zip(points, points[1:]))
    if len(points) < 3 or math.dist(points[0][:2], points[-1][:2]) > ROUND_BACK * length:
        return False
    got = _inside(reference, points)
    return got is not None and got[0] <= -HOLE_DARK and _same_color(got[2], got[3])


def _loop(points, length, unit):
    return len(points) > 2 and math.dist(points[0][:2], points[-1][:2]) < LOOP_GAP * unit and length < LOOP * unit


_TRUTH = {}   # 同じ参照の絵の正解の線は 1 回だけ測る（清書のつなぎと足す線が同じ絵で 2 回測り、1 回 3〜5 秒かかった）


def drawn_truth(reference, scene=False):
    """人の線画が引く線（正解）: source の線から、影と光の境（同じ色相・同じ部位の明るさだけの段）の所を除いた物（測った大きさ）。
    影の境も正解に数えると、影の境を引かない線画ほど再現率が下がり、影を塊の形に囲む線画を良いと測った。
    scene は paths と同じ（人物の写らない場面では、ぼけた影の境だけを除く）"""
    from atelier.ai import phase_tools as pt

    key = _key(reference), pt.parts_known(reference) is not None, bool(scene)
    got = _TRUTH.get(key)
    if got is None:
        got = _drawn_truth(reference.convert("RGB"), scene)
        _TRUTH.clear()   # 持つのは最後の 1 枚だけ（大きな絵の配列を溜めない）
        _TRUTH[key] = got
    return got.copy()


def _drawn_truth(reference, scene=False):
    import numpy as np

    from atelier.ai import figure_ink

    core, skeleton, _ = drawn_and_edges(reference)   # 描かれた線は、両脇が影と光でも人が引いた線なので、影の境として除かない
    if not skeleton.any():
        return core
    work, _ = _work(reference)
    chains = [[(float(x), float(y)) for y, x in c] for c in figure_ink._chains(skeleton) if len(c) >= 2]
    keep = np.zeros_like(skeleton)
    h, w = keep.shape
    for piece in _cut_light(work, chains, shortest=0.0, scene=scene):
        q = np.rint(np.asarray(piece)).astype(int)
        keep[q[:, 1].clip(0, h - 1), q[:, 0].clip(0, w - 1)] = True
    return core | (keep & skeleton)


def agreement(line_art, reference) -> dict:
    """線画の線が、人の線画が引く線（drawn_truth、正解）にどれだけ重なるか。
    recall は正解の線のうち線画の線から TOLERANCE 画素の内にある割合、precision は線画の線（細線化）のうち
    正解の線から TOLERANCE 画素の内にある割合"""
    import numpy as np
    from PIL import Image
    from scipy.ndimage import distance_transform_edt
    from skimage.morphology import skeletonize

    truth = drawn_truth(reference)
    size = (truth.shape[1], truth.shape[0])
    ink = np.asarray(line_art.convert("L").resize(size, Image.Resampling.BOX)) < 200
    drawn = skeletonize(ink)
    if not truth.any() or not drawn.any():
        return {"recall": 0.0, "precision": 0.0, "truth": int(truth.sum()), "drawn": int(drawn.sum())}
    near_ink = distance_transform_edt(~ink) <= TOLERANCE
    near_truth = distance_transform_edt(~truth) <= TOLERANCE
    return {"recall": round(float((truth & near_ink).sum() / truth.sum()), 3),
            "precision": round(float((drawn & near_truth).sum() / drawn.sum()), 3),
            "truth": int(truth.sum()), "drawn": int(drawn.sum())}


# 清書で足す線（2026-12-13、利用者の指摘「ラフ画から清書まで線の量が少なくて情報量が少なく、描きたい絵がわからない」）。paths は
# 1 本の長い線にするために、短い切れ端・分かれ目のつなぎ・小さな輪を落とす。そのため騎士の兜の覗き穴の格子・剣の鍔・籠手の継ぎ目・
# 外の輪郭の短い切れ目のような、何の絵かを伝える短い線が線画にも清書にも無かった（実寸の騎士で正解の線の 17.5% を引いていない）。
# 清書（G ペン）は、線画の道を引いたあとに、人の線（drawn_truth。影と光の境を除いた線）のうち線画の道から離れた所を短い線として足す
MISSED_NEAR = 3       # 線画の道からこの画素（測った大きさ）より遠い正解の線の画素を、引いていない線とみる
MISSED_SHADE = 0.7    # 点のこの割合より多くが影と光の境なら、足さない（私の推測）
MISSED_LEAST = 0.015  # 引いていない線のつながりが、この割合（短い辺）より短い物は足さない。足す線は細いペン（入り抜きで細らない）で引き、つながる端は線まで伸ばす。0.008〜0.012 では足した短い線が隣の線に並ぶ 2 本目に数えられた（私の推測）
MISSED_TOUCH = 6        # 端がほかの線からこの画素（測った大きさ）の内に無い線は、浮いた切れ端として足さない（MISSED_ALONE より長い物は足す）
MISSED_ALONE = 0.04   # どこにもつながらなくても足す長さ（割合、短い辺。私の推測）
MISSED_SIDE = 5       # 点の半分より多くが、置いた線のこの画素（測った大きさ）の内を並んで走る線は、2 本目として足さない


def missed(reference, paths, scene=False, figure=True):
    """人の線（drawn_truth）のうち、paths（元の大きさの道）から MISSED_NEAR 画素より離れた所を、1 本ずつの道（元の大きさ）にした物。
    清書が線画の道に足して引く。長い物から置き、浮いた短い切れ端と、置いた線に並ぶ 2 本目は足さない。
    scene は drawn_truth と同じ。figure が偽（人物の写らない絵）なら、影と照りの境を外さない（物の角は、壁の吊り紐のような浅い線も
    同じ色味の明るさの段に見える）"""
    import numpy as np
    from PIL import Image, ImageDraw
    from scipy.ndimage import distance_transform_edt

    from atelier.ai import figure_ink
    from atelier.ai import stroke_shapes as sh

    truth = drawn_truth(reference, scene)
    if not truth.any():
        return []
    th, tw = truth.shape
    w, h = reference.size
    sx, sy = tw / w, th / h
    sheet = Image.new("L", (tw, th), 0)
    pen = ImageDraw.Draw(sheet)
    for path in paths:
        if len(path) >= 2:
            pen.line([(p[0] * sx, p[1] * sy) for p in path], fill=255, width=1)
    drawn = np.asarray(sheet) > 0
    far = truth & (distance_transform_edt(~drawn) > MISSED_NEAR) if drawn.any() else truth
    u = min(tw, th)
    found = []
    for pixels in figure_ink._chains(far):
        if len(pixels) < 2:
            continue
        length = sum(math.dist(a, b) for a, b in zip(pixels, pixels[1:]))
        if length >= MISSED_LEAST * u:
            found.append((length, pixels))
    found.sort(key=lambda item: -item[0])
    # 照りを囲む縁と、影と光の境は、塗りの工程が置く（鼻先の光の縁が、鼻の線を髪までつないだ）
    whole = [[(float(x / sx), float(y / sy)) for y, x in pixels] for _, pixels in found]
    if figure and not scene:
        shade = _shade_of(reference, [p if len(p) >= 3 else p + p[-1:] for p in whole])
        found = [f for f, p, dark in zip(found, whole, shade)
                 if dark.mean() <= MISSED_SHADE and not (_bulge(p, min(w, h)) and _lit_inside(reference, p))]
    out = []
    for length, pixels in found:
        if drawn.any():
            dist, (ny, nx) = distance_transform_edt(~drawn, return_indices=True)
        else:
            dist, ny, nx = np.full(drawn.shape, np.inf), None, None
        ys, xs = np.asarray(pixels).T
        ends = (dist[ys[0], xs[0]], dist[ys[-1], xs[-1]])
        if min(ends) > MISSED_TOUCH and length < MISSED_ALONE * u:
            continue   # どこにもつながらない短い切れ端
        if float((dist[ys, xs] <= MISSED_SIDE).mean()) > 0.5:
            continue   # 置いた線に並ぶ 2 本目
        smooth = [tuple(q) for q in figure_ink._smooth(pixels, SMOOTH)]
        # つながる端は、いちばん近い線の画素まで伸ばす（測りの 3〜6 画素の隙間を残すと、細い線が浮いた切れ端に見えた）
        if ends[0] <= MISSED_TOUCH and ny is not None:
            smooth.insert(0, (float(ny[ys[0], xs[0]]), float(nx[ys[0], xs[0]])))
        if ends[1] <= MISSED_TOUCH and ny is not None:
            smooth.append((float(ny[ys[-1], xs[-1]]), float(nx[ys[-1], xs[-1]])))
        points = sh.rdp([(float(x / sx), float(y / sy)) for y, x in smooth], 0.5)
        if len(set(points)) < 2:
            continue
        out.append(points)
        drawn = drawn.copy()
        drawn[ys, xs] = True
    return out
