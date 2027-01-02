"""原画（模型の描いた元の絵）を高画質にする計算を、本筋の横で進める部品と、その結果から良くなった所だけを採る計算。

原画の直しは、構図ラフから仕上げの前まで標準の画質で行う（広げて描くと 1 歩が約 6 倍になり、直しの待ちが描画全体の 8 割を占めた）。
広げて描き込むのは、形を直しきったあとの 1 度だけにし、仕上げの前の工程を描いている間に計算を済ませる。
"""
import threading
import time

FINER_LEAST = 0.97   # 部位ごとの細かさ（明るさの勾配の平均）が元の絵のこれより下がった所は、元の絵のままにする（私の推測）
RIM = 6              # 残す部位の外側で、元の絵のままにする幅（画素。輪郭線の太さと、描き込みでずれる分。私の推測）
MOVED_MOST = 2       # 輪郭の重なりが一番大きくなるずれが、これ（画素）を超えたら、形が動いたとみる（本物の模型の描き込みでは、顔も両手もずれ 0。私の推測）
SAME_LEAST = 0.6     # 輪郭の重なり（相関）がこれに届かなければ、別の形に描き替わったとみる（本物の模型の描き込みでは 0.86〜0.90。私の推測）
SOFT = 1.5           # 採る所と残す所の境のぼかし（画素。私の推測）


running: list = []   # いま別の糸で動いている計算（Behind）。筆の速さが残りの秒を読む


def back_left():
    """別の糸の計算が終わるまでの秒の見積もりと、その間は筆が色の工程へ進めないか。動いていない・まだ 1 歩も済んでいないときは None"""
    got = [(left, b.holds_colour) for b in list(running) if (left := b.left()) is not None]
    return max(got, key=lambda x: (x[1], x[0]), default=None)


class Behind:
    """描き手の計算を 1 つだけ、別の糸で動かす。工程の流れを止めたら、次の 1 歩で計算もやめる"""

    again = 0.0           # 終わったあとに続く、同じ計算の見込みの回数
    holds_colour = False  # 終わるまで、筆が色の工程へ進めない計算か（原画の形の直し）

    def __init__(self, painter):
        self.painter = painter
        self.cancelled = threading.Event()
        self.thread = None
        self.image = self.error = None
        self.seconds = 0.0
        self.on_step = None   # 計算の歩を知らせる先（呼び側があとから付けてよい）
        self.at = None        # 初めの 1 歩の時刻、済んだ歩、全部の歩、今の歩の時刻

    def left(self):
        """今の計算の残りの秒（続く計算の見込みも足す）。歩の速さが分からないうちは None"""
        at = self.at
        if at is None or at[1] <= at[4]:
            return None
        first, i, n, now, i0 = at
        each = (now - first) / (i - i0)
        return max(0.0, each * (n - i) - (time.time() - now)) + self.again * each * n

    def _step(self, *at):
        from atelier.ai.engine import Stopped
        if self.cancelled.is_set() or getattr(self.painter, "stop", False) is True:
            raise Stopped("止めました")
        if len(at) >= 2:
            now, was = time.time(), self.at
            self.at = (now, at[0], at[1], now, at[0]) if was is None or at[0] <= was[1] else (was[0], at[0], at[1], now, was[4])
        if self.on_step is not None and at:
            self.on_step(*at)

    def start(self, call):
        """call(on_step) を別の糸で始める。前の計算が残っていれば、終わるのを待ってから始める"""
        if self.thread is not None:
            self.thread.join()
        self.image = self.error = self.at = None

        def run():
            t0 = time.time()
            running.append(self)
            try:
                self._step()
                self.image = call(self._step)
            except BaseException as e:   # noqa: BLE001  別の糸の例外は、受け取る側（工程の流れ）が読む
                self.error = e
            finally:
                running.remove(self)
            self.seconds = round(time.time() - t0, 1)
        self.thread = threading.Thread(target=run, name="source-polish", daemon=True)
        self.thread.start()

    def ready(self, wait: float = 0.0) -> bool:
        """計算が終わっているか。wait 秒まで待つ"""
        if self.thread is None:
            return False
        self.thread.join(wait)
        return not self.thread.is_alive()

    def result(self):
        """計算の答え。例外で終わっていれば、その例外を呼び側の糸で上げる"""
        if self.error is not None:
            raise self.error
        return self.image

    def drop(self):
        """始めた計算を捨てる。次の計算は、また始められる"""
        self.close()
        self.cancelled.clear()

    def close(self):
        """計算をやめさせ、糸が終わるのを待つ。待たずに返すと、次の描画が同じ模型を同時に使う"""
        self.cancelled.set()
        if self.thread is not None:
            self.thread.join()
            self.thread = None


def joined(draw):
    """工程の流れ draw に、横で動かす計算（behind）を渡し、どの終わり方でも糸を残さない"""
    import functools

    @functools.wraps(draw)
    def run(painter, *args, **kw):
        behind, aside = Behind(painter), Behind(painter)
        aside.again = 0.5      # 直しは 1 回で済まないことがある（私の推測。多く見込むほど筆がゆっくり進む）
        aside.holds_colour = True
        behind.aside = aside   # 工程の中の描き直しを動かす糸。高画質の計算とは別に始めて、別に待つ
        try:
            return draw(painter, *args, behind=behind, **kw)
        finally:
            behind.close()
            aside.close()
    return run


def _fineness(image):
    import numpy as np
    from scipy import ndimage as nd
    lum = np.asarray(image.convert("L"), np.float32)
    return np.hypot(nd.sobel(lum, 0), nd.sobel(lum, 1)) / 8.0


def finer_area(source, drawn, labels=None):
    """高画質にした絵 drawn のうち、細かさが元の絵 source より落ちていない部位の画素（真偽の配列）と、落ちた部位の番号。
    部位分けが無ければ絵の全体を 1 つの部位とみる"""
    import numpy as np
    old, new = _fineness(source), _fineness(drawn)
    parts = np.zeros(old.shape, np.int32) if labels is None or np.shape(labels) != old.shape else np.asarray(labels)
    take, coarser = np.zeros(old.shape, bool), []
    for k in np.unique(parts):
        here = parts == k
        if new[here].mean() >= old[here].mean() * FINER_LEAST:
            take |= here
        else:
            coarser.append(int(k))
    return apart(take), coarser


def apart(take):
    """採る所を、残す所の縁から離す。境が輪郭線の上に乗ると、線の片側だけが描き直した絵になり、手の輪郭が欠けた"""
    from scipy import ndimage as nd
    return take if take.all() else nd.distance_transform_edt(take) > RIM   # 斜めの縁でも同じ幅だけ離す


def moved(source, drawn, box) -> bool:
    """枠 box の中の形が、drawn で source から動いたか、別の形に描き替わったか。輪郭の強さの重なりが一番大きくなるずれを探す。
    体の点の読みは、同じ顔でも揺れる。本物の模型の描き込みで、1 画素も動いていない顔の目と鼻の点が 7〜11 画素動き、
    「顔が動いた」と読む境目（目の間の 0.25 倍 = 11.6 画素）のすぐ手前だった。点が動いたと読んだ顔を、画素で確かめるために使う。
    測れない枠（小さい・輪郭が無い）は、確かめられないので真を返す（点の読みに任せる）"""
    import numpy as np
    x0, y0, x1, y1 = (int(round(v)) for v in box)
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(source.width, x1), min(source.height, y1)
    reach = max(MOVED_MOST + 2, min(x1 - x0, y1 - y0) // 8)   # ずれを探す幅
    if min(x1 - x0, y1 - y0) < 4 * reach or drawn.size != source.size:
        return True
    a, b = (_fineness(im.crop((x0, y0, x1, y1))) for im in (source, drawn))
    core = a[reach:-reach, reach:-reach]
    power = float((core * core).sum())
    if power <= 0.0:
        return True
    best = (-1.0, 0, 0)
    for dy in range(-reach, reach + 1):
        for dx in range(-reach, reach + 1):
            part = b[reach + dy:b.shape[0] - reach + dy, reach + dx:b.shape[1] - reach + dx]
            other = float((part * part).sum())
            if other > 0.0:
                best = max(best, (float((core * part).sum()) / np.sqrt(power * other), -abs(dx) - abs(dy), (dx, dy)))
    if best[0] < 0.0:
        return True
    dx, dy = best[2]
    return bool(np.hypot(dx, dy) > MOVED_MOST or best[0] < SAME_LEAST)


def without(take, keep):
    """採る所 take から、残すと決めた所 keep と、その縁を外す。縁を離すのは keep のまわりだけにする。全体を apart に通し直すと、
    囲みを 1 つ戻すたびに、ほかの残す所の縁まで RIM ずつ広がり、触っていない所の絵が回ごとに変わった"""
    from scipy import ndimage as nd
    return take & (nd.distance_transform_edt(~keep) > RIM) if keep.any() else take


def compose(source, drawn, take):
    """take の画素を drawn、ほかを source にした絵。境だけをわずかにぼかす"""
    import numpy as np
    from PIL import Image
    from scipy import ndimage as nd
    a, b = (np.asarray(im.convert("RGB"), np.float32) for im in (source, drawn))
    soft = nd.gaussian_filter(np.asarray(take, np.float32), SOFT)
    soft[~nd.binary_dilation(take, iterations=round(SOFT * 2))] = 0.0   # 残すと決めた所の奥は 1 画素も変えない
    return Image.fromarray(np.clip(np.rint(a + (b - a) * soft[..., None]), 0, 255).astype(np.uint8))
