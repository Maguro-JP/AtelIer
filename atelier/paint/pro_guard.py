"""Pro モードが描いている間に、設計（atelier/ai/pro_design.py）に反する操作を例外にする見張り。

設計に反する直しが入るたびに別の所が壊れたので、守らせたい決まりを文で頼まず、実行の手前で止める。
見張るのは Pro の処理が動いている間（drawing() の中）だけで、利用者が自分でレイヤーを選ぶ・隠す・貼るのは止めない。

drawing() の中で例外にする操作:
- 画素を筆以外で置く: 筆の見せ方の paint_into（brush_reveal.Player.show に渡す）、レイヤーの絵の差し替え（Layer.image への代入。
  中身が同じ色一色どうし（白紙の大きさを合わせる）は画素を置かないので通す）、絵の貼り付け（Canvas.paste_image・paste_layer）。
  例外は 1 つだけ: 色の工程を 1 色ずつの筆（atelier/paint/replay_job.py）で塗るとき、replay_paint() で道具の作業の
  レイヤーに、筆の形で置いた所までの画素を写すこと（ほかのレイヤーには写せない）
- レイヤーの表示の切り替え（Layer.visible の値を変える。確かめる間に隠して出す、も含む）。
  例外は 2 つだけ: 清書から後の工程に移るときに、ラフ画とアタリを retire_sketches() で 1 回だけ隠すこと
  （設計: ラフ画とアタリは線画までの物で、清書から後は合成に入れない。隠したら出し直さない）と、線を強調しない画風で、
  清書を描き終えたあとに線画を retire_line_art() で 1 回だけ隠すこと（塗り以降は何も隠さず、上から塗り重ねる）
- 利用者の選択の変更（Canvas.select で別のレイヤーを選ぶ）

drawing() を抜けるときに確かめること（中で 1 回ずつ見張れない物）:
- 利用者の選んだレイヤーが、選んだままか（レイヤーを差し込んで番号がずれ、別のレイヤーを指していないか）
- 始めからあったレイヤー（Pro が立てたレイヤーを除く）の並び・表示・画素が変わっていないか（今ある絵を白紙に戻さない）。
  描き終わりに前の絵を外すとき、利用者が描き足したレイヤーを描き足した分だけの物に替えるのは stand_in() だけ（元のレイヤーの画素は変えない）

例外はその場で投げ、同じ内容を VIOLATIONS にも残す。例外を広く受け止める所（工程の用意の失敗を知らせて次へ進む所など）で
握りつぶされても、試験と知らせから違反が見えるようにするため。
"""
from __future__ import annotations

import sys
import threading
from collections import deque
from contextlib import contextmanager

VIOLATIONS: deque = deque(maxlen=500)   # 起きた違反（何が、どの関数で）。古い物から捨てる
RAISE = True   # 違反を例外にする。試験が 1 回の流れの違反を全部集めるときだけ、記録だけにして最後まで流す

_LOCAL = threading.local()   # Pro の処理は画面の糸で動く。裏の糸の操作を見張りに巻き込まない


class ProDesignViolation(RuntimeError):
    """Pro が描いている間に、設計に反する操作が呼ばれた"""


def _armed() -> dict:
    got = getattr(_LOCAL, "armed", None)
    if got is None:
        got = _LOCAL.armed = {}
    return got


def _culprit() -> str:
    """違反した操作を呼んだ関数（見張りと見張られる部品の外で一番近い物）"""
    skip = (__file__, "canvas.py", "brush_reveal.py", "contextlib.py")
    f = sys._getframe(1)
    while f is not None:
        name = f.f_code.co_filename
        if not any(name.endswith(s) for s in skip) and "dataclasses" not in name and "<string>" not in name:
            module = f.f_globals.get("__name__", "?")
            return f"{module}.{f.f_code.co_name}"
        f = f.f_back
    return "?"


def violate(what: str):
    """違反を残して例外にする"""
    where = _culprit()
    VIOLATIONS.append({"what": what, "where": where})
    if not RAISE:
        return
    raise ProDesignViolation(f"Pro の設計に反します: {what}（{where}）")


def active(canvas) -> bool:
    return id(canvas) in _armed()


def _canvas_of_layer(layer):
    for state in _armed().values():
        if any(layer is item for item in state["canvas"].layers):
            return state["canvas"]
    return None


def _flat_color(img):
    """絵が 1 色だけならその色（ARGB の数）、違えば None"""
    import numpy as np
    from PySide6.QtGui import QImage
    if img is None or img.isNull():
        return None
    im = img.convertToFormat(QImage.Format_ARGB32)
    data = np.frombuffer(im.constBits(), np.uint32, count=im.width() * im.height())
    return int(data[0]) if data.size and bool((data == data[0]).all()) else None


def _same_pixels(old, new) -> bool:
    if old is new:
        return True
    try:
        if old.cacheKey() == new.cacheKey():
            return True
    except AttributeError:
        return False
    if old.size() == new.size() and old.convertToFormat(new.format()) == new:
        return True
    a, b = _flat_color(old), _flat_color(new)
    return a is not None and a == b


def _hook(cls, name: str, make):
    """cls.name を見張りの口で包む。包んだ物が外されていたら（試験の差し替えが元に戻したなど）包み直す"""
    current = cls.__dict__.get(name) or getattr(cls, name)
    if getattr(current, "_pro_guard", False):
        return
    wrapped = make(current)
    wrapped._pro_guard = True
    wrapped.__name__ = getattr(current, "__name__", name)
    wrapped.__doc__ = getattr(current, "__doc__", None)
    setattr(cls, name, wrapped)


def install():
    """見張りの口を部品に付ける。部品の側には何も書かず、見張りの決まりをこのファイル 1 か所に置く。
    drawing() に入るたびに呼び、外れていた口だけを付け直す"""
    from atelier.paint import brush_reveal
    from atelier.paint.canvas import Canvas, Layer

    def setattr_guard(plain):
        def guarded(self, name, value):
            if name in ("image", "visible") and _armed() and name in self.__dict__:
                if _canvas_of_layer(self) is not None:
                    old = self.__dict__[name]
                    retiring = name == "visible" and not value and getattr(_LOCAL, "retiring", None) is self
                    if name == "visible" and bool(old) != bool(value) and not retiring:
                        violate(f"レイヤー「{self.name}」の表示を{'出しました' if value else '隠しました'}")
                    if name == "image" and getattr(_LOCAL, "replaying", None) is self:
                        pass   # replay_paint の口（色の工程の Plus の筆が置いた画素。道具の作業のレイヤーだけ）
                    elif name == "image" and not _same_pixels(old, value):
                        violate(f"レイヤー「{self.name}」の絵を差し替えました（setImage）")
            plain(self, name, value)
        return guarded
    _hook(Layer, "__setattr__", setattr_guard)

    def refuse(what):
        def make(real):
            def guarded(self, *a, **k):
                if active(self):
                    violate(what)
                return real(self, *a, **k)
            return guarded
        return make
    _hook(Canvas, "paste_image", refuse("絵を貼り付けました（paste_image）"))
    _hook(Canvas, "paste_layer", refuse("レイヤーを貼り付けました（paste_layer）"))

    def select_guard(real):
        def guarded(self, i):
            if active(self) and i != self.current:
                violate(f"利用者の選んだレイヤーを替えました（select {self.current} → {i}）")
            return real(self, i)
        return guarded
    _hook(Canvas, "select", select_guard)

    def show_guard(real):
        def guarded(self, *a, **k):
            if k.get("paint_into") is not None and active(getattr(self, "canvas", None)):
                violate("筆で描かずに、出来た絵をレイヤーへ写しました（paint_into）")
            return real(self, *a, **k)
        return guarded
    _hook(brush_reveal.Player, "show", show_guard)


def replay_paint(canvas, layer, image):
    """色の工程の Plus の筆（atelier/paint/replay_job.py）が置いた所までの画素を、layer に写す。見張りが通すのは、
    layer がいま道具の作業で描いているレイヤー（canvas.tool_work_layer）のときだけ"""
    i = canvas.tool_work_layer()
    if i < 0 or canvas.layers[i] is not layer:
        violate(f"道具の作業のレイヤーでない「{layer.name}」に、色の工程の筆の画素を写しました")
    _LOCAL.replaying = layer
    try:
        layer.image = image
    finally:
        _LOCAL.replaying = None


def replay_paint_rect(canvas, layer, image, x: int, y: int):
    """replay_paint と同じ決まりで、layer の (x, y) から image（QImage）の大きさの四角だけを、image の画素に置き換える。
    筆が置いた所を囲む四角だけを写す（絵全体を毎コマ写さない）"""
    from PySide6.QtGui import QPainter
    i = canvas.tool_work_layer()
    if i < 0 or canvas.layers[i] is not layer:
        violate(f"道具の作業のレイヤーでない「{layer.name}」に、色の工程の筆の画素を写しました")
    p = QPainter(layer.image)
    try:
        p.setCompositionMode(QPainter.CompositionMode_Source)
        p.drawImage(int(x), int(y), image)
    finally:
        p.end()


def retire_sketches(live: dict, kind: str) -> list:
    """kind（工程かレイヤーの名前）が清書から後の工程なら、ラフ画とアタリのレイヤー（live の中の物）を隠す。返りは隠した名前。
    工程の移り目に 1 回だけ隠し、出し直さない。見張りが通すのはこの口の、設計の表で清書から後に残さない工程（SKETCHES）を
    隠すことだけ（確かめる間に隠して出す往復は、今までどおり例外）"""
    from atelier.ai import pro_design as design
    from atelier.paint import pro_layers
    got, clean = design.phase(kind), design.phase(design.CLEAN)
    if got is None or got.order < clean.order:
        return []
    hidden = []
    for name in pro_layers.with_mends(design.SKETCHES, live):
        layer = live.get(name)
        if layer is None or not layer.visible:
            continue
        _LOCAL.retiring = layer
        try:
            layer.visible = False
        finally:
            _LOCAL.retiring = None
        hidden.append(name)
    return hidden


def retire_line_art(layers: list) -> list:
    """清書を描き終えたあとに、清書の元になった線画のレイヤー（layers。線画と、その直し・前の物）を隠す。返りは隠した名前。
    線画の線は、清書の筆が通った所から順に消えていて、手本の線はどれも清書に描けている（under_fade）。線の工程の中で隠し終えるので、
    塗りに入ってからは何も隠さない（B-822）。1 回だけ隠し、出し直さない"""
    hidden = []
    for layer in layers:
        if not layer.visible:
            continue
        _LOCAL.retiring = layer
        try:
            layer.visible = False
        finally:
            _LOCAL.retiring = None
        hidden.append(layer.name)
    return hidden


def stand_in(canvas, old, new):
    """始めからあった利用者のレイヤー old を、描き終わりに、利用者が描き足した分だけの絵を持つ同じ番号のレイヤー new に置き換える。
    old の画素には触らない。new も利用者の物なので、置いたあとは old と同じに見張る（並び・表示・画素・選択）。
    番号・表示が違う物、描き足していない所に画素のある物は、置き換えではないので違反にする"""
    from atelier.paint import hand_ink
    i = next((i for i, x in enumerate(canvas.layers) if x is old), None)
    if i is None or new.uid != old.uid or new.visible != old.visible or hand_ink.beyond(new.image, old):
        violate(f"始めからあったレイヤー「{old.name}」を、利用者の描いた物でない絵に置き換えました")
        return
    canvas.layers[i] = new
    state = _armed().get(id(canvas))
    if state is not None:
        from PySide6.QtGui import QImage
        state["before"] = [(new, new.visible, QImage(new.image)) if entry[0] is old else entry for entry in state["before"]]
        if state["selected"] is old:
            state["selected"] = new


def _snapshot(canvas) -> dict:
    """始めの選択と、始めからあったレイヤーの表示と絵（Qt の暗黙の共有で持つので写さない。描かれたら絵が分かれる）"""
    from PySide6.QtGui import QImage
    layers = list(canvas.layers)
    selected = layers[canvas.current] if 0 <= canvas.current < len(layers) else None
    return {"canvas": canvas, "depth": 0, "selected": selected,
            "before": [(layer, layer.visible, QImage(layer.image)) for layer in layers]}


def _check_exit(state, made: list):
    canvas = state["canvas"]
    layers = list(canvas.layers)
    selected = state["selected"]
    if selected is not None and any(selected is x for x in layers):
        now = layers[canvas.current] if 0 <= canvas.current < len(layers) else None
        if now is not selected:
            violate(f"利用者の選んだレイヤー「{selected.name}」から「{getattr(now, 'name', '?')}」へ選択が動きました")
    own = [entry for entry in state["before"] if not any(entry[0] is m for m in made)]
    kept = [entry for entry in own if any(entry[0] is x for x in layers)]
    order = [next(i for i, x in enumerate(layers) if x is entry[0]) for entry in kept]
    if order != sorted(order):
        violate("始めからあったレイヤーの並びを動かしました")
    for layer, visible, image in kept:
        if layer.visible != visible:
            violate(f"始めからあったレイヤー「{layer.name}」の表示を変えました")
        if not _same_pixels(image, layer.image):
            violate(f"始めからあったレイヤー「{layer.name}」の画素を変えました（今ある絵には描かない）")


@contextmanager
def drawing(canvas):
    """この中は Pro の処理が canvas に描いている間。入れ子にしてよい（一番外を抜けるときに確かめる）"""
    if canvas is None or not hasattr(canvas, "layers"):
        yield
        return
    install()
    armed = _armed()
    key = id(canvas)
    state = armed.get(key)
    if state is None:
        state = armed[key] = _snapshot(canvas)
    state["depth"] += 1
    ok = False
    try:
        yield
        ok = True
    finally:
        state["depth"] -= 1
        if state["depth"] == 0:
            del armed[key]
            before = state["before"]
            made = _made(canvas)
            made.extend(x for x in canvas.layers if not any(x is entry[0] for entry in before)
                        and not any(x is m for m in made))
            if ok:
                _check_exit(state, made)


def _made(canvas) -> list:
    """Pro が立てたレイヤー（並びと画素を利用者の物として見張らない）。窓の同じ canvas に 1 つ"""
    got = getattr(canvas, "_pro_guard_made", None)
    if got is None:
        got = []
        canvas._pro_guard_made = got
    return got


def adopt(canvas, layers):
    """一時停止した回を再開するとき、その回で Pro が立てたレイヤーを、続きの回でも Pro が立てた物として覚え直す。
    再開は同じ回の続きで、途中まで描いた工程のレイヤー（道具が止まった影など）に続きを描く。覚え直さないと、
    始めからあった利用者のレイヤーとして見張り、続きを描くと設計違反で止まった"""
    if canvas is None:
        return
    made = _made(canvas)
    made.extend(x for x in layers if x is not None and not any(x is m for m in made))


def forget(canvas):
    """新しい回を始めるときに、前の回で Pro が立てたレイヤーの覚えを捨てる（前の回の絵は、次の回では利用者の絵）"""
    if canvas is not None:
        canvas._pro_guard_made = []
