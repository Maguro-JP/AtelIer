"""Pro の仕上げで、前の工程が手本（模型の描いた土台の絵）から崩した細部を、手本に寄せて戻す。

Pro は土台の絵を面ごとの 1 色で塗り直し（塗り）、そこに影・明暗・ハイライトを重ねる。面を 1 色にすると、
目の瞳や光、まつ毛、指の境、物の輪郭のような細い所が消え、縁が階段になる。前の仕上げは手本の色の小さい印を
描き足すだけで、肌と顔を外していたので、崩れた目・指・縁はそのまま残った（帳簿 B-197、0 画素の工程）。

戻すのは、手本か今の絵に縁（明るさの勾配）のある所の近く（目・指・輪郭・模様）と、部位分けが読めれば顔と腕だけ。
そこでも、手本との差が小さい画素は触らず、差が大きいほど手本の色に寄せる。縁の無い広い面（影・明暗を塗った面）は
変えないので、前の工程で塗った陰はそのまま残る。
"""

# 縁とみなす明るさの勾配（Sobel を 8 で割った、0〜255 の明るさの差）。手本の線・瞳の縁・指の境はこれより強い（私の推測の線）
EDGE = 10.0
# 縁のまわりに広げる幅（長い辺に対する割合）。塗りの階段の縁は、手本の縁から 2〜3 画素ずれる
REACH = 0.004
# 手本との差（どれかの色の差、0〜255）。LOW 以下は触らず、HIGH 以上は手本の色にする。その間は差に比べて寄せる
LOW, HIGH = 8.0, 32.0
# 部位分けの番号のうち、崩れを戻す部位（顔、右腕、左腕。手は腕に入る。atelier/ai/rough_strokes.LIMB_LABELS と同じ番号）
PARTS = (11, 14, 15)


def toward_reference(reference, painting, *, labels=None, keep=None):
    """painting の、手本 reference から崩れた細部を手本に寄せた絵と、変えた画素の数を返す。
    大きさが違えば手本を painting の大きさに合わせる。labels は手本の部位分けの番号（無ければ縁だけで決める）。
    keep は手本に戻さない画素（直しで変えた所。painting と同じ大きさの真偽の配列）。手本にあった崩れを直した所を戻さない"""
    import numpy as np
    from PIL import Image
    from scipy import ndimage as nd

    size = painting.size
    guide = reference.convert("RGB")
    if guide.size != size:
        guide = guide.resize(size, Image.Resampling.LANCZOS)
    ref = np.asarray(guide, dtype=np.float32)
    cur = np.asarray(painting.convert("RGB"), dtype=np.float32)
    weights = np.array([0.299, 0.587, 0.114], dtype=np.float32)

    def edges(a):
        lum = a @ weights
        return np.hypot(nd.sobel(lum, 0), nd.sobel(lum, 1)) / 8.0 > EDGE

    reach = max(1, round(max(size) * REACH))
    # 今の絵の縁も入れる。塗りの階段の縁は手本の縁の外にもあり、手本の縁の近くだけを戻すと、
    # ずれた縁と戻した縁が並んで二重の輪郭になった
    area = nd.binary_dilation(edges(ref) | edges(cur), iterations=reach)
    if labels is not None:
        parts = np.asarray(labels)
        if parts.shape != area.shape:
            parts = np.asarray(Image.fromarray(parts.astype(np.uint8)).resize(size, Image.Resampling.NEAREST))
        area |= np.isin(parts, PARTS)
    if keep is not None and np.shape(keep) == area.shape:
        # 直した所と、そのまわりのぼかしの幅を外す（境目のぼかしが直した所へ染み込まないように）
        area &= ~nd.binary_dilation(np.asarray(keep, dtype=bool), iterations=reach * 2)
    # 戻す所の境目をぼかし、戻した所と戻さない所の間に段を作らない
    soft = np.clip(nd.gaussian_filter(area.astype(np.float32), reach * 0.7) * 1.6, 0.0, 1.0)
    gap = np.abs(ref - cur).max(axis=2)
    pull = soft * np.clip((gap - LOW) / (HIGH - LOW), 0.0, 1.0)
    if keep is not None and np.shape(keep) == area.shape:
        pull[np.asarray(keep, dtype=bool)] = 0.0   # 直した画素そのものは 1 つも変えない
    out = np.clip(np.rint(cur + pull[..., None] * (ref - cur)), 0, 255).astype(np.uint8)
    changed = int((out != cur.astype(np.uint8)).any(axis=2).sum())
    if not changed:
        return painting, 0
    result = Image.fromarray(out, "RGB")
    if painting.mode != "RGB":
        result = result.convert(painting.mode)
    return result, changed
