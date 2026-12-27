"""原画（模型の描いた元の絵）を高画質にする計算を、本筋の横で進める部品と、その結果から良くなった所だけを採る計算。

原画の直しは、構図ラフから仕上げの前まで標準の画質で行う（広げて描くと 1 歩が約 6 倍になり、直しの待ちが描画全体の 8 割を占めた）。
広げて描き込むのは、形を直しきったあとの 1 度だけにし、仕上げの前の工程を描いている間に計算を済ませる。
"""
import threading
import time

FINER_LEAST = 0.97   # 部位ごとの細かさ（明るさの勾配の平均）が元の絵のこれより下がった所は、元の絵のままにする（私の推測）
SOFT = 1.5           # 採る所と残す所の境のぼかし（画素。私の推測）


class Behind:
    """描き手の計算を 1 つだけ、別の糸で動かす。工程の流れを止めたら、次の 1 歩で計算もやめる"""

    def __init__(self, painter):
        self.painter = painter
        self.cancelled = threading.Event()
        self.thread = None
        self.image = self.error = None
        self.seconds = 0.0
        self.on_step = None   # 計算の歩を知らせる先（呼び側があとから付けてよい）

    def _step(self, *at):
        from atelier.ai.engine import Stopped
        if self.cancelled.is_set() or getattr(self.painter, "stop", False) is True:
            raise Stopped("止めました")
        if self.on_step is not None and at:
            self.on_step(*at)

    def start(self, call):
        """call(on_step) を別の糸で始める。前の計算が残っていれば、終わるのを待ってから始める"""
        if self.thread is not None:
            self.thread.join()
        self.image = self.error = None

        def run():
            t0 = time.time()
            try:
                self._step()
                self.image = call(self._step)
            except BaseException as e:   # noqa: BLE001  別の糸の例外は、受け取る側（工程の流れ）が読む
                self.error = e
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
    return take, coarser


def compose(source, drawn, take):
    """take の画素を drawn、ほかを source にした絵。境だけをわずかにぼかす"""
    import numpy as np
    from PIL import Image
    from scipy import ndimage as nd
    a, b = (np.asarray(im.convert("RGB"), np.float32) for im in (source, drawn))
    soft = nd.gaussian_filter(np.asarray(take, np.float32), SOFT)
    soft[~nd.binary_dilation(take, iterations=round(SOFT * 2))] = 0.0   # 残すと決めた所の奥は 1 画素も変えない
    return Image.fromarray(np.clip(np.rint(a + (b - a) * soft[..., None]), 0, 255).astype(np.uint8))
