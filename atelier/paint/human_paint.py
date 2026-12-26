"""Pro の色の工程（塗り・影・明暗・ハイライト・仕上げ）の筆の運びを、人の塗り方で作る。

人の塗り方（docs/knowledge/tech/2026-12-13-paint-layers.md）:
- 描いた物（線・前の工程の色）は消さない。上のレイヤーに重ねて描く。影は暗くする所だけ、ハイライトは明るくする所だけに置く
- 手本を見て色を選び、その 1 色の筆で、その色の面を塗る。1 本のストロークの中で色は変えない（#432）
- 一色ずつ、面ごとに塗る。筆の太さは塗る場所の幅で選ぶ。広い所は太い筆で形の流れに沿って長く塗り、そのあと狭い所・細い所・境目・
  色の変わり目の込み入った所（顔・手・小物）を、そこに収まる細い筆で塗る。一番細い筆は絵の大きさに比例させる（min_radius）
- 下塗りの「透明部分をロック」「クリッピング」と同じく、筆は塗る色の面の中だけに色を置く（はみ出しを消して整えない）

前の作り（2026-12-13 から 0.1.363 まで）は、筆の丸の中の画素に、画素ごとの手本の色を写した。1 本のストロークの通った所に手本の
何百もの色がそのまま出て（877×620 の剣士の影の工程で、1 本に最大 2,736 色）、色を選んで塗る動きでなく、太い丸で完成の絵を
見せる動きになった（Plus の手本をなぞる仕組みと同じ見え方）。0.1.299 の Pro は 1 色ずつの筆だったが、残りを細い筆の
画素合わせ（塗りの工程 1 つで 22,399 本）で埋めた。ここでは次の形にする。
- 塗る所は、ならした今の見え方と、ならした手本の差が NEED を超える所（模型の絵の粒の違いで、まだらな塗る所を作らない）
- 色は、塗る所のレイヤーの画素（values）を k 平均で分けて選ぶ（色の数は、選んだ色と FINISH より違う画素が PALETTE_ERR 以下になるまで増やす）。
  分けた面は、まわりの多い色にならし（_settle）、模型の絵の粒を別の色の点の面にしない
- 選んだ色と REDO より違う画素が残れば、その画素だけで色を選び直して細い筆で塗り重ねる（PASSES_MAX 回まで。1 画素ずつの点では合わせない）
- 紙の白に戻す（色の上に紙の白を置く）画素は塗る所に入れない（消しゴムと同じになる）。ハイライトの工程だけは白い光を置ける
使うのは numpy だけ（配る版に scipy は入っていない）。
"""
from __future__ import annotations

import math

import numpy as np

NEED = 6                   # ならした今の見え方と手本の差がこれを超える所を塗る（模型の絵の粒は 4〜6 ほど違う。私の推測）
STEP_DOWN = 0.6            # 筆の段の半径を、前の段のこの倍ずつ細くする（55 → 33 → 20 → 12 → 7 → 4 → 2.6 → 最小）。私の推測
MIN_SHARE = 1 / 512        # 一番細い筆の半径の、絵の短い辺に対する割合（832×1216 で 1.6 画素、1024×1536 で 2 画素。私の推測）
DETAIL_EDGE = 12           # 手本の隣どうしの色の差がこれを超える所を、色の変わり目とみる（模型の絵の粒は 4〜6。私の推測）
DETAIL_DENSE = 0.3         # 筆の太さほどの広さの中の色の変わり目の割合がこれに届く所は、一番細い筆で塗る（顔・手・小物。私の推測）
GAP = 3                    # 面の幅を測るとき、一番細い筆の半径のこの倍までの面のすき間を埋める（粒の散らばりを 1 つの広がりとみる。私の推測）
SPREAD = 0.1               # 面の幅を測るとき、まわりのこの割合以上がその色の所を、その色の広がりとみる（私の推測）
SMALL_FACE = 48            # これより画素の少ない面は太さを測らず、一番細い筆で拾う（値ごとの色の数十万の小さな面で、測る手間を掛けない）
FIT = 0.2                  # 大きく塗る段で、筆の丸の中の塗る所の割合がこれ以上の所からだけ始める（私の推測）
KEEP = 0.1                 # 大きく塗るストロークは、筆の丸の中の塗る所の割合がこれを下回るまで伸ばす（塗った所の上を少し越えてよい）
MAX_STEPS = 40             # 1 本のストロークの区切りの数の上限（筆の半径ほどずつ進む）
MEND = 0.3                 # 縁の筆の半径の上限（基の半径に掛ける）。大きく塗った残りを、その場の面の幅に合う同じ色の筆で拾う
REACH = 3.0                # 直しのストロークは、次の残りが筆の半径のこの倍より近ければ筆を上げずにそこまで運ぶ
NEAR_PICK = 3              # 次のストロークは、今の筆の近い順のこの数の候補からばらばらに選ぶ
FINISH = 8                 # 描き終わりに残してよい手本との差（refine_ops.FINISH_TOL と同じ）
SMOOTH_FIT = 2             # 仕上げで、粒をならした手本の値と選んだ色の差の上限。なめらかな色の変化の段の高さがこれの倍ほどに収まる（私の推測）
SHARP = 24                 # 1 画素の差がこれを超える所は、ならした差によらず塗る（模型の絵の粒より大きい差。私の推測）
PAPER = 250                # 紙の白とみる明るさ（各色の最小）


def _blur(a: np.ndarray, r: int) -> np.ndarray:
    """箱のならしを 2 回（ガウスに近い）。a は (h, w) か (h, w, c) の float"""
    r = int(r)
    if r < 1:
        return a.astype(np.float32)
    out = a.astype(np.float32)
    for _ in range(2):
        for axis in (0, 1):
            n = out.shape[axis]
            pad = [(0, 0)] * out.ndim
            pad[axis] = (r + 1, r)
            c = np.cumsum(np.pad(out, pad, mode="edge"), axis=axis, dtype=np.float64)
            hi = np.take(c, np.arange(2 * r + 1, 2 * r + 1 + n), axis=axis)
            lo = np.take(c, np.arange(0, n), axis=axis)
            out = ((hi - lo) / (2 * r + 1)).astype(np.float32)
    return out


def _flow(ref: np.ndarray, r: float):
    """形の流れの向き（画素ごとの単位の向き (dx, dy)）。色の境目に沿う向きを、筆の太さの 3 倍ほどでならす。
    境目から遠い平らな所も、近くの境目の向きを受け継ぐ"""
    g = ref.astype(np.float32)
    gy, gx = np.gradient(g, axis=(0, 1))
    jxx = (gx * gx).sum(axis=2)
    jxy = (gx * gy).sum(axis=2)
    jyy = (gy * gy).sum(axis=2)
    s = max(2, int(round(3 * r)))
    jxx, jxy, jyy = _blur(jxx, s), _blur(jxy, s), _blur(jyy, s)
    theta = 0.5 * np.arctan2(2 * jxy, jxx - jyy) + math.pi / 2   # 境目の向き（色の変わる向きと直角）
    strength = np.sqrt((jxx - jyy) ** 2 + 4 * jxy ** 2)
    return np.cos(theta), np.sin(theta), strength


def todo_of(cur, goal, allow_white=False, smooth=False):
    """塗る所: ならした見え方の差が NEED を超える画素。色の上に紙の白を置く画素は入れない（allow_white の工程だけ置く）。
    smooth（仕上げ）は、ならした見え方の差が SMOOTH_FIT を超える所も塗る（なめらかな色の変化を段にしない。plan の注）"""
    diff = np.abs(_blur(cur, 1) - _blur(goal, 1)).max(axis=2)
    # ならすと細い角や 1 画素の色の境目の違いが薄まるので、1 画素で SHARP より違う所も塗る（粒の揺れはこれより小さい）
    todo = (diff > (SMOOTH_FIT if smooth else NEED)) | (np.abs(cur - goal).max(axis=2) > SHARP)
    # 1 画素で FINISH より違う画素も塗る（描き終わりが手本と見分けられないように）。離れた点は、細い筆が形の流れに沿って
    # 長く伸ばすストロークの通り道で一緒に拾う（点ごとに筆を置き直さない）
    todo |= np.abs(cur - goal).max(axis=2) > FINISH
    if not allow_white:
        todo &= ~((goal.min(axis=2) >= PAPER) & (cur.min(axis=2) < PAPER))
    return todo


TONE = 2.0          # 広いなだらかな面（_wide_smooth）で、選んだ色と手本の差の上限。色の段がこの倍ほどになる（1 では筆の道のりが増えるだけで、見える段は変わらない）
TONE_WIDE = 12.0    # 広いなだらかな面とみる、面の縁から一番奥までの距離の下限（832 画素の絵での画素。私の推測）
TONE_K = (24, 48, 96, 144, 192, 256, 384)   # 広いなだらかな面のために試す色の数（私の推測）
TONE_LAY = 5.0      # 広いなだらかな面で、今の見え方と手本のならした差がこれを超える所を塗る（私の推測）
TONE_REDO = 6.0     # 広いなだらかな面で、選んだ色とこれより違う画素だけ、次の回で塗り直す（私の推測）
TONE_CALM = 3       # 広いなだらかな面の色を選ぶ前に、模型の絵の粒をならす半径（私の推測）
TONE_LEAST = 60     # これより小さい段の広がりは、隣の段に含める（画素の数。私の推測）
TONE_OVER = 14.0    # なだらかな面の筆が、隣の色の段へはみ出してよい色の差（あとの段の筆が上から塗る。私の推測）


def _wide_smooth(goal: np.ndarray) -> np.ndarray:
    """広いなだらかな面（壁・空・布・肌の、色が少しずつ変わる所。bool の (h, w)）。縁の近くまで入れる（奥だけにすると、縁の内側に
    色の段の輪が出る）。広い面の色の段は長い縁になって目に付くが、小さな面と細い所の段は形に紛れる"""
    flat = _smooth_area(goal)
    least = max(4.0, TONE_WIDE * min(goal.shape[:2]) / 832)
    core = _inside_dist(flat, least) >= least
    if not core.any():
        return core
    return flat & (_inside_dist(~core, 2 * least) <= 2 * least)


def _tone_faces(labels, pending, feat, centers, h, w):
    """広いなだらかな面の色の段の、TONE_LEAST 画素より小さい広がりを、一番近い大きな広がりの色にする（画素ごとの色の番号）。
    替えるのは、色が TONE_REDO の内の画素だけ。段の境の粒を 1 つずつ細い筆で塗ると、ストロークの数が倍になった"""
    from scipy import ndimage
    grid = np.full(h * w, -1, np.int64)
    grid[pending] = labels
    grid = grid.reshape(h, w)
    lab, n = _pieces(grid.reshape(h, w), 1)
    big = (np.bincount(lab[lab >= 0], minlength=n) >= TONE_LEAST)[lab] & (lab >= 0)
    if not big.any():
        return labels
    near = ndimage.distance_transform_edt(~big, return_distances=False, return_indices=True)
    to = grid[near[0], near[1]].reshape(-1)[pending]
    ok = np.abs(feat[pending] - centers[to]).max(axis=1) <= TONE_REDO
    return np.where(ok & ~big.reshape(-1)[pending], to, labels)


def _near_tone(fine, fit, value):
    """広いなだらかな面（fine）の中で、色が value から TONE_OVER の内の画素を四角ごとに返す関数"""
    h, w = fine.shape
    grid = fit.reshape(h, w, -1)

    def near(y0, y1, x0, x1):
        return fine[y0:y1, x0:x1] & (np.abs(grid[y0:y1, x0:x1] - value).max(axis=2) <= TONE_OVER)
    return near


def plan(before, target, radius: float, seed: int = 7, allow_white: bool = False, under=None, values=None, below=None,
         exact: bool = False, cover: bool = False, smooth: bool | None = None, soft=None, rounds: list | None = None):
    """before（今の見え方）を target（手本）にする筆の運び。返すのは運びを順に出すジェネレーター:
    ("lift",)  筆を上げる
    ("move", (x, y, 半径), 置いた画素の番号, [(始め, 終わり, 半径)], 色)  筆先がそこまで進み、その区切りで画素を置いた（無くてもよい）。
    色は、そのストロークの筆の 1 色（レイヤーに置く (R, G, B, A)）。1 本のストロークが置く画素は、どれもこの 1 色にする。
    values はレイヤーに置きたい画素ごとの (R, G, B, A)（h, w, 4）。無ければ手本の色の不透明な画素。
    under は上のレイヤーの線に隠れる所（bool の配列）。筆は線の下を越えて運んでよい。
    below はレイヤーの下の見え方（h, w, 3）。半透明の色は、下の見え方に重ねた結果で手本との差を測る（無ければ before）。
    exact は手本と見分けられない所まで合わせる工程（仕上げ）。重ねた結果が FINISH より違う画素が無くなるまで色を足す。
    smooth はなめらかな所（_smooth_area）を、さらに SMOOTH_FIT の細かさで合わせるか（色の変化を段にしない）。無ければ exact と同じ。
    cover は塗りの工程の不透明な面。色の上にも白を置いてよい（白い面の下の線を覆う）。
    rounds を渡すと、回ごとの塗る画素の数を、その回の運びを出す前に足す（筆の進みを知らせるため。replay_job.ReplayJob.progress）。
    soft は smooth のなめらかな所で色を選ぶ、画素ごとの (R, G, B, A)（h, w, 4）。無ければ values をならした値。

    運びは人の塗り方にする（色を選んで、その色の面を塗る）:
    1. 色を選ぶ: 塗る所の values を、色の数を増やしながら k 平均で分け（PALETTE_ERR に収まるまで）、色ごとの面にする
    2. 一色ずつ塗る: 面の広い色から順に、その色 1 色の筆で、太い筆から細い筆へ、形の流れに沿った長いストロークで面の中だけを塗る。
       どの太さの筆も、筆の丸がその場の面の幅に収まる所だけを塗る（_paint_face の room）
       （「透明部分をロック」と同じく、筆はその色の面の外に色を置かない）。その色の面を塗り終えてから次の色へ移る
    3. 色を足す: 選んだ色と FINISH より違う画素が残れば、その画素だけで色を選び直し、同じく一色ずつ細い筆で塗り重ねる
    前は筆の丸の中の画素に、画素ごとの手本の色を写した（1 本のストロークから手本の何百もの色が出た。#432）"""
    cur = np.array(before, np.int16)
    goal = np.asarray(target, np.int16)
    h, w = goal.shape[:2]
    rng = np.random.default_rng(seed)
    # 色を選ぶ乱数は、筆の運びの乱数と分ける。分けないと、筆の太さの選び方を変えただけで k 平均の初めの色が変わり、
    # 選ぶ色と描き終わりの手本との差が筆と関係なく揺れた（1024×1536 の塗りで、手本と 16 より違う画素が 882 から 1,020）
    pick = np.random.default_rng([seed, 1])
    # 筆の太さは塗る場所で選ぶ（人は広い面を太い筆で、狭い所・境目・細部を細い筆で塗る）。前は太い筆 2 段（基の半径の 1 倍と
    # 0.55 倍）と縁の筆（0.3 倍）の 3 つだけで、832×1216 の塗りの工程で一番細い筆が半径 16 画素だった（幅 8 画素未満の面の
    # 12.3 万画素を、どれも半径 8 画素より太い筆で塗った）
    rmin = min(float(radius), min_radius(w, h))
    ladder = _ladder(float(radius), rmin)
    cap = _detail_cap(goal, float(radius), rmin)
    smooth = exact if smooth is None else smooth
    # cover（塗りの工程の不透明な面）は、白い面の下の線も面の色で覆う。色の上に白を置かない決まりのままだと、白にまとめた面
    # （白い星・白い鎧）の下で清書の線が塗り残しになって透け、境がひび割れのように見えた（剣士 570×700 で 50 画素）。
    # 人物の外の線は、手本（layer_target）が下の見え方のままにするので塗らない
    todo = todo_of(cur, goal, allow_white or cover, smooth=smooth)
    fine = np.zeros((h, w), bool) if smooth else _wide_smooth(goal)   # smooth の工程は SMOOTH_FIT で合わせ切るので分けない
    if fine.any():
        # 広いなだらかな面は、わずかな差の所も塗る。NEED で切ると、膜の縁が NEED の高さの段になって、なだらかな面に帯の縁が出た
        off = fine & (np.abs(_blur((cur - goal).astype(np.float32), 3)).max(axis=2) > TONE_LAY)
        if not (allow_white or cover):
            off &= ~((goal.min(axis=2) >= PAPER) & (cur.min(axis=2) < PAPER))
        todo |= off
    if values is None:
        values = np.concatenate([np.clip(goal, 0, 255), np.full((h, w, 1), 255, np.int16)], axis=2)
    values = np.asarray(values, np.float32)
    feat = _features(values.reshape(-1, 4))
    fit, fit_tol = feat, np.full(h * w, float(FINISH), np.float32)
    if smooth:
        # 仕上げと明暗の膜は、色を選ぶ・合ったかを見る値を、模型の絵の粒（1〜2 画素の揺れ）をならした値にし、SMOOTH_FIT の細かさで合わせる。
        # 1 画素ずつの値を FINISH の細かさで合わせると、肌や地の色のなめらかな変化が FINISH の倍の高さの段の付いた斑になり、
        # 面の境が線のように見えた（立った人物・雪女の描き終わりで、手本に無い段が 1,078・6,937 画素。明暗の黒い膜も、濃さを
        # FINISH の刻みで選ぶと肌のグラデーションが段になった）。1 画素ずつの値を細かく合わせると、
        # 粒まで追って筆の数が 25 倍になった。ならした値と FINISH より違う画素（形の縁・細い線）は、1 画素の値のまま合わせる（縁はならさない）
        # 明暗の膜は、膜の値をならさず、ならした手本に合わせた膜（soft）を渡す（replay_job._light_values。下の面の境で黒と白の膜が
        # 混ざらないように）
        if soft is not None and np.shape(soft)[:2] == (h, w):
            soft = _features(np.asarray(soft, np.float32).reshape(-1, 4))
        else:
            soft = _features(_blur(np.asarray(values, np.float32), 1).reshape(-1, 4))
        near = np.abs(soft - feat).max(axis=1) <= FINISH
        flat_px = _smooth_area(goal).reshape(-1)
        fit = np.where((near & flat_px)[:, None], soft, feat).astype(np.float32)
        fit_tol[flat_px] = SMOOTH_FIT
    fine = fine.reshape(-1)
    if fine.any():
        # 広いなだらかな面の色は、粒をならした値から TONE の細かさで選ぶ（粒のまま細かく選ぶと、粒の点ごとの筆になる）
        calm = values if soft is None or np.shape(soft)[:2] != (h, w) else np.asarray(soft, np.float32)
        inside = fine.reshape(h, w, 1).astype(np.float32)
        calm = _blur(calm * inside, TONE_CALM) / np.maximum(_blur(inside, TONE_CALM), 1e-3)   # 面の中だけでならす（縁の向こうの色を混ぜない）
        calm = _features(calm.reshape(-1, 4))
        # ならした値が 1 画素の値と FINISH より違う所（縁のぼけの裾、小さな点）は、広いなだらかな面に数えない（ならすと形が消える）
        fine &= np.abs(calm - feat).max(axis=1) <= FINISH
        fit = np.where(fine[:, None], calm, feat).astype(np.float32)
    under = np.zeros((h, w), bool) if under is None or np.shape(under) != (h, w) else np.asarray(under, bool)
    base = (cur if below is None or np.shape(below)[:2] != (h, w) else np.asarray(below)[..., :3]).reshape(-1, 3)
    base = base.astype(np.float32)
    flows = {}
    pending = np.flatnonzero(todo.reshape(-1))
    rnd, stuck = 0, False
    # 仕上げ（exact）は、置いた色を重ねた見え方が手本と FINISH の内に収まるまで合わせる。比べる値（values）はレイヤーに置く
    # 整数の (R, G, B, A) で、重ねた見え方と手本の差に丸めの分（VALUE_SLACK）が乗るので、その分だけ狭く合わせる。
    # 前は REDO ちょうどまで許し、なめらかな所を SMOOTH_FIT で合わせるようにしてから、重ねた見え方が手本と 8 をわずかに超える
    # 画素が残った（tests/test_pro_brush_one_color の仕上げの膜で 1〜3 画素。B-420）
    redo = REDO - VALUE_SLACK if exact else REDO
    # 仕上げのなめらかな所では、重ねた見え方に手本に無い段（隣との明るさの差が STEP_JUMP を超え、手本では STEP_FLAT 以下）が
    # 残る画素も、次の回で塗り直す。画素ごとの差を FINISH の内に収めても、隣どうしが逆の向きに外れると段に見え、布・髪・背景の
    # グラデーションに筆の跡の筋が残った（256×320 の布で、描き終わりの段 1,676 画素。B-418）。
    # 明暗の膜（smooth で exact でない）も見る。下の塗りの面の境の段（明るさの差 4〜5）は、手本との差が SMOOTH_FIT の内でも段のまま
    # 残った（832×1216 の布の 256×256 の切り抜きの明暗の膜で、膜の値の選び方を直したあとも 1,651 画素。B-451）
    watch = smooth
    if exact:
        seen_goal = goal.reshape(-1, 3).astype(np.float32)
        clear = bool((values[..., 3] < 255).any())   # 下を透かす膜で塗るか（外すと不透明な色だけ）
    lum8 = np.array([0.299, 0.587, 0.114], np.float32)
    glum = goal.reshape(-1, 3).astype(np.float32) @ lum8
    if watch or exact:
        comp = cur.reshape(-1, 3).astype(np.float32)   # ここまでの筆を重ねた見え方
    tried = np.zeros(h * w, bool)   # 値ごとの色を fit から一度置いた画素（次は feat そのものを置く）
    exhausted = np.zeros(h * w, bool)   # feat そのものを置いた画素。これより手本に近い色は無いので、もう一度は塗らない
    miss = False   # 色を選ぶ回を終えたあとの、はっきり外れた画素だけを値ごとの色で塗る 1 回（仕上げ以外）
    # 画素ごとに最後に置いた値（R, G, B, A。まだ置いていない画素は -1）。同じ値を置き直す筆は見え方を変えないので運ばない。
    # 値ごとの回で fit を置いた画素が、隣の段で次の回に戻り、fit と feat が同じ値のまま同じ色を置き直した（160×200 の仕上げで 133 画素）
    laid = np.full((h * w, 4), -1, np.int32)
    # 色を選ぶ回を先に全部終え、画素ごとの最後の色を決めてから、面ごとに塗る（_paint_places）。どの回の色も、筆の運びとは関係なく
    # 手本だけから決まる。前は回ごとに絵じゅうを塗り、次の回で合わない画素を拾いに同じ所へ戻った（768×1152 の塗りで、1 回目の
    # あとに 77,816 画素を塗り直し、そのために上げた筆を 111 万画素運んだ）
    final, inks = np.full(h * w, -1, np.int32), []
    laid_ink = np.full(h * w, -1, np.int32)   # 画素ごとの、筆がもう置いた色の番号（_paint_places が書く）
    brush = (goal, radius, ladder, flows, rng, w, h, under, rmin, cap, fine, fit, laid_ink)
    pos = None
    if rounds is not None:
        rounds.append(len(pending))
    while len(pending) and (rnd < PASSES_MAX or exact or miss):
        faces = exact and not stuck
        if faces:
            # 仕上げは、隣り合う画素を 1 本の筆で塗れる広がりにまとめてから、広がりごとに色を選ぶ（_film_faces の注）
            labels, chosen = _film_faces(seen_goal, base, pending, h, w, FACE_COST / FACE_FINER ** rnd, clear, allow_white)
        elif stuck:
            # 色を足しても残りが減らない: 残りの画素の値ごとに 1 色にする（1 本のストロークに 1 色のまま、手本に合わせ切る）。
            # 値ごとの初めの回は、合ったかを見る値（fit。なめらかな所は粒をならした値）から取る。それでも残った画素は、
            # 1 画素の値（feat）そのものを置き、その値で合ったかを見る（重ねた見え方が手本の画素と同じになり、段も残らない）。
            # 前は初めから feat を置いて fit で見たので、なめらかな所は粒の分だけ外れたまま毎回残り、同じ画素を同じ色で塗り直す回が
            # 続いた（1200×1600 の粒のある手本の仕上げで、運びは 15 回目で 210 万、1,100 秒・99 回を回っても残り 1.7 万画素。
            # 今は 24 回・運び 42 万で残り 0）
            basis = np.where(tried[pending][:, None], feat[pending], fit[pending])
            exhausted[pending[tried[pending]]] = True
            tried[pending] = True
            uniq, inv = _unique_rows(basis)
            centers, labels = uniq.astype(np.float32), inv.reshape(-1)
        else:
            basis = fit[pending]
            wide = fine[pending]
            centers, labels = np.zeros((0, 4), np.float32), np.zeros(len(pending), np.int64)
            if not wide.all():
                centers, labels[~wide] = _palette(basis[~wide], pick, fit_tol[pending[~wide]])
                if rnd == 0:
                    labels[~wide] = _settle(labels[~wide], pending[~wide], fit, centers, h, w)
            if wide.any():
                more, own = _palette(basis[wide], pick, TONE, TONE_K)
                own = _tone_faces(own, pending[wide], fit, more, h, w)
                labels[wide] = own + len(centers)
                centers = np.concatenate([centers, more])
        if rnd == 0 and not faces:
            # ならしたあとの面の色は、その面の画素の平均にする（ならしで移った画素の分だけ、面の色を選び直す）
            sums = np.zeros_like(centers)
            np.add.at(sums, labels, fit[pending])
            n = np.bincount(labels, minlength=len(centers))[:, None]
            centers = np.where(n > 0, sums / np.maximum(n, 1), centers).astype(np.float32)
        # 差は、レイヤーに置く色（_value_of で丸めた値）で測る。膜の値の近さ（色×不透明度と不透明度）だけで測ると、下の見え方の
        # 違う画素どうしが 1 色にまとまり、重ねた結果が手本から FINISH を超えて外れた（#465。160×240 の仕上げで 36 画素）。
        # 重ねた結果の差と膜の値の差の大きい方を取る（膜の値の差で色を足していた所は、前と同じく足す）
        if not faces:
            chosen = [_paint_value(c, allow_white) for c in centers]
        if exact:
            # 仕上げの外れは、重ねた見え方だけで測る。膜の値（色×不透明度と不透明度）は、見え方が同じでも下の色が違えば違う値になる。
            # 膜の値の差でも測ると、見え方の合っている画素まで残りに数えて塗り直した
            rgba = np.array(chosen, np.float32)[labels]
            al = rgba[:, 3:4] / 255.0
            got = base[pending] * (1 - al) + rgba[:, :3] * al
            raw = np.abs(got - seen_goal[pending]).max(axis=1)
            # なめらかな所は、まわり（半径 1 のならし）でならした差も SMOOTH_FIT の内に収める（面の高さのずれが段に見える）。ならす前の
            # 向きの付いた差をならすので、手本の粒は差に数えない。粒をならした手本との差の大きさをならすと、手本の画素と同じ色を置いた
            # 所まで粒の分だけ外れとみて、合いようの無い所を回ごとに塗り直した（300×300 で 2,661 画素が最後まで残った）
            comp[pending] = got
            gap = np.abs(_blur((comp - seen_goal).reshape(h, w, 3), 1)).max(axis=2).reshape(-1)[pending]
            err = np.where(flat_px[pending], np.maximum(raw, gap * (redo / SMOOTH_FIT)), raw)
        else:
            placed = _features(np.array(chosen, np.float32))
            err = np.maximum(np.abs(basis - placed[labels]).max(axis=1),
                             _composite_err(basis, placed[labels], base[pending]))
            if not smooth:
                err = np.where(fine[pending], err * (redo / TONE_REDO), err)   # 広いなだらかな面は、段を作る差の所を次の回で塗り直す
            if smooth:
                # ならした値に SMOOTH_FIT の内でも、1 画素の値と REDO より違う画素は残す（描き終わりの 1 画素の差を FINISH の内に収める）
                raw = np.maximum(np.abs(feat[pending] - placed[labels]).max(axis=1),
                                 _composite_err(feat[pending], placed[labels], base[pending]))
                # なめらかな所の差は、まわり（半径 1 のならし）の差で見る。段は面の大きさで見えるが、1 画素だけ SMOOTH_FIT を少し
                # 超える点は見分けられない。1 画素ずつ見ると、模型の絵の粒の点が回ごとに散って残り、点ごとの細い筆が雪女 512×768 で
                # 69 万本を超えた（前の 17 万本の 4 倍。60 分で描き終わらなかった）
                spread = np.zeros(h * w, np.float32)
                spread[pending] = err
                spread = _blur(spread.reshape(h, w), 1).reshape(-1)[pending]
                err = np.where(flat_px[pending], spread, err)
                err = np.where(raw > redo, np.maximum(err, raw), err * (redo / fit_tol[pending]))
        vals = np.array([[int(v) for v in ch] for ch in chosen], np.int32)[labels]
        fresh = ~(laid[pending] == vals).all(axis=1)
        laid[pending[fresh]] = vals[fresh]
        final[pending[fresh]] = labels[fresh] + len(inks)
        inks.extend(chosen)
        if rnd == 0 and not exact and np.bincount(labels).max() > OPENING * h * w:
            # 一番広い面の色は、色を足す回で変わらない。その面を先に塗り始め、残りの色は筆が動いている間に決める
            # （全部の色を決め終えるまで待つと、筆が動き出すまでの計算が前の 2〜3 倍に延びた）
            pos = yield from _paint_places(final.reshape(h, w), inks, *brush, rounds=rounds, opening=True)
        left = pending[err > redo]
        if watch:
            rgba = np.array(chosen, np.float32)[labels]
            al = rgba[:, 3:4] / 255.0
            comp[pending] = base[pending] * (1 - al) + rgba[:, :3] * al
            left = np.union1d(left, _step_pixels(comp @ lum8, glum, h, w))
        if stuck:
            # 手本の画素の値そのものを置いた画素は、塗り直しても見え方が変わらない（丸めの外れだけが残る）。同じ運びを繰り返さない。
            # 前は残りの数が減らなくなったら回を終えたので、段を直しに隣へ広がる途中の 1 画素（まだ fit しか置いていない画素）が
            # 段のまま残った。どの画素も値ごとの回は 2 回まで（fit と feat）なので、回は必ず終わる
            left = left[~exhausted[left]]
        # 色を選ぶ回（PASSES_MAX）を終えた残りは、値ごとの色で合わせ切る（仕上げだけがここに来る）。前は残りが 1 画素でも
        # 減る間は色を選ぶ回を続け、残りの値がばらばらで選んだ色に近いのは 1〜3% だけのため、1 回に数画素しか減らなかった。
        # 768×512 の仕上げが 30 分を超えても終わらず（回は 20 秒に 1 回の速さで 26 回を超えた）、192×128 でも 343 回・
        # 筆の運び 108 万で、描き終わりの手本との差の平均 3.66・段 606 画素。値ごとに合わせると 3 回・15 万・1.87・463 画素
        # （docs/knowledge/accuracy.md「仕上げの色を選ぶ回を、値ごとの色で終える」）。回数で切るのではなく、合わせ切る手に移る
        stuck = stuck or rnd + 1 >= PASSES_MAX or (exact and len(left) > STALL * len(pending))
        if not exact:
            # 仕上げ以外の工程は、色を選ぶ回を終えたら、手本から MISS より外れた画素だけを値ごとの色で 1 回塗って終える。
            # 前は選んだ色と外れたまま残し、残る数は色を選ぶ乱数で揺れた（416×608 の塗りで、手本と 16 より違う画素が
            # 種ごとに 108〜207。1024×1536 で 882〜1,020）
            miss = rnd + 1 == PASSES_MAX
            if miss:
                left = pending[err > MISS]
        pending = left
        rnd += 1
    if not inks:
        return
    tip = math.pi * rmin * rmin
    aim = goal.reshape(-1, 3).astype(np.float32)

    def seen_off(at, have):
        """画素 at に色 have（_features の形）を置いた見え方と、手本の絵の差"""
        return np.abs(base[at] * (1.0 - have[:, 3:4] / 255.0) + have[:, :3] - aim[at]).max(axis=1)
    at = np.flatnonzero(final >= 0)
    off = np.zeros(h * w, np.float32)
    off[at] = np.maximum(seen_off(at, _features(np.array(inks, np.float32))[final[at]]), FINISH - 0.5)

    def gap_of(at, have):
        """画素 at に色 have を置いた見え方と、筆に置かせたい値の差（なだらかな面では、粒をならした値との差も）。
        手本の絵との差が、選んだ色のとき（off）より広がって FINISH を超える色は、使えない（大きな差を返す）"""
        gap = np.maximum(_composite_err(feat[at], have, base[at]), _composite_err(fit[at], have, base[at]))
        return np.where(seen_off(at, have) > off[at], np.float32(1e3), gap)
    chosen, back = final.copy(), None
    for limit in DOT_LIMITS:
        before = final.copy()
        _join_dots(final.reshape(h, w), inks, gap_of, tip, max(1, int(round(rmin))), limit)
        _share_dots(final.reshape(h, w), inks, feat, gap_of, tip, float(radius) * MEND * REACH / 2, allow_white, limit, back)
        if not (watch or fine.any()):
            break
        # 段が目に付くのは、なだらかな面だけ。込み入った所まで戻すと、点の色が元のばらばらに戻った（768×768 の室内の影の切り抜きで、
        # 4 画素までのかけらが 1,171 から 1,981 に増えた）。段が出て戻した点は、差のもっと小さい色でもう一度そろえる
        # （同じ室内の 256×320 で、4 画素までのかけらが 930 から 843）
        back = np.flatnonzero(final != before)
        _undo_steps(final, before, inks, cur.reshape(-1, 3), base, glum, h, w, None if watch else fine)
        back = back[(final[back] == before[back]) & (before[back] == chosen[back])]
        if not watch or not len(back):
            break   # 膜でない工程は、もう一度そろえても点が減らなかった（320×380 の塗りで 805 と 829 本）
    yield from _paint_places(final.reshape(h, w), inks, *brush, rounds=rounds, pos=pos)


STEP_JUMP = 3.5  # _step_pixels: 重ねた見え方で、隣との明るさの差がこれを超える所を段とみる。測る物差しは 4 だが、レイヤーに置く
                 # 整数の値と下の見え方の丸めで、重ねた結果は見込みと 0.5 まで違う。4 ちょうどで見ると、見込みでは 4 の内の差が描いたあとに
                 # 4 を超えた（256×320 の仕上げで、見込みの段 3 画素が描いたあと 161 画素。3.5 で見ると 布 159 → 3・髪 88 → 6・動物 27 → 0。B-422）
STEP_FLAT = STEP_JUMP   # _step_pixels: 手本で隣との明るさの差がこれ以下の所だけ見る（手本にある縁は段にしない）。手本に 2〜3.5 の
                        # 浅い段がある所も、描いたあとに 3.5 を超えさせない。2 で見ると、工程の絵の浅い段が仕上げで 4 を超え、模型の絵と比べた
                        # 段の多くを占めた（256×320 で 金属 103 / 109、動物 153 / 247 画素。B-423）


def _step_pixels(lum: np.ndarray, glum: np.ndarray, h: int, w: int) -> np.ndarray:
    """重ねた見え方の明るさ lum（h*w）に、手本 glum に無い段のある画素の番号。段の両側のうち、手本との差の大きい方を返す。
    手本で隣どうしが平らな所は、なめらかな面の内でなくても見る（面の縁と細い所に残る点も段に見えた。flat_px に限ると、
    256×320 の仕上げで 布 345・髪 278・金属 258 画素が残り、限らないと 106・93・52）"""
    lm, gm = lum.reshape(h, w), glum.reshape(h, w)
    err = np.abs(lm - gm)
    out = np.zeros((h, w), bool)
    for ax in (0, 1):
        jr = np.abs(np.diff(lm, axis=ax))
        jt = np.abs(np.diff(gm, axis=ax))
        a = [slice(None)] * 2
        b = [slice(None)] * 2
        a[ax], b[ax] = slice(None, -1), slice(1, None)
        a, b = tuple(a), tuple(b)
        step = (jr > STEP_JUMP) & (jt <= STEP_FLAT)
        first = err[a] >= err[b]
        out[a] |= step & first
        out[b] |= step & ~first
    return np.flatnonzero(out.reshape(-1))


PALETTE_ERR = 0.03   # 色を選ぶ回で、選んだ色と FINISH より違う画素の割合がこれ以下になるまで色を増やす（私の推測）
PALETTE_K = (6, 10, 16, 24, 32, 48, 64)   # 試す色の数（私の推測）
STALL = 0.7          # 仕上げで、色を選ぶ回のあとに残る画素がこの割合を超えたら、同じ色の数では減らないとみて値ごとの色で合わせ切る（私の推測）
# 仕上げの広がりのまとめ方（_film_faces）。どれも私の推測の値で、手本との差の平均が前の仕上げを超えない所に決めた
FACE_COST = 25.0     # 筆 1 本と釣り合う差（色の差の 2 乗の和）。大きくすると筆が減り、手本との差が増える
FACE_FINER = 4.0     # 塗り残しと段を直す 2 回目からは、この倍ずつ細かく分ける
FACE_LEVELS = (1 / 64, 1 / 16, 1 / 4, 1 / 2, 1.0)   # 似ている組から先にまとめる（いきなり cost までまとめると、境を越えてまとまる）
PASSES_MAX = 3       # 色を選ぶ回の数（1 回目と、色を足す 2 回）。残りが無くなるまで回すと、仕上げで 1 画素ずつの点の
                     # ストロークが 3,979 → 10,224 本に増えた（剣士 877×620。細部の差は 4.47 → 4.21 だけ）
VALUE_SLACK = 1      # 仕上げで、レイヤーに置く値の丸めが重ねた見え方に足す差の見込み（0〜255。私の推測）
MISS = 2 * FINISH    # 仕上げ以外の工程で、色を選ぶ回のあとにも残さない手本との差（はっきり外れて見える）
REDO = FINISH        # 選んだ色とこれより違う画素だけ、次の回で色を足す（細部の色を手本に近づける。剣士の塗りで細部の差 3.46 → 2.45）
SETTLE = 2 * FINISH  # 面をならすとき、まわりの多い色に移してよい色の差（私の推測）


SMOOTH_RANGE = 12   # 仕上げで、手本の粒をならした明るさの、上下左右 2 画素までの十字の幅（一番明るい所と暗い所の差）がこれ以下の所を、なめらかな色の変化とみる（私の推測）


def _smooth_area(goal: np.ndarray) -> np.ndarray:
    """なめらかな色の変化の所（肌・地の色・空のグラデーション。bool の (h, w)）。形の縁・線・柄・髪の筋のように明るさが急に変わる所は入れない。
    なめらかな所の段は面の境が線に見えるが、細かく変わる所の FINISH の内の差は見分けられない"""
    lum = _blur(np.asarray(goal, np.float32) @ np.array([0.299, 0.587, 0.114], np.float32), 1)
    h, w = lum.shape
    pad = np.pad(lum, 2, mode="edge")   # 絵の端で反対の端の画素と比べない（np.roll は回り込む）
    hi, lo = lum.copy(), lum.copy()
    for dy, dx in ((-2, 0), (-1, 0), (1, 0), (2, 0), (0, -2), (0, -1), (0, 1), (0, 2)):
        r = pad[2 + dy:2 + dy + h, 2 + dx:2 + dx + w]
        hi = np.maximum(hi, r)
        lo = np.minimum(lo, r)
    return (hi - lo) <= SMOOTH_RANGE


def _settle(labels, pending, feat, centers, h, w):
    """色の面をならす: 画素の色の番号を、7×7 のまわりで一番多い色に替える（替えた色と SETTLE より違う画素は替えない）。
    模型の絵の粒が別の色の点の面になり、細い筆の短いストロークが増えるのを抑える"""
    k = len(centers)
    if k <= 1 or k > 96:
        return labels
    grid = np.full(h * w, -1, np.int64)
    grid[pending] = labels
    grid = grid.reshape(h, w)
    best = np.full((h, w), -1.0, np.float32)
    arg = np.zeros((h, w), np.int64)
    for j in range(k):
        m = grid == j
        if not m.any():
            continue
        ys, xs = np.nonzero(m)
        y0, y1, x0, x1 = max(0, ys.min() - 4), min(h, ys.max() + 5), max(0, xs.min() - 4), min(w, xs.max() + 5)
        c = _box(m[y0:y1, x0:x1].astype(np.float32), 3)
        sub = best[y0:y1, x0:x1]
        upd = c > sub
        sub[upd] = c[upd]
        arg[y0:y1, x0:x1][upd] = j
    new = arg.reshape(-1)[pending]
    ok = np.abs(feat[pending] - centers[new]).max(axis=1) <= SETTLE
    return np.where(ok, new, labels)


def _film_fit(q: np.ndarray, clear: bool):
    """広がりごとの膜の合わせ方。q は広がりごとの和 (画素の数, 手本の色 3, 下の色 3, 手本², 手本×下, 下²)。
    広がりを 1 色の膜（色 c、不透明度 a）で塗った見え方 下×(1 - a) + c×a が、手本に一番近くなる a と、そのときの差の 2 乗の和を返す。
    a は、色が 0〜255 に収まる一番透明な値より下げない（replay_job._layer_values と同じ向き）。clear を外すと不透明だけ"""
    n = q[:, :1]
    mt, mb = q[:, 1:4] / n, q[:, 4:7] / n
    vt = q[:, 7] - (q[:, 1:4] * mt).sum(axis=1)
    if not clear:
        return np.ones(len(q)), mt, mb, np.maximum(vt, 0.0)
    cv = q[:, 8] - (q[:, 1:4] * mb).sum(axis=1)
    vb = q[:, 9] - (q[:, 4:7] * mb).sum(axis=1)
    d = mt - mb
    least = np.where(d < 0, -d / np.maximum(mb, 1.0), d / np.maximum(255.0 - mb, 1.0)).max(axis=1)
    a = np.clip(1.0 - cv / np.maximum(vb, 1e-3), np.clip(least, 1 / 255, 1.0), 1.0)
    return a, mt, mb, np.maximum(vt - 2 * (1 - a) * cv + (1 - a) ** 2 * vb, 0.0)


def _film_faces(goal, base, pending, h, w, cost: float, clear: bool, allow_white: bool):
    """仕上げの塗る所（pending）を、1 色の膜の 1 本で塗れる広がりに分ける。返すのは画素ごとの広がりの番号と、広がりごとの (R, G, B, A)。
    1 画素から始めて、隣どうしの広がりを、まとめたときに増える手本との差（2 乗の和）が cost より小さい組から順にまとめる。
    cost は筆 1 本と釣り合う差で、筆を 1 本増やしても差がそれだけ減らない所は分けない。
    前は画素ごとの膜の値だけで色を選んだ（4,096 色まで）。膜の値は模型の絵の粒で 1 画素ごとに揺れるので、同じ面の隣り合う画素が別の色に
    分かれ、300×300 の 7.7 万画素を 4.0 万本、1 本 1 画素（中央）の筆で塗り、実寸の仕上げが 1 時間半を超えた（B-580）"""
    at = np.full(h * w, -1, np.int64)
    at[pending] = np.arange(len(pending))
    at = at.reshape(h, w)
    pairs = []
    for one, two in ((at[:, :-1], at[:, 1:]), (at[:-1], at[1:]), (at[:-1, :-1], at[1:, 1:]), (at[:-1, 1:], at[1:, :-1])):
        m = (one >= 0) & (two >= 0)
        pairs.append(np.stack([one[m], two[m]]))
    one, two = np.concatenate(pairs, axis=1)
    t, b = goal[pending].astype(np.float64), base[pending].astype(np.float64)
    q = np.concatenate([np.ones((len(t), 1)), t, b, (t * t).sum(axis=1, keepdims=True), (t * b).sum(axis=1, keepdims=True),
                        (b * b).sum(axis=1, keepdims=True)], axis=1)
    labels, err = np.arange(len(pending)), np.zeros(len(pending))
    rng = np.random.default_rng(3)
    level = 0
    more = _film_fit(q[one] + q[two], clear)[3]   # 組ごとの、まとめたときに増える差。広がりの変わった組だけを測り直す
    packed = len(one)
    while len(one):
        k = len(q)
        near = np.flatnonzero(more < cost * FACE_LEVELS[level])
        if len(near) < 0.01 * k:
            level += 1
            if level == len(FACE_LEVELS):
                break
            continue
        # 互いに一番近い組と、その組のどちらかが一番近い隣の広がりを、1 回でまとめる。組だけを 1 つずつまとめると、広い平らな面が
        # 1 回に 1 つしか隣を取り込めず、なめらかな 1200×1600 の絵で 8,755 回・292 秒かかった。
        # 同じ近さが並ぶ所は、わずかな揺れで組を決める（番号の順だと 1 回に少ししかまとまらない）
        near = near[np.argsort(more[near] + rng.random(len(near)) * cost * 0.02)[::-1]]
        a, c = one[near], two[near]
        rank = np.arange(len(near), 0, -1)
        best = np.zeros(k, np.int64)
        best2 = np.zeros(k, np.int64)
        best[a] = rank      # 遠い組から順に書くので、最後に残るのは一番近い組
        best2[c] = rank
        best = np.where((best2 > 0) & ((best == 0) | (best2 < best)), best2, best)
        me = np.arange(k)
        has = best > 0
        beside = me.copy()   # 広がりごとの、一番近い隣
        beside[has] = (a + c)[len(near) - best[has]] - me[has]
        pair = has & (best[beside] == best)
        core = np.where(pair, np.minimum(me, beside), me)
        to = np.where(has & ~pair & pair[beside], core[beside], core)
        # 隣をまとめて取り込んで、差が 1 つあたりの境を超えて増える所は、組だけをまとめる
        joined = np.stack([np.bincount(to, q[:, i], k) for i in range(q.shape[1])], axis=1)
        joined[joined[:, 0] == 0, 0] = 1.0
        worse = _film_fit(joined, clear)[3] - np.bincount(to, err, k)
        to = np.where((worse > cost * FACE_LEVELS[level] * (np.bincount(to, minlength=k) - 1))[to], core, to)
        grew = np.bincount(to, minlength=k) > 1
        stay = np.flatnonzero(to == me)
        to = (np.cumsum(to == me) - 1)[to]
        grew = grew[stay]
        k = len(stay)
        q = np.stack([np.bincount(to, q[:, i], k) for i in range(q.shape[1])], axis=1)
        err = np.where(grew, 0.0, err[stay])
        err[grew] = _film_fit(q[grew], clear)[3]
        labels = to[labels]
        one, two = to[one], to[two]
        m = one != two
        one, two, more = one[m], two[m], more[m]
        if len(one) < 0.6 * packed or len(one) > 8 * k:
            # まとまって重なった組を 1 つにする（毎回そろえると、並べ替えが手間の半分を占めた）
            _, m = np.unique(np.minimum(one, two) * k + np.maximum(one, two), return_index=True)
            one, two, more = one[m], two[m], more[m]
            packed = len(one)
        m = np.flatnonzero(grew[one] | grew[two])
        more[m] = _film_fit(q[one[m]] + q[two[m]], clear)[3] - err[one[m]] - err[two[m]]
    a, mt, mb, _err = _film_fit(q, clear)
    a = np.clip(np.ceil(a * 255.0 - 1e-6), 1, 255)
    rgb = np.clip(mb + (mt - mb) * (255.0 / a)[:, None], 0, 255)
    feat = np.concatenate([rgb * (a / 255.0)[:, None], a[:, None]], axis=1)
    return labels, [_paint_value(f, allow_white) for f in feat]


def _composite_err(fx: np.ndarray, fc: np.ndarray, base: np.ndarray) -> np.ndarray:
    """画素の値 fx の代わりに色 fc（どちらも _features の形）を置いたとき、下の見え方 base に重ねた結果がどれだけ違うか（各色の最大）。
    重ねた結果は base × (1 - α) + 色 × α で、_features の色は 色 × α なので、差は (色 × α の差) - base × (α の差)"""
    da = (fc[:, 3:4] - fx[:, 3:4]) / 255.0
    return np.abs(fc[:, :3] - fx[:, :3] - base * da).max(axis=1)


def _box(a: np.ndarray, r: int) -> np.ndarray:
    """箱の中の和（1 回だけのならし）"""
    out = a.astype(np.float64)
    for axis in (0, 1):
        n = out.shape[axis]
        pad = [(0, 0)] * out.ndim
        pad[axis] = (r + 1, r)
        c = np.cumsum(np.pad(out, pad), axis=axis)
        out = np.take(c, np.arange(2 * r + 1, 2 * r + 1 + n), axis=axis) - np.take(c, np.arange(0, n), axis=axis)
    return out.astype(np.float32)


def _features(v: np.ndarray) -> np.ndarray:
    """(R, G, B, A) を、色の近さを測る形（色に不透明度を掛けた物と不透明度）にする。薄い膜どうしは色が違っても近い"""
    a = v[:, 3:4] / 255.0
    return np.concatenate([v[:, :3] * a, v[:, 3:4]], axis=1).astype(np.float32)


def _value_of(f: np.ndarray) -> tuple:
    """_features の形から、レイヤーに置く (R, G, B, A)"""
    a = float(np.clip(round(float(f[3])), 1, 255))
    rgb = np.clip(np.round(f[:3] * 255.0 / a), 0, 255)
    return (int(rgb[0]), int(rgb[1]), int(rgb[2]), int(a))


def _paint_value(f: np.ndarray, allow_white: bool) -> tuple:
    """面に置く筆の色。紙の白を置けない工程（allow_white でない）の不透明な色は、紙の白とみる明るさ（PAPER）に届かせない。
    紙の白に近い面（手本は 243 ほどの明るい灰色）の色を平均で選ぶと 250 を超え、塗りだけの見え方に紙の見える穴が開いた（#465）"""
    value = _value_of(f)
    if not allow_white and value[3] == 255 and min(value[:3]) >= PAPER:
        value = (*(min(v, PAPER - 1) for v in value[:3]), 255)
    return value


def _assign(x: np.ndarray, centers: np.ndarray) -> np.ndarray:
    out = np.empty(len(x), np.int64)
    cn = (centers * centers).sum(axis=1)
    for i in range(0, len(x), 65536):
        part = x[i:i + 65536]
        out[i:i + 65536] = np.argmin(cn[None, :] - 2.0 * part @ centers.T, axis=1)
    return out


def _kmeans(x: np.ndarray, k: int, rng, iters: int = 8, start=None) -> np.ndarray:
    """x を k 色に分けた真ん中の色。start（前に選んだ、k より少ない色）があれば、それに色を足して始める"""
    sample = x if len(x) <= 20000 else x[rng.choice(len(x), 20000, replace=False)]
    # 始めの中心は、遠い画素ほど選ばれやすくする（k-means++）
    if start is None:
        centers = [sample[rng.integers(len(sample))]]
        d = ((sample - centers[0]) ** 2).sum(axis=1)
    else:
        centers = list(start)
        d = ((sample - start[_assign(sample, start)]) ** 2).sum(axis=1)
    cols = sample.T
    for _ in range(len(centers), k):
        c = np.cumsum(d, dtype=np.float64)
        if c[-1] <= 0:
            break
        new = sample[min(int(np.searchsorted(c, rng.random() * c[-1], side="right")), len(sample) - 1)]
        centers.append(new)
        far = np.zeros(len(sample), np.float32)
        for j in range(len(cols)):
            t = cols[j] - new[j]
            far += t * t
        np.minimum(d, far, out=d)
    c = np.array(centers, np.float32)
    was = None
    for _ in range(iters):
        lab = _assign(sample, c)
        if was is not None and np.array_equal(lab, was):
            break
        was = lab
        n = np.bincount(lab, minlength=len(c))
        some = n > 0
        for j in range(c.shape[1]):
            c[some, j] = np.bincount(lab, weights=cols[j], minlength=len(c))[some] / n[some]
    return c


def _unique_rows(x: np.ndarray):
    """x を丸めた行ごとの種類と、行ごとの番号（np.unique(axis=0) と同じ並び）。
    4 つの値を 1 つの 64 bit の数に詰めて 1 列で比べる。np.unique(axis=0) は行を構造体として並べ替え、その間 GIL を
    握ったままになり、裏の計算が画面のスレッドを 0.3 秒（CI では 0.8 秒）止めた"""
    r = np.round(np.asarray(x)).astype(np.int64)
    if r.ndim != 2 or r.shape[1] > 4 or len(r) == 0 or r.min() < -32768 or r.max() > 32767:
        u, inv = np.unique(r.astype(np.int32), axis=0, return_inverse=True)
        return u, inv.reshape(-1)
    key = np.zeros(len(r), np.uint64)
    for j in range(r.shape[1]):
        key = (key << np.uint64(16)) | (r[:, j] + 32768).astype(np.uint64)
    ukey, first, inv = np.unique(key, return_index=True, return_inverse=True)
    return r[first].astype(np.int32), inv.reshape(-1)


def _palette(x: np.ndarray, rng, tol: float = FINISH, counts: tuple = PALETTE_K):
    """x（画素の _features）から選ぶ色と、画素ごとの色の番号。値の種類が少なければ、値ごとに 1 色にする。
    色の数は、選んだ色と tol より違う画素が PALETTE_ERR 以下になるまで増やす（仕上げは _film_faces が選ぶ）"""
    uniq, inv = _unique_rows(x)
    inv = inv.reshape(-1)
    if len(uniq) <= counts[0]:
        return uniq.astype(np.float32), inv
    best = None
    # 色の数が足りるかは、画素を等間隔に抜いた物で見る（色の数ごとに全部の画素を測ると、描き始めるまでの計算が延びた）
    each = max(1, len(x) // 40000)
    some, some_tol = x[::each], tol[::each] if np.ndim(tol) else tol
    for k in counts:
        if k >= len(uniq):
            return uniq.astype(np.float32), inv
        # 色の数を増やすときは、前の数で選んだ色に足して始める（初めから選び直すと、描き始めるまでの計算の多くを占めた）
        c = _kmeans(x, k, rng, start=best)
        best = c
        if (np.abs(some - c[_assign(some, c)]).max(axis=1) > some_tol).mean() <= PALETTE_ERR:
            break
    return best, _assign(x, best)


def min_radius(w: int, h: int) -> float:
    """一番細い筆の半径。絵の大きさに比例させる（832×1216 で 1.6 画素、1024×1536 で 2 画素。1 画素より細くしない）"""
    return max(1.0, min(w, h) * MIN_SHARE)


def _ladder(radius: float, rmin: float) -> tuple:
    """太い筆から細い筆への半径の段。一番太いのが radius、一番細いのが rmin"""
    out, r = [], float(radius)
    while r > rmin * 1.3:
        out.append(r)
        r *= STEP_DOWN
    out.append(float(rmin))
    return tuple(out)


def _detail_cap(goal: np.ndarray, radius: float, rmin: float) -> np.ndarray:
    """画素ごとの筆の半径の上限（h, w）。手本の色の変わり目が込み入った所（顔・手・小物・模様）ほど細くする。
    面の幅が広くても、まわりに色の変わり目が多い所を太い筆で塗ると、細部を一度に塗りつぶす動きになる"""
    g = _blur(goal.astype(np.float32), 1)
    edge = np.zeros(goal.shape[:2], np.float32)
    dy = np.abs(np.diff(g, axis=0)).max(axis=2) > DETAIL_EDGE
    dx = np.abs(np.diff(g, axis=1)).max(axis=2) > DETAIL_EDGE
    edge[1:] += dy
    edge[:, 1:] += dx
    dense = _blur(np.minimum(edge, 1.0), max(1, int(round(radius / 2))))
    return np.clip(radius * (1.0 - dense / DETAIL_DENSE), rmin, radius).astype(np.float32)


def _inside_dist(m: np.ndarray, cap: float) -> np.ndarray:
    """m（bool の (h, w)）の中の画素から、m の外の一番近い画素までの距離（ユークリッド。cap + 1 で頭打ち）。外の画素は 0。
    配列の端は外とみない（絵の端まで続く面は、端の先にも続くとみる）。使うのは numpy だけ"""
    h, w = m.shape
    big = float(int(cap) + 2)
    # 縦の距離は、上と下の一番近い外の行までの数を、行の番号の累積の最大で一度に求める（行ごとに回すと面の数 × 行の数の手間）
    rows = np.arange(h, dtype=np.int64)[:, None]
    far = h + int(big) + 1
    above = np.maximum.accumulate(np.where(m, -far, rows), axis=0)
    below = np.minimum.accumulate(np.where(m, h - 1 + far, rows)[::-1], axis=0)[::-1]
    g = np.minimum(np.minimum(rows - above, below - rows), big).astype(np.float32)
    g2 = g * g
    d2 = g2.copy()
    for dx in range(1, int(big) + 1):
        if dx * dx >= float(d2.max()):
            break   # これより横に離れた外の画素は、どの画素の一番近い外にもならない
        add = np.float32(dx * dx)
        np.minimum(d2[:, dx:], g2[:, :-dx] + add, out=d2[:, dx:])
        np.minimum(d2[:, :-dx], g2[:, dx:] + add, out=d2[:, :-dx])
    return np.sqrt(d2)


def _room(m: np.ndarray, radius: float, rmin: float) -> np.ndarray:
    """面 m（bool）の画素ごとの、筆の丸が収まる半径。面の幅は、面のすき間（GAP × 一番細い筆の半径まで）を埋めた形で測る。
    模型の絵の粒で、1 色の面は同じ色の画素の散らばりになる。散らばりの画素だけで幅を測ると、広い面も細い所に数えて
    一番細い筆で点ごとに塗った（256×384 の塗りの工程で、6 割の画素を半径 1 の筆で塗り、ストロークが 7,000 本を超えた）。
    人は、その色の広がりを見て筆を選ぶ（筆は 1 色の面の中だけに色を置くので、すき間には置かない）"""
    g = max(1, int(round(GAP * rmin)))
    # 広がり: まわり（半径 g ほど）の SPREAD 以上がその色の所。すき間を太らせて埋めるだけだと、散らばりに 1 つ穴が残るだけで
    # 広い面の幅が穴までの距離に縮んだ。広がりは面の縁から g ほど外へ出るので、測った幅から g を引く
    grown = m | (_blur(m.astype(np.float32), g) >= SPREAD)
    return np.maximum(_inside_dist(grown, radius + g) - g, 0.0)


DOT_LIMIT = FINISH - 1   # _join_dots: 小さなかけらを隣の面の色で塗ってよい、手本との差の上限。描き終わりに FINISH より違う画素を増やさない（1 は丸めの分）
DOT_LIMITS = (DOT_LIMIT, 4)   # plan: 点の色をそろえるときに試す、手本との差の上限（段が出て戻した点は、次の小さい上限で。私の推測）
DOT_STEP = 6         # _share_dots: 隣の面の色に合わないかけらの色をそろえる刻み（重ねた見え方で差が 6 ほどまで。私の推測）
PLACE_PX = 200       # _paint_places: 画素の数がこれより多く、幅のある面を、筆を選んで塗る面にする。残りは、囲む面のあとに続けて塗るかけら
WAIT_SHARE = 0.8     # _wait_on: かけらのまわりの面の、この割合を塗り終えたら、そのかけらを塗る（私の推測）
INNER_SHARE = 0.4    # _paint_places: 太い筆の丸のこの割合までの広さの面は、囲む面のあとに続けて塗る（私の推測）
PLACE_THIN = 6.0     # _paint_places: 画素の数が、幅の半分の 2 乗のこの倍以上で、幅の半分が一番細い筆の 2 倍までの面は、筋とみる
UNDER_PX = 400       # _paint_places: 広い面の筆が下にも色を置く、面の中と縁のかけらの画素の数の上限（100 では 320×380 の塗りの塗り漏れが 75 から 388 に増えた。
                     # 上限が無いと、壁の色が脚の上へはみ出した）
CLOSED = 0.6         # _paint_places: 広い面の縁の、この割合の相手を塗り終えたら、広さの順より先に塗る（私の推測）
LINK = 3.0           # _paint_places: 同じ色のかけらを 1 つの所にまとめる近さ（残りの筆の一番太い半径の何倍か。私の推測）
NEAR_WORK = 512      # _paint_places: 次のかけらを選ぶとき、一度に見る近いかけらの数
OPENING = 1 / 40     # plan: 一番広い面がこの割合（絵の広さの何倍か）より広ければ、残りの色を決める前に塗り始める（私の推測）
LEAD_SHARES = (1 / 200, 1 / 40)   # _paint_places: 同じくらいの広さとみる区切り（絵の広さの何倍か）。広い組から、組の中は近い順に塗る


def _pieces(final, gap: int = 2):
    """同じ色の番号の、つながった広がり（gap - 1 画素の隙間は越える）の番号（h, w。塗らない所は -1）と、広がりの数"""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    h, w = final.shape
    at = np.arange(h * w, dtype=np.int32).reshape(h, w)
    ones, twos = [], []
    for dy, dx in ((0, 1), (1, 0), (1, 1), (1, -1), (0, 2), (2, 0), (1, 2), (1, -2), (2, 1), (2, -1), (2, 2), (2, -2)):
        if dy >= h or abs(dx) >= w or max(dy, abs(dx)) > gap:
            continue
        a = (slice(0, h - dy), slice(max(0, -dx), w - max(0, dx)))
        b = (slice(dy, h), slice(max(0, dx), w - max(0, -dx)))
        same = (final[a] == final[b]) & (final[a] >= 0)
        ones.append(at[a][same])
        twos.append(at[b][same])
    one, two = np.concatenate(ones), np.concatenate(twos)
    _n, lab = connected_components(coo_matrix((np.ones(len(one), bool), (one, two)), shape=(h * w, h * w)), directed=False)
    px = np.flatnonzero(final.reshape(-1) >= 0)
    out = np.full(h * w, -1, np.int64)
    if not len(px):
        return out.reshape(h, w), 0
    _u, inv = np.unique(lab[px], return_inverse=True)
    out[px] = inv.reshape(-1)
    return out.reshape(h, w), len(_u)


def _depths(owner, n: int, top: int) -> np.ndarray:
    """広がりごとの幅の半分（画素。top で頭打ち）。まわり 4 画素が同じ広がりの画素だけを残すのを繰り返す"""
    deep = np.ones(n, np.int64)
    inner = np.pad(owner, 1, constant_values=-1)
    core = inner >= 0
    for k in range(2, top + 1):
        same = core.copy()
        for ax, by in ((0, 1), (0, -1), (1, 1), (1, -1)):
            same &= np.roll(core, by, ax) & (np.roll(inner, by, ax) == inner)
        core = same
        deep[np.unique(inner[core])] = k
    return deep


def _join_dots(final, inks, gap_of, tip: float, thin: int, limit: float = DOT_LIMIT):
    """一番細い筆の穂先（tip 画素）に収まる小さなかけらと、幅の半分が thin までの細い筋の画素を、隣の面の色の番号にする（final を
    書き換える）。替えてよいのは、手本との差が limit を超えない隣の色だけ。色を選ぶ回は手本と違う画素を 1 つずつ別の色で拾うので、
    面の中に見分けられない 1〜数画素の点が散り、点ごとに筆を置いた（768×1152 の塗りの工程で 4,012 本）。
    gap_of(画素の番号, 色) は、その色を置いた見え方と手本の差。先に筋と小さな面を画素ごとに、次に残ったかけらをまとめる"""
    h, w = final.shape
    ink = _features(np.array(inks, np.float32))
    for strips in (True, False):
        lab, n = _pieces(final)
        if not n:
            return
        few = np.bincount(lab[lab >= 0], minlength=n) <= (PLACE_PX if strips else tip)
        if strips:
            few |= _depths(lab, n, thin + 1) <= thin
        dots = few[lab] & (lab >= 0)
        ys, xs = np.nonzero(dots)
        faces = np.where(dots, -1, final)
        best = np.full(len(ys), np.nextafter(np.float32(limit), np.float32(np.inf)), np.float32)
        to = final[ys, xs].copy()
        for dy in range(-2, 3):
            for dx in range(-2, 3):
                yy, xx = ys + dy, xs + dx
                at = np.flatnonzero((yy >= 0) & (yy < h) & (xx >= 0) & (xx < w))
                c = faces[yy[at], xx[at]]
                at, c = at[c >= 0], c[c >= 0]
                if not len(at):
                    continue
                err = gap_of(ys[at] * w + xs[at], ink[c])
                ok = err < best[at]
                best[at[ok]], to[at[ok]] = err[ok], c[ok]
        final[ys, xs] = to


SHARE_INKS = 256     # _share_dots: 試す色の数の上限（私の推測）


def _share_dots(final, inks, want, gap_of, tip: float, near: float, allow_white, limit: float = DOT_LIMIT, only=None):
    """隣の面の色に合わない小さなかけら（tip 画素まで）の色を、なるべく少ない色にそろえる（final を書き換え、色を inks に足す）。
    色は、選んだ色とかけらの色を DOT_STEP の刻みにした色から、手本との差が limit を超えずに多くのかけらを塗れる物を順に選ぶ。
    同じ色のかけらは、近くの物を 1 本の筆で続けて塗れる。色が 1 つずつ違うと、1〜数画素ごとに筆を上げて色を替える点の筆になった
    （768×768 の室内の影で、4 画素までの筆が 2,889 本）。
    only（画素の番号）を渡すと、その画素のあるかけらだけの色を替える（そろえ終えたかけらを、小さい limit でばらさない）"""
    lab, n = _pieces(final)
    if not n:
        return
    few = np.bincount(lab[lab >= 0], minlength=n) <= tip
    rest = np.flatnonzero((few[lab] & (lab >= 0)).reshape(-1))
    if not len(rest):
        return
    flat = final.reshape(-1)
    tried, times = np.unique(flat[rest], return_counts=True)
    if only is not None:
        again = np.zeros(n, bool)
        again[lab.reshape(-1)[only]] = True
        rest = rest[again[lab.reshape(-1)[rest]]]
        if not len(rest):
            return
    _u, who = np.unique(lab.reshape(-1)[rest], return_inverse=True)   # かけらの番号
    who = who.reshape(-1)
    much = np.bincount(who)
    old = _features(np.array([inks[c] for c in tried[np.argsort(-times)][:SHARE_INKS // 2]], np.float32))
    snap = np.round(want[rest] / DOT_STEP) * DOT_STEP
    snap[:, 3] = np.minimum(np.ceil(want[rest, 3] / DOT_STEP) * DOT_STEP, 255)   # 不透明な色は 255 のまま（四捨五入の 252 は下が透けた）
    uniq, inv = _unique_rows(snap)
    uniq = uniq[np.argsort(-np.bincount(inv.reshape(-1)))][:SHARE_INKS - len(old)].astype(np.float32)
    values = list(dict.fromkeys(_paint_value(f, allow_white) for f in np.concatenate([old, uniq])))
    ink = _features(np.array(values, np.float32))
    fits = np.zeros((len(much), len(ink)), bool)
    for c in range(len(ink)):
        good = gap_of(rest, ink[c:c + 1]) <= limit
        fits[:, c] = np.bincount(who[good], minlength=len(much)) == much
    pick = np.full(len(much), -1, np.int64)
    count, open_ = fits.sum(axis=0), fits.copy()
    while count.max() > 1:
        c = int(np.argmax(count))
        got = np.flatnonzero(open_[:, c])
        pick[got] = c
        count = count - open_[got].sum(axis=0)
        open_[got] = False
    # 選んだ色の中で、まわり（near 画素の内）のかけらと一番多くそろう色に替える（近くのかけらを同じ 1 本で塗れるように）
    some = np.flatnonzero(np.bincount(pick[pick >= 0], minlength=len(ink)))
    if len(some):
        from scipy.sparse import coo_matrix
        from scipy.spatial import cKDTree
        w = final.shape[1]
        at = np.stack([np.bincount(who, weights=rest % w), np.bincount(who, weights=rest // w)], axis=1) / much[:, None]
        pairs = cKDTree(at).query_pairs(near, output_type="ndarray")
        one, two = np.concatenate([pairs, pairs[:, ::-1]]).T
        can = fits[:, some].astype(np.float32)
        votes = coo_matrix((np.ones(len(one), np.float32), (one, two)), shape=(len(much),) * 2).tocsr() @ can
        for _ in range(3):
            best = np.where(can > 0, votes, -1.0).argmax(axis=1)
            now = np.zeros_like(can)
            has = can.any(axis=1)
            now[has, best[has]] = 1.0
            votes = coo_matrix((np.ones(len(one), np.float32), (one, two)), shape=(len(much),) * 2).tocsr() @ now
        pick[has] = some[best[has]]
    new = pick[who]
    flat[rest[new >= 0]] = new[new >= 0] + len(inks)
    inks.extend(values)


def _undo_steps(final, before, inks, seen, base, glum, h, w, where=None):
    """色を替えたかけら（_join_dots・_share_dots）のうち、手本に無い段（_step_pixels）を足した画素を、選んだ色（before）に戻す。
    なめらかな所の 1 画素の差は手本との差が小さくても段に見え、256×256 の布の明暗の膜で段が 3 から 1,834 画素に増えた。
    where（bool の h*w）を渡すと、その中の画素だけを戻す"""
    from scipy.ndimage import maximum_filter
    ink = np.array(inks, np.float32)
    lum = np.array([0.299, 0.587, 0.114], np.float32)

    def light(at, which):
        rgba = ink[which[at]]
        al = rgba[:, 3] / 255.0
        return below[at] * (1 - al) + (rgba[:, :3] @ lum) * al

    def steps(look):
        out = np.zeros((h, w), bool)
        out.reshape(-1)[_step_pixels(look, glum, h, w)] = True
        return out
    below = base @ lum
    was = seen.astype(np.float32) @ lum   # 塗り終えた見え方の明るさ
    at = np.flatnonzero(before >= 0)
    was[at] = light(at, before)
    old, now = steps(was), was.copy()
    at = np.flatnonzero(final != before)
    now[at] = light(at, final)
    while True:
        moved = (final != before).reshape(h, w)
        # 段は 2 画素の間に出来る。段の画素が替えた画素ならその画素だけを、替えていない画素なら隣の替えた画素を戻す（どちらも戻すと、
        # 160×200 の仕上げで、そろえたかけらが 658 から 2,704 に戻った）。戻すたびに替えた画素が減るので、必ず終わる
        new = steps(now) & ~old
        mine = new & moved
        back = (mine | maximum_filter(new & ~mine, 3) & moved).reshape(-1)
        if where is not None:
            back &= where
        if not back.any():
            return
        final[back], now[back] = before[back], was[back]


def _paint_places(final, inks, goal, radius, sizes, flows, rng, w, h, under, rmin, cap, fine, fit, laid_ink, rounds=None,
                  pos=None, opening: bool = False):
    """画素ごとの色の番号 final（-1 は塗らない）を、つながった面ごとに塗り切る運び。人の塗り方と同じく、面を 1 つ選び、太い筆で中を塗り、
    縁と残りを続けて細い筆で塗ってから（_paint_face）、近くの面へ移る。広い面の中と縁にあるかけら（色の境のぼけ・粒・小物）の下も、
    先にその面の色で塗り広げ、かけらはまわりを塗り終えたときに上から塗る。筆を上げたとき、塗った面の中と縁に紙と前の色が見えない。
    前は色と筆の太さの組ごとに絵じゅうを回った。768×1152 の塗りの工程で、置く筆の道のり 6.4 万画素に対して、上げて運ぶ
    道のりが 189 万画素あり、面の中の漏れは後の色と後の回の番まで残った。
    fine は広いなだらかな面（_wide_smooth）の画素、fit は画素ごとの色（_near_tone）。なだらかな面の筆は、まだ塗っていない隣の段へ
    はみ出して塗る（あとの段の筆が上から塗る。段の形に切り抜いた筆の跡にしない）。
    laid_ink（h*w）には、筆が置いた色の番号を書く。rounds の最後には、上から塗り直す画素の数を足す。opening は、一番広い面だけを塗って終える。
    返すのは、最後の筆の位置"""
    from scipy.ndimage import distance_transform_edt
    owner, n = _pieces(final)
    if not n:
        return pos
    flat = owner.reshape(-1)
    px = np.flatnonzero(flat >= 0)
    me = flat[px]
    size = np.bincount(me, minlength=n)
    thin = max(1, int(round(2 * rmin)))
    deep = _depths(owner, n, thin + 2)
    wide = (size > PLACE_PX) & ~((deep <= thin) & (size >= PLACE_THIN * deep ** 2))
    hi = max(rmin, float(radius) * MEND)
    # 広い面の筆が下に色を置いてよいのは、点と、細い筋だけ。大きなかけらの下まで塗ると、壁の色が脚や靴下の上へ、髪の色が窓の上へ
    # はみ出して見えた
    slight = (owner >= 0) & ((size <= UNDER_PX) | (deep <= thin))[owner]
    group = _same_ink_near(owner, final, wide, LINK * hi)
    if group is not None:
        owner = np.where(owner >= 0, group[owner], -1)
        me, n = group[me], int(group.max()) + 1
        size, wide = np.bincount(me, minlength=n), np.bincount(group, weights=wide, minlength=n) > 0
    by = np.argsort(me, kind="stable")
    px, me = px[by], me[by]
    cuts = np.searchsorted(me, np.arange(n + 1))
    first = px[cuts[:-1]]
    ys, xs = px // w, px % w
    boxes = np.stack([np.minimum.reduceat(ys, cuts[:-1]), np.maximum.reduceat(ys, cuts[:-1]),
                      np.minimum.reduceat(xs, cuts[:-1]), np.maximum.reduceat(xs, cuts[:-1])], axis=1).astype(float)
    colors = final.reshape(-1)[first]
    # 広い面に囲まれた中くらいの面（顔の中の頬、服の中のしわ）も、囲む面のあとに続けて塗る。広さの順まで残すと、塗った面の中に穴に見えた
    lead = wide & (size > INNER_SHARE * math.pi * radius ** 2)
    waits, after = _wait_on(owner, lead)
    beneath, bits = None, slight & ~lead[owner]
    if lead.any():
        # かけらの画素ごとの、一番近い広い面。その面の筆が、筆の半径まで先に塗り広げる（そこへ届かない細い筋の先は、筋の番まで残る）
        far, (iy, ix) = distance_transform_edt(~(lead[owner] & (owner >= 0)), return_indices=True)
        small = np.flatnonzero((bits & (far <= radius)).reshape(-1))
        whose = owner[iy, ix].reshape(-1)[small]
        by = np.argsort(whose, kind="stable")
        small, whose = small[by], whose[by]
        beneath = (small, np.searchsorted(whose, np.arange(n + 1)))
    bare = (final.reshape(-1) >= 0) & (laid_ink < 0)   # まだどの筆も色を置いていない画素
    mask = np.zeros((h, w), bool)

    def nearest(some, color=None):
        if pos is None or len(some) < 2:
            return 0
        q = boxes[some]
        dy = np.maximum(np.maximum(q[:, 0] - pos[1], pos[1] - q[:, 1]), 0)
        dx = np.maximum(np.maximum(q[:, 2] - pos[0], pos[0] - q[:, 3]), 0)
        # 筆を上げずに続けられる近さ（hi × REACH）に同じ色があれば、それを先に塗る（色を替えるたびに筆を上げるので）
        other = colors[some] != color if color is not None else 0
        return int(np.argmin(np.hypot(dx, dy) + hi * REACH * other))

    def paint(i, down):
        idx = px[cuts[i]:cuts[i + 1]]
        idx = idx[laid_ink[idx] != colors[i]]   # 先に塗った面（opening）と、隣の面の筆が同じ色で置いた所は、もう塗らない
        value = inks[colors[i]]
        near = over = None
        if lead[i] and beneath is not None:
            small, ends = beneath
            more = small[ends[i]:ends[i + 1]]
            # 隣の面との間の細い筋は、先に塗る面が隣の際まで塗り広げる（半分だけ塗ると、隣の番まで紙の白い筋が残った）
            y0, y1, x0, x1 = (int(v) for v in boxes[i])
            y0, x0, m = max(0, y0 - int(hi) - 1), max(0, x0 - int(hi) - 1), int(hi) + 2
            sl = (slice(y0, y1 + m), slice(x0, x1 + m))
            by, bx = np.nonzero(bits[sl] & bare.reshape(h, w)[sl] & (distance_transform_edt(owner[sl] != i) <= hi))
            idx = np.unique(np.concatenate([idx, more[bare[more]], (by + y0) * w + bx + x0]))
        if wide[i] and fine is not None and fine[first[i]]:
            near = _near_tone(fine.reshape(h, w), fit, _features(np.array([value], np.float32))[0])
            over = bare.reshape(h, w) & (fine.reshape(h, w) | bits)
            over.reshape(-1)[idx] = False

            def spill(y0, y1, x0, x1, tone=near):
                return bits[y0:y1, x0:x1] | tone(y0, y1, x0, x1)
        if not len(idx):
            return
        mask.reshape(-1)[idx] = True   # 塗った画素から False へ戻る（塗り終えると全部 False）
        for event in _paint_face(mask, value, goal, radius, sizes if wide[i] else (), flows, rng, pos, w, h, under,
                                 at=(idx // w, idx % w), rmin=rmin, cap=cap, near=near, down=down):
            if over is not None and event[0] == "move" and event[3]:
                a, b, r = event[3][0]
                more = _seg(over, a, b, r, w, h, keep=spill)
                if len(more):
                    event = (*event[:2], np.concatenate([event[2], more]), *event[3:])
            if event[0] == "move":
                bare[event[2]] = False
                laid_ink[event[2]] = colors[i]
                if rounds:
                    rounds[-1] += int((final.reshape(-1)[event[2]] != colors[i]).sum())   # あとで上から塗る所は 2 回置く
            yield event

    tier = np.digitize(size, [h * w * k for k in LEAD_SHARES])
    beside = _beside(owner, lead)
    done = np.zeros(n)   # 面ごとの、縁の相手（広い面は広い面どうし、かけらはかけらどうし）のうち塗り終えた割合
    beside.update(_beside(owner, ~lead))
    turn = sorted((i for i in range(n) if lead[i]), key=lambda i: -size[i])
    ready = np.flatnonzero(~lead & (waits <= 0))   # 広い面に触れない所
    begun = None   # 先に塗った面（opening）。残りを塗って、その面のかけらから続ける
    if turn and (laid_ink >= 0).any():
        begun = max(turn, key=lambda i: int((laid_ink[px[cuts[i]:cuts[i + 1]]] == colors[i]).sum()))
    queued = np.zeros(n, bool)   # 塗る番の来たかけら
    last = None
    while turn or len(ready):
        if turn:
            # まわりをほとんど塗り終えた面を先に塗る（広さの順まで残すと、塗った面の間に白い穴と筋に見えた）。無ければ広い組から
            some = [i for i in turn if done[i] >= CLOSED] or [i for i in turn if tier[i] == tier[turn[0]]]
            i = some[nearest(some)]
            if begun is not None:
                i, begun = begun, None
            turn.remove(i)
        else:
            queued[ready] = True
            i, ready = None, ready[:0]
        work, hot, spent = np.flatnonzero(queued), [], 0   # 塗る番のかけらのうち筆に近い物と、まわりを塗り終えた物
        while True:
            if i is None:
                hot = [k for k in hot if queued[k]]
                work = work[queued[work]]
                if not hot and (not len(work) or spent >= NEAR_WORK // 2):
                    work, spent = np.flatnonzero(queued), 0
                if hot:
                    i = hot[nearest(hot, last)]
                elif len(work):
                    if len(work) > NEAR_WORK:
                        # かけらは数万あるので、筆に近い物だけを見て選び、半分を塗るごとに選び直す
                        q = boxes[work]
                        d = np.maximum(np.maximum(q[:, 0] - pos[1], pos[1] - q[:, 1]), 0) + np.maximum(
                            np.maximum(q[:, 2] - pos[0], pos[0] - q[:, 3]), 0) if pos is not None else np.arange(len(q))
                        work = work[np.argpartition(d, NEAR_WORK)[:NEAR_WORK]]
                    i = int(work[nearest(work, last)])
                    spent += 1
                else:
                    break
            queued[i] = False
            down = last is not None and colors[i] == last
            last = colors[i]
            for event in paint(i, down):
                if event[0] == "move":
                    pos = event[1][:2]
                yield event
            for j, part in beside.get(i, ()):
                done[j] += part
                if done[j] >= CLOSED and queued[j]:
                    hot.append(j)
            for j, part in after.get(i, ()):
                if waits[j] > 0:
                    waits[j] -= part
                    if waits[j] <= 1e-9:
                        queued[j] = True
                        work = np.append(work, j)
            if opening:
                return pos
            i = None
    return pos


def _same_ink_near(owner, final, wide, near: float):
    """広い面でない広がりのうち、同じ色で near 画素の内にある物を 1 つの所にまとめた、広がりごとの新しい番号（まとめる物が無ければ None）。
    1 つの所は、筆を上げずに続けて塗る（1 つずつ別の所にすると、点の筆が増えた）"""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    from scipy.spatial import cKDTree
    n = len(wide)
    ys, xs = np.nonzero((owner >= 0) & ~wide[owner])
    if not len(ys):
        return None
    me = owner[ys, xs]
    # 広がりごとに、4 画素の升に 1 つの点で代える（どの画素からも 4 画素の内に点がある）
    _u, one = np.unique((me.astype(np.int64) * (owner.shape[0] // 4 + 1) + ys // 4) * (owner.shape[1] // 4 + 1) + xs // 4, return_index=True)
    ys, xs, me = ys[one], xs[one], me[one]
    pairs = cKDTree(np.stack([xs, ys, final[ys, xs] * (4.0 * near + 16)], axis=1)).query_pairs(near, output_type="ndarray")
    if not len(pairs):
        return None
    _k, group = connected_components(coo_matrix((np.ones(len(pairs), bool), (me[pairs[:, 0]], me[pairs[:, 1]])), shape=(n, n)), directed=False)
    return group.astype(np.int64)


def _beside(owner, lead):
    """広い面（lead の番号）ごとの、縁を接する広い面の番号と、相手の縁のうちこの面に接する割合の一覧"""
    n = len(lead)
    big = np.where((owner >= 0) & lead[owner], owner, -1)
    found = []
    for a, b in ((big[:, :-3], big[:, 3:]), (big[:-3], big[3:])):
        m = (a >= 0) & (b >= 0) & (a != b)
        found += [a[m] * n + b[m], b[m] * n + a[m]]
    pairs, touch = np.unique(np.concatenate(found), return_counts=True)
    one, two = pairs // max(1, n), pairs % max(1, n)
    whole = np.bincount(two, weights=touch, minlength=n)
    out = {}
    for i, j, part in zip(one.tolist(), two.tolist(), (touch / whole[two]).tolist()):
        out.setdefault(i, []).append((j, part))
    return out


def _wait_on(owner, wide):
    """かけら（wide でない番号）ごとの、塗り終わるのを待つ量と、塗る面ごとの待っているかけら（番号と量）の一覧。量は、まわり 3 画素で
    その面に触れる広さの割合で、待つのは全体の WAIT_SHARE まで（ほとんどを囲む面を塗り終えたら、角で触れるだけの面は待たない）"""
    h, w = owner.shape
    n = len(wide)
    ys, xs = np.nonzero(owner >= 0)
    small = ~wide[owner[ys, xs]]
    ys, xs = ys[small], xs[small]
    me = owner[ys, xs].astype(np.int64)
    found = []
    for dy in range(-3, 4):
        for dx in range(-3, 4):
            yy, xx = ys + dy, xs + dx
            ok = (yy >= 0) & (yy < h) & (xx >= 0) & (xx < w)
            near = owner[yy[ok], xx[ok]].astype(np.int64)
            big = near >= 0
            big[big] = wide[near[big]]
            found.append(me[ok][big] * n + near[big])
    pairs, touch = np.unique(np.concatenate(found), return_counts=True)
    one, two = pairs // max(1, n), pairs % max(1, n)
    whole = np.bincount(one, weights=touch, minlength=n)
    waits = np.where(whole > 0, WAIT_SHARE, 0.0)
    after = {}
    for i, j, part in zip(one.tolist(), two.tolist(), (touch / whole[one]).tolist()):
        after.setdefault(j, []).append((i, part))
    return waits, after


def _paint_face(mask, value, goal, radius, sizes, flows, rng, pos, w, h, under, at=None, rmin=None, cap=None, near=None, down=False):
    """mask の面を value の 1 色で塗る運び。筆の段（sizes。太い順の半径）を太い方から使い、筆の丸がその場の面の幅に収まる所
    （面の外までの距離が筆の半径以上で、色の変わり目の込み入り（cap）が許す所）だけを形の流れに沿って長く塗る。広い所を太い筆で
    塗ってから、細い所・境目・角を細い筆で塗り、最後の残りを、その場の幅に合う細い筆（_cover）で塗る。
    mask は塗った画素から False にする（塗り終えると全部 False。絵の大きさの写しを色ごとに作らない）。
    どのストロークも value の 1 色で、mask の外には色を置かない。at は mask の画素の (行, 列)（行の順。無ければ数える）。
    near(y0, y1, x0, x1) は、同じなだらかな面の、色がほとんど同じ画素（広いなだらかな面の
    色だけ）。筆の太さをその広がりで選び、色の段より太い筆で塗る（段の幅で選ぶと、なだらかな面を細い筆で塗る遅い筆になった）。
    down は、同じ色の前のかけらから筆を上げずに続けてよいか（_cover）"""
    left = mask
    ctuple = tuple(int(v) for v in value)
    ys0, xs0 = np.nonzero(mask) if at is None else at
    rmin = float(radius) * MEND if rmin is None else float(rmin)
    # 筆の丸が収まる広さ（room）: 面の外までの距離と、色の変わり目の込み入りによる上限の小さい方。面の四角の中だけで測る
    m = int(math.ceil(max(sizes) if sizes else rmin)) + 2
    y0, y1 = max(0, int(ys0.min()) - m), min(h, int(ys0.max()) + m + 1)
    x0, x1 = max(0, int(xs0.min()) - m), min(w, int(xs0.max()) + m + 1)
    room = None
    if len(ys0) >= SMALL_FACE:
        room = np.zeros((h, w), np.float32)
        room[y0:y1, x0:x1] = _room((mask | under)[y0:y1, x0:x1], float(radius), rmin)
        if near is not None:
            room[y0:y1, x0:x1] = np.maximum(room[y0:y1, x0:x1], _inside_dist(mask[y0:y1, x0:x1] | near(y0, y1, x0, x1), float(radius)))
        if cap is not None:
            room[y0:y1, x0:x1] = np.minimum(room[y0:y1, x0:x1], cap[y0:y1, x0:x1])
    top = float(room[y0:y1, x0:x1].max()) if len(ys0) >= SMALL_FACE else 0.0
    for r in sizes:
        if not left.any():
            break
        if r > top or r < max(rmin, float(radius) * MEND):
            continue   # 筆の丸が面のどこにも収まらない太さは使わない。細い筆は _cover が、その場の幅に合わせて受け持つ
        key = round(float(r), 2)
        if key not in flows:
            flows[key] = _flow(_blur(goal, max(1, int(round(r)))), r)[:2]
        fx, fy = flows[key]
        fits = room >= r
        fit = np.zeros((h, w), np.float32)
        fit[y0:y1, x0:x1] = _blur((left | under)[y0:y1, x0:x1].astype(np.float32), max(1, int(round(r * 0.7))))
        ok = left & fits & (fit >= FIT)
        if not ok.any():
            continue
        nothing = np.zeros_like(fits)   # 筆の真ん中は、筆の丸が収まる所（fits。線の下も入る）の中だけを進む
        cell = max(1, int(round(r)))
        ys, xs = np.nonzero(ok)
        key = (ys // cell) * (w // cell + 2) + xs // cell
        order = np.lexsort((-fit[ys, xs], key))
        _, first = np.unique(key[order], return_index=True)
        cand = order[first]
        cx, cy = xs[cand], ys[cand]
        rest = np.arange(len(cand))
        while len(rest):
            if pos is None:
                j = rest[rng.integers(len(rest))]
            else:
                d = (cx[rest] - pos[0]) ** 2 + (cy[rest] - pos[1]) ** 2
                near = rest[np.argpartition(d, NEAR_PICK)[:NEAR_PICK]] if len(rest) > NEAR_PICK else rest
                j = near[rng.integers(len(near))]
            rest = rest[rest != j]
            sx, sy = int(cx[j]), int(cy[j])
            if not left[sy, sx]:
                continue   # 前のストロークが塗った
            pts = _face_path(sx, sy, r, fits, fx, fy, w, h, fit, KEEP, nothing)
            if pos is not None and math.dist(pos, pts[-1]) < math.dist(pos, pts[0]):
                pts.reverse()   # 今の筆に近い端から塗る（往復して塗り、端から端へ筆を戻さない）
            events = list(_lay(pts, r, ctuple, left, w, h, radii=_pressed(pts, r)))
            while len(events) > 1 and not len(events[-1][2]):
                events.pop()   # 何も置かない終わりの区切りは筆を運ばない
            if not any(len(e[2]) for e in events):
                continue
            if pos is not None:
                yield ("lift",)
            yield from events
            pos = events[-1][1][:2]
            # この 1 本で囲んだ塗り漏れを、筆を上げる前に塗る（前は面の全部の太い筆のあとまで残した）
            for event in _close_gaps(left, ctuple, r, pts, rmin, max(rmin, float(radius) * MEND), w, h, pos, room):
                pos = event[1][:2] if event[0] == "move" else pos
                yield event
    hi = max(rmin, float(radius) * MEND)
    yield from _cover(left, ctuple, rmin, hi, w, h, pos, (ys0, xs0), hi * REACH, room, down)


def _close_gaps(left, ctuple, r, pts, rmin, hi, w, h, pos, room):
    """今の 1 本（pts。半径 r）のそばに残った、同じ面の塗り漏れ（四方を塗り終えた、筆の丸より小さい残り）を、続けて塗る運び"""
    from scipy.ndimage import label
    box = np.array(pts)
    pad = 1.5 * r + 2
    x0, y0 = max(0, int(box[:, 0].min() - pad)), max(0, int(box[:, 1].min() - pad))
    x1, y1 = min(w, int(box[:, 0].max() + pad) + 1), min(h, int(box[:, 1].max() + pad) + 1)
    lab, n = label(left[y0:y1, x0:x1], np.ones((3, 3)))
    if not n:
        return
    small = np.bincount(lab.reshape(-1), minlength=n + 1) <= math.pi * r * r
    small[0] = False
    # 四角の縁に触れる残りは、外へ続いているかもしれない（絵の端は除く）
    for edge, out in ((lab[0], y0 > 0), (lab[-1], y1 < h), (lab[:, 0], x0 > 0), (lab[:, -1], x1 < w)):
        if out:
            small[edge] = False
    ys, xs = np.nonzero(small[lab])
    if len(ys):
        yield from _cover(left, ctuple, rmin, hi, w, h, pos, (ys + y0, xs + x0), hi * REACH, room, True)


def _cover(left, ctuple, rmin, hi, w, h, pos, at, reach, room, down=False):
    """大きく塗った残り（left の at の所）を、同じ 1 色の筆で、残りの形の真ん中（尾根）に沿って塗り切る運び。筆の半径は、その場の残りの
    幅に合わせる（rmin から hi まで。面の幅 room を超えない）。残りの塊ごとに塗り切ってから、近い次の塊へ移る。
    前は、いつも一番近い残りの画素へ、面の縁の幅で決めた細い筆で向かった。太い筆の残りの帯を縁から 1〜2 画素ずつ何周もなぞり、
    768×1152 の塗りの工程で、幅 5〜33 画素の所に 5,400 本の短い筆を散らした"""
    from atelier.paint.stroke_marks import dilate, label, walk_nearest
    ys, xs = at
    keep = left[ys, xs]
    ys, xs = ys[keep], xs[keep]
    if not len(ys):
        return
    y0, x0 = max(0, int(ys.min()) - 1), max(0, int(xs.min()) - 1)
    y1, x1 = min(h, int(ys.max()) + 2), min(w, int(xs.max()) + 2)
    part = np.zeros((y1 - y0, x1 - x0), bool)
    part[ys - y0, xs - x0] = True
    lab, n = label(dilate(part, 1))
    yy, xx = np.nonzero(part)
    v = lab[yy, xx]
    by = np.argsort(v, kind="stable")
    pieces = [(yy[s], xx[s]) for s in np.split(by, np.flatnonzero(np.diff(v[by])) + 1)] if len(yy) else []
    boxes = np.array([(a.min() + y0, a.max() + y0, b.min() + x0, b.max() + x0) for a, b in pieces], float).reshape(-1, 4)
    rest = list(range(len(pieces)))
    fine = max(0.75, rmin * _width(_FILL_LOW()))
    was = rmin   # 今の筆の半径。down は筆を紙に付けているか
    while rest:
        j = 0
        if pos is not None and len(rest) > 1:
            q = boxes[rest]
            j = int(np.argmin(np.maximum(np.maximum(q[:, 0] - pos[1], pos[1] - q[:, 1]), 0) ** 2
                              + np.maximum(np.maximum(q[:, 2] - pos[0], pos[0] - q[:, 3]), 0) ** 2))
        a, b = pieces[rest.pop(j)]
        p0, q0 = int(a.min()) + y0, int(b.min()) + x0
        a, b = a + y0 - p0, b + x0 - q0
        ph, pw = int(a.max()) + 1, int(b.max()) + 1
        # 絵の端は面の端とみない（_inside_dist と同じ）。塊の四角の外は、塊の外
        edge = ((int(p0 > 0), int(p0 + ph < h)), (int(q0 > 0), int(q0 + pw < w)))
        while True:
            keep = left[a + p0, b + q0]
            a, b = a[keep], b[keep]
            if not len(a):
                break
            todo = np.zeros((ph, pw), bool)
            todo[a, b] = True
            d = _inside_dist(np.pad(todo, edge), hi)
            d = d[edge[0][0]:edge[0][0] + ph, edge[1][0]:edge[1][0] + pw]
            near = np.pad(d, 1)
            peak = np.ones(len(a), bool)
            here = d[a, b]
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    if dy or dx:
                        peak &= here >= near[a + 1 + dy, b + 1 + dx]
            pa, pb, pd = a[peak], b[peak], here[peak]
            # 残りの脇は塗り終えた同じ色なので、面に収まる太さの筆で塗る。残りの細い幅に合わせると、面の中と縁の残りの筋を、
            # 一番細い筆で長くなぞった（768×768 の室内の塗りで、見せる時間の半分を超えた）
            size = np.minimum(1.5 * pd, pd + 0.5)   # 細い帯は、帯の幅から 1 画素より太くしない
            if room is not None:
                size = np.maximum(size, room[pa + p0, pb + q0] + rmin)
            size = np.maximum(np.minimum(size, hi), rmin)
            step = np.maximum(1, np.floor(size)).astype(np.int64)
            cell = (pa // step) * (pw + 1) + pb // step + step * (ph + 2) * (pw + 2)
            pick = np.lexsort((-pd, cell))
            _, first = np.unique(cell[pick], return_index=True)
            pts = pick[first]
            radii = dict(zip(zip((pb[pts] + q0).tolist(), (pa[pts] + p0).tolist()), size[pts].tolist()))
            for x, y in walk_nearest(pb[pts] + q0, pa[pts] + p0, pos):
                r = radii[(x, y)]
                if pos is None or not down or math.dist(pos, (x, y)) > reach:
                    if pos is not None:
                        yield ("lift",)
                    r0 = min(r, max(fine, r * _width(_FILL_LOW())))   # 入りは軽く触れる
                    idx = _seg(left, (x, y), (x, y), r0, w, h)
                    yield ("move", (float(x), float(y), float(r0)), idx, [((x, y), (x, y), float(r0))] if len(idx) else [], ctuple)
                    pos, down, was = (float(x), float(y)), True, r0
                # 紙に付けたまま 1 区切りで進むのは、その区切りの筆の半径まで（B-468）
                gap = math.dist(pos, (x, y))
                k = max(1, int(math.ceil(gap / (0.9 * min(r, max(was, rmin))))))
                sx, sy, sr = pos[0], pos[1], was
                for i in range(1, k + 1):
                    px, py, pr = sx + (x - sx) * i / k, sy + (y - sy) * i / k, sr + (r - sr) * i / k
                    rs = 0.5 * (was + pr)
                    idx = _seg(left, pos, (px, py), rs, w, h)
                    yield ("move", (px, py, float(pr)), idx, [(pos, (px, py), float(rs))] if len(idx) else [], ctuple)
                    pos, was = (px, py), pr


def _FILL_LOW():
    from atelier.paint.stroke_pressure import FILL_LOW
    return FILL_LOW


def _seg(left, a, b, r, w, h, keep=None):
    """a から b へ筆（半径 r）を運んだ区切りの丸の中で、left の画素（keep があれば keep も満たす物）の番号。置いたら left から外す"""
    x0 = max(0, int(math.floor(min(a[0], b[0]) - r)))
    y0 = max(0, int(math.floor(min(a[1], b[1]) - r)))
    x1 = min(w, int(math.ceil(max(a[0], b[0]) + r)) + 1)
    y1 = min(h, int(math.ceil(max(a[1], b[1]) + r)) + 1)
    if x1 <= x0 or y1 <= y0:
        return np.zeros(0, np.int64)
    # 升の行と列は、2 次元に広げずに足し合わせる（np.mgrid で毎回 2 枚の配列を作ると、細い筆の短い区切りで手間の多くを占めた）
    yy = np.arange(y0, y1, dtype=np.float64)[:, None]
    xx = np.arange(x0, x1, dtype=np.float64)[None, :]
    ddx, ddy = b[0] - a[0], b[1] - a[1]
    n = ddx * ddx + ddy * ddy
    t = np.clip(((xx - a[0]) * ddx + (yy - a[1]) * ddy) / n, 0.0, 1.0) if n else 0.0
    inside = (xx - (a[0] + t * ddx)) ** 2 + (yy - (a[1] + t * ddy)) ** 2 <= r * r
    m = inside & left[y0:y1, x0:x1]
    if keep is not None:
        m &= keep(y0, y1, x0, x1)
    ys, xs = np.nonzero(m)
    idx = (ys + y0) * w + (xs + x0)
    left.reshape(-1)[idx] = False
    return idx


def _face_path(x0, y0, r, mask, fx, fy, w, h, fit, least, under):
    """(x0, y0) から、形の流れに沿って曲がりながら伸ばすストロークの点の並び。筆の中心が面（mask。線の下は越えてよい）を出たら止め、
    筆の丸の中の塗る所の割合（fit）が least を下回ったら止める（塗り終えた所の上を筆が這わない）"""
    one = _half_path(x0, y0, r, mask, fx, fy, w, h, fit, least, under, 1)
    two = _half_path(x0, y0, r, mask, fx, fy, w, h, fit, least, under, -1)
    return two[:0:-1] + one


def _half_path(x0, y0, r, mask, fx, fy, w, h, fit, least, under, side):
    """_face_path の片側。side が 1 なら流れの向き、-1 なら逆の向きへ伸ばす。前は片側だけへ伸ばしたので、面の途中から始めた筆は
    後ろ半分を残し、そこへ戻る短い筆が要った"""
    pts = [(float(x0), float(y0))]
    dx = dy = 0.0
    x, y = float(x0), float(y0)
    step = max(1.0, r * 0.9)
    for n in range(MAX_STEPS):
        ix, iy = int(round(x)), int(round(y))
        vx, vy = float(fx[iy, ix]), float(fy[iy, ix])
        if not n and side < 0:
            vx, vy = -vx, -vy
        if dx * vx + dy * vy < 0:
            vx, vy = -vx, -vy   # 向きは前の区切りの向きにそろえる（行ったり来たりしない）
        if dx or dy:
            vx, vy = 0.6 * vx + 0.4 * dx, 0.6 * vy + 0.4 * dy   # 急に曲がらない
            size = math.hypot(vx, vy) or 1.0
            vx, vy = vx / size, vy / size
        nx, ny = x + vx * step, y + vy * step
        jx, jy = int(round(nx)), int(round(ny))
        if not (0 <= jx < w and 0 <= jy < h):
            break
        if not (mask[jy, jx] or under[jy, jx]) or fit[jy, jx] < least:
            break
        x, y, dx, dy = nx, ny, vx, vy
        pts.append((x, y))
    return pts


def _pressed(pts, r):
    """ストロークの点ごとの筆の半径。人の塗りと同じく、置くときは軽く（入り）、途中にゆるい強弱があり、上げるときに抜く
    （atelier/paint/stroke_pressure.fill の筆圧を、筆の太さの式 brush.pressure_width に通す）。前は 1 本の中で半径が一定で、
    塗りのストロークに入りも抜きも無かった。細った所で置かなかった画素は left に残り、あとのストロークと残りの筆（_cover）が塗る"""
    if len(pts) < 2:
        return [float(r)] * len(pts)
    from atelier.paint import stroke_pressure
    k = [_width(p) for p in stroke_pressure.fill(pts, 2.0 * r)]
    return [max(0.75, float(r) * q) for q in k]


def _width(pr):
    """筆（PRESETS の「筆」）の筆圧での太さの割合。筆が無ければ筆圧そのまま"""
    global _BRUSH
    if _BRUSH is None:
        from atelier.paint import brush
        _BRUSH = next((b for b in brush.PRESETS if b.name == "筆"), False)
    if not _BRUSH:
        return float(pr)
    from atelier.paint.brush import pressure_width
    return pressure_width(_BRUSH, float(pr))


_BRUSH = None


def _lay(pts, r, ctuple, left, w, h, radii=None):
    """点の並びを 1 色（ctuple）の筆でたどり、区切りごとに置いた画素を出す。置くのは筆の丸の中の、その色の面のまだ塗っていない
    画素（left）だけ。置いた画素は left から外す。radii は点ごとの半径（筆圧。無ければどこも r）"""
    rad = [float(r)] * len(pts) if radii is None else [float(v) for v in radii]
    prev, pr = pts[0], rad[0]
    yield ("move", (float(prev[0]), float(prev[1]), pr), np.zeros(0, np.int64), [], ctuple)   # 筆を置く所
    seq = list(zip(pts, rad)) if len(pts) > 1 else [(pts[0], rad[0]), (pts[0], rad[0])]
    if radii is not None:
        # 1 区切りは筆の半径の 0.9 倍まで（_face_path と同じ）。筆圧で細った所は、細った半径で刻み直す
        # （刻まないと、筆の丸より長く跳んで、間を塗らずに筆が飛んだように見える）
        fine = [seq[0]]
        for (q, rq) in seq[1:]:
            (o, ro) = fine[-1]
            d = math.dist(o, q)
            n = max(1, int(math.ceil(d / max(0.5, 0.9 * min(ro, rq)))))
            for i in range(1, n + 1):
                f = i / n
                fine.append(((o[0] + (q[0] - o[0]) * f, o[1] + (q[1] - o[1]) * f), ro + (rq - ro) * f))
        seq = fine
    for p, rb in seq[1:]:
        a, b = prev, p
        rs = 0.5 * (pr + rb)   # 区切りの丸の半径は両端の半径の間（筆圧は点ごとになめらかに変わる）
        idx = _seg(left, a, b, rs, w, h)
        yield ("move", (float(b[0]), float(b[1]), rb), idx, [(tuple(a), tuple(b), rs)] if len(idx) else [], ctuple)
        prev, pr = p, rb
