"""工程に分けて描く（atelier/ai/phases.py）の、模型を使わない測り方と処理。

人が描くときに工程の合間で見ている物（重心、等身、左右の目、画面の重さ、光源と影の向き、目の光、縮めて見る・反転して見る）を数字にし、
模型で描かなくてもできる事（線の強弱、影の 2 段目）は、ここで絵に掛ける。どれも numpy と Pillow だけで、1 回 1 秒に届かない軽さにする
（工程を重くすると進まず、まとめるとメモリが溢れて落ちたので）。

しきい値はどれも私の推測の値で、Actions の phase-bench の絵で見直す。
"""
from __future__ import annotations

from atelier.figure import part as figure_part

BG_DIFF = 30          # 四隅の色からこれだけ離れた画素を人物（紙でない所）とする（0〜255 の RGB の距離）
BALANCE_MOST = 0.6    # 重心が足の幅の中心から、足の幅のこの割合より外れたら「立てない」とする
HEADS = (2.0, 9.5)    # 等身の範囲。外れたら体の比が崩れている
EYE_TILT = 0.25       # 左右の目の高さの差が、目の間の幅のこの割合を超えたら崩れ
WEIGHT_MOST = 0.35    # ラフ画の画面の重さ（暗い塊）の重心が、真ん中から幅のこの割合より外れたら釣り合いが悪い
LINE_GAP_MOST = 0.75  # 人物の外の輪郭のうち、線の無い所の割合がこれを超えたら輪郭が途切れている
LINE_CONTRAST_LEAST = 40   # 線の強弱で暗くする画素は、紙（明るさの 90 パーセント点）よりこれ以上暗い物だけ（私の推測）
LINE_PIECE_LEAST = 12     # 線の強弱で暗くする塊の最小の画素数。これより小さい点は紙の目やハッチングの粒で、太らせると破線になる（私の推測）
LINE_WEIGHT_LEAST = 0.47   # 外の輪郭の帯のうち線の画素（_line_dark。線画は半分の濃さまで）の割合がこれ未満なら、線の強弱が無い。2 画素の細い線は 0.415〜0.459、weight_lines で太らせると 0.484〜0.529（256×384 と 832×1216 の線の形、黒と薄い線で測った）。前は 20 パーセント点だけで線を数え、太らせても 0.14〜0.30 で 0.45 に届かず、線の強弱の崩れは直せないまま残った
LINE_THICK_LEAST = 4.0    # 外の縁に触れる線の太さ（画素、75 パーセント点。短い辺 832 画素の絵で）がこれ以上なら、外の輪郭は太く引けている。
                          # 細い線の絵 5 枚は 3.0、強弱の付いた絵 6 枚は 4.66 以上（256×384 と 832×1216）
LINE_INK_SPREAD = 24   # 同じ線の墨の濃さのばらつき。一番濃い線（20 パーセント点）からこの明るさまでは同じ線に数える（私の推測。暗い塗りの 70 前後は入れない）
FIGURE_LEAST = 0.02    # 主役の範囲が絵のこの割合より狭ければ、範囲が読めていないとみる（私の推測）
FIGURE_BAND = 12       # 部位分けの縁と線のずれを許す幅（画素、短い辺 768 画素の絵で。私の推測。本物の清書 1 枚のずれは 6 画素ほど）
FACE_MARK_LEAST = 3    # 顔の中の線のつながり・切れを見るとき、これより小さい点は線に数えない（画素。私の推測）
FIGURE_LINED = 0.5     # 主役の縁のうち線のある割合がこれより少なければ、範囲が線と合っていない（私の推測）
LINE_MAX_GAP_MOST = 0.25   # 外の輪郭のうち、線の無い所が続く一番長い区間がこれを超えたら、線が途中でずれている（私の推測）
LINE_GAP_FILL_SHARE = 0.25   # 線の絵で、穴埋めで増えた面積が形の枠のこの割合未満なら、輪郭の長い途切れで穴埋めが漏れた疑い（閉じた絵 0.81・短い途切れ 0.81・辺が丸ごと無い絵 0.13〜0.15 で測った。私の推測）
LINE_GAP_GAIN_SHARE = 0.08   # 線の端点どうしをつないで新しく囲まれる面積が、形の枠のこの割合以上なら、そのつなぎを輪郭の欠けとみる（私の推測）
LINE_GAP_SPAN = 0.9          # つなぐ端点どうしの距離は、形の枠の対角のこの割合まで（私の推測）
# 穴埋めで確かめる端点の組の数には上限を置かない（前は測る速さのため 24 組で打ち切り、それより短い途切れを見落としていた）
LINE_GAP_BRIDGES = 4         # 輪郭の欠けとしてつなぐ本数の上限（私の推測）
OUTLINE_GROW = 0.0015      # 外の輪郭を太らせる幅（短い辺の割合。64 画素なら 1 画素、768 画素なら 1 画素、1216 画素なら 2 画素。私の推測）。0.004（768 画素で 3 画素）では線が 8 画素になり、顔の幅 130 画素の全身の絵で輪郭が潰れて見えた（検証 46127844791）
DUST_MAX_PIXELS = 64       # ゴミ: 塊の画素数がこれ以下ならゴミ（私の推測）
DUST_SIZE_MOST = 0.05      # ゴミ: 塊の長い辺が短い辺のこの割合以下（ただし 3 画素以上）ならゴミ（私の推測）
DUST_PATTERN_MIN = 8       # ゴミ: 同じくらいの大きさの小さい塊がこれ以上あれば、ゴミではなく模様（星・雪・質感）（私の推測）
DUST_PATTERN_SPAN = 0.25   # ゴミ: 模様とみなすには、塊の集まりが絵の幅・高さのこの割合以上に広がっていること（私の推測）。一か所に固まった欠片は模様ではない
DETAIL_RANGE = 24          # ディテール: 局所の明暗の変化がこれを超えた画素をディテールとする（私の推測）
DETACH_MOST = 0.08         # 位置ずれ: 主役から離れた塊が、短い辺のこの割合より近くにあれば体から離れた部位（私の推測）
DETACH_TOUCH = 0.015       # 位置ずれ: つながっている物との隙間が短い辺のこの割合以内の塊は、つながっている物とみなす（768 画素で 12 画素。本物の線画で、袖口と手の隙間は 2〜3 画素、1 本ずつ別の線で描かれた指どうしの隙間は 8〜11 画素。私の推測）
DETACH_SPAN_MOST = 0.9     # 位置ずれ: 枠が絵の幅か高さのこの割合以上に渡る塊は背景の線とみなす（私の推測）
DETACH_LINE_THIN = 0.006   # 位置ずれ: 塊の平均の厚み（画素数÷枠の長い辺）が、短い辺のこの割合（ただし 3 画素以上）以下なら、部位や物ではなく 1 本の線とみなす（私の推測）
DETACH_LINE_LONG = 4.0     # 位置ずれ: 線とみなすには、枠の長い辺が短い辺のこの倍数以上に長いこと（私の推測）
DETACH_ERASE_MOST = 0.06   # 位置ずれ: 枠の長い辺が短い辺のこの割合以下なら、部位ではなく欠片とみなして線画で消して扱う（私の推測）
HORIZON_TILT_MOST = 2.0    # 画角: 地平線の傾きがこれ（度）を超えたら傾いている（私の推測）
HORIZON_COVER = 0.6        # 画角: 絵の幅のこの割合以上を 1 本の直線で渡る横の段だけを地平線の候補にする（人物に隠れる分を残す。私の推測）
HORIZON_SIDE = 0.6         # 画角: 地平線の候補は、左右の 3 分の 1 のそれぞれでもこの割合以上に段がある（人物は真ん中に立つので、端では地平線が見える）。0.8 では本物の絵を 5〜8 度回した絵の 57 枚のうち 17 枚しか傾きを拾えず、0.6 で 34 枚（崩れの無い絵 305 枚の取り違えは 9 枚→12 枚）
HORIZON_SPAN = 20.0        # 画角: 測る傾きの範囲（度）
HORIZON_STEP = 0.5         # 画角: 傾きを振る刻み（度）
BLEED_SAT = 60             # 色のにじみ: 紙の上の画素の彩度がこれ以上なら色がはみ出している（私の推測）
BLEED_MOST = 0.005         # 色のにじみ: はみ出した色の画素が絵全体のこの割合を超えたらにじんでいる（私の推測）
LINE_FROM_LOW = 2.0       # 線を抜く: 周りより暗い分（0〜255）がこれ以下なら紙（色のむらを線にしない。私の推測）
LINE_FROM_HIGH = 10.0     # 線を抜く: 周りより暗い分がこれ以上なら線の黒（832x1216 の色の絵で、外の輪郭の途切れ 0.195・一番長い途切れ 0.007）
INK_SAT_FROM = 30.0       # 線をそろえる: 色の濃さ（RGB の最大と最小の差）がこれを超えた所から紙に戻し始める（私の推測）
INK_SAT_SPAN = 40.0       # 線をそろえる: 色の濃さがこの幅だけ上がると、完全に紙に戻す（私の推測）
INK_FIRM_FROM = 0.10      # 線をそろえる: 紙からの暗さがこの割合までは紙に戻す（紙のむらを線にしない。私の推測）
INK_FIRM_FULL = 0.40      # 線をそろえる: 紙からの暗さがこの割合に届いた線は黒にする（薄い線を黒まで引き上げる。私の推測）
INK_SPECK_SIDE = 18       # 線をそろえる: 塊の長い辺（周りを 2 画素ふくらませて測る）がこれ以下の孤立した欠片は、濃さを引き上げない（私の推測）
LINE_THIN_LOW = 30.0      # 線を抜く: 細い線を埋めた絵との差がこれ以下なら紙（私の推測）
LINE_THIN_HIGH = 90.0     # 線を抜く: 細い線を埋めた絵との差がこれ以上なら線の黒（私の推測）
LINE_SOLID_DARK = 100.0    # 線を抜く: これより暗い線の幅ほどの所は、縁だけでなく中まで線にする（0〜255 の明るさ。私の推測）
ROUGH_DARKNESS = 0.6      # ラフを抜く: 鉛筆の線の濃さ（ペンの黒を 1 として。私の推測）
ROUGH_COARSE = 1.6        # ラフを抜く: ぼかしの幅の倍率（細部を拾わない。私の推測）
# 暗い画素の左右の割合は髪・服の色にも左右されるので、極端な場合（3 割未満）だけ見る（私の推測）
OUTER_DARK = 0.65     # 線の強弱: 外の輪郭の線をこの倍率まで暗くする（手前・外側を太く濃く）
SHADE2 = 0.70         # 影の 2 段目: 影の中の一番暗い所をこの倍率で暗くする。0.82 では変わりが平均 0.20 で DIFF_MIN（0.5）を下回り、影の工程が絵を変えなかったので強くした
SHADE2_PART = 0.25    # 影の 2 段目にする割合（人物の画素のうち暗い方から）。0.12 では変わる画素が少なく、影の工程が絵を変えなかったので広げた
SHADE2_SCENE = 0.6       # 影の 2 段目: 紙でない所が絵のこの割合を超えたら、背景のある絵とみて人物の形で切らない（私の推測）
SHADE2_SIDE_RAMP = 0.15  # 影の 2 段目: 左右の境をなだらかにする幅（人物の幅の割合。私の推測）
SHADE2_LUM_RAMP = 24.0   # 影の 2 段目: 明るさの境をなだらかにする幅（0〜255。私の推測）
CATCHLIGHT = 200      # 目の中にこれより明るい画素が無ければ、目の光が無い
EYE_BLOB_WIDE = 1.6   # 目の光を置く瞳の塊: 幅が高さのこの倍を超える塊は眉・まつ毛とみなす（本物の絵の眉の欠片は 2.5。私の推測）
EYE_BLOB_AREA = 0.04  # 目の光を置く瞳の塊: 囲みの面積のこの割合より小さい塊は瞳ではない（私の推測）
EYE_BLOB_FILL = 0.4   # 目の光を置く瞳の塊: 枠に占める割合がこれ未満の細い塊は線とみなす（私の推測）
EYE_OPEN = 0.08       # 瞳を探す: 暗い所から、囲みの短い辺のこの割合より細い所（まつ毛・眉・髪の筋）を外して、瞳と前髪・まつ毛のつながりを切る（私の推測）
EYE_HAIR = 0.35       # 瞳を探す: 囲みの短い辺のこの割合の半径の円が入る暗い所は、瞳ではなく太い髪の塊とみて外す（瞳の幅は囲みの半分ほど。私の推測）
EYE_ROUND_AT = 0.75   # 瞳を探す: 髪を外した残りの塊は、上からこの割合の高さの幅を見る（私の推測）
EYE_ROUND_LOW = 0.5   # 瞳を探す: その高さの幅が一番広い所のこの割合より狭い塊は、下へ尖る前髪の先とみなす（半円は 0.66、三角は 0.25。私の推測）
EYE_ROUND_FILL = 0.5  # 瞳を探す: 髪を外した残りの塊（穴を埋めた形）が枠に占める割合がこれ未満なら、瞳ではない（半円は 0.79。本物の絵の、まつ毛と前髪の切れ端が付いた瞳は 0.6 前後。私の推測）
EYE_TALL = 1.2        # 瞳を探す: 髪を外した残りの塊は、下から、それまでの一番広い幅のこの倍の高さで切る（瞳の見えている所は幅より大きくは高くない。上はまつ毛と前髪。私の推測）
EYE_NECK = 0.7        # 瞳を探す: 幅がそれまでの一番広い幅のこの割合より狭くなった所を、瞳と上の物（まつ毛・前髪の筋）の間のくびれとみて切る（私の推測）
EYE_DARK = 0.62       # 目を探す: 肌の明るさのこの割合より暗い所を、瞳・まつ毛・髪の候補にする（私の推測）
EYE_SEEK_UP = 0.6     # 目を探す: 体の点の目から上へ、目の距離のこの割合まで見る（体の点が正しい顔では、目は体の点の上下に目の距離の 0.25 倍ずつ広がる。体の点が目より少し下に出ても、目の上の端が窓の縁に触れない幅。私の推測）
EYE_SEEK_DOWN = 0.8   # 目を探す: 体の点の目から下へ、目の距離のこの割合まで見る（アニメの顔では体の点が眉の高さにずれ、本物の絵で目の距離の 0.54 倍だけ下に目があった）
EYE_SEEK_SIDE = 0.45  # 目を探す: 体の点の目から左右へ、目の距離のこの割合まで見る（両目の窓が重ならない幅。私の推測）
EYE_PUPIL_LEAST = 0.1   # 目を探す: 瞳の塊の幅と高さが、目の距離のこの割合より小さければ瞳ではない（鼻・口の点。私の推測）
EYE_PAIR_PAD = 0.8     # 両目を一緒に探す窓: 両目の点の外へ、目の距離のこの倍まで見る（体の点の目の幅は本物の絵で実際の 0.7〜1.4 倍。私の推測）
EYE_PAIR_TILT = 0.4    # 両目を一緒に探す: 2 つの瞳の縦のずれが横の離れのこの倍を超える組は目ではない（私の推測）
EYE_PAIR_SIZE = 2.5    # 両目を一緒に探す: 2 つの瞳の面積の比がこれを超える組は目ではない（私の推測）
EYE_LASH_TALL = 0.6     # 瞳を探す: 太い上のまつげと一つながりの瞳は、塊の一番高い列のこの割合より低い列（まつげだけの列）を外して見る（剣士 832×1216 で瞳の列 33 画素、まつげだけの列 12 画素前後。私の推測）
EYE_LASH_BAND = 0.25    # 瞳を探す: 残した瞳の列は、外したまつげだけの列の一番下より、瞳の列の高さのこの割合以上下へ垂れ下がる（剣士 832×1216 で 0.39。私の推測）
EYE_BROW_BELOW = 1.0    # 目を探す: 塊のすぐ下（塊の高さのこの倍まで、塊の幅の中）に塊より多い暗い画素があれば、塊は眉（下に目がある）とみる（私の推測）
EYE_PUPIL_MOST = 0.5    # 目を探す: 瞳の塊の幅と高さが、目の距離のこの割合より大きければ瞳ではない（髪の束。私の推測）
EYE_RING_HOLE = 0.15    # 人物でない目を探す: 暗い塊が囲む明るい所が塊のこの割合以上なら、明るい瞳（黄・橙・緑）を暗い縁が囲んだ目とみる（狼の目で 0.2〜0.25。眉・鼻・毛の塊は明るい所を囲まない。私の推測）
EYE_RING_WIDE = 2.0     # 人物でない目を探す: 明るい瞳を囲んだ目は、幅が高さのこの倍まで目とみる（アーモンドの形の目。狼の右目で 1.8。私の推測）
SHRINK = 8            # 縮めて見る倍率
SHRINK_CONTRAST = 12  # 縮めた絵で人物と紙の明るさの差がこれより小さければ、主役が目立たない
FLIP_MOST = 0.32      # 顔を左右に反転して重ねた差（0〜1）がこれを超えたら、顔が片側に歪んでいる

FACE_PART = 11                         # 部位分けの顔
SKIN = {FACE_PART, 12, 13, 14, 15}            # 部位分け（part_labels.seg）の顔・脚・腕
HAIR = {2}
WEAR = {1, 3, 4, 5, 6, 7, 8, 9, 10, 16, 17}   # 帽子・眼鏡・服・靴・鞄・マフラー


def _np(image):
    import numpy as np
    return np.asarray(image.convert("RGB"), dtype=np.int16)


def luminance(image):
    import numpy as np
    a = _np(image).astype(np.float32)
    return a[..., 0] * 0.299 + a[..., 1] * 0.587 + a[..., 2] * 0.114


def silhouette(image):
    """人物（紙でない所）の真偽の配列。四隅の色の中央を紙の色とする。部位分けがあればそれを使う"""
    import numpy as np
    a = _np(image)
    h, w = a.shape[:2]
    k = max(2, min(w, h) // 20)
    corners = np.concatenate([a[:k, :k].reshape(-1, 3), a[:k, -k:].reshape(-1, 3), a[-k:, :k].reshape(-1, 3), a[-k:, -k:].reshape(-1, 3)])
    paper = np.median(corners, axis=0)
    return np.sqrt(((a - paper) ** 2).sum(axis=2)) > BG_DIFF


def subject_mask(image):
    """主役の形（真偽の配列）。紙との差で取った形（silhouette）の、描いた物に囲まれた穴を埋めた物。
    白い服・白い靴下・白目は紙と同じ白でも描いた物で、主役の一部。紙との差だけで取ると、白い物の所が主役から欠け、
    影を置く所・直す枠が主役に重なるかの判定から外れた。囲まれていない白（主役の外の紙）は入れない。
    scipy が無ければ silhouette と同じ"""
    m = silhouette(image)
    try:
        from scipy import ndimage
        return ndimage.binary_fill_holes(m)
    except Exception:   # noqa: BLE001  scipy が無ければ、穴を埋められない
        return m


def parts(image):
    """部位分けの番号の配列。部位分けの模型が無いときは None（測れなかったことを測れたことにしない）"""
    try:
        from atelier.ai import part_labels
        return part_labels.seg(image)
    except Exception:   # noqa: BLE001
        return None


def parts_known(image):
    """部位分けの番号の配列を、同じ絵をもう読んだときだけ返す（模型は呼ばない）。読んでいなければ None。
    部位分けの部品が無い（ImportError）・絵が読めない（OSError、ValueError）ときは黙って None にする。ほかの例外は None にしたうえで
    記録に残す（全部を黙って捨てると、覚えの鍵の作り方を変えたときの間違いまで「読んでいない」に見え、アタリが前の線のまま進む訳が分からなかった）"""
    try:
        from atelier.ai import part_labels
        if part_labels._key(image) not in part_labels._SEG:
            return None
        return part_labels.seg(image)
    except (ImportError, OSError, ValueError):
        return None
    except Exception:   # noqa: BLE001  描く流れは止めない。訳は記録に残す
        import logging
        logging.getLogger(__name__).warning("覚えた部位分けを読めませんでした", exc_info=True)
        return None


def thumb_weight(image) -> dict:
    """ラフ画の画面の重さ: 64 画素に縮め、暗い塊の重心が真ん中からどれだけ外れているか（幅・高さの割合）"""
    import numpy as np
    from PIL import Image
    small = image.convert("L").resize((64, max(8, int(64 * image.height / image.width))), Image.BOX)
    a = 255.0 - np.asarray(small, dtype=np.float32)
    total = float(a.sum()) or 1.0
    ys, xs = np.mgrid[0:a.shape[0], 0:a.shape[1]]
    cx, cy = float((a * xs).sum() / total) / a.shape[1], float((a * ys).sum() / total) / a.shape[0]
    return {"weight_x": round(abs(cx - 0.5), 3), "weight_y": round(cy, 3), "ink": round(total / a.size / 255, 3)}


def balance(image, mask=None) -> dict:
    """重心: 人物の画素の重心の横の位置が、下の 8% の行（足）の幅の中心からどれだけ外れているか（足の幅の割合）"""
    import numpy as np
    m = silhouette(image) if mask is None else mask
    ys, xs = np.nonzero(m)
    if len(xs) < 50:
        return {"readable": False}
    y1 = ys.max()
    y0 = y1 - max(2, int((y1 - ys.min()) * 0.08))
    feet = xs[ys >= y0]
    mid, width = (feet.min() + feet.max()) / 2, max(feet.max() - feet.min(), m.shape[1] * 0.1)
    off = abs(float(xs.mean()) - mid) / width
    return {"readable": True, "balance": round(off, 3), "height": int(y1 - ys.min())}


def heads(points: dict, height: int) -> float | None:
    """等身: 人物の高さ ÷ 頭の高さ。頭の高さは、目から肩の中ほどまでの 1.3 倍とみる（私の推測の比）"""
    need = ("left_eye", "right_eye", "left_shoulder", "right_shoulder")
    if not height or not all(k in points for k in need):
        return None
    eye = (points["left_eye"][1] + points["right_eye"][1]) / 2
    sh = (points["left_shoulder"][1] + points["right_shoulder"][1]) / 2
    head = abs(sh - eye) * 1.3
    return round(height / head, 2) if head > 1 else None


def eye_tilt(points: dict) -> float | None:
    """左右の目の高さの差 ÷ 目の間の幅"""
    if "left_eye" not in points or "right_eye" not in points:
        return None
    (lx, ly), (rx, ry) = points["left_eye"][:2], points["right_eye"][:2]
    return round(abs(ly - ry) / max(abs(lx - rx), 1.0), 3)


def _erode(m, r):
    """MinFilter(2r+1) と画素まで同じ。PIL のフィルターは r の 2 乗で遅く、Pro モードの線の数え（line_loss、r=24）で
    1 回 4.8 秒かかっていた。横と縦に分けて取る（atelier/ai/morphology.py）"""
    import numpy as np
    from atelier.ai.morphology import min_filter
    return min_filter(np.asarray(m, dtype=bool), 2 * int(r) + 1)


def _dilate(m, r):
    """MaxFilter(2r+1) と画素まで同じ（_erode の訳を見る）"""
    import numpy as np
    from atelier.ai.morphology import max_filter
    return max_filter(np.asarray(m, dtype=bool), 2 * int(r) + 1)


def _max_gap_run(edge, near):
    """輪郭のうち線の無い所が続く一番長い区間の、輪郭全体に対する割合。線の無い所を塊に分け、一番大きい塊で見る。
    散らばった小さな途切れは小さく、一か所で長く途切れた線のズレは大きく出る"""
    import numpy as np
    gap = edge & ~near
    if not gap.any() or not edge.any():
        return 0.0
    try:
        from scipy import ndimage
    except Exception:   # noqa: BLE001  scipy が無ければ、線の無い所の割合で代用する
        return float(gap.sum()) / max(int(edge.sum()), 1)
    lab, n = ndimage.label(gap)
    if n == 0:
        return 0.0
    sizes = ndimage.sum(gap, lab, range(1, n + 1))
    return float(sizes.max()) / max(int(edge.sum()), 1)


def _filled_silhouette(image):
    """シルエットの穴を埋めた物（外の輪郭を取るときに使う）。線画は輪郭だけの絵で、中の紙が穴になる。穴を埋めないと、内側の細い線まで外の輪郭と見てしまう。
    線の絵（形の画素がほとんど縁だけの細い線の集まり）では、輪郭の線に完全に無い区間（紙に戻った所）が
    あると、穴埋めがそこから漏れて形が残った線だけに崩れてしまう。崩れた形を基準に外の輪郭を測ると、
    途切れた所ほど基準から消えて、輪郭の途切れが測れない（短い区間でも形全体が崩れる）。
    そこで線の絵は、埋める前に線を少し太らせて切れ目をつないでから埋める。太らせるのは形の基準だけで、
    測る線そのものは変えない。つなげるのは太らせた幅の 2 倍までの区間。それより長い区間は漏れたままになる。
    scipy が無ければ、埋めていないシルエットを返す"""
    import numpy as np
    m = silhouette(image)
    try:
        from scipy import ndimage
    except Exception:   # noqa: BLE001  scipy が無ければ、穴を埋められない
        return m
    if m.sum() >= 50 and _erode(m, 1).sum() < m.sum() * 0.65:
        # 線の絵: 形の画素の多くが縁（細い線）。面で塗られた絵（色の絵）は中身が詰まっているので触らない
        r = max(2, round(min(image.size) * 0.05))
        m = _erode(_dilate(m, r), r)   # 切れ目をつなぐ（閉じる）。形の外へは広げない
    return ndimage.binary_fill_holes(m)


def _chord_mask(shape, p1, p2, width):
    """2 点を結ぶ直線の画素（真偽の配列）。輪郭の欠けをつなぐ線を描くのに使う"""
    import numpy as np
    from PIL import Image, ImageDraw
    im = Image.new("L", (shape[1], shape[0]), 0)
    ImageDraw.Draw(im).line([p1[0], p1[1], p2[0], p2[1]], fill=1, width=width)
    return np.asarray(im) > 0


def _outline_bridges(m):
    """線の絵の輪郭に長い途切れがあるとき、基準の形を取り戻すためのつなぎをした形（穴埋めした物）を返す。
    _filled_silhouette の物差し（線を太らせて切れ目をつないでから埋める）は、太らせた幅の 2 倍より
    長い区間では穴埋めが漏れて基準が残った線だけに崩れる。辺が丸ごと無いような長い途切れほど、
    基準から消えて測れなくなる。そこで、漏れた疑いのあるときだけ、残った線の端点どうしを直線で
    つないでみて、中身が大きく囲まれるようになる組だけを輪郭の欠けとして数え、形を取り戻す。
    髪の先のような小さい輪は囲まれる面積が小さいので拾わない。今ある線を横切る組も使わない。
    つなげる物が無ければ None。大きい絵は縮めて探し（つなぎの判定は大きさによらない）、
    決まったつなぎだけ元の大きさで引き直す"""
    import numpy as np
    from scipy import ndimage
    h, w = m.shape
    scale = max(1, int(np.ceil(max(h, w) / 320)))
    if scale > 1:
        # 縮小はブロックの最大値で取る。平均で縮めると細い線が途切れて、端点だらけになる
        ph, pw = (scale - h % scale) % scale, (scale - w % scale) % scale
        padded = np.pad(m, ((0, ph), (0, pw)))
        sm = padded.reshape(padded.shape[0] // scale, scale, padded.shape[1] // scale, scale).max(axis=(1, 3))
    else:
        sm = m
    net = _dilate(sm, 2)   # 線を少し太らせ、画素の隙間で端点が増えないようにする
    lab, n = ndimage.label(net)
    if n == 0:
        return None
    sizes = ndimage.sum(net, lab, range(1, n + 1))
    keep = np.zeros(n + 1, bool)
    keep[1:] = sizes >= max(16, float(sizes.max()) * 0.08)   # 小さい塊（目などの内側の線）は輪郭の網に入れない
    keep[0] = False
    net = keep[lab]
    if not net.any():
        return None
    ys, xs = np.nonzero(sm)
    bbox = float((xs.max() - xs.min() + 1) * (ys.max() - ys.min() + 1))
    diag = float(np.hypot(xs.max() - xs.min(), ys.max() - ys.min())) or 1.0
    thin = _erode(net, 2)   # 太らせた分を戻して線の芯にする
    # 端点: 芯の画素のうち、周りの輪で線の塊が 1 つだけの物（交差数 1）。隣の数だけでは、
    # 角に斜めに接した短い残りが角と一緒になって端点にならない
    pad = np.pad(thin, 1)
    ring = [pad[1 + dy:1 + dy + thin.shape[0], 1 + dx:1 + dx + thin.shape[1]]
            for dy, dx in ((-1, 0), (-1, 1), (0, 1), (1, 1), (1, 0), (1, -1), (0, -1), (-1, -1))]
    cross = np.zeros(thin.shape, int)
    for i in range(8):
        cross += (~ring[i]) & ring[(i + 1) % 8]
    elab, en = ndimage.label(thin & (cross == 1), structure=np.ones((3, 3), bool))
    points = []
    for k in range(1, en + 1):
        ey, ex = np.nonzero(elab == k)
        if len(ex):
            points.append((float(ex.mean()), float(ey.mean())))   # 端点の固まりは重心を端点とする
    if len(points) < 2 or len(points) > 80:
        return None
    wall = net.copy()
    filled = ndimage.binary_fill_holes(wall)
    bridges = []
    while len(bridges) < LINE_GAP_BRIDGES and len(points) >= 2:
        pairs = []
        for i in range(len(points)):
            for j in range(i + 1, len(points)):
                d = float(np.hypot(points[j][0] - points[i][0], points[j][1] - points[i][1]))
                if 6 <= d <= diag * LINE_GAP_SPAN:
                    pairs.append((d, i, j))
        pairs.sort(reverse=True)   # 長い途切れを探す物差しなので、長い組から確かめる
        best = None
        for _d, i, j in pairs:
            chord = _chord_mask(wall.shape, points[i], points[j], 5)
            mid = chord.copy()
            for px, py in (points[i], points[j]):
                yy, xx = np.ogrid[:wall.shape[0], :wall.shape[1]]
                mid &= (xx - px) ** 2 + (yy - py) ** 2 > 49   # 両端の近くは線の端に重なるので除く
            if (mid & wall).sum() > 2:
                continue   # 今ある線を横切る組は、輪郭の欠けではない
            cand = wall | chord
            f2 = ndimage.binary_fill_holes(cand)
            gain = int(f2.sum()) - int(filled.sum())
            if gain >= bbox * LINE_GAP_GAIN_SHARE and (best is None or gain > best[0]):
                best = (gain, cand, f2, i, j)
        if best is None:
            break
        _, wall, filled, i, j = best
        bridges.append((points[i], points[j]))
        points = [p for k, p in enumerate(points) if k not in (i, j)]
    if not bridges:
        return None
    if scale == 1:
        return filled
    # 元の大きさで作り直す。縮めた絵の端点は元の画素ではずれるので、つなぎは少し伸ばして線に重ねる
    wall = _dilate(m, 2)
    for (x1, y1), (x2, y2) in bridges:
        dx, dy = x2 - x1, y2 - y1
        d = float(np.hypot(dx, dy)) or 1.0
        ext = scale * 1.5
        p1 = (x1 * scale - dx / d * ext, y1 * scale - dy / d * ext)
        p2 = (x2 * scale + dx / d * ext, y2 * scale + dy / d * ext)
        wall |= _chord_mask(wall.shape, p1, p2, 5)
    return ndimage.binary_fill_holes(wall)


def _line_dark(image, lum, m):
    """線の画素。一番暗い所（形の中の 20 パーセント点）までを線とし、線画（line_like）では、その濃さと紙の明るさの中ほどより
    暗い画素も線に入れる（半分の濃さで線の幅を測る）。20 パーセント点だけで決めると、線が形の 2 割を超える絵（清書で外の輪郭を
    太く濃くした線画）では、同じ線の芯と縁の間で点が切れ、太らせた縁を「線でない」と数えた。線の強弱を付けるほど
    線の強弱（weight）が下がり、輪郭が途切れたと読んで、清書の線の強弱の直しが毎回捨てられた（線の強弱は仕上げへ持ち越した）"""
    import numpy as np
    core = float(np.percentile(lum[m], 20))
    # 真っ黒な線だけのとき 20 パーセント点が 0 になるので、< ではなく <= で見る。墨の濃さのばらつき（LINE_INK_SPREAD）までは同じ線に
    # 数える。太い線が形の 2 割を超えた塗った絵では、点が一番濃い線の中で切れ、少し薄い同じ輪郭の線（明るさ 20 前後）を線でないと
    # 数え、塗りの縁を「輪郭の途切れ」と読んだ（最終検品の 線が途中でずれている 0.378。点は 6.2 で、右の輪郭の線は 20〜21）
    dark = m & (lum <= core + LINE_INK_SPREAD) | (lum <= core)
    if line_like(image):
        paper = float(np.percentile(lum, 90))
        dark |= m & (lum <= (core + paper) / 2)
    return dark


HEAD_PARTS = (1, 2, 3, 11)   # 部位分けの帽子・髪・眼鏡・顔
HEAD_SHARE_LEAST = 0.05      # 主役の範囲のうち頭がこの割合より少なければ、頭が欠けているとみる（私の推測。読めている 20 枚は 0.099 から、頭の欠けた鎧の絵は 0）
POINTS_OUT_MOST = 0.25       # 骨組みの点のうち、主役の範囲の外にある割合がこれを超えれば、体が欠けているとみる（私の推測）


def figure_trusted(labels, points=None) -> bool:
    """部位分けが読んだ主役の範囲に、頭や体の大きい欠けが無いか。欠けた所も線で囲まれているので、縁と線の合い方だけでは分からず、
    鎧の頭と胸が欠けた絵で、胸の中の線が外の輪郭として太った（B-765）。骨組みの点が読めていれば、点が範囲の中にあるかで見る。
    点が読めていなければ、頭の部位の割合で見る"""
    import numpy as np
    from scipy import ndimage
    figure = ndimage.binary_fill_holes(labels > 0)
    if not figure.any():
        return False
    h, w = figure.shape
    seen = [(x, y) for x, y in (p[:2] for p in (points or {}).values()) if 0 <= x < w and 0 <= y < h]
    if len(seen) >= 5:
        away = ndimage.distance_transform_edt(~figure)
        band = max(2, round(FIGURE_BAND * min(h, w) / 768.0))
        return sum(away[int(y), int(x)] > band for x, y in seen) <= POINTS_OUT_MOST * len(seen)
    return float(np.isin(labels, HEAD_PARTS).sum()) >= HEAD_SHARE_LEAST * float(figure.sum())


GAP_TOUCH = 0.4   # 部位分けの欠けとみて足す所の縁のうち、主役の範囲に接する割合の下限（私の推測。頬とあごの欠けは 0.63、髪と扉の間の壁は 0.08、脚の横の地面は 0.0）


def _fill_figure_gaps(figure, ink, c):
    """線で囲まれた紙ごとに、半分以上が主役の範囲で、残りが範囲に食い込んだ欠けなら、その紙の全部を主役とする。部位分けの縁が
    線の無い所を通るのは、部位分けの欠け（頬とあごが背景と読まれた顔で、口の線まで外の輪郭として太った。B-765）。
    線の途切れから背景へ続く紙は、残りの縁が主役にほとんど接しないので足さない。絵の端から続く紙も背景なので見ない"""
    import numpy as np
    from scipy import ndimage
    lab, n = ndimage.label(~_dilate(ink, c))
    if not n:
        return figure
    rim = np.zeros(figure.shape, bool)
    rim[[0, -1]] = True
    rim[:, [0, -1]] = True
    share = ndimage.mean(figure, lab, range(1, n + 1))
    open_ = np.bincount(lab[rim & ~figure], minlength=n + 1)[1:] > 0
    filled = figure.copy()
    places = ndimage.find_objects(lab)
    for k in np.flatnonzero((share >= 0.5) & (share < 1.0) & ~open_):
        box = tuple(slice(max(0, b.start - c - 2), b.stop + c + 2) for b in places[k])
        gap = (lab[box] == k + 1) & ~figure[box]
        edge = ndimage.binary_dilation(gap, iterations=2) & ~gap
        if (edge & figure[box]).sum() >= GAP_TOUCH * edge.sum():
            filled[box] |= _dilate(gap, c + 1)
    return ndimage.binary_fill_holes(filled)


def subject_scale(shape) -> float:
    """主役の大きさ（1 が、絵の短い辺いっぱいの主役）。主役の輪郭に要る太さと、太らせる幅は、絵でなく主役の大きさで決める。
    絵の大きさで決めると、寝室の中の幅 25% の人物の輪郭が塊になった（B-764）"""
    from scipy import ndimage
    lab, n = ndimage.label(shape)
    if not n:
        return 1.0
    big = max(max(s.stop - s.start for s in b) for b in ndimage.find_objects(lab))
    return min(1.0, big / min(shape.shape))


def subject_shape(image, figure):
    """線の絵での主役の形（真偽の配列。外の輪郭の線まで含む）。figure は元の絵の部位分けで読んだ主役の範囲。
    部位分けの縁は線から数画素ずれるので、縁のまわり（FIGURE_BAND）だけは絵の線に合わせる: 主役から離れた紙から、線を越えずに
    届く所を外とし、残りを主役とする。背景の線は細いので落とす。線と合わない範囲（縁に線が無い）・線の絵でない絵は None"""
    import importlib.util

    import numpy as np
    from scipy import ndimage
    if importlib.util.find_spec("skimage") is None:
        return None   # 線を 1 本ずつたどるのに要る。無ければ、主役を分けずに太らせて測る
    if figure is None or figure.shape != (image.height, image.width) or not line_like(image):
        return None
    figure = ndimage.binary_fill_holes(figure)
    if figure.mean() < FIGURE_LEAST:
        return None
    scale = min(image.size) / 768.0
    band = max(2, round(FIGURE_BAND * scale))
    lum = luminance(image)
    ink = lum <= float(np.percentile(lum, 90)) - LINE_CONTRAST_LEAST
    figure = _fill_figure_gaps(figure, ink, max(1, round(2 * scale)))
    outer, inner = ndimage.distance_transform_edt(~figure) > band, ndimage.distance_transform_edt(figure) > band
    # 線の小さい途切れから中へ漏れないように、線を c 画素だけ広げて外をたどり、たどった後に同じだけ戻す
    c = max(1, round(2 * scale))
    wall = _dilate(ink, c) | inner
    lab, n = ndimage.label(~wall)
    size, seeded = ndimage.sum(~wall, lab, range(1, n + 1)), ndimage.sum(outer, lab, range(1, n + 1))
    # 腕と胴の間のように、背景の線で閉じて外から届かない紙は、大部分が主役の範囲の外なら外とみる
    beyond = ndimage.sum(~figure, lab, range(1, n + 1)) > size * 0.7
    out = np.concatenate(([False], (seeded > 0) | beyond))[lab]
    out = (_dilate(out, c) & ~ink & ~inner) | outer
    # 線の大きい途切れから中へ漏れた所を戻す: 主役の範囲の中で、いちばん近い外の紙との間に線のある所は、輪郭の内側
    ys, xs = np.nonzero(out & figure)
    if len(ys):
        near = ndimage.distance_transform_edt(~outer, return_distances=False, return_indices=True)[:, ys, xs]
        crossed = np.zeros(len(ys), bool)
        for t in np.linspace(0.0, 1.0, 2 * band + 1):
            crossed |= ink[np.rint(ys + (near[0] - ys) * t).astype(int), np.rint(xs + (near[1] - xs) * t).astype(int)]
        out[ys[crossed], xs[crossed]] = False
    shape = ~out
    # 主役に付いた背景の線（手すり、壁の線）は、主役の形ではない。線の太さより細い出っ張りを落とす
    r = max(2, round(4 * scale))
    yy, xx = np.ogrid[-r:r + 1, -r:r + 1]
    shape = ndimage.binary_fill_holes(ndimage.binary_opening(shape, structure=xx * xx + yy * yy <= r * r))   # 内側の穴の縁は、外の輪郭ではない
    edge = shape & ~_erode(shape, 1)
    if not edge.any() or float((edge & _dilate(ink, 2)).sum()) / float(edge.sum()) < FIGURE_LINED:
        return None
    return shape


def figure_strong(image, shape) -> bool:
    """主役の外の輪郭（shape は subject_shape の形）に、線の強弱が付いているか。太らせる余地のある所の太さの真ん中の値が、
    LINE_THICK_LEAST に届いていれば付いている。割合の物差し（LINE_WEIGHT_LEAST）は 2 画素の細い線で決めた値で、3 画素のそろった線も
    通すので、主役の輪郭は太さで見る。余地のある所が無い絵は、輪郭の線の全部の太さで見る"""
    import numpy as np
    from atelier.ai import outline_strokes
    lum = luminance(image)
    paper = float(np.percentile(lum, 90))
    dark = np.clip((paper - lum.astype(np.float32)) / max(paper, 1.0), 0.0, 1.0)
    size = subject_scale(shape)
    wide = outline_strokes.outline_width(lum <= paper - LINE_CONTRAST_LEAST, dark, shape, size)
    if wide is None:
        dark = _line_dark(image, lum, silhouette(image))
        return _outline_thick(lum, shape & ~_erode(shape, 1) & _dilate(dark, 2), share=50)
    return wide >= LINE_THICK_LEAST * max(1.0, min(lum.shape) / 832.0) * size


def outline_strong(image, figure=None) -> bool:
    """清書の外の輪郭に、線の強弱がもう付いているか（lines の strong と同じ答え）。読めない絵は True（触らない）。
    figure（主役の範囲）が線と合えば、主役の外の輪郭だけで見る"""
    shape = subject_shape(image, figure)
    if shape is not None:
        return figure_strong(image, shape)
    weight = outline_weight(image)
    if weight is None or weight >= LINE_WEIGHT_LEAST:
        return True
    o = _outline(image)
    return o is not None and _outline_thick(o["lum"], o["edge"] & o["near"])


def outline_weight(image):
    """外の輪郭の強さ（lines の weight と同じ値）。読めなければ None。清書で線の強弱が足りているかを決めるのに使う
    （lines を呼ぶと、線の途切れの確かめと同じ物差しを清書の中でもう 1 度数えることになるので、要る値だけを測る）"""
    m = silhouette(image)
    if m.sum() < 50:
        return None
    lum = luminance(image)
    filled = _filled_silhouette(image)
    dark = _line_dark(image, lum, m)
    band = _dilate(filled, 1) & ~_erode(filled, 2)
    return round(float((band & dark).sum()) / max(int(band.sum()), 1), 3)


def lines(image, figure=None) -> dict:
    """線画を見る: 外の輪郭のうち線（暗い画素）の無い所の割合と、線と周りの明るさの差。
    figure（主役の範囲）が線と合えば、線の強弱（weight と strong）は主役の外の輪郭だけで見る。渡さないと、背景の線のある絵では
    背景の線の縁まで外の輪郭に数え、主役の輪郭の強弱を測れなかった（B-761）。途切れは今までどおり絵全体で見る
    weight は外の輪郭の帯のうち暗い画素の割合（線の強弱。太く濃い外の輪郭ほど高い）。
    max_gap は線の無い所が続く一番長い区間の割合（線のズレ。一か所で長く途切れていたら線がずれている）"""
    o = _outline(image)
    if o is None:
        return {"readable": False}
    lum, m, filled, edge, dark, near = o["lum"], o["m"], o["filled"], o["edge"], o["dark"], o["near"]
    gap = 1.0 - float((edge & near).sum()) / max(int(edge.sum()), 1)
    contrast = float(lum[m & ~dark].mean() - lum[dark & m].mean()) if (dark & m).any() and (m & ~dark).any() else 0.0
    shape = subject_shape(image, figure)
    body = filled if shape is None else shape
    band = _dilate(body, 1) & ~_erode(body, 2)
    weight = float((band & dark).sum()) / max(int(band.sum()), 1)
    strong = (weight >= LINE_WEIGHT_LEAST or _outline_thick(lum, edge & near)) if shape is None else figure_strong(image, shape)
    return {"readable": True, "gap": round(gap, 3), "contrast": round(contrast, 1),
            "weight": round(weight, 3), "max_gap": round(_max_gap_run(edge, near), 3),
            "strong": strong}


def _outline_thick(lum, at, share=75) -> bool:
    """外の縁に触れる線（at の所）が太く引けているか。weight は、外の縁の帯の全部で割った割合なので、背景の線がある絵では
    線と線の間を埋めた四角い枠の縁（線の無い所）まで分母に入り、描けている清書を「線の強弱が無い」と 3 回差し戻して、
    背景の線だけを太らせた（B-503）。線の太さは、線のある所だけで測れる"""
    import numpy as np
    from scipy import ndimage
    if not at.any():
        return False
    line = lum < float(np.percentile(lum, 90)) - LINE_CONTRAST_LEAST
    if not line.any() or line.mean() > 0.5:
        return False
    half = ndimage.maximum_filter(ndimage.distance_transform_edt(line), 7)
    wide = float(np.percentile(2.0 * half[at] - 1.0, share))   # share は太さを読む点（75 なら太い方の 4 分の 1、50 なら半分が届いているか）
    return wide >= LINE_THICK_LEAST * max(1.0, min(lum.shape) / 832.0)


def _outline(image):
    """lines と join_lines が同じ物差しで使う、外の輪郭の帯（edge）と線（dark、その近く near）。形が小さすぎれば None"""
    import numpy as np
    lum = luminance(image)
    m = silhouette(image)
    if m.sum() < 50:
        return None
    filled = _filled_silhouette(image)   # 外の輪郭だけを見る（内側の細い線は外の輪郭ではない）
    ref = filled
    if _erode(m, 1).sum() < m.sum() * 0.65:
        # 線の絵で、穴埋めで増えた面積が形の枠の割合に届かないときは、輪郭の長い途切れで
        # 穴埋めが漏れた疑いがある（漏れると基準が残った線だけに崩れ、一番長い途切れほど
        # 測れなくなる）。線の端点どうしをつないで基準を取り戻せたときだけ、そちらで測る。
        # 線の強弱（weight）は今までどおり埋めた形で測る
        ys, xs = np.nonzero(m)
        bbox_area = (int(xs.max()) - int(xs.min()) + 1) * (int(ys.max()) - int(ys.min()) + 1)
        if filled.sum() - int(m.sum()) < bbox_area * LINE_GAP_FILL_SHARE:
            bridged = _outline_bridges(m)
            if bridged is not None and bridged.sum() > filled.sum():
                ref = bridged
    edge = ref & ~_erode(ref, 1)
    dark = _line_dark(image, lum, m)   # 線は一番暗い所（線画では半分の濃さまで）
    near = _dilate(dark, 2)
    return {"lum": lum, "m": m, "filled": filled, "edge": edge, "dark": dark, "near": near}


def join_lines(image, allowed=None):
    """線の途切れの直し: 外の輪郭のうち線の無い所（lines が途切れと数える画素）にだけ、線の色で線を引いて輪郭を閉じる。
    消してから描き直さない（今ある線と紙はそのまま）。引くのは lines と同じ物差しの外の輪郭の上だけなので、
    直したあとに lines で測り直すと、引いた所は途切れに数えられない。
    線の絵（白い紙に線だけの絵）にだけ掛ける。色を塗った絵の外の輪郭に線を足すと、線を強調しない画風の絵を変える。
    allowed（bool の配列）を渡すと、その中にだけ引く。Pro の清書は線画の線の所、線画は元絵の線の所だけに引く。
    渡さないと、線の絵の外形の推し量りの縁に、元絵にも線画にも無い線を引いた（ラフ画の線の上を横切ることもあった）。
    返すのは (絵, 変えた画素の数)"""
    import numpy as np
    from PIL import Image
    o = _outline(image)
    if o is None or not line_like(image):
        return image, 0
    miss = o["edge"] & ~o["near"]
    if allowed is not None:
        miss &= allowed
    if not miss.any():
        return image, 0
    a = np.array(image.convert("RGB"), dtype=np.uint8)
    ink = np.median(a[o["dark"] & o["m"]], axis=0).astype(np.uint8)   # 今ある線の色で引く（黒で決め打ちしない）
    changed = miss & (a != ink).any(axis=-1)
    if not changed.any():
        return image, 0
    a[changed] = ink
    out = Image.fromarray(a, "RGB")
    if image.mode == "RGBA":
        alpha = np.array(image.getchannel("A"))
        alpha[changed] = 255
        out.putalpha(Image.fromarray(alpha, "L"))
    elif image.mode != "RGB":
        out = out.convert(image.mode)
    return out, int(changed.sum())


def outline_radius(image) -> int:
    """外の輪郭を太らせる幅（画素）。絵の短い辺に比例する（64 画素なら 1 画素、1216 画素なら 5 画素）"""
    return max(1, round(min(image.size) * OUTLINE_GROW))


def _swell_outline(image, shape, r, a, lum, paper):
    """主役の外の輪郭（shape）の線を、線 1 本ごとに太らせる（outline_strokes）。返すのは weight_lines と同じ (絵, 変えた画素の数)"""
    import numpy as np
    from PIL import Image
    from atelier.ai import outline_strokes
    v = np.clip((paper - lum.astype(np.float32)) / max(paper, 1.0), 0.0, 1.0)   # 線の濃さ
    cover = outline_strokes.swell(lum <= paper - LINE_CONTRAST_LEAST, v, shape, r, subject_scale(shape))
    if not cover.any():
        return image, 0
    new = np.maximum(v, cover)
    factor = (1.0 - new) / np.maximum(1.0 - v, 0.02) * (1.0 - (1.0 - OUTER_DARK) * cover)
    changed = factor < 0.98
    if not changed.any():
        return image, 0
    out = np.clip(a * np.minimum(factor, 1.0)[..., None], 0, 255).astype("uint8")
    return Image.fromarray(out), int(changed.sum())


def weight_lines(image, r=None, figure=None):
    """線の強弱: 外の輪郭に掛かっている線だけを暗くし、外の輪郭の線を太らせる（手前・外側を太く濃く、内側の細い線はそのまま）。
    太らせるのは線の周り（内側と外側の紙）。線画は細い線だけなので、内側だけでは太らせる所が無い。
    太らせた所は、線の濃さを丸い形で広げた濃さにする（1 色で塗らない。縁の中間の明るさを残す）。遠くの紙は変えない。r は太らせる幅（画素）。無ければ絵の大きさから決める。
    返すのは (絵, 変えた画素の数)。
    対応する検品（lines の weight）が通っている線には掛けない。太らせるのは「線の強弱が無い」と
    検品で出たときだけの直しで、清書（clean_lines）が検品を見ずに毎回掛けると、正常な線画まで
    狙いの太さ（2r+3）に膨らまされて壊れる（利用者の指摘、2026-11-27）。
    figure（主役の範囲）が線と合えば、主役の外の輪郭だけを太らせ、背景の線は触らない。前は背景の線の縁を外の輪郭とみなし、
    本物の清書で太った画素の 79% が背景の線で、主役の上半身の輪郭は 1 画素も太らなかった（B-761）"""
    import numpy as np
    from PIL import Image
    # 対応する検品（lines の weight）と同じ物差しを、ここで直接測る。lines() を呼ぶと
    # 検品の数え直しになり、流れの中で測る回数が変わってしまうので呼ばない
    _lum = luminance(image)
    _m = silhouette(image)
    shape = subject_shape(image, figure)
    if shape is not None:
        if figure_strong(image, shape):
            return image, 0
    elif _m.sum() >= 50:
        _filled = _filled_silhouette(image)
        _band = _dilate(_filled, 1) & ~_erode(_filled, 2)
        _dark = _line_dark(image, _lum, _m)
        if _band.sum() and float((_band & _dark).sum()) / max(int(_band.sum()), 1) >= LINE_WEIGHT_LEAST:
            return image, 0   # 外の輪郭に強弱がもうある。正常な線は触らない
    a = _np(image).astype(np.float32)
    lum = luminance(image)
    m = silhouette(image)
    if m.sum() < 50:
        return image, 0
    filled = _filled_silhouette(image) if shape is None else shape   # 外の輪郭だけを太らせる（内側の細い線は太らせない）
    outer = _dilate(filled, 1) & ~_erode(filled, 2)
    dark = lum <= np.percentile(lum[m], 30)   # 線は一番暗い所。真っ黒な線だけのとき 30 パーセント点が 0 になるので、< ではなく <= で見る
    hit = outer & dark & m
    # 鉛筆のラフのように、線が薄く紙の目やハッチングと混ざった絵では、30 パーセント点より
    # 暗い画素が点の散らばりになる。散らばった点をそのまま暗くして周りを太らせると、
    # 線が破線（点線）に崩れ、次の工程の描き重ねがその破線をなぞって固まる（検証
    # 46030668432 の線画・下塗り・仕上げ）。線として暗くするのは、紙よりはっきり暗く、
    # 線らしい長さにつながった塊だけにする
    paper = float(np.percentile(lum, 90))
    hit &= lum <= paper - LINE_CONTRAST_LEAST
    if hit.any():
        from scipy import ndimage
        lab, n = ndimage.label(hit, structure=np.ones((3, 3), bool))
        if n:
            sizes = ndimage.sum(hit, lab, range(1, n + 1))
            keep = np.zeros(n + 1, bool)
            keep[1:] = sizes >= LINE_PIECE_LEAST
            hit = keep[lab]
    if hit.any() and line_like(image):
        # 線画（白い紙に線だけの絵）では、選んだ線を、同じ線のつながった残りまで広げる。「線の中で暗い方から 3 割」だけだと、濃さにむらのある線では
        # 濃い所だけが飛び飛びに選ばれて太り、輪郭が太い破線になった（検証 46127844791 の線画。1 本の線の途中だけが
        # 太くなった）。外の輪郭の帯の中で、紙よりはっきり暗く、選んだ所につながっている画素を同じ線として扱う
        # （色や灰色の面のある絵では広げない。面の縁まで線として暗くしてしまう）
        from scipy import ndimage
        same = outer & m & (lum <= paper - LINE_CONTRAST_LEAST)
        lab, n = ndimage.label(same, structure=np.ones((3, 3), bool))
        if n:
            hit = np.isin(lab, np.unique(lab[hit & (lab > 0)])) & (lab > 0)
    r = outline_radius(image) if r is None else max(1, int(r))
    if shape is not None:
        return _swell_outline(image, shape, r, a, lum, paper)
    if not hit.any():
        return image, 0
    from scipy import ndimage
    # 太らせ方（2026-12-01 に作り直した）。前は、選んだ線の画素を一律に暗くし、四角く膨らませた周りを線の色の中央値で
    # 塗っていた。縁に中間の明るさが無いので階段のギザギザになり、薄い線では芯より周りが目立つ輪のような跡になり、
    # 外の輪郭の帯を出た所で線が急に細くなった（検証 46568213320 の線画の両手）。今は線の濃さ（紙を 0、黒を 1）を
    # 丸い形で広げ、濃さを掛けて重ねる。縁の中間の明るさは線が持っていた物がそのまま広がり、太らせた所は芯と同じ濃さになる。
    # 帯の端では、広げる濃さを少しずつ弱める（線の途中から急に太くしない）
    v = np.clip((paper - lum.astype(np.float32)) / max(paper, 1.0), 0.0, 1.0)   # 線の濃さ
    ink = v > (LINE_CONTRAST_LEAST / max(paper, 1.0)) * 0.5
    sigma = 1.5 * r + 1.0
    near_hit = ndimage.gaussian_filter(hit.astype(np.float32), sigma)
    near_ink = ndimage.gaussian_filter((ink | hit).astype(np.float32), sigma)
    soft = np.clip(near_hit / np.maximum(near_ink, 1e-6), 0.0, 1.0)   # 近くの線のうち、外の輪郭の線の割合（帯の端で 0 へ下がる）
    soft = np.clip(soft * 2.0, 0.0, 1.0) * hit                         # 選んだ線の芯だけを広げる元にする（縁のぼけまで広げると、線がにじむ）
    # 既に十分太い線は、これ以上太らせない。太らせる直しを繰り返すたびに太り続けて、
    # 正常な線画が 10 倍ぐらいの太さになった（利用者の指摘）。今の線の太さは、暗い線の
    # 中での「線でない所までの距離」から見積もる（細長い線では、平均距離の 4 倍が太さの目安）。
    # 太さの見積もりは、暗い画素ぜんぶで見る（輪郭の帯の画素だけで見ると浅く見積もり、極太になった）。
    # 狙いの太さ（細い線 2 画素 + 両側に r ずつ）に達していたら、膨らませるのは止める
    dist = ndimage.distance_transform_edt(dark & m)
    width_now = 4.0 * float(dist[dark & m].mean())
    src = v * soft
    spread = src
    if width_now < 2 * r + 3:
        yy, xx = np.mgrid[-r:r + 1, -r:r + 1]
        disk = (xx * xx + yy * yy) <= (r + 0.5) ** 2   # 丸い形で広げる（四角く広げると、斜めの線の縁が階段になる）
        spread = ndimage.grey_dilation(src, footprint=disk)
    new = np.maximum(v, spread)
    # 外の輪郭の線を濃くする分。芯も広げた所も同じ割合で濃くする（芯だけ濃くすると、周りとの段が輪の跡になる）
    deepen = 1.0 - (1.0 - OUTER_DARK) * np.clip(spread, 0.0, 1.0)
    factor = (1.0 - new) / np.maximum(1.0 - v, 0.02) * deepen
    changed = factor < 0.98
    if not changed.any():
        return image, 0
    out = np.clip(a * np.minimum(factor, 1.0)[..., None], 0, 255).astype("uint8")
    return Image.fromarray(out), int(changed.sum())


def _joins_or_cuts(before, after, region, least, corners=True) -> bool:
    """region の中で、別々だった塊がつながったか、1 つの塊が切れた・消えたか。least より小さい塊は数えない。corners は斜めの隣もつながりとみるか"""
    import numpy as np
    from scipy import ndimage
    near = np.ones((3, 3), bool) if corners else None
    a, _n = ndimage.label(before & region, structure=near)
    b, _n = ndimage.label(after & region, structure=near)
    big_a, big_b = np.bincount(a.ravel()) >= least, np.bincount(b.ravel()) >= least
    both = (a > 0) & (b > 0)
    pairs = set(zip(a[both].tolist(), b[both].tolist()))
    old, new = [p for p in pairs if big_a[p[0]]], [p for p in pairs if big_b[p[1]]]
    joined = len(old) > len({y for _x, y in old})
    cut = len(new) > len({x for x, _y in new})
    return joined or cut or len({x for x, _y in old}) < int(big_a[1:].sum())


def only_thicker(before, after, face=None) -> bool:
    """線の絵 before から after への変化が、今ある線の太さと濃さだけか。物の形・数を変えていれば False。
    直しのあとでタガーが新しい物を読んだとき、直しが物を増やしたのか、同じ絵の読みが揺れただけかを、画素で分けるのに使う。
    False にするのは、線の太さの範囲より離れた所に線が出来た、線が消えた、線に囲まれた白い所（目の中など）が 4 分の 3 より多く埋まった（私の推測）、
    線と線の間（指の間など）が真ん中まで埋まって線になった、のどれか。線の絵でない・大きさが違う絵は分けられないので False。
    face（顔の範囲）を渡すと、その中では線の端どうしが 1 か所でもつながる・切れるだけで False。口・鼻・目の線は、数画素の
    すき間がつながるだけで表情が変わる。顔の外では、太らせた線の端が隣の線に触れるので見ない（本物の清書で 1 か所）"""
    import numpy as np
    from scipy import ndimage
    if before is None or after is None or before.size != after.size or not line_like(before) or not line_like(after):
        return False
    lum0, lum1 = luminance(before), luminance(after)
    limit = float(np.percentile(lum0, 90)) - LINE_CONTRAST_LEAST
    ink0, ink1 = lum0 < limit, lum1 < limit
    if not ink0.any() or int((ink0 & ~ink1).sum()) >= LINE_PIECE_LEAST:
        return False
    if face is not None and face.shape == ink0.shape and (
            _joins_or_cuts(ink0, ink1, face, FACE_MARK_LEAST)
            or _joins_or_cuts(~ink0, ~ink1, face, LINE_PIECE_LEAST, corners=False)):   # 輪になった線（目）は、1 か所切れても線はつながったままなので、白い所でも見る
        return False
    far = ndimage.distance_transform_edt(~ink0)   # 今ある線からの遠さ
    if ((lum0 - lum1 > 8) & (far > outline_radius(before) + 1)).any():   # 8 は明るさの丸めの揺れ（私の推測）
        return False
    white = ~ink0
    lab, n = ndimage.label(white)
    if n:
        ids = range(1, n + 1)
        area, kept = ndimage.sum(white, lab, ids), ndimage.sum(white & ~ink1, lab, ids)
        if ((area >= LINE_PIECE_LEAST) & (kept < area * 0.25)).any():
            return False
    # 線と線の真ん中（両側の線から一番遠い画素）が続けて線になったら、間が埋まった。幅 1 画素の隙間は縁のぎざぎざと分けられないので見ない
    middle = ndimage.binary_opening(white, np.ones((2, 2), bool)) & (far >= ndimage.maximum_filter(far, 3))
    lab, n = ndimage.label(middle & ink1, structure=np.ones((3, 3), bool))
    return not n or float(np.max(ndimage.sum(lab > 0, lab, range(1, n + 1)))) < LINE_PIECE_LEAST


def lines_from(image, darkness: float = 1.0, coarse: float = 1.0, solid: bool = False):
    """色の絵から、線だけを白い紙の上に抜いた絵を返す（周りより暗い細い所が線になる）。

    Pro モードの線の工程は、前は「鉛筆のラフ」の言葉で別の絵を白紙から描かせ、その線に
    色を描き重ねていた。白い紙の線画からの描き重ねは、紙の白をほとんど動かせず、
    最後まで灰色の紙に破線の絵になった（検証 46089737769。彩度 6.4、紙の明るさ 170）。
    線は土台の色の絵から抜く。線と色が同じ絵から出るので、線の位置と色の位置がずれない。
    ぼかしの幅の違う 2 枚の差（周りより暗い分）を線の濃さにする。暗い面（黒い髪や服）は
    面の中では差が出ないので、塗りつぶされずに縁だけが線になる。細い線は別に拾って合わせる。
    darkness は線の濃さ（1 でペンの黒、小さくすると鉛筆の薄さ）。coarse はぼかしの幅の
    倍率（大きくすると細部を拾わない粗い線）"""
    import numpy as np
    from PIL import Image
    from scipy import ndimage
    a = np.asarray(image.convert("RGB"), np.float32)
    lum = a @ np.array([0.299, 0.587, 0.114], np.float32)
    s = max(0.8, min(image.size) / 900.0) * coarse
    darker = ndimage.gaussian_filter(lum, s * 2.56) - ndimage.gaussian_filter(lum, s * 0.6)   # 狭い方のぼかしを細くして、線の隣の画素まで線にしない（線を太らせない）
    ink = np.clip((darker - LINE_FROM_LOW) / (LINE_FROM_HIGH - LINE_FROM_LOW), 0, 1)
    # 細い線は、周りを明るい側へ埋めた絵との差でも拾う。ぼかしの差だけだと、暗い面（髪・太い線）に
    # 接する所で周りも暗くなって差が出ず、線が接ぎ目で途切れる（閉じた輪郭が開く）
    r = max(1, round(min(image.size) / 300 * coarse))
    smooth = ndimage.gaussian_filter(lum, s * 0.6)
    thin = ndimage.grey_closing(smooth, size=(2 * r + 1, 2 * r + 1)) - smooth
    ink = np.maximum(ink, np.clip((thin - LINE_THIN_LOW) / (LINE_THIN_HIGH - LINE_THIN_LOW), 0, 1))
    # ぼかしの幅より太い暗い線は、ぼかしの差では両側の縁だけが線になり、中が抜けた 2 本の線になった
    # （384 画素の絵で幅 9 画素の線の真ん中が 120、幅 14 画素で 255）。線の幅ほどの暗い所は中まで線にする。
    # 広い暗い面（黒い髪や服）は、開く処理で残るので今までどおり縁だけが線になる
    # Plus の線（solid）だけに掛ける。Pro の工程の線の検品と直しは、前の抜き方のまま（変えると検品の結果が変わった）
    k = max(5, round(min(image.size) / 80 * coarse))
    dark = lum < LINE_SOLID_DARK
    if solid and dark.any():
        yy, xx = np.ogrid[-k:k + 1, -k:k + 1]
        wide = ndimage.binary_opening(dark, structure=(yy * yy + xx * xx) <= k * k)
        filled = dark & ~wide
        ink = np.maximum(ink, filled * np.clip((LINE_SOLID_DARK + 60 - lum) / 100.0, 0, 1))
    ink = ink * min(max(darkness, 0.0), 1.0)
    return Image.fromarray((255 * (1 - ink)).astype("uint8")).convert("RGB")


def rough_from(image):
    """色の絵から、鉛筆のラフ（薄く粗い線）を白い紙の上に抜いた絵を返す。構図を写すだけで、細部は拾わない"""
    return lines_from(image, darkness=ROUGH_DARKNESS, coarse=ROUGH_COARSE)


def ink_levels(image):
    """線画をペンの線にそろえる: 紙を白、一番濃い線を黒にし、色の付いた所は紙に戻す。線の形は変えない。

    線画の工程の描き重ねは、線を鉛筆の薄さのまま残したり、紙を灰色にしたり、頼みの色（赤いマフラーなど）を
    面で塗ったりする（検証 46089737769 の線画）。線のレイヤーは色の上に乗算で乗せるので、薄い線は色に埋もれ、
    灰色の紙と色の面は絵全体を暗く沈める。線のレイヤーに残すのは、色の無い暗い線だけにする。
    紙と線の明るさの差が小さい絵（線の無い絵）は触らない"""
    import numpy as np
    from PIL import Image
    a = _np(image).astype(np.float32)
    lum = a @ np.array([0.299, 0.587, 0.114], np.float32)
    sat = a.max(axis=2) - a.min(axis=2)
    v = lum + (255.0 - lum) * np.clip((sat - INK_SAT_FROM) / INK_SAT_SPAN, 0, 1)   # 色の付いた所は紙に戻す
    paper = float(np.percentile(v, 90))
    ink = float(np.percentile(v, 0.5))
    if paper - ink < LINE_CONTRAST_LEAST:
        return image
    dark = 1.0 - np.clip((v - ink) / (paper - ink), 0, 1)   # 紙が 0、一番濃い線が 1
    # 薄い線も黒まで引き上げる。明るさを伸ばすだけだと、模型が薄く描いた線（指の線、脚の線）は薄いまま残り、
    # 清書が外の輪郭だけを太く濃くするので、指が消えたように見え、次の下塗りで指が減った（検証 46568213320 の線画）。
    # 引き上げる倍率は、画素ごとの濃さではなく、その線の芯の濃さ（近くの一番濃い所）で決める。画素ごとに決めると
    # （0.1.65）、線の縁の中間の明るさまで黒になって線が太り、縁が階段になった（本物のアタリの絵で、中間の明るさを
    # 挟まない縁の割合が 0.25 → 0.55。docs/knowledge/phase-dirt.md）。芯で決めれば、芯は同じだけ黒くなり、縁の中間の明るさは同じ割合のまま残る
    from scipy import ndimage
    peak = ndimage.gaussian_filter(ndimage.maximum_filter(dark, size=5), 1.0)
    peak = np.maximum(peak, dark)
    target = np.clip((peak - INK_FIRM_FROM) / (INK_FIRM_FULL - INK_FIRM_FROM), 0, 1)
    gain = target / np.maximum(peak, 1e-6)
    # 孤立した小さな欠片（髪の筋の切れ端、紙の上の点）は、濃さを引き上げない。黒まで上げると、薄くて目立たなかった
    # 欠片が黒い斑点になる（本物のアタリの絵で、孤立した斑点が 2 個から 19 個に増えた）。消しもしない（消すのはゴミ消しの仕事）
    faint = dark > INK_FIRM_FROM
    if faint.any():
        lab, n = ndimage.label(_dilate(faint, 2), structure=np.ones((3, 3), bool))
        if n:
            small = np.zeros(n + 1, bool)
            for j, sl in enumerate(ndimage.find_objects(lab), 1):
                small[j] = max(sl[0].stop - sl[0].start, sl[1].stop - sl[1].start) <= INK_SPECK_SIDE
            gain = np.where(small[lab], np.minimum(gain, 1.0), gain)
    dark = np.clip(dark * gain, 0, 1)
    out = (1.0 - dark) * 255.0
    return Image.fromarray(out.astype("uint8")).convert("RGB")


def line_like(image) -> bool:
    """線画らしい絵かどうか（紙の白が大半で、中間の灰色が少なく、色が付いていない）。

    色の上に乗せてよい線レイヤーは、本物の線画だけ。色の付いた絵や灰色の
    面が多い絵を乗せると、絵全体がその絵の暗さで沈む（乗算は線画の前提で
    しか正しくない）。判定は、明るさ 40〜200 の中間の割合と、色の濃さの平均。
    """
    import numpy as np
    a = _np(image).astype(np.float32)
    lum = luminance(image).astype(np.float32)
    mid = float(((lum > 40) & (lum < 200)).mean())
    sat = float((a.max(axis=2) - a.min(axis=2)).mean())
    return mid <= 0.10 and sat <= 15.0


def whiten_paper(image):
    """灰色の紙に描いた線画の紙を白に戻した絵を返す（線画でなければそのまま返す）。

    線画の工程の絵は、紙が明るさ 165 前後の灰色になることがある（実機の検証
    46030668432）。灰色の紙のままだと、線画らしいかの判定（line_like）が中間の
    灰色ばかりと読んで線レイヤーを乗せず、下塗りの描き重ねも灰色の絵から始まる
    ので色がほとんど乗らなかった。紙の明るさ（明るい側 90% の位置）を白に合わせて
    全体を同じ倍率で明るくする。線の暗さの順は変わらず、線の形も変えない。
    色の付いた絵や、もともと紙が白い絵は触らない"""
    import numpy as np
    from PIL import Image
    a = _np(image).astype(np.float32)
    if float((a.max(axis=2) - a.min(axis=2)).mean()) > 15.0:
        return image   # 色の付いた絵は線画ではない
    paper = float(np.percentile(luminance(image), 90))
    if paper >= 235 or paper < 100:
        return image   # 紙が既に白い、または暗い面ばかりで紙が読めない
    return Image.fromarray(np.clip(a * (255.0 / paper), 0, 255).astype("uint8"))


def line_loss(line, image) -> float:
    """線のレイヤーの線のうち、絵の中で埋もれた（近くに暗い画素が無い）割合。線が無ければ 0"""
    core = line_pixels(line)
    if not core.any():
        core = luminance(line) < 128   # 線の芯が塊と読まれて外れたとき（太い帯だけの線画）は、暗い画素の全部で見る
    total = int(core.sum())
    if not total:
        return 0.0
    r = max(2, round(min(image.size) / 32))   # この近さに暗い画素があれば、線はそこにある
    present = _dilate(luminance(image) < 80, r)
    return float((core & ~present).sum()) / total


LINE_KEPT_STEP = 25.0   # 線が残っているか: 両側（3 画素先）の両方よりこれだけ暗い画素を線とみる（色の面の境は線に数えない。私の推測）
LINE_KEPT_NEAR = 2      # 線が残っているか: 線画の線の芯からこの画素数の内に線か縁があれば、線はそこにある（私の推測）


def _ridge(lum, step, reach=3):
    """線の尾根: 両側（reach 画素先）の両方より step 以上暗い画素。色の面の境（片側だけ暗い縁）は入らない"""
    import numpy as np
    h, w = lum.shape
    pad = np.pad(lum, reach, mode="edge")
    out = np.zeros(lum.shape, bool)
    for dy, dx in ((0, reach), (reach, 0), (reach, reach), (reach, -reach)):
        s1 = pad[reach - dy:reach - dy + h, reach - dx:reach - dx + w]
        s2 = pad[reach + dy:reach + dy + h, reach + dx:reach + dx + w]
        out |= (s1 - lum >= step) & (s2 - lum >= step)
    return out


def line_kept(line, image) -> float:
    """線画の線（線の芯）のうち、絵の中でも同じ所に線が残っている割合（0〜1）。線が無ければ 1。

    line_loss は暗さ（明るさ 80 未満）で見るので、色の付いた線（茶色の線、肌の縁）で描いた色の絵では、線が同じ所に
    あっても埋もれたと数えた（本物の下塗りで 35〜37%）。ここでは両側より暗いか（線の尾根）で見る。色の面の境（片側だけ暗い縁）は、
    線を塗りつぶしたあとにも残るので線に数えない。
    本物の工程の絵で、線画と下塗りは 0.97〜0.99、線画を 20 画素ずらすと 0.44、下塗りをぼかすと 0.42（docs/knowledge/line-keep.md）"""
    from scipy import ndimage
    if line.size != image.size:
        line = line.convert("RGB").resize(image.size)
    core = line_pixels(line)
    total = int(core.sum())
    if not total:
        return 1.0
    lum = luminance(image).astype("float32")
    there = ndimage.binary_dilation(_ridge(lum, LINE_KEPT_STEP) | (lum < 80), iterations=LINE_KEPT_NEAR)
    return float((core & there).sum()) / total


def line_lost(line, before, after):
    """線画の線（線の芯）のうち、before には線があったのに after では消えた所（真偽の配列）。line_kept と同じ物差しで見る。
    工程の出口の線の見張りが出力を捨てたとき、捨てた理由（どこの線が消えたか）を直しの側へ渡すのに使う"""
    import numpy as np
    from scipy import ndimage
    size = after.size
    if line.size != size:
        line = line.convert("RGB").resize(size)
    if before.size != size:
        before = before.convert("RGB").resize(size)
    core = line_pixels(line)
    if not core.any():
        return np.zeros((size[1], size[0]), bool)

    def there(image):
        lum = luminance(image).astype("float32")
        return ndimage.binary_dilation(_ridge(lum, LINE_KEPT_STEP) | (lum < 80), iterations=LINE_KEPT_NEAR)

    return core & there(before) & ~there(after)


def keep_lines_at(image, source, lost, reach=1):
    """lost の所（とその reach 画素の内）だけ、image を source より明るくしない（暗い方を採る）。ほかの画素は 1 画素も変えない。
    戻す先の source は直す前の絵で、線の見張りが「線が消えた」と捨てた所の線を、次の直しでも残すために使う。
    返り値は (絵, 戻した画素の数)"""
    import numpy as np
    from PIL import Image
    if image is None or source is None or lost is None or not lost.any():
        return image, 0
    if source.size != image.size or lost.shape != (image.size[1], image.size[0]):
        return image, 0
    m = _dilate(lost, reach) if reach else lost
    cur = np.asarray(image.convert("RGB"), np.uint8)
    src = np.asarray(source.convert("RGB"), np.uint8)
    darker = np.minimum(cur, src)
    hit = m & (darker != cur).any(axis=2)
    n = int(hit.sum())
    if not n:
        return image, 0
    out = cur.copy()
    out[hit] = darker[hit]
    return Image.fromarray(out), n


def line_fattening(line, before, after) -> float:
    """描き重ねで線が太った分。線のレイヤーの線のすぐ外側（線から 2 画素より遠く 6 画素まで）で、
    描き重ねる前（before）には暗くなかったのに、描き重ねた後（after）に暗くなった画素の数を、線の画素の数で割る。
    暗い面（黒い髪や服）は前にも後にもあるので数に入らない。線が無ければ 0"""
    if line.size != after.size:
        line = line.convert("RGB").resize(after.size)
    dark_l = luminance(line) < 128
    total = int(dark_l.sum())
    if not total:
        return 0.0
    ring = _dilate(dark_l, 6) & ~_dilate(dark_l, 2)
    was = luminance(before.convert("RGB").resize(after.size)) < 128
    now = luminance(after) < 128
    return float((ring & now & ~was).sum()) / total


def strip_own_lines(color, line):
    """色の絵が自分で描いた線を消し、周りの色で埋めた絵を返す。

    下塗りの描き重ね（img2img）は色だけでなく線も描き直す。その線は清書の線より
    太く・ずれていることが多く、線レイヤーを乗算で乗せる合成（over_lines）は色の
    暗さを消せないので、結果の線は色の線と清書の線が合わさった太さになって壊れる
    （利用者の目撃、2026-11-27: 下塗りの描く工程で線が太くなる）。
    消すのは、線レイヤーに無い暗い細い線だけ。線レイヤーにもある暗さ（清書の線の
    位置）と、太い暗い塊（髪の束のような色の面）は、色の一部として残す"""
    import numpy as np
    from PIL import Image
    if color.size != line.size:
        line = line.convert("RGB").resize(color.size)
    dark_c = luminance(color) < 128
    if not dark_c.any():
        return color
    dark_l = luminance(line) < 128
    near = _dilate(dark_l, 2)   # 清書の線と、その周りの滲み・わずかなずれは残す
    stray = dark_c & ~near
    if not stray.any():
        return color
    try:
        from scipy import ndimage
    except Exception:   # noqa: BLE001  scipy が無ければ、線の切り分けができないのでそのまま返す
        return color
    lab, n = ndimage.label(stray)
    if not n:
        return color
    dist = ndimage.distance_transform_edt(stray)
    maxd = ndimage.maximum(dist, lab, range(1, n + 1))
    filled_l = _filled_silhouette(line)
    near2 = _dilate(near, 2)
    thin = []
    # 塊の枠の中だけで比べる（塊ごとに絵全体の配列を作ると、線の欠片の多い絵で塊の数 x 画素の数になる）
    for k, sl in enumerate(ndimage.find_objects(lab)):
        if sl is None or maxd[k] > 3:
            continue   # 一番太い所でも線らしい細さの塊だけ
        comp = lab[sl] == k + 1
        # 消すのは、描き直された線らしい物だけ: 清書の線に接しているか、主役の輪郭の
        # 内側にある物。背景に離れてある暗い点はゴミで、清書よりあとでは消さない
        # （ゴミ取りは清書だけ、という利用者の規則）。数えるだけにする
        if (comp & near2[sl]).any() or (comp & filled_l[sl]).sum() > comp.sum() / 2:
            thin.append(k + 1)
    if not thin:
        return color
    # 埋めるのは、はみ出した線に、清書の線の周りにある色自身の暗部も加えた範囲。
    # 周りの暗部を種に残すと、その暗い色が横に写って線が残る。清書の線の位置の
    # 色は、線レイヤーを乗せれば黒くなるので要らない
    keep = np.isin(lab, thin) | (dark_c & near)
    return erase_fill(color, Image.fromarray((keep * 255).astype("uint8")))


def restore_lost_lines(color, line):
    """色の絵が埋めた線画の線だけを、塗りの上に戻した絵を返す（乗算）。

    線が残っている所（近くに暗い画素がある所）は色の絵のまま触らない。全部の線を乗せ直すと、
    色の絵の線と合わさって太り、顔と輪郭を潰した。戻すのは埋もれた線の画素と、そのすぐ外の 1 画素"""
    import numpy as np
    from PIL import Image
    ln = line.convert("RGB").resize(color.size)
    core = luminance(ln) < 128
    core = np.asarray(core)
    present = _dilate(np.asarray(luminance(color)) < 100, 1)
    lost = _dilate(core & ~present, 1)
    if not lost.any():
        return color
    c = _np(color.convert("RGB")).astype(np.float32)
    lf = _np(ln).astype(np.float32) / 255.0
    out = np.where(lost[..., None], c * lf, c)
    return Image.fromarray(np.clip(out, 0, 255).astype("uint8"))


def keep_clean(img, out, face=None):
    """描き重ね（ディテール・仕上げ）の結果から、前の工程の綺麗な所（線と顔）を守った絵を返す。

    描き重ね（img2img）は絵全体を描き直すので、線を太らせ・ぼかし、顔を描き替えて、
    絵を汚した（利用者の指摘: 仕上げとディテールで絵を汚して壊している）。線（暗い画素と
    そのすぐ外の 1 画素）と顔の枠（face: x0, y0, x1, y1）の中は元の絵のままにし、
    質感は線と顔の外にだけ足す"""
    import numpy as np
    from PIL import Image
    if out is None or out.size != img.size:
        return out
    a, b = _np(img.convert("RGB")), _np(out.convert("RGB"))
    keep = _dilate(np.asarray(luminance(img)) < 80, 1)
    if face:
        x0, y0, x1, y1 = (int(max(0, c)) for c in face)
        keep[y0:y1, x0:x1] = True
    return Image.fromarray(np.where(keep[..., None], a, b).astype("uint8"))


def over_lines(color, line):
    """色のレイヤーの上に、線のレイヤーを乗せて合成する（乗算）。

    線の所は線画の暗さがそのまま残り、線の無い所（紙の白）は色がそのまま
    出る。色を線画に描き重ねるだけだと、色の工程が線を薄くしてしまう
    （検証 45696035067 で下塗りが良い線画を壊した）。線を別レイヤーに
    残して上に乗せれば、色を塗り直しても線は壊れない。
    """
    import numpy as np
    from PIL import Image
    c = _np(color).astype(np.float32)
    src = line.convert("RGB").resize(color.size)
    dm = dust_mask(src)
    if dm is not None and dm.getextrema()[1] != 0:
        # 暗さの出どころ（ラフ等）自身のゴミは、乗算で線画に乗り移らせない。
        # ゴミの所は紙の白にしておけば、乗せても暗くならない（ゴミ監査の直し）。
        # 線そのものはゴミ判定に入らないので、濃さ戻し自体はそのまま効く
        la = np.asarray(src).copy()
        la[np.asarray(dm) > 0] = (255, 255, 255)
        src = Image.fromarray(la.astype("uint8"))
    ln = _np(src).astype(np.float32) / 255.0
    return Image.fromarray(np.clip(c * ln, 0, 255).astype("uint8"))


def underlay(line, rough, strength=0.35):
    """線のレイヤーの下に、ラフを薄くして敷いた、見せるための合成。

    ラフは線の紙の色へ寄せて薄くし（暗さが strength の割合だけ残る）、線とは
    画素ごとに暗い方を取る。線の画素はそのまま残り、線の無い所ではラフが
    薄く見える。人がラフを透かして、その上に線を描く見え方に合わせたもの。
    検品や次の工程に使う絵ではない（そちらは線のレイヤーそのものを使う）。
    """
    import numpy as np
    from PIL import Image
    ln = _np(line.convert("RGB")).astype(np.float32)
    rf = _np(rough.convert("RGB").resize(line.size)).astype(np.float32)
    paper = np.array(paper_color(line), dtype=np.float32)
    faded = paper + (rf - paper) * strength
    return Image.fromarray(np.clip(np.minimum(ln, faded), 0, 255).astype("uint8"))


def _components(image):
    """シルエットの連結成分。返すのは (ラベル配列, 成分の大きさの配列, 一番大きい成分の番号)。scipy が無ければ None"""
    import numpy as np
    try:
        from scipy import ndimage
    except Exception:   # noqa: BLE001  scipy が無ければ、塊を分けられない
        return None
    m = silhouette(image)
    # 前景は 8 近傍で数える。線は斜めに 1 画素幅で続くことがあり、4 近傍（scipy の
    # 既定）で数えると 1 本の線が欠片に割れ、欠片が「離れた物」や「ゴミ」に化ける。
    # ラフ画・線画は線だけの絵なので、まともな線でも必ず崩れが立つ物差しになっていた
    lab, n = ndimage.label(m, structure=np.ones((3, 3), int))
    if n == 0:
        return lab, np.array([]), 0
    sizes = ndimage.sum(m, lab, range(1, n + 1))
    return lab, sizes, int(np.argmax(sizes)) + 1


def _dust_labels(image, base=None):
    """ゴミとみなす成分の番号の一覧と、成分の表を返す。主役・実の線から離れた所に孤立した
    小さな塊だけをゴミとする。主役の中にある小さな塊（目・ボタン・模様）や、線の近くの欠片は
    ディテールなのでゴミにしない（必要な線までゴミとして消される事故の再発防止）。
    base（土台・ラフ）を渡すと、出どころの規則が効く: 土台の中で場面の物として
    守られる印（模様・主役の近くの効果印など、_base_scene_mask）と重なる塊は
    ゴミにしない。土台になかった塊と、土台自身のゴミ（隅の孤立点）はゴミのまま
    （ゴミ監査 2026-11-27 の直し）。
    主役が読めなければ None"""
    import numpy as np
    got = _components(image)
    if got is None:
        return None
    lab, sizes, big = got
    if big == 0 or len(sizes) == 0:
        return None
    h, w = lab.shape
    limit = max(3, min(h, w) * DUST_SIZE_MOST)
    margin = max(3, min(h, w) // 50)
    from scipy import ndimage
    anchor = np.isin(lab, [k for k in range(1, len(sizes) + 1) if sizes[k - 1] > DUST_MAX_PIXELS])
    inside = ndimage.binary_fill_holes(anchor) if anchor.any() else np.zeros(lab.shape, bool)
    dist = ndimage.distance_transform_edt(~anchor) if anchor.any() else None
    bmask = None
    if base is not None and base.size == image.size:
        # 土台の中で場面の物として守られる印（_base_scene_mask は少し広げて返すので、
        # なぞりで線がずれても同じ印とみなす）
        bmask = _base_scene_mask(base)
    cand = []
    for k, sl in enumerate(ndimage.find_objects(lab), 1):
        if k == big or sl is None or sizes[k - 1] > DUST_MAX_PIXELS:
            continue
        box = (sl[1].start, sl[0].start, sl[1].stop, sl[0].stop)
        if max(box[3] - box[1], box[2] - box[0]) > limit:
            continue
        comp = lab[sl] == k
        if bmask is not None and (comp & bmask[sl]).any():
            continue   # 土台に最初からあった印は意図した物（星・汗・模様）。ゴミにしない
        if inside[sl][comp].any():
            continue   # 主役の中の小さな塊はディテール（目・ボタン・模様）
        if dist is not None and float(dist[sl][comp].min()) <= margin:
            continue   # 実の線の近くの欠片もディテール（線の一部）
        cand.append(k)
    if len(cand) >= DUST_PATTERN_MIN:
        # 同じくらいの大きさの小さい塊が、画面に広く散らばってたくさんあるのは、
        # ゴミではなく模様（星・雪・雨・背景の質感）。模様と同じ大きさの帯にある塊は
        # ゴミにしない。大きさの違う塊だけが、模様に紛れた本当のゴミとして残る。
        # 一か所に固まった塊（髪の線の欠片など）は広がっていないので模様にしない
        objs = ndimage.find_objects(lab)
        cxs = [(objs[k - 1][1].start + objs[k - 1][1].stop) / 2 for k in cand]
        cys = [(objs[k - 1][0].start + objs[k - 1][0].stop) / 2 for k in cand]
        if (max(cxs) - min(cxs) >= w * DUST_PATTERN_SPAN
                and max(cys) - min(cys) >= h * DUST_PATTERN_SPAN):
            ordered = sorted(sizes[k - 1] for k in cand)
            med = ordered[len(ordered) // 2]
            cand = [k for k in cand if not (med / 2 <= sizes[k - 1] <= med * 2)]
    return lab, cand


def _base_scene_mask(base):
    """土台（ラフ）の中で「場面の物」として守られる小さい塊の画素（無ければ None）。

    出どころの規則の対象は、土台に最初から描かれていた意図した印だけにする:
    - 土台自身のゴミ判定でゴミにならなかった小さい塊（主役の中・線の近く・模様の仲間）
    - 主役の近くにある小さい塊（汗マーク・キラキラなど、主役に付随する効果の印）
    土台の隅に孤立した点は、土台自身のゴミなので守らない。それは清書で消す対象
    （清書の本来の仕事）で、出どころの規則で守ると二度と消えなくなる"""
    import numpy as np
    try:
        from scipy import ndimage
    except Exception:   # noqa: BLE001  scipy が無ければ出どころは見られない
        return None
    got = _dust_labels(base)
    comps = _components(base)
    if got is None or comps is None:
        return None
    lab, cand = got
    _lab, sizes, big = comps
    if big == 0 or len(sizes) == 0:
        return None
    cand = set(cand)
    keep = {k for k in range(1, len(sizes) + 1)
            if k != big and sizes[k - 1] <= DUST_MAX_PIXELS and k not in cand}
    anchor = np.isin(lab, [k for k in range(1, len(sizes) + 1) if sizes[k - 1] > DUST_MAX_PIXELS])
    if anchor.any():
        filled = ndimage.binary_fill_holes(anchor)
        dist = ndimage.distance_transform_edt(~filled)
        halo = max(4, int(min(lab.shape) * 0.08))
        for k, sl in enumerate(ndimage.find_objects(lab), 1):
            if k == big or sl is None or sizes[k - 1] > DUST_MAX_PIXELS:
                continue
            if float(dist[sl][lab[sl] == k].min()) <= halo:
                keep.add(k)   # 主役の近くの小さい塊は、効果の印として守る
    if not keep:
        return None
    return ndimage.binary_dilation(np.isin(lab, list(keep)), iterations=2)


def dust(image, base=None) -> dict:
    """ゴミ: 主役から離れた所に孤立した、小さな暗い塊（点・汚れ）。主役の中や線の近くの
    小さな塊はディテールなので数えない。主役が無ければ読めない。
    base（土台・ラフ）を渡すと、土台に最初からあった塊は数えない（出どころの規則）。
    返すのは {"readable", "boxes", "count"}。boxes は (x0, y0, x1, y1)"""
    got = _dust_labels(image, base)
    if got is None:
        return {"readable": False, "boxes": [], "count": 0}
    lab, keep = got
    from scipy import ndimage
    objs = ndimage.find_objects(lab)
    boxes = []
    for k in keep:
        sl = objs[k - 1]
        boxes.append((sl[1].start, sl[0].start, sl[1].stop, sl[0].stop))
    return {"readable": True, "boxes": boxes, "count": len(boxes)}


def dust_mask(image, base=None):
    """ゴミの塊そのものの囲み（L の絵）。dust と同じ物差しで選んだ塊の画素だけを囲む。
    枠の円で囲むと塊より何倍も広くなり、細い線の欠片が集まった所（顔など）では円が重なって広い面になる。
    その面を紙の色で消すと、絵が平らな塊に覆われる（検証 45696035067 の仕上げ）。
    base（土台・ラフ）を渡すと、土台に最初からあった塊は囲まない（出どころの規則）。
    主役が読めなければ None"""
    import numpy as np
    from PIL import Image
    got = _dust_labels(image, base)
    if got is None:
        return None
    lab, keep = got
    m = np.isin(lab, keep) if keep else np.zeros(lab.shape, bool)
    return Image.fromarray((m * 255).astype("uint8"))


def local_texture(image, mask) -> float:
    """囲みの中の明るさのばらつき（標準偏差）。線や質感がある所は大きく、
    塗りつぶされた所は 0 に近くなる。直しが形を塗りつぶしていないかを見る"""
    import numpy as np
    lum = luminance(image).astype(np.float32)
    m = np.asarray(mask.convert("L")) > 127 if mask is not None else None
    if m is None or m.shape != lum.shape or not m.any():
        return 0.0
    return float(lum[m].std())


def _mark_components(mask, minimum):
    import numpy as np
    from scipy import ndimage

    labels, count = ndimage.label(mask)
    sizes = np.bincount(labels.ravel(), minlength=count + 1)
    keep = (sizes >= minimum) & (sizes <= DUST_MAX_PIXELS)
    keep[0] = False
    return labels, keep


def _speck_components(before, after):
    from scipy import ndimage

    old_dark = luminance(before) < 80
    new_dark = luminance(after) < 80
    return _mark_components(new_dark & ~ndimage.binary_dilation(old_dark, iterations=1), 1)


def _bump_components(before, after):
    import numpy as np
    from scipy import ndimage

    a = np.asarray(before.convert("RGB"), np.int16)
    b = np.asarray(after.convert("RGB"), np.int16)
    diff = np.abs(a - b).max(axis=2) > 36
    lum = luminance(before).astype(np.float32)
    mean = ndimage.uniform_filter(lum, size=5)
    var = ndimage.uniform_filter(lum * lum, size=5) - mean * mean
    return _mark_components(diff & (var < 36.0), 2)


def new_specks(before, after) -> int:
    """元の暗い画素につながらない、新しい小さな暗い塊の数。"""
    try:
        _, keep = _speck_components(before, after)
        return int(keep.sum())
    except ImportError:
        return 0


def revert_new_specks(before, after):
    """描き直しで新しく出た小さい暗い塊だけを、直す前の絵の画素に戻す（発生源の見張り）。
    直し全体は残す。斑点を理由に直しを捨てると、本題の直しまで無くなる
    （ゴミ監査 2026-11-27 の直し: 全体を描き直した直後に、前には無かった新しい
    小さい塊だけを前の絵に戻す）。数え方は new_specks と同じ物差し。
    返すのは (絵, 戻した塊の数)。測れなければ (after, 0)"""
    import numpy as np
    from PIL import Image
    try:
        from scipy import ndimage
    except Exception:   # noqa: BLE001  scipy が無ければ戻せない（そのまま返す）
        return after, 0
    if before is None or after is None or before.size != after.size:
        return after, 0
    lb = luminance(before) < 80
    la = luminance(after) < 80
    new = la & ~ndimage.binary_dilation(lb, iterations=1)
    lab, n = ndimage.label(new)
    if not n:
        return after, 0
    sizes = ndimage.sum(new, lab, range(1, n + 1))
    keep = [k + 1 for k in range(n) if sizes[k] <= DUST_MAX_PIXELS]
    if not keep:
        return after, 0
    m = np.isin(lab, keep)
    a = np.asarray(after.convert("RGB")).copy()
    a[m] = np.asarray(before.convert("RGB"))[m]
    return Image.fromarray(a.astype("uint8")), len(keep)


def new_bumps(before, after) -> int:
    """元は滑らかだった所にできた、小さな強い変化の塊の数。"""
    try:
        _, keep = _bump_components(before, after)
        return int(keep.sum())
    except ImportError:
        return 0


def restore_new_marks(before, after):
    """検出した新しい点や斑点の画素を、候補を作る前の色に戻す。"""
    import numpy as np
    from PIL import Image

    if before is after or before.size != after.size:
        return after
    specks, dark = _speck_components(before, after)
    bumps, contrast = _bump_components(before, after)
    mask = dark[specks] | contrast[bumps]
    if not mask.any():
        return after
    return Image.composite(before.convert("RGB"), after.convert("RGB"), Image.fromarray(np.uint8(mask) * 255))


def grain(image) -> float:
    """色の粒（ブツブツ）の割合。3x3 の中央値と大きく違う画素の割合で測る。
    下塗りで色をのせたはずが粒だらけになっていないかを見る（利用者の指摘）"""
    import numpy as np
    from PIL import ImageFilter
    from atelier.ai.morphology import banded
    im = image.convert("RGB")
    a = np.asarray(im, np.int16)
    med = np.asarray(banded(im, ImageFilter.MedianFilter(3)), np.int16)
    return float((np.abs(a - med).max(axis=2) > 24).mean())


def flatten_base(image):
    """下塗りの色を平らにする。面の中で一番多い色に寄せるので、1〜2 画素の粒は消え、
    面の色と境目は残る。下塗りはベタ塗りが正しい（粒は影や質感の工程で付ける）"""
    from PIL import ImageFilter
    from atelier.ai.morphology import banded
    return banded(image.convert("RGB"), ImageFilter.ModeFilter(5))


def _mode_flat(image, stop=None, before=None):
    """ModeFilter(9) を掛けた絵を、横の帯に分けて作る（結果は絵全体に 1 回掛けるのと同じ）。

    1024x1536 で 1 回 2 秒ほどかかり、その間は止める合図を見られないので、帯ごとに stop を呼ぶ。
    before（前の絵, その平らにした絵）を渡すと、変わった画素の近くの升だけを作り直す"""
    import numpy as np
    from PIL import ImageFilter
    im = image.convert("RGB")
    w, h = im.size
    reach, side = 4, 64
    out, changed = im.copy(), None
    if before is not None:
        out = before[1].copy()
        changed = (np.asarray(im) != np.asarray(before[0].convert("RGB"))).any(axis=2)
    for y in range(0, h, side):
        if stop is not None:
            stop()
        for x in range(0, w, w if changed is None else side):
            box = (x, y, w if changed is None else min(w, x + side), min(h, y + side))
            wide = (max(0, box[0] - reach), max(0, box[1] - reach), min(w, box[2] + reach), min(h, box[3] + reach))
            if changed is not None and not changed[wide[1]:wide[3], wide[0]:wide[2]].any():
                continue
            part = im.crop(wide).filter(ImageFilter.ModeFilter(9))
            out.paste(part.crop((box[0] - wide[0], box[1] - wide[1], box[2] - wide[0], box[3] - wide[1])), box[:2])
    return out


def blotch_mask(image, protect_boxes=(), stop=None, flat=None):
    """下塗りの面にできた斑点（でき物のような塊）の囲み（L の絵）と数を返す。無ければ (None, 0)。

    粒の物差し（grain）は 3x3 の中央値との差なので、縁のくっきりした塊は中の画素の
    中央値が塊自身の色になって測れない。ここでは平らにした絵と比べて、滑らかだった
    所にできた強い変化の塊を、その塊の形（穴を埋めた形）で見る。
    目の光のような紙に近い白と、線のインクのような暗い塊は、斑点ではなく絵の一部
    として数えない。細い線（口など中身の無い形）と、目の囲みに触れる塊も数えない。
    flat に平らにした絵（_mode_flat）を渡すと作り直さない。stop は止める合図を見る関数"""
    import numpy as np
    from PIL import Image
    try:
        from scipy import ndimage
    except Exception:   # noqa: BLE001  scipy が無ければ測れない（斑点は無いことにする）
        return None, 0
    # 参照は、面の色だけを残した絵（ModeFilter(9)）。斑点より小さい窓で平らにすると
    # 斑点の芯が残って差が出ず、滑らかさで絞ると斑点の縁そのものが「滑らかでない」に
    # なるので、切り分けは形（面積・中身・色）だけで行う
    if flat is None:
        flat = _mode_flat(image, stop)
    a = np.asarray(flat, np.int16)
    b = np.asarray(image.convert("RGB"), np.int16)
    cand = np.abs(a - b).max(axis=2) > 36
    lab, n = ndimage.label(cand)
    if not n:
        return None, 0
    lum = luminance(image)
    keep = np.zeros(cand.shape, bool)
    count = 0
    h, w = cand.shape
    protected = np.zeros(cand.shape, bool) if protect_boxes else None
    for x0, y0, x1, y1 in protect_boxes:
        protected[max(0, y0):max(0, min(h, y1)), max(0, x0):max(0, min(w, x1))] = True
    # 塊ごとに絵全体の配列を作り直すと、塊の数 x 画素の数の計算になり、832x1216 の粒の多い絵で 37 秒かかった。
    # 塊の枠を 1 画素広げた所だけで測る。広げた縁は塊の外（0）なので、穴埋めと距離は絵全体で測るのと同じになる
    # （絵の端に触れる側は広げない。絵の外を 0 とみなすと距離が変わるため）
    for k, sl in enumerate(ndimage.find_objects(lab), start=1):
        if stop is not None and k % 256 == 0:
            stop()
        if sl is None:
            continue
        ys, xs = sl
        if (ys.stop - ys.start) * (xs.stop - xs.start) < 9:
            continue   # 枠が 9 画素未満なら、穴を埋めても面積は 9 に届かない
        y0, y1 = max(ys.start - 1, 0), min(ys.stop + 1, h)
        x0, x1 = max(xs.start - 1, 0), min(xs.stop + 1, w)
        comp = lab[y0:y1, x0:x1] == k
        filled = ndimage.binary_fill_holes(comp)
        if protected is not None and (filled & protected[y0:y1, x0:x1]).any():
            continue
        area = int(filled.sum())
        if area < 9 or area > 1024:
            continue
        if ndimage.distance_transform_edt(filled).max() < 3:
            continue   # 中身の無い細い形（線の一部）
        px = b[y0:y1, x0:x1][filled]
        if px.min(axis=1).mean() > 240:
            continue   # 紙に近い白（目の光など）は斑点ではない
        if lum[y0:y1, x0:x1][filled].mean() < 50:
            continue   # インクの暗さ（線の一部）は斑点ではない
        keep[y0:y1, x0:x1] |= filled
        count += 1
    if not count:
        return None, 0
    return Image.fromarray((keep * 255).astype("uint8")), count


def new_blotch_mask(image, ref, protect_boxes=(), known=None):
    """土台（ref）と比べて、新しくできた斑点だけの囲み（L の絵）と数を返す。

    土台が初めから持っている斑点は、下塗りの検品でも崩れに数えない（土台の分は差し引いて
    数える）ので、直しで消すのも新しい分だけにする。土台と重なる斑点を消すと、土台の
    質感まで消して絵を変える。重なりは斑点の半分以上が土台の斑点（数画素のずれは膨らませて
    見る）と重なるかで決める。土台の同じ所と色が同じ塊（鎧の光、ベルト）も、土台に描かれている物なので外す（B-495）。
    known は、もう測ってある土台の斑点の囲み（(囲み,) の組）。ref が無い・大きさが違うときは、絵の斑点を全部返す"""
    mask, n = blotch_mask(image, protect_boxes)
    if mask is None or ref is None or ref.size != image.size:
        return mask, n
    return _without_known(mask, n, known[0] if known else blotch_mask(ref, protect_boxes)[0],
                          None if _colorless_base(image, ref) else (image, ref))


BLOTCH_LIKE = 30          # 塊の中の色の差（チャンネルの最大の平均）が土台とこれ以内なら、土台に描かれている物とみる。
#                           斑点は面の色から 36 より離れた塊なので、それより小さくする（私の推測。騎士の絵の鎧の光とベルトは 14〜25）

BLOTCH_OFF = 36           # 土台と違う色とみる差。blotch_mask が面の色との違いを見る境と同じ


def _without_known(mask, n, rmask, pair=None):
    """斑点の囲み（mask、n 個）から、土台の斑点の囲み（rmask）と半分以上重なる物と、土台の同じ所と色が同じ物を外す
    （new_blotch_mask の後半）。pair は（絵、土台）。土台が色を持たないときは None"""
    if mask is None or (rmask is None and pair is None):
        return mask, n
    import numpy as np
    from PIL import Image
    try:
        from scipy import ndimage
    except Exception:   # noqa: BLE001  scipy が無ければ分けられない（全部を返す）
        return mask, n
    m = np.asarray(mask) > 0
    gap = None
    if pair is not None:
        a, b = (np.asarray(im.convert("RGB"), np.int16) for im in pair)
        gap = np.abs(a - b).max(axis=2)
    known = np.zeros(m.shape, bool) if rmask is None else ndimage.binary_dilation(np.asarray(rmask) > 0, iterations=3)   # 描き重ねで数画素ずれた同じ斑点を、同じ物とみる
    lab, _total = ndimage.label(m)
    keep = np.zeros(m.shape, bool)
    count = 0
    for k, sl in enumerate(ndimage.find_objects(lab), start=1):
        if sl is None:
            continue
        comp = lab[sl] == k
        if (comp & known[sl]).sum() * 2 >= comp.sum():
            continue   # 半分以上が土台の斑点と重なる。土台からあった物として消さない
        if gap is not None and gap[sl][comp].mean() <= BLOTCH_LIKE:
            # 土台に描かれている物を、そのとおりに塗った所。消すと鎧の光やベルトが灰色の塊になる。
            # その中に土台と違う色の塊があれば、それだけを斑点とする（太さは blotch_mask と同じ物差し）
            off, cores = ndimage.label(ndimage.binary_fill_holes(comp & (gap[sl] > BLOTCH_OFF)))
            depth = ndimage.distance_transform_edt(np.pad(off > 0, 1))[1:-1, 1:-1]
            for c in range(1, cores + 1):
                if depth[off == c].max() >= 3:
                    keep[sl] |= off == c
                    count += 1
            continue
        keep[sl] |= comp
        count += 1
    if not count:
        return None, 0
    return Image.fromarray((keep * 255).astype("uint8")), count


def area_fill(image, mask):
    """囲みの中を、周りの面の色で埋める。erase_fill と違い、種は主役の範囲にある
    線でない色だけにする。輪郭や線の黒を種にすると、一番近いのが線というだけで
    黒が内側に広がってしまう（塗り残しを埋めたら線の黒で汚れた。検証で確認）。
    囲みの外は変えない"""
    import numpy as np
    from PIL import Image
    im = image.convert("RGB")
    m = np.asarray(mask.convert("L").resize(im.size)) > 0
    if not m.any():
        return im
    lum = luminance(im)
    seeds = ~m & silhouette(im) & (lum >= 80)
    # 線のすぐ隣の画素（線の縁のぼけた灰色）も種にしない。線の黒を除いても、縁の灰色が一番近い種になって
    # 灰色が内側に広がった（色の付いた絵から抜いた線は縁がなだらかで、縁の灰色が残る）
    clear = seeds & ~_dilate(lum < 80, 1)
    if clear.any():
        seeds = clear
    if not seeds.any():
        return erase_fill(im, mask)
    try:
        from scipy import ndimage
    except Exception:   # noqa: BLE001
        return erase_fill(im, mask)
    _dist, inds = ndimage.distance_transform_edt(~seeds, return_indices=True)
    arr = np.asarray(im).copy()
    ys, xs = np.nonzero(m)
    arr[ys, xs] = arr[inds[0][ys, xs], inds[1][ys, xs]]
    return Image.fromarray(arr)


BLOTCH_FAR = 60           # 斑点を埋める色は、土台の同じ画素よりこれを超えて暗い色にせず、超えて明るい色はほかに無いときだけにする（明るさ。私の推測）


def _colorless_base(image, ref) -> bool:
    """土台（ref）が線の絵で、絵（image）の色の手本にならないか。絵の色の付いた所の半分以上が、土台では紙の白のとき。

    線の絵らしいか（line_like）だけでは決めない。白い鎧と薄い背景の色の絵も、中間の明るさが少なく色が薄いので
    line_like が True になり、暗い鎧の斑点が明るい色で埋まった（B-424 の騎士）"""
    import numpy as np
    if not line_like(ref) or line_like(image):
        return False
    painted = np.asarray(image.convert("RGB")).min(axis=2) <= 240
    paper = np.asarray(ref.convert("RGB")).min(axis=2) > 240
    return bool(painted.any()) and float(paper[painted].mean()) >= 0.5


def blotch_fill(image, mask, ref=None, single=False, area=None, stop=None):
    """斑点の囲みの中を、斑点のすぐ外にある色のうち、土台（ref）の同じ所に一番近い色で埋める。

    area_fill は明るさ 80 以上の面だけを種にするので、暗い毛・鎧・肌の中の斑点を離れた明るい面の色で埋め、
    前には無かった明るい塊を置いた。暗い面も種にし、線の黒を広げないための選び方は明るさではなく土台の色に任せる。
    土台の色そのものを写さないのは、平らな塗りの中に土台の細かい塊がそのまま斑点として残るため。
    土台より BLOTCH_FAR を超えて暗い色は選ばず（すぐ外が墨のように暗いと、明るい所に黒い斑点を置いた）、
    超えて明るい色は、ほかに無いときだけ選ぶ。選べる色が無い画素は、area_fill の色（area。省けばここで求める）にする。
    single は、画素ごとではなく斑点ごとに 1 色を選ぶ（画素ごとでは斑点の形が残るとき）。
    土台が無い・大きさが違う・土台が線の絵で色を持たない（_colorless_base）ときは area_fill と同じ"""
    import numpy as np
    from PIL import Image, ImageFilter
    if area is None:
        area = area_fill(image, mask)
    if ref is None or ref.size != image.size or _colorless_base(image, ref):
        return area
    try:
        from scipy import ndimage
    except Exception:   # noqa: BLE001  scipy が無ければ塊に分けられない
        return area
    im = image.convert("RGB")
    m = np.asarray(mask.convert("L").resize(im.size)) > 0
    # 土台の細い線と粒は選ぶ色を乱すので、絵の大きさに合わせた窓の中央値で見る（256 で 3、832 で 7、1024 で 7）
    half = max(1, round(min(im.size) / 300))
    base = ref.convert("RGB")
    weigh = np.array([0.299, 0.587, 0.114])
    lum = np.asarray(base, np.float64) @ weigh   # luminance() は整数に丸めるので、境で 1 段ずれる
    src, fill = np.asarray(im, np.int32), np.asarray(area.convert("RGB"))
    out = np.asarray(im).copy()
    lab, _n = ndimage.label(m)
    for k, sl in enumerate(ndimage.find_objects(lab), start=1):
        if stop is not None and k % 16 == 0:
            stop()
        near = tuple(slice(max(0, s.start - half - 1), s.stop + half + 1) for s in sl)
        comp = lab[near] == k
        ring = ndimage.binary_dilation(comp, iterations=half + 1) & ~m[near]
        if not ring.any():
            out[near][comp] = fill[near][comp]
            continue
        # 中央値は斑点の周りだけで取る（絵全体で取ると 1024x1536 で 1 回 0.7〜2 秒かかる）
        y0, x0 = max(0, near[0].start - half), max(0, near[1].start - half)
        part = base.crop((x0, y0, min(im.width, near[1].stop + half), min(im.height, near[0].stop + half)))
        want = np.asarray(part.filter(ImageFilter.MedianFilter(2 * half + 1)), np.int32)
        want = want[near[0].start - y0:, near[1].start - x0:][:comp.shape[0], :comp.shape[1]]
        colors = np.unique(src[near][ring], axis=0)
        aim = want[comp]
        if single:
            aim = np.median(aim, axis=0, keepdims=True).astype(np.int32)
        gap = ((aim[:, None] - colors[None]) ** 2).sum(axis=2)
        off = (colors @ weigh)[None] - lum[near][comp][:, None]
        dark = off < -BLOTCH_FAR
        gap = np.where(dark, 1 << 30, np.where(off > BLOTCH_FAR, gap + (1 << 20), gap))
        out[near][comp] = np.where(dark.all(axis=1)[:, None], fill[near][comp], colors[gap.argmin(axis=1)])
    return Image.fromarray(out)


def mend_blotches(image, ref=None, protect_boxes=(), stop=None):
    """土台には無かった斑点を埋めた絵と、埋めた囲みを返す。新しい斑点が無ければ (image, None)。

    本物の絵の下塗りは、1 回埋めても隣の色との組で小さい斑点が残り、次の直しは変わり方が小さくて効かなかった扱いになる。
    検品と同じ数え方（new_blotch_mask）で新しい斑点が無くなるまで、減る間は埋め直す。画素ごとの色で減らなくなったら
    斑点ごとの 1 色で埋め、それでも減らない所だけは土台の色をそのまま置く（土台と同じ色の塊は斑点ではない）。
    stop は止める合図を見る関数（実寸では数秒かかるので、数える間も埋める間も見る）"""
    from PIL import Image, ImageChops
    flat = _mode_flat(image, stop)
    mask, n = blotch_mask(image, protect_boxes, stop, flat)
    if mask is None:
        return image, None
    same = ref is not None and ref.size == image.size
    known = blotch_mask(ref, protect_boxes, stop)[0] if same else None
    colored = same and not _colorless_base(image, ref)

    def new(found, have, im):
        return _without_known(found, have, known, (im, ref) if colored else None)

    mask, left = new(mask, n, image)
    if mask is None:
        return image, None
    area = area_fill(image, mask)   # 埋め直しの回でも、前の埋め方（元の下塗りから取った面の色）より暗い画素を増やさない
    out, done, single = image, None, False
    while mask is not None:
        tried = blotch_fill(out, mask, ref, single=single, area=area, stop=stop)
        tried_flat = _mode_flat(tried, stop, (out, flat))
        found, now = new(*blotch_mask(tried, protect_boxes, stop, tried_flat), tried)
        if done is None or now < left:
            out, flat, done = tried, tried_flat, mask if done is None else ImageChops.lighter(done, mask)
            mask, left = found, now
        elif not single:
            single = True
        else:
            break
    if colored:
        # 埋めた色が土台から離れたままの所（減らなかった斑点、すぐ外に近い色の無い所）は、土台の色をそのまま置く
        done = done if mask is None else ImageChops.lighter(done, mask)
        far = _without_known(done, 0, None, (out, ref))[0]
        if far is not None:
            out = Image.composite(ref.convert("RGB"), out.convert("RGB"), far)
    return out, done


def coverage_mask(image, ref=None):
    """塗り残しの囲みと割合を返す: 主役の輪郭の内側なのに、紙の色のままの所。
    色の数を数える範囲（紙でない所）には、色の付いていない所は入らないので、
    今まで塗り残しは測れなかった。輪郭で囲まれた内側を埋めた形と比べて測る。
    ref（同じ構図の色の絵。Pro モードでは土台）を渡すと、ref でも白い所は白く描いた物（白い服・白い靴下・白目）として外す。
    白は描く色で、紙（何も描いていない所）とは違う。外さないと、白い服が塗り残しに数えられ、
    塗り残しを埋める直しが白い服を周りの色で塗りつぶした。
    囲みが無ければ (None, 0.0)"""
    import numpy as np
    from PIL import Image
    try:
        from scipy import ndimage
    except Exception:   # noqa: BLE001
        return None, 0.0
    sil = silhouette(image)
    if sil.sum() < 50:
        return None, 0.0
    filled = ndimage.binary_fill_holes(sil)
    hole = filled & ~sil
    if ref is not None and ref.size == image.size:
        hole &= silhouette(ref)   # ref でも紙の色の所は、白く描いた物（塗り残しではない）
    if not hole.any():
        return None, 0.0
    share = float(hole.sum()) / max(int(filled.sum()), 1)
    return Image.fromarray((hole * 255).astype("uint8")), share


COLOR_SAME = 16          # 色の数え方: 中央値切りの区分どうしの色の差（チャンネルの最大）がこれ以内なら同じ色に数える（私の推測）
COLOR_KIND_SHARE = 0.02   # 色の数え方: 主役のこの割合以上を占める色だけを数える


def _color_bins(image, m):
    """主役の範囲（m）の色を中央値切りで 32 区分にし、区分の色（32×3）、画素ごとの区分の番号、区分ごとの画素の数を返す"""
    import numpy as np
    from PIL import Image
    q = image.convert("RGB").quantize(colors=32, method=Image.MEDIANCUT)
    _pal = (q.getpalette() or [])[:96]
    pal = np.zeros(96, np.uint8)
    pal[:len(_pal)] = _pal
    pal = pal.reshape(32, 3).astype(np.float32)
    idx = np.asarray(q)
    counts = np.bincount(idx[m].ravel(), minlength=32).astype(np.float32)
    return pal, idx, counts


def _color_groups(pal, counts, step):
    """区分を、多い順に、色の差が step 以内の一番多い区分へまとめる。返すのは [(中心の色, まとめた区分の番号)]"""
    import numpy as np
    groups = []
    for i in [int(i) for i in np.argsort(-counts) if counts[i] > 0]:
        for g in groups:
            if np.abs(pal[i] - g[0]).max() <= step:
                g[1].append(i)
                break
        else:
            groups.append([pal[i].copy(), [i]])
    return groups


def color_count(image, m=None):
    """主役（紙でない所）の COLOR_KIND_SHARE 以上を占める色の数。読めなければ None。
    中央値切りの区分を 1 つずつ色に数えると、多い色（太い線の黒、広い面）は濃さのわずかに違う区分へ細かく割られ、
    見た目で同じ黒が 10 色以上に数えられた（清書で線を太くした下塗りで 20 色。色を寄せる直しは面を動かさないので減らず、
    「色が散っている」が直らないまま残った）。COLOR_SAME 以内の区分は同じ色にまとめて数える"""
    if m is None:
        m = silhouette(image)
    if m.sum() < 50:
        return None
    pal, _idx, counts = _color_bins(image, m)
    total = max(float(counts.sum()), 1.0)
    return sum(1 for _c, members in _color_groups(pal, counts, COLOR_SAME)
               if counts[members].sum() / total >= COLOR_KIND_SHARE)


def off_base_share(image, ref):
    """主役のうち、土台（ref）の同じ所と色が違う画素（COLOR_SAME の 2 倍より離れた画素）の割合。比べられなければ None。
    土台に無い色が増えたのなら、その色は COLOR_KIND_SHARE 以上を占める。それより少なければ、色の数の差は
    中央値切りの区切りの揺れで、色が散ったのではない（B-494）"""
    import numpy as np
    if ref is None or ref.size != image.size:
        return None
    m = silhouette(image)
    if m.sum() < 50:
        return None
    a, b = (np.asarray(im.convert("RGB"), np.int16) for im in (image, ref))
    return float((np.abs(a - b).max(axis=2)[m] > 2 * COLOR_SAME).mean())


POSTERIZE_FRAGMENT = 0.0005   # 色を寄せる: 主役の面積のこの割合より小さい欠片だけを寄せる（768 画素の人物で約 30 画素。私の推測）


def posterize_base(image, most):
    """色が散っている下塗りを、近い色同士を寄せて色数を減らした絵にする。
    色の差の崩れには、今まで模型の描き直ししか手が無く、描き直すたびに色数が
    変わって責任の判定で戻され、直し切れずに未完成で終わっていた（利用者の報告）。
    主役の範囲（紙でない所）の中で、2% 以上を占める色が most 以下になるまで寄せる。
    紙の所と、主役の外は変えない"""
    import numpy as np
    im = image.convert("RGB")
    m = silhouette(im)
    if m.sum() < 50:
        return im
    pal, idx, counts = _color_bins(im, m)
    total = max(float(counts.sum()), 1.0)

    def kinds(groups):
        return sum(1 for _c, members in groups if counts[members].sum() / total >= COLOR_KIND_SHARE)

    if kinds(_color_groups(pal, counts, COLOR_SAME)) <= most:
        return im
    # 寄せる元にするのは、1 区分で COLOR_KIND_SHARE 以上を占める色だけ（少ない区分は面の階調や縁で、寄せると動かす画素が倍になった）
    big = np.where(counts / total >= COLOR_KIND_SHARE, counts, 0)
    step = 24.0
    centers = None
    while step <= 200.0:
        centers = _color_groups(pal, big, step)   # (中心の色, その色に寄せる元の色の番号)
        if kinds(centers) <= most:
            break
        step *= 1.5
    # 必要な所だけ動かす。寄せるのは、近い色の中に散った小さな欠片（斑点・粒・色の飛び）だけにする。
    # 広くつながった面（陰影の階調、服や髪の面）は 1 画素も動かさない。寄せ先は、まとまりの中で一番多い色。
    # 前はまとまりの全部の画素を 1 つの平均の色で塗りつぶし、陰影が段になって、肌や服に輪と縁のギザギザが出た
    # （直すための処理が絵を汚していた）。ずらす量はなめらかにぼかし、欠片の縁に段を作らない
    from scipy import ndimage
    arr = np.asarray(im).astype(np.float32)
    shift = np.zeros_like(arr)
    frag = max(12, int(m.sum() * POSTERIZE_FRAGMENT))
    for _center, members in centers or []:
        keep = max(members, key=lambda i: counts[i])
        for i in members:
            if i == keep:
                continue
            lab, n = ndimage.label(m & (idx == i))
            if not n:
                continue
            sizes = np.bincount(lab.ravel())
            small = (sizes < frag)
            small[0] = False
            shift[small[lab]] = pal[keep] - pal[i]
    if not shift.any():
        return im
    sigma = max(1.0, min(im.size) / 400.0)   # ぼかしの幅（768 画素で約 2 画素。私の推測）
    w = ndimage.gaussian_filter(m.astype(np.float32), sigma)
    for c in range(3):
        shift[..., c] = ndimage.gaussian_filter(shift[..., c], sigma) / np.maximum(w, 1e-3)
    shift[~m] = 0
    from PIL import Image as _Image
    out = _Image.fromarray(np.clip(arr + shift, 0, 255).astype(np.uint8))
    # 直しで汚れが増えるなら、直さない（必要な分だけ変え、絵を壊さない）
    from atelier.ai import phase_dirt
    if phase_dirt.worse(phase_dirt.dirt(im), phase_dirt.dirt(out)):
        return im
    return out


def detail_density(image) -> dict:
    """ディテールの量: 主役の内側で、隣の画素との明暗の差が強い画素の割合（density）と、
    その差の平均（sharp: 線や質感の鋭さ。ぼやけると下がる）。
    質感・小さい印・汚しなどの細部が多いほど大きい。主役が読めなければ readable は False。
    返すのは {"readable", "density", "sharp"}"""
    import numpy as np
    got = _components(image)
    if got is None:
        return {"readable": False, "density": None, "sharp": None}
    lab, sizes, big = got
    if big == 0 or len(sizes) == 0:
        return {"readable": False, "density": None, "sharp": None}
    from scipy import ndimage
    anchor = np.isin(lab, [k for k in range(1, len(sizes) + 1) if sizes[k - 1] > DUST_MAX_PIXELS])
    inside = ndimage.binary_fill_holes(anchor) if anchor.any() else anchor
    if not inside.any():
        return {"readable": False, "density": None, "sharp": None}
    g = np.asarray(image.convert("L"), dtype=float)
    grad = np.maximum(np.abs(np.diff(g, axis=0, prepend=g[:1])),
                      np.abs(np.diff(g, axis=1, prepend=g[:, :1])))
    det = (grad > DETAIL_RANGE) & inside
    return {"readable": True,
            "density": round(float(det.sum() / inside.sum()), 3),
            "sharp": round(float(grad[inside].mean()), 2)}


def enhance_detail(image):
    """質感の締め直し: 主役の内側だけ、輪郭と質感を締める純粋な加工。
    新しい物は描かないし、何も消さない。模型の描き直しと違ってゴミを撒かない"""
    import numpy as np
    from PIL import Image, ImageFilter
    sharp = image.filter(ImageFilter.UnsharpMask(radius=2, percent=60, threshold=2))
    got = _components(image)
    if got is None:
        return sharp
    lab, sizes, big = got
    if big == 0 or len(sizes) == 0:
        return sharp
    from scipy import ndimage
    anchor = np.isin(lab, [k for k in range(1, len(sizes) + 1) if sizes[k - 1] > DUST_MAX_PIXELS])
    inside = ndimage.binary_fill_holes(anchor) if anchor.any() else anchor
    if not inside.any():
        return sharp
    a = np.asarray(image).astype(float)
    b = np.asarray(sharp).astype(float)
    out = np.where(inside[..., None], b, a)
    return Image.fromarray(np.clip(out, 0, 255).astype("uint8"))


def edge_leftovers(before, after, mask):
    """消して描き直す直しの後始末: 囲みの縁の外に残った、消した物の欠片の囲み（L の絵）を返す。
    欠片 = 直す前の絵で囲みに掛かっていた物の成分が、直した絵でも囲みの外にだけ残り、
    囲みの中の新しい絵につながっていない小さな塊。線が縁を越えて続いている物は、
    囲みの中につながっているので欠片にしない。無ければ None"""
    import numpy as np
    if before is None or after is None or mask is None or before.size != after.size:
        return None
    got_b = _components(before)
    got_a = _components(after)
    if got_b is None or got_a is None:
        return None
    lab_b, sizes_b, big_b = got_b
    lab_a, sizes_a, big_a = got_a
    if big_a == 0 or len(sizes_a) == 0:
        return None
    from scipy import ndimage
    m = np.asarray(mask.convert("L")) > 0
    if not m.any():
        return None
    ring = ndimage.binary_dilation(m, iterations=3) & ~m
    out = np.zeros(lab_a.shape, bool)
    n = 0
    # 囲みに掛かっていた直す前の塊の番号を先に 1 回だけ集める。塊ごとに絵全体の配列を作ると、粒の多い絵で塊の数 x 画素の数になる
    in_mask_b = set(np.unique(lab_b[m]).tolist())
    for k, sl in enumerate(ndimage.find_objects(lab_a), 1):
        if sl is None or sizes_a[k - 1] > DUST_MAX_PIXELS:
            continue
        comp = lab_a[sl] == k
        if comp[m[sl]].any():
            continue   # 囲みの中の新しい絵につながっている（線の続き）ので残す
        if not comp[ring[sl]].any():
            continue   # 縁の近くにある物だけを見る
        prev = lab_b[sl][comp]
        if not any(pk and pk in in_mask_b for pk in np.unique(prev).tolist()):
            continue   # 直す前から囲みと無関係だった物は、直しの残りではない
        out[sl] |= comp
        n += 1
    if not n:
        return None
    from PIL import Image
    return Image.fromarray((out * 255).astype("uint8"))


def line_pixels(image):
    """絵の中の「線らしい」暗い画素（線の芯、lum < 40）。線のレイヤーにも、線でない
    暗い塊（崩れの印や塗りの塊）が混ざることがある。塊は後の直しで正しく消える物
    なので、線の残りを数える参照からは外す（塊: 辺が太く、枠の中をほぼ埋めている成分）。
    線の縁（薄い画素）は描き重ねで明るくなってよいので、参照は芯だけにする"""
    import numpy as np
    from scipy import ndimage
    dark = luminance(image) < 40
    if not dark.any():
        return dark
    lab, n = ndimage.label(dark)
    if n == 0:
        return dark
    edt = ndimage.distance_transform_edt(dark)
    keep = np.ones(n + 1, dtype=bool)
    objs = ndimage.find_objects(lab)
    for idx, sl in enumerate(objs, 1):
        comp = lab[sl] == idx
        area = int(comp.sum())
        if area < 16:
            continue
        bbox_area = comp.size
        if area / bbox_area > 0.7 and float(edt[sl][comp].max()) >= 3:
            keep[idx] = False   # 枠を埋める太い塊は線ではない
    keep[0] = False
    return keep[lab]


def restore_missing_lines(source, after):
    """source（清書のレイヤー）の線のうち、after で消えている部分だけを戻す。
    戻すのは、残っている線に両端がつながる「途切れた線分」だけ。近くに線が
    無い孤立した部分は戻さない（描き直しで位置が変わった線を、二重に描かないため）。
    返すのは (絵, 戻した画素数)"""
    import numpy as np
    if source is None or after is None or source.size != after.size:
        return after, 0
    from scipy import ndimage
    dark_s = luminance(source) < 80
    dark_a = luminance(after) < 80
    missing = dark_s & ~dark_a
    if missing.any():
        # 清書の中のゴミの塊（dust_mask）は線として戻さない。Pro の線の見え方（over_lines）はゴミを紙の白にして重ねるので、
        # 見え方と比べると、ゴミの所は毎回「消えた線」に見え、暗い面の隣のゴミが最終チェックで仕上げの上に戻って黒い斑点になった
        # （剣士 228×280 の manga の (94,81)。B-437）
        dm = dust_mask(source)
        if dm is not None:
            missing &= ~(np.asarray(dm) > 0)
    if not missing.any():
        return after, 0
    lab_m, n_m = ndimage.label(missing)
    if n_m == 0:
        return after, 0
    touch = ndimage.binary_dilation(dark_a, iterations=1)
    joined = np.unique(lab_m[touch & (lab_m > 0)])
    if len(joined) == 0:
        return after, 0
    keep = np.isin(lab_m, joined)
    n = int(keep.sum())
    if not n:
        return after, 0
    a = np.asarray(after).astype(float)
    s = np.asarray(source).astype(float)
    out = np.where(keep[..., None], np.minimum(a, s), a)
    from PIL import Image
    return Image.fromarray(np.clip(out, 0, 255).astype("uint8")), n


def detached(image) -> dict:
    """位置ずれ: 主役から離れた、ゴミより大きい塊（体から離れた手・足・物）。主役の近く（DETACH_MOST 以内）にある物だけ。
    遠くにある物（空の鳥など）は別の物なので数えない。主役が無ければ読めない。返すのは {"readable", "boxes", "count"}"""
    import numpy as np
    got = _components(image)
    if got is None:
        return {"readable": False, "boxes": [], "count": 0}
    lab, sizes, big = got
    if big == 0 or len(sizes) == 0:
        return {"readable": False, "boxes": [], "count": 0}
    h, w = lab.shape
    from scipy import ndimage
    objs = ndimage.find_objects(lab)
    big_sl = objs[big - 1]
    bx0, bx1 = big_sl[1].start, big_sl[1].stop
    by0, by1 = big_sl[0].start, big_sl[0].stop
    # 主役の輪郭の内側にある線（目・鼻・服の線）は、体から離れた物ではない。
    # 線画では内側の線が主役の塊と別成分になるのが当たり前で、内側まで「離れた物」と
    # 数えると、まともなラフ画でも必ず位置ずれになる（ゴミの物差しの「主役の中にある
    # 小さな塊はディテール」と同じ扱いにする）
    filled = ndimage.binary_fill_holes(lab == big)
    near = min(h, w) * DETACH_MOST
    # 線の絵では、指が 1 本ずつ別の線になり、主役の線からは遠くても隣の指のすぐ隣にある。
    # 主役につながっている物のすぐ隣の物も、つながっている物として順に広げる
    # （絵の端に触れる塊は背景の線なので、そこを伝っては広げない。壁の線の隣に浮いた手を見逃さないため）
    step = int(min(h, w) * DETACH_TOUCH) + 1
    at_edge = np.setdiff1d(np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]])), [0, big])
    joined = lab == big
    while True:
        more = np.setdiff1d(np.unique(lab[ndimage.binary_dilation(joined, iterations=step)]), [0])
        grown = np.isin(lab, np.setdiff1d(more, at_edge))
        if grown.sum() == joined.sum():
            break
        joined = grown
    # 鉛筆の輪郭は 1 本の閉じた線にならず、薄い所が抜けて数本の塊に分かれる。一番大きい塊だけで内側を埋めると、頭の中の目まで
    # 「体から離れた物」と数え、どの工程でも直らない崩れとして最後の検品まで持ち越した（B-408。試験の流れのアタリで、
    # 頭の輪郭の中の両目 (54,24)-(60,32)・(67,24)-(73,32) を 2 個と数えた）。塊の中心から上下左右に伸ばした 4 本が
    # どれも主役の線（つながっている物とみなした塊）に当たる物は、輪郭の中にあるとみなす
    def enclosed(k):
        ys, xs = np.nonzero(lab == k)
        cy, cx = int(ys.mean()), int(xs.mean())
        return bool(joined[cy, :cx].any() and joined[cy, cx + 1:].any() and joined[:cy, cx].any() and joined[cy + 1:, cx].any())
    boxes = []
    for k, sl in enumerate(objs, 1):
        if k == big or sl is None:
            continue
        box = (sl[1].start, sl[0].start, sl[1].stop, sl[0].stop)
        if (sizes[k - 1] <= DUST_MAX_PIXELS
                and max(box[3] - box[1], box[2] - box[0]) <= max(3, min(h, w) * DUST_SIZE_MOST)):
            continue   # ゴミの大きさの物は、ゴミの方で扱う
        if filled[sl][lab[sl] == k].all() or enclosed(k):
            continue   # 主役の輪郭の内側の線は、離れた物ではない
        if box[2] - box[0] >= w * DETACH_SPAN_MOST or box[3] - box[1] >= h * DETACH_SPAN_MOST:
            continue   # 絵の端から端まで渡る線は背景（床・壁・扉の線）で、体から離れた部位ではない
        bw, bh = box[2] - box[0], box[3] - box[1]
        if max(bw, bh) >= DETACH_LINE_LONG * max(1, min(bw, bh)) \
                and sizes[k - 1] / max(bw, bh) <= max(3.0, min(h, w) * DETACH_LINE_THIN):
            continue   # 細く長い 1 本の線（背景の縦の線・中心の軸・ガイドの線）は、体から離れた部位や物ではなく線そのもの。
            # ラフ画とアタリが自分で引いた線を、端まで渡らなくても「離れた物」と数えると、直せない崩れになって工程が止まる
        if joined[sl][lab[sl] == k].any():
            continue   # 主役の線のすぐ隣にある物（袖口から出た手、隣り合う指）は、線の絵では別の塊になるだけで、離れていない
        if box[0] == 0 or box[1] == 0 or box[2] == w or box[3] == h:
            continue   # 絵の端に触れている塊は背景（手すり・柱・床）で、体から離れた部位ではない
        # 枠の距離（主役の枠から。0 なら重なっている）。枠の距離で見るのは、正確な画素の距離は重いため
        dx = max(bx0 - box[2], box[0] - bx1, 0)
        dy = max(by0 - box[3], box[1] - by1, 0)
        if max(dx, dy) <= near:
            boxes.append(box)
    return {"readable": True, "boxes": boxes, "count": len(boxes)}


def detached_erasure_mask(image):
    """位置ずれのうち、小さい欠片だけの囲み（L の絵）。線画の段階では、部位とは言えない
    小さい離れた欠片は模型で描き直さず消して扱う（清書までの直しは「消して描き直す」
    レベル、という利用者の規則。模型の描き直しは 1 回に何分かかり、欠片の数だけ
    繰り返すと検証が制限時間に終わらない）。大きい離れた物は部位かもしれないので
    消さない。ゴミの大きさの物はゴミの方で扱う。欠片が無ければ None"""
    import numpy as np
    got = _components(image)
    if got is None:
        return None
    lab, sizes, big = got
    if big == 0 or len(sizes) == 0:
        return None
    h, w = lab.shape
    from scipy import ndimage
    objs = ndimage.find_objects(lab)
    big_sl = objs[big - 1]
    bx0, bx1 = big_sl[1].start, big_sl[1].stop
    by0, by1 = big_sl[0].start, big_sl[0].stop
    near = min(h, w) * DETACH_MOST
    dust_limit = max(3, min(h, w) * DUST_SIZE_MOST)
    small_most = min(h, w) * DETACH_ERASE_MOST
    keep = []
    for k, sl in enumerate(objs, 1):
        if k == big or sl is None:
            continue
        box = (sl[1].start, sl[0].start, sl[1].stop, sl[0].stop)
        long_side = max(box[3] - box[1], box[2] - box[0])
        if sizes[k - 1] <= DUST_MAX_PIXELS and long_side <= dust_limit:
            continue   # ゴミの大きさの物は、ゴミの方で扱う
        dx = max(bx0 - box[2], box[0] - bx1, 0)
        dy = max(by0 - box[3], box[1] - by1, 0)
        if max(dx, dy) > near:
            continue   # 主役から遠い物は別の物
        if long_side > small_most:
            continue   # 大きい物は部位かもしれない。消さずに描き直す方へ回す
        keep.append(k)
    if not keep:
        return None
    from PIL import Image
    return Image.fromarray((np.isin(lab, keep) * 255).astype("uint8"))


def horizon(image) -> dict:
    """画角: 地平線の傾き。横の明るさの段（横の線）が、絵の幅のほとんどを 1 本の直線で渡る所を地平線とし、その傾き（度）を測る。
    傾きの候補を HORIZON_SPAN 度まで HORIZON_STEP 度ずつ振り、各候補で、直線の上に段のある列の割合を数える。
    幅の HORIZON_COVER 以上を渡り、左右の 3 分の 1 の HORIZON_SIDE 以上にも段がある直線だけを地平線の候補にし、
    候補のうち一番水平に近い物を地平線とする（横に長い線が無ければ読めない。人物だけの絵に地平線は無い）。

    前は列ごとに一番強い段の高さを読み、左右の 3 分の 1 の中央値の差から傾きを出していた。列で一番強い段は人物の縁・服の線・
    背景の物の縁で、列ごとに別の物を拾うので、地平線の無い絵でも数十度の傾きが出た（library の人物の絵 305 枚のうち 168 枚で
    2 度を超えた）。1 本の直線として幅を渡ることを求め、遠近で斜めに見える机・腰掛けの縁より水平な線を先に取ると、
    同じ 305 枚で 12 枚になった。カメラが傾いた絵では水平な長い線そのものが無いので、傾いた地平線は今まで通り読める。
    返すのは {"readable", "tilt", "row"}（row は絵の横の真ん中での地平線の高さ）"""
    import numpy as np
    lum = luminance(image)
    h, w = lum.shape
    if h < 3 or w < 6:
        return {"readable": False}
    edge = np.abs(np.diff(lum, axis=0)) > 20   # 縦の明るさの変化（横の線）
    band = edge.copy()
    band[1:] |= edge[:-1]   # 1 画素の段差の階段で途切れないよう、上下 1 画素まで同じ線とみる
    band[:-1] |= edge[1:]
    he = band.shape[0]
    xs = np.arange(w)
    l_end, r_start = w // 3, w - w // 3   # 左右の 3 分の 1 の区切りの列
    # 行ごとの段の累計（上下に傾きの分の空の行を足す）。直線の高さが同じ列の並びは差で一度に数える。
    # 画素を 1 つずつ拾うと、傾きの候補の数だけ絵全体を読み直し、アタリの時間の 3 割を占めていた
    pad = int(np.ceil(np.tan(np.radians(HORIZON_SPAN + HORIZON_STEP)) * w / 2)) + 1
    total = np.zeros((w + 1, he + 2 * pad), dtype=np.int32)
    np.cumsum(band.T, axis=0, out=total[1:, pad:pad + he])
    found = []   # (幅を渡る割合, 傾き, 真ん中の高さ)
    for a in np.arange(-HORIZON_SPAN, HORIZON_SPAN + HORIZON_STEP / 2, HORIZON_STEP):
        dy = np.round(np.tan(np.radians(a)) * (xs - w / 2)).astype(int)
        cuts = np.unique(np.concatenate([[0, l_end, r_start, w], np.nonzero(np.diff(dy))[0] + 1]))
        count = np.zeros((3, he), dtype=np.int32)   # 左・真ん中・右で、段のある列の数
        for c0, c1 in zip(cuts[:-1], cuts[1:]):
            top = pad + dy[c0]
            count[0 if c0 < l_end else 2 if c0 >= r_start else 1] += total[c1, top:top + he] - total[c0, top:top + he]
        cover = count.sum(axis=0) / w
        ok = (cover >= HORIZON_COVER) & (count[0] / l_end >= HORIZON_SIDE) & (count[2] / l_end >= HORIZON_SIDE)
        found += [(float(cover[r]), float(a), int(r)) for r in np.nonzero(ok)[0]]
    if not found:
        return {"readable": False}
    level = min(found, key=lambda f: (abs(f[1]), -f[0]))
    # 一番水平な線と同じ線（真ん中の高さが近い候補）のうち、一番よく重なる傾きを、その線の傾きとする。上下 1 画素を同じ線とみるので、
    # 本当の傾きの隣の傾きも候補に入り、一番水平な候補をそのまま取ると傾きを少なく読む。傾きの幅を 2 度に狭めると、回した絵 57 枚で読めた傾きが 34→30 枚に減った
    same = [f for f in found if abs(f[2] - level[2]) <= 2 and abs(f[1] - level[1]) <= 3.5]
    cover, tilt, row = max(same, key=lambda f: (f[0], -abs(f[1])))
    return {"readable": True, "tilt": round(tilt, 2), "row": row}


def bleed(image) -> dict:
    """色のにじみ: 主役から離れた所に、彩度の高い色の小さな塊がある所（色が紙にはみ出している）。
    主役の近くの小さな色の塊だけを数える（遠くの赤い花など、別の物をにじみとしない）。主役が無ければ読めない。
    返すのは {"readable", "boxes", "count", "share"}"""
    import numpy as np
    a = np.asarray(image.convert("RGB"), dtype=np.float32)
    mx = a.max(axis=2)
    mn = a.min(axis=2)
    sat = np.where(mx > 0, (mx - mn) / np.maximum(mx, 1) * 255, 0)
    got = _components(image)
    if got is None:
        return {"readable": False, "boxes": [], "count": 0, "share": 0.0}
    lab, sizes, big = got
    if big == 0 or len(sizes) == 0:
        return {"readable": False, "boxes": [], "count": 0, "share": 0.0}
    h, w = lab.shape
    from scipy import ndimage
    big_sl = ndimage.find_objects(lab)[big - 1]
    bx0, bx1 = big_sl[1].start, big_sl[1].stop
    by0, by1 = big_sl[0].start, big_sl[0].stop
    near = min(h, w) * DETACH_MOST
    boxes = []
    for k, sl in enumerate(ndimage.find_objects(lab), 1):
        if k == big or sl is None:
            continue
        # その塊の中に、彩度の高い画素があるか
        part_sat = sat[sl][lab[sl] == k]   # 塊の枠の中だけを見る（絵全体の配列を塊ごとに作らない）
        if part_sat.size == 0 or (part_sat > BLEED_SAT).mean() < 0.5:
            continue
        if sizes[k - 1] > 200:   # 大きな色の塊は別の物（花など）で、にじみではない
            continue
        box = (sl[1].start, sl[0].start, sl[1].stop, sl[0].stop)
        dx = max(bx0 - box[2], box[0] - bx1, 0)
        dy = max(by0 - box[3], box[1] - by1, 0)
        if max(dx, dy) <= near:
            boxes.append(box)
    share = 0.0
    if boxes:
        m = np.zeros_like(lab, dtype=bool)
        for (x0, y0, x1, y1) in boxes:
            m[y0:y1, x0:x1] |= (lab[y0:y1, x0:x1] > 0) & (lab[y0:y1, x0:x1] != big)
        share = float((m & (sat > BLEED_SAT)).sum()) / max(h * w, 1)
    return {"readable": True, "boxes": boxes, "count": len(boxes), "share": round(share, 4)}


def shadow_side_mask(image, lit: dict):
    """影の側（光源と反対の側）の人物の範囲を L の絵で返す。光源が読めなければ None"""
    import numpy as np
    from PIL import Image
    if not lit.get("readable"):
        return None
    m = subject_mask(image)   # 白い服・白い靴下も主役の一部（影の側の白い物も影の直しの範囲に入れる）
    ys, xs = np.nonzero(m)
    if len(xs) < 50:
        return None
    cx = xs.mean()
    cols = np.arange(m.shape[1])[None, :]
    side = (cols <= cx) if lit["dx"] > 0 else (cols > cx)
    hit = m & side
    if hit.sum() < 50:
        return None
    return Image.fromarray((hit * 255).astype("uint8"))


def paper_color(image):
    """紙の色（四隅の色の中央）。ゴミ・にじみを消すときに使う"""
    import numpy as np
    a = _np(image)
    h, w = a.shape[:2]
    k = max(2, min(w, h) // 20)
    corners = np.concatenate([a[:k, :k].reshape(-1, 3), a[:k, -k:].reshape(-1, 3), a[-k:, :k].reshape(-1, 3), a[-k:, -k:].reshape(-1, 3)])
    return tuple(int(v) for v in np.median(corners, axis=0))


def erase_fill(image, mask):
    """囲んだ所を消す。紙の色（四隅の中央）1 色で平らに塗りつぶすのではなく、
    囲みの外の色だけを種に、色合いを内側へ広げて流し込む。消す物自体の色は
    混ぜない（混ぜると、消したはずの線や塊がにじんで残る）。
    1 色で塗ると、色や影や階調のある所では塗りつぶした塊に見える
    （利用者の指摘: 「消すが上から塗りつぶす動きをしてる」）。
    広げ方は、平均を取らずに一番近い外の画素の色をそのまま写す。平均で広げると
    色同士が混ざって滲み、消しゴムでこすった汚れに見える（利用者の指摘:
    「滲ませてる」「下手な消しゴム」）。写すだけなら、色は混ざらない。
    囲みの外は変えない。返すのは消したあとの絵"""
    import numpy as np
    from PIL import Image
    im = image.convert("RGB")
    m = np.asarray(mask.convert("L").resize(im.size)) > 0
    if not m.any():
        return im
    if not (~m).any():   # 囲みが絵全体（写す種が無い）なら紙の色で埋める
        out = im.copy()
        out.paste(paper_color(im), (0, 0) + im.size)
        return out
    try:
        from scipy import ndimage
    except Exception:   # noqa: BLE001  scipy が無ければ、下の平均で広げる方へ
        ndimage = None
    if ndimage is not None:
        _dist, inds = ndimage.distance_transform_edt(m, return_indices=True)
        src = np.asarray(im)
        out = src.copy()
        out[m] = src[inds[0][m], inds[1][m]]
        return Image.fromarray(out)
    h, w = m.shape
    work = np.asarray(im).astype(np.float32)
    known = ~m
    work[m] = 0.0
    for _ in range(512):   # 囲みの縁から 1 画素ずつ内側へ広げる。たいていの囲みは数回で埋まる
        if known.all():
            break
        wp = np.pad(work, ((1, 1), (1, 1), (0, 0)), mode="edge")
        kp = np.pad(known, ((1, 1), (1, 1)), mode="constant", constant_values=True)
        s = np.zeros_like(work)
        c = np.zeros(m.shape, np.float32)
        for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0)):
            kv = kp[1 + dy:1 + dy + h, 1 + dx:1 + dx + w]
            s += wp[1 + dy:1 + dy + h, 1 + dx:1 + dx + w] * kv[..., None]
            c += kv
        new = (~known) & (c > 0)
        if not new.any():
            break
        work[new] = s[new] / c[new][..., None]
        known |= new
    if not known.all():   # 広すぎて広げきれなかった所は紙の色で埋める
        work[~known] = np.array(paper_color(im), dtype=np.float32)
    return Image.fromarray(np.clip(work, 0, 255).astype("uint8"))


def light(image) -> dict:
    """光源: 人物の左右・上下の明るさの差から、光の来る向きを決める。dx が正なら右から、dy が負なら上から"""
    import numpy as np
    lum = luminance(image)
    m = silhouette(image)
    ys, xs = np.nonzero(m)
    if len(xs) < 50:
        return {"readable": False}
    cx, cy = xs.mean(), ys.mean()
    v = lum[ys, xs]
    dx = float(v[xs > cx].mean() - v[xs <= cx].mean()) if (xs > cx).any() and (xs <= cx).any() else 0.0
    dy = float(v[ys > cy].mean() - v[ys <= cy].mean()) if (ys > cy).any() and (ys <= cy).any() else 0.0
    return {"readable": True, "dx": round(dx, 1), "dy": round(dy, 1), "side": "右" if dx > 0 else "左"}


def shadows(image, lit: dict) -> dict:
    """影の向き: 光源と反対の側の明るさが光の側より暗いか（影が光より明るくなっていないか）、暗い画素の何割が影の側にあるか"""
    import numpy as np
    lum = luminance(image)
    m = silhouette(image)
    ys, xs = np.nonzero(m)
    if len(xs) < 50 or not lit.get("readable"):
        return {"readable": False}
    cx = xs.mean()
    v = lum[ys, xs]
    shade_side = (xs <= cx) if lit["dx"] > 0 else (xs > cx)
    dark = v < np.percentile(v, 30)
    share = float((dark & shade_side).sum()) / max(int(dark.sum()), 1)
    brighter = float(v[shade_side].mean() - v[~shade_side].mean()) if shade_side.any() and (~shade_side).any() else 0.0
    return {"readable": True, "shade_share": round(share, 3), "shade_minus_lit": round(brighter, 1)}


def shade_second(image, lit: dict, keep=None, subject=None):
    """影の 2 段目: 光源と反対の側の、人物の中で一番暗い所だけを一段暗くする。keep（守る所、真の所）は変えない。
    subject は人物の形（部位分けで読めたとき。真の所）。無ければ紙でない所を人物とみる。紙でない所が絵の大半
    （背景のある絵）なら人物の形は分からないので、形で切らずに絵の全体をなだらかに見る（背景のなだらかな明るさの上に、
    形の縁が段になって出るのを避ける）。
    暗くする強さは、左右の境と明るさの境でなだらかに変える。前は人物の真ん中の縦の線と、明るさのしきい値で
    切っていた。色の付いた背景のある絵では、髪・顔・服の真ん中に縦の段が付き、壁のなだらかな明るさの上に
    しきい値の縁が粒の輪になって出た（検証 46127844791 の 1 回描きの絵に掛けて見た）。
    返すのは (絵, 半分より強く暗くした画素の数)"""
    import numpy as np
    from PIL import Image
    from scipy import ndimage
    a = _np(image).astype(np.float32)
    lum = luminance(image).astype(np.float32)
    m = silhouette(image) if subject is None else np.asarray(subject, bool)
    ys, xs = np.nonzero(m)
    if len(xs) < 50 or not lit.get("readable"):
        return image, 0
    cx = xs.mean()
    if subject is None and float(m.mean()) > SHADE2_SCENE:
        # 背景のある絵で主役の形が読めない。前は絵の全体を主役とみて、壁や空まで半分暗くしていた（背景に影の段が付いた）。
        # なだらかな壁の上では、明るさの境が横の縞と粒になって出た（本物の工程の絵で、縦の隣の差が 1.39 から 3.39 に増えた）。
        # 形が分からない物に影は置かない（測れなかったことを測れたことにしない）。明るさを均して重みを決める案は、
        # 暗い服の隣の背景と白い襟まで暗くしたので採らない
        return image, 0
    cols = np.arange(m.shape[1], dtype=np.float32)[None, :]
    ramp = max(1.0, SHADE2_SIDE_RAMP * float(xs.max() - xs.min() + 1))   # 左右の境をなだらかにする幅（画素）
    toward = (cx - cols) if lit["dx"] > 0 else (cols - cx)                # 影の側へ進むほど大きい
    side = np.clip(0.5 + toward / (2.0 * ramp), 0.0, 1.0)
    edge = float(np.percentile(lum[m], SHADE2_PART * 100))
    dark = np.clip((edge + SHADE2_LUM_RAMP - lum) / SHADE2_LUM_RAMP, 0.0, 1.0)   # 境より暗い所は 1、境より少し明るい所へなだらかに 0
    weight = side * dark * m
    if keep is not None:
        weight = weight * ~keep
    weight = np.minimum(weight, ndimage.gaussian_filter(weight, max(0.5, min(image.size) / 400.0)) * 2.0)   # 飛び飛びの粒は弱める（面の中は変えない）
    a *= (1.0 - (1.0 - SHADE2) * weight)[..., None]
    return Image.fromarray(np.clip(a, 0, 255).astype("uint8")), int((weight > 0.5).sum())


def eye_boxes(points: dict) -> list[tuple[int, int, int, int]]:
    """体の点の目から作る囲み。アニメの顔では体の点が眉の高さにずれるので、絵があるときは eye_boxes_on を使う"""
    if "left_eye" not in points or "right_eye" not in points:
        return []
    (lx, ly), (rx, ry) = points["left_eye"][:2], points["right_eye"][:2]
    r = max(3, int(abs(lx - rx) * 0.3))
    return [(int(x - r), int(y - r), int(x + r), int(y + r)) for x, y in ((lx, ly), (rx, ry))]


def _disk(r: int):
    import numpy as np
    yy, xx = np.ogrid[-r:r + 1, -r:r + 1]
    return (yy * yy + xx * xx) <= r * r + 1


def _disk_erode(mask, r: int, border_dark: bool):
    """_disk(r) の円での二値の収縮を、距離変換で求める（scipy の binary_erosion と同じ結果）。
    border_dark は絵の外を暗い（True）とみるか。scipy の二値の収縮は、構造の画素の数と縁の場合の数の積に比例する表を作るので、
    大きな顔（目の距離 373 画素、半径 76 の円）で数 GB を取って落ちた。距離変換はメモリーも時間も絵の画素の数に比例し、半径によらない"""
    import numpy as np
    from scipy import ndimage
    if not border_dark:
        mask = np.pad(mask, 1, constant_values=False)
    if mask.all():
        out = np.ones(mask.shape, bool)
    else:
        # 一番近い明るい所までの距離の二乗が、円の内側（r*r + 1 以下）に入らない所だけが残る。距離の二乗は整数なので丸めて比べる
        d2 = np.rint(ndimage.distance_transform_edt(mask) ** 2)
        out = d2 > r * r + 1
    return out if border_dark else out[1:-1, 1:-1]


def _disk_dilate(mask, r: int):
    """_disk(r) の円での二値の膨張（絵の外は暗くない）を、距離変換で求める。理由は _disk_erode と同じ"""
    import numpy as np
    from scipy import ndimage
    if not mask.any():
        return np.zeros(mask.shape, bool)
    d2 = np.rint(ndimage.distance_transform_edt(~mask) ** 2)
    return d2 <= r * r + 1


def _disk_open(mask, r: int, border_dark: bool = False):
    """_disk(r) の円での二値の開く処理（収縮のあと膨張）。border_dark=False は scipy の binary_opening と同じ"""
    return _disk_dilate(_disk_erode(mask, r, border_dark), r)


def _round_bottom(blob):
    """暗い塊の、下の丸い所（瞳）だけを残した型。瞳にまつ毛や前髪の筋が上から付いた塊は、下から見ると、
    瞳の幅まで広がったあと、くびれるか、瞳の幅より高く上へ伸びる。下から行ごとの幅を見て、くびれた所
    （それまでの一番広い幅の EYE_NECK 倍より狭い）か、高さがそれまでの一番広い幅の EYE_TALL 倍を超えた所で切る"""
    import numpy as np
    out = np.zeros_like(blob)
    rows = np.nonzero(blob.any(axis=1))[0]
    widest = 0
    for y in rows[::-1]:
        wd = int(blob[y].sum())
        tall = rows[-1] - y + 1
        if widest and (tall > widest * EYE_TALL or (tall > widest * 0.5 and wd < widest * EYE_NECK)):
            break
        widest = max(widest, wd)
        out[y] = blob[y]
    return out


def _tall_part(mask):
    """暗い塊ごとに、一番高い列の EYE_LASH_TALL 倍より低い列を外した型。太い上のまつげは瞳の左右へ横に長く伸び、瞳と一つながりの
    塊は横に長い・窓の縁に触れる塊として捨てられた（剣士 832×1216 の絵の左の目。まつげの帯は細い所を外す半径より太い）。
    まつげだけの列は低く、瞳の列は瞳の高さまで暗いので、高い列だけを残すと瞳（とその上のまつげ）が残る"""
    import numpy as np
    from scipy import ndimage
    lab, _n = ndimage.label(mask)
    out = np.zeros_like(mask)
    for j, sl in enumerate(ndimage.find_objects(lab), 1):
        blob = lab[sl] == j
        cols = blob.sum(axis=0)
        kept = blob & (cols >= cols.max() * EYE_LASH_TALL)[None, :]
        rest = blob & ~kept
        if not rest.any():
            continue   # 外す列が無い塊は、切らない探し方（2）で見ている
        ky = np.nonzero(kept.any(axis=1))[0]
        # 外した所がまつげの帯なら、瞳はその下へ垂れ下がる。外した所が瞳の下の端の近くまで続く塊（髪・顔の影と一つながり）は切らない
        # （目全体が暗い絵で、髪の列を瞳とみて目尻の外に光の点を置いた）
        if np.nonzero(rest.any(axis=1))[0].max() > ky.max() - (ky.max() - ky.min() + 1) * EYE_LASH_BAND:
            continue
        out[sl] |= kept
    return out


def _eye_blobs(L, win, dark_below, least_area, hair_r, thin_r, sizes=None, deep=True, tall=False, ring=False):
    """窓（x0, y0, x1, y1）の中の、瞳らしい暗い塊。返すのは [(画素の数, 窓の中の座標の真偽の配列)] で、確かな探し方の順。
    1. 暗い所（dark_below より暗い）の塊そのもの。deep=False はここまで。
    2. 細い所（まつ毛・眉・髪の筋。半径 thin_r）を外して、瞳と縁のつながりを切った塊。
    2'. tall のとき、2 の塊から、まつげだけの低い列を外した塊（_tall_part）。太い上のまつげと一つながりの瞳は、2 では横に長いまま窓の縁に触れる。
    3. 太い髪の塊（半径 hair_r の円が入る暗い所。窓の外まで見る）を外した残りの、下の丸い所。瞳がまつ毛ごと前髪に埋まっている目は、
       前髪から下へ突き出た半島になっていて、1 と 2 では髪と一つながりのまま窓の縁に触れる。3 は前髪の先（下へ尖る）も
       切り出すので、下の方まで幅のある丸い塊（瞳の底は丸い）だけを採る。
    どれも、窓の縁に触れる塊（前髪や横の髪の続き）、横に細長い塊（眉・まつ毛）、細い線の塊は採らない。
    sizes=(一番小さい辺, 一番大きい辺) があれば、塊の幅と高さをその間に限る。
    ring=True（人物でない絵）は、明るい所を EYE_RING_HOLE 以上囲む塊（明るい瞳を暗い縁が囲んだ目）を、幅が高さの EYE_RING_WIDE 倍まで採る。
    人物の目は瞳そのものが暗い塊なので、この形は人物の絵では使わない"""
    import numpy as np
    from scipy import ndimage
    x0, y0, x1, y1 = win
    h, w = L.shape
    hb, wb = y1 - y0, x1 - x0
    ex0, ey0, ex1, ey1 = max(0, x0 - hair_r), max(0, y0 - hair_r), min(w, x1 + hair_r), min(h, y1 + hair_r)
    dark_ext = L[ey0:ey1, ex0:ex1] < dark_below
    if deep:
        # 暗い所に囲まれた小さな明るい所（瞳の中の光）は、瞳の一部として埋めてから探す。埋めないと、光のある瞳は輪になり、
        # 細い所を外す探し方で輪ごと消えて、光を置く前と後で違う塊を瞳と読んだ（置いた光を検品が見つけられなかった）。
        # 白目や肌は外の肌とつながっているので埋まらない
        holes = ndimage.binary_fill_holes(dark_ext) & ~dark_ext
        hl, _hn = ndimage.label(holes)
        small = np.concatenate([[False], np.bincount(hl.ravel())[1:] <= max(4, hair_r * hair_r)])
        dark_ext = dark_ext | small[hl]
    crop = (slice(y0 - ey0, y1 - ey0), slice(x0 - ex0, x1 - ex0))
    dark = dark_ext[crop]
    lit = ~(L[y0:y1, x0:x1] < dark_below)   # 埋める前の明るい所（塊が囲む明るい瞳を数える）

    def pick(mask, round_bottom=False):
        lab, _n = ndimage.label(mask)
        found = []
        for j, sl in enumerate(ndimage.find_objects(lab), 1):
            blob = np.zeros((hb, wb), bool)
            blob[sl] = lab[sl] == j
            if round_bottom:
                if sl[1].start == 0 or sl[0].stop == hb or sl[1].stop == wb:
                    continue   # 横と下の縁に触れる塊は髪の続き。上の縁だけに触れる塊は、下の丸い所を切り出して見る
                blob = _round_bottom(blob)
            ys, xs = np.nonzero(blob)
            if not len(ys):
                continue
            hh, ww = int(ys.max() - ys.min() + 1), int(xs.max() - xs.min() + 1)
            if ys.min() == 0 or xs.min() == 0 or ys.max() == hb - 1 or xs.max() == wb - 1:
                continue
            area = int(blob.sum())
            wide = EYE_BLOB_WIDE
            if ring and int((blob & lit).sum()) >= area * EYE_RING_HOLE:
                wide = EYE_RING_WIDE
            if area < least_area or ww > hh * wide or area < hh * ww * EYE_BLOB_FILL:
                continue
            if sizes is not None and not (sizes[0] <= ww <= sizes[1] and sizes[0] <= hh <= sizes[1]):
                continue
            if round_bottom:
                solid = ndimage.binary_fill_holes(blob[ys.min():ys.max() + 1, xs.min():xs.max() + 1])
                widths = solid.sum(axis=1)
                low = widths[min(hh - 1, int(hh * EYE_ROUND_AT))]
                if solid.sum() < hh * ww * EYE_ROUND_FILL or low < widths.max() * EYE_ROUND_LOW:
                    continue
            found.append((area, blob))
        return sorted(found, key=lambda t: -t[0])

    out = pick(dark)
    if not deep:
        return out
    thin = max(1, thin_r)
    opened = _disk_open(dark, thin)
    out += pick(opened)
    if tall:
        # 太い上のまつげと一つながりの瞳: まつげだけの低い列を外して見る（_tall_part）。両目を一緒に探す広い窓（_seek_pair）では
        # 使わない（前髪の束の切れ端も高い列として残り、組の選び方が変わって両目を見失った）
        out += pick(_tall_part(opened))
    # 見ている範囲の外へ続く暗い所は、外でも暗いとみる（前髪は範囲の上へ続く。範囲で切れた髪を細い物と見誤ると、瞳と一つながりのまま残る）
    # 円の収縮と膨張は距離変換で求める（_disk_erode。scipy の二値の収縮は半径 76 の円で数 GB を取って落ちた）
    big = max(2, hair_r)
    hair = _disk_dilate(_disk_erode(dark_ext, big, border_dark=True), big)
    if hair.any():
        rest = _disk_open(dark_ext & ~ndimage.binary_dilation(hair, iterations=1), thin)
        out += pick(rest[crop], round_bottom=True)
    return out


def _pupil(L, box, sure: bool = False, person: bool = False):
    """目の囲みの中の瞳の塊（囲みの中の座標の真偽の配列）。L は絵全体の明るさ、box は絵の中に収めた囲み。瞳らしい塊が無ければ None。
    囲みの縁に触れる暗い塊は前髪や眉の続き、横に細長い塊は眉やまつ毛で、瞳ではない（そこへ光の点を置くと髪の上に白い粒が付いた）。
    sure は、囲みが絵の中の目に合わせて置き直した物（eyes_on が瞳を見つけた囲み）のとき。そのときだけ、まつ毛や前髪とつながった瞳を
    切り出す探し方まで使う。体の点から作っただけの囲みは前髪や眉に掛かっていることがあり、切り出す探し方は髪の切れ端を瞳と見誤る。
    person は人物の絵か。sure で人物でない絵は、暗さの境を囲みの中ほどの明るさ（中央の値）から決め、明るい瞳を囲んだ目も採る（ring）。
    人物の境（囲みの明るい側）のままでは、狼の青い毛が白い毛と比べて暗い所になり、目が毛と一つながりになって見つからなかった（B-453）"""
    import numpy as np
    x0, y0, x1, y1 = box
    part = L[y0:y1, x0:x1]
    hb, wb = part.shape
    if hb < 3 or wb < 3:
        return None
    side = min(hb, wb)
    least = max(6, hb * wb * EYE_BLOB_AREA)
    hair_r, thin_r = max(2, int(round(side * EYE_HAIR))), max(1, int(round(side * EYE_OPEN)))
    if sure and not person:
        got = _eye_blobs(L, box, float(np.median(part)) * EYE_DARK, least, hair_r, thin_r, ring=True)
    elif sure:
        # 暗さの境は肌の明るさ（囲みの明るい側）から決める。囲みの中ほどの明るさ（中央の値）から決めると、囲みの半分より多くが
        # 前髪の目では中央の値が髪の暗さになり、境が下がって瞳が輪郭の線だけになった（本物の絵の右目で、中央の値 84・境 48）
        got = _eye_blobs(L, box, float(np.percentile(part, 90)) * EYE_DARK, least, hair_r, thin_r, tall=True)
    else:
        # 囲みの中ほどの明るさ（中央の値）と一番暗い所の間より暗い所。一色の瞳でも空にならない
        lo = float(part.min())
        below = float(np.nextafter(np.float32(lo + (float(np.median(part)) - lo) * 0.5), np.float32(np.inf)))
        got = _eye_blobs(L, box, below, least, hair_r, thin_r, deep=False)
    return got[0][1] if got else None


def _whiteness(image):
    """白さ: RGB の一番小さい値。白い光の点は 3 色とも明るい。色の付いた明るい所（橙の瞳、肌）は一番小さい色が低い"""
    import numpy as np
    return np.asarray(image.convert("RGB"), dtype=np.float32).min(axis=2)


def _pupil_area(blob):
    """瞳の塊に、塊が囲んでいる所を足した型。瞳の中の光は暗い塊の穴になるので、光があるかはこの型の中で見る"""
    from scipy import ndimage
    return ndimage.binary_fill_holes(blob)


def eyes_on(image, points: dict, person: bool = False) -> list[tuple[tuple[int, int, int, int], bool]]:
    """絵の中の目に合わせた囲みと、瞳が見つかったか。体の点の目は当たりとして使い、その上下（上は目の距離の EYE_SEEK_UP 倍、
    下は EYE_SEEK_DOWN 倍まで）で、肌より暗く、まつ毛や髪の筋より太く、窓の縁（上の前髪・横の髪）に触れない塊（瞳）を探して、
    囲みを瞳の真ん中に置き直す。アニメの絵では体の点の目が眉の高さにずれ、囲みが前髪と眉に掛かって、目の光の検品が目でない所を読み、
    光を置く直しが空振りした（768×1152 の本物の絵で約 30 画素上）。見つからない目は体の点の囲みのまま、見つからなかったとして返す
    （読めない目を読めたことにしない。検品と直しは前と同じ動きになる）。
    下へ広い窓・一番下の塊を採る・肌の明るさから決める暗さの境は、アニメの人物の顔（体の点が眉の高さにずれ、瞳が暗い）の決まりなので、
    person（人物の絵）のときだけ使う。人物でない絵（動物・空想の生き物）は、体の点の上下に同じ幅の窓で、窓の中ほどの明るさから決めた
    暗さの境で探し、体の点に一番近い塊を採る（_seek_near）。人物の決まりのままでは、狼の絵で白い口元を肌とみて青い毛まで暗い所にし、
    目は毛と一つながりで見つからず、目より下の鼻・口・毛の塊を目として返した（B-453）"""
    import numpy as np
    boxes = eye_boxes(points)
    if not boxes or image is None:
        return [(b, False) for b in boxes]
    (lx, ly), (rx, ry) = points["left_eye"][:2], points["right_eye"][:2]
    d = float(np.hypot(lx - rx, ly - ry))
    L = luminance(image)
    h, w = L.shape
    # 肌の明るさ: 両目の間から下（鼻の所）。体の点が眉の高さでも目の高さでも、ここは肌
    mx, my = (lx + rx) / 2.0, (ly + ry) / 2.0
    sx0, sx1 = int(max(0, mx - 0.2 * d)), int(min(w, mx + 0.2 * d))
    sy0, sy1 = int(max(0, my + 0.45 * d)), int(min(h, my + 0.9 * d))
    if d < 12 or sx1 - sx0 < 2 or sy1 - sy0 < 2:   # 小さすぎる顔では瞳の塊を読めない
        return [(b, False) for b in boxes]
    r = max(3, int(abs(lx - rx) * 0.3))
    if not person:
        out = []
        for (px, py), kbox in zip(((lx, ly), (rx, ry)), boxes):
            found = _seek_near(L, px, py, d, r, w, h)
            out.append((found or kbox, found is not None))
        return out
    skin = float(np.median(L[sy0:sy1, sx0:sx1]))
    out = []
    for (px, py), kbox in zip(((lx, ly), (rx, ry)), boxes):
        found = None
        # 体の点の目の幅が実際の目より狭い・広い絵では、この窓と大きさで瞳を見つけられず、目の光の検品が囲みの中の肌
        # （明るさ 234 前後）を目の光と読んで通し、光を置く直しも空振りした（本物の絵で片目 234・片目 163、6 回直して絵が変わらず）。
        # 片目でも見つからなければ、下で両目を一緒に広い窓で探し直す（_seek_pair）
        found = _seek_eye(L, px, py, d, r, skin, w, h)
        out.append((found or kbox, found is not None))
    if len(out) == 2 and not (out[0][1] and out[1][1]):
        pair = _seek_pair(L, (lx, ly), (rx, ry), d, skin, w, h)
        if pair is not None:
            out = [(b, True) for b in pair]
    return out


def _seek_pair(L, left, right, d, skin, w, h):
    """両目を 1 つの広い窓（両目の点の外へ目の距離の EYE_PAIR_PAD 倍）で一緒に探す。瞳らしい塊の中から、横に並んだ
    （縦のずれが横の離れの EYE_PAIR_TILT 倍以下）、大きさの近い（EYE_PAIR_SIZE 倍以内）2 つを、目の距離に一番近い離れで選ぶ。
    返すのは体の点の順（left, right）に合わせた 2 つの囲み。無ければ None"""
    import numpy as np
    (lx, ly), (rx, ry) = left, right
    pad = EYE_PAIR_PAD * d
    x0, x1 = int(max(0, min(lx, rx) - pad)), int(min(w, max(lx, rx) + pad))
    y0, y1 = int(max(0, min(ly, ry) - pad)), int(min(h, max(ly, ry) + pad * 1.5))
    if x1 - x0 < 12 or y1 - y0 < 12:
        return None
    blobs = []
    for size in (d * 0.7, d, d * 1.4):
        r = max(3, int(size * 0.3))
        for area, m in _eye_blobs(L, (x0, y0, x1, y1), skin * EYE_DARK, 6, max(2, int(round(2 * r * EYE_HAIR))),
                                  max(1, int(round(2 * r * EYE_OPEN))), sizes=(EYE_PUPIL_LEAST * size, EYE_PUPIL_MOST * size)):
            ys, xs = np.nonzero(m)
            blobs.append((area, (xs.min() + xs.max() + 1) / 2.0 + x0, (ys.min() + ys.max() + 1) / 2.0 + y0, r))
    best = None
    for i, a in enumerate(blobs):
        for b in blobs[i + 1:]:
            dx, dy = abs(a[1] - b[1]), abs(a[2] - b[2])
            if dx < 2 * max(a[3], b[3]) or dy > dx * EYE_PAIR_TILT:
                continue
            if max(a[0], b[0]) > EYE_PAIR_SIZE * min(a[0], b[0]):
                continue
            score = abs(dx - d) / d - 0.1 * min(a[0], b[0]) / max(1.0, d * d * 0.05)
            if best is None or score < best[0]:
                best = (score, a, b)
    if best is None:
        return None
    _s, a, b = best
    r = max(3, int(abs(a[1] - b[1]) * 0.3))
    boxes = []
    for _area, cx, cy, _r in (a, b):
        box = (int(round(cx - r)), int(round(cy - r)), int(round(cx + r)), int(round(cy + r)))
        box = (max(0, box[0]), max(0, box[1]), min(w, box[2]), min(h, box[3]))
        if _pupil(L, box, sure=True, person=True) is None:
            return None
        boxes.append(box)
    # 体の点の順にそろえる（left の点に近い方を先に）
    if (lx < rx) != (a[1] < b[1]):
        boxes.reverse()
    return boxes


def _brow_like(dark, blob):
    """塊（窓の中の型）のすぐ下、塊の高さの EYE_BROW_BELOW 倍までの塊の幅の中に、塊より多い暗い画素があるか（眉の下の目）。
    瞳の下は頬の肌で、下のまつげは細いので数が届かない"""
    import numpy as np
    ys, xs = np.nonzero(blob)
    top, bottom = int(ys.min()), int(ys.max()) + 1
    below = dark[bottom + 1:bottom + 1 + int(np.ceil((bottom - top) * EYE_BROW_BELOW)), int(xs.min()):int(xs.max()) + 1]
    return int(below.sum()) > int(blob.sum())


def _seek_near(L, px, py, d, r, w, h):
    """人物でない絵の目: 体の点の目（px, py）の上下左右に、上下は目の距離の EYE_SEEK_UP 倍、左右は EYE_SEEK_SIDE 倍の窓で瞳を探す。
    暗さの境は窓の中ほどの明るさ（中央の値）の EYE_DARK 倍。明るい瞳を暗い縁が囲んだ目（ring）も採り、体の点に一番近い塊の真ん中に
    半径 r の囲みを置く。体の点が囲みの外に出る塊は、目の横や下の模様・鼻とみて採らない（猫の絵で、目が縞と一つながりで塊にならず、
    目の下の涙の筋（体の点から目の距離の 0.33 倍下）を目として返した）。置いた囲みで _pupil（人物でない形）が瞳を見つけなければ
    次の塊を見る。無ければ None"""
    import numpy as np
    x0, x1 = int(max(0, px - EYE_SEEK_SIDE * d)), int(min(w, px + EYE_SEEK_SIDE * d))
    y0, y1 = int(max(0, py - EYE_SEEK_UP * d)), int(min(h, py + EYE_SEEK_UP * d))
    if x1 - x0 < 6 or y1 - y0 < 6:
        return None
    cands = _eye_blobs(L, (x0, y0, x1, y1), float(np.median(L[y0:y1, x0:x1])) * EYE_DARK, 6,
                       max(2, int(round(2 * r * EYE_HAIR))), max(1, int(round(2 * r * EYE_OPEN))),
                       sizes=(EYE_PUPIL_LEAST * d, EYE_PUPIL_MOST * d), ring=True)
    near = []
    for _area, m in cands:
        ys, xs = np.nonzero(m)
        cx, cy = (xs.min() + xs.max() + 1) / 2.0 + x0, (ys.min() + ys.max() + 1) / 2.0 + y0
        near.append((float(np.hypot(cx - px, cy - py)), cx, cy))
    for _dist, cx, cy in sorted(near):
        if abs(cx - px) > r or abs(cy - py) > r:
            continue
        box = (int(round(cx - r)), int(round(cy - r)), int(round(cx + r)), int(round(cy + r)))
        box = (max(0, box[0]), max(0, box[1]), min(w, box[2]), min(h, box[3]))
        if _pupil(L, box, sure=True) is not None:
            return box
    return None


def _seek_eye(L, px, py, d, r, skin, w, h):
    """体の点の目（px, py）の周りの窓で瞳を探し、瞳の真ん中に置いた半径 r の囲みを返す。無ければ None。
    d は窓と瞳の大きさを決める目の距離"""
    import numpy as np
    x0, x1 = int(max(0, px - EYE_SEEK_SIDE * d)), int(min(w, px + EYE_SEEK_SIDE * d))
    y0, y1 = int(max(0, py - EYE_SEEK_UP * d)), int(min(h, py + EYE_SEEK_DOWN * d + r))
    found = None
    if x1 - x0 >= 6 and y1 - y0 >= 6:
        cands = _eye_blobs(L, (x0, y0, x1, y1), skin * EYE_DARK, 6, max(2, int(round(2 * r * EYE_HAIR))),
                           max(1, int(round(2 * r * EYE_OPEN))), sizes=(EYE_PUPIL_LEAST * d, EYE_PUPIL_MOST * d), tall=True)
        # 大きい塊のうち、一番下にある物を目にする（前髪の切れ端は目より上にある）
        # 眉（すぐ下に目の暗い所がある塊）は外す。目の暗い所が瞳として採れない絵（瞳が太いまつげと一つながり）で、
        # 上の眉の塊だけが残り、そこを瞳とみて光の点を眉に置いた（剣士 832×1216。B-439）
        dark = L[y0:y1, x0:x1] < skin * EYE_DARK
        cands = [(a, m) for a, m in cands if not _brow_like(dark, m)]
        most = max((a for a, _m in cands), default=0)
        rows = []
        for area, m in cands:
            if area * 2 < most:
                continue
            ys, xs = np.nonzero(m)
            rows.append((int(ys.max()), (xs.min() + xs.max() + 1) / 2.0 + x0, (ys.min() + ys.max() + 1) / 2.0 + y0))
        for _bottom, cx, cy in sorted(rows, reverse=True):
            box = (int(round(cx - r)), int(round(cy - r)), int(round(cx + r)), int(round(cy + r)))
            box = (max(0, box[0]), max(0, box[1]), min(w, box[2]), min(h, box[3]))
            # 置き直した囲みで、検品と直しが使う瞳の探し方（_pupil）が瞳を見つけることを確かめる
            if _pupil(L, box, sure=True, person=True) is not None:
                found = box
                break
    return found


def eye_boxes_on(image, points: dict, person: bool = False) -> list[tuple[int, int, int, int]]:
    """絵の中の目に合わせた囲みだけ（eyes_on の囲み）。person は人物の絵か"""
    return [b for b, _found in eyes_on(image, points, person=person)]


def catchlights(image, points: dict, person: bool = False) -> dict:
    """目の光: 両目の瞳の中の一番明るい画素。囲みは絵の中の目に合わせて置き直す（eyes_on）。
    瞳が見つかった目は、瞳（と瞳が囲む所）の中だけを、白さ（RGB の一番小さい値）で見る。囲みの中の肌や白目の明るさも、
    瞳の色そのものの明るさ（橙や黄の瞳の下側は明るさが 200 を超える）も、目の光と数えない。
    瞳が見つからない目は、前と同じく体の点の囲みの中の一番明るい画素。found は目ごとの、瞳が見つかったか。person は人物の絵か"""
    lum = luminance(image)
    white = _whiteness(image)
    eyes = eyes_on(image, points, person=person)
    if not eyes:
        return {"readable": False}
    h, w = lum.shape
    best = []
    for (x0, y0, x1, y1), found in eyes:
        box = (max(0, x0), max(0, y0), min(w, x1), min(h, y1))
        part = lum[box[1]:box[3], box[0]:box[2]]
        blob = _pupil(lum, box, sure=True, person=person) if found else None
        if blob is not None:
            best.append(int(white[box[1]:box[3], box[0]:box[2]][_pupil_area(blob)].max()))
        else:
            best.append(int(part.max()) if part.size else 0)
    return {"readable": True, "eye_max": best, "boxes": [b for b, _f in eyes], "found": [f for _b, f in eyes]}


def add_catchlights(image, boxes, eye_sized: bool = False, sure: bool = False, person: bool = False):
    """目の光の直し: 目の囲みごとに、瞳（囲みの中の暗い塊。_pupil）の上側へ小さな白い光の点を柔らかく置く。
    前は目の囲みを模型で描き直し、直らないたびに強さを上げて囲みも広げたので、目と顔が描き替わって崩れた。
    点の外は 1 画素も変えない。もう光がある目（瞳の中に CATCHLIGHT 以上の画素がある）には足さない。
    sure は、囲みが絵の中の目に合わせて置き直した物（eyes_on が瞳を見つけた囲み）のとき。光があるかを囲みの全体で見ると、
    目に合った囲みでは肌や白目の明るさで「もう光がある」になり、いつも置かなかったので、sure では瞳の中だけで見る。
    瞳らしい塊が無い囲み（前髪・眉に掛かった囲み）には置かない。person は人物の絵か（sure の瞳の探し方を検品と同じにする）。
    返すのは (絵, 変えた画素の数)"""
    import numpy as np
    from PIL import Image
    from scipy import ndimage
    a = np.asarray(image.convert("RGB"), dtype=np.float32)
    L = a.mean(axis=2) if not sure else luminance(image)   # sure では検品（catchlights）と同じ明るさで瞳を探す
    h, w = L.shape
    hit_all = np.zeros((h, w), bool)
    for box in boxes or []:
        x0, y0, x1, y1 = (int(round(v)) for v in box[:4])
        x0, y0, x1, y1 = max(0, x0), max(0, y0), min(w, x1), min(h, y1)
        if x1 - x0 < 3 or y1 - y0 < 3:
            continue
        part = L[y0:y1, x0:x1]
        if not sure and part.max() >= CATCHLIGHT:
            continue
        if eye_sized:
            # 囲みが目そのものではなく顔の上半分のとき（動物・ロボットなど）。一番大きい暗い塊は髪や毛なので、
            # 目の大きさの塊（囲みの幅の 45% 以下、高さの 80% 以下）だけを大きい順に 2 つまで選ぶ。無ければ置かない
            lo = float(part.min())
            dark = part <= lo + (float(np.median(part)) - lo) * 0.5
            lab, n = ndimage.label(dark)
            if n == 0:
                continue
            sizes = np.asarray(ndimage.sum(dark, lab, index=np.arange(1, n + 1)))
            W, H = x1 - x0, y1 - y0
            ok = []
            for j, sl in enumerate(ndimage.find_objects(lab), 1):
                hh, ww = sl[0].stop - sl[0].start, sl[1].stop - sl[1].start
                if sizes[j - 1] >= 6 and ww <= W * 0.45 and hh <= H * 0.8:
                    ok.append((sizes[j - 1], j))
            for _s, k in sorted(ok, reverse=True)[:2]:
                hit_all |= _catch_dot(a, lab == k, (x0, y0, x1, y1))
            continue
        blob = _pupil(L, (x0, y0, x1, y1), sure=sure, person=person)
        if blob is None or (sure and a[y0:y1, x0:x1].min(axis=2)[_pupil_area(blob)].max() >= CATCHLIGHT):
            continue
        hit_all |= _catch_dot(a, blob, (x0, y0, x1, y1))
    return Image.fromarray(np.clip(a, 0, 255).astype("uint8")), int(hit_all.sum())


def _catch_dot(a, blob, box):
    """瞳の塊（囲みの中の座標）の上側に、小さな光の点を置く。変えた画素の型を返す。
    点の真ん中は、狙い（塊の枠の左上寄り）に一番近い、塊の縁から点の半径より内側の画素にする。塊の枠で決めた狙いのままだと、
    三日月の形の瞳では点が塊の縁や外（肌・白目）に掛かり、置いたあとの検品（瞳の中の一番明るい画素）が点を見つけられなかった。
    画素の真ん中に置くので、点の一番明るい所は必ず 250 になる"""
    import numpy as np
    from scipy import ndimage
    x0, y0, x1, y1 = box
    h, w = a.shape[:2]
    ys, xs = np.nonzero(blob)
    bh, bw = ys.max() - ys.min() + 1, xs.max() - xs.min() + 1
    ty = ys.min() + bh * 0.3
    tx = xs.min() + bw * 0.35
    r = max(1.0, min(bh, bw) * 0.12)
    depth = ndimage.distance_transform_edt(blob)
    deep = depth >= min(float(depth.max()), 1.3 * r + 1.0)   # 点の全体が塊の中に収まる所。そこまで深い所が無い細い塊では、一番深い所
    dy, dx = np.nonzero(deep)
    k = int(np.argmin((dy - ty) ** 2 + (dx - tx) ** 2))
    cy, cx = y0 + int(dy[k]), x0 + int(dx[k])
    yy, xx = np.ogrid[:h, :w]
    dot = np.clip(1.3 - np.sqrt(((yy - cy) / r) ** 2 + ((xx - cx) / r) ** 2), 0, 1)
    dot[:y0], dot[y1:], dot[:, :x0], dot[:, x1:] = 0, 0, 0, 0
    m = dot > 0
    light = _catch_color(a[y0:y1, x0:x1][blob])
    a[m] = a[m] + (light - a[m]) * dot[m][..., None]
    return m


CATCH_TINT = 50.0   # _catch_color: 目の光の一番暗い色と一番明るい色の差（瞳の色を帯びさせる幅。CATCHLIGHT との差より小さい。私の推測）


def _catch_color(iris):
    """目の光の点の色（RGB の配列）。瞳の色（iris は瞳の画素）の向きを帯びた明るい光にし、一番明るい色を 255、一番暗い色を
    255 − CATCH_TINT にする（白さ = 一番暗い色は CATCHLIGHT より上なので、目の光の検品はそのまま見つける）。
    前は 3 色とも 250 の灰色の白を置いたので、瞳の暗い色の中に紙の白の点が抜けて見えた（剣士の manga で、
    描き終わりの白い点 832×1216 で 30 画素、228×280 で 1〜2 画素。B-438）。瞳に色の向きが無い（灰色の瞳）ときは、前と同じ 250 の白にする"""
    import numpy as np
    c = np.median(iris.reshape(-1, 3), axis=0) if iris.size else np.zeros(3, np.float32)
    tint = c - c.min()
    if float(tint.max()) < 8.0:
        return np.full(3, 250.0, np.float32)
    return (255.0 - (1.0 - tint / tint.max()) * CATCH_TINT).astype(np.float32)


def shrink_view(image) -> dict:
    """縮めて見る: 1/8 に縮め、人物と紙の明るさの差（主役が目立つか）"""
    from PIL import Image
    small = image.resize((max(8, image.width // SHRINK), max(8, image.height // SHRINK)), Image.BOX)
    m = silhouette(small)
    lum = luminance(small)
    if m.sum() < 4 or (~m).sum() < 4:
        return {"readable": False}
    return {"readable": True, "contrast": round(abs(float(lum[m].mean() - lum[~m].mean())), 1)}


PROMINENCE_DARK = 0.82   # 主役を際立たせる直し: 主役の画素の明るさをこの倍率にする（私の推測）


def prominence_fix(image, dark: float = PROMINENCE_DARK):
    """主役を際立たせる（「縮めると主役が目立たない」の直し）。主役（紙でない所）の画素だけを
    少し暗くし、紙との明るさの差を付ける。新しい物は描かない決まった操作。
    検証 #44 では模型の全体描き直しが 2 回とも差 0.0（絵が変わらない）で終わり、直しが無かった。
    返す: (絵, 変えた画素があったか)"""
    import numpy as np
    from PIL import Image
    m = silhouette(image)
    if m.sum() < 50:
        return image, False
    a = np.asarray(image.convert("RGB"), dtype=np.float32)
    b = a.copy()
    b[m] = np.clip(b[m] * dark, 0, 255)
    hit = bool((np.abs(b - a).max(axis=2)[m] >= 1).any())
    return (Image.fromarray(b.astype("uint8")), hit) if hit else (image, False)


COLOR_SAT = 50            # 色が付いた画素とする彩度の下限（HSV の S、0〜255。私の推測）
COLOR_SHARE_LEAST = 0.25  # 主役のうち色の付いた所がこの割合未満なら、色が付いていない（私の推測）


PAPER_EDGE_LEAST = 0.75   # 絵の縁の帯のうち、紙の色のままの所がこの割合に届かなければ、背景は塗ってある（私の推測）


def colored_subject(image):
    """色の付き具合を測る主役の形（真偽の配列）。取れなければ None。
    紙との差で取った形（silhouette）は、白い紙に描いた絵の物差し。背景を塗った絵では背景まで主役に入る
    （本物の模型で描いた下塗りで、四隅の暗い灰色のぼかした背景が絵の 71% を「主役」にし、色の付いた絵の
    色の付いた所を 0.228 と読んだ。部位分けの人物の形で測ると 0.755）。
    - 紙に描いた絵（絵の縁がほとんど紙の色のまま）: 紙でない所。部位分けが人物を読めたら、そのうち人物の所だけ
    - 背景を塗った絵: 部位分けが読んだ人物の所。白く描いた物（白い服・靴下）は、紙に描いた絵で紙と同じに
      外れるのと同じく外す。部位分けが無ければ主役を取れない（測れなかったことを測れたことにしない）"""
    import numpy as np
    m = silhouette(image)
    k = max(2, min(m.shape) // 20)
    edge = np.ones(m.shape, dtype=bool)
    edge[k:-k, k:-k] = False
    painted = float((~m[edge]).mean()) < PAPER_EDGE_LEAST
    p = parts(image)
    who = None if p is None else np.asarray(p) != 0
    if who is not None and who.shape == m.shape:
        if painted:
            white = np.sqrt(((_np(image).astype(np.float32) - 255.0) ** 2).sum(axis=2)) <= BG_DIFF
            pick = who & ~white
        else:
            pick = m & who
        if int(pick.sum()) >= 50:
            return pick
    if painted:
        return None
    return m if m.sum() >= 50 else None


def colored_share(image):
    """主役のうち、色の付いた画素（彩度 COLOR_SAT 以上）の割合。主役の形は colored_subject。
    主役が読めなければ None。下塗りの検品は色の数・斑点・塗り残しだけ見ていて、
    灰色の線に 1 色だけ乗った絵（検証 #44 の最終絵: 0.07）を通していた"""
    import numpy as np
    m = colored_subject(image)
    if m is None:
        return None
    sat = np.asarray(image.convert("RGB").convert("HSV"), dtype=np.float32)[..., 1]
    return round(float((sat[m] >= COLOR_SAT).mean()), 3)


SATURATE_GAIN = 1.6   # 色を濃くする直し: 主役の彩度をこの倍率にする（私の推測）


def saturate_subject(image, gain: float = SATURATE_GAIN):
    """色を濃くする（「色が付いていない」の最初の直し）。主役の画素の彩度だけを上げる。
    色相の無い灰色には色を付けられないので、それで足りなければ次の手（服・髪・持ち物の
    描き直し）に進む。返す: (絵, 変えた画素があったか)"""
    import numpy as np
    from PIL import Image
    m = silhouette(image)
    if m.sum() < 50:
        return image, False
    hsv = np.asarray(image.convert("RGB").convert("HSV"), dtype=np.float32)
    s = hsv[..., 1]
    target = np.where(m & (s >= 8), np.clip(s * gain, 0, 255), s)
    hit = bool((np.abs(target - s) >= 1).any())
    if not hit:
        return image, False
    hsv[..., 1] = target
    return Image.fromarray(hsv.astype("uint8"), "HSV").convert("RGB"), True


def flip_view(image, box) -> dict:
    """反転して見る: 顔の囲みを左右に反転して重ね、差の平均（0〜1）。人は反転すると片側に寄った歪みに気づく"""
    import numpy as np
    from PIL import ImageOps
    if not box:
        return {"readable": False}
    x0, y0, x1, y1 = (int(v) for v in box)
    if x1 - x0 < 8 or y1 - y0 < 8:
        return {"readable": False}
    face = image.convert("L").crop((x0, y0, x1, y1))
    a = np.asarray(face, dtype=np.float32)
    b = np.asarray(ImageOps.mirror(face), dtype=np.float32)
    return {"readable": True, "asym": round(float(np.abs(a - b).mean()) / 255, 3)}


FLIP_TARGET = 0.9   # 反転の直しで寄せる先: 物差しの線（FLIP_MOST）のこの割合まで下げる。線の際で止めると、測り直しの丸めで線を越えて戻る（私の推測）


def _box_weight(size, box, feather):
    """囲みの中を 1、外を 0、縁を feather 画素でなめらかに落とした重み（h, w）"""
    import numpy as np
    from scipy import ndimage
    w, h = size
    x0, y0, x1, y1 = (int(round(v)) for v in box)
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(w, x1), min(h, y1)
    m = np.zeros((h, w), np.float32)
    if x1 <= x0 or y1 <= y0:
        return m
    m[y0:y1, x0:x1] = 1.0
    if feather > 0:
        inner = ndimage.binary_erosion(m > 0, iterations=feather)
        dist = ndimage.distance_transform_edt(~inner)
        m = np.where(m > 0, np.clip(1.0 - dist / (feather + 1), 0.0, 1.0), 0.0).astype(np.float32)
        m[inner] = 1.0
    return m


REF_FAR = 8.0   # 手本へ戻す囲みの縁で、手本との差（色の 1 成分）がこれより大きい画素は崩れとして戻しきる。これ以下の差は継ぎ目が見えない（私の推測）


FOLLOW_LEAST = 0.95   # 線がなぞった元の線のままとみる割合。清書の太い線で 0.96 以上、模型が形を変えた線画の手で 0.94 以下（832×1216）
FOLLOW_REACH = 0.006   # 同じ線とみるずれ（短い辺に対する割合。832 で 5 画素。G ペンで太った線の縁まで入る）


def follows_lines(image, trace, box) -> bool:
    """囲みの中の線が、なぞった元の線（trace）のままか。足した線も消えた線も、離れた物として数える"""
    import numpy as np
    from scipy.ndimage import distance_transform_edt
    x0, y0, x1, y1 = max(0, int(box[0])), max(0, int(box[1])), int(box[2]), int(box[3])
    now, was = ((np.asarray(im.convert("L"))[y0:y1, x0:x1] < 128) for im in (image, trace))
    if not now.any() or not was.any():
        return False
    reach = max(2.0, min(image.size) * FOLLOW_REACH)
    return bool((distance_transform_edt(~was)[now] <= reach).mean() >= FOLLOW_LEAST
                and (distance_transform_edt(~now)[was] <= reach).mean() >= FOLLOW_LEAST)


def restore_boxes_from_reference(image, reference, boxes, keep_lines=True):
    """囲みの中を手本（土台の絵）の画素に戻す。縁は数画素でなめらかにつなぐ。囲みの外は 1 画素も変えない。
    返すのは (絵, 変えた画素の数)。手本の大きさが違えば合わせる。
    keep_lines=False は手本も線の絵のとき（清書の囲みを線画の形へ戻す）。今の絵の線も手本の線へ置き換える（6 本目の指の線を残さない）"""
    import numpy as np
    from PIL import Image
    if reference is None or not boxes:
        return image, 0
    ref = reference.convert("RGB")
    if ref.size != image.size:
        ref = ref.resize(image.size, Image.Resampling.LANCZOS)
    cur = np.asarray(image.convert("RGB"), np.float32)
    r = np.asarray(ref, np.float32)
    feather = max(1, round(min(image.size) * 0.01))
    weight = np.zeros(cur.shape[:2], np.float32)
    for b in boxes:
        weight = np.maximum(weight, _box_weight(image.size, b, feather))
    # 今の絵の線（明るさ 80 未満）は手本へ戻しても薄めない。手本（土台の絵）には線画・清書の線が無いので、そのまま戻すと
    # 囲みの中の線が消え、工程の出口の見張りが「線画の線が消えた」として出力ごと採らず、同じ直しを繰り返した（B-412）
    if keep_lines:
        line = (cur @ np.array([0.299, 0.587, 0.114], np.float32) < 80)[..., None]
        r = np.where(line, np.minimum(cur, r), r)
    # 囲みの縁のなめらかなつなぎは、手本とほとんど同じ画素だけに掛ける。手本から大きく離れた画素（崩れそのもの）は縁でも
    # 手本へ戻しきる。前は縁の 1 画素の輪を半分しか戻さず、崩れの差が 70 → 19 にしか下がらないで検品に崩れが残った
    far = (np.abs(r - cur).max(axis=2) > REF_FAR) & (weight > 0)
    weight = np.where(far, 1.0, weight)
    out = np.clip(np.rint(cur + weight[..., None] * (r - cur)), 0, 255).astype(np.uint8)
    changed = int((out != cur.astype(np.uint8)).any(axis=2).sum())
    return (Image.fromarray(out, "RGB") if changed else image), changed


def symmetrize_face(image, box, most=FLIP_MOST):
    """反転して見るの崩れを直す。顔の囲みの中を、反転した顔との平均へ寄せる。寄せる強さは、測り直した差が
    most × FLIP_TARGET 以下になる一番小さい値を選ぶ（寄せすぎて顔を左右同じにしない）。囲みの外は変えない。
    返すのは (絵, 変えた画素の数, 直した後の差)。読めない囲みは (絵, 0, None)"""
    import numpy as np
    from PIL import Image
    before = flip_view(image, box)
    if not before.get("readable"):
        return image, 0, None
    target = most * FLIP_TARGET
    if before["asym"] <= target:
        return image, 0, before["asym"]
    x0, y0, x1, y1 = (int(v) for v in box)
    w, h = image.size
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(w, x1), min(h, y1)
    cur = np.asarray(image.convert("RGB"), np.float32)
    face = cur[y0:y1, x0:x1]
    mirror = face[:, ::-1]
    # 囲みの縁で段が出ないよう、縁の数画素だけ寄せる量を落とす。落とした分だけ差が残るので、強さは測り直して決める
    feather = max(1, round(min(x1 - x0, y1 - y0) * 0.08))
    wgt = _box_weight((x1 - x0, y1 - y0), (0, 0, x1 - x0, y1 - y0), feather)[..., None]
    # 線（明るさ 80 未満）は薄めない。平均へ寄せると顔の線が半分の濃さになり、工程の出口の見張りが「線画の線が消えた」として
    # 仕上げの出力ごと採らず、仕上げへ戻って同じ直しを繰り返した（B-412）。線の画素は、左右の濃い方へ寄せる（線は消さずにそろえる）
    lum = face @ np.array([0.299, 0.587, 0.114], np.float32)
    line = ((lum < 80) | (lum[:, ::-1] < 80))[..., None]
    toward = np.where(line, np.minimum(face, mirror), (face + mirror) / 2)

    def make(strength, weight):
        out = cur.copy()
        out[y0:y1, x0:x1] = face + weight * strength * (toward - face)
        cand = Image.fromarray(np.clip(np.rint(out), 0, 255).astype(np.uint8), "RGB")
        return cand, flip_view(cand, box)["asym"]

    best = make(1.0, wgt)
    if best[1] > target:
        wgt = np.ones_like(wgt)   # 縁を落とすと線まで下がらない顔は、囲みの全体で寄せる
        best = make(1.0, wgt)
    lo, hi = 0.0, 1.0
    for _ in range(12):   # 強さの二分探索。強さ 1 は差 0 の顔なので、線より下がる一番小さい強さが必ずこの間にある
        mid = (lo + hi) / 2
        cand = make(mid, wgt)
        if cand[1] <= target:
            best, hi = cand, mid
        else:
            lo = mid
    cand, got = best
    changed = int((np.asarray(cand) != cur.astype(np.uint8)).any(axis=2).sum())
    return cand, changed, got


def face_box(points: dict):
    """体の点から顔の囲み（目・耳・鼻）"""
    keys = [k for k in ("nose", "left_eye", "right_eye", "left_ear", "right_ear") if k in points]
    if len(keys) < 3:
        return None
    xs = [points[k][0] for k in keys]
    ys = [points[k][1] for k in keys]
    r = max(max(xs) - min(xs), 8) * 0.8
    cx, cy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
    return (cx - r, cy - r * 1.1, cx + r, cy + r * 1.2)


@figure_part("phase_tools.wear_mask")
def wear_mask(image, protect_boxes=()):
    """服・髪・持ち物の工程で描いてよい所（L の絵）。部位分けがあれば髪・服・持ち物、無ければ人物の全体。顔・手の囲みは除く"""
    import numpy as np
    from PIL import Image, ImageDraw
    p = parts(image)
    if p is not None:
        m = np.isin(p, list(HAIR | WEAR))
    else:
        m = subject_mask(image)   # 白い服も描いてよい所に入れる（紙との差だけで取ると白い服の所が外れる）
    m = _dilate(m, 3)
    mask = Image.fromarray((m * 255).astype("uint8"))
    d = ImageDraw.Draw(mask)
    for b in protect_boxes:
        d.rectangle([int(v) for v in b], fill=0)
    return mask, p is not None


# 描き重ねの崩れ（霞み・枠・色褪せ）。phase-bench（Animagine XL 4.0、5 工程の版）の線画の工程で、T2I-Adapter で構図の絵に沿って
# 描き直すと、黒が浮いて全体が白く霞み（暗い方から 5% の明るさ 84 → 120）、四辺に額縁のような枠が出て（縁と内側の差 17 → 45）、
# そのあとの工程も引き継いだ。描き重ねたら、前の工程の絵の色と明るさに合わせ、枠は前の絵の縁に戻し、それでも外れたら前の絵を使う
HAZE_MOST = 15        # 暗い方から 5% の明るさが、前の絵よりこれだけ浮いたら霞んでいる
FRAME_MOST = 10       # 縁の帯と内側の帯の明るさの差が、前の絵よりこれだけ大きくなったら枠が出ている
FADE_MOST = 0.75      # 彩度の平均が前の絵のこの割合を下回ったら色が褪せている
FLAT_MOST = 0.75      # 明るさのばらつきが前の絵のこの割合を下回ったら、ぼやけて平たくなっている


def ink_share(image) -> float:
    """濃い線の割合（明るさ 80 未満の画素の割合）。

    tone() の dark は暗い方から 5% の明るさを見るので、絵の 2〜3% しかない
    細い線が薄くなっても数字が動かない（検証 45696035067 の線画で、濃い線が
    3.2% → 0.5% に落ちたのに tone は異常なしだった）。線の薄れは、この割合で見る。
    """
    import numpy as np
    lum = luminance(image)
    return float((lum < 80).mean())


def tone(image) -> dict:
    """霞み・枠・色褪せを見る数字: 暗い方から 5% の明るさ（dark）、彩度の平均（sat）、縁の帯と内側の帯の明るさの差（frame）"""
    import numpy as np
    lum = luminance(image)
    sat = np.asarray(image.convert("RGB").convert("HSV"), dtype=np.float32)[..., 1]
    h, w = lum.shape
    b = max(4, min(h, w) // 40)
    border = np.concatenate([lum[:b].ravel(), lum[-b:].ravel(), lum[:, :b].ravel(), lum[:, -b:].ravel()])
    inner = np.concatenate([lum[b:3 * b].ravel(), lum[-3 * b:-b].ravel(), lum[:, b:3 * b].ravel(), lum[:, -3 * b:-b].ravel()])
    return {"dark": round(float(np.percentile(lum, 5)), 1), "contrast": round(float(lum.std()), 1), "lum": round(float(lum.mean()), 1), "sat": round(float(sat.mean()), 1),
            "frame": round(float(abs(border.mean() - inner.mean())), 1), "band": b}


def tone_flaws(now: dict, ref: dict) -> list[str]:
    out = []
    if now["dark"] - ref["dark"] > HAZE_MOST:
        out.append(f"白く霞んでいる（暗い所 {ref['dark']} → {now['dark']}）")
    if now["frame"] - ref["frame"] > FRAME_MOST:
        out.append(f"四辺に枠が出ている（縁の差 {ref['frame']} → {now['frame']}）")
    if now.get("contrast") is not None and ref.get("contrast") and now["contrast"] < ref["contrast"] * FLAT_MOST:
        out.append(f"ぼやけて平たい（明るさのばらつき {ref['contrast']} → {now['contrast']}）")
    if ref["sat"] > 8 and now["sat"] < ref["sat"] * FADE_MOST:
        out.append(f"色が褪せている（彩度 {ref['sat']} → {now['sat']}）")
    return out


def match_colors(image, ref):
    """色合わせ: 描き重ねた絵の明るさ（輝度）を、前の工程の絵の範囲（暗い方 2% と明るい方 98%）に線形で合わせ、色の差（彩度）は
    明るさを広げた分だけ広げて、狭めない。R・G・B を別々に合わせる形は、白い背景で 3 色の範囲が 255 にそろい、色が灰色に寄った
    （phase-bench の下描きで彩度 20.4 → 12.9）。分布をそのまま写す形（分位の対応）は、平らな背景に色の粒を出したので使わない"""
    import numpy as np
    from PIL import Image
    a = np.asarray(image.convert("RGB"), dtype=np.float32)
    r = np.asarray(ref.convert("RGB").resize(image.size), dtype=np.float32)
    wts = np.array([0.299, 0.587, 0.114], np.float32)
    y, yr = a @ wts, r @ wts
    lo, hi = np.percentile(y, [2, 98])
    rlo, rhi = np.percentile(yr, [2, 98])
    scale = min(max((rhi - rlo) / max(hi - lo, 1.0), 0.5), 2.5)
    y2 = (y - lo) * scale + rlo
    out = y2[..., None] + (a - y[..., None]) * max(scale, 1.0)
    return Image.fromarray(np.clip(out, 0, 255).astype("uint8"))


def restore_border(image, ref, band: int):
    """縁の帯を前の絵に戻す（内側へ帯の幅でぼかしてつなぐ）"""
    from PIL import Image, ImageDraw, ImageFilter
    w, h = image.size
    m = Image.new("L", (w, h), 255)
    if w - 1 - band * 2 >= band * 2 and h - 1 - band * 2 >= band * 2:   # 帯が絵より太いときは全部が縁（内側の四角を描くと落ちた）
        ImageDraw.Draw(m).rectangle([band * 2, band * 2, w - 1 - band * 2, h - 1 - band * 2], fill=0)
    m = m.filter(ImageFilter.GaussianBlur(band))
    return Image.composite(ref.convert("RGB").resize((w, h)), image.convert("RGB"), m)


def _fix_dark_level(out, ref):
    """霞み（暗い所が浮いた）を直す。暗い所の明るさ（5%点）を、検品の上限（前の絵 + HAZE_MOST）ぎりぎりまで暗くする。
    前の絵の暗さまで完全に戻すと、中間の色まで暗くなりすぎた。描き重ねの内容（新しく描いた物）は残し、浮いた暗い所だけ暗くする。
    明るい所は変えない"""
    import numpy as np
    from PIL import Image
    a = np.asarray(out.convert("RGB"), dtype=np.float32)
    r = np.asarray(ref.convert("RGB"), dtype=np.float32)
    w = np.array([0.299, 0.587, 0.114], np.float32)
    ya, yr = a @ w, r @ w
    da, dr = float(np.percentile(ya, 5)), float(np.percentile(yr, 5))
    target = dr + HAZE_MOST - 1.0   # 検品を通るぎりぎりの暗さ（完全に戻さず、直す分を最小にする）
    if da <= target or da <= 0:
        return out
    ratio = target / da
    # 暗い所だけ暗くする（5%点で 1、5%点の 2 倍で 0）。明るい所・中間の色は変えない
    t = np.clip((2 * da - ya) / da, 0, 1)
    scale = 1.0 - t * (1.0 - ratio)
    lum_new = ya * scale
    factor = np.where(ya > 1, lum_new / np.maximum(ya, 1), 1.0)
    return Image.fromarray(np.clip(a * factor[..., None], 0, 255).astype("uint8"))


def guard(image, ref, mask=None) -> tuple:
    """描き重ねたあとの守り。描き重ねた絵に霞み・枠・色褪せが無ければ、そのまま使う（合わせない）。
    あれば色合わせ → 枠が出ていれば縁を戻す → それでも残れば前の絵を使う。崩れの無い絵にも色合わせを掛けていた間は、
    合わせで色が褪せ、描き重ねを捨てていた（phase-bench、種 7）。
    霞みだけが残ったときは、暗い所を暗くして直し、描き重ねの内容を残す。直らなければ前の絵を使う。
    mask（L）を渡したときは、その中だけを合わせ、外は前の絵のまま（囲みの外は 1 画素も変えない）。返すのは (絵, 記録)"""
    from PIL import Image
    ref = ref.convert("RGB").resize(image.size)
    image = image.convert("RGB")
    t_ref, t_raw = tone(ref), tone(image)
    raw_flaws = tone_flaws(t_raw, t_ref)
    out = image
    if raw_flaws:
        out = match_colors(image, ref)
        if tone(out)["frame"] - t_ref["frame"] > FRAME_MOST:
            out = restore_border(out, ref, t_ref["band"])
    if mask is not None:
        out = Image.composite(out, ref, mask.convert("L").resize(image.size))
    t_out = tone(out)
    left = tone_flaws(t_out, t_ref)
    dehazed = False
    if left and any("霞ん" in f for f in left):
        fixed = _fix_dark_level(out, ref)
        t_fixed = tone(fixed)
        left_fixed = tone_flaws(t_fixed, t_ref)
        if len(left_fixed) < len(left):
            out, t_out, left = fixed, t_fixed, left_fixed
            dehazed = True
    rec = {"ref": t_ref, "raw": t_raw, "out": t_out, "raw_flaws": raw_flaws, "matched": bool(raw_flaws), "left": left,
           "kept_ref": bool(left), "dehazed": dehazed}
    return (ref if left else out), rec


# 風景と車・物の検品（水の光・葉のつや・左右対称・遠近の収束）
WATER_LIGHT_LEAST = 20    # 水の明るさの広がり（95%点-50%点）がこれ未満なら、水に光が無い（光あり 148、光なし 0。私の推測）
LEAF_GLOSS_LEAST = 20     # 葉の明るさの広がりがこれ未満なら、葉につやが無い（つやあり 123、つやなし 0。私の推測）
SYMMETRY_IOU_LEAST = 0.6  # シルエットの鏡像との重なりがこれ未満なら、左右対称でない（対称 1.0、非対称 0.43。私の推測）
VANISH_ANGLE_LEAST = 10.0  # 遠近の線の角度の差がこれ未満なら、線が平行で収束が無い（収束する道 52 度。私の推測）


def water_mask(image):
    """水の所（青い画素）。下半分だけを見る（上の空の青を水としない）"""
    import numpy as np
    a = np.asarray(image.convert("RGB"), dtype=np.float32)
    h, w = a.shape[:2]
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    blue = (b > r + 10) & (b > g + 5)
    lower = np.zeros((h, w), bool)
    lower[h // 2:, :] = True
    return blue & lower


def leaf_mask(image):
    """葉の所（緑の画素）"""
    import numpy as np
    a = np.asarray(image.convert("RGB"), dtype=np.float32)
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    return (g > r + 10) & (g > b + 10)


def _highlight_spread(image, mask):
    """色の面の明るさの広がり（95%点 - 50%点）。光・つやがあれば明るい所ができ、広がりが大きくなる。
    面が無ければ None"""
    import numpy as np
    if mask.sum() < 50:
        return None
    L = luminance(image)[mask]
    return round(float(np.percentile(L, 95) - np.percentile(L, 50)), 1)


def water_light(image) -> dict:
    """水の光: 水の所の明るさの広がり。水が少なければ読めない。返すのは {"readable", "spread", "share", "box"}。
    青い服（縦に細い）を水としないため、水は横に広い帯でなければならない（下半分のどこかの行で、幅の半分以上を水が占める）"""
    import numpy as np
    m = water_mask(image)
    h, w = m.shape
    if m.sum() < h * w * 0.02:
        return {"readable": False}
    row_share = m[h // 2:, :].mean(axis=1)   # 下半分の各行で、水が幅のどれだけを占めるか
    if row_share.max() < 0.5:
        return {"readable": False}   # 横に広い帯が無い。青い服などの細い物
    spread = _highlight_spread(image, m)
    ys, xs = np.nonzero(m)
    box = (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)
    return {"readable": True, "spread": spread, "share": round(float(m.mean()), 3), "box": box}


def leaf_gloss(image) -> dict:
    """葉のつや: 葉の所の明るさの広がり。葉が少なければ読めない。返すのは {"readable", "spread", "share", "box"}"""
    import numpy as np
    m = leaf_mask(image)
    h, w = m.shape
    if m.sum() < h * w * 0.02:
        return {"readable": False}
    spread = _highlight_spread(image, m)
    ys, xs = np.nonzero(m)
    box = (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)
    return {"readable": True, "spread": spread, "share": round(float(m.mean()), 3), "box": box}


def _soft_light(a, alpha, amount):
    """明るさを柔らかく足す（スクリーンに近い足し方）。alpha は 0〜1 の重み。白へ寄せるだけで色相は変えない。
    前は画素を一律に 1.6〜1.8 倍していて、縁の硬い帯や格子の点になり、色も飛んで絵を壊した"""
    import numpy as np
    k = (np.clip(alpha, 0, 1) * amount)[..., None]
    return a + (255.0 - a) * k


def _blur_field(m, sigma):
    import numpy as np
    from scipy import ndimage
    return ndimage.gaussian_filter(m.astype(np.float32), sigma)


def shine_water(image):
    """水の光の直し: 水の所に、光の筋を柔らかく足す。水の真ん中の筋を横にぼかし、地平線（水の上の端）で一番明るく、
    下へ行くほど薄くする（光の反射は地平線で強い）。水の外（空・服・人）は 1 画素も変えない。返すのは (絵, 変えた画素の数)"""
    import numpy as np
    from PIL import Image
    a = np.asarray(image.convert("RGB"), dtype=np.float32)
    m = water_mask(image)
    if m.sum() < 50:
        return image, 0
    h, w = m.shape
    if m[h // 2:, :].mean(axis=1).max() < 0.5:
        return image, 0   # 横に広い帯が無い。青い服などの細い物には光を付けない
    ys, xs = np.nonzero(m)
    y0, y1 = int(ys.min()), int(ys.max())
    x0, x1 = int(xs.min()), int(xs.max())
    cx = (x0 + x1) / 2.0
    half = max(3.0, (x1 - x0) / 10.0)
    yy, xx = np.mgrid[0:h, 0:w]
    across = np.exp(-((xx - cx) / half) ** 2)   # 筋の中心で 1、横へ滑らかに 0 へ
    depth = np.clip((yy - y0) / max(y1 - y0, 1), 0, 1)
    alpha = across * (1.0 - 0.7 * depth) * _blur_field(m, 3.0) * m   # 水の縁はぼかして段を付けない
    out = _soft_light(a, alpha, 0.45)
    hit = alpha > 0.02
    a[hit] = out[hit]
    return Image.fromarray(np.clip(a, 0, 255).astype("uint8")), int(hit.sum())


def shine_leaf(image):
    """葉のつやの直し: 葉の塊ごとに、上側（光の来る側）へ柔らかいつやを足す。前は座標で決めた格子の点を一律に明るくしていて、
    葉に機械の模様が出て絵を壊した。塊の上から半ばへ滑らかに薄れる重みにし、葉の外は 1 画素も変えない。返すのは (絵, 変えた画素の数)"""
    import numpy as np
    from PIL import Image
    from scipy import ndimage
    a = np.asarray(image.convert("RGB"), dtype=np.float32)
    m = leaf_mask(image)
    if m.sum() < 50:
        return image, 0
    lab, n = ndimage.label(m)
    if n == 0:
        return image, 0
    yy = np.mgrid[0:m.shape[0], 0:m.shape[1]][0]
    top = ndimage.minimum(yy, lab, index=np.arange(1, n + 1))
    bot = ndimage.maximum(yy, lab, index=np.arange(1, n + 1))
    t = np.concatenate([[0.0], np.asarray(top, np.float32)])[lab]
    b = np.concatenate([[1.0], np.asarray(bot, np.float32)])[lab]
    pos = np.clip((yy - t) / np.maximum(b - t, 1.0), 0, 1)   # 塊の中の高さ（0=上、1=下）
    fade = np.clip(1.0 - pos / 0.5, 0, 1) ** 2   # 塊の上で一番強く、半ばまでに滑らかに 0 へ（段を作らない）
    sigma = max(3.0, min(m.shape) / 40.0)   # 葉の縁にも段を付けない
    alpha = fade * _blur_field(m, sigma) * m
    out = _soft_light(a, alpha, 0.4)
    hit = alpha > 0.02
    a[hit] = out[hit]
    return Image.fromarray(np.clip(a, 0, 255).astype("uint8")), int(hit.sum())


def mirror_symmetry(image) -> dict:
    """左右対称: シルエットの鏡像との重なり（IoU）。絵の真ん中を軸に反転し、重なる割合を測る。
    絵の真ん中を軸にするのは、構図は主役を真ん中に置くため。シルエット自身の真ん中を軸にすると、
    片側が潰れた絵でも潰れた形の真ん中で反転して対称に見えてしまう。
    シルエットが無ければ読めない。返すのは {"readable", "iou"}"""
    import numpy as np
    m = silhouette(image)
    if m.sum() < 50:
        return {"readable": False}
    h, w = m.shape
    cx = w / 2
    cols = np.arange(w)
    mx = np.round(2 * cx - cols).astype(int)
    ok = (mx >= 0) & (mx < w)
    mirrored = np.zeros_like(m)
    mirrored[:, ok] = m[:, mx[ok]]
    inter = float((m & mirrored).sum())
    union = float((m | mirrored).sum())
    iou = round(inter / union, 3) if union else 0.0
    return {"readable": True, "iou": iou}


def mirror_fix(image):
    """左右対称の直し: シルエットの画素の多い方（より完全な方）を、少ない方に鏡写しする。軸は絵の真ん中
    （構図は主役を真ん中に置く。検品の mirror_symmetry と同じ軸にする）。
    鏡像の所は鏡像の色、鏡像に物が無くてこちらに物がある所は紙の色にする（片側だけの出っ張りを消す）。
    返すのは (絵, 変えた画素の数)"""
    import numpy as np
    from PIL import Image
    a = np.asarray(image.convert("RGB")).copy()
    m = silhouette(image)
    if m.sum() < 50:
        return image, 0
    h, w = m.shape
    cx = w / 2
    paper = np.array(paper_color(image), dtype=np.uint8)
    left_n = int(m[:, :int(cx)].sum())
    right_n = int(m[:, int(np.ceil(cx)):].sum())
    cols = np.arange(w)
    mx = np.round(2 * cx - cols).astype(int)
    ok = (mx >= 0) & (mx < w)
    mirrored = np.zeros_like(a)
    mirrored[:, ok] = a[:, mx[ok]]
    mirrored_m = np.zeros_like(m)
    mirrored_m[:, ok] = m[:, mx[ok]]
    out = a.copy()
    if left_n >= right_n:
        target = (cols > cx)[None, :] & (mirrored_m | m)   # 左を右に写す
    else:
        target = (cols < cx)[None, :] & (mirrored_m | m)   # 右を左に写す
    use_mirror = target & mirrored_m
    use_paper = target & ~mirrored_m
    out[use_mirror] = mirrored[use_mirror]
    out[use_paper] = paper
    return Image.fromarray(out), int(target.sum())


def _hough_lines(image, max_lines=8):
    """ハフ変換で長い直線を拾う。返すのは [(法線の角度(度), 距離, 強さ)]。強い順。
    勾配の方向から法線を絞って投票する（全部の角度に投票するより速い）"""
    import numpy as np
    from scipy import ndimage
    L = luminance(image)
    h, w = L.shape
    gx = ndimage.sobel(L, axis=1)
    gy = ndimage.sobel(L, axis=0)
    mag = np.hypot(gx, gy)
    thr = np.percentile(mag, 90)
    ys, xs = np.nonzero(mag > thr)
    if len(xs) < 50:
        return []
    thetas = np.deg2rad(np.arange(0, 180, 2))
    diag = int(np.hypot(h, w))
    acc = np.zeros((len(thetas), 2 * diag + 1), dtype=np.int32)
    ang = np.mod(np.rad2deg(np.arctan2(gy[ys, xs], gx[ys, xs])), 180)
    ti = (np.round(ang / 2).astype(int)) % 90
    for dt in (-1, 0, 1):
        t_idx = (ti + dt) % 90
        th = thetas[t_idx]
        rho = np.round(xs * np.cos(th) + ys * np.sin(th)).astype(int) + diag
        np.add.at(acc, (t_idx, rho), 1)
    flat = acc.ravel()
    order = np.argsort(flat)[::-1]
    lines, taken = [], []
    for i in order:
        v = int(flat[i])
        if v < 20:
            break
        t, rho = divmod(int(i), acc.shape[1])
        rho -= diag
        if any(abs(t - tt) <= 2 and abs(rho - rr) <= 4 for tt, rr in taken):
            continue
        taken.append((t, rho))
        lines.append((float(np.rad2deg(thetas[t])), rho, v))
        if len(lines) >= max_lines:
            break
    return lines


def _lines_box(image, lines):
    """線の所の枠。線の近くの強い縁の画素の枠（直しの囲み）。線が無ければ None"""
    import math
    import numpy as np
    from scipy import ndimage
    L = luminance(image)
    h, w = L.shape
    gx = ndimage.sobel(L, axis=1)
    gy = ndimage.sobel(L, axis=0)
    mag = np.hypot(gx, gy)
    thr = np.percentile(mag, 90)
    ys, xs = np.nonzero(mag > thr)
    if len(xs) == 0:
        return None
    keep = np.zeros(len(xs), bool)
    for (t, rho, _v) in lines:
        a = math.radians(t)
        d = np.abs(xs * math.cos(a) + ys * math.sin(a) - rho)
        keep |= d < 3
    if not keep.any():
        return None
    kx, ky = xs[keep], ys[keep]
    return (int(kx.min()), int(ky.min()), int(kx.max()) + 1, int(ky.max()) + 1)


def vanishing(image) -> dict:
    """遠近の収束: 斜めの強い線を 2 本取り、その角度の差を測る。平行（角度の差が小さい）なら収束が無い。
    斜めの線が 2 本無ければ読めない（水平な線は地平線、垂直な線は建物の縁で、平行で当たり前なので除く）。
    返すのは {"readable", "angle", "point", "box"}。point は 2 本の線の交点（消失点）"""
    import math
    lines = _hough_lines(image)
    # 斜めの線だけ。15〜75 度と 105〜165 度（法線の角度）。水平（90 度）と垂直（0/180 度）は除く
    dg = [l for l in lines if 15 <= l[0] <= 75 or 105 <= l[0] <= 165]
    if len(dg) < 2:
        return {"readable": False}
    (t1, r1, _), (t2, r2, _) = dg[0], dg[1]
    d = abs(t1 - t2)
    angle = min(d, 180 - d)
    a1, a2 = math.radians(t1), math.radians(t2)
    det = math.cos(a1) * math.sin(a2) - math.cos(a2) * math.sin(a1)
    point = None
    if abs(det) > 1e-6:
        x = (r1 * math.sin(a2) - r2 * math.sin(a1)) / det
        y = (math.cos(a1) * r2 - math.cos(a2) * r1) / det
        point = (round(float(x), 1), round(float(y), 1))
    box = _lines_box(image, dg[:2])
    return {"readable": True, "angle": round(float(angle), 1), "point": point, "box": box,
            "lines": [(float(t1), float(r1)), (float(t2), float(r2))]}   # 2 本の線（法線の角度(度), 距離）。アタリのパースの線に使う


EYE_COLOR_MOST = 60.0   # 左右の目の色の差（RGB の距離）がこれを超えたら、左右の目の色が違う（固定の見本で決める。私の推測）


def eye_colors(image, points: dict) -> dict:
    """左右の目の瞳の色（体の点の目のまわりの、暗く色の付いた画素の中央値）と、左右の色の差。
    直せなくても間違いには気付くための物差し（左右の目の色が違う絵が、検品を通っていた。precise-real run 46222795049）。
    目の点が無い・瞳らしい画素が少ないときは読めない"""
    import numpy as np
    if not points or "left_eye" not in points or "right_eye" not in points:
        return {"readable": False}
    a = np.asarray(image.convert("RGB")).astype(float)
    h, w = a.shape[:2]
    (lx, ly), (rx, ry) = points["left_eye"], points["right_eye"]
    r = max(3, int(np.hypot(lx - rx, ly - ry) * 0.22))
    cols = []
    for x, y in ((lx, ly), (rx, ry)):
        x0, x1, y0, y1 = max(0, int(x) - r), min(w, int(x) + r + 1), max(0, int(y) - r), min(h, int(y) + r + 1)
        p = a[y0:y1, x0:x1].reshape(-1, 3)
        if not len(p):
            return {"readable": False}
        lum = p.mean(1)
        sat = p.max(1) - p.min(1)
        iris = p[(lum < np.percentile(lum, 60)) & (sat > 12) & (lum > 15)]
        if len(iris) < 6:
            return {"readable": False}
        cols.append(np.median(iris, 0))
    diff = float(np.linalg.norm(cols[0] - cols[1]))
    return {"readable": True, "left": [round(float(v)) for v in cols[0]], "right": [round(float(v)) for v in cols[1]],
            "diff": round(diff, 1)}


# 目の色をそろえるとき、頼みの色の言葉と比べる色（RGB）。頼みに無い・ここに無い色は、瞳の画素の多い目に合わせる
EYE_COLOR_RGB = {"blue": (60, 110, 200), "light blue": (120, 180, 230), "dark blue": (30, 50, 120), "azure": (70, 140, 220),
                 "red": (190, 40, 40), "crimson": (160, 20, 50), "green": (50, 150, 70), "emerald": (30, 140, 90),
                 "purple": (120, 60, 170), "violet": (140, 90, 200), "yellow": (220, 190, 50), "golden": (210, 160, 40),
                 "gold": (210, 160, 40), "amber": (200, 130, 30), "brown": (110, 70, 40), "hazel": (130, 100, 50),
                 "black": (30, 30, 35), "grey": (120, 120, 125), "gray": (120, 120, 125), "silver": (170, 175, 185),
                 "pink": (220, 120, 170), "orange": (230, 130, 40), "aqua": (60, 200, 210), "teal": (40, 140, 140),
                 "cyan": (60, 200, 220)}


def asked_eye_rgb(prompt: str):
    """頼みにある目の色（blue eyes など）の RGB。無ければ None。長い色の言葉（light blue）を先に見る"""
    import re
    low = (prompt or "").lower()
    for c in sorted(EYE_COLOR_RGB, key=len, reverse=True):
        if re.search(rf"\b{re.escape(c)}[- ](eyes?|iris|irises|pupils)\b", low) or re.search(rf"\beyes? (are|is) {re.escape(c)}\b", low):
            return EYE_COLOR_RGB[c]
    return None


def _iris_mask(part):
    """目の囲みの中の瞳らしい画素（暗く、色の付いた画素）。picture_flaws.eye_colors と同じ選び方"""
    import numpy as np
    lum = part.mean(2)
    sat = part.max(2) - part.min(2)
    return (lum < np.percentile(lum, 60)) & (sat > 12) & (lum > 15) & (lum < 150)


def match_eye_color(image, boxes, prompt: str = ""):
    """目の色の直し: 左右の目の囲みのうち、色の違う方の瞳の画素だけを、もう片方の瞳の色合い（色相と鮮やかさ）に寄せる。
    明るさは元のままにするので、瞳の陰・光・線は残る。模型で目を描き直すと顔が崩れた（REPORT_ONLY に置いていた訳）ので、
    純粋な操作にする。合わせる先は、頼みに目の色があればそれに近い目、無ければ瞳の画素の多い目（私の推測）。
    囲みの中の瞳らしい画素の外は 1 画素も変えない。返すのは (絵, 変えた画素の数)"""
    import numpy as np
    from PIL import Image
    if not boxes or len(boxes) != 2:
        return image, 0
    a = np.asarray(image.convert("RGB")).astype(np.float32)
    h, w = a.shape[:2]
    parts, masks, cols = [], [], []
    for box in boxes:
        x0, y0, x1, y1 = (int(round(v)) for v in box[:4])
        x0, y0, x1, y1 = max(0, x0), max(0, y0), min(w, x1), min(h, y1)
        if x1 - x0 < 3 or y1 - y0 < 3:
            return image, 0
        part = a[y0:y1, x0:x1]
        m = _iris_mask(part)
        if m.sum() < 6:
            return image, 0
        parts.append((x0, y0, x1, y1))
        masks.append(m)
        cols.append(np.median(part[m], 0))
    want = asked_eye_rgb(prompt)
    if want is not None:
        ref = int(np.argmin([np.linalg.norm(c - np.asarray(want, np.float32)) for c in cols]))
    else:
        ref = int(np.argmax([m.sum() for m in masks]))
    off = 1 - ref
    x0, y0, x1, y1 = parts[off]
    part = a[y0:y1, x0:x1].copy()
    m = masks[off]
    # 色合いを移す: 画素ごとの明るさと、瞳の中の色の濃淡（陰・光）は保ち、色の向きの平均だけを合わせる先の平均にずらす
    src, dst = cols[off], cols[ref]
    px = part[m]
    lum = px.mean(1, keepdims=True)
    new = lum + (px - lum) - (src - src.mean()) + (dst - dst.mean())
    part[m] = np.clip(new, 0, 255)
    out = a.copy()
    out[y0:y1, x0:x1] = part
    changed = int((np.abs(out - a).max(2) >= 1).sum())
    return Image.fromarray(out.round().astype(np.uint8)), changed


def smooth_streaks(image, boxes):
    """端の縦の筋の直し: 筋の区画（picture_flaws.edge_streaks の枠）の中だけを、横にならして筋をなくす。縦の向きの
    明るさの移り変わり（空のグラデーション、壁の陰）は残す。模型で背景を描き直すと仕上げの絵を崩した（REPORT_ONLY に
    置いていた訳）ので、純粋な操作にする。区画の上下の継ぎ目は、なだらかに元の絵へ戻す。枠の外は 1 画素も変えない。
    返すのは (絵, 変えた画素の数)"""
    import numpy as np
    from PIL import Image
    from scipy import ndimage
    a = np.asarray(image.convert("RGB")).astype(np.float32)
    h, w = a.shape[:2]
    out = a.copy()
    for box in boxes or []:
        x0, y0, x1, y1 = (int(round(v)) for v in box[:4])
        x0, y0, x1, y1 = max(0, x0), max(0, y0), min(w, x1), min(h, y1)
        bw, bh = x1 - x0, y1 - y0
        if bw < 4 or bh < 4:
            continue
        part = out[y0:y1, x0:x1]
        flat = ndimage.uniform_filter1d(part, size=max(7, bw * 2) | 1, axis=1, mode="nearest")
        # 上下の継ぎ目: 隣の区画も筋なら、その区画もならすので継ぎ目は出ない。端の 1/6 だけ元へ戻す
        feather = max(2, bh // 6)
        wt = np.ones(bh, np.float32)
        ramp = np.linspace(0.0, 1.0, feather + 1, dtype=np.float32)[1:]
        if y0 > 0:
            wt[:feather] = ramp
        if y1 < h:
            wt[-feather:] = np.minimum(wt[-feather:], ramp[::-1])
        out[y0:y1, x0:x1] = part * (1 - wt[:, None, None]) + flat * wt[:, None, None]
    changed = int((np.abs(out.round() - a).max(2) >= 1).sum())
    return Image.fromarray(np.clip(out.round(), 0, 255).astype(np.uint8)), changed


LEG_LINE_SOFT = 1.5    # 脚の輪郭の線を引くとき、部位分けの 2 値の境をぼかす幅（画素）。ぼかした境の真ん中をなぞると階段が消える（私の推測）
LEG_LINE_HALF = 0.22   # ぼかした境の値が 0.5 からこの幅の内を線にする（幅 2 画素ほど、両側へなだらかに薄くなる。私の推測）


def outline_legs(image, boxes, parts_arr=None):
    """透けた脚の直し（線を強調する画風のときだけ使う）: 脚と背景の境に、滑らかな暗い線を戻す。
    透けは「縁に輪郭線が無く、脚の色が背景に近い」ことが原因なので、境に暗い線を戻せば検品の物差し（縁の暗さ）で直る。
    模型で脚を描き直すと仕上げの絵の形を崩すので、純粋な操作にする（目の色・端の筋と同じ型）。
    前は部位分けの 2 値の縁の 1 画素をそのまま暗くしていたので、斜めの縁が階段（ジャギー）の黒い線になり、奇麗な絵を壊した
    （帳簿 B-147）。今は 2 値の境をぼかしてから、その真ん中をなぞる線の濃さを画素ごとに決める（縁の画素は中間の濃さになる）。
    色は割合で暗くするので色味は残る。枠の外と、脚と背景の境から離れた所と、脚・背景でない部位は 1 画素も変えない。
    部位分けが読めなければ何もしない。返すのは (絵, 変えた画素の数)"""
    import numpy as np
    from PIL import Image
    from scipy import ndimage
    if parts_arr is None:
        parts_arr = parts(image)
    if parts_arr is None or not boxes:
        return image, 0
    from atelier.qc import picture_flaws as pf
    p = np.asarray(parts_arr)
    a = np.asarray(image.convert("RGB")).astype(np.float32)
    h, w = a.shape[:2]
    if p.shape[:2] != (h, w):
        return image, 0
    leg = np.isin(p, pf.LEGS)
    bg = p == pf.BACKGROUND
    edge = leg & ~ndimage.binary_erosion(leg) & ndimage.binary_dilation(bg)   # 検品と同じ縁の作り方
    near = ndimage.binary_dilation(edge, iterations=3) & (leg | bg)   # 線が乗ってよい所: 脚と背景の境の近くの、脚か背景の画素
    in_box = np.zeros((h, w), bool)
    for box in boxes:
        x0, y0, x1, y1 = (int(round(v)) for v in box[:4])
        in_box[max(0, y0):min(h, y1), max(0, x0):min(w, x1)] = True
    soft = ndimage.gaussian_filter(leg.astype(np.float32), LEG_LINE_SOFT)
    ink = np.clip(1.0 - np.abs(soft - 0.5) / LEG_LINE_HALF, 0.0, 1.0)
    ink = np.where(near & in_box, ink, 0.0)[..., None]
    out = a * (1.0 - 0.58 * ink) - 6.0 * ink
    out = np.clip(out, 0, 255)
    changed = int((np.abs(out.round() - a).max(2) >= 1).sum())
    return Image.fromarray(np.clip(out.round(), 0, 255).astype(np.uint8)), changed
