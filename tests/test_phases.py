"""工程に分けて描く（atelier/ai/phases.py）を偽の模型と偽の検品で通す。
工程は人の描き方の 9。崩れは前の工程へ戻らず、今の絵の崩れた所の囲みの中だけを直す（外は 1 画素も変えない）。
囲めない崩れ（人数は余分な人の枠、読めない工程は読めなかった部位の枠で囲む）も、手を替えて直しても消えない崩れも、
利用者に聞いて止まらず、絵の全体も描き直さない。絵を前のまま残し、残った崩れとして次の工程へ進み、最後に知らせる。
累計は絵が変わった回だけを数える。
偽の検品は必ず「何回目かで通る」形にして、試験が終わらなくならないようにする"""
import os
import re
import sys
import unittest
from unittest import mock
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT / ".cache" / "simple" / "lib"))
sys.path.insert(0, str(ROOT))

from atelier.ai import phases  # noqa: E402
from atelier.ai import phase_tools as pt  # noqa: E402
from atelier.ai import phase_items as items  # noqa: E402
from atelier.ai.engine import Stopped, Studio  # noqa: E402
from tests.test_draw import FakePainter, FakeWords  # noqa: E402

HAND = {"readable": True, "bad": ["手 1: 指が 6 本"], "hands": [{"box": [10, 10, 30, 30], "bad": ["指が 6 本"], "seen": True}],
        "feet": [], "faces": []}
CLEAN_HAND = {"readable": True, "bad": [], "hands": [], "feet": [], "faces": []}


def figure(size=(64, 96)):
    """白い紙に、暗い人物（体と頭）を置いた絵。右側を明るくして光の向きが読めるようにする"""
    from PIL import Image, ImageDraw
    w, h = size
    im = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(im)
    d.rectangle([w * 0.35, h * 0.25, w * 0.5, h * 0.95], fill=(60, 60, 80))
    d.rectangle([w * 0.5, h * 0.25, w * 0.65, h * 0.95], fill=(150, 150, 170))
    d.ellipse([w * 0.38, h * 0.05, w * 0.62, h * 0.25], fill=(120, 100, 90))
    # 目の検品用に、左右対称の白いハイライトを描く（空の顔を「検品合格」と誤認しない）
    r = max(1, int(min(w, h) * 0.025))
    for x in (w * 0.45, w * 0.55):
        d.ellipse([x - r, h * 0.15 - r, x + r, h * 0.15 + r], fill=(255, 255, 255))
    return im


def sketch(size=(64, 96)):
    """白い紙に、細い黒い線で描いたラフ画（人物の輪郭と目の線）。線画の工程の絵"""
    from PIL import Image, ImageDraw
    w, h = size
    im = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(im)
    d.ellipse([w * 0.38, h * 0.05, w * 0.62, h * 0.25], outline=(0, 0, 0), width=1)  # 頭の輪郭
    d.rectangle([w * 0.35, h * 0.25, w * 0.65, h * 0.95], outline=(0, 0, 0), width=1)  # 体の輪郭
    d.line([w * 0.45, h * 0.15, w * 0.55, h * 0.15], fill=(0, 0, 0), width=1)  # 目の線（内側の細い線）
    return im


def tilted_land(size=(128, 96), slope=0.09):
    """上が白い空、下が灰色の地面の風景。地平線が slope だけ傾いている（右下がり）"""
    from PIL import Image, ImageDraw
    w, h = size
    im = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(im)
    for x in range(w):
        y = int(h // 2 + (x - w // 2) * slope)
        d.line([x, y, x, h], fill=(90, 90, 90))
    return im


def _light_gradient(im, amount=10):
    """絵に左から右への明るさの段差を付ける（光の向きが読めるようにする）。
    均一な色の絵だと、光源の検品が「明るさが平たい」と崩れを出す。なだらかな勾配だと色が連続的にばらまき下塗りの色数が増えるので、段差にする（左半分 -5、右半分 +5）。
    段差は水・葉の明るさの広がり（20 未満で崩れ）に 5 しか足さない"""
    import numpy as np
    from PIL import Image
    a = np.asarray(im.convert("RGB"), dtype=np.float32)
    w = a.shape[1]
    step = np.full((1, w, 1), -amount / 2, dtype=np.float32)
    step[:, w // 2:, :] = amount / 2
    return Image.fromarray(np.clip(a + step, 0, 255).astype("uint8"))


def water_scene(size=(64, 96), with_light=False):
    """空・地面・水（青い所）の風景。光があるときは水に明るい縦の筋を入れる。右を明るくして光の向きが読めるようにする"""
    from PIL import Image, ImageDraw
    w, h = size
    im = Image.new("RGB", (w, h), (200, 220, 240))  # 空
    d = ImageDraw.Draw(im)
    d.rectangle([0, h // 2, w, h], fill=(90, 110, 90))  # 地面
    d.rectangle([0, int(h * 0.62), w, h], fill=(40, 90, 140))  # 水（青）
    if with_light:
        # 水の光の筋。3 か所に太めの筋を入れ、水の 9% ほどを明るくする（95パーセンタイルが光の明るさに届くため）
        for cx in (w * 0.3, w * 0.5, w * 0.7):
            for x in range(int(cx) - 2, int(cx) + 2):
                d.line([x, int(h * 0.62), x, h], fill=(220, 230, 250), width=1)
    return _light_gradient(im)


def leaf_scene(size=(64, 96), with_gloss=False):
    """木の葉（緑の塊）の風景。つやがあるときは葉に明るい点を散らす。右を明るくして光の向きが読めるようにする"""
    from PIL import Image, ImageDraw
    w, h = size
    im = Image.new("RGB", (w, h), (220, 225, 235))
    d = ImageDraw.Draw(im)
    d.rectangle([0, h // 2, w, h], fill=(120, 100, 80))
    d.ellipse([w * 0.15, h * 0.1, w * 0.85, h * 0.55], fill=(40, 110, 50))  # 葉の塊
    d.rectangle([w * 0.48, h * 0.5, w * 0.52, h], fill=(90, 60, 40))  # 幹
    if with_gloss:
        import numpy as np
        rng = np.random.default_rng(3)
        for _ in range(40):
            x = int(rng.integers(w * 0.2, w * 0.8))
            y = int(rng.integers(h * 0.15, h * 0.5))
            d.ellipse([x - 1, y - 1, x + 1, y + 1], fill=(180, 230, 140))  # 葉のつや
    return _light_gradient(im)


def car_side_scene(size=(64, 96), flat_tire=False):
    """横から見た車。車体と 2 つの黒いタイヤ（円）。flat_tire なら右のタイヤの下を平らにする。右を明るくして光の向きが読めるようにする"""
    from PIL import Image, ImageDraw
    w, h = size
    im = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(im)
    d.rectangle([w * 0.15, h * 0.35, w * 0.85, h * 0.6], fill=(180, 40, 40))  # 車体
    d.rectangle([w * 0.3, h * 0.2, w * 0.7, h * 0.38], fill=(180, 40, 40))   # キャビン
    for cx in (w * 0.3, w * 0.7):
        r = max(4, int(min(w, h) * 0.11))
        d.ellipse([cx - r, h * 0.55 - r, cx + r, h * 0.55 + r], fill=(20, 20, 20))
    if flat_tire:
        # 右のタイヤの下を平らに切る（白で塗りつぶす）
        d.rectangle([w * 0.7 - 12, h * 0.55 + 6, w * 0.7 + 12, h * 0.55 + 12], fill=(255, 255, 255))
    return _light_gradient(im)


def car_front_scene(size=(64, 96), asym=False):
    """正面から見た車。左右対称。asym なら右側を潰す。右を明るくして光の向きが読めるようにする"""
    from PIL import Image, ImageDraw
    w, h = size
    im = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(im)
    d.rectangle([w * 0.2, h * 0.3, w * 0.8, h * 0.75], fill=(40, 80, 180))  # 車体
    d.rectangle([w * 0.3, h * 0.15, w * 0.7, h * 0.32], fill=(40, 80, 180))  # キャビン
    d.rectangle([w * 0.28, h * 0.55, w * 0.42, h * 0.62], fill=(240, 240, 200))  # 左のライト
    d.rectangle([w * 0.58, h * 0.55, w * 0.72, h * 0.62], fill=(240, 240, 200))  # 右のライト
    if asym:
        # 右側を潰す（右半分の車体を白で削る）
        d.polygon([(w * 0.65, h * 0.3), (w * 0.8, h * 0.3), (w * 0.8, h * 0.75), (w * 0.65, h * 0.75)], fill=(255, 255, 255))
        d.rectangle([w * 0.58, h * 0.55, w * 0.65, h * 0.62], fill=(255, 255, 255))
    return _light_gradient(im)


def road_scene(size=(64, 96), converge=True):
    """道路の風景。converge なら道の両端が地平線で 1 点に集まる。平行なら両端が平行（斜めの平行線）。
    右を明るくして光の向きが読めるようにする"""
    from PIL import Image, ImageDraw
    w, h = size
    im = Image.new("RGB", (w, h), (200, 220, 240))
    d = ImageDraw.Draw(im)
    d.rectangle([0, h // 2, w, h], fill=(110, 130, 90))  # 地面
    if converge:
        d.polygon([(w * 0.3, h), (w * 0.7, h), (w * 0.52, h // 2), (w * 0.48, h // 2)], fill=(90, 90, 90))  # 収束する道
    else:
        # 斜めの平行な道。両端が同じ傾きで、地平線に集まらない
        d.polygon([(w * 0.25, h), (w * 0.55, h), (w * 0.75, h // 2), (w * 0.45, h // 2)], fill=(90, 90, 90))
    return _light_gradient(im)


def _scene_checks():
    """体・構図・依頼物は合格させる。風景・車の場面では、手・顔・体を見る模型は使わない"""
    class C:
        @staticmethod
        def request(image, prompt):
            return {"readable": True, "missing": [], "extra": [], "people": [], "body": []}

        @staticmethod
        def body(image, prompt, tags=None):
            return {"readable": True, "bad": [], "avoid": []}

        @staticmethod
        def points(image):
            w, h = image.size
            return {"readable": True, "points": {}}

        @staticmethod
        def pose(image):
            return {"readable": True, "bad": [], "map": image}

        @staticmethod
        def hands(image, prompt):
            return dict(CLEAN_HAND)
    return C


def mean_diff(a, b):
    """2 枚の絵の平均の差（0-255）。DIFF_MIN と比べる"""
    import numpy as np
    x = np.asarray(a.convert("RGB"), dtype=np.int16)
    y = np.asarray(b.convert("RGB"), dtype=np.int16)
    return float(np.abs(x - y).max(axis=2).mean())


class Painter(FakePainter):
    abilities = (True, True)
    steps = 20

    def __init__(self):
        super().__init__()
        self.log = []

    def paint(self, prompt, seed, on_step=None, **kw):
        self.log.append(("paint", seed, self.steps, "base" in kw and kw["base"] is not None, kw.get("size")))
        super().paint(prompt, seed, on_step=on_step, **kw)
        # 頼み・種によらず同じ絵を返すと、同じ工程の繰り返しを見分けられない。種ごとに人物の色を変える
        im = figure(kw.get("size") or (64, 96))
        from PIL import ImageChops
        # 描き重ね（base あり）は土台の絵を元に描くので、白紙からの描きとは違う絵になる。本物の模型と同じく、base の有無で絵を変える。
        # 白紙から描くのはラフ画の 1 回と、利用者が選んだ描き直しだけ（種ごとに人物の色を変える）
        shift = (seed + 11) % 23 if ("base" in kw and kw["base"] is not None) else seed % 23
        im = ImageChops.add(im, im.point(lambda _v: shift))
        if kw.get("on_preview"):
            # 途中の絵は拡散の途中の絵で、最後の絵とは違う。本物の模型と同じく、途中の絵を最後の絵と別の物にする
            pv_im = figure(kw.get("size") or (64, 96))
            pv_im = ImageChops.add(pv_im, pv_im.point(lambda _v: (seed + 5) % 23))
            kw["on_preview"](pv_im)
        return im

    def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
        self.log.append(("redraw", seed, kw.get("strength")))
        self.masks = getattr(self, "masks", []) + [mask]
        # 本物の模型と同じく絵全体を返し、囲みの中だけでなく外も変える（外を元に戻すのは phases の役目）。回ごとに違う絵にする
        from PIL import ImageChops
        return ImageChops.add(image.convert("RGB"), image.convert("RGB").point(lambda _v: 5 + seed % 7))


class FirstPainter(Painter):
    """白紙から描いた初めの絵（土台）を覚える画家。偽の検品が、土台のままの所かどうかで崩れを決めるのに使う"""

    first = None

    def paint(self, prompt, seed, on_step=None, **kw):
        im = super().paint(prompt, seed, on_step=on_step, **kw)
        if kw.get("base") is None and self.first is None:
            self.first = im
        return im


class ScenePainter(Painter):
    """描くたびに、決めた場面の絵を返す画家。場面は paint のたびに同じ絵（直しの描き直しは Painter の redraw がずらす）"""

    scene = None   # (size) -> Image を返す関数

    def paint(self, prompt, seed, on_step=None, **kw):
        self.log.append(("paint", seed, self.steps, "base" in kw and kw["base"] is not None, kw.get("size")))
        size = kw.get("size") or (64, 96)
        return self.scene(size)


BAD_TIMES = 3   # 崩れを返し続ける検品が、何回目で通るか（必ず通る回を持たせ、試験を終わらせる）


def checks(always_bad: bool):
    """always_bad: どの検品も最初の BAD_TIMES 回は崩れを返し、そのあと通る。False: 1 回目だけ崩れを返す"""
    seen = {"request": 0, "body": 0, "hands": 0, "pose": 0}

    class C:
        @staticmethod
        def request(image, prompt):
            seen["request"] += 1
            # ラフ画では依頼物を検査せず、アタリの確かめで初めて欠落を検出する。
            # request はラフ画 1 回、土台（80 点の一発の絵）の計測 1 回の後、アタリで検品する（アタリの確かめは request を 1 回だけ呼ぶ）。
            bad = not always_bad and seen["request"] == 3
            return {"readable": True, "missing": ["red scarf"] if bad else [], "extra": [], "people": [], "body": []}

        @staticmethod
        def body(image, prompt, tags=None):
            seen["body"] += 1
            return {"readable": True, "bad": ["余分な腕"] if always_bad and seen["body"] <= BAD_TIMES else [], "avoid": []}

        @staticmethod
        def points(image):
            w, h = image.size
            return {"readable": True, "points": {"left_eye": (w * 0.45, h * 0.15), "right_eye": (w * 0.55, h * 0.15),
                                                 "nose": (w * 0.5, h * 0.18), "left_ear": (w * 0.4, h * 0.15),
                                                 "left_shoulder": (w * 0.4, h * 0.27), "right_shoulder": (w * 0.6, h * 0.27)}}

        @staticmethod
        def pose(image):
            seen["pose"] += 1
            bad = always_bad and seen["pose"] <= BAD_TIMES
            w, h = image.size
            # 外れた骨の場所（直しはこの枠と腕・脚の部位の重なりだけを囲む。場所が無いと直す手が無い）
            chains = [{"chain": "left_elbow", "ratio": 3.0, "box": [int(w * .35), int(h * .25), int(w * .5), int(h * .6)]}] if bad else []
            return {"readable": True, "bad": ["骨の長さの比が外れている（left_elbow 3.0）"] if bad else [], "map": image, "chains": chains}

        @staticmethod
        def hands(image, prompt):
            seen["hands"] += 1
            # 下描きの描く工程は手を測らないので（測るのは確かめる工程だけ）、崩れを返す回は BAD_TIMES - 1 回にそろえる。
            # 土台（80 点の一発の絵）の計測が最初の 1 回を消費するので、工程から見える崩れの回数を保つため 1 回分足す
            return dict(HAND) if ((always_bad and seen["hands"] <= BAD_TIMES) or seen["hands"] <= 2) else dict(CLEAN_HAND)
    return C, seen


N = len(phases.PHASES)

def changed(got):
    """絵が変わった回の数（工程の記録と、その中の直しの回）"""
    return sum(bool(r.get("changed")) + bool(r.get("first_changed")) + sum(bool(m.get("changed")) for m in r.get("mends", []))
               for r in got["history"])

def outside_kept(m) -> bool:
    """直しの記録 1 行が囲みの外を変えていないか。絵に入れた直し（changed）は、外の差を測っていて 0。
    入れなかった手（空振り・使えない手）は何も変えていないので、外の差は無い（None）か 0"""
    if m.get("changed"):
        return m.get("outside") == 0
    return m.get("outside") in (0, None)


def hand_only_checks(bad_times=BAD_TIMES - 1):
    """体・構図・依頼物は合格させ、手の検品だけを bad_times 回不合格にする。下描きの限定修正を単独で試す。"""
    seen = {"hands": 0}

    class C:
        @staticmethod
        def request(image, prompt):
            return {"readable": True, "missing": [], "extra": [], "people": [], "body": []}

        @staticmethod
        def body(image, prompt, tags=None):
            return {"readable": True, "bad": [], "avoid": []}

        @staticmethod
        def points(image):
            w, h = image.size
            return {"readable": True, "points": {"left_eye": (w * .45, h * .15), "right_eye": (w * .55, h * .15),
                    "nose": (w * .5, h * .18), "left_ear": (w * .4, h * .15), "right_ear": (w * .6, h * .15),
                    "left_shoulder": (w * .4, h * .27), "right_shoulder": (w * .6, h * .27)}}

        @staticmethod
        def pose(image):
            return {"readable": True, "bad": [], "map": image}

        @staticmethod
        def hands(image, prompt):
            seen["hands"] += 1
            # 土台の計測が最初の 1 回を消費するので、工程から見える不合格の回数を保つため 1 回足す（0 回＝常に合格はそのまま）
            return dict(HAND) if seen["hands"] <= bad_times + (1 if bad_times else 0) else dict(CLEAN_HAND)
    return C


class PhasesTest(unittest.TestCase):
    def run_phases(self, always_bad, painter=None, confirm=None, form_flaws=True):
        painter = painter or Painter()
        C, seen = checks(always_bad)
        if not form_flaws:
            # 体・骨組みの崩れ（「余分な腕」「骨の長さの比が外れている」）は、崩れた所の枠が無い形の崩れで、囲みの中では
            # 直さない（人の形全体を囲まず、ラフ画と土台から描き直す。NoWholeRedrawTest と tests/test_mend_stays_inside.py が見る）。
            # 囲みの中で直せる手の崩れだけを残す
            C.body = staticmethod(lambda image, prompt, tags=None: {"readable": True, "bad": [], "avoid": []})
            C.pose = staticmethod(lambda image: {"readable": True, "bad": [], "map": image})
        said = []
        from atelier.ai import phase_tools as pt
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(painter, "1girl, red scarf", 5, (64, 96), Path(d) / "k", say=said.append, checks=C, confirm=confirm)
            files = sorted(p.name for p in (Path(d) / "k").iterdir())
        return got, painter, seen, said, files

    def test_nine_phases_in_order(self):
        self.assertEqual(phases.NAMES, ["目的", "ラフ画", "アタリ", "線画",
                                        "下塗り", "光源", "影", "ハイライト", "ディテール", "仕上げ"])
        for name, decides, looks, numbers in phases.PHASES:
            self.assertTrue(decides and looks and numbers, name)   # 工程ごとに見る物と判定の数字を決めてある

    def test_flaws_add_fix_phases_until_passed(self):
        got, painter, seen, said, files = self.run_phases(always_bad=True, form_flaws=False)
        self.assertTrue(got["complete"])   # 全部の工程が検品を通ったときだけ完了として返る
        self.assertEqual(got["left"], [])
        self.assertEqual(len(got["phases"]), N)
        self.assertIn("phases.json", files)
        self.assertEqual(got["backs"], 0)   # 前の工程へ戻らない（戻って描き直すと途中で別の絵になった）
        self.assertGreater(got["fixes"], 0)
        plan = got["plan"]
        self.assertEqual(got["need"], len([s for s in plan if s["no"]]))   # 要る工程の数は計画の見せる工程の数
        self.assertEqual([s["no"] for s in plan if s["no"]], list(range(1, got["need"] + 1)))   # 計画の順に 1 つずつ進む
        self.assertTrue(all(s["status"] != "todo" for s in plan))
        kinds = {s["kind"] for s in plan}
        self.assertTrue({"draw", "check", "mend", "recheck"} <= kinds, kinds)   # 描く・確かめる・直す・確かめ直すが別の工程に並ぶ
        for k, s in enumerate(plan):
            if s["kind"] == "recheck":   # 確かめ直すのは、直した項目だけ（直す工程のあとに、同じ工程・同じ項目で並ぶ）
                self.assertTrue(any(x["kind"] == "mend" and x["item"] == s["item"] and x["phase"] == s["phase"] for x in plan[:k]), s)
                last = next(x for x in reversed(plan[:k]) if x["kind"] in ("mend", "check", "recheck", "ask"))
                self.assertEqual((last["kind"], last["item"]), ("mend", s["item"]), s)   # すぐ前は同じ項目の直す工程
        self.assertTrue(all(s["kind"] != "mend" or len(s.get("flaws", [])) >= 1 for s in plan))
        self.assertEqual(got["total"], changed(got))   # 絵が変わった回だけを数える
        mends = [m for r in got["history"] for m in r.get("mends", [])]
        self.assertTrue(mends and all(r["outside"] == 0 for r in mends), mends)   # 囲みの外は 1 画素も変えない
        self.assertEqual(len([f for f in files if f.endswith(".png") and f[:3].isdigit()]), got["total"])
        order = [phases.NAMES.index(r["phase"]) for r in got["history"]]
        self.assertEqual(order, list(range(N)))   # 工程は 1 つずつ順に進み、同じ工程の名前が続けて並ばない
        # ラフ画は測るだけで直さない（見つけた崩れはアタリで確かめる物の一覧に入れる）。ほかの工程は、見つけた崩れを直しきっている。
        # ただし手・足・顔は線画・ディテール・仕上げのどれでも確かめて直す（PART_PHASES）。偽の検品は絵によらず決まった回数だけ
        # 崩れを返すので、同じ結果が 2 回続いた直しは尽きたとみて次の工程へ渡し、後の工程の確かめで消える（最後は完成を上で見る）
        def clean(r):
            left_ = r["after"] if r["fixed"] else r["found"]
            return not left_ or (r["phase"] in phases.PART_PHASES and all(items.item_of(f) in items.REGION_ITEMS for f in left_))
        self.assertTrue(all(r["readable"] and clean(r) for r in got["phases"] if r["phase"] != "ラフ画"))
        thumb = next(r for r in got["phases"] if r["phase"] == "ラフ画")
        self.assertTrue(all(f in thumb.get("listed", []) for f in thumb["found"]), thumb)
        self.assertEqual(painter.steps, 20)
        self.assertTrue(any(s.startswith("工程 1/") for s in said))
        self.assertTrue(all("累計" not in s for s in said))   # 累計の表記は出さない（利用者の指示）

    def test_thumbnail_direct_and_reused(self):
        got, painter, *_ = self.run_phases(always_bad=False)
        paints = [x for x in painter.log if x[0] == "paint" and not x[3]]   # 下描きの線に沿う描き（base あり）は除く
        # ゼロから描くのは土台の一発の絵（画面には出さない）の 1 回だけ。崩れた手は土台を描き直さず、アタリで土台の囲みの中だけを直す。
        # ラフ画はその絵から抜いたラフで、アタリはそのラフから始める。
        # 前は「鉛筆のラフ」の言葉で別の 1 枚を描いていた。土台と別の構図になり、線に土台の色を敷けなかった（検証 46089737769）
        self.assertEqual([x[1] for x in paints], [5], painter.log)
        # 土台（ラフ画）は歩数を割って描く（ラフ画はラフ。時間をかけるのは線画から後。利用者の決まり、2026-12-05）
        self.assertEqual([x[2] for x in paints], [max(4, int(20 * phases.EARLY_STEPS))])
        self.assertIn("picked", got["phases"][1]["numbers"])

    def test_detail_phase_does_not_paint_over_the_picture(self):
        """ディテールの工程は、頼んでいない質感の言葉（DETAIL_WORDS）で描き重ねない（前は質感の言葉で絵全体を描き重ね、斑点を撒いて汚した）"""
        class P(Painter):
            def refine(self, prompt, seed, image, strength=0.5, on_step=None, on_preview=None):
                self.log.append(("refine", seed, strength, prompt))
                return image.copy()
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            painter = P()
            phases.draw(painter, "1girl, red scarf", 5, (64, 96), Path(d) / "k", checks=hand_only_checks(bad_times=0))
        self.assertFalse([x for x in painter.log if x[0] == "refine" and phases.DETAIL_WORDS in str(x[-1])], painter.log)
        self.assertIn("ディテール", phases.NAMES)
        self.assertIn("影", phases.NAMES)
        self.assertIn("ハイライト", phases.NAMES)
        self.assertFalse(any("汚し" in p[1] for p in phases.PHASES))

    def test_back_to_draft_fixes_regions_only_and_stronger(self):
        """手の崩れは、絵全体を描き重ね直さず、崩れた枠の中だけを前より強く直す（手は線画から後で直す）"""
        class P(Painter):
            def refine(self, prompt, seed, image, strength=0.5, on_step=None, on_preview=None):
                self.log.append(("refine", seed, strength))
                return image.copy()
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            painter = P()
            got = phases.draw(painter, "1girl, red scarf", 5, (64, 96), Path(d) / "k", checks=hand_only_checks(bad_times=5))
        self.assertTrue(got["complete"])
        # 下描き（アタリの中。直し終えたラフに 1 回だけ描き重ねる。候補を何枚も描いて選ばない）と線画のペンなぞりは refine で描き重ねる。
        # 下塗りも refine を使うので、強さで分ける（下描き・線画 REFINE、下塗りは土台の色を敷いた絵への描き重ねで BASE_OVER）
        self.assertEqual(sum(1 for x in painter.log if x[0] == "refine" and x[2] == phases.REFINE), 2, painter.log)
        self.assertEqual(sum(1 for x in painter.log if x[0] == "refine" and x[2] == phases.BASE_OVER), 1, painter.log)
        self.assertEqual(sum(1 for x in painter.log if x[0] == "refine" and x[2] == phases.BASE_COLOR), 0, painter.log)   # 白い紙の線画には描き重ねない（色が乗らない）
        fixes = [m["strength"] for r in got["history"] if r["phase"] == "線画" for m in r.get("mends", [])]
        self.assertGreaterEqual(len(fixes), 1, got["history"])
        self.assertEqual(fixes, sorted(fixes))   # 直しを重ねるたびに強くする

    def test_clean_after_first_fix(self):
        got, painter, seen, said, files = self.run_phases(always_bad=False)
        self.assertEqual(got["left"], [])
        self.assertEqual(got["backs"], 0)
        for r in got["phases"]:   # 工程ごとに秒とメモリを残す
            self.assertIn("seconds", r)
            self.assertIn("mem_mb", r)

    def test_no_words_added(self):
        """渡す言葉は頼みの訳だけ。手・足・顔の直しにも five fingers などを足さない。線の工程にも画材の言葉や
        white background を足さない（線の見た目は画素の処理で作る）"""
        got, painter, *_ = self.run_phases(always_bad=True)
        for r in got["history"]:
            for w in r["words"]:
                rest = w.replace("(red scarf:1.3)", "red scarf")
                self.assertEqual({t.strip() for t in rest.split(",") if t.strip()} - {"1girl", "red scarf"}, set(), w)

    def test_stop_between_phases(self):
        painter = Painter()
        C = hand_only_checks()
        orig = C.hands

        def hands(image, prompt):
            painter.stop = True
            return orig(image, prompt)
        C.hands = staticmethod(hands)
        import json
        with TemporaryDirectory() as d:
            with self.assertRaises(Stopped):
                phases.draw(painter, "1girl", 1, (64, 96), Path(d) / "k", checks=C)
            got = json.loads((Path(d) / "k" / "progress.json").read_text(encoding="utf-8"))
            self.assertEqual(got["state"], "stopped")
            self.assertEqual(got["phase"], "ラフ画")   # 手を見る最初の所（土台の手・足・顔の確かめ）で止まった

    def test_unreadable_landmarks_are_a_flaw_not_a_pass(self):
        """体の点を読めない絵は、崩れとして扱い、崩れなしで通さない。読めない部位の場所（体の点）が無いので囲める所が無く、
        人の外枠で体全体を描き直すことはしない（人の形全体の描き直しは絵全体の描き直しと同じで物が変わる）。
        直せなかった崩れは、完成にせず残った崩れとして出す。前は人の外枠を囲んで描き直し、読める絵になるまで続けていた。
        読めないかどうかは絵ごとに決める（最初の BAD_TIMES 枚は読めない）。ほかの検品はいつも通す"""
        _base, _ = checks(always_bad=False)
        unreadable = []   # 読めないと答えた絵

        class NoLandmarks:
            @staticmethod
            def request(image, prompt):
                return {"readable": True, "missing": [], "extra": [], "people": [], "body": []}

            @staticmethod
            def body(image, prompt, tags=None):
                return {"readable": True, "bad": [], "avoid": []}

            @staticmethod
            def pose(image):
                return {"readable": True, "bad": [], "map": image}

            @staticmethod
            def hands(image, prompt):
                return dict(CLEAN_HAND)

            @staticmethod
            def points(image):
                if any(image is x for x in unreadable):
                    return {"readable": False, "points": {}, "reason": "ランドマーク検出失敗"}
                if len(unreadable) < BAD_TIMES:
                    unreadable.append(image)
                    return {"readable": False, "points": {}, "reason": "ランドマーク検出失敗"}
                return _base.points(image)

        painter = Painter()
        said = []
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(painter, "1girl, red scarf", 5, (64, 96), Path(d) / "k", checks=NoLandmarks, say=said.append)
        self.assertEqual(len(unreadable), BAD_TIMES)
        unread = [m for r in got["history"] for m in r.get("mends", []) if "検品できませんでした" in m["found"]]
        self.assertTrue(unread)   # 読めなかった絵は崩れとして直す工程に回した
        self.assertTrue(any("直す所を囲めません" in m for m in said), said[-10:])
        self.assertFalse(any(x[0] == "redraw" for x in painter.log), painter.log)   # 人の外枠で描き直していない
        self.assertFalse(got["complete"])   # 読めないまま「出来た」にしない
        self.assertTrue(any("検品できませんでした" in f for f in got["left"]), got["left"])
        # 読めなかった確かめを、崩れなしで通していない
        for s in got["plan"]:
            if s["kind"] in ("check", "recheck") and s.get("status") == "done" and s.get("readable") is False and s.get("item") == "読めるか":
                self.assertTrue(s.get("found"), s)

    def test_without_line_or_fix_goes_on_with_flaws(self):
        painter = Painter()
        painter.abilities = (False, False)
        got, painter, _seen, said, _files = self.run_phases(always_bad=True, painter=painter)
        # 囲みの中だけを直せない模型では、全体を描き直して直したことにしない。模型を使わない直しだけを使い（理由を 1 度だけ添える）、
        # それでも直らない形の崩れは、止めて聞かずに残った崩れとして最後の工程まで進む（設計 T。前はアタリで止めて聞いた）
        self.assertFalse(got["complete"])
        self.assertIsNone(got["asked"])
        self.assertEqual(got["history"][-1]["phase"], "仕上げ")
        self.assertTrue(got["left"])
        self.assertFalse(any(x[0] == "redraw" for x in painter.log))
        self.assertEqual(len([m for m in said if "この模型では囲みの中だけを直せません" in m]), 1, said)
        # 利用者が「このまま進む」を選べば、最後の工程まで描き、残った崩れを返す
        painter = Painter()
        painter.abilities = (False, False)
        C, _ = checks(True)
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(painter, "1girl, red scarf", 5, (64, 96), Path(d) / "k", checks=C, ask=lambda *a: phases.GO_ON)
        self.assertEqual(got["history"][-1]["phase"], "仕上げ")
        self.assertFalse(got["complete"])
        self.assertFalse(any(x[0] == "redraw" for x in painter.log))

    def test_fix_masks_are_regions_only(self):
        """直しは囲みの中だけ（外は 1 画素も変えない）。消えない手の崩れは、アタリでは直さず止めず、線画・ディテール・仕上げの
        それぞれで、表の手（囲みを広げる手を含む）を試し、同じ囲みの手が同じ結果を 2 回返したら尽きたとみる。
        手が尽きたら残った崩れとして次の工程へ進む（種だけを替えて同じ手を繰り返さない）"""
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            painter = Painter()
            C = hand_only_checks(bad_times=10 ** 6)   # ずっと消えない手の崩れ
            said = []
            got = phases.draw(painter, "1girl, red scarf", 5, (64, 96), Path(d) / "k", say=said.append, checks=C)
        self.assertFalse(got["complete"])
        self.assertIsNone(got["asked"])
        self.assertEqual(len([s for s in got["plan"] if s["kind"] == "ask"]), 0)
        self.assertTrue(any("指が 6 本" in f for f in got["left"]))   # 残った崩れとして返る
        self.assertFalse(next(r for r in got["history"] if r["phase"] == "アタリ")["mends"])
        for name in ("線画", "ディテール", "仕上げ"):
            row = next(r for r in got["history"] if r["phase"] == name)
            reach = [m.get("grown") for m in row["mends"] if m["item"] == "手"]
            self.assertTrue(1 <= len(reach) <= phases.LATE_HANDS, (name, row["mends"]))
            self.assertTrue(all(reach.count(r) <= 2 for r in reach), (name, reach))   # 同じ囲みの手は 2 回まで
            self.assertGreater(len(set(reach)), 1, (name, reach))   # 囲みを広げる手も試す
        self.assertTrue(all(outside_kept(m) for r in got["history"] for m in r["mends"]))


    def test_confirm_redo_and_words(self):
        asked, answers = [], {2: ["redo", "go"], 8: [("words", "blue ribbon"), "go"]}

        def confirm(i, name, image, row):
            asked.append(i)
            todo = answers.get(i)
            return todo.pop(0) if todo else "go"
        got, painter, seen, said, files = self.run_phases(always_bad=False, confirm=confirm)
        self.assertEqual(asked.count(2), 3)   # 描き直した工程はもう一度確かめる。最後の工程で言葉を足してアタリへ戻った分も数える
        self.assertEqual(asked.count(8), 2)
        self.assertEqual(got["phases"][2]["visit"], 2)
        self.assertTrue(any("blue ribbon" in w for r in got["history"] for w in r["words"]))
        self.assertTrue(any("言葉を足しました" in s for s in said))

    def test_words_added_at_final_phase_return_to_drawing_stage(self):
        asked = {8: [("words", "blue ribbon"), "go"]}

        def confirm(i, name, image, row):
            queue = asked.get(i)
            return queue.pop(0) if queue else "go"

        got, painter, seen, said, files = self.run_phases(always_bad=False, confirm=confirm)
        self.assertTrue(got["complete"])
        atari = [r for r in got["history"] if r["phase"] == "アタリ"]
        self.assertTrue(any(any("blue ribbon" in word for word in r["words"]) for r in atari), atari)
        self.assertTrue(any("描き直しを頼まれたので「アタリ」から順に進めます" in msg for msg in said))

    def test_studio_way_phases(self):
        from atelier.ai import phase_tools as pt
        C, _ = checks(False)
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}), \
             mock.patch.object(phases.Checks, "request", staticmethod(C.request)), \
             mock.patch.object(phases.Checks, "body", staticmethod(C.body)), \
             mock.patch.object(phases.Checks, "points", staticmethod(C.points)), \
             mock.patch.object(phases.Checks, "pose", staticmethod(C.pose)), \
             mock.patch.object(phases.Checks, "hands", staticmethod(lambda image, prompt: dict(CLEAN_HAND))):
            # 手は崩れていない検品にする。呼んだ回数で崩れを返す偽の手の検品は、同じ土台に同じ答えを返す本物と違い、
            # 大きな絵の背景に手の枠を出し続けて、アタリで止まる（この試験が見たいのは、工程が全部描かれること）
            painter = Painter()
            s = Studio(FakeWords(), painter, Path(d))
            s.way = "phases"
            prompt, path = s.draw("赤いマフラーの子", 7, lambda m: None)
            self.assertEqual(prompt, "1girl, red scarf")   # 背景や構図の言葉を足さない
            self.assertTrue(path.exists())
            self.assertEqual([r["phase"] for r in s.last_phases], phases.NAMES)
            s.way = "one"
            s.draw("赤いマフラーの子", 7, lambda m: None)
            self.assertIsNone(s.last_phases)

    def test_studio_confirm_translates_words(self):
        from atelier.ai import phase_tools as pt
        C, _ = checks(False)
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}), \
             mock.patch.object(phases.Checks, "request", staticmethod(C.request)), \
             mock.patch.object(phases.Checks, "body", staticmethod(C.body)), \
             mock.patch.object(phases.Checks, "points", staticmethod(C.points)), \
             mock.patch.object(phases.Checks, "pose", staticmethod(C.pose)), \
             mock.patch.object(phases.Checks, "hands", staticmethod(C.hands)):
            s = Studio(FakeWords(), Painter(), Path(d))
            s.way = "phases"
            calls = []

            def ask(i, name, image, row):
                calls.append(i)
                return ("words", "赤いマフラー") if len(calls) == 1 else "go"
            s.phase_confirm = ask
            s.draw("赤いマフラーの子", 7, lambda m: None)
            words = [w for r in s.last_phases for w in r["words"]]
            self.assertFalse(any("マフラー" in w for w in words), words)   # 日本語のまま模型に渡さない


class AskedOrderKeptTest(unittest.TestCase):
    """Pro モード（工程に分けて描く）は、頼みの訳を書かれた順のまま模型へ渡す。学んだ記録
    （atelier/words/learning.py の描かれにくいタグ）で頼みの並びを変えない。並べ替えると、土台の一発の絵から
    利用者の書いた順と違う言葉で描き、乱数で並べ替えを飛ばす回も混ざるので、同じ頼みと同じ種でも回ごとに
    模型へ渡る言葉が変わり、描き直しが再現できない"""

    ASKED = "1girl, red dress, smiling, holding umbrella, park"

    def test_learning_does_not_reorder_request(self):
        from atelier.words import learning as wordlearn
        seen = []

        class Captured(Exception):
            pass

        def draw(_painter, prompt, *_a, **_k):
            seen.append(prompt)   # 工程に渡る言葉だけを見る（工程そのものは PhasesTest が見る）
            raise Captured

        with TemporaryDirectory() as d, \
                mock.patch("atelier.words.learning.log_file", lambda: Path(d) / "draw_log.jsonl"), \
                mock.patch("atelier.words.learning.random", mock.Mock(random=lambda: 0.99)), \
                mock.patch.object(phases, "draw", side_effect=draw):
            for i in range(12):   # 傘を持つ所が描かれなかった記録を溜め、学びが並べ替える側に入る状態にする
                wordlearn.record(f"/x/{i}.png", self.ASKED, "fake", 1, ["holding umbrella"], False)
            self.assertGreaterEqual(wordlearn.weight("holding umbrella"), wordlearn.MIN_WEIGHT)
            s = Studio(FakeWords(), Painter(), Path(d))
            s.way = "phases"
            for _ in range(3):
                with self.assertRaises(Captured):
                    s.draw(self.ASKED, 7, lambda m: None)
        self.assertEqual(seen, [self.ASKED] * 3)   # 3 回とも、頼みの訳を書かれた順のまま渡す


class NonPersonTest(unittest.TestCase):
    """人物以外（風景・物）の頼みでは、手・顔・体を見る模型を使わず、構図・色・光・背景だけを見る"""

    def test_landscape_skips_character_checks(self):
        seen = {"hands": 0, "body": 0, "pose": 0, "points": 0, "request": 0}

        class C:
            @staticmethod
            def request(image, prompt):
                seen["request"] += 1
                return {"readable": True, "missing": [], "extra": [], "people": [], "body": []}

            @staticmethod
            def body(image, prompt, tags=None):
                seen["body"] += 1
                return {"readable": True, "bad": [], "avoid": []}

            @staticmethod
            def points(image):
                seen["points"] += 1
                w, h = image.size
                return {"readable": True, "points": {}}

            @staticmethod
            def pose(image):
                seen["pose"] += 1
                return {"readable": True, "bad": [], "map": image}

            @staticmethod
            def hands(image, prompt):
                seen["hands"] += 1
                return dict(CLEAN_HAND)
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            # 頼みは「山と野原」。前は「mountain, lake」だったが、この偽の絵には水が無く、水の光の検品が読めない。
            # 読めない検品は崩れとして扱い完成にしない（F66）ので、この試験が見る「人物の検品を呼ばない」と関係の無い所で落ちる
            got = phases.draw(Painter(), "mountain, field", 1, (64, 64), Path(d), checks=C)
        self.assertTrue(got["complete"], got.get("left"))
        self.assertEqual(seen["hands"], 0, seen)   # 手・顔・体を見る模型は呼ばない
        self.assertEqual(seen["body"], 0, seen)
        self.assertEqual(seen["pose"], 0, seen)
        self.assertEqual(seen["points"], 0, seen)
        self.assertGreater(seen["request"], 0, seen)   # 頼んだ物があるかの確かめは使う


class SubjectKindTest(unittest.TestCase):
    """顔・目・足があるかどうかで分ける（人／顔のある物／物・風景）。動物・人型ロボット・架空の生き物は顔・目・足の検品を回す"""

    def test_word_only(self):
        self.assertEqual(phases.subject_kind("1girl, red scarf"), "person")
        self.assertEqual(phases.subject_kind("dog"), "face")
        self.assertEqual(phases.subject_kind("cat sitting"), "face")
        self.assertEqual(phases.subject_kind("dragon"), "face")
        self.assertEqual(phases.subject_kind("robot"), "face")   # 人型か箱型か分からなければ人型
        self.assertEqual(phases.subject_kind("humanoid robot"), "face")
        self.assertEqual(phases.subject_kind("box robot"), "object")   # 箱型は物
        self.assertEqual(phases.subject_kind("car"), "object")

    def test_tagger_read(self):
        empty = {"readable": True, "people": [], "read": {}}
        self.assertEqual(phases.subject_kind("mountain, lake", empty), "object")
        self.assertEqual(phases.subject_kind("a landscape", empty), "object")
        self.assertEqual(phases.subject_kind("a landscape", {"readable": True, "people": [1], "read": {}}), "person")
        self.assertEqual(phases.subject_kind("a landscape", {"readable": True, "people": [], "read": {"dog": 0.8}}), "face")


def _clean_checks():
    """体・構図・依頼物は合格させ、手の検品だけを 1 回目に崩れ（足）で返す。動物・人型ロボット用"""
    seen = {"hands": 0, "body": 0, "pose": 0, "points": 0, "request": 0}

    class C:
        @staticmethod
        def request(image, prompt):
            seen["request"] += 1
            return {"readable": True, "missing": [], "extra": [], "people": [], "body": []}

        @staticmethod
        def body(image, prompt, tags=None):
            seen["body"] += 1
            return {"readable": True, "bad": [], "avoid": []}

        @staticmethod
        def points(image):
            seen["points"] += 1
            w, h = image.size
            return {"readable": True, "points": {"left_eye": (w * .45, h * .15), "right_eye": (w * .55, h * .15),
                    "nose": (w * .5, h * .18), "left_ear": (w * .4, h * .15), "right_ear": (w * .6, h * .15),
                    "left_shoulder": (w * .4, h * .27), "right_shoulder": (w * .6, h * .27)}}

        @staticmethod
        def pose(image):
            seen["pose"] += 1
            return {"readable": True, "bad": [], "map": image}

        @staticmethod
        def hands(image, prompt):
            seen["hands"] += 1
            if seen["hands"] <= 2:
                # 動物の顔・足はあるが、人の手は無い。足の崩れを返す（土台の計測が 1 回目を消費するので、工程の確かめでも見えるよう 2 回目まで）
                return {"readable": True, "bad": ["足 1: 指が 6 本"], "hands": [],
                        "feet": [{"box": [10, 10, 30, 30], "bad": ["指が 6 本"], "seen": True}],
                        "faces": [{"box": [20, 5, 40, 20]}], "face": {"readable": True}, "legs": []}
            return {"readable": True, "bad": [], "hands": [], "feet": [],
                    "faces": [{"box": [20, 5, 40, 20]}], "face": {"readable": True}, "legs": []}
    return C, seen


class DustyPainter(Painter):
    """描くたびに、主役から離れた所に小さなゴミを描く"""

    def paint(self, prompt, seed, on_step=None, **kw):
        im = super().paint(prompt, seed, on_step=on_step, **kw)
        from PIL import ImageDraw
        d = ImageDraw.Draw(im)
        d.rectangle([5, 5, 7, 7], fill=(30, 30, 30))
        return im


class DetachedPainter(Painter):
    """描くたびに、体の近くに離れた塊（位置ずれ）を描く"""

    def paint(self, prompt, seed, on_step=None, **kw):
        im = super().paint(prompt, seed, on_step=on_step, **kw)
        from PIL import ImageDraw
        d = ImageDraw.Draw(im)
        d.rectangle([45, 40, 55, 50], fill=(60, 60, 80))
        return im


class LandPainter(Painter):
    """白紙から描く絵（土台。ラフ画とアタリはこの絵から作る）は傾いた地平線の風景を描き、描き重ね（base あり）は人物の絵を描く。
    風景のままでは「縮めて見る」の検品（人物が紙に載っている前提）が通らないので、アタリの確かめだけを風景で試す。
    前は「最初の 2 回」で分けていた。白紙から描くのが土台の 1 回だけになった今の流れでは、2 回目はアタリの下描きの描き重ねで、
    アタリで回して直した構図を無視した傾いた風景を返し、線画に傾きを持ち込んでいた（本物の模型の描き重ねは入力の構図に沿う）"""

    def __init__(self):
        super().__init__()
        self.n = 0

    def paint(self, prompt, seed, on_step=None, **kw):
        self.n += 1
        if kw.get("base") is None:
            super().paint(prompt, seed, on_step=on_step, **kw)
            return tilted_land((128, 96))
        return super().paint(prompt, seed, on_step=on_step, **kw)


def _counting_lines(weights=None, max_gaps=None):
    """pt.lines の偽物。呼ぶたびに weight / max_gap を順に返す（無ければ最後の値）。gap は 0"""
    weights = weights or [0.6]
    max_gaps = max_gaps or [0.0]
    seen = {"n": 0}

    def fake(_im):
        i = seen["n"]
        seen["n"] += 1
        return {"readable": True, "gap": 0.0,
                "max_gap": max_gaps[min(i, len(max_gaps) - 1)],
                "weight": weights[min(i, len(weights) - 1)]}
    return fake


class NewChecksFlowTest(unittest.TestCase):
    """新しい検品が、崩れを見つけ、直し、直したあとに通ることを、流れで確かめる"""

    def run_draw(self, painter, prompt, checks, lines=None, **kw):
        lines = lines or (lambda _im: {"readable": True, "gap": 0.0})
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lines):
            got = phases.draw(painter, prompt, 5, (64, 96), Path(d) / "k", checks=checks, **kw)
        return got

    def mends_of(self, got, item):
        return [m for r in got["history"] for m in r.get("mends", []) if m.get("item") == item]

    def test_line_strength_not_checked_at_line_phase(self):
        """線の強弱は線画の確かめでは見ない（線画までは細い線で十分。強弱は清書の描く工程で
        付ける物で、線画で太らせる直しを繰り返すのは適所ではない）"""
        C, _seen = checks(always_bad=False)
        got = self.run_draw(Painter(), "1girl, red scarf", C, lines=_counting_lines(weights=[0.2, 0.6]))
        self.assertTrue(got["complete"], got.get("left"))
        self.assertEqual(self.mends_of(got, "線の強弱"), [])

    def test_line_strength_checked_at_line_finish(self):
        """線画モードの「線の仕上げ」では線の強弱を扱う: 細い線を崩れとし、太らせる直しで直し、確かめ直しで通る"""
        C, _seen = checks(always_bad=False)
        C.hands = staticmethod(lambda image, prompt: dict(CLEAN_HAND))   # 線だけを見る。手は線画で確かめる項目になり、手の直しの確かめ直しが偽の線の数字を先に使ってしまう
        got = self.run_draw(Painter(), "1girl, red scarf, 線画", C, lines=_counting_lines(weights=[0.2, 0.2, 0.6]))
        mends = self.mends_of(got, "線の強弱")
        self.assertTrue(mends, got["history"])
        self.assertEqual(mends[0]["mend"], "太らせる")
        rows = [r["phase"] for r in got["history"] for m in r.get("mends", []) if m.get("item") == "線の強弱"]
        self.assertEqual(set(rows), {"線の仕上げ"})

    def test_line_shift_without_place_is_left(self):
        """線のズレ: 線が途中でずれているのを崩れとして見つける。途切れた所を囲めない（line_gap_mask が場所を返さない）ときは、
        人の形全体を囲んで消して描き直さない（直しは崩れた所の囲みの中だけ）。絵を前のまま残し、残った崩れとして知らせる"""
        C, _seen = checks(always_bad=False)
        C.hands = staticmethod(lambda image, prompt: dict(CLEAN_HAND))   # 線だけを見る。手は線画で確かめる項目になり、手の直しの確かめ直しが偽の線の数字を先に使ってしまう
        with mock.patch.object(pt, "line_gap_mask", lambda image, grow=3: None):
            got = self.run_draw(Painter(), "1girl, red scarf", C, lines=_counting_lines(max_gaps=[0.8, 0.0]))
        self.assertEqual(self.mends_of(got, "線の途切れ"), [], got["history"])
        self.assertTrue(any("線が途中でずれている" in f for f in got["left"]), got["left"])
        self.assertFalse(got["complete"])

    def test_line_shift_flagged_then_fixed(self):
        """線のズレ: 線が途中でずれているのを崩れとし、途切れた所だけを囲んで直し、確かめ直しで通る。
        前は人の形全体を囲んで描き直していた（描けている線まで描き替えた）"""
        from PIL import Image, ImageDraw
        C, _seen = checks(always_bad=False)
        C.hands = staticmethod(lambda image, prompt: dict(CLEAN_HAND))   # 線だけを見る。手は線画で確かめる項目になり、手の直しの確かめ直しが偽の線の数字を先に使ってしまう

        def gap_at(image, grow=3):
            # 途切れた所（偽の線の検品の数字に合わせた場所）。本物は外の輪郭のうち線の無い所を囲む
            m = Image.new("L", image.size, 0)
            ImageDraw.Draw(m).rectangle([20, 30, 29, 39], fill=255)
            return m
        painter = Painter()
        with mock.patch.object(pt, "line_gap_mask", gap_at):
            got = self.run_draw(painter, "1girl, red scarf", C, lines=_counting_lines(max_gaps=[0.8, 0.0]))
        self.assertTrue(got["complete"], got.get("left"))
        mends = self.mends_of(got, "線の途切れ")
        self.assertTrue(mends, got["history"])
        self.assertTrue(all(m["outside"] == 0 for m in mends), mends)
        import numpy as np
        # 途切れた所を囲んだ最初の描き直しが線の直し（後のディテールは部位ごとに描き込むので、最後の囲みは線の直しではない）
        gap_masks = [m for m in painter.masks if m.convert("L").getpixel((25, 35)) > 0]
        self.assertTrue(gap_masks)
        self.assertLessEqual(float((np.asarray(gap_masks[0].convert("L")) > 0).mean()), 0.1)   # 途切れた所だけを囲んだ

    def test_dust_erased_and_recheck_passes(self):
        """ゴミ: 清書（線画の仕上げ）で小さなゴミを塊そのものだけ消す。線画の時点でゴミは無い。
        色の工程に入ってから出たゴミは仕上げで消さない（ゴミ取りは清書だけ、という利用者の規則）"""
        C, _seen = checks(always_bad=False)
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(DustyPainter(), "1girl, red scarf", 5, (64, 96), Path(d) / "k", checks=C)
            self.assertTrue(got["complete"], got.get("left"))
            row = [r for r in got["history"] if r["phase"] == "線画"][0]
            # 清書で消えたので、線画の絵そのものにゴミは無い（以前は、太らせる加工が
            # ゴミを膨らませて「ゴミの大きさ」を超えさせ、消えずに残ったまま数だけ 0 に
            # なっていた。太らせる上限を入れたら、その誤魔化しが剥がれた）
            from PIL import Image
            self.assertEqual(pt.dust(Image.open(row["image"]))["count"], 0)

    def test_detached_part_pulled_in_not_redrawn(self):
        """位置ずれ: 体から離れた物を崩れとし、アタリで直す工程が回る。アタリのずれは絵そのものを動かして直す決まりどおり、
        離れた物を切り取って体のそばへ貼り直して直す（部位分けの模型が無いこの試験では、位置ずれの検品が数えた塊そのものを寄せる）。
        ラフ画と土台を種を替えて描き直すくじの引き直しも、全体の描き直しも、残った崩れとしての持ち越しもしない。
        直しきれたので、最後の工程まで進んで complete になる"""
        C, _seen = checks(always_bad=False)
        painter = DetachedPainter()
        got = self.run_draw(painter, "1girl, red scarf", C, ask=lambda *a: phases.GO_ON)
        self.assertEqual(got["history"][-1]["phase"], "仕上げ")
        mends = self.mends_of(got, "位置ずれ")
        self.assertTrue(mends, got["history"])
        self.assertTrue(all(outside_kept(m) for m in mends))   # 切り取った所と貼った所の外は 1 画素も変えない（空振りの手は外の差を持たない）
        self.assertTrue(any(m.get("tool") == "pull_in" and m["changed"] for m in mends), mends)
        self.assertEqual(len([x for x in painter.log if x[0] == "paint" and not x[3]]), 1, painter.log)   # 白紙から描くのは 1 回だけ
        self.assertFalse(any("離れている" in f for f in got["left"]), got["left"])
        self.assertTrue(got["complete"], got["left"])

    def test_horizon_tilt_rotated_and_recheck_passes(self):
        """画角: 傾いた地平線を回して直し、確かめ直しで通る"""
        C, _seen = _clean_checks()
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            # 「lake」を外した理由は test_landscape_skips_character_checks と同じ（水の無い偽の絵では水の光が読めない）
            got = phases.draw(LandPainter(), "mountain, field", 5, (128, 96), Path(d) / "k", checks=C)
        self.assertTrue(got["complete"], got.get("left"))
        mends = self.mends_of(got, "画角")
        self.assertTrue(mends, got["history"])
        self.assertEqual(mends[0]["tool"], "rotate_canvas")   # アタリの手の表の 1 つ目: 土台とラフを同じ角度だけ回す
        self.assertEqual(mends[0]["phase"], "アタリ")

    def test_background_mismatch_carried(self):
        """背景: 頼んだ場所と違う背景を崩れとする。背景の囲みは絵の半分を超えるので、直さずに残った崩れとして次へ進む（全体の描き直しはしない）。残った崩れがあるので complete は偽だが、最後の工程まで進む"""
        seen = {"request": 0}

        class C:
            @staticmethod
            def request(image, prompt):
                seen["request"] += 1
                return {"readable": True, "missing": [], "extra": [], "people": [], "body": [],
                        "read": {"beach": 0.1, "mountain": 0.9}}   # beach を頼んだのに mountain が読めている

            @staticmethod
            def body(image, prompt, tags=None):
                return {"readable": True, "bad": [], "avoid": []}

            @staticmethod
            def points(image):
                w, h = image.size
                return {"readable": True, "points": {}}

            @staticmethod
            def pose(image):
                return {"readable": True, "bad": [], "map": image}

            @staticmethod
            def hands(image, prompt):
                return dict(CLEAN_HAND)
        got = self.run_draw(Painter(), "beach", C)
        self.assertFalse(got["complete"])
        self.assertEqual(got["history"][-1]["phase"], "仕上げ")
        self.assertTrue(any("背景が違う" in f for f in got["left"]), got["left"])
        self.assertFalse(any(m["item"] == "背景" and m.get("changed") for r in got["history"] for m in r.get("mends", [])))

    def test_animal_runs_face_feet_checks(self):
        """動物: 顔・目・足の検品を回す。人の手の指・服・等身・骨組みの検品は回さない"""
        C, seen = _clean_checks()
        got = self.run_draw(Painter(), "dog", C)
        self.assertTrue(got["complete"], got.get("left"))
        self.assertGreater(seen["hands"], 0, seen)   # 顔・足を見る模型は使う
        self.assertEqual(seen["body"], 0, seen)   # 人の体の検品は使わない
        self.assertEqual(seen["pose"], 0, seen)   # 人の骨組みの検品は使わない
        self.assertTrue(self.mends_of(got, "足"), got["history"])   # 足の崩れを直す工程が回った

    def test_robot_humanoid_runs_face_checks(self):
        """人型ロボット: 顔・目・足の検品を回す（動物と同じ）"""
        C, seen = _clean_checks()
        got = self.run_draw(Painter(), "robot", C)
        self.assertTrue(got["complete"], got.get("left"))
        self.assertGreater(seen["hands"], 0, seen)
        self.assertEqual(seen["body"], 0, seen)
        self.assertEqual(seen["pose"], 0, seen)

    def test_robot_box_is_object(self):
        """箱型ロボット: 物と同じ扱いで、顔・目・足の検品は回さない"""
        C, seen = _clean_checks()
        got = self.run_draw(Painter(), "box robot", C)
        self.assertTrue(got["complete"], got.get("left"))
        self.assertEqual(seen["hands"], 0, seen)
        self.assertEqual(seen["body"], 0, seen)
        self.assertEqual(seen["pose"], 0, seen)


class LandscapeObjectFlowTest(unittest.TestCase):
    """風景と車・物の新しい検品が、崩れを見つけ、直し、直したあとに通ることを、流れで確かめる"""

    def run_scene(self, painter, prompt, size=(64, 96)):
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(painter, prompt, 5, size, Path(d) / "k", checks=_scene_checks())
        return got

    def mends_of(self, got, item):
        return [m for r in got["history"] for m in r.get("mends", []) if m.get("item") == item]

    def test_water_light_flagged_then_shined(self):
        """水の光: 光の無い水を崩れとし、光の筋を付ける直しで直し、確かめ直しで通る。光の筋は模型で描き直さない"""
        class WP(ScenePainter):
            scene = staticmethod(lambda size: water_scene(size, with_light=False))
        got = self.run_scene(WP(), "mountain, lake")
        self.assertTrue(got["complete"], got.get("left"))
        mends = self.mends_of(got, "水の光")
        self.assertTrue(mends, got["history"])
        self.assertEqual(mends[0]["mend"], "光を付ける")
        self.assertGreaterEqual(mends[0]["diff"], phases.DIFF_MIN)

    def test_leaf_gloss_flagged_then_shined(self):
        """葉のつや: つやの無い葉を崩れとし、つやの点を付ける直しで直し、確かめ直しで通る"""
        class LP(ScenePainter):
            scene = staticmethod(lambda size: leaf_scene(size, with_gloss=False))
        got = self.run_scene(LP(), "forest")
        self.assertTrue(got["complete"], got.get("left"))
        mends = self.mends_of(got, "葉のつや")
        self.assertTrue(mends, got["history"])
        self.assertEqual(mends[0]["mend"], "光を付ける")
        self.assertGreaterEqual(mends[0]["diff"], phases.DIFF_MIN)

    def test_tire_roundness_flagged_then_redrawn(self):
        """タイヤの丸み: 丸くないタイヤを崩れとし、タイヤの枠を描き直す。囲みに渡す言葉は頼みの言葉そのまま
        （直す内容の言葉だけを渡して頼みを外さない。補完は思考の模型が答えたときだけ後ろに足す。思考の模型の無いこの試験では足さない）"""
        def counting_tire(_im):
            counting_tire.n = getattr(counting_tire, "n", 0) + 1
            if counting_tire.n == 1:
                return {"readable": True,
                        "tires": [{"area": 300, "cv": 0.2, "box": (10, 40, 30, 60)},
                                  {"area": 300, "cv": 0.02, "box": (40, 40, 60, 60)}],
                        "worst": 0.2, "boxes": [(10, 40, 30, 60), (40, 40, 60, 60)]}
            return {"readable": True,
                    "tires": [{"area": 300, "cv": 0.02, "box": (10, 40, 30, 60)},
                              {"area": 300, "cv": 0.02, "box": (40, 40, 60, 60)}],
                    "worst": 0.02, "boxes": [(10, 40, 30, 60), (40, 40, 60, 60)]}
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}), \
             mock.patch.object(pt, "tire_roundness", counting_tire):
            got = phases.draw(Painter(), "car", 5, (64, 96), Path(d) / "k", checks=_scene_checks())
        self.assertTrue(got["complete"], got.get("left"))
        mends = self.mends_of(got, "タイヤの丸み")
        self.assertTrue(mends, got["history"])
        words = [w for m in mends for w in m.get("words", [])]
        self.assertTrue(words and all(w == "car" for w in words), words)   # 頼みの言葉を書き換えず、外さない
        self.assertFalse([w for w in words if "round tire" in w and not w.startswith("car")], words)

    def test_symmetry_flagged_and_left_not_mirrored(self):
        """左右対称: 片側が潰れた車を崩れとして見つける。崩れた所の枠（タイヤの枠）が無いので囲めない崩れで、
        多い側の鏡写しで反対側の主役を丸ごと置き換えない（直しは囲みの中だけ。囲みの外は 1 画素も変えない）。
        絵を前のまま残し、残った崩れとして知らせる"""
        class FP(ScenePainter):
            scene = staticmethod(lambda size: car_front_scene(size, asym=True))
        with mock.patch.object(pt, "mirror_fix", wraps=pt.mirror_fix) as mirror:
            got = self.run_scene(FP(), "car, front view")
        self.assertTrue(any("左右対称でない" in f for f in got["left"]), got["left"])   # 見つけて、残った崩れとして知らせる
        self.assertFalse(got["complete"])
        mirror.assert_not_called()
        self.assertFalse(any(m.get("mend") == "鏡写し" for m in self.mends_of(got, "左右対称")), got["history"])
        self.assertTrue(all(m["outside"] == 0 for r in got["history"] for m in r.get("mends", [])), got["history"])

    def test_tire_pair_flagged_then_redrawn(self):
        """左右のタイヤの大きさ: そろっていないタイヤを崩れとし、小さいタイヤの枠を描き直す"""
        def counting_sym(_im):
            counting_sym.n = getattr(counting_sym, "n", 0) + 1
            if counting_sym.n == 1:
                return {"readable": True, "iou": 0.9, "tire_ratio": 1.8, "tire_dy": 2.0, "small_box": (40, 40, 60, 60)}
            return {"readable": True, "iou": 0.9, "tire_ratio": 1.0, "tire_dy": 1.0, "small_box": (40, 40, 60, 60)}
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}), \
             mock.patch.object(pt, "symmetry", counting_sym):
            got = phases.draw(Painter(), "car", 5, (64, 96), Path(d) / "k", checks=_scene_checks())
        self.assertTrue(got["complete"], got.get("left"))
        mends = self.mends_of(got, "左右対称")
        self.assertTrue(mends, got["history"])

    def test_vanishing_flagged_then_redrawn(self):
        """遠近の収束: 収束しない線を崩れとし、線の所の枠を描き直す。囲みに渡す言葉は頼みの言葉そのまま
        （直す内容の言葉だけを渡して頼みを外さない。補完は思考の模型が答えたときだけ後ろに足す）"""
        def counting_vanish(_im):
            counting_vanish.n = getattr(counting_vanish, "n", 0) + 1
            if counting_vanish.n == 1:
                return {"readable": True, "angle": 5.0, "point": (60, 40), "box": (30, 40, 90, 90)}
            return {"readable": True, "angle": 45.0, "point": (60, 40), "box": (30, 40, 90, 90)}
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}), \
             mock.patch.object(pt, "vanishing", counting_vanish):
            got = phases.draw(Painter(), "car", 5, (64, 96), Path(d) / "k", checks=_scene_checks())
        self.assertTrue(got["complete"], got.get("left"))
        mends = self.mends_of(got, "遠近の収束")
        self.assertTrue(mends, got["history"])
        words = [w for m in mends for w in m.get("words", [])]
        self.assertTrue(words and all(w == "car" for w in words), words)   # 頼みの言葉を書き換えず、外さない


class ToolsTest(unittest.TestCase):
    """模型を使わない処理（atelier/ai/phase_tools.py）が、人物の外を変えず、数字を返す"""

    def test_lines_and_shade_only_inside_figure(self):
        import numpy as np
        from atelier.ai import phase_tools as pt
        im = figure((128, 192))
        out, hit = pt.weight_lines(im)
        a, b = np.asarray(im), np.asarray(out)
        m = pt._dilate(pt.silhouette(im), 1)
        self.assertTrue((a[~m] == b[~m]).all())
        lit = pt.light(im)
        self.assertEqual(lit["side"], "右")
        out2, hit2 = pt.shade_second(im, lit)
        self.assertGreater(hit2, 0)
        c = np.asarray(out2)
        self.assertTrue((a[~pt.silhouette(im)] == c[~pt.silhouette(im)]).all())
        cols = np.nonzero((a != c).any(axis=2))[1]
        self.assertTrue((cols < 64).all())   # 影の 2 段目は光と反対（左）の側だけ

    def test_numbers(self):
        from atelier.ai import phase_tools as pt
        im = figure((128, 192))
        self.assertTrue(pt.balance(im)["readable"])
        self.assertLess(pt.balance(im)["balance"], pt.BALANCE_MOST)
        self.assertEqual(pt.eye_tilt({"left_eye": (0, 10), "right_eye": (20, 10)}), 0.0)
        self.assertGreater(pt.eye_tilt({"left_eye": (0, 0), "right_eye": (20, 10)}), pt.EYE_TILT)
        self.assertTrue(pt.shrink_view(im)["readable"])
        self.assertTrue(pt.flip_view(im, (40, 0, 90, 50))["readable"])
        self.assertIn("weight_x", pt.thumb_weight(im))

    def test_weight_lines_thickens_sketch_frame(self):
        """線の強弱: 細い線のラフ画を太らせると、線画だけの独立したコマになる（差が DIFF_MIN を超える）。内側の細い線はそのまま"""
        import numpy as np
        from atelier.ai import phase_tools as pt
        sk = sketch((64, 96))
        before = pt.lines(sk)
        self.assertTrue(before["readable"])
        self.assertIn("weight", before)
        out, hit = pt.weight_lines(sk)
        self.assertGreater(hit, 0)
        self.assertGreater(mean_diff(sk, out), phases.DIFF_MIN)   # 線画のコマが DIFF_MIN を超える
        after = pt.lines(out)
        self.assertGreater(after["weight"], before["weight"])   # 外の輪郭が太くなった
        # 内側の目の線（細い線）は太らせない。目の線の辺りの画素は変わらない
        a, b = np.asarray(sk), np.asarray(out)
        eye = a[14:16, 28:36]
        self.assertTrue((eye == b[14:16, 28:36]).all())

    def test_lines_max_gap_finds_broken_line(self):
        """線のズレ: 輪郭の線が途中で薄くなっていると、途切れの長さ（max_gap）が大きくなる。切れていない線は小さい"""
        from atelier.ai import phase_tools as pt
        from PIL import Image, ImageDraw
        sk = sketch((64, 96))
        self.assertLess(pt.lines(sk)["max_gap"], 0.3)
        broken = sketch((64, 96))
        d = ImageDraw.Draw(broken)
        # 体の輪郭の左辺全体を薄い色で描き直す（線が薄く、輪郭に線が無い所が長く続く）
        d.line([int(64 * 0.35), int(96 * 0.25), int(64 * 0.35), int(96 * 0.95)], fill=(200, 200, 200), width=1)
        self.assertGreater(pt.lines(broken)["max_gap"], pt.LINE_MAX_GAP_MOST)
        self.assertGreater(pt.lines(broken)["max_gap"], pt.lines(sk)["max_gap"])

    def test_lines_gap_finds_missing_segment(self):
        """線の途切れ: 輪郭の線が完全に無い区間（紙に戻った所）があると、途切れとして数えられる。
        形の穴埋めが切れ目から漏れて形が残った線だけに崩れると、崩れた形が基準になり、
        途切れた所ほど基準から消えて永遠に測れない（薄い線の試験だけでは漏れる）"""
        from atelier.ai import phase_tools as pt
        from PIL import ImageDraw
        sk = sketch((64, 96))
        closed = pt.lines(sk)
        self.assertEqual(closed["max_gap"], 0.0)
        broken = sketch((64, 96))
        d = ImageDraw.Draw(broken)
        x = int(64 * 0.65)
        d.line([x, 54, x, 59], fill=(255, 255, 255), width=1)   # 体の輪郭の右辺の 6 画素を消す（線が完全に無い）
        opened = pt.lines(broken)
        self.assertGreater(opened["max_gap"], closed["max_gap"])
        self.assertGreater(opened["gap"], closed["gap"])

    def test_lines_gap_finds_long_missing_side(self):
        """線の途切れ: 輪郭の辺が丸ごと無い（長い途切れ）と、途切れとして数えられる。
        形を太らせてつないでから埋める物差しでは、太らせた幅の 2 倍より長い区間は
        穴埋めが漏れて基準が残った線だけに崩れ、辺が丸ごと無い絵が閉じた絵と
        同じ数字（途切れ 0）になっていた。短い途切れの試験だけでは漏れる"""
        from atelier.ai import phase_tools as pt
        from PIL import ImageDraw
        sk = sketch((64, 96))
        closed = pt.lines(sk)
        self.assertEqual(closed["max_gap"], 0.0)
        broken = sketch((64, 96))
        d = ImageDraw.Draw(broken)
        x = int(64 * 0.65)
        d.line([x, 25, x, 90], fill=(255, 255, 255), width=3)   # 体の輪郭の右辺を丸ごと消す（線が完全に無い長い区間）
        opened = pt.lines(broken)
        self.assertGreater(opened["max_gap"], pt.LINE_MAX_GAP_MOST)
        self.assertGreater(opened["max_gap"], closed["max_gap"])
        self.assertGreater(opened["gap"], closed["gap"])

    def test_dust_finds_specks(self):
        """ゴミ: 主役から離れた小さな点をゴミと見る。きれいな絵は 0 個"""
        from PIL import ImageDraw
        from atelier.ai import phase_tools as pt
        im = figure((64, 96))
        self.assertEqual(pt.dust(im)["count"], 0)
        dusty = figure((64, 96))
        d = ImageDraw.Draw(dusty)
        d.rectangle([5, 5, 7, 7], fill=(30, 30, 30))
        d.rectangle([55, 80, 57, 82], fill=(30, 30, 30))
        got = pt.dust(dusty)
        self.assertEqual(got["count"], 2)
        self.assertEqual(len(got["boxes"]), 2)

    def test_detached_finds_near_blob_not_far_blob(self):
        """位置ずれ: 体の近くに離れた塊があれば位置ずれ。遠くの塊（鳥など）は位置ずれにしない"""
        from PIL import ImageDraw
        from atelier.ai import phase_tools as pt
        im = figure((64, 96))
        self.assertEqual(pt.detached(im)["count"], 0)
        det = figure((64, 96))
        d = ImageDraw.Draw(det)
        d.rectangle([45, 40, 55, 50], fill=(60, 60, 80))  # 体の近くに離れた塊
        self.assertEqual(pt.detached(det)["count"], 1)
        far = figure((64, 96))
        d = ImageDraw.Draw(far)
        d.rectangle([5, 5, 12, 12], fill=(60, 60, 80))  # 遠くの塊
        self.assertEqual(pt.detached(far)["count"], 0)

    def test_detached_ignores_background_lines_and_touching_parts(self):
        """位置ずれ: 絵の端から端まで渡る背景の線と、主役の線のすぐ隣の物（袖口から出た手）は、体から離れた物にしない。
        本物の線画で、扉の線と手を離れた物と数え、アタリを何度描き直しても直らなかった"""
        from PIL import Image, ImageDraw
        from atelier.ai import phase_tools as pt
        im = Image.new("RGB", (256, 384), "white")
        d = ImageDraw.Draw(im)
        d.rectangle([90, 60, 170, 330], outline=(20, 20, 20), width=4)      # 主役
        d.line([0, 350, 255, 350], fill=(20, 20, 20), width=3)              # 床の線（端から端）
        d.rectangle([172, 100, 192, 124], outline=(20, 20, 20), width=3)    # 主役の線との隙間が 1 画素の手
        self.assertEqual(pt.detached(im)["count"], 0, pt.detached(im))
        d.rectangle([186, 200, 206, 224], outline=(20, 20, 20), width=3)    # 主役から 15 画素離れた塊は、今まで通り数える
        self.assertEqual(pt.detached(im)["count"], 1, pt.detached(im))

    def test_detached_ignores_separate_finger_strokes_and_edge_blobs(self):
        """位置ずれ: 1 本ずつ別の線で描かれた指（主役の線からは遠いが、隣の指のすぐ隣）と、絵の端に触れる背景の塊
        （手すり）は、体から離れた物にしない。本物のアタリで指 3 本と手すりを数え、直しても直らなかった"""
        from PIL import Image, ImageDraw
        from atelier.ai import phase_tools as pt
        im = Image.new("RGB", (768, 1152), "white")
        d = ImageDraw.Draw(im)
        d.rectangle([300, 200, 460, 1000], outline=(20, 20, 20), width=5)                 # 主役
        for i in range(3):
            d.line([470 + i * 13, 200, 470 + i * 13, 245], fill=(20, 20, 20), width=4)    # 指。隣との隙間は 9 画素
        d.rectangle([0, 640, 200, 1100], outline=(20, 20, 20), width=5)                   # 絵の端に触れる手すり
        self.assertEqual(pt.detached(im)["count"], 0, pt.detached(im))
        d.rectangle([225, 500, 265, 560], outline=(20, 20, 20), width=4)                  # 手すりの隣に浮いた塊は数える
        self.assertEqual(pt.detached(im)["count"], 1, pt.detached(im))

    def test_horizon_tilt_and_flat(self):
        """画角: 傾いた地平線の傾きを測る。水平な地平線は 0 度。地平線の無い絵は読めない"""
        from atelier.ai import phase_tools as pt
        land = tilted_land((128, 96))
        got = pt.horizon(land)
        self.assertTrue(got["readable"])
        self.assertGreater(got["tilt"], pt.HORIZON_TILT_MOST)
        flat = tilted_land((128, 96), slope=0.0)
        self.assertAlmostEqual(pt.horizon(flat)["tilt"], 0.0, places=1)
        self.assertFalse(pt.horizon(figure((64, 96)))["readable"])   # 人物だけの絵に地平線は無い

    def test_bleed_finds_patch(self):
        """色のにじみ: 紙の上に主役から離れた色があればにじみ。きれいな絵は 0 個"""
        from PIL import ImageDraw
        from atelier.ai import phase_tools as pt
        im = figure((64, 96))
        self.assertEqual(pt.bleed(im)["count"], 0)
        bl = figure((64, 96))
        d = ImageDraw.Draw(bl)
        d.rectangle([14, 60, 18, 70], fill=(200, 30, 30))  # 紙の上に赤い色
        got = pt.bleed(bl)
        self.assertEqual(got["count"], 1)
        self.assertGreater(got["share"], 0)

    def test_water_light_spread(self):
        """水の光: 光の筋がある水は明るさの広がりが大きく、光の無い水は広がりが 0 に近い"""
        from atelier.ai import phase_tools as pt
        self.assertGreater(pt.water_light(water_scene((128, 96), with_light=True))["spread"], pt.WATER_LIGHT_LEAST)
        self.assertLess(pt.water_light(water_scene((128, 96), with_light=False))["spread"], pt.WATER_LIGHT_LEAST)
        self.assertFalse(pt.water_light(figure((64, 96)))["readable"])   # 水が無ければ読めない

    def test_shine_water_adds_light(self):
        """水の光の直し: 光の無い水に光の筋を付けると、明るさの広がりがしきい値を超える。絵が変わる"""
        from atelier.ai import phase_tools as pt
        im = water_scene((128, 96), with_light=False)
        out, hit = pt.shine_water(im)
        self.assertGreater(hit, 0)
        self.assertGreater(mean_diff(im, out), phases.DIFF_MIN)
        self.assertGreater(pt.water_light(out)["spread"], pt.WATER_LIGHT_LEAST)

    def test_leaf_gloss_spread(self):
        """葉のつや: つやの点がある葉は明るさの広がりが大きく、つやの無い葉は広がりが 0 に近い"""
        from atelier.ai import phase_tools as pt
        self.assertGreater(pt.leaf_gloss(leaf_scene((128, 96), with_gloss=True))["spread"], pt.LEAF_GLOSS_LEAST)
        self.assertLess(pt.leaf_gloss(leaf_scene((128, 96), with_gloss=False))["spread"], pt.LEAF_GLOSS_LEAST)
        self.assertFalse(pt.leaf_gloss(figure((64, 96)))["readable"])   # 葉が無ければ読めない

    def test_shine_leaf_adds_gloss(self):
        """葉のつやの直し: つやの無い葉につやの点を付けると、明るさの広がりがしきい値を超える。絵が変わる"""
        from atelier.ai import phase_tools as pt
        im = leaf_scene((128, 96), with_gloss=False)
        out, hit = pt.shine_leaf(im)
        self.assertGreater(hit, 0)
        self.assertGreater(mean_diff(im, out), phases.DIFF_MIN)
        self.assertGreater(pt.leaf_gloss(out)["spread"], pt.LEAF_GLOSS_LEAST)

    def test_tire_roundness(self):
        """タイヤの丸み: 丸いタイヤは境界の半径の変動が小さく、平らなタイヤは大きい。楕円（遠近）は丸い方に入る"""
        from atelier.ai import phase_tools as pt
        from PIL import Image, ImageDraw
        good = pt.tire_roundness(car_side_scene((128, 96), flat_tire=False))
        self.assertTrue(good["readable"])
        self.assertLess(good["worst"], pt.TIRE_CV_MOST)
        bad = pt.tire_roundness(car_side_scene((128, 96), flat_tire=True))
        self.assertTrue(bad["readable"])
        self.assertGreater(bad["worst"], pt.TIRE_CV_MOST)
        self.assertEqual(len(bad["boxes"]), 2)   # 2 つのタイヤの枠が返る
        self.assertFalse(pt.tire_roundness(figure((64, 96)))["readable"])   # タイヤが無ければ読めない
        # 楕円のタイヤ（横に 1.4 倍の遠近）は、丸い方に入る
        im = Image.new("RGB", (128, 96), "white")
        d = ImageDraw.Draw(im)
        d.rectangle([20, 33, 108, 58], fill=(180, 40, 40))
        for cx in (38, 90):
            d.ellipse([cx - 15, 53 - 11, cx + 15, 53 + 11], fill=(20, 20, 20))
        self.assertLess(pt.tire_roundness(_light_gradient(im))["worst"], pt.TIRE_CV_MOST)

    def test_symmetry_mirror_iou(self):
        """左右対称: 対称な車は鏡像との重なりが高く、片側が潰れた車は低い"""
        from PIL import Image
        from atelier.ai import phase_tools as pt
        self.assertGreater(pt.symmetry(car_front_scene((128, 96), asym=False))["iou"], pt.SYMMETRY_IOU_LEAST)
        self.assertLess(pt.symmetry(car_front_scene((128, 96), asym=True))["iou"], pt.SYMMETRY_IOU_LEAST)
        self.assertFalse(pt.symmetry(Image.new("RGB", (64, 96), "white"))["readable"])   # 物が無ければ読めない

    def test_mirror_fix_restores_symmetry(self):
        """左右対称の直し: 片側が潰れた車を鏡写しで直すと、鏡像との重なりがしきい値を超える。絵が変わる"""
        from atelier.ai import phase_tools as pt
        im = car_front_scene((128, 96), asym=True)
        out, hit = pt.mirror_fix(im)
        self.assertGreater(hit, 0)
        self.assertGreater(mean_diff(im, out), phases.DIFF_MIN)
        self.assertGreater(pt.symmetry(out)["iou"], pt.SYMMETRY_IOU_LEAST)

    def test_vanishing_angle(self):
        """遠近の収束: 収束する道は斜めの線の角度の差が大きく、平行な道は角度の差が 0 で収束が無い崩れ、人物の絵は斜めの線が無くて読めない"""
        from atelier.ai import phase_tools as pt
        good = pt.vanishing(road_scene((128, 96), converge=True))
        self.assertTrue(good["readable"])
        self.assertGreater(good["angle"], pt.VANISH_ANGLE_LEAST)
        self.assertIsNotNone(good["point"])   # 消失点が返る
        self.assertIsNotNone(good["box"])   # 直しの囲みが返る
        par = pt.vanishing(road_scene((128, 96), converge=False))
        self.assertTrue(par["readable"])   # 平行な斜めの道は線が読め、角度の差が 0 で収束が無い
        self.assertLess(par["angle"], pt.VANISH_ANGLE_LEAST)
        self.assertFalse(pt.vanishing(figure((64, 96)))["readable"])   # 人物の絵に遠近の線は無い


class ToneGuardTest(unittest.TestCase):
    """描き重ねで出た霞み・枠・色褪せを、前の絵の色と明るさに合わせて消す（phase-bench の線画で出た崩れ）"""

    def test_haze_and_frame_removed(self):
        import numpy as np
        from PIL import Image, ImageDraw
        from atelier.ai import phase_tools as pt
        ref = figure((128, 192))
        a = np.asarray(ref, dtype=np.float32) * 0.5 + 110   # 黒が浮いて白く霞む・色が褪せる
        hazy = Image.fromarray(a.astype("uint8"))
        ImageDraw.Draw(hazy).rectangle([0, 0, 127, 191], outline=(40, 40, 40), width=4)   # 額縁のような枠
        self.assertTrue(pt.tone_flaws(pt.tone(hazy), pt.tone(ref)))
        out, rec = pt.guard(hazy, ref)
        self.assertTrue(rec["raw_flaws"])
        self.assertEqual(pt.tone_flaws(pt.tone(out), pt.tone(ref)), [])

    def test_clean_redraw_kept_as_is(self):
        """崩れの無い描き重ねには色合わせを掛けない（掛けると白い背景で色が灰色に寄った）"""
        import numpy as np
        from atelier.ai import phase_tools as pt
        ref = figure((128, 192))
        raw = ref.rotate(1, fillcolor="white")
        out, rec = pt.guard(raw, ref)
        self.assertFalse(rec["matched"])
        self.assertTrue((np.asarray(out) == np.asarray(raw)).all())

    def test_match_keeps_saturation(self):
        """色合わせで彩度を下げない（R・G・B を別々に合わせると、白い背景の絵で彩度 20.4 → 12.9 に落ちた）"""
        from PIL import Image, ImageDraw
        from atelier.ai import phase_tools as pt
        ref = Image.new("RGB", (128, 192), (250, 250, 250))
        ImageDraw.Draw(ref).rectangle([30, 40, 90, 180], fill=(200, 30, 40))
        ImageDraw.Draw(ref).rectangle([40, 60, 80, 100], fill=(20, 20, 60))
        hazy = Image.blend(ref, Image.new("RGB", ref.size, (200, 200, 200)), 0.3)
        self.assertGreaterEqual(pt.tone(pt.match_colors(hazy, ref))["sat"], pt.tone(hazy)["sat"])

    def test_mask_keeps_outside(self):
        import numpy as np
        from PIL import Image
        from atelier.ai import phase_tools as pt
        ref = figure((128, 192))
        other = Image.new("RGB", ref.size, (10, 200, 30))
        mask = Image.new("L", ref.size, 0)
        mask.paste(255, (40, 40, 80, 80))
        out, _ = pt.guard(other, ref, mask)
        a, b, m = np.asarray(out), np.asarray(ref), np.asarray(mask) == 0
        self.assertTrue((a[m] == b[m]).all())


class ConfirmBridgeTest(unittest.TestCase):
    """描く糸から呼んだ確かめが、画面の糸の窓の答えを待って返す"""

    def test_worker_waits_for_answer(self):
        import threading
        import time
        from atelier.app.main_window import PhaseAsk
        from tests.test_editing import app
        qapp = app()

        class W:
            studio = type("S", (), {"painter": Painter()})()

            def ask_phase(self, i, name, image, row):
                return "redo"
        ask = PhaseAsk(W())
        got = []
        t = threading.Thread(target=lambda: got.append(ask(1, "ラフ画", None, {})))
        t.start()
        end = time.time() + 10
        while t.is_alive() and time.time() < end:
            qapp.processEvents()
            time.sleep(0.01)
        self.assertEqual(got, ["redo"])


class PhaseLayersTest(unittest.TestCase):
    def test_phase_images_are_hidden_layers_below(self):
        from PIL import Image
        from atelier.app.main_window import Window
        from tests.test_editing import app
        qapp = app()
        with TemporaryDirectory() as d:
            d = Path(d)
            w = Window(Studio(FakeWords(), Painter(), d))
            try:
                rows = []
                for i, name in enumerate(["構図", "体型と姿勢", "線画", "塗り", "仕上げ"], 1):
                    p = d / f"{i}.png"
                    Image.new("RGB", (64, 64), (i * 40, 0, 0)).save(p)
                    rows.append({"phase": name, "image": str(p), "found": ["崩れ"], "fixed": True, "after": [], "seconds": 1.0})
                final = d / "final.png"
                Image.new("RGB", (64, 64), "white").save(final)
                w.mode.setCurrentIndex(0)
                w.job_kind = "draw"
                w.studio.last_phases = rows
                w.images.append("x")
                w.place(str(final))
                w._put_phases()
                qapp.processEvents()
                c = w.canvas
                names = [l.name for l in c.layers]
                self.assertEqual(names[:5], ["工程 1: 構図", "工程 2: 体型と姿勢", "工程 3: 線画", "工程 4: 塗り", "工程 5: 仕上げ"])
                self.assertFalse(any(l.visible for l in c.layers[:5]))
                self.assertEqual(c.current, len(c.layers) - 1)   # 描いた絵が一番上で選ばれたまま
            finally:
                w.dirty = False
                w.close()



class ManualRedoTest(unittest.TestCase):
    """確認画面の描き直しは、頼まれた回数だけ直しの工程を足し、頼まれなくなったら先へ進んで完了する。"""

    def test_atari_redo_keeps_the_current_atari_as_its_base(self):
        from PIL import ImageChops

        for answer in (phases.REDO, (phases.WORDS, "blue ribbon")):
            with self.subTest(answer=answer):
                confirmed, retry_inputs = [], []

                class RetryingPainter(Painter):
                    def refine(self, prompt, seed, image, strength=0.5, on_step=None, on_preview=None):
                        # アタリの描き重ねは、アタリの 2 回目の確かめ（GO）より前の REFINE の強さの描き重ね。そのあとの
                        # 同じ強さの描き重ねは線画のペンなぞり。模型に渡す言葉は工程によらず頼みの訳だけなので、言葉では見分けない
                        if strength == phases.REFINE and len(confirmed) < 2:
                            if confirmed:
                                retry_inputs.append(image.tobytes())
                                return image.copy()
                            return ImageChops.add(image, image.point(lambda _v: 20))
                        return image.copy()

                def confirm(i, _name, image, _row):
                    if i == 2:
                        confirmed.append(image.tobytes())
                        if len(confirmed) == 1:
                            return answer
                    return phases.GO

                painter = RetryingPainter()
                with TemporaryDirectory() as d, mock.patch.object(pt, "lines", return_value={"readable": True, "gap": 0.0}):
                    phases.draw(painter, "1girl, red scarf", 5, (64, 96), Path(d) / "k",
                                checks=hand_only_checks(bad_times=0), confirm=confirm)
                self.assertEqual(len(confirmed), 2)
                self.assertTrue(retry_inputs)
                self.assertEqual(retry_inputs[0], confirmed[0])
                self.assertEqual(len([call for call in painter.log if call[0] == "paint" and not call[3]]), 1)

    def test_manual_redo_adds_phases(self):
        asked = []

        def confirm(i, *_):
            asked.append(i)
            return phases.REDO if len(asked) <= 3 else "go"
        from atelier.ai import phase_tools as pt
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(Painter(), "1girl", 1, (64, 96), Path(d), checks=checks(False)[0], confirm=confirm)
        self.assertTrue(got["complete"])
        self.assertGreaterEqual(got["backs"], 3)
        self.assertEqual(got["total"], changed(got))   # 頼まれた描き直しも、絵が変わった回だけ数える


class StopFlagTest(unittest.TestCase):
    """止める旗が立ったら「止めました」で返り、完了にしない。止めた所までを残す"""

    def test_stop_returns_stopped(self):
        painter = Painter()
        C = hand_only_checks(bad_times=10 ** 6)   # 止めなければ通らない検品でも、旗で止まる

        def confirm(i, *_):
            if i >= 1:   # 確かめ（confirm）は工程の最後に来る。ラフ画で旗を立てる（直らない手は、線画の前のアタリで止めて聞くので）
                painter.stop = True
            return "go"
        with TemporaryDirectory() as d:
            with self.assertRaises(Stopped) as e:
                phases.draw(painter, "1girl", 1, (64, 96), Path(d), checks=C, confirm=confirm)
            self.assertEqual(str(e.exception), "止めました")
            import json
            kept = json.loads((Path(d) / "phases.json").read_text(encoding="utf-8"))
            self.assertTrue(kept["stopped"])
            self.assertNotIn("complete", kept)


if __name__ == "__main__":
    unittest.main()


class BrokenChecksTest(unittest.TestCase):
    """検品の部品が例外を出しても、描く流れは落ちずに最後の工程まで描き、検品できなかったと残す（0.5.30 で 1 工程目のあとに落ちた）"""

    def test_all_phases_drawn_when_checks_raise(self):
        good, _ = checks(False)
        raised = []

        def boom(name):
            def call(*a, **k):
                if len(raised) < BAD_TIMES:
                    raised.append(name)
                    raise RuntimeError("部品が無い")
                return getattr(good, name)(*a, **k)
            return staticmethod(call)

        class Boom:
            request, body, pose, hands, points = (boom(n) for n in ("request", "body", "pose", "hands", "points"))

        from atelier.ai import phase_tools as pt
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(Painter(), "red hair, 1girl", 1, (64, 64), Path(d), checks=Boom)
        self.assertEqual(len(raised), BAD_TIMES)
        self.assertEqual(got["history"][-1]["phase"], "仕上げ")
        self.assertGreater(got["fixes"], 0)
        self.assertIsNotNone(got["image"])
        # 土台は描き直さない（白紙から描くのは 1 回だけ）。初めの土台を測れなかったことは、比べられなかったとして正直に残す
        self.assertFalse(got["complete"])
        self.assertFalse(got["checked"])
        self.assertIn("土台と最後の絵を検品で比較できなかった", got["left"])


class WindowFlowTest(unittest.TestCase):
    """本物の窓の経路（offscreen の Window、偽の模型）でPro モードを流す。1 工程目のあとに帯が満ちて終わったように見えた"""

    def test_progress_runs_through_all_phases(self):
        import time
        from unittest import mock
        from atelier.app.main_window import Window
        from tests.test_editing import app
        qapp = app()
        d = TemporaryDirectory()
        self.addCleanup(d.cleanup)
        s = Studio(FakeWords(), Painter(), Path(d.name))
        s.way = "phases"
        w = Window(s)
        try:
            seen, chat, events = [], [], []
            act = w.activity
            orig = act.status

            def status(msg, step=None, total=None):
                orig(msg, step, total)
                seen.append((act.state.text(), act.bar.value(), act.bar.maximum(), msg))
            act.status = status
            add = w.chat.add
            w.chat.add = lambda who, text, *a, **k: (chat.append(text), add(who, text, *a, **k))[1]
            ends = []
            end = act.end
            act.end = lambda *a, **k: (ends.append(len(seen)), end(*a, **k))[1]
            C, _ = checks(False)
            from atelier.ai import phase_tools as pt
            with mock.patch.object(w, "check_ai", return_value={"image": True, "reason": ""}), \
                 mock.patch.object(w, "_keep_original", lambda x: x), \
                 mock.patch.object(w, "offer_two_stage_parts", lambda: None), \
                 mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}), \
                 mock.patch.object(phases.Checks, "request", staticmethod(C.request)), \
                 mock.patch.object(phases.Checks, "body", staticmethod(C.body)), \
                 mock.patch.object(phases.Checks, "points", staticmethod(C.points)), \
                 mock.patch.object(phases.Checks, "pose", staticmethod(C.pose)), \
                 mock.patch.object(phases.Checks, "hands", staticmethod(C.hands)):
                # Job は _draw_now 内で生成される。_record_job は thread.start より前に呼ばれるため、
                # そこで信号を接続し、速い処理でも完了通知を取りこぼさない。
                record = w._record_job
                def record_and_watch(job):
                    job.one.connect(lambda *_: events.append("one"))
                    job.done.connect(lambda: events.append("done"))
                    record(job)
                with mock.patch.object(w, "_record_job", side_effect=record_and_watch):
                    w._draw_now("赤いマフラーの子")
                t = time.time()
                while w.thread is not None and time.time() - t < 120:
                    qapp.processEvents()
                    time.sleep(0.01)
                qapp.processEvents()
                self.assertIsNone(w.thread, "描く処理が終わらない")
                self.assertEqual([r["phase"] for r in s.last_phases], phases.NAMES)
                self.assertEqual(events, ["one", "done"])   # 1 枚が出来た・終わったの信号は全部の工程のあとに 1 回ずつ
                self.assertEqual(len(ends), 1)
                # 進み具合の欄に計画の「工程 i/N 名前／描く・確かめる…」が順に出て、終わるまで帯は満ちない（目的は出さない）
                heads = [re.match(r"工程 (\d+)/(\d+)　(.+?)／", st) for st, *_ in seen]
                heads = [(int(m.group(1)), int(m.group(2)), m.group(3)) for m in heads if m]
                self.assertEqual([x[2] for x in heads if x[2] == "目的"], [])
                for name in phases.NAMES[1:]:
                    self.assertTrue(any(x[2] == name for x in heads), name)
                nums = [x[0] for x in heads]
                self.assertEqual(sorted(set(nums)), list(range(1, max(nums) + 1)))
                self.assertEqual(nums, sorted(nums))
                N = heads[-1][1]
                for st, v, mx, msg in seen[:ends[0]]:
                    self.assertFalse(mx > 0 and v >= mx, f"終わる前に帯が満ちた: {st} {msg}")
                    # 「未完成として出します」は途中の知らせで、完成と言ってはいない。完成と言った行だけを止める
                    self.assertIsNone(re.search(r"(?<!未)完成", st + msg), st + msg)
                    self.assertNotIn("完了", st + msg)
                last5 = max(k for k, (st, *_r) in enumerate(seen) if st.startswith(f"工程 {N}/{N}"))
                first1 = min(k for k, (st, *_r) in enumerate(seen) if st.startswith("工程 1/"))
                self.assertLess(first1, last5)
                # 模型に渡した言葉は会話に出さず、進み具合の欄の詳細（ツールチップ）にだけ置く
                self.assertFalse([c for c in chat if "渡す言葉" in c or "渡した言葉" in c], chat)
                self.assertIn("模型に渡す言葉: 1girl, red scarf", act.detail.toolTip())
        finally:
            w.dirty = False
            w.close()

    def test_way_pick_switches_mode(self):
        from atelier.app.main_window import Window
        from atelier.app.settings import AI_MODE, PRECISE
        from tests.test_editing import app
        app()
        d = TemporaryDirectory()
        self.addCleanup(d.cleanup)
        w = Window(Studio(FakeWords(), Painter(), Path(d.name)))
        old = w.settings.store.value("draw_way")
        try:
            self.assertEqual([w.way_pick.itemText(i) for i in range(w.way_pick.count())], ["Pro モード", "Select モード", "AI モード"])   # 並びは Pro・Select・AI
            self.assertTrue(w.way_pick.toolTip())
            w.choose_way(PRECISE)
            self.assertEqual(w.studio.way, "phases")
            self.assertEqual(w.settings.get("draw_way"), PRECISE)
            w.choose_way(AI_MODE)
            self.assertNotEqual(w.studio.way, "phases")
            self.assertEqual(w.settings.get("draw_way"), AI_MODE)
        finally:
            if old is None:
                w.settings.store.remove("draw_way")
            else:
                w.settings.set("draw_way", old)
            w.dirty = False
            w.close()


class WaySettingTest(unittest.TestCase):
    def test_two_modes_and_old_values(self):
        from PySide6.QtCore import QSettings
        from atelier.app.settings import AI_MODE, FIELDS, PRECISE, Settings, studio_way
        field = next(f for f in FIELDS if f[0] == "draw_way")
        from atelier.app.settings import SELECT
        self.assertEqual(field[3], f"choice:{AI_MODE},{PRECISE},{SELECT}")   # Select モードは AI モードと同じ描き方で、案を並べて選ぶ
        self.assertEqual(field[4], AI_MODE)   # 既定は AI モード
        self.assertEqual(studio_way(PRECISE, "おまかせ"), "phases")
        self.assertEqual(studio_way(AI_MODE, "おまかせ"), "auto")
        self.assertEqual(studio_way(AI_MODE, "1つの模型で描く"), "one")
        self.assertEqual(studio_way(AI_MODE, "構図と仕上げを分けて描く"), "two")
        d = TemporaryDirectory()
        self.addCleanup(d.cleanup)
        for old, way in (("工程に分けて描く", "phases"), ("構図と仕上げを分けて描く", "two"), ("おまかせ", "auto"), ("1つの模型で描く", "one")):
            st = Settings(QSettings(str(Path(d.name) / f"{way}.ini"), QSettings.IniFormat))
            st.set("draw_way", old)   # 前の版の 1 つの欄の値は、選んでいた描き方のまま読む
            self.assertEqual(studio_way(st.get("draw_way"), st.get("ai_way")), way, old)


seen = []


class MissingBackRouteTest(unittest.TestCase):
    """欠陥を検出した工程が戻り先を返し忘れても、そのまま次工程へ流さない。"""

    def test_detected_thumbnail_defect_uses_default_route(self):
        class C:
            @staticmethod
            def request(image, prompt):
                seen.append(1)
                # 余分な人はラフ画の測り（1 回目の request）だけが見つける。アタリの確かめではもう見つからない
                return {"readable": True, "missing": [], "extra": [], "people": ["extra person"] if len(seen) <= 1 else [], "body": []}

            @staticmethod
            def body(image, prompt, tags=None):
                return {"readable": True, "bad": [], "avoid": []}

            @staticmethod
            def points(image):
                w, h = image.size
                return {"readable": True, "points": {"left_eye": (w * .45, h * .15), "right_eye": (w * .55, h * .15),
                        "nose": (w * .5, h * .18), "left_ear": (w * .4, h * .15), "right_ear": (w * .6, h * .15),
                        "left_shoulder": (w * .4, h * .27), "right_shoulder": (w * .6, h * .27)}}

            @staticmethod
            def pose(image):
                return {"readable": True, "bad": [], "map": image}

            @staticmethod
            def hands(image, prompt):
                return dict(CLEAN_HAND)

        seen.clear()
        from atelier.ai import phase_tools as pt
        said = []
        painter = Painter()
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(painter, "1girl", 9, (64, 96), Path(d), checks=C, say=said.append)
        self.assertEqual(got["backs"], 0)   # 構図へ勝手に戻らない
        self.assertEqual(len([x for x in painter.log if x[0] == "paint" and not x[3]]), 1, painter.log)   # 種を替えて描き直さない
        self.assertTrue(any("アタリで確かめる物に入れて" in msg for msg in said), said)   # ラフ画は直さずに、アタリの一覧に入れて次へ進む
        # 同じ土台はアタリでも同じ答え（余分な人）を返す。本人と分けて囲めない人数の崩れは、止めて聞かずに、
        # 残った崩れとして最後の工程まで進み、最後に出す（設計 T）
        self.assertIsNone(got["asked"])
        self.assertEqual(got["history"][-1]["phase"], "仕上げ")
        self.assertTrue(any("人数" in f for f in got["left"]), got["left"])


class CountLimitTest(unittest.TestCase):
    """枚数の欄は数字だけで、8 枚や 9 枚で勝手に止めない"""

    def test_count_spin_has_no_small_cap(self):
        from PySide6.QtWidgets import QApplication
        from atelier.app.main_window import Window
        QApplication.instance() or QApplication([])
        d = TemporaryDirectory()
        self.addCleanup(d.cleanup)
        w = Window(Studio(FakeWords(), FakePainter(), Path(d.name)))
        try:
            spin = w.ai_panel.count_spin
            self.assertEqual(spin.suffix(), "")
            spin.setValue(25)
            self.assertEqual(spin.value(), 25)
        finally:
            w.close()


class PreviewTest(unittest.TestCase):
    """Pro モードでも、描いている途中の絵と工程ごとの絵を窓に渡す（描いている所を画面に見せる）。
    最初に渡すのは描けたラフ画で、その次はアタリ（「アタリ」のレイヤーに描く）、その次が線画から先。
    土台（色の一発の絵）と目的の絵は、キャンバスへ出さない（利用者の決まり）"""

    def test_each_phase_image_is_shown(self):
        shown, now, phases_shown = [], [""], []
        from atelier.ai import phase_tools as pt

        def say(m):
            if m.startswith("工程 "):
                now[0] = m.split("「", 1)[1].split("」", 1)[0] if "「" in m else ""

        def show(im):
            shown.append(im)
            phases_shown.append(now[0])
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(Painter(), "red hair, 1girl", 1, (64, 64), Path(d), say=say, checks=checks(False)[0], on_preview=show)
        self.assertTrue(shown)
        # 最初に見せるのはラフ画。ラフ画の工程で渡すのは描けたラフ画の 1 枚だけで（土台と、模型の拡散の途中の絵は渡さない）、
        # その次に渡すのはアタリで、線画はアタリより後。目的の絵は 1 枚も渡さない
        self.assertTrue(phases_shown[0].startswith("ラフ画"), phases_shown)
        self.assertEqual(len([p for p in phases_shown if p.startswith("ラフ画")]), 1, phases_shown)
        self.assertEqual((shown[0].info.get(phases.PHASE_TAG) or {}).get("phase"), "ラフ画")
        self.assertTrue(next(p for p in phases_shown if not p.startswith("ラフ画")).startswith("アタリ"), phases_shown)
        first_line = next(i for i, p in enumerate(phases_shown) if p.startswith("線画"))
        self.assertFalse(any(p.startswith(("ラフ画", "アタリ")) for p in phases_shown[first_line:]), phases_shown)
        self.assertFalse(any(p.startswith("目的") for p in phases_shown), phases_shown)
        # 窓に渡すのは印の付いた工程の絵だけ。模型の拡散の途中の絵（印が無い）は、線画でも渡さない。
        # 前は線画・線の仕上げでだけ描く手に on_preview を渡し、窓が印の無い途中の絵を線の上に重ねた
        untagged = [p for im, p in zip(shown, phases_shown) if phases.PHASE_TAG not in im.info]
        self.assertEqual(untagged, [])
        layers = [(im.info.get(phases.PHASE_TAG) or {}).get("layer") for im in shown]
        self.assertIn("アタリ", layers)
        same = [k for k in range(1, len(shown)) if list(shown[k].getdata()) == list(shown[k - 1].getdata())]
        self.assertEqual(same, [])   # 同じ絵を続けて出さない
        # 出すのは、描いている途中の絵と、絵が変わった工程だけ
        self.assertLessEqual(len(shown), 2 * got["total"])

    def test_finishing_preview_waits_for_inspection(self):
        """色の段階（ディテールと仕上げ）の直しの絵は、直しの出口の確かめ（門と judge: 直した項目とほかの項目を測り直す責任の判定）と、
        工程の出口の線の見張りを通ってから画面に出す。直しには、手の枠の囲みの中だけを描き直す手の直しを使う。
        ほかの項目を壊した直しは門か直しの工程の出口（judge）で落ち、落ちた印（rejected か reverted）は直しの工程に付く"""
        marker = (213, 141, 89)
        point = (20, 20)   # 手の枠 [10, 10, 30, 30] の囲みの中
        shrink_view = pt.shrink_view

        for rejected_by in (None, "recheck", "line_guard"):
            with self.subTest(rejected_by=rejected_by):
                colored = False   # 線画を描き終えたあと（色の工程から）
                shown = []

                class Checks(hand_only_checks(bad_times=0)):
                    @staticmethod
                    def hands(image, prompt):
                        # 色の工程から手が崩れて見える。手は線画・ディテール・仕上げ（PART_PHASES）で直すので、色の段階で手を直すのは
                        # ディテールから（間の下塗り〜ハイライトは直さずに知らせる）。手の直しで印が付いた絵は、手の崩れが消えている
                        if colored and image.getpixel(point) != marker:
                            return dict(HAND)
                        return dict(CLEAN_HAND)

                class MarkPainter(Painter):
                    def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
                        out = super().redraw(prompt, seed, image, mask, on_step=on_step, **kw)
                        if colored:
                            # 手の直しが描いた所（囲みの中）。仕上げの直しは平らな所に出た 64 画素（DUST_MAX_PIXELS）以下の
                            # 新しい塊を点として前の色に戻すので、描いた所はそれより大きくする。小さいと、崩れの減らない直しを
                            # 直す前の絵に戻す judge のもとでは、毎回の直しが点として消され、印の付いた絵が一度も出ない
                            out.paste(marker, (12, 12, 28, 28))
                        return out

                def confirm(_i, name, _image, _row):
                    nonlocal colored
                    if name == "線画":
                        colored = True

                def shrink(image):
                    if colored:
                        # 確かめ直しで戻す場合だけ、手の直しが別の項目（縮めて見る）を壊したことにする
                        broke = rejected_by == "recheck" and image.getpixel(point) == marker
                        return {"readable": True, "contrast": 0.1 if broke else 50.0}
                    return shrink_view(image)

                new_specks = pt.new_specks

                def specks(entry, image):
                    # ディテールの直しの出口の確かめは、ディテールの項目（増えた汚れ）を測り直す。確かめ直しで戻す場合だけ、
                    # 手の直しがその項目を壊したことにする（縮めて見るは仕上げでしか測らない）
                    if rejected_by == "recheck" and colored and image.getpixel(point) == marker:
                        return 99
                    return new_specks(entry, image)

                def line_kept(_line, image):
                    return 0.0 if rejected_by == "line_guard" and image.getpixel(point) == marker else 1.0

                with TemporaryDirectory() as d, \
                        mock.patch.object(pt, "lines", return_value={"readable": True, "gap": 0.0}), \
                        mock.patch.object(pt, "line_kept", side_effect=line_kept), \
                        mock.patch.object(pt, "shrink_view", side_effect=shrink), \
                        mock.patch.object(pt, "new_specks", side_effect=specks):
                    got = phases.draw(MarkPainter(), "1girl, red scarf", 5, (64, 96), Path(d), checks=Checks,
                                      confirm=confirm, on_preview=shown.append)

                # 色の段階で手を直すのはディテールと仕上げ（PART_PHASES のうち色の工程）
                color_parts = {phases.NAMES.index("ディテール"), len(phases.NAMES) - 1}
                rechecks = [s for s in got["plan"] if s["kind"] == "recheck" and s["item"] == "手" and s["phase"] in color_parts]
                mends = [s for s in got["plan"] if s["kind"] == "mend" and s["item"] == "手" and s["phase"] in color_parts]
                self.assertFalse([s for s in got["plan"] if s["kind"] == "mend" and s["item"] == "手"
                                  and phases.NAMES[s["phase"]] in ("下塗り", "光源", "影", "ハイライト")])   # 間の工程では直さない
                self.assertTrue(rechecks)
                self.assertTrue(mends)
                # 増えた汚れは、直しの門（rejected）か確かめ直し（reverted）のどちらかが落とす。どちらでも直しの絵は採らない
                self.assertEqual(any(s.get("reverted") or s.get("rejected") for s in mends), rejected_by == "recheck")
                self.assertEqual(bool(got["phases"][-1].get("line_back")), rejected_by == "line_guard")
                marked = [im for im in shown if im.getpixel(point) == marker]
                self.assertEqual(len(marked), 1 if rejected_by is None else 0)
                self.assertEqual(got["image"].getpixel(point) == marker, rejected_by is None)


class PhaseWorkShownTest(unittest.TestCase):
    """ラフ画・描けたアタリ・線画から先の工程の絵は、描けたら印（PHASE_TAG）を付けて窓に渡す。印の layer は窓が描くレイヤー。目的の絵は渡さない。
    「工程 i/N」は 1 から順に、飛ばずに進む"""

    def test_drawn_phases_tagged_and_numbers_in_order(self):
        tagged, said = [], []

        def show(im):
            if phases.PHASE_TAG in im.info:
                tagged.append(im.info[phases.PHASE_TAG])
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(Painter(), "red hair, 1girl", 1, (64, 64), Path(d), say=said.append, checks=checks(False)[0], on_preview=show)
        first = phases.NAMES.index(phases.SHOW_FROM)
        self.assertTrue(tagged)   # 工程の絵が窓に届かないと落ちる
        self.assertEqual(phases.SHOW_FROM, "ラフ画")
        self.assertEqual(tagged[0]["phase"], "ラフ画", tagged)   # 最初に見せるのはラフ画
        self.assertEqual(next(t["phase"] for t in tagged if t["phase"] != "ラフ画"), "アタリ", tagged)   # ラフ画の次は描けたアタリ（新規レイヤー）
        self.assertEqual({t["phase"]: t["layer"] for t in tagged}.get("下塗り"), "塗り", tagged)   # 色の工程は「塗り」のレイヤーに描く
        self.assertTrue(all(t["layer"] == phases.layer_of(t["phase"]) for t in tagged), tagged)
        self.assertEqual((tagged[0]["no"], tagged[0]["need"] > 1), (1, True), tagged[0])   # 進みの欄の「工程 1/N」と同じ番号を持つ
        self.assertTrue(all(phases.NAMES.index(t["phase"]) >= first for t in tagged), tagged)
        self.assertFalse(any(t["phase"] in phases.NO_PREVIEW for t in tagged), tagged)
        self.assertTrue(any(t["phase"] == "下塗り" for t in tagged), tagged)
        self.assertIn("線画", [r["phase"] for r in got["history"]])   # 線画の工程は回っている
        from atelier.ui.phase_display import relabel
        said = [x for x in said if relabel(x) is not None]   # 進み具合の欄が見せる知らせ（描かない工程「目的」は出さない）
        nos = [int(m.group(1)) for m in (re.match(r"工程 (\d+)/(\d+)「", x) for x in said) if m]
        self.assertTrue(nos)   # 「工程 i/N」が出ないと落ちる
        self.assertEqual(nos[0], 1)
        self.assertTrue(all(b - a in (0, 1) for a, b in zip(nos, nos[1:])), nos)   # 番号が飛ばない
        self.assertTrue(all("累計" not in x for x in said if re.match(r"工程 \d+/\d+「", x)))   # 累計の表記は出さない（利用者の指示）


class WorkLayerTest(unittest.TestCase):
    """窓は印の付いた工程の絵を、種類ごとのレイヤー（アタリ・塗り など）に置いて見せる。元の絵は変えず、元に戻す 1 回で全部消せる
    （細かい数え（不透明度、透明の割合、見えている絵の差、筆のこま）は tests/test_pro_layers.py）"""

    def test_pro_layers_on_top_and_undoable(self):
        from PIL import Image
        from atelier.app.main_window import Window
        from tests.test_editing import app
        qapp = app()
        d = Path(self.enterContext(TemporaryDirectory()))
        w = Window(Studio(FakeWords(), Painter(), d))
        self.addCleanup(lambda: (setattr(w, "dirty", False), w.close()))
        w.canvas.new_canvas(64, 64) if hasattr(w.canvas, "new_canvas") else None
        before = [(l.name, l.visible) for l in w.canvas.layers]
        w.thread = object()   # 描いている間だけ受け取る
        line = Image.new("RGB", (64, 64), "white")
        line.paste((10, 10, 10), (10, 10, 54, 14))
        for k, (im, name) in enumerate(((line, "アタリ"), (Image.new("RGB", (64, 64), (200, 50, 50)), "下塗り"),
                                        (Image.new("RGB", (64, 64), (60, 50, 200)), "影")), 1):
            im = im.copy()
            im.info[phases.PHASE_TAG] = {"phase": name, "no": k + 6, "need": 30, "total": k, "layer": phases.layer_of(name)}
            w.show_preview(im)
            qapp.processEvents()
        w.thread = None
        w._phase_player.finish()
        names = [l.name for l in w.canvas.layers]
        self.assertEqual(names[len(before):], ["アタリ", "塗り"], names)   # 同じ種類（塗り）の 2 枚目でレイヤーを増やさない
        top = w.canvas.layers[-1]
        self.assertEqual((top.image.pixelColor(5, 5).red(), top.image.pixelColor(5, 5).blue()), (60, 200))   # 2 回目の絵に置き直した
        self.assertEqual([(l.name, l.visible) for l in w.canvas.layers[:len(before)]], before)   # 元のレイヤーはそのまま
        w.canvas.undo()
        self.assertEqual([(l.name, l.visible) for l in w.canvas.layers], before)


class NoSketchModelTest(unittest.TestCase):
    """線に沿う部品も範囲の直しも無い世代（FLUX.1 など）でも、線画と塗りの工程を描き重ねで進める（前は構図の絵のまま止まっていた）"""

    def test_refine_used_when_no_sketch(self):
        class Dit(Painter):
            abilities = (False, False)

            def refine(self, prompt, seed, image, strength=0.5, on_step=None, on_preview=None):
                self.log.append(("refine", seed, strength))
                return image

        from atelier.ai import phase_tools as pt
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            p = Dit()
            C0, _seen = checks(False)

            class C(C0):
                @staticmethod
                def request(image, prompt):
                    # 頼んだ物はずっと描かれていない（検品のたびに崩れを返し続ける）。線画でも確かめ直すので、
                    # 1 回だけ崩れる偽物では「直せない崩れが残る」ことを確かめられない
                    return {"readable": True, "missing": ["red scarf"], "extra": [], "people": [], "body": []}
            # 直せない描かれていない物はアタリで止まって聞く。「このまま進む」と答えて、線画と塗りを描き重ねで進めるかを見る
            got = phases.draw(p, "1girl, red scarf", 1, (64, 64), Path(d), checks=C, ask=lambda *a: phases.GO_ON)
        self.assertTrue(any(x[0] == "refine" for x in p.log), p.log)
        self.assertFalse(got["complete"])   # 直せない崩れは残った崩れになる（全体の描き重ねを直しとして使わない）
        self.assertIsNone(got["asked"])   # 「このまま進む」のあとは聞いて止まらない
        self.assertTrue(got["left"])


class NoWholeRedrawTest(unittest.TestCase):
    """どの工程でも絵の全体を描き直さない。囲めない崩れは、余分な人の枠・読めなかった部位の枠で囲む。
    それでも囲めない形・数の崩れは、種を替えて描き直さず、色の工程へ持ち越さずにアタリで止めて聞く"""

    def draw(self, C, subject=None, painter=None, **kw):
        painter = painter or Painter()
        said = []
        patches = [mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}), mock.patch.object(pt, "parts", lambda _im: None)]
        if subject is not None:
            # 人の形は subject_mask で差し替える（人の枠を作る _person が実際に読む出どころ）。
            # silhouette を差し替えると「紙でない所＝主役」という共有の物差しまで変わり、関係ない検品が
            # 別の絵として測ってしまう（検証 #44 で足した「主役のうち色の付いた所」は、紙まで主役に数えて
            # 0.578 → 0.151 に薄まり、人数とは関係ない彩度の直しが発火した）
            patches.append(mock.patch.object(pt, "subject_mask", subject))
        with TemporaryDirectory() as d:
            for pa in patches:
                pa.start()
            try:
                got = phases.draw(painter, "1girl, red hair", 5, (64, 96), Path(d) / "k", say=said.append, checks=C, **kw)
            finally:
                for pa in patches:
                    pa.stop()
        return got, painter, said

    def assert_no_whole(self, got, painter, redrawn=False):
        import numpy as np
        self.assertTrue(all(outside_kept(m) for r in got["history"] for m in r["mends"]))   # 囲みの外の差は 0（空振りの手は外の差を持たない）
        self.assertFalse(any(m.get("whole") for r in got["history"] for m in r["mends"]))
        for m in getattr(painter, "masks", []):   # 模型に渡した囲みは、どれも絵の半分以下（全体の描き直しにしない）
            self.assertLessEqual(float((np.asarray(m.convert("L")) > 0).mean()), phases.GROW_MOST)
        # ゼロから描いたのは土台の一発の絵の 1 回だけ（ラフ画より前。ラフ画は土台から抜く）。
        # 直らない形・数の崩れでも、種を替えて土台から描き直さない（くじの引き直しにしない。残った崩れとして先へ進む）
        scratch = [x[1] for x in painter.log if x[0] == "paint" and not x[3]]
        self.assertEqual(scratch, [5], painter.log)

    def test_people_unenclosable_is_carried_not_redrawn(self):
        """人がつながっていて余分な人を本人と分けて囲めない人数の崩れは、描き直さない（種を替えて土台から描き直さない）。
        直す手が無いので、止めて聞かずに最後まで進んで残った崩れとして出す（設計 T。前はアタリで止めて聞いた）。
        その前はラフ画と土台を種を替えて描き直し（F58）、同じ土台が出るまでくじを引き直していた"""
        import numpy as np

        class C(hand_only_checks(bad_times=0)):
            @staticmethod
            def request(image, prompt):
                return {"readable": True, "missing": [], "extra": [], "people": ["multiple girls 0.78"], "body": []}

        whole = lambda im: np.ones((im.height, im.width), bool)   # noqa: E731  背景まで人と読む（塊を分けられない）
        got, painter, said = self.draw(C, subject=whole)
        self.assert_no_whole(got, painter)
        self.assertIsNone(got["asked"])
        self.assertEqual(got["history"][-1]["phase"], "仕上げ")
        self.assertTrue(any("本人と分けて囲めません" in m for m in said), said[-12:])
        self.assertFalse(getattr(painter, "masks", []))   # 囲めない所は描かない
        painter = Painter()
        got, painter, said = self.draw(C, subject=whole, painter=painter, ask=lambda *a: phases.GO_ON)
        self.assert_no_whole(got, painter)
        self.assertFalse(got["complete"])
        self.assertEqual(got["history"][-1]["phase"], "仕上げ")
        self.assertTrue(any("人数が違う" in f for f in got["left"]), got["left"])

    def test_extra_person_box_is_the_mask(self):
        import numpy as np
        state = {"n": 0}

        class C(hand_only_checks(bad_times=0)):
            @staticmethod
            def request(image, prompt):
                state["n"] += 1
                return {"readable": True, "missing": [], "extra": [], "people": ["multiple girls 0.78"] if state["n"] <= 4 else [], "body": []}

        def two(im):   # 本人（大きい塊）と、右上の余分な人（小さい塊）。縮めた絵でも同じ形になるよう割合で置く
            h, w = im.height, im.width
            m = np.zeros((h, w), bool)
            m[h * 30 // 96:h * 90 // 96, w * 10 // 64:w * 30 // 64] = True
            m[h * 5 // 96:h * 20 // 96, w * 45 // 64:w * 60 // 64] = True
            return m
        got, painter, said = self.draw(C, subject=two)
        self.assert_no_whole(got, painter)
        masks = getattr(painter, "masks", [])
        self.assertTrue(masks)
        a = np.asarray(masks[0].convert("L")) > 0
        self.assertTrue(a[5:20, 45:60].all())   # 余分な人の枠を囲んだ
        self.assertFalse(a[30:90, 10:30].any())   # 本人は囲まない

    def test_unreadable_body_part_box_is_the_mask(self):
        """読めない体の検品は崩れとして直す。囲みは読めなかった部位の枠（体の点から作った部位の大きさの枠）で、人の外枠では囲まない。
        前は人の外枠を囲んで体全体を描き直していた（人の形全体の描き直しは絵全体の描き直しと同じで物が変わる）"""
        import numpy as np
        painter = FirstPainter()

        class C(hand_only_checks(bad_times=0)):
            @staticmethod
            def body(image, prompt, tags=None):
                # 白紙から描いた初めの土台のままの絵だけを読めない（直した土台・線の絵は読める）
                first = painter.first
                same = first is not None and image.size == first.size \
                    and np.array_equal(np.asarray(image.convert("RGB")), np.asarray(first.convert("RGB")))
                return {"readable": not same, "bad": [], "avoid": []}

        def person(im):
            h, w = im.height, im.width
            m = np.zeros((h, w), bool)
            m[h * 20 // 96:h * 80 // 96, w * 20 // 64:w * 40 // 64] = True
            return m
        got, painter, said = self.draw(C, subject=person, painter=painter)
        self.assert_no_whole(got, painter)
        self.assertTrue(got["complete"], said[-4:])
        self.assertTrue(getattr(painter, "masks", []), said[-12:])
        a = np.asarray(painter.masks[0].convert("L")) > 0
        self.assertTrue(a.any())
        self.assertFalse(a[60:80, 20:40].any())   # 人の外枠（体の下の方）は囲まない
        self.assertLessEqual(float(a.mean()), 0.25)

    def test_every_scenario_keeps_outside(self):
        for always_bad in (False, True):
            C, _seen = checks(always_bad)
            got, painter, _said = self.draw(C)
            with self.subTest(always_bad=always_bad):
                # always_bad の体・骨組みの崩れ（「余分な腕」「骨の長さの比が外れている」）は、崩れた所の枠が無い形の崩れ。
                # 人の形全体を囲んで描き直さず、ラフ画と土台から種を替えて描き直す（F58）
                self.assert_no_whole(got, painter, redrawn=always_bad)


class UndoneNotOnCanvasTest(unittest.TestCase):
    """Pro モードで検品を通らずに返った絵（聞いて止まった絵）はキャンバスに出さず、隠したレイヤーにだけ置く。通った絵だけを出す"""

    def run_one(self, passed):
        from PIL import Image
        from atelier.app.main_window import Window
        from tests.test_editing import app
        qapp = app()
        d = Path(self.enterContext(TemporaryDirectory()))
        w = Window(Studio(FakeWords(), Painter(), d))
        self.addCleanup(lambda: (setattr(w, "dirty", False), w.close()))
        atari = d / "atari.png"
        Image.new("RGB", (64, 64), (200, 0, 0)).save(atari)
        w.mode.setCurrentIndex(0)
        w.job_kind = "draw"
        w.studio.last_phases = [{"phase": "アタリ", "image": str(atari), "found": ["人数が違う"], "fixed": False, "after": [],
                                 "seconds": 1.0}]
        w.studio.last_passed = passed
        w.batch, w.batch_items, w.images = [], [], []
        before = [l.name for l in w.canvas.layers]
        w.on_one("1girl", str(atari))
        w.show_final()
        qapp.processEvents()
        return w, before

    def test_undone_kept_off_canvas(self):
        w, before = self.run_one(False)
        visible = [l.name for l in w.canvas.layers if l.visible]
        self.assertEqual(visible, [n for n in before])   # 見えるレイヤーは元のまま（アタリの絵を出さない）
        hidden = [l.name for l in w.canvas.layers if not l.visible]
        self.assertIn("工程 1: アタリ", hidden)
        self.assertIn("検品を通っていない絵", hidden)

    def test_passed_is_placed(self):
        w, _before = self.run_one(True)
        self.assertTrue(any(l.visible and l.name.startswith("AI の絵") for l in w.canvas.layers))


def painted_person(size=(256, 384)):
    """色を塗った人物の絵（本物の絵に近い大きさ）。色の面に細かいざらつき（±10）を付ける"""
    import numpy as np
    from PIL import Image, ImageDraw
    w, h = size
    im = Image.new("RGB", (w, h), (250, 250, 248))
    d = ImageDraw.Draw(im)
    d.rectangle([w * 0.35, h * 0.45, w * 0.65, h * 0.95], fill=(180, 60, 60))   # 赤い服
    d.ellipse([w * 0.40, h * 0.08, w * 0.60, h * 0.32], fill=(235, 205, 180))  # 顔
    d.pieslice([w * 0.38, h * 0.05, w * 0.62, h * 0.35], 180, 360, fill=(60, 40, 30))  # 髪
    for x in (w * 0.45, w * 0.55):
        d.ellipse([x - 3, h * 0.18 - 3, x + 3, h * 0.18 + 3], fill=(30, 30, 30))  # 目
    a = np.asarray(im).astype(float)
    rng = np.random.default_rng(5)
    lum = a.mean(-1)
    mask = lum < 200   # 色の面だけにざらつき（紙はそのまま）
    a = np.where(mask[..., None], np.clip(a + rng.normal(0, 10, a.shape), 0, 255), a)
    return Image.fromarray(a.astype("uint8"))


def dusty_line(size=(256, 384)):
    """白い紙に黒い線で描いた線画に、ほこり（小さな黒い点）を散らした物"""
    import numpy as np
    from PIL import Image, ImageDraw
    w, h = size
    im = Image.new("RGB", (w, h), (250, 250, 248))
    d = ImageDraw.Draw(im)
    d.ellipse([w * 0.38, h * 0.05, w * 0.62, h * 0.25], outline=(0, 0, 0), width=2)
    d.rectangle([w * 0.35, h * 0.25, w * 0.65, h * 0.95], outline=(0, 0, 0), width=2)
    d.line([w * 0.45, h * 0.15, w * 0.55, h * 0.15], fill=(0, 0, 0), width=2)
    a = np.asarray(im).copy()
    rng = np.random.default_rng(7)
    for _ in range(60):
        x, y = int(rng.integers(0, w)), int(rng.integers(0, h))
        r = int(rng.integers(1, 3))
        a[max(0, y - r):y + r + 1, max(0, x - r):x + r + 1] = (40, 40, 40)
    return Image.fromarray(a)


def uneven_line(size=(256, 384)):
    """白い紙に黒い線で描いた線画に、紙のむら（ゆるやかな明るさの変化と細かいざらつき）を付けた物"""
    import numpy as np
    from PIL import Image, ImageDraw
    w, h = size
    im = Image.new("RGB", (w, h), (250, 250, 248))
    d = ImageDraw.Draw(im)
    d.ellipse([w * 0.38, h * 0.05, w * 0.62, h * 0.25], outline=(0, 0, 0), width=2)
    d.rectangle([w * 0.35, h * 0.25, w * 0.65, h * 0.95], outline=(0, 0, 0), width=2)
    d.line([w * 0.45, h * 0.15, w * 0.55, h * 0.15], fill=(0, 0, 0), width=2)
    a = np.asarray(im).astype(float)
    yy, xx = np.mgrid[0:h, 0:w]
    uneven = 8 * np.sin(xx / 40.0) + 6 * np.cos(yy / 55.0)
    rng = np.random.default_rng(3)
    noise = rng.normal(0, 4, (h, w))
    lum = a.mean(-1)
    mask = lum > 200
    for c in range(3):
        a[..., c] = np.where(mask, np.clip(a[..., c] + uneven + noise, 0, 255), a[..., c])
    return Image.fromarray(a.astype("uint8"))


class ProcessingChangesTest(unittest.TestCase):
    """加工を掛けたら絵が変わる。変わらない加工（完全に同じ絵が出る）は、ここで落ちる。
    2026-11-25 に直した物: denoise（ざらつきの数字が 0 になり掛からなかった）、detail（直しが足した細部を消した）、
    retouch_full（denoise が掛からず見えない変わりだけ）、shade_second（影が薄すぎた）、guard（霞んだ描き重ねを捨てて
    元の絵を返した）、clean の線画（ほこりが消えず、均した分が混ぜ戻された）"""

    def test_denoise_changes_noisy_picture(self):
        from atelier.ai import finishers
        im = painted_person()
        out = finishers.run("denoise", im)
        self.assertGreater(mean_diff(im, out), phases.DIFF_MIN)

    def test_detail_changes_picture(self):
        from atelier.ai import finishers
        im = painted_person()
        out = finishers.run("detail", im)
        self.assertGreater(mean_diff(im, out), phases.DIFF_MIN)

    def test_retouch_full_changes_noisy_picture(self):
        from atelier.ai import finishers
        im = painted_person()
        out = finishers.run("retouch_full", im)
        self.assertGreater(mean_diff(im, out), phases.DIFF_MIN)

    def test_clean_changes_noisy_picture(self):
        from atelier.ai import finishers
        im = painted_person()
        out = finishers.run("clean", im)
        self.assertGreater(mean_diff(im, out), phases.DIFF_MIN)

    def test_face_changes_picture(self):
        from atelier.ai import finishers
        im = painted_person()
        out = finishers.run("face", im)
        self.assertGreater(mean_diff(im, out), phases.DIFF_MIN)

    def test_retouch_changes_picture(self):
        from atelier.ai import finishers
        im = painted_person()
        out = finishers.run("retouch", im)
        self.assertGreater(mean_diff(im, out), phases.DIFF_MIN)

    def test_clean_removes_dust_from_sketch(self):
        from atelier.ai import finishers
        sk = dusty_line()
        out = finishers.run("clean", sk)
        self.assertGreater(mean_diff(sk, out), phases.DIFF_MIN)

    def test_clean_evens_uneven_paper_sketch(self):
        from atelier.ai import finishers
        sk = uneven_line()
        out = finishers.run("clean", sk)
        self.assertGreater(mean_diff(sk, out), phases.DIFF_MIN)

    def test_shade_second_changes_picture(self):
        im = painted_person()
        lit = pt.light(im)
        out, hit = pt.shade_second(im, lit)
        self.assertGreater(hit, 0)
        self.assertGreater(mean_diff(im, out), phases.DIFF_MIN)

    def test_guard_keeps_hazy_refine(self):
        """霞んだ描き重ねを捨てて元の絵を返すと、描き重ねが無かったことになる。霞みを直して描き重ねを残す"""
        from PIL import Image, ImageFilter
        ref = painted_person()
        hazy = Image.blend(ref, ref.filter(ImageFilter.GaussianBlur(3)), 0.5)
        out, rec = pt.guard(hazy, ref)
        self.assertFalse(rec["kept_ref"])
        self.assertFalse(rec["left"])
        self.assertGreater(mean_diff(ref, out), phases.DIFF_MIN)


class RecordingPainter(Painter):
    """直しの呼び出しを記録する画家。redraw は言葉・消すかどうか・強さを、refine は言葉・強さを残す"""

    def __init__(self):
        super().__init__()
        self.redraw_calls = []   # (prompt, clean, strength)
        self.refine_calls = []   # (prompt, strength)

    def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
        self.redraw_calls.append((prompt, kw.get("clean", False), kw.get("strength")))
        return super().redraw(prompt, seed, image, mask, on_step=on_step, **kw)

    def refine(self, prompt, seed, image, strength=0.5, on_step=None, on_preview=None):
        self.refine_calls.append((prompt, strength))
        from PIL import ImageChops
        return ImageChops.add(image.convert("RGB"), image.convert("RGB").point(lambda _v: 5 + seed % 7))


def missing_item_checks():
    """頼んだ物だけをいつも欠落させる検品。アタリの頼んだ物の直し（服・髪・持ち物の囲みの中）を単独で試す。
    欠落はずっと残るので、直しは MENDS 回まで重ねてから聞く工程へ進む（完了は見ない）"""
    class C:
        @staticmethod
        def request(image, prompt):
            return {"readable": True, "missing": ["red scarf"], "extra": [], "people": [], "body": []}

        @staticmethod
        def body(image, prompt, tags=None):
            return {"readable": True, "bad": [], "avoid": []}

        @staticmethod
        def points(image):
            w, h = image.size
            return {"readable": True, "points": {"left_eye": (w * .45, h * .15), "right_eye": (w * .55, h * .15),
                    "nose": (w * .5, h * .18), "left_ear": (w * .4, h * .15), "right_ear": (w * .6, h * .15),
                    "left_shoulder": (w * .4, h * .27), "right_shoulder": (w * .6, h * .27)}}

        @staticmethod
        def pose(image):
            return {"readable": True, "bad": [], "map": image}

        @staticmethod
        def hands(image, prompt):
            return dict(CLEAN_HAND)
    return C


class MendFixTest(unittest.TestCase):
    """直しが直せない欠陥の回帰試験。手・足・顔の形の崩れの直しに渡す言葉は頼みの訳のまま（決まった直しの言葉に置き換えない）。
    頼んだ物が無い崩れも、土台の囲みの中だけを描き直し、絵全体（アタリ全体）は描き直さない
    （利用者の決まり: 囲みの外は 1 画素も変えず、絵全体を描き直さない）。"""

    def test_hand_mend_keeps_the_request_and_does_not_erase_color(self):
        """手の形の崩れの直しは、線画（土台の色の絵で描き直して線を抜き直す）・ディテール・仕上げで囲みの中を、先に消さずに描き直す
        （囲みを丸ごと消して描くと、肌色の四角や白い塊のまま返った）。渡す言葉は頼みの言葉そのまま（直す内容の言葉だけを渡して頼みを外すと、
        頼んだポーズや持ち物が囲みの中で届かない）"""
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            painter = RecordingPainter()
            got = phases.draw(painter, "1girl, red scarf", 5, (64, 96), Path(d) / "k", checks=hand_only_checks(bad_times=5),
                              thinker_model=None)
        self.assertTrue(got["complete"])
        hand = [m for r in got["history"] if r["phase"] in phases.PART_PHASES for m in r.get("mends", []) if m.get("item") == "手"]
        self.assertTrue(hand, got["history"])
        self.assertFalse([r["phase"] for r in got["history"] if r["phase"] not in phases.PART_PHASES
                          for m in r.get("mends", []) if m.get("item") == "手"])   # アタリと間の色の工程では手を直さない
        self.assertTrue(painter.redraw_calls)
        self.assertTrue(all(not c for (_p, c, _s) in painter.redraw_calls), painter.redraw_calls)
        self.assertTrue(all(p.startswith("1girl, red scarf") for (p, _c, _s) in painter.redraw_calls), painter.redraw_calls)
        self.assertFalse([p for (p, _c, _s) in painter.redraw_calls if p.startswith("correct hand")], painter.redraw_calls)

    def test_missing_thing_mend_is_inside_a_box_not_whole(self):
        """アタリで頼んだ物が描かれていない崩れの直しは、絵全体の描き重ねではなく、土台の囲みの中の描き直しにする
        （前はアタリ全体を描き重ね、直したい所と一緒に手や頼んだ物まで別の絵に変わった）。言葉の並びも変えない"""
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            painter = RecordingPainter()
            # 描き重ねを、呼ばれたときの工程（「工程 i/N「アタリ／直す …」」の見出し）と一緒に覚える。直らない崩れは残った崩れとして
            # 下描き・線画へ進むので、下描き・線画の描き重ね（REFINE はたまたま MEND の 1 段目と同じ強さ）と直しの描き重ねを分けて見る
            step_now, by_step = [""], []
            refine = painter.refine

            def recording(prompt, seed, image, strength=0.5, **kw):
                by_step.append((step_now[0], strength))
                return refine(prompt, seed, image, strength=strength, **kw)
            painter.refine = recording

            def say(m):
                if m.startswith("工程 ") and "「" in m:
                    step_now[0] = m.split("「", 1)[1].split("」", 1)[0]
            got = phases.draw(painter, "1girl, red scarf", 5, (64, 96), Path(d) / "k", checks=missing_item_checks(), say=say)
        mends = [m for r in got["history"] if r["phase"] == "アタリ" for m in r.get("mends", [])
                 if m.get("item") == "描かれていない物"]
        self.assertTrue(mends, got["history"])
        self.assertFalse(any(m.get("full") for m in mends), mends)
        # 描いた直しは囲みの外を 1 画素も変えない（空振りの手は絵を変えないので外の差を持たない）
        self.assertTrue(any(m["changed"] and m["outside"] == 0 for m in mends), mends)
        self.assertTrue(all(outside_kept(m) for m in mends), mends)
        self.assertTrue(by_step)
        self.assertFalse([x for x in by_step if "直す" in x[0]], by_step)   # 直しの工程での描き重ね（絵全体の描き直し）は無い
        self.assertTrue(all(p.startswith("1girl, red scarf") for (p, _c, _s) in painter.redraw_calls), painter.redraw_calls)


class BrushUpBaseTest(unittest.TestCase):
    """土台から磨き上げる進め方（ユーザーの方針、2026-11-26）。
    最初に一発で描いた絵（人間で言う 80 点）を内側の土台として持ち、工程はそれを 100 点へ磨き上げる。
    土台の絵は画面にも工程の絵にも出さない（見せるのは白い紙から描き上がる工程の絵だけ）。
    最後の絵の崩れの重さが土台より小さくなければ完成にしない"""

    def _img(self, red=False, mark=False):
        """人物の絵。red は頼んだ物（赤い塊）、mark は手の崩れの印（黒い塊）。どちらも手の囲み（[10, 10, 30, 30] の円）の中に置く"""
        from PIL import ImageDraw
        im = figure()
        d = ImageDraw.Draw(im)
        if mark:
            d.rectangle([13, 13, 20, 20], fill=(0, 0, 0))
        if red:
            d.rectangle([22, 16, 30, 24], fill=(200, 30, 30))
        return im

    def _content_checks(self):
        """絵の中身で返す検品。赤い塊が無ければ頼んだ物が無い、手の印があれば手の崩れ。呼び出し回数には依存しない"""
        import numpy as np

        def has_red(im):
            a = np.asarray(im.convert("RGB"), dtype=np.int16)
            return int(((a[..., 0] > 150) & (a[..., 1] < 100) & (a[..., 2] < 100)).sum()) > 30

        def has_mark(im):
            a = np.asarray(im.convert("RGB"), dtype=np.int16)
            return int((a[12:28, 12:28] < 40).all(axis=2).sum()) > 20

        class C:
            @staticmethod
            def request(image, prompt):
                return {"readable": True, "missing": [] if has_red(image) else ["red scarf"], "extra": [], "people": [], "body": []}

            @staticmethod
            def body(image, prompt, tags=None):
                return {"readable": True, "bad": [], "avoid": []}

            @staticmethod
            def points(image):
                w, h = image.size
                return {"readable": True, "points": {"left_eye": (w * .45, h * .15), "right_eye": (w * .55, h * .15),
                                                     "nose": (w * .5, h * .18), "left_ear": (w * .4, h * .15), "right_ear": (w * .6, h * .15),
                                                     "left_shoulder": (w * .4, h * .27), "right_shoulder": (w * .6, h * .27)}}

            @staticmethod
            def pose(image):
                return {"readable": True, "bad": [], "map": image}

            @staticmethod
            def hands(image, prompt):
                return dict(HAND) if has_mark(image) else dict(CLEAN_HAND)
        return C

    def _painter(self, base_img, phase_img, mend_img):
        """土台の絵・工程の絵・直しの絵をそれぞれ決めて返す画家。描き重ね（base あり）は工程の絵を返す"""
        class P(Painter):
            def paint(self, prompt, seed, on_step=None, **kw):
                self.log.append(("paint", seed, self.steps, "base" in kw and kw["base"] is not None, kw.get("size")))
                if kw.get("base") is not None:
                    return phase_img.copy()
                return (base_img if "monochrome" not in prompt else phase_img).copy()

            def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
                self.log.append(("redraw", seed, kw.get("strength")))
                self.masks = getattr(self, "masks", []) + [mask]
                return mend_img.copy()
        return P()

    def _run(self, painter, checks):
        said = []
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(painter, "1girl, red scarf", 5, (64, 96), Path(d) / "k", say=said.append, checks=checks)
        return got, said

    def test_better_mends_complete_below_base(self):
        """直しが崩れを減らすケース: 土台（手の崩れ＋頼んだ物が無い、重さ 2）から磨き上げ、最後の絵の重さ 0 で完成になる。
        直しの描き直しは、囲みの中で手の印を消して頼んだ物を描く（囲みの外は phases が元に戻す）。手の囲みの直し 1 つで
        両方が直り、先に手が尽きた「描かれていない物」も、聞く前の測り直しで消えていれば止まらない"""
        painter = self._painter(self._img(mark=True), self._img(red=True, mark=True), self._img(red=True))
        got, said = self._run(painter, self._content_checks())
        self.assertEqual(got.get("base", {}).get("severity"), 2, got.get("base"))
        self.assertEqual(got.get("final_severity"), 0, got.get("base"))
        self.assertTrue(got["complete"], got["left"])
        self.assertEqual(got["left"], [])

    def test_worse_mends_do_not_complete(self):
        """直しが別の崩れを増やすケース: 手の印は消えるが、頼んだ物まで消える。工程ごとの検品は通っても、
        最後の絵の重さが土台より小さくなっていないので、完成にしない"""
        from PIL import Image, ImageDraw
        worse = Image.new("RGB", (64, 96), "white")
        d = ImageDraw.Draw(worse)
        d.rectangle([11, 15, 13, 17], fill=(0, 0, 0))   # 囲みの中にゴミ 2 つ（手の印でも頼んだ物でもない別の崩れ）
        d.rectangle([11, 24, 13, 26], fill=(0, 0, 0))
        painter = self._painter(self._img(red=True, mark=True), self._img(red=True, mark=True), worse)
        got, said = self._run(painter, self._content_checks())
        self.assertEqual(got.get("base", {}).get("severity"), 1, got.get("base"))
        self.assertGreaterEqual(got.get("final_severity") or 0, 1, got.get("base"))
        self.assertFalse(got["complete"])
        self.assertTrue(any("良くなっていない" in f for f in got["left"]), got["left"])

    def test_base_image_is_never_shown(self):
        """土台の絵は内側だけ。preview にも、工程の絵のファイルにも、最後の絵にもならない"""
        from PIL import Image
        base_img = Image.new("RGB", (64, 96), (255, 0, 255))

        class P(Painter):
            painted_base = False

            def paint(self, prompt, seed, on_step=None, **kw):
                self.log.append(("paint", seed, self.steps, "base" in kw and kw["base"] is not None, kw.get("size")))
                if kw.get("base") is not None:
                    return figure(kw.get("size") or (64, 96))
                if "monochrome" not in prompt:
                    self.painted_base = kw.get("on_preview") is None
                    return base_img.copy()
                return figure(kw.get("size") or (64, 96))
        painter = P()
        shown = []
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(painter, "1girl, red scarf", 5, (64, 96), Path(d) / "k",
                              checks=hand_only_checks(bad_times=0), on_preview=shown.append)
            files = sorted((Path(d) / "k").glob("*.png"))
            base_px = list(base_img.getdata())
            self.assertTrue(painter.painted_base)   # 土台は描かれた（そのとき preview は渡されていない）
            self.assertFalse(any(list(im.getdata()) == base_px for im in shown), "土台が preview に出た")
            self.assertFalse(any(list(Image.open(p).getdata()) == base_px for p in files), "土台が工程の絵として保存された")
        self.assertNotEqual(list(got["image"].getdata()), base_px)

    def test_color_starts_from_clean_lines(self):
        """線の段階にゴミが残ったまま色の工程に入らない。ゴミ消しは清書（線画の仕上げ）で済ませる"""
        def dusty(size=(64, 96)):
            im = sketch(size)
            from PIL import ImageDraw
            d = ImageDraw.Draw(im)
            for x, y in ((5, 5), (58, 10), (5, 90)):
                d.rectangle([x, y, x + 1, y + 1], fill=(0, 0, 0))
            return im

        class P(Painter):
            abilities = (True, False)   # 囲みの中だけを直せない。線画のゴミは直しの工程では消せない

            def paint(self, prompt, seed, on_step=None, **kw):
                self.log.append(("paint", seed, self.steps, "base" in kw and kw["base"] is not None, kw.get("size")))
                if kw.get("base") is not None:
                    return kw["base"].copy()
                return figure(kw.get("size") or (64, 96)) if "monochrome" not in prompt else dusty(kw.get("size") or (64, 96))
        said = []
        # 線の強弱付け（weight_lines）は別の試験で確かめる。ここでは「線画にゴミが残ったまま下塗りに来る」条件を作るため素通しにする
        # （偽の線画では、強弱付けが小さな断片を線に寄せてしまい、ゴミが残らない）
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}), \
                mock.patch.object(pt, "weight_lines", lambda im: (im, 0)):
            got = phases.draw(P(), "1girl, red scarf", 5, (64, 96), Path(d) / "k", say=said.append,
                              checks=hand_only_checks(bad_times=0))
            files = sorted((Path(d) / "k").glob("*.png"))
            from PIL import Image
            line_files = [p for p in files if "線画" in p.name and not p.name.startswith("layer")]
            self.assertTrue(line_files, [p.name for p in files])
            self.assertEqual(pt.dust(Image.open(line_files[-1]))["count"], 0)   # 清書で消えたので、線画の時点でゴミは無い
        self.assertEqual(pt.dust(got["image"])["count"], 0)   # 色の工程以降、ゴミは無い


class DegradationGuardTest(unittest.TestCase):
    """工程が進むほど絵が壊れた事故（検証 45696035067）の回帰試験。良い線画（ラフ画）が出たのに、
    アタリの直しで対比 35.9 → 12.8 に落ち、離れた物が 2 個 → 124 個に増え、仕上げのゴミ取りで
    平らな紙の塊が顔を覆った。原因は 3 つ: 構図の直し（全体の描き直し）に色と明るさの守りが無かったこと、
    確かめ直しの戻しが文の数だけを見て文に埋まった数（〜個）を見なかったこと、
    ゴミ取りの囲みが枠の円で広がり、塊そのものより何倍も広く消したこと"""

    def run_draw(self, painter, prompt, checks, said):
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(painter, prompt, 5, (64, 96), Path(d) / "k", say=said.append, checks=checks)
        return got

    # 位置ずれの 4 つの試験（0.1.96・0.1.99・0.1.113 で足した物）は、組み替えた精度優先の流れで確かめ直す。
    # 前は離れた物の枠の中を模型で描き直していた。今はアタリの手の表（欠片を消す・体へ寄せる）で直し、
    # 枠の中を描き直さず、アタリ全体も描き重ねない（利用者の決まり: アタリのずれは書き直さず切り貼りで直す）
    PIECE = (45, 40, 55, 50)       # 体（右の縁は x = 41）から 3 画素だけ離れた塊。detached が位置ずれと数える近さ
    PIECE_BOX = (45, 40, 56, 51)   # detached がその塊に返す枠
    PIECE_COLOR = (60, 60, 80)
    FALSE_REGIONS = [(48, 62, 57, 73), (49, 75, 58, 86)]   # 悪い直しのあとの絵でだけ言う、別の所の枠

    def piece_painter(self):
        from PIL import ImageDraw
        piece, color = self.PIECE, self.PIECE_COLOR

        class PiecePainter(Painter):
            """土台に体から離れた塊を描く模型。描き重ねは入力の絵をそのまま返し、囲みの中の描き直しは何も変えない"""

            def paint(self, prompt, seed, on_step=None, **kw):
                im = super().paint(prompt, seed, on_step=on_step, **kw)
                ImageDraw.Draw(im).rectangle(piece, fill=color)
                return im

            def refine(self, prompt, seed, image, strength=0.5, on_step=None, on_preview=None):
                self.log.append(("refine", seed, strength))
                return image.convert("RGB").copy()

            def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
                self.log.append(("redraw", seed, kw.get("strength")))
                self.masks = getattr(self, "masks", []) + [mask]
                return image.convert("RGB").copy()
        return PiecePainter()

    def piece_erased(self, image):
        """色の付いた土台の絵で、離れた塊が消されている（塊の真ん中が紙の色）"""
        im = image.convert("RGB")
        return max(im.getpixel((25, 60))) < 120 and min(im.getpixel((50, 45))) > 200

    def erase_piece_mask(self, image):
        """欠片を消す手（erase_bits）が、離れた塊そのものを欠片として消すようにする偽の囲み（塊が元の所にある間だけ）"""
        from PIL import Image, ImageDraw
        im = image.convert("RGB")
        if im.getpixel((54, 45)) != self.PIECE_COLOR:
            return None
        m = Image.new("L", im.size, 0)
        ImageDraw.Draw(m).rectangle(self.PIECE, fill=255)
        return m

    def pull_spy(self):
        real = pt.detached_pull
        calls = []

        def spy(image, boxes):
            calls.append([tuple(int(c) for c in b) for b in boxes])
            return real(image, boxes)
        return calls, spy

    @staticmethod
    def atari_mends(got, item="位置ずれ"):
        return [m for r in got["history"] if r["phase"] == "アタリ" for m in r.get("mends", []) if m.get("item") == item]

    def test_atari_detached_part_uses_the_reported_box(self):
        """アタリの位置ずれは、検品が言った枠（離れた塊の枠）の中の塊だけを体へ寄せる。枠の外の物は動かさず、
        アタリ全体も描き直さない。継ぎ目をなじませる描き直しも、塊の元の所と寄せた所のそばだけにする"""
        import numpy as np
        painter = self.piece_painter()
        calls, spy = self.pull_spy()
        with mock.patch.object(pt, "detached_pull", side_effect=spy):
            got = self.run_draw(painter, "1girl, red scarf", hand_only_checks(bad_times=0), [])
        attempts = self.atari_mends(got)
        self.assertTrue(attempts, got["history"])
        self.assertFalse(any(m.get("full") for m in attempts))
        self.assertTrue(calls)
        self.assertEqual(calls[0], [self.PIECE_BOX])   # 寄せる手に渡したのは、検品が言った枠そのもの
        pulled = [m for m in attempts if m.get("tool") == "pull_in" and m["changed"]]
        self.assertTrue(pulled, attempts)
        self.assertEqual(pulled[-1]["outside"], 0)
        x0, y0, x1, y1 = self.PIECE_BOX
        for m in getattr(painter, "masks", []):   # 模型に渡した囲みは、枠のそば（寄せた距離と継ぎ目の帯）の中だけ
            bx = m.getbbox()
            self.assertIsNotNone(bx)
            self.assertGreaterEqual(bx[0], x0 - 8)
            self.assertGreaterEqual(bx[1], y0 - 8)
            self.assertLessEqual(bx[2], x1 + 8)
            self.assertLessEqual(bx[3], y1 + 8)
            self.assertLessEqual(float((np.asarray(m.convert("L")) > 0).mean()), phases.GROW_MOST)
        # 種を替えた土台の描き直しはしない。白紙から描くのは土台の一発の絵の 1 回だけ
        self.assertEqual([x[1] for x in painter.log if x[0] == "paint" and not x[3]], [5], painter.log)

    def test_atari_retry_uses_regions_from_the_restored_image(self):
        """崩れを増やした手（欠片を消す手で、別の所に離れた物の枠が 2 つ出た）は採らずに直す前の絵へ戻し、
        次の手（体へ寄せる）は戻した絵で測った枠を使う。悪い直しのあとの絵で測った枠（別の所の 2 つ）を使わない"""
        from atelier.ai import phase_dirt
        painter = self.piece_painter()
        calls, spy = self.pull_spy()
        real_detached = pt.detached

        def detached(image):
            if self.piece_erased(image):
                return {"readable": True, "count": len(self.FALSE_REGIONS), "boxes": list(self.FALSE_REGIONS)}
            return real_detached(image)

        said = []
        with mock.patch.object(pt, "detached", side_effect=detached), \
                mock.patch.object(pt, "detached_erasure_mask", side_effect=self.erase_piece_mask), \
                mock.patch.object(pt, "detached_pull", side_effect=spy), \
                mock.patch.object(phase_dirt, "admit", side_effect=lambda before, after, **_: (after, [], {})):
            got = self.run_draw(painter, "1girl, red scarf", hand_only_checks(bad_times=0), said)
        self.assertTrue(any("位置ずれ" in msg and "直す前の絵に戻し" in msg for msg in said), said)
        attempts = self.atari_mends(got)
        erased = [m for m in attempts if m.get("tool") == "erase_bits"]
        self.assertTrue(erased and erased[0].get("reverted"), attempts)   # 崩れを増やした手は採らずに戻した
        self.assertTrue(calls, attempts)
        for boxes in calls:   # 次の手は、戻した絵で測った枠（元の塊の枠）だけを使う
            self.assertEqual(boxes, [self.PIECE_BOX])
            self.assertFalse(set(boxes) & set(self.FALSE_REGIONS))
        pulled = [m for m in attempts if m.get("tool") == "pull_in" and m["changed"]]
        self.assertTrue(pulled, attempts)
        self.assertEqual(pulled[-1]["outside"], 0)

    def test_resume_rechecks_against_the_image_before_the_mend(self):
        """直したあとの確かめ直しが時間切れで止まったら、その直しの工程に入ったときの土台（直す前の絵）を残して一時停止する。
        再開したら、直す前の絵で測った数と比べて確かめ直し、崩れを増やした直しを採らずに戻す
        （直したあとの絵を「直す前」として測り直さない）"""
        from atelier.ai import phase_dirt
        from atelier.files import pause_keep

        painter = self.piece_painter()
        real_detached = pt.detached
        failed = False

        def detached(image):
            nonlocal failed
            if self.piece_erased(image):
                if not failed:
                    failed = True
                    raise TimeoutError("recheck timed out")
                return {"readable": True, "count": len(self.FALSE_REGIONS), "boxes": list(self.FALSE_REGIONS)}
            return real_detached(image)

        with TemporaryDirectory() as d, mock.patch.object(pause_keep, "ROOT", Path(d) / "paused"), \
                mock.patch.object(pt, "detached", side_effect=detached), \
                mock.patch.object(pt, "detached_erasure_mask", side_effect=self.erase_piece_mask), \
                mock.patch.object(pt, "lines", return_value={"readable": True, "gap": 0.0}), \
                mock.patch.object(phase_dirt, "admit", side_effect=lambda before, after, **_: (after, [], {})):
            args = (painter, "1girl, red scarf", 5, (64, 96), Path(d) / "k")
            opts = {"checks": hand_only_checks(bad_times=0), "pause_key": "mend-recheck"}
            with self.assertRaises(pause_keep.Paused):
                phases.draw(*args, **opts)
            self.assertTrue(failed)
            got = phases.draw(*args, **opts, resume=True)

        erase_steps = [s for s in got["plan"] if s["kind"] == "mend" and s.get("item") == "位置ずれ"
                       and (s.get("how") or {}).get("tool") == "erase_bits" and s.get("distance")]
        self.assertTrue(erase_steps, got["plan"])
        step_ = erase_steps[-1]
        self.assertTrue(step_.get("reverted"), step_)
        # 直す前の数（元の塊 1 つ）と直したあとの数（別の所の 2 つ）を比べた。直したあとの絵を「直す前」として測っていない
        self.assertLess(step_["distance"][0], step_["distance"][1], step_)

    def test_atari_keeps_the_sketch_when_boxed_position_repairs_do_not_change_it(self):
        """離れた物の枠が言われても、どの手（欠片を消す・体へ寄せる）でも絵が変わらなければ、アタリの絵をそのまま残す。
        種を替えて土台から描き直さず、アタリ全体も描き重ねず、直らなかった崩れとして知らせて残す（完成にしない）"""
        class NoOpPainter(Painter):
            def refine(self, prompt, seed, image, strength=0.5, on_step=None, on_preview=None):
                self.log.append(("refine", seed, strength))
                return image.copy()

            def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
                self.log.append(("redraw", seed, kw.get("strength")))
                return image.copy()

        def run(boxes):
            painter = NoOpPainter()

            def detached(_image):
                return {"readable": True, "count": len(boxes), "boxes": list(boxes)}

            said = []
            with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}), \
                    mock.patch.object(pt, "detached", side_effect=detached):
                got = phases.draw(painter, "1girl, red scarf", 5, (64, 96), Path(d) / "k", say=said.append,
                                  checks=hand_only_checks(bad_times=0), ask=lambda *a: phases.GO_ON)
            return painter, got, said

        # 枠の中に離れた塊は無い（欠片を消す手も体へ寄せる手も、動かす物が無い）
        painter, got, said = run([(13, 25, 23, 35)])
        control, _got, _said = run([])   # 離れた物の無い同じ絵
        attempts = self.atari_mends(got)
        self.assertTrue(attempts)
        self.assertTrue(all(not m["changed"] for m in attempts), attempts)
        self.assertEqual({m.get("tool") for m in attempts}, {"erase_bits", "pull_in"})
        # 種を替えた土台の描き直しはしない（白紙から描くのは 1 回だけ）。直らない位置ずれのために、アタリ全体を描き重ねることもしない
        # （白紙からの描きと描き重ねは、離れた物の無い同じ絵を描いたときと同じ回数・同じ強さ。下描きの強さは直しの最初の強さと
        # 同じ値なので、強さでは見分けず回数で比べる）
        self.assertEqual([x[1] for x in painter.log if x[0] == "paint" and not x[3]], [5], painter.log)
        self.assertEqual([x for x in painter.log if x[0] in ("paint", "refine")],
                         [x for x in control.log if x[0] in ("paint", "refine")])
        self.assertTrue(any("「アタリ」の「位置ずれ」は" in m and "直りませんでした" in m for m in said), said)
        self.assertFalse(got["complete"])
        self.assertTrue(any("体から離れている物がある" in f for f in got["left"]), got["left"])

    def test_missing_thing_mend_does_not_take_washed_box(self):
        """アタリの描かれていない物の直し（土台の囲みの中の描き直し）が霞んだ囲みを返しても、採らない。
        前は構図の直しで絵全体を描き重ね、色と明るさの守り（keep_tone）だけで霞みを止めていた。今は絵全体を描き重ねず、
        囲みの中の描き直しに、塗りつぶしの見張りと門と色と明るさの守りを掛ける"""
        class WashPainter(Painter):
            def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
                from PIL import Image
                self.log.append(("redraw", seed, kw.get("strength")))
                return Image.blend(image.convert("RGB"), Image.new("RGB", image.size, (235, 235, 235)), 0.8)

        said = []
        painter = WashPainter()
        got = self.run_draw(painter, "1girl, red scarf", missing_item_checks(), said)
        mends = [m for r in got["history"] if r["phase"] == "アタリ" for m in r.get("mends", []) if m.get("item") == "描かれていない物"]
        self.assertTrue(mends, got["history"])
        self.assertTrue([x for x in painter.log if x[0] == "redraw"], painter.log)   # 囲みの中を描いた
        self.assertFalse([x for x in painter.log if x[0] == "refine" and x[2] in phases.MEND], painter.log)   # 絵全体を描き重ねない
        self.assertFalse([e for e in got["edits"] if e["item"] == "描かれていない物"], got["edits"])   # 霞んだ囲みは土台に入れない

    def test_detached_growth_is_reverted(self):
        """直しで体から離れた物が増えたら、離れた物の数（範囲までの距離）を見て、直す前の絵に戻す。
        前は文の数（いつも 1 本）だけを見ていたので、2 個 → 124 個に増えても戻らなかった。
        今は手の直しで位置ずれが悪くなったら、ほかの項目を悪くした直しとして採らない"""
        class BlobPainter(Painter):
            def __init__(self):
                super().__init__()
                self.n = 0

            def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
                self.log.append(("redraw", seed, kw.get("strength")))
                self.n += 1
                im = image.convert("RGB").copy()
                from PIL import ImageDraw
                box = ([16, 12, 20, 16], [12, 20, 17, 25], [16, 26, 20, 30])[self.n % 3]
                ImageDraw.Draw(im).rectangle(box, fill=(60, 60, 80))   # 手の囲みの中、体から離れた所に塊を 1 つ足す
                return im

        said = []
        got = self.run_draw(BlobPainter(), "1girl, red scarf", hand_only_checks(bad_times=10 ** 6), said)
        self.assertTrue(any("位置ずれ" in m and "戻します" in m for m in said), said)
        self.assertFalse([e for e in got["edits"] if e["item"] == "手"], got["edits"])   # 塊を増やした直しは土台に入れていない
        self.assertLessEqual(pt.detached(got["image"])["count"], 1, pt.detached(got["image"]))   # 塊が積み上がっていない

    def test_dust_mask_is_the_specks_themselves(self):
        """ゴミの囲みは塊そのものだけ。枠の円で広げると、細い線の欠片が集まった所（顔など）まで
        紙の色で消えて、平らな塊になる（実測: 影の絵で円の囲みは頭の 19% を覆った）"""
        import numpy as np
        from PIL import Image, ImageDraw
        im = Image.new("RGB", (256, 384), "white")
        d = ImageDraw.Draw(im)
        d.rectangle([100, 120, 160, 360], fill=(60, 60, 80))   # 主役
        d.ellipse([105, 20, 155, 90], fill=(250, 250, 250))    # 紙とほぼ同じ色の顔（線の欠片だけが塊になる）
        for j in range(8):   # 髪の線の欠片（細く短い線。塊の画素は少ないが、枠は塊より大きい）
            x = 112 + j * 5
            d.line([x, 30, x + 6, 40], fill=(30, 30, 30), width=1)
        got_dust = pt.dust(im)
        self.assertGreaterEqual(got_dust["count"], 6, got_dust)   # 検品は今までどおり欠片を見つける
        mask = pt.dust_mask(im)
        self.assertIsNotNone(mask)
        m = np.asarray(mask.convert("L")) > 0
        circles = np.asarray(phases._mask(im.size, [(b, "dust") for b in got_dust["boxes"]]).convert("L")) > 0
        self.assertLessEqual(int(m.sum()), int(circles.sum()) // 3)   # 円で広げていない
        self.assertFalse(bool((m & ~pt.silhouette(im)).any()))   # 囲みはゴミの画素だけ（紙の所は囲まない）
        arr = np.asarray(im.convert("RGB")).copy()
        arr[m] = pt.paper_color(im)
        self.assertEqual(pt.dust(Image.fromarray(arr.astype("uint8")))["count"], 0)   # この囲みで消せば検品が通る


class LayerBasePainter(Painter):
    """線画は白地に黒い帯、下塗りの描き重ねは薄い色の一色を返す画家。
    本物の模型で下塗りが線を薄くしたのと同じ壊れ方をさせる"""

    def paint(self, prompt, seed, on_step=None, **kw):
        self.log.append(("paint", seed, self.steps, "base" in kw and kw["base"] is not None, kw.get("size")))
        from PIL import Image, ImageDraw
        size = kw.get("size") or (64, 96)
        im = Image.new("RGB", size, "white")
        d = ImageDraw.Draw(im)
        d.rectangle([size[0] // 2 - 2, 0, size[0] // 2 + 2, size[1]], fill=(0, 0, 0))   # 線画の線
        return im

    def refine(self, prompt, seed, image, strength=0.5, on_step=None, on_preview=None):
        self.log.append(("refine", seed, strength))
        if strength in (phases.BASE_COLOR, phases.BASE_OVER):
            import numpy as np
            from PIL import Image
            w, h = image.size
            # 薄い色の下塗り: 地は右が明るい薄い暖色、主役の所ははっきりした色で塗る。
            # 前は全面を灰色（無彩色）の階調で塗っていたが、それでは検証 #44 で足した「主役のうち
            # 色の付いた所」の検品が「色が付いていない（0.0）」と判定してしまう。全面一様な塗りは
            # 四隅の色＝紙という共有の物差しでは地と主役を分けられず、主役が黒い線だけになって
            # その読みは正しい（灰色だけの下塗りは #44 の崩れそのもの）。検品の方が正しいので、
            # 画家の側で主役に色を塗る形にする。線を薄くする壊れ方（この画家の役目）は保つ
            r = np.tile(np.linspace(210, 238, w, dtype=np.uint8), (h, 1))
            g = np.tile(np.linspace(175, 203, w, dtype=np.uint8), (h, 1))
            b = np.tile(np.linspace(160, 188, w, dtype=np.uint8), (h, 1))
            out = np.stack([r, g, b], axis=2)
            out[:, w * 3 // 10:w * 7 // 10] = (214, 118, 118)   # 主役の色（線の帯を含む中央）
            if strength == phases.BASE_OVER:   # 線のある土台からの描き重ねは、土台の線を残す（本物の描き重ねと同じ）
                a = np.asarray(image.convert("RGB"))
                dark = a.mean(axis=2) < 80
                out[dark] = a[dark]
            return Image.fromarray(out)
        return image.copy()


class GreyPaperPainter(LayerBasePainter):
    """線画を灰色の紙（明るさ 165）に描き、下塗りの描き重ねは土台の紙が灰色なら
    灰色のまま返す画家。実機の検証 46030668432 で、灰色の紙の線画から描き重ねた
    下塗りに色がほとんど乗らなかったのと同じ壊れ方をさせる"""

    greyed = 0   # 紙を灰色にした描き重ねの数。0 のままだと、この画家は灰色の紙を作っておらず、試験が何も確かめない

    def refine(self, prompt, seed, image, strength=0.5, on_step=None, on_preview=None):
        # 線の工程（アタリの下描き・線画のペンなぞり）の描き重ねが、紙を灰色にする。線の工程の描き重ねは REFINE の強さで、
        # 色の工程（BASE_COLOR・BASE_OVER）とは強さが違う。模型に渡す言葉は工程によらず頼みの訳だけなので、言葉では見分けない
        if strength == phases.REFINE:
            import numpy as np
            from PIL import Image
            self.log.append(("refine", seed, strength))
            self.greyed += 1
            a = np.asarray(image.convert("RGB")).astype(np.float32) * (165.0 / 255.0)
            return Image.fromarray(a.astype("uint8"))
        if strength in (phases.BASE_COLOR, phases.BASE_OVER):
            import numpy as np
            from PIL import Image
            self.log.append(("refine", seed, strength))
            a = np.asarray(image.convert("RGB")).astype(np.float32)
            paper = float(np.percentile(a.mean(axis=2), 90))
            self.base_paper = paper
            if paper < 200:
                return image.convert("RGB").copy()   # 灰色の土台からは色が乗らない
            w, h = image.size
            out = np.zeros((h, w, 3), np.uint8)
            out[:] = (230, 150, 150)   # 薄い赤の下塗り
            if strength == phases.BASE_OVER:   # 線のある土台からの描き重ねは、土台の線を残す
                dark = a.mean(axis=2) < 80
                out[dark] = a[dark].astype(np.uint8)
            return Image.fromarray(out)
        return super().refine(prompt, seed, image, strength=strength, on_step=on_step, on_preview=on_preview)


class LayerTest(unittest.TestCase):
    """レイヤー管理: 線画をレイヤーに残し、清書して、色は別レイヤーに塗る"""

    def run_layered(self, prompt="1girl, manga, red scarf", painter=None):
        painter = painter if painter is not None else LayerBasePainter()
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(painter, prompt, 5, (64, 96), Path(d) / "k",
                              checks=hand_only_checks(bad_times=0))
            rows = {r["phase"]: r for r in got["phases"]}
            img = None
            if rows["下塗り"].get("image"):
                from PIL import Image
                img = Image.open(rows["下塗り"]["image"]).convert("RGB")
        return got, rows, img

    def test_base_color_does_not_bury_the_lines(self):
        """下塗りの色が線を埋めない。線画レイヤーを色の上に乗せるので、
        線の所は線画の黒が残り、線の無い所は塗った色が出る"""
        got, rows, img = self.run_layered()
        self.assertTrue(got["complete"])
        self.assertIsNotNone(img)
        self.assertLess(img.getpixel((32, 48))[0], 60, "線が色に埋もれている")   # 線の所
        self.assertGreater(img.getpixel((8, 48))[0], 180, "色が付いていない")   # 線の無い所

    def test_default_base_coat_does_not_burn_sketch_lines_into_color(self):
        from PIL import Image
        painter = LayerBasePainter()
        refine = painter.refine

        def flat_base(prompt, seed, image, strength=0.5, **kwargs):
            if strength == phases.BASE_OVER:
                return Image.new("RGB", image.size, (225, 175, 125))
            return refine(prompt, seed, image, strength=strength, **kwargs)

        with mock.patch.object(painter, "refine", flat_base):
            _got, rows, img = self.run_layered("1girl, red scarf", painter)
        self.assertIn("清書", rows["下塗り"]["numbers"]["layers"])
        self.assertEqual(img.getpixel((32, 48)), (225, 175, 125))

    def test_unreadable_final_comparison_marks_result_incomplete(self):
        C = hand_only_checks(bad_times=0)
        request = C.request
        calls = []

        def inspect(image, prompt):
            calls.append(image)
            return request(image, prompt)

        def run(check_request):
            # 最後の比較の検品を「何回目の呼び出しか」で選ぶ試験なので、同じ絵の結果の使い回し（phases.SAME_CHECKS）を切る。
            # 使い回すと、最後の比較は仕上げで読んだ同じ絵の結果を使い、偽の検品が呼ばれない（本物の模型では同じ絵は同じ結果）
            with TemporaryDirectory() as d, mock.patch.object(C, "request", side_effect=check_request), \
                    mock.patch.object(phases, "SAME_CHECKS", ()), \
                    mock.patch.object(pt, "lines", return_value={"readable": True, "gap": 0.0}):
                return phases.draw(LayerBasePainter(), "1girl, manga, red scarf", 5, (64, 96),
                                   Path(d) / "k", checks=C)

        baseline = run(inspect)
        self.assertTrue(baseline["complete"], baseline["left"])
        last = len(calls)
        calls.clear()

        def unreadable_final(image, prompt):
            result = inspect(image, prompt)
            return {"readable": False} if len(calls) == last else result

        got = run(unreadable_final)
        self.assertIsNone(got["final_severity"])
        self.assertFalse(got["complete"])
        self.assertFalse(got["checked"])

    def test_layers_are_recorded(self):
        """下塗りの記録に、残したレイヤー（アタリ・ラフ・線画・清書・下塗り）が出る。
        アタリは土台から起こした色分けガイドのレイヤー（atelier/ai/atari_guides.py）"""
        got, rows, img = self.run_layered()
        self.assertEqual(rows["下塗り"]["numbers"].get("layers"), ["アタリ", "ラフ", "線画", "清書", "下塗り"])

    def test_grey_paper_line_art_still_gets_color(self):
        """線画の紙が灰色でも、下塗りに色が乗り、線は残る（検証 46030668432 の不具合）"""
        painter = GreyPaperPainter()
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(painter, "1girl, red scarf", 5, (64, 96), Path(d) / "k",
                              checks=hand_only_checks(bad_times=0))
            rows = {r["phase"]: r for r in got["phases"]}
            self.assertGreater(painter.greyed, 0, "線の工程で灰色の紙を作っていない")
            self.assertGreaterEqual(painter.base_paper, 235, "描き重ねの土台の紙が灰色のまま")
            self.assertTrue(rows["下塗り"].get("image"), "下塗りの絵が線画から変わっていない")
            from PIL import Image
            img = Image.open(rows["下塗り"]["image"]).convert("RGB")
        r, g, b = img.getpixel((8, 48))
        self.assertGreater(r - g, 40, "線の無い所に色が乗っていない")
        self.assertLess(img.getpixel((32, 48))[0], 60, "線が色に埋もれている")
        self.assertEqual(rows["下塗り"]["words"], ["1girl, red scarf"], "模型に渡す言葉が変わった")

    def test_whiten_paper_keeps_white_and_color(self):
        """紙を白に戻すのは灰色の紙の線画だけ。白い紙の線画と色の絵は触らない"""
        from PIL import Image, ImageDraw
        im = Image.new("RGB", (64, 96), "white")
        ImageDraw.Draw(im).rectangle([30, 0, 34, 96], fill=(0, 0, 0))
        self.assertIs(pt.whiten_paper(im), im)
        scene = car_side_scene((64, 96))
        self.assertIs(pt.whiten_paper(scene), scene)
        grey = Image.new("RGB", (64, 96), (165, 165, 165))
        ImageDraw.Draw(grey).rectangle([30, 0, 34, 96], fill=(20, 20, 20))
        self.assertFalse(pt.line_like(grey))
        self.assertTrue(pt.line_like(pt.whiten_paper(grey)))

    def test_line_like_gate(self):
        """上に乗せてよいのは本物の線画だけ。色の付いた絵は線レイヤーにしない"""
        from PIL import Image, ImageDraw
        im = Image.new("RGB", (64, 96), "white")
        d = ImageDraw.Draw(im)
        d.rectangle([30, 0, 34, 96], fill=(0, 0, 0))
        self.assertTrue(pt.line_like(im))
        self.assertFalse(pt.line_like(car_side_scene((64, 96))))


class ThickColorPainter(Painter):
    """線画は細い線（5px の帯）。下塗りの描き重ねは、色と一緒に太い線（15px、2px ずれ）も
    描き直す画家。実モデルの描き重ね（img2img）は線も描き直すので、色の絵に線が入って
    いない前提（LayerBasePainter）は現実には崩れる"""

    def paint(self, prompt, seed, on_step=None, **kw):
        self.log.append(("paint", seed, self.steps, "base" in kw and kw["base"] is not None, kw.get("size")))
        from PIL import Image, ImageDraw
        size = kw.get("size") or (64, 96)
        im = Image.new("RGB", size, "white")
        d = ImageDraw.Draw(im)
        d.rectangle([size[0] // 2 - 2, 0, size[0] // 2 + 2, size[1]], fill=(0, 0, 0))   # 5px の線
        return im

    def refine(self, prompt, seed, image, strength=0.5, on_step=None, on_preview=None):
        self.log.append(("refine", seed, strength))
        if strength in (phases.BASE_COLOR, phases.BASE_OVER):
            import numpy as np
            from PIL import Image, ImageDraw
            w, h = image.size
            grad = np.tile(np.linspace(195, 230, w, dtype=np.uint8), (h, 1))   # 薄い色（右が明るい）
            im = Image.fromarray(np.stack([grad, grad, grad], axis=2))
            ImageDraw.Draw(im).rectangle([w // 2 - 5, 0, w // 2 + 9, h], fill=(30, 30, 30))   # 15px の太い線（2px ずれ）
            return im
        return image.copy()


class BaseLineRestoreTest(unittest.TestCase):
    """下塗りは色の絵の線をそのまま使い、清書の線を重ねない（清書はレイヤーに残す）。
    線レイヤーを乗算で乗せる合成は、色の絵自身の暗さを消せない。色の線が残ると
    線レイヤーの線と合わさった太さになり、下塗りの描く工程で線が太くなって
    壊れる（利用者の目撃、2026-11-27）"""

    def _dark_runs(self, img, y=48):
        import numpy as np
        row = np.asarray(img.convert("L"))[y]
        runs, start = [], None
        for x, v in enumerate(row < 100):
            if v and start is None:
                start = x
            if not v and start is not None:
                runs.append((start, x - start))
                start = None
        return runs

    def test_base_result_keeps_line_layer_width(self):
        painter = ThickColorPainter()
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(painter, "1girl, red scarf", 5, (64, 96), Path(d) / "k",
                              checks=hand_only_checks(bad_times=0))
            rows = {r["phase"]: r for r in got["phases"]}
            from PIL import Image
            img = Image.open(rows["下塗り"]["image"]).convert("RGB")
            line_img = Image.open(Path(d) / "k" / "layer-05-清書.png").convert("L")
            runs = self._dark_runs(img)
        # 下塗りは土台から描き重ねた色の絵をそのまま使い、清書の線を重ねない。清書を乗算すると、
        # 本物の絵では髪の塊・掌の粒・背景の破線が色の絵に焼き付いた（検証 46133315625）。
        # 色の絵の線（15px）が 1 本だけ残り、清書の線（5px、2px ずれ）と合わさった太さにならない
        self.assertEqual(runs, [(27, 15)], f"下塗りの結果に清書の線が重なっている: {runs}")
        self.assertLess(line_img.getpixel((32, 48)), 100, "清書のレイヤーが残っていない")


def blotchy_image(size):
    """平らな色の面に、8x8 の濃い斑点（でき物のような塊）を 6 個置いた絵"""
    from PIL import Image, ImageDraw
    im = Image.new("RGB", size, "white")
    d = ImageDraw.Draw(im)
    d.rectangle([16, 12, 48, 84], fill=(205, 175, 155))
    for (x, y) in ((20, 20), (36, 20), (20, 40), (36, 44), (20, 62), (36, 66)):
        d.rectangle([x, y, x + 7, y + 7], fill=(120, 60, 50))
    return im


def band_image(size, n_bands):
    """主役の矩形を n_bands 色の縦帯で塗った絵（色が散っている下塗りの再現）"""
    import colorsys
    from PIL import Image, ImageDraw
    im = Image.new("RGB", size, "white")
    d = ImageDraw.Draw(im)
    x0, y0, x1, y1 = (16, 14, 48, 82)
    step = (x1 - x0) / n_bands
    for i in range(n_bands):
        r, g, b = colorsys.hsv_to_rgb((i / n_bands) % 1.0, 0.45, 0.78 if i % 2 else 0.95)
        d.rectangle([x0 + i * step, y0, x0 + (i + 1) * step, y1],
                    fill=(int(r * 255), int(g * 255), int(b * 255)))
    return im


MANY_COLS = [8, 38, 58, 74, 88]
MANY_ROWS = [8, 48, 76, 100, 120]
MANY_A2 = (250, 184, 60)   # 一番大きいセルの色。A とは明るさの差 54（近い色を寄せる段の境の外と内）
MANY_A = (250, 130, 60)    # 土台の色の 1 つ（2 つのセルで使う）
MANY_A3 = (190, 160, 60)   # A の近くの色（X の破片を置いても斑点に数えない）
MANY_A4 = (222, 95, 25)    # A の近くの色（同じく）
MANY_X = (222, 130, 60)    # 下塗りで新しく出た色（A の近く。土台には無い）
MANY_CELLS = {(0, 0): MANY_A2, (1, 0): MANY_A3, (2, 0): (30, 40, 200), (3, 0): (30, 180, 90),
              (0, 1): (150, 30, 180), (1, 1): (40, 200, 200), (2, 1): (200, 30, 110), (3, 1): MANY_A4,
              (0, 2): (90, 60, 140), (1, 2): (120, 70, 30), (2, 2): MANY_A, (3, 2): (20, 120, 160),
              (0, 3): (180, 220, 90), (1, 3): (70, 30, 90), (2, 3): (15, 85, 20), (3, 3): MANY_A}


def _many_cell(key):
    cx, cy = key
    return (MANY_COLS[cx], MANY_ROWS[cy], MANY_COLS[cx + 1], MANY_ROWS[cy + 1])


def many_color_base_image(size):
    """土台: 15 色の格子（16 セル、A だけ 2 セル）。境には一番大きいセルの色で 2 画素の目地を引き、
    粒だけ増やして色数は増やさない"""
    from PIL import Image, ImageDraw
    im = Image.new("RGB", size, "white")
    d = ImageDraw.Draw(im)
    for key, c in MANY_CELLS.items():
        x0, y0, x1, y1 = _many_cell(key)
        d.rectangle([x0, y0, x1 - 1, y1 - 1], fill=c)
    for x in MANY_COLS[1:-1]:
        d.rectangle([x - 1, MANY_ROWS[0], x, MANY_ROWS[-1] - 1], fill=MANY_A2)
    for y in MANY_ROWS[1:-1]:
        d.rectangle([MANY_COLS[0], y - 1, MANY_COLS[-1] - 1, y], fill=MANY_A2)
    # 土台の質感（1 画素の点々）。一発の絵は初めから粒を持っているので、下塗りの粒消しは
    # 土台の粒までは消さない（grain_from は土台の粒で決まる）。点は一番大きいセルの色なので色数は増えない
    for key in MANY_CELLS:
        if key == (0, 0):
            continue
        x0, y0, x1, y1 = _many_cell(key)
        for yy in range(y0 + 2, y1 - 2, 4):
            for xx in range(x0 + 2, x1 - 2, 4):
                d.point((xx, yy), fill=MANY_A2)
    return im


def many_color_coat_image(size):
    """下塗り: 土台と同じ格子に、A・A3・A4 のセルの中へ X 色の破片 48 個と、A2 のセルの中へ A 色の破片 8 個を足した絵。
    返すのは (絵, A の破片の中心)。色数は土台 15 に対して 16（X の分だけ多い）。
    X は A・A3・A4 の近く（差 40 未満）なので、破片は斑点に数えず、粒にもならない"""
    from PIL import Image, ImageDraw
    im = Image.new("RGB", size, "white")
    d = ImageDraw.Draw(im)
    for key, c in MANY_CELLS.items():
        x0, y0, x1, y1 = _many_cell(key)
        d.rectangle([x0, y0, x1 - 1, y1 - 1], fill=c)

    def dots(key, col, xs, ys):
        x0, y0, _x1, _y1 = _many_cell(key)
        for oy in ys:
            for ox in xs:
                d.rectangle([x0 + ox, y0 + oy, x0 + ox + 2, y0 + oy + 2], fill=col)

    dots((2, 2), MANY_X, (1, 6, 11), (1, 6, 11, 16))          # A のセル: 12 個
    dots((3, 3), MANY_X, (1, 6, 10), (1, 6, 11, 16))          # A のセル: 12 個
    dots((1, 0), MANY_X, (1, 6, 11, 16), (1, 7, 13))          # A3 のセル: 12 個
    dots((3, 1), MANY_X, (1, 6, 10), (1, 7, 13, 19))          # A4 のセル: 12 個
    bx0, by0, _bx1, _by1 = _many_cell((0, 0))
    for oy in (4, 20):
        for ox in (3, 10, 17, 24):
            d.rectangle([bx0 + ox, by0 + oy, bx0 + ox + 2, by0 + oy + 2], fill=MANY_A)
    return im, (bx0 + 4, by0 + 5)


class ColoringPainter(Painter):
    """線画（白地に黒い帯）を返し、下塗りの描き重ね（strength == BASE_COLOR）だけ差し替える画家"""

    def paint(self, prompt, seed, on_step=None, **kw):
        self.log.append(("paint", seed, self.steps, "base" in kw and kw["base"] is not None, kw.get("size")))
        from PIL import Image, ImageDraw
        size = kw.get("size") or (64, 96)
        im = Image.new("RGB", size, "white")
        d = ImageDraw.Draw(im)
        d.rectangle([size[0] // 2 - 2, 0, size[0] // 2 + 2, size[1]], fill=(0, 0, 0))   # 線画の線
        return im

    def refine(self, prompt, seed, image, strength=0.5, on_step=None, on_preview=None):
        self.log.append(("refine", seed, strength))
        if strength in (phases.BASE_COLOR, phases.BASE_OVER):
            return self.base_color(image.size)
        return image.copy()

    def base_color(self, size):
        raise NotImplementedError

    def run(self):
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(self, "1girl, red scarf", 5, (64, 96), Path(d) / "k",
                              checks=hand_only_checks(bad_times=0))
            rows = {r["phase"]: r for r in got["phases"]}
        return got, rows


class ColoringDefectsTest(unittest.TestCase):
    """塗りの欠陥（利用者の再発報告、2026-11-27）: 斑点・塗り残し・色の差で諦めて未完成。
    検品には必ず、実際に効く直しがあること"""

    def test_blotches_are_flagged_and_removed(self):
        """下塗りの斑点は、粒の物差しでは測れなかった。平らにした絵と比べる検品で見つけ、
        周りの色で埋める直しで消える。目の光（紙に近い白）は斑点として消さない"""
        class P(ColoringPainter):
            def base_color(self, size):
                im = blotchy_image(size)
                from PIL import ImageDraw
                d = ImageDraw.Draw(im)
                r = 2
                for x in (size[0] * 0.45, size[0] * 0.55):   # 目の光（figure と同じ位置）
                    d.ellipse([x - r, size[1] * 0.15 - r, x + r, size[1] * 0.15 + r], fill=(255, 255, 255))
                return im
        got, rows = P().run()
        self.assertTrue(any("斑点" in f for f in rows["下塗り"].get("found", [])), rows["下塗り"].get("found"))
        self.assertEqual(pt.blotch_mask(got["image"])[1], 0)   # 斑点は消えている
        self.assertGreater(got["image"].getpixel((29, 14))[0], 240)   # 目の光は残っている

    def test_color_scatter_is_fixed_by_posterize_without_redraw(self):
        """色が散っている崩れの直しは、近い色を寄せる純粋な直しで、模型の描き直しを使わない（描き直すたびに色数が
        変わって戻され、未完成で終わっていた）。寄せるのは散った小さな欠片だけで、広い面は塗り替えない"""
        class P(ColoringPainter):
            def __init__(self):
                super().__init__()
                self.redraw_calls = 0

            def base_color(self, size):
                # 主役を 4x4 の格子で 16 色に塗る（色が散っている）。細い帯だと
                # 下塗りの線の始末（strip_own_lines）が暗い帯を線と見分ける話と混ざるので、面で塗る
                import colorsys
                from PIL import Image, ImageDraw
                im = Image.new("RGB", size, "white")
                d = ImageDraw.Draw(im)
                x0, y0, x1, y1 = (16, 14, 48, 82)
                for gy in range(4):
                    for gx in range(4):
                        r, g, b = colorsys.hsv_to_rgb((gy * 4 + gx) / 16.0, 0.45, 0.78 if (gx + gy) % 2 else 0.95)
                        d.rectangle([x0 + gx * (x1 - x0) / 4, y0 + gy * (y1 - y0) / 4,
                                     x0 + (gx + 1) * (x1 - x0) / 4, y0 + (gy + 1) * (y1 - y0) / 4],
                                    fill=(int(r * 255), int(g * 255), int(b * 255)))
                r = 2
                for x in (size[0] * 0.45, size[0] * 0.55):   # 目の光（ほかの工程の直しを呼ばないため）
                    d.ellipse([x - r, size[1] * 0.15 - r, x + r, size[1] * 0.15 + r], fill=(255, 255, 255))
                return im

            def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
                self.redraw_calls += 1
                return band_image(image.size, 20)   # 描き直すと色が増える画家
        painter = P()
        got, rows = painter.run()
        mends = [m for r in got["history"] for m in r.get("mends", []) if m.get("item") == "色の差"]
        # 色の差の直しは全部「色を寄せる」（純粋な操作）で、描き直しは 1 回も使われていない
        self.assertTrue(mends and all(m.get("mend") == "色を寄せる" for m in mends), mends)
        # 色を寄せるのは散った小さな欠片だけで、広い面（ここでは 16 色の格子の面）は塗り替えない。
        # 面を塗り替えて色数を減らすと、陰影が段になって絵を汚した（直しは必要な分だけにし、絵を壊さない）
        self.assertFalse(any(m.get("changed") for m in mends), mends)

    def test_posterize_mend_keeps_colors_the_base_already_has(self):
        """色の差の直し（色を寄せる）の目標は、検品の境（土台の色数と COLORS_MOST の大きい方）と同じにする。
        土台が初めから 15 色持っている絵で、直しが 14 色まで減らそうとすると、土台の色 A の小さな破片まで
        別の色（A2）に寄せてしまう。検品では崩れに数えていない色を、直しが変えてはいけない"""
        class P(ColoringPainter):
            def paint(self, prompt, seed, on_step=None, **kw):
                self.log.append(("paint", seed, self.steps, "base" in kw and kw["base"] is not None, kw.get("size")))
                return many_color_base_image(kw.get("size") or (96, 128))

            def base_color(self, size):
                return many_color_coat_image(size)[0]

        calls = []
        real_posterize = pt.posterize_base

        def recording_posterize(im, most):
            calls.append(most)
            return real_posterize(im, most)

        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}), \
                mock.patch.object(pt, "posterize_base", recording_posterize):
            got = phases.draw(P(), "1girl, red scarf", 5, (96, 128), Path(d) / "k",
                              checks=hand_only_checks(bad_times=0))
            rows = {r["phase"]: r for r in got["phases"]}
            self.assertTrue(any("色が散っている" in f for f in rows["下塗り"].get("found", [])), rows["下塗り"].get("found"))
        # 直しの目標は検品の境と同じ（土台の色数 15 と COLORS_MOST の大きい方）。
        # 境より小さい目標で寄せると、土台が初めから持っている色まで減らそうとして、絵の色を変える
        self.assertTrue(calls, "色を寄せる直しが呼ばれていません")
        self.assertEqual(calls[0], max(phases.COLORS_MOST, 15))

    def test_blotch_mend_keeps_blotches_the_base_already_had(self):
        """斑点の直しは、土台には無かった斑点だけを消す。土台が初めから持っている斑点は、
        検品でも崩れに数えていない（土台の分は差し引いて数える）ので、直しが消すと土台の質感まで消える"""
        class P(ColoringPainter):
            def paint(self, prompt, seed, on_step=None, **kw):
                self.log.append(("paint", seed, self.steps, "base" in kw and kw["base"] is not None, kw.get("size")))
                from PIL import Image, ImageDraw
                size = kw.get("size") or (64, 96)
                im = Image.new("RGB", size, "white")
                d = ImageDraw.Draw(im)
                d.rectangle([16, 12, 48, 84], fill=(205, 175, 155))
                for (x, y) in ((36, 44), (36, 66)):   # 土台からある斑点（目の光の近くは検品の輪が切れるので置かない）
                    d.rectangle([x, y, x + 7, y + 7], fill=(120, 60, 50))
                return im

            def base_color(self, size):
                from PIL import Image, ImageDraw
                im = Image.new("RGB", size, "white")
                d = ImageDraw.Draw(im)
                d.rectangle([16, 12, 48, 84], fill=(205, 175, 155))
                for (x, y) in ((36, 44), (36, 66), (20, 40)):   # 3 つ目が新しくできた斑点
                    d.rectangle([x, y, x + 7, y + 7], fill=(120, 60, 50))
                r = 2
                for x in (size[0] * 0.45, size[0] * 0.55):
                    d.ellipse([x - r, size[1] * 0.15 - r, x + r, size[1] * 0.15 + r], fill=(255, 255, 255))
                return im

        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(P(), "1girl, red scarf", 5, (64, 96), Path(d) / "k",
                              checks=hand_only_checks(bad_times=0))
            rows = {r["phase"]: r for r in got["phases"]}
            self.assertTrue(any("斑点" in f for f in rows["下塗り"].get("found", [])), rows["下塗り"].get("found"))
            mends = [m for r in got["history"] for m in r.get("mends", [])
                     if m.get("item") == "斑点" and m.get("changed")]
            self.assertTrue(mends, [m for r in got["history"] for m in r.get("mends", [])])   # 新しい斑点を消す直しは効いた
            from PIL import Image
            img = Image.open(mends[0]["image"]).convert("RGB")
            old_px = img.getpixel((40, 48))   # 土台からある斑点（36,44 の 8x8）の中心
            new_px = img.getpixel((24, 44))   # 新しくできた斑点（20,40 の 8x8）の中心
        self.assertEqual(old_px, (120, 60, 50))   # 土台からある斑点は残っている
        self.assertEqual(new_px, (205, 175, 155))   # 新しい斑点は周りの色で埋まった

    def test_uncolored_part_is_flagged_and_filled(self):
        """主役の輪郭の内側が紙のまま（塗り残し）は、今まで測る検品が無く、黙って通っていた。
        検品で見つけ、直しで埋まること"""
        class P(ColoringPainter):
            def paint(self, prompt, seed, on_step=None, **kw):
                self.log.append(("paint", seed, self.steps, "base" in kw and kw["base"] is not None, kw.get("size")))
                from PIL import Image, ImageDraw
                size = kw.get("size") or (64, 96)
                im = Image.new("RGB", size, "white")
                d = ImageDraw.Draw(im)
                # 土台は主役の中まで色が塗ってある絵（頼みの言葉そのままの絵）。塗り残しは、土台より紙のままの所が増えたときに数える
                d.rectangle([16, 12, 48, 84], fill=(205, 175, 155), outline=(0, 0, 0))   # 主役の輪郭（閉じている）
                d.rectangle([size[0] // 2 - 2, 0, size[0] // 2 + 2, size[1]], fill=(0, 0, 0))
                return im

            def base_color(self, size):
                from PIL import Image, ImageDraw
                im = Image.new("RGB", size, "white")
                d = ImageDraw.Draw(im)
                # 本物の描き重ねは輪郭の線も描く（下塗りは清書の線を重ねず、色の絵の線をそのまま使う）
                d.rectangle([16, 12, 48, 84], outline=(0, 0, 0))
                d.rectangle([17, 13, 47, 48], fill=(205, 175, 155))   # 上半分だけ。下半分は紙のまま
                r = 2
                for x in (size[0] * 0.45, size[0] * 0.55):
                    d.ellipse([x - r, size[1] * 0.15 - r, x + r, size[1] * 0.15 + r], fill=(255, 255, 255))
                return im

            def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
                from PIL import ImageDraw
                out = image.copy()
                ImageDraw.Draw(out).rectangle([18, 50, 46, 64], fill=(205, 175, 155))   # 下半分の途中までしか塗らない画家
                return out
        got, rows = P().run()
        self.assertTrue(any("塗り残し" in f for f in rows["下塗り"].get("found", [])), rows["下塗り"].get("found"))
        mends = [m for r in got["history"] for m in r.get("mends", []) if m.get("item") == "塗り残し"]
        self.assertTrue(any(m.get("mend") == "塗り残しを埋める" and m.get("changed") for m in mends), mends)   # 残りは埋める手で直った
        self.assertLessEqual(pt.coverage_mask(got["image"])[1], phases.COVERAGE_MOST)
        self.assertLess(got["image"].getpixel((24, 76))[0], 250)   # 下半分の一番下まで色が付いている

    def test_speck_scattering_redraw_is_rejected_and_cover_fills(self):
        """塗り残しの描き直しが斑点を散らかしたら採用しない。見張りで戻された直しは
        同じ手を繰り返さず、次の手（周りの色で埋める）に進んで、塗り残しは直る"""
        class P(ColoringPainter):
            def paint(self, prompt, seed, on_step=None, **kw):
                self.log.append(("paint", seed, self.steps, "base" in kw and kw["base"] is not None, kw.get("size")))
                from PIL import Image, ImageDraw
                size = kw.get("size") or (64, 96)
                im = Image.new("RGB", size, "white")
                d = ImageDraw.Draw(im)
                d.rectangle([16, 12, 48, 84], fill=(205, 175, 155), outline=(0, 0, 0))   # 土台は中まで色が塗ってある
                d.rectangle([size[0] // 2 - 2, 0, size[0] // 2 + 2, size[1]], fill=(0, 0, 0))
                return im

            def base_color(self, size):
                from PIL import Image, ImageDraw
                im = Image.new("RGB", size, "white")
                ImageDraw.Draw(im).rectangle([16, 12, 48, 84], outline=(0, 0, 0))   # 色の絵も輪郭の線を描く
                ImageDraw.Draw(im).rectangle([17, 13, 47, 48], fill=(205, 175, 155))
                return im

            def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
                from PIL import ImageDraw
                out = image.copy()
                d = ImageDraw.Draw(out)
                d.rectangle([18, 50, 46, 82], fill=(205, 175, 155))   # 塗り残しは塗る
                for x in (20, 26, 38, 44):   # しかし黒い斑点を散らかす
                    for y in range(54, 79, 6):
                        d.rectangle([x, y, x + 1, y + 1], fill=(0, 0, 0))
                return out
        got, rows = P().run()
        mends = [m for r in got["history"] for m in r.get("mends", []) if m.get("item") == "塗り残し"]
        self.assertTrue(mends, got["history"])
        self.assertFalse(mends[0].get("changed"), mends)   # 斑点を散らかした描き直しは採用されていない
        self.assertTrue(any(m.get("mend") == "塗り残しを埋める" and m.get("changed") for m in mends), mends)
        self.assertLessEqual(pt.coverage_mask(got["image"])[1], phases.COVERAGE_MOST)
        for x, y in ((20, 54), (26, 60), (38, 66), (44, 72)):   # 散らかった斑点の位置に黒は無い（影で影の側は 1 段暗くなるので、斑点の黒と分ける境は 100）
            self.assertGreater(got["image"].getpixel((x, y))[0], 100, (x, y))


class DetailAccumulationTest(unittest.TestCase):
    """ディテールの斑点は、1 回ごとの見張り（8 個）だけでは積み重なる。工程に入ったときの
    絵と比べる見張りで、工程全体の合計でも止める（利用者の目撃、2026-11-27: ディテールで斑）"""

    def test_detail_passes_do_not_accumulate_specks(self):
        class P(Painter):
            def __init__(self):
                super().__init__()
                self.detail_calls = 0
                self.before_detail = None
                self.in_detail = False

            def hear(self, line):
                # ディテールの描き重ねには質感の言葉が付かない（頼みの言葉だけ）ので、言葉ではなく工程の知らせで見分ける
                if line.startswith("工程 "):
                    self.in_detail = "「ディテール／描く」" in line

            def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
                # ディテールは読めた部位ごとに囲みの中を模型で描き込む（囲みの描き直し）
                if not self.in_detail:
                    return super().redraw(prompt, seed, image, mask, on_step=on_step, **kw)
                self.log.append(("redraw", seed, kw.get("strength")))
                self.detail_calls += 1
                if self.before_detail is None:
                    self.before_detail = image.copy()
                from PIL import ImageDraw
                out = image.copy()
                d = ImageDraw.Draw(out)
                x0 = 6 + (self.detail_calls - 1) * 8   # 呼ぶたびに別の場所へ、境目未満の斑点を足す
                for dx in range(5):
                    d.rectangle([x0 + dx, 88, x0 + dx + 1, 89], fill=(0, 0, 0))
                return out
        painter = P()
        from tests.test_pro_time_budget import figure_parts
        # 部位分けは偽物（本物は SegFormer）。部位分けが読めないとディテールは描き込む部位が無く、模型を呼ばない
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}), \
                mock.patch.object(pt, "parts", figure_parts), \
                mock.patch.object(pt, "shadows", lambda *_a, **_k: {"readable": True, "shade_minus_lit": 5}):
            got = phases.draw(painter, "1girl, red scarf", 5, (64, 96), Path(d) / "k",
                              checks=hand_only_checks(bad_times=0), say=painter.hear)
        self.assertGreaterEqual(painter.detail_calls, 1, painter.log)   # ディテールは描き足す（空の工程にしない）
        self.assertIsNotNone(painter.before_detail)
        specks = pt.new_specks(painter.before_detail, got["image"])
        self.assertEqual(specks, 0, f"ディテール工程で新しい斑点が {specks} 個残った")


class EraseThenDrawOrderTest(unittest.TestCase):
    """形を変える直しは、消してから描く（利用者の指摘、2026-11-27: アタリの修正が
    書いてから消す順番になっている）。前は手・足・顔だけが消してから描いていて、
    アタリの骨組み・線の途切れなどは古い線の上に描いていた（薄く残って二重になる）"""

    def test_form_mends_erase_before_drawing(self):
        class Rec(Painter):
            def __init__(self):
                super().__init__()
                self.cleans = []

            def redraw(self, words, seed, image, mask, strength=0.45, clean=False, **kw):
                self.cleans.append(clean)
                return super().redraw(words, seed, image, mask, strength=strength, clean=clean, **kw)

        painter = Rec()
        C, _seen = checks(True)
        with TemporaryDirectory() as d:
            got = phases.draw(painter, "1girl, red scarf", 5, (64, 96), Path(d) / "k", checks=C)
        atari = [m.get("item") for r in got["history"] if r["phase"] == "アタリ" for m in r.get("mends", []) if m.get("changed")]
        self.assertIn("骨組みの比", atari)   # アタリの形の直しが走った
        # アタリの形の直しは色の絵（土台）に掛ける。色の絵の囲みは先に消さない（囲みを丸ごと消して描くと、肌色の四角や
        # 白い塊のまま返った。engine.redraw_base）。消してから描くのは、線の絵の上の間違った線だけ
        self.assertTrue(painter.cleans)
        self.assertFalse(any(painter.cleans), f"色の絵の囲みを消してから描いた直しがある（clean の並び: {painter.cleans}）")


class LineIntegrityExitTest(unittest.TestCase):
    """後の工程が清書の線を埋めたら、その工程の出口で清書のレイヤーから戻す
    （利用者の指摘、2026-11-27: 先の工程に行ったら壊れてても修正に戻らない）"""
    # 線を守るのは線を強調する画風の頼みのときだけ（線は下絵。既定では色で消えてよい）なので、漫画の頼みで見る

    def test_lines_buried_by_a_later_mend_are_restored_at_phase_exit(self):
        class Bury(Painter):
            def redraw(self, words, seed, image, mask, strength=0.45, clean=False, **kw):
                out = super().redraw(words, seed, image, mask, strength=strength, clean=clean, **kw)
                from PIL import ImageDraw
                ImageDraw.Draw(out).rectangle([0, 40, out.width, 47], fill=(235, 235, 235))   # 帯の線を薄くして埋める
                return out

        painter = Bury()
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}), \
                mock.patch.object(pt, "shadows", lambda *_a, **_k: {"readable": True, "shade_minus_lit": 5}):
            got = phases.draw(painter, "1girl, manga, red scarf", 5, (64, 96), Path(d) / "k",
                              checks=hand_only_checks(bad_times=0))
            line_row = next(r for r in got["phases"] if r["phase"] == "線画")
            from PIL import Image
            line_img = Image.open(line_row["image"]).convert("RGB")
            mend_files = [m["image"] for r in got["history"] if r["phase"] == "影"
                          for m in r.get("mends", []) if m.get("image")]
            mend_imgs = [Image.open(p).convert("RGB") for p in mend_files]
        shadow_mends = [m for r in got["history"] if r["phase"] == "影" for m in r.get("mends", [])]
        self.assertTrue(shadow_mends)   # 影の直し（線を埋める描き直し）が走った
        import numpy as np
        dark_l = pt.luminance(line_img) < 80
        band = np.zeros_like(dark_l)
        band[40:48, :] = True
        ref = dark_l & band
        self.assertGreater(int(ref.sum()), 0)   # 帯の中に清書の線がある

        def missing_of(im):
            present = pt._dilate(pt.luminance(im) < 80, 1)
            return float((ref & ~present).sum()) / float(ref.sum())

        self.assertTrue(mend_imgs)
        buried = max(missing_of(im) for im in mend_imgs)
        self.assertGreater(buried, phases.LINE_LOSS_MOST,
                           "直しの絵で線が埋もれていない（このテストの前提が崩れている）")
        missing = missing_of(got["image"])
        self.assertLessEqual(missing, phases.LINE_LOSS_MOST,
                             f"影の出口で帯の線の {missing:.0%} が埋もれたまま")


    def test_line_integrity_covers_every_color_phase_exit(self):
        """線の完全性の確かめ（line_integrity）は、下塗りから仕上げまでの色の工程すべての出口で呼ぶ。
        ディテール（8）だけが集合から抜けていた。ディテールは頼みの言葉だけで絵を描き足す（detail_pass）ので、
        描き足しで線が埋もれていないかを出口で見張る。工程を足し引きしたときに出口の見張りが
        無言で欠ける形にしないため、呼び出しの集合をここで固定する（配線の試験。
        tests/test_phase_dirt.py の門の配線試験と同じ流儀）"""
        import re
        lines = Path(phases.__file__).read_text(encoding="utf-8").splitlines()
        covered = None
        for no, line in enumerate(lines):
            if line.strip() == "line_integrity(i, row)":
                for back in lines[max(0, no - 6):no]:
                    m = re.search(r"if i in \(([0-9, ]+)\)", back)
                    if m:
                        covered = {int(x) for x in m.group(1).split(",")}
                break
        self.assertIsNotNone(covered, "finish_phase の line_integrity 呼び出しが見つからない")
        self.assertEqual(covered, {4, 5, 6, 7, 8, 9},
                         f"線の完全性を見る工程の集合が、下塗り〜仕上げの全部になっていない: {sorted(covered)}")


class CompareSeverityTest(unittest.TestCase):
    """土台と比べる重さ: ゴミの個数で完成が決まらないこと"""

    def test_dust_count_does_not_dominate(self):
        """ゴミの文は個数を数えず 1 件。線の欠片まで数える検品なので、個数で比べると
        絵の良し悪しではなくゴミの数だけで「良くなっていない」が決まってしまう"""
        self.assertEqual(phases._compare_severity(["ゴミがある（758 個）"]), 1.0)
        self.assertEqual(phases._compare_severity(["ゴミがある（758 個）", "描かれていない: waving"]),
                         phases._compare_severity(["描かれていない: waving"]) + 1.0)

    def test_other_counts_still_count(self):
        """離れた物の数のような、増えると悪くなる数は今までどおり数える"""
        self.assertGreater(phases._compare_severity(["体から離れている物がある（124 個）"]),
                           phases._compare_severity(["体から離れている物がある（2 個）"]))
        self.assertEqual(phases._compare_severity(["描かれていない: waving"]),
                         phases._severity(["描かれていない: waving"]))


class EraseFillTest(unittest.TestCase):
    """消すは塗りつぶしではない: 周りの色合いを流し込む"""

    def test_fill_matches_local_tone_not_corner_color(self):
        """横の階調（左 100 → 右 200）の真ん中のゴミを消すと、消した所は
        その場所の色合い（約 150）になる。四隅の色（紙の色）で平らに塗らない"""
        import numpy as np
        from PIL import Image
        w, h = 64, 64
        grad = np.tile(np.linspace(100, 200, w, dtype=np.uint8), (h, 1))
        im = Image.fromarray(np.stack([grad, grad, grad], axis=2))
        arr = np.asarray(im).copy()
        arr[30:34, 30:34] = 0   # ゴミ
        im = Image.fromarray(arr)
        mask = Image.new("L", (w, h), 0)
        ma = np.asarray(mask).copy()
        ma[30:34, 30:34] = 255
        mask = Image.fromarray(ma)
        out = pt.erase_fill(im, mask)
        center = out.getpixel((32, 32))[0]
        self.assertLess(abs(center - 150), 20, f"消した所がその場所の色合いになっていない: {center}")
        self.assertEqual(out.getpixel((5, 5)), im.getpixel((5, 5)))   # 囲みの外は変えない

    def test_fill_does_not_blend_colors(self):
        """左が赤・右が青の境目を消しても、紫（混ざった色）はできない。一番近い外の色を
        そのまま写すから。平均で広げると色が混ざって滲む（利用者の指摘: 滲ませてる・下手な消しゴム）"""
        import numpy as np
        from PIL import Image
        w, h = 64, 64
        arr = np.zeros((h, w, 3), np.uint8)
        arr[:, :32] = (200, 30, 30)
        arr[:, 32:] = (30, 30, 200)
        im = Image.fromarray(arr)
        ma = np.zeros((h, w), np.uint8)
        ma[28:36, 28:36] = 255   # 境目にかかる囲み
        out = np.asarray(pt.erase_fill(im, Image.fromarray(ma)))
        hole = out[28:36, 28:36].reshape(-1, 3)
        blended = ((hole[:, 0] > 80) & (hole[:, 2] > 80)).sum()
        self.assertEqual(int(blended), 0, "消した所に、混ざった色（紫）ができている")
        self.assertTrue((hole[:, 0] == 200).any() and (hole[:, 2] == 200).any())   # 両側の色が写っている

    def test_layer_files_are_saved(self):
        """レイヤーはファイルにも残る（線画レイヤーには線だけ、下塗りレイヤーは土台から描き重ねた色の絵そのもの）。
        あとから見て、線画が残っていることを確かめられるようにする"""
        painter = LayerBasePainter()
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(painter, "1girl, red scarf", 5, (64, 96), Path(d) / "k",
                              checks=hand_only_checks(bad_times=0))
            from PIL import Image
            line = Image.open(Path(d) / "k" / "layer-05-線画.png").convert("RGB")
            color = Image.open(Path(d) / "k" / "layer-05-下塗り.png").convert("RGB")
        self.assertLess(line.getpixel((32, 48))[0], 60)      # 線画レイヤーの線は黒いまま
        self.assertGreater(color.getpixel((8, 48))[0], 180)   # 下塗りレイヤーは色の絵（線の無い所に色がある）


class LineStagesTest(unittest.TestCase):
    """線の段階: ラフ（鉛筆でさっと）→線画（ペンで描く）→清書（強弱とゴミ消し）"""

    def test_line_stages_keep_request_words_and_pen_pass(self):
        class P(Painter):
            def refine(self, prompt, seed, image, strength=0.5, on_step=None, on_preview=None):
                self.log.append(("refine", seed, strength))
                return image.copy()
        painter = P()
        C = hand_only_checks(bad_times=0)
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(painter, "1girl, red scarf", 5, (64, 96), Path(d) / "k", checks=C)
        rows = {r["phase"]: r for r in got["phases"]}
        # ラフ画は頼みの言葉そのままで土台を描き、ラフはその絵から抜く（頼んでいない言葉を足さない）
        self.assertEqual(rows["ラフ画"]["words"], ["1girl, red scarf"])
        # アタリと線画にも、画材の言葉や white background を足さない（頼んでいない言葉を足さない）。
        # ラフ=鉛筆、線画=ペンの見た目は画素の処理で作り、道具は記録の brush に残す
        self.assertTrue(rows["アタリ"]["words"])
        self.assertTrue(rows["線画"]["words"])
        self.assertEqual(set(rows["アタリ"]["words"]) | set(rows["線画"]["words"]), {"1girl, red scarf"})
        self.assertEqual(rows["アタリ"]["numbers"].get("brush"), "pencil")   # ラフ（アタリ）は鉛筆
        self.assertEqual(rows["線画"]["numbers"].get("brush"), "pen")        # 線画はペン
        # ペンなぞりは描き重ね（refine）でする。下描きの描き重ねと合わせて 2 回
        self.assertEqual(sum(1 for x in painter.log if x[0] == "refine" and x[2] == phases.REFINE), 2, painter.log)

    def test_pen_pass_must_not_fade_the_lines(self):
        """ペンなぞりの描き重ねが線を薄くしたら、土台の線の暗さを乗せて戻す。
        色と明るさの見張り（暗い所の下位 5%）は細い線の薄れを見逃す
        （検証 45696035067 で、線画の濃い線が 3.2% → 0.5% に落ちても異常なしだった）"""
        import numpy as np
        from PIL import Image

        class FadingPainter(Painter):
            last = ""   # 直前の知らせ（模型に渡す言葉の知らせは除く）。ペンなぞりの描き重ねは「ラフをペンでなぞって」の知らせのすぐ後に来る
            faded = 0   # 線を薄くした描き重ねの数。ペンなぞりを見分けられずに 0 のままだと、この試験は何も確かめない

            def refine(self, prompt, seed, image, strength=0.5, on_step=None, on_preview=None):
                self.log.append(("refine", seed, strength))
                # 模型に渡す言葉は工程によらず頼みの訳だけなので、ペンなぞりは言葉ではなく直前の知らせで見分ける
                if not self.last.startswith("ラフをペンでなぞって"):
                    return image.copy()
                self.faded += 1
                a = np.asarray(image.convert("RGB")).astype(int)
                lum = a.mean(axis=2)
                a[lum < 150] = (190, 190, 190)   # 線だけを薄い灰色にする（模型の描き重ねで線が霞む崩れ）
                return Image.fromarray(a.astype("uint8"))

        painter = FadingPainter()
        C = hand_only_checks(bad_times=0)

        def say(m):
            if not m.startswith(phases.WORDS_NOTE):
                painter.last = m
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(painter, "1girl, red scarf", 5, (64, 96), Path(d) / "k", say=say, checks=C)
            rows = {r["phase"]: r for r in got["phases"]}
            # アタリの描き重ねは絵を変えない偽物なので、線の土台はラフ画の絵で比べる。
            # ラフは鉛筆の薄さ（明るさ 100 前後）なので、線の画素は明るさ 150 未満で数える
            rough_lines = float((pt.luminance(Image.open(rows["ラフ画"]["image"])) < 150).mean())
            ink_lines = pt.ink_share(Image.open(rows["線画"]["image"]))
        self.assertEqual(painter.faded, 1)   # ペンなぞりの描き重ねで線が霞んだ
        self.assertGreater(rough_lines, 0.02)
        self.assertGreaterEqual(ink_lines, rough_lines * 0.6)   # 霞んだ線も、ペンの濃さ（明るさ 80 未満）に戻っている


class PhaseBrushTest(unittest.TestCase):
    """工程ごとの道具: 指定が無ければラフ=鉛筆、線画=ペン、清書=Gペン。
    頼みに画材の指定（鉛筆の画像など）があれば、その画材が清書の既定（Gペン）にも勝つ
    （利用者の指示、2026-11-27 22:13: 見ただけでどの工程か分かるようにする）"""

    class BrushPainter(Painter):
        """模型に渡した言葉を全部記録する画家。描き重ねは絵を変えない写しを返す"""
        def __init__(self):
            super().__init__()
            self.prompts = []

        def paint(self, prompt, seed, on_step=None, **kw):
            self.prompts.append(prompt)
            return super().paint(prompt, seed, on_step=on_step, **kw)

        def refine(self, prompt, seed, image, strength=0.5, on_step=None, on_preview=None):
            self.prompts.append(prompt)
            self.log.append(("refine", seed, strength))
            return image.copy()

    def run_draw(self, prompt, painter=None):
        painter = painter or self.BrushPainter()
        C = hand_only_checks(bad_times=0)
        calls = {"weight": 0}
        orig = pt.weight_lines

        def spy(im, r=None):
            calls["weight"] += 1
            return orig(im, r=r)
        # 線の強弱は外の輪郭の強さが足りないときだけ付ける（F61）。偽の絵の輪郭は太いので、足りない絵として流す
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}), \
                mock.patch.object(pt, "weight_lines", spy), mock.patch.object(pt, "outline_weight", lambda _im: 0.0):
            got = phases.draw(painter, prompt, 5, (64, 96), Path(d) / "k", checks=C)
        return got, painter, calls

    def test_request_medium_parsing(self):
        self.assertEqual(phases.request_medium("鉛筆の画像"), "pencil")
        self.assertEqual(phases.request_medium("1girl, pencil sketch"), "pencil")
        self.assertEqual(phases.request_medium("Gペンで描いた線画"), "gpen")   # 「ペン」より先に見る
        self.assertEqual(phases.request_medium("水彩の風景"), "watercolor")
        self.assertEqual(phases.request_medium("ペン画"), "pen")
        self.assertIsNone(phases.request_medium("1girl, red scarf"))
        self.assertIsNone(phases.request_medium("open the door"))   # 'pen' の部分一致で拾わない

    def test_default_brushes_per_phase(self):
        got, painter, calls = self.run_draw("1girl, red scarf")
        rows = {r["phase"]: r for r in got["phases"]}
        self.assertEqual(rows["ラフ画"]["numbers"].get("brush"), "pencil")   # ラフは鉛筆
        self.assertEqual(rows["アタリ"]["numbers"].get("brush"), "pencil")       # アタリもラフの続き（鉛筆）
        self.assertEqual(rows["線画"]["numbers"].get("brush"), "pen")            # 線画はペンでなぞる
        self.assertEqual(rows["線画"]["numbers"].get("clean_brush"), "gpen")     # 清書は Gペン
        self.assertGreaterEqual(calls["weight"], 1)   # 清書（Gペン）は線の強弱を付ける

    def test_line_finish_uses_gpen_brush_without_gpen_words(self):
        """線の仕上げは清書の続き。記録の画材は gpen で、模型への言葉は頼みの訳だけ（Gペンの言葉も white background も足さない）"""
        painter = self.BrushPainter()
        C, _seen = checks(False)
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(painter, "1girl, red scarf, 線画", 5, (64, 96), Path(d) / "k", checks=C, confirm=None)
        rows = {r["phase"]: r for r in got["phases"]}
        self.assertTrue(rows["線の仕上げ"]["words"])
        self.assertEqual(set(rows["線の仕上げ"]["words"]), {"1girl, red scarf, 線画"})
        self.assertFalse(any("G-pen" in p or "white background" in p for p in painter.prompts), painter.prompts)
        self.assertEqual(rows["線の仕上げ"]["numbers"].get("brush"), "gpen")

    def test_pencil_request_overrides_gpen_at_clean(self):
        """鉛筆の指定がある頼みでは、清書も鉛筆のまま。Gペンの強弱付けは掛けない"""
        got, painter, calls = self.run_draw("1girl, red scarf, 鉛筆の絵")
        rows = {r["phase"]: r for r in got["phases"]}
        self.assertEqual(rows["ラフ画"]["numbers"].get("brush"), "pencil")
        self.assertEqual(rows["線画"]["numbers"].get("brush"), "pencil")
        self.assertEqual(rows["線画"]["numbers"].get("clean_brush"), "pencil")   # 清書が Gペンに化けない
        self.assertEqual(calls["weight"], 0)   # 鉛筆の線に、Gペンの線の強弱付けをしない
        self.assertFalse(any("G-pen" in p for p in painter.prompts), painter.prompts)


class CarriedFlawGuardTest(unittest.TestCase):
    """持ち越した崩れは、その項目を実際に測った工程の確かめでだけ外す。
    項目名だけが工程の並びにあって検品が測っていない場合は、消えたことにしない"""

    def test_uncovered_phase_does_not_clear_carried_flaw(self):
        from atelier.ai import phase_plan
        patched = [list(x) for x in phase_plan.PHASE_ITEMS]
        patched[4] = patched[4] + ["位置ずれ"]   # 下塗りの並びに位置ずれを足す（が、下塗りの検品は離れた物を測らない）
        painter = DetachedPainter()
        C, _seen = checks(False)
        # 離れた物がずっと残る絵（アタリで直しても消えない）にする。アタリは囲みの描き直しで直らない離れた物を切り貼りで体のそばへ
        # 寄せて直すので、寄せる道具が何も見つけない（枠に合う塊が無い）形にして、アタリから持ち越す崩れを作る
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}), \
                mock.patch.object(pt, "detached_pull", lambda _im, _boxes: []), \
                mock.patch.object(phase_plan, "PHASE_ITEMS", patched):
            got = phases.draw(painter, "1girl, red scarf", 5, (64, 96), Path(d) / "k", checks=C)
        self.assertFalse(got["complete"])
        self.assertTrue(any("離れている" in f for f in got["left"]), got["left"])


class BaseThumbTest(unittest.TestCase):
    """土台の絵は通常の見せ方では出さない。デバッグモードで薄く重ねて見るためだけに、
    専用の渡し口（on_base）で窓へ渡す。preview（見せる絵の通り道）には流さないし、
    工程の絵にも混ぜない。前は印を付けて preview に流していて、受け側が見落とすと
    土台がそのまま画面に出た（0.1.28）"""

    def test_base_is_handed_to_the_window_with_its_tag_only(self):
        shown, bases = [], []
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            phases.draw(Painter(), "1girl, red scarf", 5, (64, 96), Path(d) / "k",
                        checks=hand_only_checks(bad_times=0), on_preview=shown.append, on_base=bases.append)
        self.assertEqual(len(bases), 1, [im.size for im in bases])   # 窓へは専用の渡し口で 1 回だけ
        self.assertEqual(bases[0].size, (64, 96))
        self.assertNotIn(phases.PHASE_TAG, bases[0].info)   # 工程の絵として扱わせない
        # 土台そのものが preview に出ていないことは、土台だけ別の色で描く
        # BrushUpBaseTest.test_base_image_is_never_shown が画素で確かめている
        self.assertFalse(any(phases.BASE_TAG in getattr(im, "info", {}) for im in shown), "土台が印付きで preview に出た")


class FlatMendTest(unittest.TestCase):
    """直しの描き直しが囲みの中を平らに塗りつぶしたら、採用しない。
    形を無くせば検品の崩れは消えるが、それは直したのではない（利用者の指摘）"""

    def test_flat_redraw_is_not_adopted(self):
        from PIL import Image

        class FlatPainter(Painter):
            def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
                self.log.append(("redraw", seed, kw.get("strength")))
                return Image.new("RGB", image.size, (200, 200, 200))   # 平らな塗りつぶしを返す

        said = []
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(FlatPainter(), "1girl, red scarf", 5, (64, 96), Path(d) / "k",
                              say=said.append, checks=hand_only_checks(bad_times=10 ** 6))
        self.assertTrue(any("塗りつぶしたので、採用しません" in s for s in said), said[-8:])
        self.assertFalse(got["complete"])
        self.assertTrue(any("手" in l for l in got["left"]), got["left"])   # 塗りつぶして「直った」ことにはならない


class WeightLinesScopeTest(unittest.TestCase):
    """線の強弱の検品を通る線（正常な線画）は、太らせる加工を掛けない。
    太らせるのは「線の強弱が無い」と検品で出たときだけの直し。清書（clean_lines）は
    検品を見ずに毎回掛けていたので、検品を通る線まで狙いの太さ（2r+3）に
    膨らまされ、正常な線画が太くなって壊れた（利用者の指摘、2026-11-27）"""

    def _passing_lines(self):
        from PIL import Image, ImageDraw
        im = Image.new("RGB", (64, 96), "white")
        dr = ImageDraw.Draw(im)
        dr.ellipse([24, 5, 40, 24], outline="black", width=2)      # 頭の輪郭
        dr.rectangle([22, 24, 42, 91], outline="black", width=2)   # 体の輪郭
        return im

    def test_passing_lines_are_left_alone(self):
        import numpy as np
        im = self._passing_lines()
        self.assertGreaterEqual(pt.lines(im)["weight"], pt.LINE_WEIGHT_LEAST)   # 検品を通る線
        out, hit = pt.weight_lines(im)
        self.assertEqual(hit, 0)
        self.assertTrue((np.asarray(im) == np.asarray(out)).all())   # 1 画素も変えない

    def test_weak_lines_still_get_strength(self):
        sk = sketch((128, 192))
        self.assertLess(pt.lines(sk)["weight"], pt.LINE_WEIGHT_LEAST)   # 検品で「線の強弱が無い」側
        out, hit = pt.weight_lines(sk)
        self.assertGreater(hit, 0)
        self.assertGreater(pt.lines(out)["weight"], pt.lines(sk)["weight"])


    def test_speckled_rough_is_not_turned_into_dashes(self):
        """紙の目やハッチングの粒が散った鉛筆のラフに線の強弱を掛けても、粒を暗くして
        太らせない。粒を太らせると線が破線に崩れ、次の工程がその破線をなぞって固まる
        （検証 46030668432 のアタリでは、細かい暗い塊が 798 から 2476 に増えていた）"""
        import numpy as np
        from PIL import Image
        from scipy import ndimage
        sk = np.asarray(sketch((256, 384))).copy()
        rng = np.random.default_rng(0)
        lum = sk.mean(axis=2)
        # 人物の内外に、鉛筆の粒のような 1 画素の灰色の点を散らす（それだけでは線の暗さに届かない）
        spots = (rng.random(lum.shape) < 0.08) & (lum > 200)
        sk[spots] = 150
        im = Image.fromarray(sk)

        def small_dark(img):
            d = np.asarray(img.convert("L")) < 100
            lab, n = ndimage.label(d, np.ones((3, 3), bool))
            return n

        out, _ = pt.weight_lines(im)
        self.assertLessEqual(small_dark(out), small_dark(im))

class WeightLinesWidthEstimateTest(unittest.TestCase):
    """線の強弱（太らせる）を何度重ねても、線が際限なく太くならない。
    太さの見積もりが浅いと、処理のたびに太り続けて極太になる（利用者の指摘）"""

    def test_repeated_weight_lines_converge(self):
        import numpy as np
        im = sketch((64, 96))   # 線の強弱が無い側の線（weight < LINE_WEIGHT_LEAST）。太らせる対象はこちら

        def ink(img):
            return int((np.asarray(img.convert("L")) < 100).sum())

        base = ink(im)
        out1, _ = pt.weight_lines(im)
        out2, _ = pt.weight_lines(out1)
        out3, _ = pt.weight_lines(out2)
        self.assertGreater(ink(out1), base)                 # 強弱は付く
        self.assertLessEqual(ink(out3), ink(out1) * 1.3)    # 重ねても太り続けない


class MendResponsibilityTest(unittest.TestCase):
    """直しが別の所を壊したら、それは新しい仕事ではなく、その直しの失敗。
    直す前の絵に戻し、壊した項目の崩れは残りに出さない（利用者の指摘:
    塗りつぶして見えなくすることで修正箇所を減らそうとするな。そもそも壊すな）"""

    def test_mend_that_breaks_another_item_is_reverted(self):
        from PIL import ImageDraw

        class FragmentPainter(Painter):
            def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
                self.log.append(("redraw", seed, kw.get("strength")))
                self.masks = getattr(self, "masks", []) + [mask]
                fixed = image.convert("RGB").copy()
                ImageDraw.Draw(fixed).rectangle([16, 12, 20, 16], fill=(200, 30, 30))
                return fixed   # 手の囲みの中に、体から離れた欠片ができる絵を返す（手の崩れは直らない）

        seen = {"hands": 0}

        class C:
            @staticmethod
            def request(image, prompt):
                return {"readable": True, "missing": [], "extra": [], "people": [], "body": []}

            @staticmethod
            def body(image, prompt, tags=None):
                return {"readable": True, "bad": [], "avoid": []}

            @staticmethod
            def points(image):
                w, h = image.size
                return {"readable": True, "points": {"left_eye": (w * .45, h * .15), "right_eye": (w * .55, h * .15),
                        "nose": (w * .5, h * .18), "left_ear": (w * .4, h * .15),
                        "left_shoulder": (w * .4, h * .27), "right_shoulder": (w * .6, h * .27)}}

            @staticmethod
            def pose(image):
                return {"readable": True, "bad": [], "map": image}

            @staticmethod
            def hands(image, prompt):
                seen["hands"] += 1
                return dict(HAND)   # 土台の計測からずっと手が崩れている（直しは別の所を壊すので直らない）。
                # 土台の計測が清いと、アタリの確かめは土台と同じ構図の間その計測を使い回すので、
                # アタリで直す崩れは土台の計測から出しておく

        said = []
        with TemporaryDirectory() as d:
            got = phases.draw(FragmentPainter(), "1girl, red scarf", 5, (64, 96), Path(d) / "k", say=said.append, checks=C)
        self.assertTrue(any("が悪くなったので、直す前の絵に戻します" in s for s in said), said[-8:])   # 責任の判定で戻した
        self.assertFalse(any("位置ずれ" in l for l in got["left"]), got["left"])   # 壊した分は、新しい修正箇所として残らない
        self.assertTrue(any("手" in l for l in got["left"]), got["left"])          # 直せなかった手は、正直に残る


class AtariBestOfTest(unittest.TestCase):
    """アタリの下描きは、直し終えたラフに 1 回だけ描き重ねる。候補を何枚も描いて崩れの少ない方を選ばない
    （候補を描かせて選ぶのはくじ引きで、決めた描き方に反する。前は 2 枚から 4 枚描いて選んでいた）"""

    def test_draft_is_drawn_once_not_picked(self):
        from PIL import ImageDraw

        class TwoDrafts(Painter):
            def refine(self, prompt, seed, image, strength=0.5, on_step=None, on_preview=None):
                self.refine_seeds = getattr(self, "refine_seeds", []) + [seed]
                out = image.copy()
                if seed == 5:   # 1 枚目のアタリだけ、手の所に濃い印（崩れ）を付ける
                    ImageDraw.Draw(out).rectangle([13, 13, 20, 20], fill=(0, 0, 0))
                return out

        seen = {"hands": 0}

        class C:
            @staticmethod
            def request(image, prompt):
                return {"readable": True, "missing": [], "extra": [], "people": [], "body": []}

            @staticmethod
            def body(image, prompt, tags=None):
                return {"readable": True, "bad": [], "avoid": []}

            @staticmethod
            def points(image):
                w, h = image.size
                return {"readable": True, "points": {"left_eye": (w * .45, h * .15), "right_eye": (w * .55, h * .15),
                        "nose": (w * .5, h * .18), "left_ear": (w * .4, h * .15),
                        "left_shoulder": (w * .4, h * .27), "right_shoulder": (w * .6, h * .27)}}

            @staticmethod
            def pose(image):
                return {"readable": True, "bad": [], "map": image}

            @staticmethod
            def hands(image, prompt):
                seen["hands"] += 1
                return dict(CLEAN_HAND)

        painter = TwoDrafts()
        said = []
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            phases.draw(painter, "1girl, red scarf", 5, (64, 96), Path(d) / "k", say=said.append, checks=C)
        drafts = [s_ for s_ in said if "下描きを描いています" in s_]
        self.assertEqual(len(drafts), 1, drafts)        # 下描きは 1 回だけ
        self.assertNotIn(505, painter.refine_seeds)     # 種を替えた 2 枚目（種 +500）を描かない
        self.assertFalse(any("アタリを 2 枚描いて" in s_ for s_ in said), said[-6:])   # 候補を比べて選ばない


class AtariScreenCostTest(unittest.TestCase):
    """アタリの候補選びに、一番重い体の検品（部位分け・人数の模型）まで回さない。
    候補の順位付けはアタリの物差し（頼んだ物・手足顔・ゴミ）で足りる。採った 1 枚は
    直後の工程の確かめ（m_atari）が全部測る。候補ごとに検品一式を回すと、候補 4 枚で
    検品一式 4 回分が乗り、アタリが全体の大半を食う（利用者の指摘、2026-11-27）。
    あわせて、体の検品には頼んだ物の検品が読んだタグを使い回す（同じ絵のタグを
    2 度読まない）"""

    def _run(self, body_bad):
        from PIL import ImageDraw

        class TwoDrafts(Painter):
            def refine(self, prompt, seed, image, strength=0.5, on_step=None, on_preview=None):
                self.refine_seeds = getattr(self, "refine_seeds", []) + [seed]
                out = image.copy()
                if seed == 5:   # 1 枚目のアタリだけ印を付ける（AtariBestOfTest と同じ絵）
                    ImageDraw.Draw(out).rectangle([13, 13, 20, 20], fill=(0, 0, 0))
                return out

        seen = {"hands": 0, "body_tags": []}

        class C:
            @staticmethod
            def request(image, prompt):
                return {"readable": True, "missing": [], "extra": [], "people": [], "body": [],
                        "read": {"1girl": 0.9}}

            @staticmethod
            def body(image, prompt, tags=None):
                seen["body_tags"].append(tags)
                return {"readable": True, "bad": list(body_bad), "avoid": []}

            @staticmethod
            def points(image):
                w, h = image.size
                return {"readable": True, "points": {"left_eye": (w * .45, h * .15), "right_eye": (w * .55, h * .15),
                        "nose": (w * .5, h * .18), "left_ear": (w * .4, h * .15),
                        "left_shoulder": (w * .4, h * .27), "right_shoulder": (w * .6, h * .27)}}

            @staticmethod
            def pose(image):
                return {"readable": True, "bad": [], "map": image}

            @staticmethod
            def hands(image, prompt):
                seen["hands"] += 1
                # 呼び出し順: 1=土台の計測, 2=アタリ候補 1 の計測（崩れている）, 3=候補 2 の計測（崩れていない）
                return dict(HAND) if seen["hands"] == 2 else dict(CLEAN_HAND)

        painter = TwoDrafts()
        said = []
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            phases.draw(painter, "1girl, red scarf", 5, (64, 96), Path(d) / "k", say=said.append, checks=C)
        return painter, said, seen

    def test_draft_is_not_screened_with_body(self):
        # 下描きは 1 回だけ描き重ね、候補を描いて検品で選ばない。体の検品が重い崩れを返し続けても、
        # 下描きの数は増えない（前は候補ごとに検品で重さを比べ、重さが下がらなければ 4 枚まで描いた）
        painter, said, _seen = self._run(["体の崩れ（9）"])
        self.assertNotIn(505, painter.refine_seeds)
        self.assertEqual(len([s_ for s_ in said if "下描きを描いています" in s_]), 1)
        self.assertFalse(any("アタリを 2 枚描いて" in s_ for s_ in said), said[-6:])

    def test_body_reuses_request_tags(self):
        # 体の検品は、頼んだ物の検品が読んだタグ（read）を受け取って使い回す。
        # 受け取らずに読み直すと、同じ絵でタガーの推論が 2 回走る
        _painter, _said, seen = self._run([])
        self.assertTrue(any(t == {"1girl": 0.9} for t in seen["body_tags"]), seen["body_tags"])


class FinishGuardsTest(unittest.TestCase):
    """仕上げ系の見張り: 足すはずの描き重ねがゴミを散らかしたら採用しない。
    下塗りの色が粒だらけなら、面の色に寄せて平らにする"""

    def test_new_specks_counts_only_new_small_dark_blobs(self):
        from PIL import Image, ImageDraw
        before = Image.new("RGB", (64, 64), "white")
        after = before.copy()
        d = ImageDraw.Draw(after)
        for x in range(4, 60, 8):
            d.rectangle((x, 30, x + 2, 32), fill="black")   # 新しい点が 7 個
        self.assertEqual(pt.new_specks(before, after), 7)
        self.assertEqual(pt.new_specks(before, before), 0)

    def test_new_bumps_counts_blotches_on_smooth_areas(self):
        from PIL import Image, ImageDraw
        before = Image.new("RGB", (64, 64), (210, 180, 160))   # 滑らかな肌色
        after = before.copy()
        d = ImageDraw.Draw(after)
        for x in range(6, 60, 10):
            d.ellipse((x, 30, x + 4, 34), fill=(150, 60, 50))   # でき物のような塊が 6 個
        self.assertEqual(pt.new_bumps(before, after), 6)
        self.assertEqual(pt.new_bumps(before, before), 0)

    def test_flatten_base_removes_grain_keeps_faces(self):
        import numpy as np
        from PIL import Image
        rng = np.random.default_rng(3)
        arr = np.zeros((64, 64, 3), np.uint8)
        arr[:, :32] = (200, 80, 80)
        arr[:, 32:] = (80, 80, 200)
        noisy = arr.copy()
        noisy[rng.random((64, 64)) < 0.2] = (30, 30, 30)   # 粒（ブツブツ）
        im = Image.fromarray(noisy)
        self.assertGreater(pt.grain(im), 0.02)
        flat = pt.flatten_base(im)
        self.assertLess(pt.grain(flat), pt.grain(im) * 0.3)
        self.assertEqual(flat.getpixel((8, 8)), (200, 80, 80))   # 面の色は残る
        self.assertEqual(flat.getpixel((56, 8)), (80, 80, 200))

    def test_detail_refine_that_scatters_specks_is_not_adopted(self):
        """ディテールの描き重ねがゴミの線を散らかしたら、その結果は採用せず元の絵で進む"""
        from PIL import Image, ImageDraw

        class SpecklePainter(Painter):
            speckled = 0
            in_detail = False

            def hear(self, line):
                # ディテールの描き重ねは頼みの言葉だけで描くので、言葉ではなく工程の知らせで見分ける
                if line.startswith("工程 "):
                    self.in_detail = "「ディテール／描く」" in line

            def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
                # ディテールは読めた部位ごとに囲みの中を模型で描き込む（囲みの描き直し）
                if not self.in_detail:
                    return super().redraw(prompt, seed, image, mask, on_step=on_step, **kw)
                self.speckled += 1
                out = image.copy()
                d = ImageDraw.Draw(out)
                for x in range(4, 60, 5):
                    for y in range(4, 92, 7):
                        d.rectangle((x, y, x + 2, y + 2), fill="black")
                return out

        painter = SpecklePainter()
        C, _seen = checks(always_bad=False)
        said = []

        def say(line):
            painter.hear(line)
            said.append(line)
        from tests.test_pro_time_budget import figure_parts
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}), \
                mock.patch.object(pt, "parts", figure_parts):
            got = phases.draw(painter, "1girl, red scarf", 5, (64, 96), Path(d) / "k", checks=C, say=say)
            keep = Path(d) / "k"

            def phase_img(name):
                hits = sorted(keep.glob(f"*-{name}.png"))
                return Image.open(hits[-1]).convert("RGB") if hits else None

            before = phase_img("影")   # ディテールの直前の、描く工程の絵
            after = phase_img("ディテール")
        self.assertGreater(painter.speckled, 0)   # ディテールの描き重ね自体は呼ばれた
        self.assertTrue(any(s.startswith("「ディテール」: ") and "採りません" in s for s in said), said)   # 散らかした結果は採らず、前の絵で進んだ
        if after is not None and before is not None:
            self.assertEqual(pt.new_specks(before, after), 0)   # ゴミは増えていない


class DustPrecisionTest(unittest.TestCase):
    """ゴミは、主役から離れた所に孤立した小さな塊だけ。主役の中や線の近くにある小さな塊
    （目・ボタン・線の欠片などのディテール）はゴミにしない（利用者の指摘: 必要な線もゴミとして消される）"""

    def _img(self):
        from PIL import Image, ImageDraw
        im = Image.new("RGB", (200, 200), "white")
        d = ImageDraw.Draw(im)
        d.ellipse([60, 40, 140, 160], outline=(0, 0, 0), width=3)   # 主役の輪郭（大きい成分）
        d.ellipse([97, 82, 103, 88], fill=(0, 0, 0))                 # 目（輪郭の中の小さな塊）
        d.rectangle([10, 10, 12, 12], fill=(0, 0, 0))                # 紙の隅のゴミ（孤立）
        return im

    def test_detail_inside_subject_is_not_dust(self):
        got = pt.dust(self._img())
        self.assertTrue(got["readable"])
        self.assertEqual(got["count"], 1, got)   # 隅のゴミだけ。目は数えない
        import numpy as np
        a = np.asarray(pt.dust_mask(self._img()))
        self.assertEqual(int(a[85, 100] > 0), 0)   # 目の所は消す範囲に入っていない
        self.assertTrue(a[11, 11] > 0)             # 隅のゴミは入っている


class DustOnlyAtCleanStageTest(unittest.TestCase):
    """ちゃんとしたゴミ取りは清書（線画）だけ。色の工程に入ってから出たゴミは、
    仕上げで消さない（都度入るゴミ消しが細い線やディテールを壊す、という利用者の規則）"""

    def test_dust_appearing_after_lines_is_not_erased_at_finish(self):
        def speckled(base):
            from PIL import ImageDraw
            im = base.copy()
            ImageDraw.Draw(im).rectangle([3, 3, 5, 5], fill=(30, 30, 30))
            return im

        class P(Painter):
            phase = ""   # 今の工程の名前（工程の始めの知らせ「工程 i/N「名前／…」」から読む）
            dusted = 0   # ゴミを入れた描き重ねの数

            def paint(self, prompt, seed, on_step=None, **kw):
                self.log.append(("paint", seed, self.steps, "base" in kw and kw["base"] is not None, kw.get("size")))
                if kw.get("base") is not None:
                    # 線の工程（ラフ画・アタリ・線画）は土台のまま。色の工程で初めてゴミが入る。
                    # 模型に渡す言葉は工程によらず頼みの訳だけなので、工程は言葉ではなく知らせで見分ける
                    if self.phase in ("ラフ画", "アタリ", "線画"):
                        return kw["base"].copy()
                    self.dusted += 1
                    return speckled(kw["base"])
                return sketch(kw.get("size") or (64, 96)) if "monochrome" in prompt else figure(kw.get("size") or (64, 96))
        C = hand_only_checks(bad_times=0)
        painter = P()

        def say(m):
            hit = re.match(r"工程 \d+/\d+「([^／」]+)", m)
            if hit:
                painter.phase = hit.group(1)
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(painter, "1girl, red scarf", 5, (64, 96), Path(d) / "k", say=say, checks=C)
        self.assertGreater(painter.dusted, 0)   # 色の工程でゴミが入った
        self.assertEqual(pt.dust(got["image"])["count"], 1)   # 仕上げで消されていない
        late = [m for r in got["history"] if r["phase"] in ("下塗り", "光源", "影", "ハイライト", "仕上げ")
                for m in r.get("mends", []) if m.get("item") == "ゴミ"]
        self.assertEqual(late, [])


class UnreadableCheckTest(unittest.TestCase):
    """検品の部品が無い・検品自体が例外で落ちる場合、その検品は絵を直しても直らない。
    絵を壊す直しを繰り返さず、未検品として理由つきで残す（ただし完成にはしない）"""

    def _run(self, checks_cls):
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            return phases.draw(Painter(), "1girl, red scarf", 5, (64, 96), Path(d) / "k", checks=checks_cls)

    def test_missing_check_component_is_not_mended(self):
        base, _ = checks(always_bad=False)

        class NoHands:
            request = staticmethod(base.request)
            body = staticmethod(base.body)
            pose = staticmethod(base.pose)
            points = staticmethod(base.points)
            # hands が無い = 手の検品の部品が無い

        got = self._run(NoHands)
        self.assertFalse(got["complete"])   # 読めていない検品を、通ったことにしない
        unread = [m for r in got["history"] for m in r.get("mends", []) if "検品できませんでした" in m["found"]]
        self.assertEqual(unread, [])   # 部品の無い検品のために絵を描き直さない
        self.assertTrue(any("検品 hands がありません" in x for x in got["left"]))

    def test_throwing_check_is_mended_once_then_left(self):
        base, _ = checks(always_bad=False)

        class BoomHands:
            request = staticmethod(base.request)
            body = staticmethod(base.body)
            pose = staticmethod(base.pose)
            points = staticmethod(base.points)

            @staticmethod
            def hands(image, prompt):
                raise RuntimeError("boom")

        got = self._run(BoomHands)
        self.assertFalse(got["complete"])
        unread = [m for r in got["history"] for m in r.get("mends", []) if "検品できませんでした" in m["found"]]
        self.assertEqual(len(unread), 1)   # 直しは 1 度だけ試し、直しても読めなければ諦めて残す
        self.assertTrue(any("RuntimeError" in x for x in got["left"]))


class PhantomRegionTest(unittest.TestCase):
    """検品が、主役の絵に全く重ならない場所を「崩れた手」と読んだら、その枠は直さない。
    背景の何も無い所を囲んで描き直すと、直しがそこに手を描いてしまう（手足の量産）"""

    def test_bad_region_outside_the_subject_is_not_mended(self):
        base = hand_only_checks(bad_times=0)

        class PhantomHands:
            request = staticmethod(base.request)
            body = staticmethod(base.body)
            pose = staticmethod(base.pose)
            points = staticmethod(base.points)

            @staticmethod
            def hands(image, prompt):
                # 絵の隅の白い紙の上 (0,0)-(8,8) を「崩れた手」と言い続ける検品
                return {"readable": True, "bad": ["手 1: 指が 6 本"],
                        "hands": [{"box": [0, 0, 8, 8], "bad": ["指が 6 本"], "seen": True}],
                        "feet": [], "faces": []}

        painter = Painter()
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(painter, "1girl, red scarf", 5, (64, 96), Path(d) / "k", checks=PhantomHands)
        self.assertFalse(got["complete"])   # 直していない崩れを、直ったことにしない
        self.assertTrue(any("指が 6 本" in f for f in got["left"]))
        for m in getattr(painter, "masks", []):
            self.assertEqual(m.getpixel((4, 4)), 0)   # 隅の白い所を囲んだ直しは一度も無い


class WeightLinesConvergeTest(unittest.TestCase):
    """太らせる加工は、繰り返しても太り続けない。直しのたびに半径を大きくして
    太らせ直していた行程が、正常な線画を 10 倍ぐらいの太さにしていた（利用者の指摘）。
    Gペンのような強弱付け自体は仕事として残す"""

    def test_repeated_weight_lines_converges(self):
        import numpy as np
        img = sketch((128, 192))

        def dark(im):
            return int((np.asarray(im.convert("L")) < 80).sum())

        once, _ = pt.weight_lines(img)
        again = once
        for _ in range(3):
            again, _ = pt.weight_lines(again)
        self.assertGreater(dark(once), dark(img))              # 1 回目は太る（強弱付けの仕事）
        self.assertLessEqual(dark(again), dark(once) * 1.15)   # 繰り返しても太り続けない


class HeadsFramingTest(unittest.TestCase):
    """等身は全身が写っているときだけ測る。足首の点が無い構図（上半身だけなど）では、
    人物の高さそのものが写っていないので比に意味が無く、直しでも直らない。
    検証 45839398250 では upper body shot の絵に等身 15.8 が出続け、直しを繰り返した"""

    def _checks(self, ankles):
        class C:
            @staticmethod
            def request(image, prompt):
                return {"readable": True, "missing": [], "extra": [], "people": [], "body": []}

            @staticmethod
            def body(image, prompt, tags=None):
                return {"readable": True, "bad": [], "avoid": []}

            @staticmethod
            def points(image):
                w, h = image.size
                pts = {"left_eye": (w * .45, h * .15), "right_eye": (w * .55, h * .15),
                       "nose": (w * .5, h * .17), "left_ear": (w * .4, h * .15),
                       "left_shoulder": (w * .4, h * .19), "right_shoulder": (w * .6, h * .19),
                       "left_hip": (w * .42, h * .5), "right_hip": (w * .58, h * .5),
                       "left_knee": (w * .43, h * .75), "right_knee": (w * .57, h * .75)}
                if ankles:
                    pts["left_ankle"] = (w * .43, h * .97)
                    pts["right_ankle"] = (w * .57, h * .97)
                return {"readable": True, "points": pts}

            @staticmethod
            def pose(image):
                return {"readable": True, "bad": [], "map": image}

            @staticmethod
            def hands(image, prompt):
                return dict(CLEAN_HAND)
        return C

    def _found_text(self, ankles):
        painter = Painter()
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(painter, "1girl, red scarf", 5, (64, 96), Path(d) / "k",
                              say=lambda _s: None, checks=self._checks(ankles))
        texts = [f for r in got["history"] for f in (r.get("found") or [])]
        texts += [f for r in got["history"] for f in (r.get("after") or [])]
        texts += [str(x) for x in got["left"]]
        return "\n".join(str(t) for t in texts)

    def test_heads_not_measured_without_ankles(self):
        self.assertNotIn("等身", self._found_text(ankles=False))

    def test_heads_measured_with_ankles(self):
        self.assertIn("等身が外れている", self._found_text(ankles=True))


class NoProgressMendTest(unittest.TestCase):
    """直しても崩れの重さが下がらない項目は、1 つの工程で手を替え尽くしたら、
    後の工程で同じ直しを繰り返さない。検証 45839398250 では、手の形・位置と等身が
    強さを変えても同じ値のまま、線画だけで直し 37 回・総工程 123 まで膨らんだ"""

    def test_unmoving_flaw_is_not_remended_in_later_phases(self):
        class C:
            @staticmethod
            def request(image, prompt):
                return {"readable": True, "missing": [], "extra": [], "people": [], "body": []}

            @staticmethod
            def body(image, prompt, tags=None):
                return {"readable": True, "bad": [], "avoid": []}

            @staticmethod
            def points(image):
                w, h = image.size
                return {"readable": True, "points": {"left_eye": (w * .45, h * .15), "right_eye": (w * .55, h * .15),
                        "nose": (w * .5, h * .18), "left_ear": (w * .4, h * .15),
                        "left_shoulder": (w * .4, h * .27), "right_shoulder": (w * .6, h * .27)}}

            @staticmethod
            def pose(image):
                return {"readable": True, "bad": [], "map": image}

            @staticmethod
            def hands(image, prompt):
                return dict(HAND)   # 何度直しても同じ崩れを返し続ける

        painter = Painter()
        said = []
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(painter, "1girl, red scarf", 5, (64, 96), Path(d) / "k",
                              say=said.append, checks=C)
        # 手は線画・ディテール・仕上げ（PART_PHASES）で直す。アタリでは確かめも直しもしない（大きな形だけ）。
        # 同じ直しが同じ結果になったら尽きたとみて、その工程では繰り返さずに残った崩れとして次へ進む（止めて聞かない）
        rows = [(r["phase"], m) for r in got["history"] for m in r.get("mends", []) if m.get("item") == "手"]
        mended = [p for p, _m in rows]
        self.assertTrue(mended)
        self.assertTrue(all(p in phases.PART_PHASES for p in mended), mended)
        for p in set(mended):
            # 1 つの工程で同じ直しを何十回も重ねない（前は線画だけで 37 回）。表の手（LATE_HANDS 通り）までで止まり、
            # 同じ広げる量の囲みは 2 回までにする（広げる量が上限で揃うと同じになる）
            self.assertLessEqual(mended.count(p), phases.LATE_HANDS, mended)
            grown = [m.get("grown") for q, m in rows if q == p and m.get("grown") is not None]
            for g in set(grown):
                self.assertLessEqual(grown.count(g), 2, (p, grown))
        self.assertIsNone(got["asked"])
        self.assertEqual(len(got["phases"]), N)                    # 工程は最後まで進む
        self.assertEqual(len([x for x in painter.log if x[0] == "paint" and not x[3]]), 1, painter.log)
        self.assertTrue(any("手" in k for k in got["left"]))        # 直らない崩れは、残った崩れとして正直に残る
        self.assertTrue(any("同じ直しは繰り返しません" in s for s in said), said)


class PhaseScopeTest(unittest.TestCase):
    """工程ごとに、直しの対象にする項目はその工程の仕事だけ。線画は状態の把握のために
    アタリの検品一式でも測るが、構図の項目（位置ずれ・背景・画角・等身・骨組みなど）も
    パーツ（手・足・顔・頼んだ物）も、線画で直しの対象にしない。線画はただのスタート
    ラインで、ここで完成にしようとしない（利用者の指摘）。構図はアタリで、パーツは
    アタリと仕上げで直す。線画で構図を描き直すと清書した線が壊れるし、直しが膨らんで
    終わらない（検証 #27・#28）"""

    def run_draw(self, painter, prompt, checks, **kw):
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            return phases.draw(painter, prompt, 5, (64, 96), Path(d) / "k", say=lambda _s: None, checks=checks, **kw)

    @staticmethod
    def mend_phases(got, item):
        return [r["phase"] for r in got["history"] for m in r.get("mends", []) if m.get("item") == item]

    def test_parts_are_mended_at_finish_not_at_line_phase(self):
        """パーツ（手）は線画では直さない。線画はスタートラインで、ここで完成にしようと
        しない（利用者の指摘）。手の直しは仕上げでやる"""
        seen = {"hands": 0}

        class C:
            @staticmethod
            def request(image, prompt):
                return {"readable": True, "missing": [], "extra": [], "people": [], "body": []}

            @staticmethod
            def body(image, prompt, tags=None):
                return {"readable": True, "bad": [], "avoid": []}

            @staticmethod
            def points(image):
                w, h = image.size
                return {"readable": True, "points": {"left_eye": (w * .45, h * .15), "right_eye": (w * .55, h * .15),
                        "nose": (w * .5, h * .18), "left_ear": (w * .4, h * .15),
                        "left_shoulder": (w * .4, h * .27), "right_shoulder": (w * .6, h * .27)}}

            @staticmethod
            def pose(image):
                return {"readable": True, "bad": [], "map": image}

            @staticmethod
            def hands(image, prompt):
                seen["hands"] += 1
                return dict(HAND) if seen["hands"] >= 3 else dict(CLEAN_HAND)   # 線画の確かめから手が崩れる

        got = self.run_draw(Painter(), "1girl, red scarf", C)
        self.assertNotIn("線画", self.mend_phases(got, "手"))   # 線画では直さない
        # パーツの直しはアタリと仕上げでやる（利用者の規則）。仕上げで見つかった手の崩れは、仕上げで囲み直しをする
        self.assertIn("仕上げ", self.mend_phases(got, "手"))

    def test_skeleton_is_not_redrawn_after_line_phase(self):
        """骨組みの比（絵全体の形）は、ラフ画とアタリで決める。線画から後（仕上げを含む）では描き直さず、
        確かめて知らせるだけにする。前は仕上げの「骨組みの比」の直しが、出来た絵の形を描き替えて崩した"""
        seen = {"pose": 0, "calls": []}
        LATE_POSE = 2   # 2 回目の測り（アタリのあと）から崩れを言う

        class C:
            @staticmethod
            def request(image, prompt):
                return {"readable": True, "missing": [], "extra": [], "people": [], "body": []}

            @staticmethod
            def body(image, prompt, tags=None):
                return {"readable": True, "bad": [], "avoid": []}

            @staticmethod
            def points(image):
                w, h = image.size
                return {"readable": True, "points": {"left_eye": (w * .45, h * .15), "right_eye": (w * .55, h * .15),
                        "nose": (w * .5, h * .18), "left_ear": (w * .4, h * .15),
                        "left_shoulder": (w * .4, h * .27), "right_shoulder": (w * .6, h * .27)}}

            @staticmethod
            def pose(image):
                seen["pose"] += 1
                late = seen["pose"] > LATE_POSE
                # アタリまでは通り、後の工程（色の付いた絵）で初めて崩れを言う
                return {"readable": True, "bad": ["骨組み: 腕が胴より長い"] if late else [], "map": image}

            @staticmethod
            def hands(image, prompt):
                return dict(CLEAN_HAND)

        got = self.run_draw(Painter(), "1girl, red scarf", C)
        late = [p for p in self.mend_phases(got, "骨組みの比") if p not in ("ラフ画", "アタリ")]
        self.assertEqual(late, [], self.mend_phases(got, "骨組みの比"))   # 線画から後では描き直さない
        self.assertTrue(seen["pose"])                                       # 確かめはする

    def test_large_horizon_tilt_found_at_line_phase_of_a_landscape_is_not_mended(self):
        """画角（人物の無い風景のまま最後まで描く絵）: 線画で初めて大きく傾いた地平線が見つかっても、線画では直さず（回す直しも描き直しもしない）、
        ラフ画と土台へも戻らない。線画から後は形の項目を確かめて知らせるだけにし、残った崩れとして最後に出す
        （利用者の決まり。描いている途中で別の絵にしない、どの工程でも絵の全体を描き直さない）"""
        seen = {"line": 0}
        said = []

        def fake_horizon(_im):
            # 線画の確かめ（「線画／確かめる」の工程。アタリの検品一式で測る）で初めて 12 度の傾きが見つかる。
            # ラフ画・アタリ・下描きの確かめでは水平。何回目の呼び出しかでは決めない
            # （組み替えた流れでは、ラフ画でも形を測り、下描きの確かめでも測るので、工程ごとの回数が前と違う）
            at = [m for m in said if m.startswith("工程 ")]
            line = bool(at) and "「線画／確かめる" in at[-1]
            seen["line"] += line
            return {"readable": True, "tilt": 12.0 if line else 0.0}

        # 画家は最後まで傾いていない風景を返す（下の試験の LandPainter は 3 回目から人物の絵になる）。
        # 色・仕上げの場面の検品が通らなくても、線画の傾きを直さず、戻らず、残った崩れに入れることは確かめられる
        class LP(ScenePainter):
            scene = staticmethod(lambda size: tilted_land(size, slope=0.0))

        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}), \
                mock.patch.object(pt, "horizon", fake_horizon):
            painter = LP()
            got = phases.draw(painter, "mountain, field", 5, (128, 96), Path(d) / "k",
                              say=said.append, checks=_scene_checks())
        self.assertTrue(seen["line"], said)   # 線画の確かめで地平線を測った
        self.assertNotIn("線画", self.mend_phases(got, "画角"))   # 線画では直さない
        # 線画からラフ画と土台へ戻らない。白紙から描いたのは土台の一発の絵の 1 回だけ（種を替えた描き直しが無い）
        scratch = [x[1] for x in painter.log if x[0] == "paint" and not x[3]]
        self.assertEqual(scratch, [5], painter.log)
        self.assertTrue(any(f.startswith("線画: 地平線が傾いている") for f in got["left"]), got["left"])

    def test_large_horizon_tilt_found_at_line_phase_is_not_mended(self):
        """画角: 線画で初めて大きく傾いた地平線が見つかっても、線画では直さず（回す直しも描き直しもしない）、
        ラフ画と土台へも戻らない。線画から後は形の項目を確かめて知らせるだけにし、残った崩れとして最後に出す
        （利用者の決まり。描いている途中で別の絵にしない、どの工程でも絵の全体を描き直さない）"""
        seen = {"line": 0}
        said = []

        def fake_horizon(_im):
            # 線画の確かめ（「線画／確かめる」の工程。アタリの検品一式で測る）で初めて 12 度の傾きが見つかる。
            # ラフ画・アタリ・下描きの確かめでは水平。何回目の呼び出しかでは決めない
            # （組み替えた流れでは、ラフ画でも形を測り、下描きの確かめでも測るので、工程ごとの回数が前と違う）
            at = [m for m in said if m.startswith("工程 ")]
            line = bool(at) and "「線画／確かめる" in at[-1]
            seen["line"] += line
            return {"readable": True, "tilt": 12.0 if line else 0.0}

        # 画家は LandPainter（最初の 2 回は風景、あとは人物の絵）。風景のまま最後まで行くと
        # 色・仕上げの場面の検品が通らない（test_horizon_tilt_rotated_and_recheck_passes と同じ事情）
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}), \
                mock.patch.object(pt, "horizon", fake_horizon):
            painter = LandPainter()
            got = phases.draw(painter, "mountain, field", 5, (128, 96), Path(d) / "k",
                              say=said.append, checks=_scene_checks())
        self.assertTrue(seen["line"], said)   # 線画の確かめで地平線を測った
        self.assertNotIn("線画", self.mend_phases(got, "画角"))   # 線画では直さない
        # 線画からラフ画と土台へ戻らない。白紙から描いたのは土台の一発の絵の 1 回だけ（種を替えた描き直しが無い）
        scratch = [x[1] for x in painter.log if x[0] == "paint" and not x[3]]
        self.assertEqual(scratch, [5], painter.log)
        self.assertTrue(any(f.startswith("線画: 地平線が傾いている") for f in got["left"]), got["left"])

    def test_detached_is_mended_at_atari_not_at_line_phase(self):
        seen = {"hands": 0}

        class C:
            @staticmethod
            def request(image, prompt):
                return {"readable": True, "missing": [], "extra": [], "people": [], "body": []}

            @staticmethod
            def body(image, prompt, tags=None):
                return {"readable": True, "bad": [], "avoid": []}

            @staticmethod
            def points(image):
                w, h = image.size
                return {"readable": True, "points": {"left_eye": (w * .45, h * .15), "right_eye": (w * .55, h * .15),
                        "nose": (w * .5, h * .18), "left_ear": (w * .4, h * .15),
                        "left_shoulder": (w * .4, h * .27), "right_shoulder": (w * .6, h * .27)}}

            @staticmethod
            def pose(image):
                return {"readable": True, "bad": [], "map": image}

            @staticmethod
            def hands(image, prompt):
                # 線画から後（下描きのあとの描き重ね）の絵でだけ手が崩れる。アタリの土台の手は崩れていない
                later = len([x for x in painter.log if x[0] == "paint" and x[3]]) >= 2
                return dict(HAND) if later else dict(CLEAN_HAND)

        painter = DetachedPainter()
        # この偽の模型の離れた物はアタリの手で直らないので、アタリで止まって聞く。「このまま進む」と答えて、後の工程で直さないことを見る
        got = self.run_draw(painter, "1girl, red scarf", C, ask=lambda *a: phases.GO_ON)
        self.assertEqual(len(got["phases"]), N)
        self.assertTrue(self.mend_phases(got, "位置ずれ"))                     # アタリでは直す
        self.assertNotIn("線画", self.mend_phases(got, "位置ずれ"))             # 線画では構図を直さない
        self.assertNotIn("線画", self.mend_phases(got, "手"))                   # パーツも線画では直さない
        self.assertIn("仕上げ", self.mend_phases(got, "手"))                     # パーツの直しはアタリと仕上げ（利用者の規則）


class FinishPartsMendTest(unittest.TestCase):
    """仕上げで初めて見つかったパーツ（手）の崩れは、仕上げで囲み直しをする（利用者の規則:
    パーツの直しはアタリと仕上げでやる）。前は仕上げの検品が手・足・顔を測っても、仕上げの
    扱う項目（covers）に入っていないため確かめる工程すら作られず、直しを 1 度も試さないまま
    残った崩れになっていた。線画から仕上げまでの間の工程（下塗り〜ディテール）では直さない"""

    def run_draw(self, painter, prompt, checks):
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            return phases.draw(painter, prompt, 5, (64, 96), Path(d) / "k", say=lambda _s: None, checks=checks)

    @staticmethod
    def mend_phases(got, item):
        return [r["phase"] for r in got["history"] for m in r.get("mends", []) if m.get("item") == item]

    def test_hand_flaw_first_seen_at_finish_is_mended_at_finish(self):
        seen = {"hands": 0}

        class C:
            @staticmethod
            def request(image, prompt):
                return {"readable": True, "missing": [], "extra": [], "people": [], "body": []}

            @staticmethod
            def body(image, prompt, tags=None):
                return {"readable": True, "bad": [], "avoid": []}

            @staticmethod
            def points(image):
                w, h = image.size
                return {"readable": True, "points": {"left_eye": (w * .45, h * .15), "right_eye": (w * .55, h * .15),
                        "nose": (w * .5, h * .18), "left_ear": (w * .4, h * .15),
                        "left_shoulder": (w * .4, h * .27), "right_shoulder": (w * .6, h * .27)}}

            @staticmethod
            def pose(image):
                return {"readable": True, "bad": [], "map": image}

            @staticmethod
            def hands(image, prompt):
                seen["hands"] += 1
                return dict(HAND) if seen["hands"] >= 3 else dict(CLEAN_HAND)   # 線画より後の確かめで初めて手が崩れている

        from PIL import Image
        outside = Image.new("L", (64, 96))
        outside.paste(255, (0, 0, 8, 8))
        erase = pt.erase_fill

        def erase_leftover(image, mask):
            if mask is outside:
                altered = image.copy()
                altered.paste((220, 236, 245), outside.getbbox())
                return altered
            return erase(image, mask)

        with mock.patch.object(pt, "edge_leftovers", return_value=outside), \
                mock.patch.object(pt, "erase_fill", side_effect=erase_leftover):
            got = self.run_draw(Painter(), "1girl, red scarf", C)
        self.assertEqual(len(got["phases"]), N)                                  # 工程は最後まで進む
        mended = self.mend_phases(got, "手")
        self.assertIn("仕上げ", mended)                                           # 仕上げで直しを試す
        finish_hand = [m for r in got["history"] if r["phase"] == "仕上げ" for m in r["mends"] if m["item"] == "手"]
        self.assertTrue(any(m["changed"] for m in finish_hand), finish_hand)
        self.assertTrue(all(m["outside"] == 0 for m in finish_hand), finish_hand)
        self.assertTrue(all(p in phases.PART_PHASES for p in mended), mended)   # 手は線画・ディテール・仕上げだけで直す（間の色の工程では直さない）
        self.assertTrue(any("手" in f for f in got["left"]))                      # 直し切れない崩れは、残った崩れとして正直に残る（黙って合格にしない）


class LineStageRedrawScaleTest(unittest.TestCase):
    """線の段階（ラフ・アタリ・線画）の直しは、絵を広げずに描く。広げる（1.5 倍）のは
    細部の画素数を稼ぐためだが、線だけの絵にその理由は無く、画素数 2.25 倍の時間が
    そのまま 1 回の直しの重さになっていた（検証 #27・#28 で、線画の一箇所の直しに
    何十分もかかった）。色の段階（仕上げなど）の直しは、今までどおり広げる"""

    def run_with(self, bad_from, shrink=False, ask=None, only_at=None):
        """shrink: 仕上げの「縮めて見る」を崩れにする。ask: アタリで止まって聞かれたときの答え。
        only_at: その名前の工程（「仕上げ／」など）の間に模型へ渡した囲みの直しだけを数える"""
        seen = {"hands": 0}
        said = []

        class C:
            @staticmethod
            def request(image, prompt):
                return {"readable": True, "missing": [], "extra": [], "people": [], "body": []}

            @staticmethod
            def body(image, prompt, tags=None):
                return {"readable": True, "bad": [], "avoid": []}

            @staticmethod
            def points(image):
                w, h = image.size
                return {"readable": True, "points": {"left_eye": (w * .45, h * .15), "right_eye": (w * .55, h * .15),
                        "nose": (w * .5, h * .18), "left_ear": (w * .4, h * .15),
                        "left_shoulder": (w * .4, h * .27), "right_shoulder": (w * .6, h * .27)}}

            @staticmethod
            def pose(image):
                return {"readable": True, "bad": [], "map": image}

            @staticmethod
            def hands(image, prompt):
                seen["hands"] += 1
                return dict(HAND) if seen["hands"] >= bad_from else dict(CLEAN_HAND)

        class ScalePainter(Painter):
            def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
                at = [m for m in said if m.startswith("工程 ")]
                if only_at is None or (at and only_at in at[-1]):
                    self.scales = getattr(self, "scales", []) + [kw.get("max_scale")]
                return super().redraw(prompt, seed, image, mask, on_step=on_step, **kw)

        painter = ScalePainter()
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}), \
                mock.patch.object(pt, "shrink_view", (lambda _im: {"readable": True, "contrast": 0.0}) if shrink else pt.shrink_view):
            phases.draw(painter, "1girl, red scarf", 5, (64, 96), Path(d) / "k",
                        say=said.append, checks=C, **({"ask": ask} if ask else {}))
        return getattr(painter, "scales", [])

    def run_with_gap(self):
        """線画で線のずれが見つかる場合。ずれた所の枠が無いので囲めない崩れで、描き直さない（人の形全体を囲まない）"""
        class C:
            @staticmethod
            def request(image, prompt):
                return {"readable": True, "missing": [], "extra": [], "people": [], "body": []}

            @staticmethod
            def body(image, prompt, tags=None):
                return {"readable": True, "bad": [], "avoid": []}

            @staticmethod
            def points(image):
                w, h = image.size
                return {"readable": True, "points": {"left_eye": (w * .45, h * .15), "right_eye": (w * .55, h * .15),
                        "nose": (w * .5, h * .18), "left_ear": (w * .4, h * .15),
                        "left_shoulder": (w * .4, h * .27), "right_shoulder": (w * .6, h * .27)}}

            @staticmethod
            def pose(image):
                return {"readable": True, "bad": [], "map": image}

            @staticmethod
            def hands(image, prompt):
                return dict(CLEAN_HAND)

        class ScalePainter(Painter):
            def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
                self.scales = getattr(self, "scales", []) + [kw.get("max_scale")]
                return super().redraw(prompt, seed, image, mask, on_step=on_step, **kw)

        def gap_at(image, grow=3):
            # 途切れた所（偽の線の検品の数字に合わせた場所）。線の途切れは途切れた所だけを囲んで直す
            from PIL import Image, ImageDraw
            m = Image.new("L", image.size, 0)
            ImageDraw.Draw(m).rectangle([20, 30, 29, 39], fill=255)
            return m
        painter = ScalePainter()
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", _counting_lines(max_gaps=[0.8, 0.0])), \
                mock.patch.object(pt, "line_gap_mask", gap_at):
            phases.draw(painter, "1girl, red scarf", 5, (64, 96), Path(d) / "k",
                        say=lambda _s: None, checks=C)
        return getattr(painter, "scales", [])

    def test_line_stage_mends_do_not_upscale(self):
        # 手がずっと崩れる。手は線画で確かめ、土台（色の絵）の手の囲みを描き直して線を抜き直す（アタリでは手を直さない）
        got = self.run_with(1, only_at="「線画／")
        self.assertTrue(got)
        self.assertEqual(set(got), {None})                     # 線画の手の直しは色の絵の土台に掛けるので、色の絵と同じく広げて描く（色の手は広げないと潰れる）
        self.assertEqual(self.run_with_gap(), [1.0])           # 線画の線の直し（線だけの絵）は広げない

    def test_finish_stage_mends_keep_the_upscale(self):
        # 仕上げに残った手の崩れを、仕上げで手の枠の中だけ描き直す（パーツの直しはアタリと仕上げでやる）。
        # 色の段階の直しなので、今までどおり広げる。「縮めて見る」は直す手を持たず残った崩れとして知らせるだけなので
        # （主役全体を暗くする・目立たせる操作は絵全体の直しで、顔・肌・髪・服の色まで変えた）、仕上げの直しは手の崩れで起こす。
        # 手はずっと崩れる。アタリで直りきらずに止まったら進めると答え、仕上げの間の直しだけを数える
        got = self.run_with(1, ask=lambda *a: phases.GO_ON, only_at="「仕上げ／")
        self.assertTrue(got)
        self.assertEqual(set(got), {None})                     # 仕上げの描き直しは広げる
        self.assertLessEqual(len(got), phases.LATE_HANDS)      # 手の数を全部試したら止まる


class StageStepsTest(unittest.TestCase):
    """描く速さは工程で分ける。序盤（ラフ画・アタリ）はラフで十分なので軽くし、
    線画は少し軽く、清書以降（仕上げなど）はそのまま。時間をかけるべきは線画以降、
    特に清書以降で、序盤のアタリを線画や清書と同じレベルまで仕上げようとしない
    （利用者の指示、2026-11-27）。直しの間も途中の絵を出す（出さないと筆が止まって見える）"""

    def run_with(self, bad_from, on_step=None):
        seen = {"hands": 0}

        class C:
            @staticmethod
            def request(image, prompt):
                return {"readable": True, "missing": [], "extra": [], "people": [], "body": []}

            @staticmethod
            def body(image, prompt, tags=None):
                return {"readable": True, "bad": [], "avoid": []}

            @staticmethod
            def points(image):
                w, h = image.size
                return {"readable": True, "points": {"left_eye": (w * .45, h * .15), "right_eye": (w * .55, h * .15),
                        "nose": (w * .5, h * .18), "left_ear": (w * .4, h * .15),
                        "left_shoulder": (w * .4, h * .27), "right_shoulder": (w * .6, h * .27)}}

            @staticmethod
            def pose(image):
                return {"readable": True, "bad": [], "map": image}

            @staticmethod
            def hands(image, prompt):
                seen["hands"] += 1
                return dict(HAND) if seen["hands"] >= bad_from else dict(CLEAN_HAND)

        class StepPainter(Painter):
            steps = 20

            def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
                self.seen_steps = getattr(self, "seen_steps", []) + [self.steps]
                self.seen_preview = getattr(self, "seen_preview", []) + [on_step is not None]
                return super().redraw(prompt, seed, image, mask, on_step=on_step, **kw)

        painter = StepPainter()
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            phases.draw(painter, "1girl, red scarf", 5, (64, 96), Path(d) / "k",
                        say=lambda _s: None, checks=C, on_step=on_step)
        return painter

    def test_atari_mends_are_light_and_previewed(self):
        painter = self.run_with(1, on_step=lambda *_a: None)   # 崩れは土台の計測（1 回目）から
        self.assertTrue(painter.seen_steps)
        # アタリの直しは色の絵（土台）に掛けるので、ラフの速さ（EARLY_STEPS）にしない。色の手は工程の数を減らすと潰れる
        self.assertTrue(all(s == 20 for s in painter.seen_steps), painter.seen_steps)
        self.assertTrue(all(painter.seen_preview))   # 直しの間も途中の絵が出る（筆が止まらない）

    def test_finish_mends_use_full_steps(self):
        painter = self.run_with(3)   # 仕上げで初めて見つかった手の崩れの直し（hands の 3 回目が仕上げの確かめ）
        self.assertTrue(painter.seen_steps)
        self.assertTrue(all(s == 20 for s in painter.seen_steps), painter.seen_steps)   # 仕上げの直しはそのままの速さで時間をかける


class SmallMendCycleTest(unittest.TestCase):
    """直しは枠ごとに 1 つずつ。全部の枠を一度に消して描くと変化が大きくて崩れる。
    1 枠ずつ小さく消して描いてを繰り返すと、変化が小さいので崩れずに整っていく（利用者の指摘）"""

    def test_two_bad_hands_are_mended_one_region_at_a_time(self):
        import numpy as np
        two = {"readable": True, "bad": ["手 1: 指が 6 本"],
               "hands": [{"box": [10, 10, 30, 30], "seen": True, "bad": True},
                         {"box": [40, 60, 55, 80], "seen": True, "bad": True}],
               "feet": [], "faces": []}

        class C:
            @staticmethod
            def request(image, prompt):
                return {"readable": True, "missing": [], "extra": [], "people": [], "body": []}

            @staticmethod
            def body(image, prompt, tags=None):
                return {"readable": True, "bad": [], "avoid": []}

            @staticmethod
            def points(image):
                w, h = image.size
                return {"readable": True, "points": {"left_eye": (w * .45, h * .15), "right_eye": (w * .55, h * .15),
                        "nose": (w * .5, h * .18), "left_ear": (w * .4, h * .15),
                        "left_shoulder": (w * .4, h * .27), "right_shoulder": (w * .6, h * .27)}}

            @staticmethod
            def pose(image):
                return {"readable": True, "bad": [], "map": image}

            @staticmethod
            def hands(image, prompt):
                return dict(two)

        painter = Painter()
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            phases.draw(painter, "1girl, red scarf", 5, (64, 96), Path(d) / "k",
                        say=lambda _s: None, checks=C)
        masks = [np.asarray(m.convert("L")) > 0 for m in painter.masks]
        # 枠ごとに直すので、直しの回数は枠の数だけ増える（まとめて直す作りなら半分以下）。
        # どの囲みも、2 つの枠の真ん中を両方は含まない = 1 枠ずつ（囲みは縁を描き直すために枠より広げる）
        self.assertGreaterEqual(len(masks), 4)
        for m in masks:
            self.assertFalse(m[20, 20] and m[70, 47], "2 つの枠をまとめて直している")


class RoughLayerTest(unittest.TestCase):
    """ラフはレイヤーとして残し、線画の工程の絵は「薄くしたラフの上に線」を合成して見せる。
    検品と次の工程は線のレイヤーそのもので進める（利用者の進め方: ラフをレイヤーにして
    透過させ、その上に線画を描いて構図・検品・修正をする）"""

    def test_underlay_keeps_line_pixels_and_fades_rough(self):
        from PIL import Image
        line = Image.new("RGB", (8, 8), (255, 255, 255))
        rough = Image.new("RGB", (8, 8), (0, 0, 0))
        for y in range(8):
            line.putpixel((3, y), (30, 30, 30))       # 線の所（真ん中の 1 列）
        out = pt.underlay(line, rough)
        self.assertEqual(out.getpixel((3, 4)), (30, 30, 30))     # 線はそのまま残る
        ghost = out.getpixel((6, 4))[0]                          # 線の無い所はラフが薄く見える
        self.assertGreater(ghost, 120)
        self.assertLess(ghost, 220)

    def test_line_phase_shows_lines_over_faded_rough(self):
        from PIL import Image
        seen = {}

        def spy(line, rough, strength=0.35):
            seen["line"], seen["rough"] = line, rough
            return Image.new("RGB", line.size, (200, 30, 30))    # 合成の代わりに目印の絵を返す

        painter = Painter()
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}), \
                mock.patch.object(pt, "underlay", spy):
            keep = Path(d) / "k"
            got = phases.draw(painter, "1girl, red scarf", 5, (64, 96), keep,
                              say=lambda _s: None, checks=hand_only_checks())
            self.assertIn("rough", seen)                                    # ラフを下に敷いて合成した
            self.assertTrue((keep / "layer-03-ラフ.png").exists())           # ラフがレイヤーのファイルとして残る
            phase3 = [r for r in got["history"] if r["phase"] == "線画" and r.get("image")]
            self.assertTrue(phase3)
            shown = Image.open(phase3[-1]["image"]).convert("RGB")          # 工程の絵は合成の方
            self.assertGreater(shown.getpixel((2, 2))[0], 150)
            self.assertLess(shown.getpixel((2, 2))[1], 80)


class DustPatternTest(unittest.TestCase):
    """ゴミの判定: 同じくらいの大きさの小さい塊がたくさんあれば模様（星・雪・質感）で、ゴミではない"""

    def _field(self, specks):
        from PIL import Image, ImageDraw
        img = Image.new("RGB", (200, 200), (255, 255, 255))
        dr = ImageDraw.Draw(img)
        dr.rectangle([20, 20, 80, 160], fill=(40, 40, 40))   # 主役（土台になる大きな塊）
        for (x, y) in specks:
            dr.rectangle([x, y, x + 2, y + 2], fill=(30, 30, 30))
        return img

    def test_many_similar_specks_are_a_pattern_not_dust(self):
        specks = [(120 + (i % 4) * 20, 20 + (i // 4) * 30) for i in range(12)]
        d = pt.dust(self._field(specks))
        self.assertTrue(d["readable"])
        self.assertEqual(d["count"], 0, d)   # 星空のような模様をゴミとして消してはいけない

    def test_few_specks_are_still_dust(self):
        d = pt.dust(self._field([(120, 20), (160, 90), (130, 170)]))
        self.assertTrue(d["readable"])
        self.assertEqual(d["count"], 3, d)


class DetailToolsTest(unittest.TestCase):
    """ディテールの物差しと加工、差し戻しの見張り、直しの後始末"""

    def test_detail_density_reads_texture(self):
        from PIL import Image, ImageDraw
        flat = Image.new("RGB", (120, 120), (255, 255, 255))
        dr = ImageDraw.Draw(flat)
        dr.rectangle([30, 30, 90, 90], fill=(120, 120, 120))
        busy = flat.copy()
        dr2 = ImageDraw.Draw(busy)
        for x in range(32, 90, 4):
            for y in range(32, 90, 4):
                if (x + y) % 8 == 0:
                    dr2.rectangle([x, y, x + 1, y + 1], fill=(30, 30, 30))
        d_flat = pt.detail_density(flat)
        d_busy = pt.detail_density(busy)
        self.assertTrue(d_flat["readable"] and d_busy["readable"])
        self.assertGreater(d_busy["density"], d_flat["density"])

    def test_enhance_detail_sharpens_only_inside_subject(self):
        from PIL import Image, ImageDraw, ImageFilter
        import numpy as np
        img = Image.new("RGB", (120, 120), (255, 255, 255))
        dr = ImageDraw.Draw(img)
        dr.rectangle([30, 30, 90, 90], fill=(100, 100, 100))
        dr.rectangle([45, 45, 75, 75], fill=(180, 180, 180))
        soft = img.filter(ImageFilter.GaussianBlur(2))
        before = pt.detail_density(soft)["sharp"]
        out = pt.enhance_detail(soft)
        after = pt.detail_density(out)["sharp"]
        self.assertGreater(after, before)
        # 主役の外（紙）は変えない
        self.assertEqual(np.asarray(out)[5, 5].tolist(), [255, 255, 255])

    def test_edge_leftovers_finds_orphaned_fragment(self):
        from PIL import Image, ImageDraw
        import numpy as np
        before = Image.new("RGB", (200, 200), (255, 255, 255))
        dr = ImageDraw.Draw(before)
        dr.rectangle([20, 20, 60, 160], fill=(40, 40, 40))        # 主役
        dr.rectangle([90, 97, 130, 102], fill=(30, 30, 30))       # 囲みを横切る物
        mask = Image.new("L", (200, 200), 0)
        ImageDraw.Draw(mask).rectangle([100, 40, 120, 160], fill=255)
        after = before.copy()
        dr2 = ImageDraw.Draw(after)
        dr2.rectangle([100, 97, 120, 102], fill=(255, 255, 255))  # 囲みの中は消して描き直した
        dr2.ellipse([104, 60, 116, 72], fill=(90, 90, 90))        # 囲みの中の新しい絵
        left = pt.edge_leftovers(before, after, mask)
        self.assertIsNotNone(left)
        a = np.asarray(left)
        self.assertEqual(int(a[99, 125]), 255)   # 縁の外に残った欠片（121〜130）を拾う
        self.assertEqual(int(a[99, 95]), 255)    # 反対側の欠片（90〜99）も、囲みの中とつながっていない残り
        self.assertEqual(int(a[100, 30]), 0)     # 主役そのものは欠片ではない


class DetailPhaseTest(PhasesTest):
    """ディテール工程: 仕上げの直前にあること、消す直しが無いこと、影を潰す結果を採用しないこと"""

    def test_detail_phase_position_and_items(self):
        from atelier.ai import phase_items as items
        self.assertEqual(phases.NAMES[8], "ディテール")
        self.assertEqual(phases.NAMES[9], "仕上げ")
        self.assertEqual(items.PHASE_ITEMS[8], ["ディテール"])   # 影の締まりは影の工程で直す（ディテールで描き直すと汚した）
        for i in range(4, len(items.PHASE_ITEMS)):
            self.assertNotIn("ゴミ", items.PHASE_ITEMS[i])   # 清書より後の工程は、ゴミを消す項目を持たない

    def test_draw_completes_with_detail_phase(self):
        got, painter, seen, said, files = self.run_phases(always_bad=False)
        names = [r["phase"] for r in got["history"]]
        self.assertIn("ディテール", names)
        self.assertLess(names.index("ディテール"), len(names) - 1)
        self.assertEqual(names[-1], "仕上げ")

    def test_detail_pass_that_crushes_shadows_is_not_adopted(self):
        class WashPainter(Painter):
            in_detail = False
            washed = 0

            def hear(self, line):
                # ディテールの描き込みは頼みの言葉だけで描くので、言葉ではなく工程の知らせで見分ける
                if line.startswith("工程 "):
                    self.in_detail = "「ディテール／描く」" in line

            def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
                if self.in_detail:   # ディテールは部位ごとに囲みの中を描き込む（部位分けの模型がある回）
                    from PIL import Image, ImageFilter
                    self.washed += 1
                    washed = image.convert("RGB").filter(ImageFilter.GaussianBlur(4))   # 質感も影の締まりも潰す結果
                    return Image.composite(washed, image.convert("RGB"), mask.convert("L"))
                return super().redraw(prompt, seed, image, mask, on_step=on_step, **kw)
        from tests.test_pro_time_budget import figure_parts   # 循環の読み込みを避けて、ここで読む
        painter = WashPainter()
        C, _seen = checks(always_bad=False)
        said = []

        def say(line):
            painter.hear(line)
            said.append(line)
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}), \
                mock.patch.object(pt, "parts", figure_parts):
            phases.draw(painter, "1girl, red scarf", 5, (64, 96), Path(d) / "k", say=say, checks=C)
        self.assertGreater(painter.washed, 0)   # ディテールの描き込み自体は呼ばれた
        self.assertTrue(any("潰れる" in s and "採りません" in s for s in said), said[-6:])   # 潰した結果は採らず、前の絵で進んだ

    def test_restore_missing_lines_bridges_cuts_but_not_moved_lines(self):
        from PIL import Image, ImageDraw
        import numpy as np
        src = Image.new("RGB", (120, 120), (255, 255, 255))
        ImageDraw.Draw(src).line([20, 60, 100, 60], fill=(30, 30, 30), width=2)
        cut = src.copy()
        ImageDraw.Draw(cut).rectangle([55, 58, 65, 62], fill=(255, 255, 255))   # 線の真ん中が消えた
        out, n = pt.restore_missing_lines(src, cut)
        self.assertGreater(n, 0)
        self.assertLess(int(np.asarray(out)[60, 60][0]), 80)   # 途切れがつながった
        moved = Image.new("RGB", (120, 120), (255, 255, 255))
        ImageDraw.Draw(moved).line([20, 70, 100, 70], fill=(30, 30, 30), width=2)   # 描き直しで線が下に移った
        out2, n2 = pt.restore_missing_lines(src, moved)
        self.assertEqual(n2, 0)   # 移った線は二重に描かない
        self.assertEqual(int(np.asarray(out2)[60, 60][0]), 255)


class DetachedErasureMaskTest(unittest.TestCase):
    """位置ずれの欠片消し: 小さい離れた欠片だけを消し、大きい離れた物（部位かもしれない）は消さない"""

    def test_only_small_detached_fragments_are_masked(self):
        from PIL import Image, ImageDraw
        import numpy as np
        img = Image.new("RGB", (200, 200), (255, 255, 255))
        dr = ImageDraw.Draw(img)
        dr.rectangle([60, 40, 120, 160], fill=(40, 40, 40))     # 主役
        dr.rectangle([130, 60, 140, 70], fill=(30, 30, 30))     # 小さい欠片（11x11。主役の近く）
        dr.rectangle([130, 100, 159, 129], fill=(30, 30, 30))   # 大きい離れた物（30x30。消さない）
        mask = pt.detached_erasure_mask(img)
        self.assertIsNotNone(mask)
        a = np.asarray(mask)
        self.assertEqual(int(a[65, 135]), 255)    # 欠片は消す対象
        self.assertEqual(int(a[114, 144]), 0)     # 大きい物は対象外
        self.assertEqual(int(a[100, 90]), 0)      # 主役は対象外


class TonePatternWiringTest(unittest.TestCase):
    """道具の配線: 頼みに網点があれば、ディテール工程で影の側に網点の柄が道具で入る"""

    def run_with_prompt(self, prompt):
        painter = Painter()
        C, _seen = checks(False)
        said = []
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(painter, prompt, 5, (64, 96), Path(d) / "k", say=said.append, checks=C, confirm=None)
        return got, said

    def test_tone_request_gets_halftone_at_detail(self):
        _got, said = self.run_with_prompt("1girl, red scarf, 網点")
        self.assertTrue(any("網点" in s and "道具" in s for s in said))

    def test_no_tone_without_the_word(self):
        _got, said = self.run_with_prompt("1girl, red scarf")
        self.assertFalse(any("網点" in s for s in said))


class CompositionMendScopeTest(unittest.TestCase):
    """構成の直しの範囲: アタリで手を尽くした頼んだ物を、線画以降で振り直さない。
    振り直すと清書した線まで壊れ、崩れの顔ぶれが変わり続けて直しが終わらない
    （検証 #27 の監査: その直しは正しくない）。残った崩れとして正直に残す。
    アタリで直していない（初めて見つかった）欠けは、この限りではない"""

    def test_item_mended_at_atari_is_not_rerolled_at_line_phase(self):
        calls = {"request": 0, "hands": 0}

        class C:
            @staticmethod
            def request(image, prompt):
                calls["request"] += 1
                # 土台からずっと欠けている（アタリの直しの描き直しでも直らない）
                return {"readable": True, "missing": ["red scarf"], "extra": [], "people": [], "body": []}

            @staticmethod
            def body(image, prompt, tags=None):
                return {"readable": True, "bad": [], "avoid": []}

            @staticmethod
            def points(image):
                w, h = image.size
                return {"readable": True, "points": {"left_eye": (w * 0.45, h * 0.15), "right_eye": (w * 0.55, h * 0.15),
                                                     "nose": (w * 0.5, h * 0.18), "left_ear": (w * 0.4, h * 0.15),
                                                     "left_shoulder": (w * 0.4, h * 0.27), "right_shoulder": (w * 0.6, h * 0.27)}}

            @staticmethod
            def pose(image):
                return {"readable": True, "bad": [], "map": image}

            @staticmethod
            def hands(image, prompt):
                calls["hands"] += 1
                return dict(HAND) if calls["hands"] <= 2 else dict(CLEAN_HAND)

        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            # アタリで直りきらない数・物の崩れはアタリで止まって聞く。「このまま進む」と答えて、線画で振り直さないことを見る
            got = phases.draw(Painter(), "1girl, red scarf", 5, (64, 96), Path(d) / "k", checks=C, confirm=None,
                              ask=lambda *a: phases.GO_ON)
        atari_mends = [m for r in got["history"] if r["phase"] == "アタリ"
                       for m in r.get("mends", []) if m.get("item") == "描かれていない物"]
        line_mends = [m for r in got["history"] if r["phase"] == "線画"
                      for m in r.get("mends", []) if m.get("item") == "描かれていない物"]
        self.assertTrue(atari_mends)          # アタリでは直しをかけた
        self.assertEqual(line_mends, [])      # 線画では振り直さない
        self.assertTrue(any("描かれていない" in f for f in got["left"]), got["left"])   # 残った崩れとして正直に残る
        self.assertEqual(got["history"][-1]["phase"], "仕上げ")   # 利用者が「このまま進む」を選び、最後まで進む

class LineArtModeTest(unittest.TestCase):
    """線画の頼み: 線画で終わると指定されたときだけ、色の工程を置かず線の仕上げで完成にする。
    指定が無ければ線画はスタートラインで、色の工程まで進む（利用者の規則）"""

    def run_with_prompt(self, prompt):
        painter = Painter()
        C, _seen = checks(False)
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(painter, prompt, 5, (64, 96), Path(d) / "k", checks=C, confirm=None)
        return got

    def test_line_art_request_ends_at_line_finish(self):
        got = self.run_with_prompt("1girl, red scarf, 線画")
        names = [r["phase"] for r in got["history"]]
        self.assertEqual(names, ["目的", "ラフ画", "アタリ", "線画", "線の仕上げ"])
        self.assertTrue(got["complete"], got["left"])

    def test_no_line_art_word_goes_to_color(self):
        got = self.run_with_prompt("1girl, red scarf")
        names = [r["phase"] for r in got["history"]]
        self.assertIn("下塗り", names)
        self.assertEqual(names[-1], "仕上げ")


class AtariLineArtMeasureTest(unittest.TestCase):
    """最初のアタリが、描いた本人（線のラフ画）のままで検品に通ること。
    アタリが描くのは輪郭だけの線画なのに、位置ずれ・ゴミの物差しが「塗りつぶした
    人物の塊」を前提に成分を数えていたため、頭の輪郭や目の線といった絵そのものが
    「体から離れた物」「ゴミ」に化け、最初のアタリに必ず直しが入っていた
    （利用者の指摘、2026-11-27: 最初のアタリがズレてるせいで描き直しが確定で入る）"""

    def test_sketch_outlines_are_not_detached_or_dust(self):
        """線のラフ画: 輪郭の線と内側の線（目など）は、離れた物でもゴミでもない"""
        for size in ((64, 96), (256, 384)):
            im = sketch(size)
            self.assertEqual(pt.detached(im)["count"], 0, (size, pt.detached(im)))
            self.assertEqual(pt.dust(im)["count"], 0, (size, pt.dust(im)))

    def test_detached_blob_beside_sketch_still_found(self):
        """線画でも、本当に体から離れた塊は位置ずれとして見つける（直しすぎない）"""
        from PIL import ImageDraw
        im = sketch((64, 96))
        d = ImageDraw.Draw(im)
        d.rectangle([45, 40, 55, 50], fill=(30, 30, 30))  # 体の輪郭の外に、離れた塊
        self.assertEqual(pt.detached(im)["count"], 1, pt.detached(im))

    def test_first_atari_of_clean_sketch_needs_no_mend(self):
        """検品（模型）が全部通る線のラフ画を描く画家では、最初のアタリに
        崩れが出ず、直しも入らない。直しは本当に崩れた絵のためだけに残る"""
        class SketchPainter(Painter):
            def paint(self, prompt, seed, on_step=None, **kw):
                self.log.append(("paint", seed, self.steps, "base" in kw and kw["base"] is not None, kw.get("size")))
                return sketch(kw.get("size") or (64, 96))

            def refine(self, prompt, seed, image, strength=0.5, on_step=None, on_preview=None):
                self.log.append(("refine", seed, strength))
                return image.copy()

        C = hand_only_checks(0)   # 頼んだ物・体・手の検品は全部通す
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(SketchPainter(), "1girl, red scarf", 5, (64, 96), Path(d) / "k", checks=C)
        atari = [r for r in got["history"] if r["phase"] == "アタリ"]
        self.assertTrue(atari)
        for r in atari:
            self.assertEqual(r["found"], [], r)
            self.assertEqual(r.get("mends", []), [], r)
        self.assertEqual([x for x in got["left"] if x.startswith("アタリ")], [], got["left"])



def colored_figure(size=(64, 96)):
    """色の付いた絵（灰色がかった壁、赤い服、肌色の頭、暗い輪郭の線）。頼みの言葉そのままで描いた土台の代わり"""
    from PIL import Image, ImageDraw
    w, h = size
    im = Image.new("RGB", (w, h), (225, 215, 205))
    d = ImageDraw.Draw(im)
    d.rectangle([w * 0.3, h * 0.3, w * 0.7, h * 0.95], fill=(200, 40, 40), outline=(40, 20, 20))
    d.ellipse([w * 0.36, h * 0.05, w * 0.64, h * 0.3], fill=(240, 200, 180), outline=(40, 20, 20))
    return im


class BasePainter(Painter):
    """土台は色の絵を返し、描き重ねは渡された絵をそのまま返す画家。下塗りの描き重ねに渡された絵を覚える"""

    def paint(self, prompt, seed, on_step=None, **kw):
        self.log.append(("paint", seed, self.steps, "base" in kw and kw["base"] is not None, kw.get("size")))
        self.prompts = getattr(self, "prompts", []) + [prompt]
        return colored_figure(kw.get("size") or (64, 96))

    def refine(self, prompt, seed, image, strength=0.5, on_step=None, on_preview=None):
        self.log.append(("refine", seed, strength))
        if strength in (phases.BASE_COLOR, phases.BASE_OVER):
            self.under = image.copy()
        return image.copy()


class FromBaseTest(unittest.TestCase):
    """ラフ・線・色を同じ土台（頼みの言葉そのままの絵）から出す。
    前は「鉛筆のラフ」の言葉で別の絵を白紙から描かせ、その線に色を描き重ねていた。白い紙の線からの描き重ねは
    紙の白を動かせず、人を描ける模型で、最後まで灰色の紙に破線の絵になった（検証 46089737769: 彩度 6.4、紙の明るさ 170）"""

    def run_base(self, **kw):
        painter = BasePainter()
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(painter, "1girl, red scarf", 5, (64, 96), Path(d) / "k",
                              checks=hand_only_checks(bad_times=0), **kw)
            from PIL import Image
            rows = {r["phase"]: r for r in got["phases"]}
            imgs = {k: Image.open(r["image"]).convert("RGB") for k, r in rows.items() if r.get("image")}
        return got, painter, rows, imgs

    def test_thumbnail_is_the_rough_of_the_base(self):
        """ラフ画は土台から抜いた鉛筆のラフ。色が無く、紙は白く、模型には頼みの言葉だけを渡す"""
        got, painter, rows, imgs = self.run_base()
        self.assertEqual(painter.prompts, ["1girl, red scarf"])   # ゼロから描くのは土台の 1 枚だけで、頼んでいない言葉を足さない
        self.assertEqual(rows["ラフ画"]["words"], ["1girl, red scarf"])
        thumb = imgs["ラフ画"]
        t = pt.tone(thumb)
        self.assertLess(t["sat"], 1.0)                 # ラフに色は無い
        import numpy as np
        lum = pt.luminance(thumb)
        self.assertGreaterEqual(float(np.percentile(lum, 60)), 250)   # 紙は白い（灰色の紙にしない）
        self.assertGreater(float((lum < 150).mean()), 0.02)            # 線がある
        self.assertNotEqual(list(thumb.getdata()), list(colored_figure().getdata()))   # 土台そのものは工程の絵にしない

    def test_base_coat_is_painted_over_the_base_colors(self):
        """下塗りの描き重ねは、土台の色を線の下に敷いた絵から始める。白い紙の線画からは始めない"""
        got, painter, rows, imgs = self.run_base()
        strengths = [x[2] for x in painter.log if x[0] == "refine"]
        self.assertIn(phases.BASE_OVER, strengths)
        self.assertNotIn(phases.BASE_COLOR, strengths)
        base_sat = pt.tone(colored_figure())["sat"]
        # 小さな絵（64x96）では線の占める割合が大きいので、土台の 6 割を境にする（前の作りは彩度が土台の 2 割に届かなかった）
        self.assertGreater(pt.tone(painter.under)["sat"], base_sat * 0.6)     # 描き重ねの土台に色がある
        self.assertGreater(pt.tone(imgs["下塗り"])["sat"], base_sat * 0.6)    # 下塗りの絵に色が乗っている
        self.assertGreater(pt.tone(got["image"])["sat"], base_sat * 0.3)      # 最後の絵まで色が残る（偽の画家の直しは絵を明るくして色を薄めるので、境は低く置く）
        self.assertEqual(rows["下塗り"]["words"], ["1girl, red scarf"])        # 模型に渡す言葉は頼みの訳だけ

    def test_only_draw_runs_draw_steps_only(self):
        """速い確かめ（only_draw）は、光源の測りのほかは確かめる工程を計画に置かず、描く工程だけを 1 回ずつ流す"""
        got, painter, rows, imgs = self.run_base(only_draw=True)
        checks = [s for s in got["plan"] if s["kind"] != "draw"]
        self.assertEqual([(s["kind"], s["item"]) for s in checks], [("check", "光の向き")])   # 光源の測りだけは残す（影の工程が要る）
        # 描く工程は DRAWS の工程と、アタリの下描き（直し終えたラフに 1 回だけ描き重ねる）
        self.assertEqual(len([s for s in got["plan"] if s["kind"] == "draw"]), len(phases.DRAWS) + 1)
        self.assertIn("下塗り", imgs)

    def test_lines_from_keeps_outline_closed_and_thin(self):
        """色の絵から抜いた線は、暗い面に接する所でも途切れず（閉じた輪郭が閉じたまま）、線を太らせない"""
        import numpy as np
        from PIL import Image, ImageDraw
        from scipy import ndimage
        im = Image.new("RGB", (64, 96), (230, 220, 210))
        d = ImageDraw.Draw(im)
        d.rectangle([16, 12, 48, 84], outline=(0, 0, 0))               # 細い輪郭（1 画素）
        d.rectangle([30, 0, 34, 96], fill=(0, 0, 0))                    # 輪郭を横切る暗い帯
        line = pt.lines_from(im)
        a = np.asarray(line.convert("L"))
        self.assertEqual(int(a.max()), 255)                             # 紙は白
        self.assertEqual(pt.tone(line)["sat"], 0.0)                     # 色は無い
        dark = a < 128
        holes = ndimage.binary_fill_holes(dark) & ~dark
        self.assertGreater(int(holes.sum()), 500, "閉じた輪郭が、帯に接する所で開いた")
        run = dark[48, 10:24]                                           # 左の縦の輪郭を横に切る
        self.assertLessEqual(int(run.sum()), 2, "1 画素の線が太った")
        self.assertTrue(run.any())

    def test_ink_levels_firms_faint_lines(self):
        """線をそろえる: 濃い線と薄い線が混ざった線画でも、薄い線（指の線）を黒まで引き上げる。紙のむらは線にしない。
        前は明るさを伸ばすだけで薄い線が薄いまま残り、外の輪郭だけが太くなって指が消えた"""
        from PIL import Image, ImageDraw
        im = Image.new("RGB", (64, 96), (250, 250, 250))
        d = ImageDraw.Draw(im)
        d.rectangle([10, 0, 13, 96], fill=(10, 10, 10))                  # 濃い線（外の輪郭）
        d.rectangle([30, 0, 32, 96], fill=(150, 150, 150))               # 薄い線（指の線）
        d.rectangle([50, 0, 52, 96], fill=(236, 236, 236))               # 紙のむら
        out = pt.ink_levels(im)
        self.assertLess(out.getpixel((11, 48))[0], 10)
        self.assertLess(out.getpixel((31, 48))[0], 10, out.getpixel((31, 48)))     # 薄い線も黒になる（前は 148 のまま）
        self.assertGreater(out.getpixel((51, 48))[0], 250)                         # 紙のむらは紙に戻る

    def test_ink_levels_makes_pen_lines(self):
        """線をペンの線にそろえる: 灰色の紙は白、薄い線は黒、色の面は紙に戻す。線の無い絵は触らない"""
        from PIL import Image, ImageDraw
        im = Image.new("RGB", (64, 96), (170, 170, 170))                # 灰色の紙
        d = ImageDraw.Draw(im)
        d.rectangle([30, 0, 33, 96], fill=(90, 90, 90))                 # 薄い線
        d.rectangle([40, 40, 60, 60], fill=(200, 30, 40))               # 頼みの色の面（赤いマフラー）
        out = pt.ink_levels(im)
        self.assertGreater(out.getpixel((8, 48))[0], 250)               # 紙は白
        self.assertLess(out.getpixel((31, 48))[0], 30)                  # 線は黒
        self.assertGreater(out.getpixel((50, 50))[0], 250)              # 色の面は紙に戻る
        self.assertTrue(pt.line_like(out))
        blank = Image.new("RGB", (64, 96), (240, 240, 240))
        self.assertIs(pt.ink_levels(blank), blank)

    def test_base_coat_keeps_the_painted_picture_when_lines_are_fine(self):
        """線が埋もれても太ってもいない描き重ねは、そのまま下塗りの絵にする。色の絵の線を消して清書の線を乗せ直す合成は、
        本物の絵で線の周りの色まで埋めて顔と輪郭を潰した（検証 46127844791）"""
        got, painter, rows, imgs = self.run_base(only_draw=True)
        self.assertEqual(list(imgs["下塗り"].getdata()), list(painter.under.getdata()))
        self.assertIn("line_lost", rows["下塗り"]["numbers"])   # 清書の線が色の絵にどれだけ無いかは、記録だけに残す

    def test_base_coat_starts_from_the_base_without_line_layer(self):
        """下塗りの描き重ねの土台は、頼みの言葉そのままの絵（土台）そのもの。清書の線を乗算して敷くと、
        清書の粒・塊・背景の破線が色の絵に焼き付いた（検証 46133315625）"""
        got, painter, rows, imgs = self.run_base(only_draw=True)
        base = colored_figure((64, 96))   # この画家の土台
        self.assertEqual(list(painter.under.getdata()), list(base.getdata()))

    def test_line_fattening_counts_only_new_dark_next_to_lines(self):
        """線の太りは、描き重ねで線のすぐ外側に増えた暗い画素で測る。前からある暗い面（黒い服）は数えない"""
        from PIL import Image, ImageDraw
        line = Image.new("RGB", (64, 96), "white")
        ImageDraw.Draw(line).rectangle([30, 0, 32, 96], fill=(0, 0, 0))            # 3 画素の線
        before = Image.new("RGB", (64, 96), (230, 200, 180))
        ImageDraw.Draw(before).rectangle([33, 0, 64, 96], fill=(30, 30, 60))       # 線の右は初めから黒い服
        ImageDraw.Draw(before).rectangle([30, 0, 32, 96], fill=(0, 0, 0))
        self.assertEqual(pt.line_fattening(line, before, before), 0.0)             # 変わらなければ 0（黒い服は数えない）
        fat = before.copy()
        ImageDraw.Draw(fat).rectangle([22, 0, 29, 96], fill=(20, 20, 20))          # 線の左に 8 画素太った
        self.assertGreater(pt.line_fattening(line, before, fat), phases.LINE_FAT_MOST)


class LineWeightContinuityTest(unittest.TestCase):
    """線の強弱は、1 本の線の濃い所だけを太らせない。濃さにむらのある輪郭で、濃い所だけが飛び飛びに太って
    太い破線になった（検証 46127844791 の線画）"""

    def uneven_outline(self):
        from PIL import Image, ImageDraw
        im = Image.new("RGB", (128, 192), "white")
        d = ImageDraw.Draw(im)
        for k, y in enumerate(range(30, 160, 10)):   # 左右の輪郭を 10 画素ごとに、濃い・薄いを交互に描く
            shade = 20 if k % 2 == 0 else 150
            d.rectangle([40, y, 41, y + 9], fill=(shade, shade, shade))
            d.rectangle([86, y, 87, y + 9], fill=(shade, shade, shade))
        d.rectangle([40, 28, 87, 29], fill=(20, 20, 20))
        d.rectangle([40, 160, 87, 161], fill=(20, 20, 20))
        return im

    def test_uneven_line_is_weighted_as_one_line(self):
        import numpy as np
        im = self.uneven_outline()
        self.assertTrue(pt.line_like(im))
        out, hit = pt.weight_lines(im)
        self.assertGreater(hit, 0)
        lum = pt.luminance(out)
        widths = [int((lum[y, 30:52] < 200).sum()) for y in range(32, 158)]   # 左の輪郭の、行ごとの線の幅
        self.assertGreaterEqual(min(widths), 3, "薄い所が太らずに残った（太い破線になる）")
        self.assertLessEqual(max(widths) - min(widths), 1, widths)            # 濃い所も薄い所も同じ幅で太る
        self.assertTrue(np.all(lum[32:158, 20:30] > 250))                     # 線から離れた紙は変えない


class ShadeSecondSmoothTest(unittest.TestCase):
    """影の 2 段目は、色の付いた背景のある絵に段を付けない。前は人物の真ん中の縦の線と明るさのしきい値で切り、
    髪・顔・服の真ん中に縦の段が、壁のなだらかな明るさの上に縁の輪が出た"""

    def scene(self):
        import numpy as np
        from PIL import Image
        h, w = 192, 128
        yy, xx = np.mgrid[0:h, 0:w]
        wall = 100 + 90 * np.exp(-(((xx - w / 2) / 60.0) ** 2 + ((yy - h / 2) / 95.0) ** 2))   # 真ん中が明るい壁
        a = np.stack([wall * 1.1, wall, wall * 0.8], axis=2)
        a[40:160, 44:84] = (40, 45, 80)                                                         # 紺の服（真ん中に立つ人）
        return Image.fromarray(np.clip(a, 0, 255).astype("uint8"))

    def test_no_vertical_step_and_no_ring(self):
        import numpy as np
        im = self.scene()
        self.assertGreater(float(pt.silhouette(im).mean()), pt.SHADE2_SCENE)   # 紙の無い絵（背景のある絵）
        # 主役の形が読めない背景のある絵には、影を置かない（前は絵の全体を暗くして、壁に横の縞と粒が出た）
        same, none = pt.shade_second(im, {"readable": True, "dx": -30.0, "dy": 0.0})
        self.assertEqual(none, 0)
        self.assertEqual(same.tobytes(), im.tobytes())
        subject = np.zeros((im.height, im.width), bool)
        subject[40:160, 44:84] = True
        out, hit = pt.shade_second(im, {"readable": True, "dx": -30.0, "dy": 0.0}, subject=subject)
        self.assertGreater(hit, 0)
        ratio = pt.luminance(out).astype(float) / np.maximum(pt.luminance(im).astype(float), 1.0)
        step_x = np.abs(np.diff(ratio, axis=1))
        step_y = np.abs(np.diff(ratio, axis=0))
        inside = (slice(46, 154), slice(46, 82))                                 # 服の中（縁は除く）
        self.assertLess(float(step_x[inside].max()), 0.05, "服の真ん中に縦の段が付いた")
        wall_rows = (slice(0, 36), slice(4, 124))                                # 服より上の壁
        self.assertLess(float(step_x[wall_rows].max()), 0.05, "壁に縁の段が付いた")
        self.assertLess(float(step_y[wall_rows].max()), 0.05, "壁に縁の段が付いた")
        self.assertLess(float(ratio[100, 80]), float(ratio[100, 48]))            # 影の側（右）の方が暗い

    def test_subject_mask_keeps_the_background(self):
        import numpy as np
        im = self.scene()
        subject = np.zeros((192, 128), bool)
        subject[40:160, 44:84] = True
        out, hit = pt.shade_second(im, {"readable": True, "dx": -30.0, "dy": 0.0}, subject=subject)
        a, b = np.asarray(im).astype(int), np.asarray(out).astype(int)
        self.assertEqual(int(np.abs(a - b)[~subject].max()), 0)                  # 人物の形が分かるときは、背景を変えない
        self.assertGreater(int(np.abs(a - b)[subject].max()), 0)


class LinesAreUnderdrawingTest(unittest.TestCase):
    """線は下絵として扱い、色で消えてよい。線を残し強める（清書の線を戻す・線の途切れを崩れに数える）のは、
    漫画やイラストなど線を強調する画風の頼みのときだけ（利用者の決まり。検証 46133315625 で、清書の線を
    色の絵に戻すと黒い太線と粒が焼き付いた）"""

    def run_with(self, prompt):
        calls = []
        real = pt.restore_missing_lines

        def spy(source, after):
            calls.append(1)
            return real(source, after)
        painter = LayerBasePainter()
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.9, "max_gap": 0.9}), \
                mock.patch.object(pt, "restore_missing_lines", spy):
            got = phases.draw(painter, prompt, 5, (64, 96), Path(d) / "k", checks=hand_only_checks(bad_times=0))
        return got, calls

    def test_words(self):
        self.assertFalse(phases.wants_strong_lines("1girl, red scarf"))
        self.assertTrue(phases.wants_strong_lines("1girl, manga, red scarf"))
        self.assertTrue(phases.wants_strong_lines("漫画の女の子"))

    def test_default_style_does_not_restore_lines_or_count_gaps(self):
        got, calls = self.run_with("1girl, red scarf")
        self.assertEqual(calls, [], "既定の画風で清書の線を色の絵に戻している")
        self.assertFalse(any("途切れ" in f for f in got.get("final_check", {}).get("flaws", [])), got.get("final_check"))

    def test_manga_keeps_lines(self):
        got, calls = self.run_with("1girl, manga, red scarf")
        self.assertTrue(calls, "漫画の頼みで、清書の線を守る処理が呼ばれていない")


class SmallBoxMendChangedTest(unittest.TestCase):
    """小さい枠の中だけが変わる描き直しを「変わらなかった」と捨てない。
    変わったかの判定が全体の平均だった頃は、枠の中の平均が 5 でも全体では
    DIFF_MIN 未満になり、囲みを広げて描き直す世代が差し込まれていた
    （検証 #44 の手・足の枠直し: inside 4.6〜5.6 に対して mean 0.062〜0.068）"""

    def test_small_box_change_counts_as_changed(self):
        class SmallPainter(FirstPainter):
            def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
                self.log.append(("redraw", seed, kw.get("strength")))
                self.masks = getattr(self, "masks", []) + [mask]
                # 囲みの中だけを一律 2 暗くする（囲みの中の平均は 2、全体の平均は DIFF_MIN 未満。囲みは縁を描き直すために枠より広い）
                from PIL import Image, ImageChops
                darker = ImageChops.subtract(image.convert("RGB"), Image.new("RGB", image.size, (2, 2, 2)))
                return Image.composite(darker, image.convert("RGB"), mask.convert("L"))

        import numpy as np
        painter = SmallPainter()

        class C(hand_only_checks(bad_times=0)):
            @staticmethod
            def hands(image, prompt):
                # 手の枠の中が初めの土台のままなら崩れている（絵の中身で決める。呼んだ回数で決めると、同じ絵の使い回しで答えがずれる）
                first = painter.first
                if first is None or image.size != first.size or pt.line_like(image):
                    return dict(CLEAN_HAND)
                a = np.asarray(image.convert("RGB"))[10:30, 10:30]
                b = np.asarray(first.convert("RGB"))[10:30, 10:30]
                return dict(HAND) if np.array_equal(a, b) else dict(CLEAN_HAND)
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(painter, "1girl, red scarf", 5, (64, 96), Path(d) / "k", checks=C)
        mends = [m for r in got["history"] for m in r.get("mends", []) if m["item"] == "手"]
        self.assertEqual(len(mends), 1)   # 広げ直しの世代が差し込まれていない
        m = mends[0]
        self.assertLess(m["diff"], phases.DIFF_MIN)   # 全体の平均は DIFF_MIN 未満（この条件で起きていた無駄）
        self.assertGreaterEqual(m["inside"], 1.9)     # 囲みの中は確かに変わっている
        self.assertTrue(m["changed"])


class RegionKindMendTest(unittest.TestCase):
    """手・足の直しは、その種類の枠だけを直す。枠を項目の種類で絞らなかった頃は、
    手と足それぞれに同じ 4 枠（手・手・足・足）の直しが作られ、計 8 世代になっていた（検証 #44）"""

    def test_region_mends_filtered_by_kind(self):
        boxes = {"hand": [[24, 40, 30, 50], [34, 40, 40, 50]], "foot": [[24, 78, 30, 88], [34, 78, 40, 88]]}
        boxes_of = boxes
        painter = FirstPainter()

        def still_bad(image, box):
            """その枠がまだ直されていないか。枠の中が初めの土台のままなら直っていない（本物の検品が絵そのものを見るのと同じ作り。
            線の絵は読まない）"""
            import numpy as np
            if painter.first is None or image.size != painter.first.size or pt.line_like(image):
                return False
            a = np.asarray(image.convert("L"), dtype=np.int16)
            b = np.asarray(painter.first.convert("L"), dtype=np.int16)
            x0, y0, x1, y1 = box
            return abs(a[y0:y1, x0:x1].mean() - b[y0:y1, x0:x1].mean()) < 2

        class C:
            @staticmethod
            def request(image, prompt):
                return {"readable": True, "missing": [], "extra": [], "people": [], "body": []}

            @staticmethod
            def body(image, prompt, tags=None):
                return {"readable": True, "bad": [], "avoid": []}

            @staticmethod
            def points(image):
                w, h = image.size
                return {"readable": True, "points": {"left_eye": (w * .45, h * .15), "right_eye": (w * .55, h * .15),
                        "nose": (w * .5, h * .18), "left_ear": (w * .4, h * .15), "right_ear": (w * .6, h * .15),
                        "left_shoulder": (w * .4, h * .27), "right_shoulder": (w * .6, h * .27)}}

            @staticmethod
            def pose(image):
                return {"readable": True, "bad": [], "map": image}

            @staticmethod
            def hands(image, prompt):
                bad, hands, feet = [], [], []
                for j, b in enumerate(boxes["hand"]):
                    if still_bad(image, b):
                        bad.append(f"手 {j + 1}: 指が 6 本")
                        hands.append({"box": list(b), "bad": ["指が 6 本"], "seen": True})
                for j, b in enumerate(boxes["foot"]):
                    if still_bad(image, b):
                        bad.append(f"足 {j + 1}: 形が読めない")
                        feet.append({"box": list(b), "bad": ["形が読めない"], "seen": True})
                return {"readable": True, "bad": bad, "hands": hands, "feet": feet, "faces": []}

        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(painter, "1girl, red scarf", 5, (64, 96), Path(d) / "k", checks=C)
        # 手・足は線画で確かめて直す（アタリでは直さない）
        line = phases.NAMES.index("線画")
        self.assertFalse([s for s in got["plan"] if s["kind"] == "mend" and s["phase"] < line and s["item"] in ("手", "足")])
        steps = [s for s in got["plan"] if s["kind"] == "mend" and s["phase"] == line
                 and (s.get("how") or {}).get("regions") and s["item"] in ("手", "足")]
        self.assertTrue(steps)
        kinds = {"手": "hand", "足": "foot"}
        for s in steps:   # どの直しも、その項目の種類の枠だけを囲む（種類で絞らないと、手の直しに足の枠も入った）
            self.assertEqual({t for _b, t in s["how"]["regions"]}, {kinds[s["item"]]}, s["how"]["regions"])
        boxes = {tuple(b) for s in steps for b, _t in s["how"]["regions"]}
        self.assertEqual(boxes, {tuple(b) for k in ("hand", "foot") for b in boxes_of[k]})   # 4 枠とも直した
        self.assertLessEqual(len(steps), 2 * 4)   # 1 枠に 2 回まで（1 つの工程の直しは 2 回まで）
class DustAuditFixesTest(unittest.TestCase):
    """ゴミ監査（2026-11-27）の 4 つの直し: 出どころの規則・発生源の見張り・
    濃さ戻しでゴミを乗り移らせない・模様の保護。土台（ラフ）の模様は、清書のゴミ取りで
    消さない。土台自身の物差しでゴミになる塊（主役の近くの斑点や隅の孤立点）と、途中で
    新しく出た小さい塊がゴミで、土台を渡しても数えて消す（線は下絵で、線画は奇麗な線にし、
    検品は崩れを逃がさない）"""

    def _scene(self, size=(256, 384)):
        """ラフ画（人物の輪郭）に、雪の点（模様）と、ラフ自身のゴミを足した絵。
        頭の横と体の横の小さい塊（頼みに無い）と隅の孤立点は、主役の外で線から離れた
        ラフ自身のゴミ"""
        from PIL import ImageDraw
        im = sketch(size)
        d = ImageDraw.Draw(im)
        for (x, y) in ((16, 16), (90, 16), (170, 14), (238, 16), (16, 130),
                       (238, 130), (16, 250), (238, 250), (16, 360), (238, 360)):
            d.rectangle([x, y, x + 1, y + 1], fill=(0, 0, 0))   # 雪の点（模様）
        d.rectangle([174, 32, 177, 37], fill=(0, 0, 0))    # 頭の横の小さい塊（ラフ自身のゴミ）
        d.rectangle([174, 120, 175, 125], fill=(0, 0, 0))  # 体の横の短い線の欠片（ラフ自身のゴミ）
        d.rectangle([16, 352, 18, 354], fill=(0, 0, 0))    # ラフ自身のゴミ（隅の孤立点）
        return im

    def test_base_own_dust_stays_dust_with_base(self):
        """出どころの規則: 土台を渡しても、土台自身のゴミ（主役の近くの塊も隅の孤立点も）は
        ゴミのまま数え、消す範囲に入れる。土台を渡さないときと同じ数と枠。模様は守る"""
        scene = self._scene()
        alone = pt.dust(scene)
        self.assertEqual(alone["count"], 3, alone)      # 頭の横・体の横・隅の点（模様は守られる）
        got = pt.dust(scene, base=scene)
        self.assertEqual(got["count"], 3, got)          # 土台を渡しても数え落とさない
        self.assertEqual(sorted(got["boxes"]), sorted(alone["boxes"]), got)
        import numpy as np
        m = np.asarray(pt.dust_mask(scene, base=scene))
        self.assertTrue(m[353, 17] > 0)                 # 隅の孤立点は消す範囲に入る
        self.assertTrue(m[34, 175] > 0)                 # 頭の横の塊も消す範囲に入る
        self.assertTrue(m[122, 174] > 0)                # 体の横の欠片も消す範囲に入る
        self.assertEqual(int(m[17, 17]), 0)             # 雪の点は入らない

    def test_new_blob_not_in_base_is_still_dust(self):
        """土台に無い新しい塊は、土台を渡してもゴミのまま（消す対象）"""
        from PIL import ImageDraw
        scene = self._scene()
        traced = scene.copy()
        ImageDraw.Draw(traced).rectangle([240, 200, 242, 202], fill=(0, 0, 0))   # なぞる途中で出た新しい点
        got = pt.dust(traced, base=scene)
        self.assertEqual(got["count"], 4, got)          # 土台のゴミ 3 個 + 新しい点
        import numpy as np
        m = np.asarray(pt.dust_mask(traced, base=scene))
        self.assertTrue(m[201, 241] > 0)                # 新しい点は消す範囲に入る
        self.assertTrue(m[34, 175] > 0)                 # 土台のゴミ（頭の横の塊）も入る
        self.assertEqual(int(m[17, 17]), 0)             # 雪の点は入らない

    def test_pattern_not_in_base_is_protected_and_lone_blob_is_dust(self):
        """模様の保護: 土台に無くても、同じ大きさの点が広く並べば模様（星・雪）で守る。
        大きさの違う孤立した塊はゴミのまま"""
        from PIL import Image, ImageDraw
        im = Image.new("RGB", (200, 200), (255, 255, 255))
        dr = ImageDraw.Draw(im)
        dr.rectangle([20, 20, 80, 160], fill=(40, 40, 40))   # 主役
        for i in range(12):
            x, y = 120 + (i % 4) * 20, 20 + (i // 4) * 45
            dr.rectangle([x, y, x + 2, y + 2], fill=(30, 30, 30))   # 雪の模様（土台には無い想定で、base は渡さない）
        dr.rectangle([150, 170, 154, 174], fill=(30, 30, 30))       # 模様と大きさの違う孤立した塊
        got = pt.dust(im)
        self.assertEqual(got["count"], 1, got)          # 模様は数えず、孤立した塊だけ

    def test_over_lines_does_not_import_rough_dust(self):
        """濃さ戻し: 土台（ラフ）の暗さを乗せて線の濃さを戻すとき、ラフ自身のゴミは
        線画に乗り移らない。線の濃さ自体は戻る"""
        from PIL import Image, ImageDraw
        rough = sketch((64, 96))
        ImageDraw.Draw(rough).rectangle([4, 4, 5, 5], fill=(0, 0, 0))   # ラフの隅のゴミ
        faded = Image.new("RGB", (64, 96), "white")
        d = ImageDraw.Draw(faded)
        d.rectangle([22, 24, 42, 91], outline=(210, 210, 210), width=1)  # 薄くなった体の輪郭
        d.ellipse([24, 5, 40, 24], outline=(210, 210, 210), width=1)
        out = pt.over_lines(faded, rough)
        self.assertLess(out.getpixel((22, 50))[0], 100)     # 線の濃さは戻っている
        self.assertGreater(out.getpixel((4, 4))[0], 200)    # ラフのゴミは乗り移っていない

    def test_revert_new_specks_keeps_the_mend_change(self):
        """発生源の見張り: 描き直しで新しく出た小さい塊だけを直す前の絵に戻し、
        直しの本題（描いた物）は残す"""
        from PIL import Image, ImageDraw
        before = figure((64, 96))
        after = before.copy()
        d = ImageDraw.Draw(after)
        d.rectangle([28, 30, 36, 34], fill=(220, 40, 40))   # 直しの本題（マフラー）
        for (x, y) in ((2, 2), (60, 2), (2, 92)):           # 散らかった斑点
            d.rectangle([x, y, x + 1, y + 1], fill=(0, 0, 0))
        out, n = pt.revert_new_specks(before, after)
        self.assertEqual(n, 3)
        self.assertEqual(out.getpixel((32, 32)), (220, 40, 40))   # 本題は残る
        for (x, y) in ((2, 2), (60, 2), (2, 92)):
            self.assertGreater(out.getpixel((x, y))[0], 200, (x, y))   # 斑点だけ戻る

    def test_clean_removes_rough_dust_and_new_speck_and_spares_pattern(self):
        """清書（線画工程）: 土台の雪の点（模様）は残り、土台の汚れをなぞった塊（頭の横・体の横）と、
        なぞる途中で出た新しい点は消える。検品の数にも 3 個とも入る。
        大きさは (256, 384)。(64, 96) では線の強弱付けが線を太らせすぎて、ゴミの
        判定そのものが消えてしまう（小さい試験絵での強弱付けの癖）"""
        from PIL import ImageDraw

        def big_scene(size=(256, 384)):
            im = sketch(size)
            d = ImageDraw.Draw(im)
            for (x, y) in ((16, 16), (90, 16), (170, 14), (238, 16), (16, 130),
                           (238, 130), (16, 250), (238, 250), (16, 360), (238, 360)):
                d.rectangle([x, y, x + 1, y + 1], fill=(0, 0, 0))   # 雪の点（模様）
            d.rectangle([174, 32, 177, 37], fill=(0, 0, 0))     # 頭の横の小さい塊（ラフの汚れ）
            d.rectangle([174, 120, 175, 125], fill=(0, 0, 0))   # 体の横の短い線の欠片（ラフの汚れ）
            return im

        scene = big_scene()

        class MarkedPainter(Painter):
            last = ""   # 直前の知らせ（模型に渡す言葉の知らせは除く）。ペンなぞりの描き重ねは「ラフをペンでなぞって」の知らせのすぐ後に来る

            def paint(self, prompt, seed, on_step=None, **kw):
                self.log.append(("paint", seed, self.steps, "base" in kw and kw["base"] is not None, kw.get("size")))
                return scene.copy()

            def refine(self, prompt, seed, image, strength=0.5, on_step=None, on_preview=None):
                self.log.append(("refine", seed, strength))
                out = image.copy()
                # ペンなぞり: ラフの塊をそのままなぞり、新しいゴミが 1 個入る。模型に渡す言葉は工程によらず頼みの訳だけなので、
                # ペンなぞりは言葉ではなく直前の知らせで見分ける
                if self.last.startswith("ラフをペンでなぞって"):
                    ImageDraw.Draw(out).rectangle([232, 352, 235, 355], fill=(0, 0, 0))
                return out

        C = hand_only_checks(bad_times=0)
        painter = MarkedPainter()

        def say(m):
            if not m.startswith(phases.WORDS_NOTE):
                painter.last = m
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(painter, "1girl, red scarf, 線画", 5, (256, 384), Path(d) / "k", say=say, checks=C)
        img = got["image"]
        self.assertLess(img.getpixel((17, 17))[0], 128)     # 雪の点は残っている（消されれば紙の白になる。線をそろえる処理で端の画素は少し薄くなる）
        self.assertLess(img.getpixel((239, 17))[0], 128)    # 雪の点（右上）も残っている
        self.assertGreater(img.getpixel((175, 34))[0], 200)   # ラフの汚れをなぞった頭の横の塊は消えている
        self.assertGreater(img.getpixel((174, 122))[0], 200)  # 体の横の欠片も消えている
        self.assertGreater(img.getpixel((233, 353))[0], 200)  # 新しい点も消えている
        rows = {r["phase"]: r for r in got["phases"]}
        self.assertEqual(rows["線画"]["numbers"]["dust"], 3, rows["線画"])   # 清書の数は、ラフの汚れ 2 個と新しい点 1 個

    def test_missing_thing_mend_keeps_only_the_box(self):
        """アタリの描かれていない物の直し（土台の囲みの中の描き直し）: 描かれていない物を描く本題は残り、
        描き直しが囲みの外に散らかした斑点は残らない（囲みの外は 1 画素も変えない）。
        前は構図の直しで絵全体を描き重ね、散らかった斑点だけを直す前の絵に戻していた"""
        import numpy as np
        from atelier.ai import thinker

        class ScatterPainter(Painter):
            def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
                self.log.append(("redraw", seed, kw.get("strength")))
                from PIL import ImageDraw
                out = image.convert("RGB").copy()
                d = ImageDraw.Draw(out)
                d.rectangle([28, 30, 36, 34], fill=(220, 40, 40))   # マフラー（直しの本題）
                for (x, y) in ((2, 2), (60, 2), (2, 92), (60, 92), (58, 50)):
                    d.rectangle([x, y, x + 1, y + 1], fill=(0, 0, 0))   # 散らかった斑点（本物の模型も絵全体を返す）
                return out

        def has_red(im):
            a = np.asarray(im.convert("RGB"), dtype=np.int16)
            return int(((a[..., 0] > 150) & (a[..., 1] < 100) & (a[..., 2] < 100)).sum()) > 10

        class C:
            @staticmethod
            def request(image, prompt):
                # 赤いマフラーが絵に無ければ描かれていない（絵の中身で決める）
                return {"readable": True, "missing": [] if has_red(image) else ["red scarf"], "extra": [], "people": [], "body": []}

            @staticmethod
            def body(image, prompt, tags=None):
                return {"readable": True, "bad": [], "avoid": []}

            @staticmethod
            def points(image):
                w, h = image.size
                return {"readable": True, "points": {"left_eye": (w * 0.45, h * 0.15), "right_eye": (w * 0.55, h * 0.15),
                                                     "nose": (w * 0.5, h * 0.18), "left_ear": (w * 0.4, h * 0.15),
                                                     "left_shoulder": (w * 0.4, h * 0.27), "right_shoulder": (w * 0.6, h * 0.27)}}

            @staticmethod
            def pose(image):
                return {"readable": True, "bad": [], "map": image}

            @staticmethod
            def hands(image, prompt):
                return dict(CLEAN_HAND)

        painter = ScatterPainter()
        # 思考の模型が置き場（首の周り）を答える。囲みはその枠の中だけ
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}), \
                mock.patch.object(thinker, "ask_place", lambda prompt, thing, model="auto": (0.4, 0.28, 0.6, 0.4)):
            got = phases.draw(painter, "1girl, red scarf", 5, (64, 96), Path(d) / "k", checks=C)
        edits = [e for e in got["edits"] if e["item"] == "描かれていない物"]
        self.assertTrue(edits, got["history"])
        mends = [m for r in got["history"] if r["phase"] == "アタリ" for m in r.get("mends", []) if m.get("item") == "描かれていない物"]
        self.assertTrue(any(m["changed"] and m["outside"] == 0 for m in mends), mends)
        x0, y0, x1, y1 = edits[0]["box"]
        for (x, y) in ((2, 2), (60, 2), (2, 92), (60, 92), (58, 50)):
            self.assertFalse(x0 <= x < x1 and y0 <= y < y1, (x, y, edits[0]["box"]))   # 斑点の所は囲みの外
        self.assertTrue(x0 <= 32 < x1 and y0 <= 32 < y1, edits[0]["box"])   # マフラーの所は囲みの中
