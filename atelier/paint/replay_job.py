"""Pro の色の工程（塗り・影・明暗・ハイライト・仕上げ）を、人の塗り方の筆の運び（atelier/paint/human_paint.py）で塗る頼み。

レイヤーに置く画素（docs/knowledge/tech/2026-12-13-paint-layers.md）:
- 塗り（下塗り）は不透明な固有色。線の下も面として塗る（線は上の清書のレイヤーが受け持つ）
- 影・明暗・ハイライト・仕上げは、下の見え方を残したまま重ねる半透明の画素。下の色 b の上で手本の色 t に見える画素のうち、
  一番透明な物（不透明度 a を一番小さくし、色は b + (t - b) / a）を置く。影の所は暗い色の薄い膜（乗算と同じ向き）、
  ハイライトの所は明るい色の薄い膜（スクリーンと同じ向き）になり、レイヤーを隠すと下の塗りがそのまま見える。
  前は手本の色の不透明な画素を置き、影のレイヤーが下の塗りを隠した（影のレイヤーを薄くすると色が抜けた）

筆は 1 本のストロークに 1 色だけを置く（human_paint.plan が手本から色を選び、色ごとの面を太い筆から細い筆へ、形の流れに沿って塗る）。
影と明暗は明度の効果だけ（黒か白の膜の濃さ。#449）。描くのは工程のレイヤーだけで、下のレイヤーには触らない。
前は Plus の塗り（plus_reveal.ColorReplay）の運びをそのまま使い（区画を順に埋めるプリンターのような動き）、その次は筆の丸の中の
画素に画素ごとの手本の色を写した（1 本のストロークから手本の何百もの色が出て、太い丸で完成の絵を見せる動きになった。#432）。

筆の運びの計算（手本を作る layer_target と、ストロークの通り道）は、画面のスレッドでなく裏のスレッドで先に進めておき、
画面のコマは出来た通り道を一定の速さでたどるだけにする（速さはどの工程も人の筆の速さ tool_motion の筆の PRO_SPEED 倍と、筆の半径の STEP_R 倍の小さい方で、
道のりが長くても上げない。道のりの長い工程は、その分だけ長くかかる）。前は 1 コマに一番太い筆の半径の 1.2 倍進め、人の筆の 12 倍ほどの速さで
絵全体を 1 秒ほどで塗った。その次は目安の秒（22 秒）に収まらない工程だけ始めに速さを上げたため、模型の描いた実寸の人物の絵
（設定画の横向きの 540×1952）では、塗りが人の筆の 2.5 倍、影が 2.2 倍（0.1.313 の運びでは 36.8 倍と 12.8 倍）で走った。
前は 1 コマに筆の 1 区切りを進めたので、縁をなぞる 1 画素の区切りではのろのろ這い（ナメクジ）、長い区切りでは急に速くなった
（1 コマの筆の移りの変動係数 0.76〜1.15）。また手本を作る layer_target（832×1216 で 1 秒ほど）を画面のスレッドで計算し、
その間は窓が止まった。
ToolPlayer が start で受け取り、コマごとに advance を呼ぶ（tool_player.ToolPlayer の replay の段）。
"""
from __future__ import annotations

import math
import threading

import numpy as np


class ReplayJob:
    """工程のレイヤーを、before（いまの見え方）の上で after（工程の手本の見え方）になるまで、人の塗り方の筆の運びで塗る。
    after は絵か、絵を返す関数（裏のスレッドで呼ぶ。重い手本の計算を画面のスレッドでしない）。
    existing はレイヤーに前からある画素（RGBA）。筆が置いた画素だけを、重ねた見え方が手本になる画素にする"""

    replay_job = True
    kind = "fill"
    TRAVEL_X = 2.5     # 筆を上げて次のストロークの始めへ運ぶ速さ（塗る速さの倍数。tool_motion の運びの速さも描く速さより速い。私の推測）
    # 筆を上げて運ぶ 1 回にかけるコマの上限。人は筆を上げたら、離れた所へも手をさっと動かす（描く速さに縛られない）。道のりに
    # 比例した時間だけだと、実寸（832×1216）の下塗りは筆の時間の 67%（上げて運ぶ 4,973 回、道のり 102 万画素）が、画面の
    # 変わらない運びだった（B-513）。塗る速さ、運びの順、置く画素は変えない。値は私の推測
    LIFT_FRAMES = 2.0
    NEAR_SHARE = 0.01   # near の、絵の短い辺に対する割合（832×1216 で 8 画素。画面では 1 本の線の続きに見える近さ。私の推測）
    # 1 コマに筆先が進む道のりの上限（その区切りの筆の半径に掛ける）。筆の跡が 1 コマごとに筆の丸の半分ずつ伸びて見える。
    # 前は人の筆の PRO_SPEED 倍（270×976 で 1 コマ 30 画素、半径 18 の筆の 1.7 倍）だけで決め、筆の丸より大きな塊が
    # コマごとに現れ、筆を上げて運ぶ所は 1 コマに 76 画素（半径の 4.2 倍）飛んだ。太い筆の人の筆の速さは 1 コマに半径の 0.42 倍ほど
    STEP_R = 0.5
    # 細い筆も、1 コマに人の筆の道のり（speed）のこの割合までは進む。筆の太さを塗る場所の幅で選ぶようにして（human_paint の
    # 段と room）、一番細い筆が半径 1.6〜2 画素になり、半径の STEP_R 倍だけでは 1 コマに 1 画素も進まず、人の筆の 10 分の 1 ほどの
    # 速さで細い所をなぞった（416×608 の塗りの工程の見積もりで、塗る秒が 271 から 2,235）。細い筆の跡は線として伸びて見えるので、
    # 太い筆の塊が一度に現れる見え方にはならない。私の推測の値（0.2 で 291 秒）
    FINE_FLOOR = 0.2
    START_AHEAD = 2.0   # 塗る順を作り終える前に描き始めるとき、先に貯めておく運びの秒（塗る速さで数える。私の推測）
    # 裏の計算が先に作っておく運びの数の上限。計算は画面の筆より速く進むので、上限が無いと工程の運びを全部持ったままになる。
    # 1 つの運びはおよそ 1.1 KB で、832×1216 の絵を 1200×1600 のキャンバスで仕上げた回は運びが 200 万を超え（1 本の工程で 2 GB を超える）、絵の模型と同じ機械で
    # メモリを使い切った（hires-bench が 165 分で落ちた）。上限に届いたら、筆が追いつくまで計算を待たせる（運びは捨てない）
    AHEAD_MAX = 200_000
    # 筆がたどり終えた運びは、この数を超えたら手放す（画面は二度とたどらない）。小さい工程は全部持ったままにする（試験が運びを見る）
    TRIM_AT = 100_000

    def __init__(self, before, after, existing, sample=None, below=None, tool: str = "brush", opaque: bool = False,
                 allow_white: bool = False, under=None, exact: bool = False, light: bool = False, pace_x=None,
                 broad: bool = False, edge: bool = False, mend: bool = False):
        self.tool = tool
        # 筆の速さ（人の筆の何倍か。tool_motion.stage_speed の工程と回数の表から窓が入れる）。無ければ tool_motion.PRO_SPEED
        self.pace_x = pace_x
        # 影と明暗の工程は、大きな調子で膜を置く（FINISH の内まで合わせる）。なめらかな変化の細かい合わせは仕上げが受け持つ。前は
        # 影・明暗・仕上げのどれも同じ所を SMOOTH_FIT まで合わせた（832×1216 で影と明暗の合計 7,184 秒が 2,979 秒。B-514、B-515）
        self.broad = bool(broad)
        self.light = light              # 明度の効果だけを置くか（影・明暗。#449）。黒か白の膜の濃さだけで暗く・明るくする
        # 1 画素だけ周りと逆の向きに SHADE_EDGE より離れた所も塗るか（捨てた工程の上を 1 回で塗る筆。粒の揺れより大きい差は残さない）
        self.edge = edge
        self.mend = mend                # 直しの回か（今の見え方が手本と同じ画素には置かない。human_paint.plan の only_changed）
        self.exact = exact              # 手本にそのまま合わせるか（仕上げ）。外すと向きをそろえて粒の点を置かない
        self.opaque = opaque            # 不透明な画素で塗るか（塗りの工程）。外すと下の見え方を残す半透明の画素
        self.allow_white = allow_white  # 色の上に紙の白を置いてよいか（ハイライトの白い光だけ）
        self.under = under              # 上のレイヤーの線に隠れる所（human_paint.plan の under）。配列を返す関数でもよい
        self.before = before.convert("RGB")
        self._make = after if callable(after) else None
        self.after = None if callable(after) else after.convert("RGB")
        self.existing = np.array(existing, np.uint8)
        self.sample = sample
        self.below = below
        self.radius = None        # 一番太い筆の半径（裏の計算が手本の大きさから決める）
        self.strokes = 0
        self.frames = 0
        self.done = False
        self.dirty = True      # 前に画面のレイヤーへ写してから、筆が画素を置いたか（tool_player._replay_step が写すかを決める）
        self.dabs: list = []   # 直前の advance で筆が画素を置いた区切り (始め, 終わり, 半径)。描く様子を測る試験が、変わった画素が筆の丸の中かを見る
        self.color = None      # いま塗っている色（筆先の色。RGB）
        self._value = None     # いま塗っているストロークの筆の 1 色（レイヤーに置く RGBA）
        self.wait_frames = 0   # 裏の計算を待って筆が止まったコマの数（描き始めの前を除く）
        self._events: list = []   # 裏の計算が作った筆の運び。("lift",) か ("move", (x, y, r), 置いた画素の番号, 区切り, 色)
        self._planned = False     # 裏の計算が終わったか
        self._error = None
        self._lock = threading.Lock()
        self._room = threading.Condition(self._lock)   # 先に作った運びが AHEAD_MAX に届いた計算を、筆が追いつくまで待たせる
        self._closed = False      # 止めた工程（close）。待っている計算を終わらせる
        self.trimmed = 0          # 手放した運びの数（_events の番号は、手放した分だけ前へずれる）
        self._at = 0              # 次にたどる運びの番号
        self._pos = None          # 見えている筆先 (x, y, r)。上げているときは None
        self._budget = 0.0        # このコマに残っている道のり（画素）
        self._up = False          # 筆を上げて運んでいるか（筆先は見せたまま、紙には付けない）
        self._started = False
        self._layer = None
        # 画面の 1 コマで、続きの 1 本に見える離れの上限（画素）。細い筆（半径 1.6）では丸の外がすぐ別の所になり、影の細かい所で
        # 2 画素離れるたびにコマを使った（B-513）
        self.near = min(self.before.size) * self.NEAR_SHARE
        self._air = None          # 筆を上げて運んでいる間の速さ（塗る速さの倍数）。運び始めに決める
        self.speed = None         # 1 コマの道のり（画素）。描き始めに決め、工程の終わりまで変えない
        self._box = None          # 前に画面へ写してから筆が画素を置いた所の四角 (y0, y1, x0, x1)
        self._part = None         # 筆先が途中まで進んだ区切り [運びの番号, 射影の順の画素, 射影, 置いた数]
        self._shown_value = None  # この回の advance で置いた色 (R, G, B, A)。1 回に 2 色を置かない（#466）
        self._rounds: list = []   # 塗る回ごとの画素の数（human_paint.plan の rounds。1 回目が全体、2 回目からは手本と違って残った所）
        self._laid = 0            # 筆が置いた画素の数（回をまたいだ合計）
        self._soft = None         # 明暗の膜の、粒をならした手本に合わせた画素ごとの値（_light_values。human_paint.plan の soft）

    # ---- 裏のスレッド: 筆の運びを先に作る ----
    def begin(self):
        self._layer = self.existing.copy()
        self._placed = np.zeros(self._layer.shape[:2], bool)
        threading.Thread(target=self._plan, daemon=True).start()

    def _plan(self):
        try:
            from PIL import Image
            from atelier.paint import human_paint
            after = self.after
            if after is None:
                after = self._make()
                after = (after if isinstance(after, Image.Image) else Image.fromarray(np.asarray(after, np.uint8))).convert("RGB")
            with self._lock:
                self.after = after
            self.radius = max(2, round(min(after.size) / 15))   # Plus の筆と同じ太さを、一番太い筆にする
            values = self._layer_values(after).reshape(after.height, after.width, 4)
            # 明暗の膜のなめらかな所で色を選ぶ値は、膜の値をならした物ではなく、粒をならした手本の明るさに合わせた膜（_light_values）
            soft = self._soft if self.light else None
            # 筆は 1 本のストロークに 1 色だけを置く（human_paint.plan が色を選び、色ごとの面を塗る）。
            # 画素ごとの値は、色を選ぶための手本としてだけ渡す（筆の丸の中に手本の画素を写さない。#432）
            # 差は下の見え方に重ねた結果で測る（半透明の膜の色を、膜の値の近さだけで選ぶと、重ねた結果が手本から外れた。#465）
            below = np.asarray((self.below if self.below is not None else self.before).convert("RGB"), np.float32)
            if callable(self.under):   # 手本と同じく、重い計算を画面のスレッドでしない
                self.under = self.under()
            for event in human_paint.plan(self.before, after, self.radius, allow_white=self.allow_white,
                                             under=self.under, values=values, below=below, exact=self.exact,
                                             cover=self.opaque, smooth=self.exact or (self.light and not self.broad), soft=soft,
                                             rounds=self._rounds, only_changed=self.mend):
                with self._room:
                    while not self._closed and len(self._events) - self._at >= self.AHEAD_MAX:
                        self._room.wait(1.0)
                    if self._closed:
                        return
                    self._events.append(event)
        except Exception as error:   # noqa: BLE001  画面のスレッドの advance で、同じ失敗として出し直す
            self._error = error
        finally:
            self._planned = True

    def _layer_values(self, after):
        """画素ごとに、筆が置いたらレイヤーに入れる (R, G, B, A)。重ねた見え方が手本（after）になる。
        塗りは不透明な手本の色。ほかは下の見え方（below）の上で手本に見える、一番透明な画素"""
        t = np.asarray(after, np.float32)
        out = np.empty(t.shape[:2] + (4,), np.uint8)
        if self.opaque:
            out[..., :3] = np.asarray(after, np.uint8)
            out[..., 3] = 255
            return out.reshape(-1, 4)
        b = np.asarray((self.below if self.below is not None else self.before).convert("RGB"), np.float32)
        if self.light:
            return self._light_values(t, b, out)
        d = t - b
        # 向きをそろえる: ならした差が暗くする向きの所では明るくする色を置かず、明るくする向きの所では暗くする色を置かない。
        # 模型の絵の粒で 1 画素ずつ向きが入れ替わると、影の膜の中に白い点、光の膜の中に黒い点が混ざって水玉のように見えた
        from atelier.paint.human_paint import _blur
        # 仕上げは描き終わりの絵なので、粒の 1 画素も手本に合わせる（向きをそろえると 9〜11 違う点が残った）
        if not self.exact:
            sm = _blur(d, 1)
            one = np.where(sm < 0, np.minimum(d, 0.0), np.maximum(d, 0.0))
            if self.edge:
                from atelier.paint.pro_layers import SHADE_EDGE
                one = np.where(np.abs(d).max(axis=2, keepdims=True) > SHADE_EDGE, d, one)
            d = one
        # 色ごとに要る不透明度: 暗くする色は b / b（色 0 まで下げてよい）、明るくする色は 255 - b まで上げてよい
        need = np.where(d < 0, -d / np.maximum(b, 1.0), d / np.maximum(255.0 - b, 1.0)).max(axis=2)
        a8 = np.clip(np.ceil(need * 255.0), 1, 255)
        c = b + d * (255.0 / a8)[..., None]
        out[..., :3] = np.clip(np.round(c), 0, 255).astype(np.uint8)
        out[..., 3] = a8.astype(np.uint8)
        return out.reshape(-1, 4)

    def _light_values(self, t, b, out):
        """明度の効果だけの画素（影・明暗。#449）。暗くする所は黒の膜、明るくする所は白の膜で、濃さ（不透明度）だけを手本の明るさに
        合わせる。黒の膜は下の色を同じ割合で暗くし（色味は変えない）、白の膜は下の色を白へ寄せる。下塗りの固有色は変えない。
        粒をならした手本の明るさに合わせた膜も self._soft に残す（human_paint.plan がなめらかな所の色を選ぶ値）"""
        wts = np.array([0.299, 0.587, 0.114], np.float32)
        from atelier.paint.human_paint import _blur, _smooth_area
        lt = t @ wts
        lb = b @ wts
        # 暗くするか明るくするかは、ならした向きで決める（模型の絵の粒で 1 画素ずつ黒と白の膜が入れ替わると、水玉のように見えた）。
        # 手本がなめらかな所（human_paint._smooth_area）は、ならすのを手本の明るさだけにする。差（手本 − 下）をならすと、下の塗りの
        # 面の境（下塗りの色の段。布で 63 と 88）で両側の差が混ざり、境の脇の 1〜2 画素が逆の向きになって膜を置けず、手本では
        # なめらかな所に段がそのまま残った。手本だけをならせば、逆の向きで膜を置かない画素の手本との差は、手本の粒の大きさまでに収まる。
        # 手本にも縁がある所（肌の顔の外の縁）は差をならす。手本だけをならすと、縁の外の明るさが混ざって縁の内側の 1 画素が逆の向きになった
        # 濃さは画素の明るさのまま合わせる（明るさをならして合わせると、細い影の縁で手本と明るさが 18 ほど違った）
        ls = _blur(lt, 1)
        dark = np.where(_smooth_area(t), ls < lb, _blur(lt - lb, 1) < 0)
        # 1 画素で手本が下より SHADE_EDGE より違う所は、その画素の向きにする（粒の揺れはこれより小さい）。ならした向きだけで決めると、
        # 下塗りの面の境の階段で暗い面へ 1 画素だけ出た白い面の画素（下 221、手本 151）が、周りの下の暗さで明るくする向きになって
        # 膜を置けず、暗い面の中に白い点と筋が残った（832×1216 の灰色の紙の手本の明暗で。pro_layers.SHADE_EDGE と同じ物差し）
        from atelier.paint.pro_layers import SHADE_EDGE
        dark = (dark | (lt < lb - SHADE_EDGE)) & ~(lt > lb + SHADE_EDGE)

        def film(lum):
            a = np.where(dark, 1.0 - lum / np.maximum(lb, 1.0), (lum - lb) / np.maximum(255.0 - lb, 1.0))
            return np.clip(np.round(np.clip(a, 0.0, 1.0) * 255.0), 0, 255)   # 向きと逆の画素は膜を置かない（0）

        out[..., :3] = np.where(dark[..., None], 0, 255).astype(np.uint8)
        soft = out.copy()
        out[..., 3] = film(lt).astype(np.uint8)
        # なめらかな所の色を選ぶ値は、ならした手本の明るさに合わせた膜にする。膜の値（黒か白と濃さ）をならすと、下の面の境で
        # 黒と白の膜が混ざった灰色の膜になり、それを選んだ所は明るくするはずの画素を暗くし、暗くするはずの画素を明るくした
        # （布の明暗の膜で、手本に無い段 54,373 画素）。下の段は膜の値に入っていて、ならすと段の両側の差が混ざる
        soft[..., 3] = film(ls).astype(np.uint8)
        self._soft = soft
        return out.reshape(-1, 4)

    # ---- 画面のスレッド: 出来た運びを一定の速さでたどる ----
    def _path_ahead(self, lifted: float = 1.0) -> float:
        """まだたどっていない、出来ている運びの道のり（画素）。筆を上げて運ぶ所は lifted 倍で数える"""
        with self._lock:
            events = self._events[self._at:]
        total, prev, up = 0.0, self._pos, False
        for e in events:
            if e[0] != "move":
                up = up or e[0] == "lift"
                continue
            if prev is not None:
                d = math.dist(prev[:2], e[1][:2])
                total += min(d * lifted, self.speed * self.LIFT_FRAMES) if up and self.speed else d * (lifted if up else 1.0)
            prev, up = e[1], False
        return total

    def _start_speed(self):
        """1 コマの道のり。人の筆の速さ（tool_motion の筆）の pace_x 倍（無ければ tool_motion.PRO_SPEED 倍）で、工程の始めから終わりまで変えない。
        道のりが長い工程だけを速めることはしない（目安の秒に収めようと途中で速めると、筆が急に走って見えた）"""
        from atelier.paint import tool_motion
        px_mm = tool_motion.px_per_mm(self.before.size)
        x = float(self.pace_x) if self.pace_x is not None else tool_motion.FAST_SPEED if tool_motion.FAST else tool_motion.PRO_SPEED
        self.speed = tool_motion.TOOLS["brush"].speed_px(px_mm) / 60.0 * x

    def close(self):
        """止めた工程の後始末。先に作った運びを待っている裏の計算を終わらせる（終わらないと、計算が持つ絵と運びが残り続ける）"""
        with self._room:
            self._closed = True
            self._room.notify_all()

    def _ahead_full(self) -> bool:
        with self._lock:
            return len(self._events) - self._at >= self.AHEAD_MAX

    def _release(self):
        """たどり終えた運びを TRIM_AT を超えたら手放し、待っている計算に空きを知らせる"""
        with self._room:
            if self._at >= self.TRIM_AT and self._part is None:
                del self._events[:self._at]
                self.trimmed += self._at
                self._at = 0
            self._room.notify_all()

    def advance(self, n: int):
        """筆を n コマ進める。返すのは最後のコマの筆の先 (x, y, 半径) か None（上げている・待っている）"""
        try:
            return self._advance(n)
        finally:
            self._release()

    def _advance(self, n: int):
        if self._error is not None:
            raise self._error
        self.dabs = []
        if not self._started:
            # 描き始めるのは、塗る順を全部作り終えたときか、先に出来た運びが START_AHEAD 秒ぶん貯まったとき
            # （human_paint.plan は色の面ごとに運びを出すので、全部を待たずに塗り始められる。貯めてから始めるので、
            # 描き始めてすぐ裏の計算に追いついて止まることは少ない。追いついたコマは wait_frames に数える）。
            # 前は全部を作り終えるまで待ち、色の工程の始めごとに画面が 1〜数秒止まった
            if self.speed is None:
                self._start_speed()
            if (not self._planned and not self._ahead_full()
                    and self._path_ahead(1.0 / self.TRAVEL_X) < self.speed * 60.0 * self.START_AHEAD):
                return None
            if self._error is not None:
                raise self._error
            self._started = True
        # この回（画面の 1 回のコマ）に置いた色。画面のコマが遅れて n が 2 以上でも、前の色の終わりと次の色の始めを同じ回に
        # まとめない（色を替えるのは、前の色のストロークを描き終えて筆を上げた次の回。#466）
        self._shown_value = None
        # 筆は 1 本で、画面の 1 コマには 1 か所しか塗らない。n コマを 1 回で進めるとき（画面のコマが遅れた・速さの倍率を上げた）、
        # 前はコマごとにストロークの終わりで止めるだけで、次のコマが離れた所で次のストロークを塗り始め、画面には同じコマに
        # 2〜4 か所の塗りが出た（筆が分かれて同時に塗っているように見えた）。画素を置いたあとは、筆を上げる所と、塗らずに運ぶ所で
        # この回を終える（運びと置く画素は捨てない。残りの道のりを捨てて遅れるだけ）
        put = None    # この回（n コマ）で最初に画素を置いたときの筆先 (x, y)。最後の所から測ると、短い区切りを続けて通った分だけ離れる。置いていなければ None
        ended = False   # この回ではもう塗らないか（筆を上げた、または塗った所から離れた）
        for _ in range(max(1, int(n))):
            self._budget = min(self._budget, 0.0) + self.speed
            self.frames += 1
            moved = False
            while True:
                planned = self._planned   # 先に読む（読んだあとに計算が最後の運びを足して終えても、取りこぼさない）
                with self._lock:
                    event = self._events[self._at] if self._at < len(self._events) else None
                if event is None:
                    if planned:
                        self._finish()
                        return None
                    # 裏の計算に追いついた（めったに無い。数えて試験で見る）。途中まで進んでから追いついたコマも数える
                    # （そのコマは出来ている運びを使い切って、決めた道のりより手前で止まる。数えないと、混んだ機械で計算が遅れたコマを
                    # 筆が遅いコマと読み違えた。tests/test_pro_brush_human_speed が CI で中央値 0.07 になった）
                    self.wait_frames += 1
                    break
                if self._budget <= 0.0:
                    break
                if event[0] == "lift":
                    self._at += 1
                    self._up, self._air = True, None   # 筆を紙から上げる。次のストロークの始めまで、上げたまま運ぶ
                    # 塗ったストロークを終えた。次のストロークを塗るのは次の回から（同じコマに 2 か所を塗らない）。この回の残りの
                    # コマは、上げた筆を次の始めへ運ぶのに使う（前は残りを捨て、筆を上げるたびに 1 コマずつ遅れた。B-513）
                    ended = True
                    if moved:
                        break   # ストロークを終えたコマは、筆を上げた所で止める（塗った所から離れた所に筆を見せない）
                    continue
                _kind, tip, idx, capsules, color = event
                if put and not len(idx) and not self._up and math.dist(put, tip[:2]) > max(tip[2], self.near):
                    # 画素を置いたあとに、置く画素の無い区切りで筆の丸より離れたら、この回ではもう塗らない（次に塗る所が離れて見え、
                    # 筆が分かれて 2 か所を塗っているように見える）。丸の中か near の内に収まる短い区切りは 1 本の続きに見えるので、そのまま塗る
                    # （B-505）。残りのコマは運ぶのに使う（前はここで回を終えて残りを捨て、離れるたびに遅れた。B-513）
                    ended = True
                if ended and len(idx) and not self._up:
                    return self._pos   # 次に塗る所に着いた。塗るのは次の回から
                if color is not None and self._shown_value is not None and self._rgba(color) != self._shown_value:
                    return self._pos   # 次の色は次の回から（この回は前の色のストロークを終えて筆を上げた所で止める）
                if self._pos is not None:
                    # 筆を上げて運ぶ所は TRAVEL_X 倍の速さ、塗る所は一定の速さ。区切りの終わりまで届かないコマは、
                    # そのコマの道のりの分だけ筆先を進め、筆先が通り過ぎた所までの画素を置く（1 コマで跳ばない）。
                    # 前は画素を区切りの終わりで置いたので、筆先の後ろで区切りの丸ごとが遅れて一度に現れた
                    # 上げて運ぶ所は画素を置かず、筆の印も出さない（F103）ので、画面は変わらない。運ぶ道のりを筆の半径で刻むと
                    # （細い筆の半径 2 で 1 コマ 2.5 画素）、絵の端から端へ移る間ずっと画面が止まって見えた（実寸の Pro の色の工程で、
                    # 止まっている秒の多くがこの運びだった）。上げて運ぶ所は筆の太さによらず、塗る速さの TRAVEL_X 倍で運ぶ。
                    # 紙に付けたままでも、置く画素の無い区切り（塗り終えた所を通ってつなぐ所）は画面が変わらないので、同じ速さで運ぶ
                    gap = math.dist(self._pos[:2], tip[:2])
                    if self._up:
                        if self._air is None:   # 上げた所から次のストロークの始めまでを LIFT_FRAMES コマまでで運ぶ速さ
                            self._air = max(self.TRAVEL_X, gap / (self.speed * self.LIFT_FRAMES))
                        rate = self._air
                    else:
                        rate = self.TRAVEL_X if not len(idx) else self._fine(tip[2])
                    if gap > self._budget * rate:
                        k = self._budget * rate / gap
                        x, y, r = self._pos
                        self._pos = (x + (tip[0] - x) * k, y + (tip[1] - y) * k, tip[2])
                        self._budget = 0.0
                        moved = True
                        if len(idx) and not self._up:
                            if color is not None:
                                self._take_color(color)
                            self._put_upto(idx, capsules, self._pos)
                            put = put or self._pos[:2]
                        break
                    self._budget -= gap / rate
                    if ended and self._up:
                        self._pos = tip   # 次の始めの上まで運んだ。紙に付けるのは次の回
                        return self._pos
                self._at += 1
                self._part = None
                if self._up or self._pos is None:
                    self.strokes += 1   # 筆を紙に付けた回数（Plus のストロークの数え方）
                    self._up = False
                self._pos = tip
                moved = True
                if color is not None:
                    self._take_color(color)
                if len(idx):
                    self._put(idx)
                    self.dabs.extend(capsules)
                    put = put or tip[:2]
        return self._pos

    @staticmethod
    def _rgba(color) -> tuple:
        """筆の色を (R, G, B, A) の整数の組にする（A が無ければ不透明）"""
        return tuple(int(v) for v in (color[:4] if len(color) >= 4 else (*color[:3], 255)))

    def _take_color(self, color):
        """ストロークの筆の 1 色を持つ。color は (R, G, B, A)（human_paint.plan）"""
        self._value = np.array(self._rgba(color), np.uint8)
        self.color = tuple(int(v) for v in color[:3])

    def _fine(self, r) -> float:
        """筆の半径 r の区切りを進む速さの倍数（1 以下）。1 コマの道のりを r × STEP_R までにする（細い筆も FINE_FLOOR × speed までは進む）"""
        if not self.speed:
            return 1.0
        return min(1.0, max(self.STEP_R * float(r) / self.speed, self.FINE_FLOOR))

    def _put_upto(self, idx, capsules, pos):
        """区切りの途中まで進んだ筆先 pos までに、筆の丸が通った画素を置く: 区切りの向きへの射影が筆先より手前の画素と、
        筆先の丸の中の画素（筆の丸の前の半分も紙に付いている。前は射影だけで決め、筆先の丸の前の半分が空いて色が筆の後ろから付いて見えた）。
        置いた分の区切り (始め, 筆先, 半径) を dabs に足す。区切りの残りは、筆先が進んだコマで置く"""
        if not capsules:
            return
        (a, b, r) = capsules[0]
        dx, dy = b[0] - a[0], b[1] - a[1]
        n = dx * dx + dy * dy
        if n <= 0:
            return
        part = self._part
        if part is None or part[0] != self._at:
            w = self._layer.shape[1]
            ys, xs = np.divmod(np.asarray(idx, np.int64), w)
            t = ((xs - a[0]) * dx + (ys - a[1]) * dy) / n
            order = np.argsort(t, kind="stable")
            part = self._part = [self._at, np.asarray(idx)[order], t[order], 0]
        _i, sidx, st, done = part
        k = ((pos[0] - a[0]) * dx + (pos[1] - a[1]) * dy) / n
        upto = int(np.searchsorted(st, k, side="right"))
        if upto > done:
            self._put(sidx[done:upto])
            part[3] = done = upto
            self.dabs.append((tuple(a), (float(pos[0]), float(pos[1])), float(r)))
        # 筆先の丸の中で、まだ置いていない先の画素（射影が筆先より先の画素）。置いた物は並びの先から外して後ろへ回さない
        rest = sidx[done:]
        if len(rest):
            w = self._layer.shape[1]
            ys, xs = np.divmod(rest.astype(np.int64), w)
            # 見えている筆先の丸（pos の半径）で見る。筆圧で区切りの丸（両端の半径の間）より筆先が太いと、区切りの丸の半径で見たのでは
            # 筆先の丸の下に、区切りの終わりまで色の付かない画素が残った（0.1.466 から）
            rt = max(float(r), float(pos[2])) if len(pos) > 2 else float(r)
            near = (xs - pos[0]) ** 2 + (ys - pos[1]) ** 2 <= rt * rt + 1e-6
            near &= ~self._placed.reshape(-1)[rest]
            if near.any():
                self._put(rest[near])
                self.dabs.append(((float(pos[0]), float(pos[1])), (float(pos[0]), float(pos[1])), rt))

    def _put(self, idx):
        """idx の画素に、いまのストロークの筆の 1 色（_value）を置く。画素ごとの手本の色は写さない（#432）"""
        flat = self._layer.reshape(-1, 4)
        flat[idx] = self._value
        self._placed.reshape(-1)[idx] = True
        self._laid += len(idx)
        self.dirty = True
        if len(idx):
            self._shown_value = tuple(int(v) for v in self._value)
            ys, xs = np.divmod(np.asarray(idx, np.int64), self._layer.shape[1])
            box = (int(ys.min()), int(ys.max()) + 1, int(xs.min()), int(xs.max()) + 1)
            b = self._box
            self._box = box if b is None else (min(b[0], box[0]), max(b[1], box[1]), min(b[2], box[2]), max(b[3], box[3]))

    def take_box(self):
        """前に呼んでから筆が画素を置いた所を囲む四角 (y0, y1, x0, x1) と、その中のレイヤーの画素（RGBA）。置いていなければ None。
        画面のレイヤーへは、この四角だけを写す（絵全体を毎コマ写すと、1 コマに 10 ミリ秒を超え、画面のコマが遅れた）"""
        box, self._box = self._box, None
        if box is None:
            return None
        y0, y1, x0, x1 = box
        return box, np.ascontiguousarray(self._layer[y0:y1, x0:x1])

    def _finish(self):
        self.done = True
        self._pos = None

    def progress(self):
        """筆の進み (何回目か, その回の塗る画素のうち塗った割合)。1 回目は塗る所の全体、2 回目からは手本と違って残った所の塗り直し。
        まだ塗っていない（塗る順を作っている）ときは None"""
        done = self._laid
        rounds = list(self._rounds)   # 裏の計算が足していくので、写してから読む
        if not done or not rounds:
            return None
        for i, n in enumerate(rounds, 1):
            if done < n or i == len(rounds):
                return i, min(1.0, done / n)
            done -= n

    @property
    def tip(self):
        """見えている筆先 (x, y, 半径)。待っているときは None"""
        return self._pos

    @property
    def touching(self) -> bool:
        """筆が紙に付いているか（上げて運んでいる間は False）"""
        return self._pos is not None and not self._up

    def layer_rgba(self) -> np.ndarray:
        """いまのコマのレイヤーの画素。筆が置いた所は、そのストロークの筆の色"""
        return (self._layer if self._layer is not None else self.existing).copy()

    def score(self, layer_rgba: np.ndarray) -> dict:
        from atelier.paint.refine_ops import composite, region_of, score_colors
        goal = np.asarray(self.after, np.uint8)
        below = np.asarray(self.below if self.below is not None else self.before, np.uint8)[..., :3]
        region = region_of(goal, below)
        if not region.any():
            # 見え方が初めから手本どおり（塗る所が無い）。筆を出さずに終える
            return {"mean_diff": 0.0, "close": 1.0, "outside": 0.0, "error": 0.0}
        return score_colors(composite(below, layer_rgba), goal, region)
