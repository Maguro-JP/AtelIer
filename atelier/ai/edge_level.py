"""元の絵の、物と背景の境に出た画素の段（ぎざぎざ）を、縁に沿ってだけならす。

模型の絵は、明るい服と暗い壁のような強い境で、縁の線が数画素ごとに途切れて、点線のぎざぎざになる。塗りも仕上げも元の絵の色を手本にするので、
そのまま完成の絵に残った。縁の向きにたどって平均を取るので、縁をまたぐ向きにはぼけない。
ならすのは、段があり、縁の両側が平らな所だけ。髪の筋・服の模様は両側がすぐ変わるので外れる。手と顔は keep で渡し、1 画素も変えない"""
from __future__ import annotations

REACH = 9          # 縁に沿ってたどる長さ（画素）。段 1 つの長さ（4〜6 画素）より長くする
ROUGH = 5.0        # 段と読む、ならす前と後の色の差
SIDE_FLAT = 12     # 縁から 3〜7 画素離れた所の明るさの揺れ。これより揺れる側があれば、境ではなく筋か模様


def level(image, keep=()):
    """（ならした絵, 変えた画素数）。keep は触らない囲み（手、顔）"""
    import numpy as np
    from PIL import Image
    from scipy import ndimage as nd

    rgb = np.asarray(image.convert("RGB")).astype(np.float32)
    gray = rgb @ np.array([.3, .59, .11], np.float32)
    soft = nd.gaussian_filter(gray, 1.0)
    dy, dx = nd.sobel(soft, 0) / 8, nd.sobel(soft, 1) / 8
    xx2, yy2, xy2 = (nd.gaussian_filter(v, 2.5) for v in (dx * dx, dy * dy, dx * dy))
    strong = np.sqrt(xx2 + yy2)
    single = np.sqrt((xx2 - yy2) ** 2 + 4 * xy2 ** 2) / (xx2 + yy2 + 1e-3)   # 1 に近いほど、向きが 1 つに決まる縁
    turn = .5 * np.arctan2(2 * xy2, xx2 - yy2) + np.pi / 2
    along_x, along_y = np.cos(turn), np.sin(turn)
    rows, cols = np.mgrid[:gray.shape[0], :gray.shape[1]].astype(np.float32)

    def at(v, y, x, order=1):
        return nd.map_coordinates(v, [y, x], order=order, mode="nearest")

    total, weight = rgb.copy(), 1.0
    for side in (1, -1):
        x, y, step_x, step_y = cols.copy(), rows.copy(), along_x * side, along_y * side
        for k in range(1, REACH + 1):
            x, y = x + step_x, y + step_y
            w = float(np.exp(-k * k / (2 * (REACH / 2) ** 2)))
            weight += w
            for c in range(3):
                total[..., c] += w * at(rgb[..., c], y, x)
            next_x, next_y = at(along_x, y, x, 0), at(along_y, y, x, 0)
            same = np.where(next_x * step_x + next_y * step_y < 0, -1, 1)   # 向きには裏表が無いので、進んで来た側へそろえる
            step_x, step_y = next_x * same, next_y * same
    smooth = total / weight
    rough = nd.gaussian_filter(np.abs(smooth - rgb).max(2) * (strong > 6), 2.0)
    flat, light = np.ones_like(gray), nd.gaussian_filter(gray, .7)
    for side in (1, -1):
        away = np.stack([at(light, rows - along_x * side * k, cols + along_y * side * k) for k in (3, 5, 7)])
        flat *= np.ptp(away, 0) < SIDE_FLAT
    flat = nd.gaussian_filter(nd.median_filter(flat, 5), 1.0)
    amount = (np.clip((strong - 6) / 6, 0, 1) * np.clip((single - .75) / .15, 0, 1)
              * np.clip((rough - ROUGH / 2) / (ROUGH / 2), 0, 1) * np.clip(flat * 1.5, 0, 1))
    for x0, y0, x1, y1 in keep:
        amount[max(0, int(y0)):max(0, int(y1)), max(0, int(x0)):max(0, int(x1))] = 0
    out = (rgb + (smooth - rgb) * amount[..., None]).clip(0, 255).round().astype(np.uint8)
    changed = int((out != np.asarray(image.convert("RGB"))).any(2).sum())
    return (Image.fromarray(out) if changed else image), changed
