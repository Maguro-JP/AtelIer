"""結果の置き方、止める処理、裏の処理の後片付け、進みの表示"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication
from atelier.app.window.constants import TOOLS
from atelier.app.window.jobs import Job
from atelier.app.window.jobs import PAUSED_HEAD
from atelier.app.window.jobs import Task
from atelier.ui.icons import icon
from atelier.app.window.pro_tool_draw import ProToolDrawMixin
from pathlib import Path
import sys
import time


def _stage_layer_content(kind, fitted, below, fill, exact):
    """色の工程の絵から、その種類のレイヤーに置く中身を求める（重い。832×1216 で 3 秒ほど）。
    画面のスレッドの外でも呼べるように、レイヤーや窓には触らない（PIL と numpy だけ）"""
    from atelier.paint import pro_layers as pro
    wanted = pro.layer_target(kind, fitted, below, fill, by_edges=not exact)
    # 影・明暗は明度の効果だけ（黒か白の膜）。工程の絵の色相の違いは仕上げの側が持つ（#449）
    return (pro.light_layer(wanted, below) if kind in pro.LIGHT_KINDS
            else pro.paint_layer(wanted, below, exact=exact))


class _StageInputs(Exception):
    """Plus の工程の下見で、置く中身の計算に渡す物（下の見え方など）を受け取ったら、置かずに戻る印"""

    def __init__(self, args):
        super().__init__("stage inputs")
        self.args = args


def _same_inputs(a, b) -> bool:
    """置く中身の計算に渡す物（種類、工程の絵、下の見え方、塗りの絵、色を合わせるか）が画素まで同じか"""
    def same(x, y):
        if x is None or y is None:
            return x is y
        return x.mode == y.mode and x.size == y.size and x.tobytes() == y.tobytes()
    return (a[0] == b[0] and a[4] == b[4] and same(a[1], b[1]) and same(a[2], b[2]) and same(a[3], b[3]))


class ResultsAndProgressMixin(ProToolDrawMixin):
    """結果の置き方、止める処理、裏の処理の後片付け、進みの表示（Window が継承する）"""

    def show_preview(self, img):
        """AI が描いている途中の絵を、Pro モードで描いている回だけキャンバスの上に筆で描き込んで見せ、タイムラプスにも残す。
        描き終えたあとに遅れて届いた途中の絵は捨てる（仕上がった絵を隠さない）。
        途中の様子を見せるのは Pro モードで描いている回だけ。AI モード・Select モード・直しの回は、普通の生成 AI と同じく
        途中の絵をキャンバスにもポップアップにも出さず、仕上がった絵を 1 回で置く（on_one → place）"""
        if self.thread is None:
            return
        from atelier.ai.phases import BASE_TAG
        if BASE_TAG in getattr(img, "info", {}):
            # 土台の絵は見せ方の決まりで出さない。窓では一切表示せず、取ってもおかない
            return
        from atelier.ai.phases import NO_PREVIEW, PHASE_TAG
        if PHASE_TAG in getattr(img, "info", {}):
            if (img.info[PHASE_TAG] or {}).get("phase") in NO_PREVIEW:
                # 目的の工程の絵はキャンバスへ出さない（描かない工程）。工程の側でも渡さないが、万一届いても窓で受け止める。
                # ラフ画・アタリ・線画から先の絵は、工程ごとのレイヤーに筆で描き込む（show_phase_work）
                return
            from atelier.paint import pro_guard
            # Pro の工程の絵を置く間は、設計に反する操作（筆を通さない画素、表示の切り替え、選択の変更）を例外にする。Plus は別の見せ方
            with pro_guard.drawing(self.canvas if self._pro_tool_way() else None):
                self.show_phase_work(img, img.info[PHASE_TAG])
            return
        box = getattr(self, "_pick_box", None)
        if box is not None and box.ready():
            # 案を選ぶ窓にもう案が出ている間は、キャンバスには選んだ案を出している。次の案の途中の絵で上書きしない
            return
        pro = self._pro_drawing()
        if not pro:
            # AI モード・Select モード・直しの途中の絵は、キャンバスにもポップアップにも出さない。途中の絵を重ねると、
            # 1 回で出るはずの絵が何度も描き変わって「まだ描いている」ように見えた（魅せるのは Pro モードだけ）。
            # 前の Pro モードの回の筆がまだ動いていれば終わらせる（残すと、筆の次のコマが仕上がった絵を上書きする）
            self._reveal_end()
            self.recorder.add(img)   # タイムラプスの記録は今までどおり残す
            return
        if self._pro_tool_way():
            # 道具で描く Pro の回は、拡散の途中の絵をなぞって見せない（完成に向かう絵を筆の跡からのぞかせる見せ方はしない）。
            # 道具の手本は工程の絵（show_phase_work）と描き終わりの絵（tool_draw_final）だけ。
            # タイムラプスには道具で描いたキャンバスだけを残す（_tool_phase_changed）。模型の途中の絵は描いた物ではない
            return
        # Pro モードで描いている途中の絵は筆で描き込む様子を見せる。裏で描いていても、画面上は今筆が動いているようにする。
        # 途中の絵は次々届くので移りは短くして筆を動かし続ける。工程の絵を筆で見せている最中は邪魔しない。
        player = getattr(self, "_phase_player", None)
        if player is not None and player.active():
            pass
        else:
            try:
                from atelier.app.window.image_convert import qimage_to_pil
                from atelier.paint.brush_reveal import Player
                if player is None:
                    player = Player(self.canvas)
                    self._phase_player = player
                before = player.visible()
                if before is None:
                    before = qimage_to_pil(self.canvas.flatten()) if self.canvas.layers else None
                from atelier.ai.phases import TOOL_TAG
                # 描く側が付けた今の工程の画材（線画なら細いペン）。印の無い途中の絵（前の版の描き手）は今までの筆のまま
                player.show(before, img, keep=True, tool=getattr(img, "info", {}).get(TOOL_TAG))
            except Exception:   # noqa: BLE001  見せ方の失敗で描く流れを止めない（途中の絵はキャンバスに重ねない）
                pass
        self.recorder.add(img)

    PRO_LAYERS = ("紙", "構図ラフ", "アタリ", "描き込みラフ", "線画", "清書", "塗り", "細部", "影", "落ち影", "明暗", "ハイライト", "仕上げ", "トーン")   # Pro モードの 1 枚のレイヤー（下から。atelier/paint/pro_layers.py）

    def _player(self):
        """筆の見せ方（brush_reveal.Player）。窓に 1 つ。失敗したときは知らせを 1 行出す"""
        player = getattr(self, "_phase_player", None)
        if player is None:
            from atelier.paint.brush_reveal import Player
            player = self._phase_player = Player(self.canvas)
        if getattr(player, "on_fail", None) is None:
            player.on_fail = self._brush_failed
        return player

    def _brush_failed(self, why: str):
        """筆の見せ方が失敗した。絵はもうレイヤーにあるので消さず、見せられなかったことだけを 1 行知らせる（1 回の描画で 1 度）"""
        if getattr(self, "_mandatory_pro_ack", None) is not None:
            return  # The mandatory worker reports a held phase, not an installed layer.
        key = (id(getattr(self, "job", None)), why)
        if getattr(self, "_brush_told", None) == key:
            return
        self._brush_told = key
        self.say(f"筆で描き込む様子を見せられませんでした（{why}）。絵はレイヤーに置いてあります")

    def _pro_reset(self):
        """新しい回を始める。Pro モードのレイヤー（紙・ラフ画・アタリ・線画・清書・塗り）と元の工程の絵の覚えを空にする（回ごとに新しく足す）。
        描く回を始める所すべて（_draw_now、加工の _start_job、resume_paused）で呼ぶ。覚えが前の回のまま残ると、
        _put_pro_final が AI モードの回の絵まで前の回の紙・線画・塗りの中に入れ、「AI の絵 n」のレイヤーへの置き換えにならなかった"""
        self._pro_layers, self._pro_src, self._pro_lost = {}, {}, []
        self._under_drop()   # 前の回の工程が、描いている間だけ薄くしていた下の線（_under_begin）
        self._pro_drawn = set()   # 今の絵で描いた工程（レイヤーの種類）。隠した工程のレイヤーが、この絵の物か前の絵の物かの見分け（B-696）
        self._pro_made = set()   # この回に道具が立てたレイヤーの番号（Layer.uid）の全部。消えた物も忘れない（_pro_added で利用者の物と見分ける）
        self._pro_left = {}   # 見張りが捨てて、まだ上から塗っていない工程（種類 → 工程の入り口の絵。pro_tool_draw）
        self._pro_rounds = {}   # 工程ごとの、この絵で描いた回数（描く様子の速さの表 tool_motion.stage_speed の初回・直しの見分け）
        self._pro_keep_lines = False   # 線を強調する画風の回だけ True（工程の印の keep_ink。pro_tool_draw）
        from atelier.paint import pro_guard
        pro_guard.forget(getattr(self, "canvas", None))   # 前の回で Pro が立てたレイヤーは、この回では利用者の絵として見張る
        self._pro_tool_used = False
        self._pro_draw_on_layer = False
        self._pro_undo = None   # この回の初めの 1 枚で積んだ「元に戻す」の 1 手（_put_pro_final が描き終わりの置き換えとまとめる）
        # 描く前からあったレイヤーの番号（Layer.uid）。描き終わりの置き換えで外すのはこれだけ（_pro_added）。描き始めに覚える。
        # 最初の工程のレイヤーを置くとき（筆を上げたあと）に覚えると、構図ラフの間に足した物が前の絵の物に数えられて消えた（B-710）
        canvas = getattr(self, "canvas", None)
        self._pro_prior = frozenset(layer.uid for layer in canvas.layers) if canvas is not None else None
        self._pro_prior_at = getattr(canvas, "document_epoch", None)   # 覚えたときの作品の番号。初めの 1 枚を置くまで持つ（_pro_put）
        self._pro_tool = None   # この回で最後に届いた工程の絵の画材。描き終わりの絵はこの画材の筆で描き込む（_reveal_placed）
        self._pro_last_kind = None   # この回で最後に届いた工程のレイヤーの種類。清書に入った移り目を見分ける（_retire_sketches）

    def _pro_watch(self, again: bool = False):
        """描く前からあるレイヤーに、利用者が描き足した画素を覚え始める。描き終わりに前の絵を外すとき、描き足した分だけを残す
        （前はレイヤーごと外し、描いている間に「レイヤー 1」へ描いた線が消えた。B-752）。
        新しく描き始める所だけで呼ぶ。加工と再開でも呼ぶと、止める前に描き足した物の覚えが消える。
        again は途中で並びを覚え直したとき。もう覚えているレイヤーは、そのまま続ける"""
        from atelier.paint import hand_ink
        for layer in self.canvas.layers:
            if layer.uid in self._pro_prior and (not again or layer.hand is None or layer.hand.base is None):
                hand_ink.start(layer, keep_base=True)

    def _pro_know_prior(self):
        """この回の初めの工程のレイヤーを置く前に呼ぶ。描き始めに覚えた並びのまま使い（途中で足した物を前の絵の物にしない）、
        それまでに別の作品に替わっていれば覚え直す"""
        canvas = self.canvas
        if getattr(self, "_pro_prior", None) is None or getattr(self, "_pro_prior_at", None) not in (None, canvas.document_epoch):
            self._pro_prior = frozenset(layer.uid for layer in canvas.layers)
            self._pro_watch(again=True)
        self._pro_prior_at = None

    def _pro_keep_paused(self, k=None):
        """一時停止した回の Pro のレイヤーの覚えを、一時停止の鍵ごとに残す。resume_paused は回を始めるときに _pro_reset で覚えを空にするので、
        残さないと再開した回が止める前のラフ画・アタリ・線画・清書を知らず、その上に白い紙を重ねて塗りに線ごと入れ、描き終わりにそれらのレイヤーを捨てた"""
        k = k or getattr(getattr(self, "job", None), "paused", None)
        live = self._pro_live()
        if k and live:
            kept = getattr(self, "_pro_paused", None) or {}
            # 初めの 1 枚で積んだ「元に戻す」の 1 手も残す。残さないと、再開した回の描き終わりの置き換えがその 1 手にまとまらず
            # （_merge_pro_undo）、別の 1 手になって、元に戻す 1 回では置き換えだけが戻り、Pro のレイヤーが残った
            kept[k] = (dict(live), dict(getattr(self, "_pro_src", None) or {}), getattr(self, "_pro_undo", None),
                       dict(getattr(self, "_pro_left", None) or {}), set(getattr(self, "_pro_drawn", None) or ()),
                       list(getattr(self, "_pro_lost", None) or []),   # 消したあとで止めても、再開してから元に戻せば工程のレイヤーに戻す
                       getattr(self, "_pro_prior", None), set(getattr(self, "_pro_made", None) or ()))
            self._pro_paused = kept
            # 止めたときの並び・控えと、止める前にもう消えていた工程。止めている間に元に戻すで消えた物だけを見分けて戻すのに使う（_pro_undone_back）
            from atelier.paint.canvas import seen_mark
            looks = getattr(self, "_pro_paused_look", None) or {}
            looks[k] = ([x.uid for x in self.canvas.layers], {x.uid: (x.put_backs, x.share()) for x in live.values()},
                        {x.uid for _k, x, _src in getattr(self, "_pro_lost", None) or []}, seen_mark())
            self._pro_paused_look = looks

    def _pro_paused_more(self, k: str):
        """止めたあとも筆が順番待ちの残りを引き、直しのレイヤーを足していることがある。再開で覚えを空にする前に、鍵 k の覚えへ足す
        （足さないと、続きが直しのレイヤーを知らず、同じ線を同じ名前のレイヤーにもう一度引く）"""
        got = (getattr(self, "_pro_paused", None) or {}).get(k)
        live = self._pro_live()
        if got and any(x is y for x in live.values() for y in got[0].values()):   # 今の覚えが、この鍵の回の物
            got[0].update(live)
            if len(got) > 5:   # 止めたあとに消えて、同じ種類の新しいレイヤーに入れ替わった物も
                got[5][:] = [x for x in self._pro_lost if not any(x[1] is y for y in got[0].values())]

    def _pro_paused_live(self, k: str) -> bool:
        """一時停止の鍵 k で残した Pro のレイヤーが、まだキャンバスにあるか（元に戻すや新規で消えていれば偽）"""
        got = (getattr(self, "_pro_paused", None) or {}).get(k)
        return bool(got) and any(any(l is x for x in self.canvas.layers) for l in got[0].values())

    def _pro_undone_back(self, k: str):
        """止めている間の「元に戻す」で、後の工程のレイヤーだけが消えていれば戻す。道具で描く回は工程ごとに 1 手を積むので、1 回戻すと
        最後の工程だけが消えて前の工程は残る。続きは消えた工程を済んだ物として進むので、戻さないと欠けたままになった。
        やり直すで戻せればその手で戻し、戻したあとに何か描いてあれば、利用者の物はそのままに、消えた工程のレイヤーだけを足す。
        利用者が消した・結合したレイヤーは、消す前の並びが元に戻すに残っているので、ここでは戻さない（_pro_resume が知らせる）。
        止める前にもう消えていた工程も、描いている間に利用者が戻した物なので戻さない。
        同じ工程の前のレイヤーがキャンバスに戻っていれば、利用者が選んだ物としてそれを残し、新しい方は戻さない（_pro_back_picks）"""
        canvas = self.canvas
        got = (getattr(self, "_pro_paused", None) or {}).get(k)
        if not got:
            return
        order, _kept, before_pause, _mark = (getattr(self, "_pro_paused_look", None) or {}).get(k) or ([], {}, None, 0)
        mine = {layer.uid: (kind, layer) for kind, layer in got[0].items()}
        if before_pause is not None and any(x is y for x in self._pro_live().values() for y in got[0].values()):   # 今の覚えが、この鍵の回の物
            for kind, layer, _src in self._pro_lost:   # 止めたあとに筆が足した直しのレイヤーも戻す
                if layer.uid not in before_pause:
                    mine.setdefault(layer.uid, (kind, layer))

        def uids(entry):
            return {layer.uid for layer in entry[1]} if entry[0] == "all" else set()
        before = [uids(e) for e in canvas.undo_stack]
        gone = set(mine) - {layer.uid for layer in canvas.layers} - set().union(*before)
        live = self._pro_live() if before_pause is not None else {}
        tracked = [*got[0].items(), *((kind, layer) for kind, layer, _src in [*(got[5] if len(got) > 5 else ()), *self._pro_lost]),
                   *live.items()]
        here = {kind: layer for kind, layer in tracked if any(layer is x for x in canvas.layers)}
        gone = self._pro_back_picks({uid: mine[uid] for uid in gone}, here, order)
        if not gone:
            return
        ahead = list(reversed(canvas.redo_stack))   # 次にやり直す手から順
        # 今キャンバスにある工程のレイヤーが、やり直した先にも残る手だけを使う（前の清書を選んだ回で、新しい清書と入れ替えない）
        steps = next((n for n, e in enumerate(ahead, 1) if gone | {layer.uid for layer in here.values()} <= uids(e)), 0)
        if steps and not any(e[0] == "all" and len(e) > 4 for e in ahead[:steps]):   # 絵が丸ごと替わる手は越えない
            for _ in range(steps):
                canvas.redo_picture()
            self.notify("元に戻した工程のレイヤーを戻して続けます", "info")
        # 履歴がこの回の前まで残っていれば、消えた物は元に戻すで消えた物と言い切れる。古い手が押し出されていれば、
        # 利用者が消した物と見分けられないので戻さない
        elif any(e[0] == "all" and not (row & set(mine)) for e, row in zip(canvas.undo_stack, before)):
            self._pro_add_back(k, [mine[uid] for uid in gone], here)

    @staticmethod
    def _pro_back_picks(gone: dict, here: dict, order: list) -> set:
        """元に戻すで消えた物 gone（uid → 種類とレイヤー）のうち、戻す物の uid。同じ工程のレイヤーを 2 枚にしない。
        キャンバスに同じ種類の物（here）があれば戻さない。同じ種類が何枚も消えていれば、止めたとき（order）にあった物、無ければ一番新しい物だけ。
        直しのレイヤーは、直した相手がキャンバスにあるか、一緒に戻るときだけ戻す（別の絵の直しを、前の絵の上に重ねない）"""
        there, picks = dict(here), set()
        for kind in sorted({kind for kind, _layer in gone.values()}, key=lambda name: "（直し" in name):   # 直しは相手が決まってから
            if kind in there:
                continue
            uids = [uid for uid, (name, _layer) in gone.items() if name == kind]
            stage, mend, _no = kind.partition("（直し")
            if mend:
                base = there.get(stage)
                uids = [uid for uid in uids if base is not None and gone[uid][1].mend_of == base.uid]
            if uids:
                best = max(uids, key=lambda uid: (uid in order, uid))
                picks.add(best)
                there[kind] = gone[best][1]
        return picks

    def _pro_add_back(self, k: str, lost: list, here: dict):
        """元に戻すで消えた工程のレイヤー lost（種類とレイヤー）を、今のキャンバスの元の位置に足す。ほかのレイヤーの画素と並びは変えない。
        元に戻す 1 回で、足す前に戻る。here は、今キャンバスにある工程のレイヤー（種類 → レイヤー）"""
        from atelier.paint import pro_layers as pro
        canvas = self.canvas
        order, kept, _before, mark = (getattr(self, "_pro_paused_look", None) or {}).get(k) or ([], {}, None, 0)
        lost = [(kind, layer) for kind, layer in lost if (layer.image.width(), layer.image.height()) == tuple(canvas.size_px())]
        if not lost:
            return   # 戻したあとに絵の大きさを変えた。合わない大きさの物は足さず、無いまま続けると知らせる
        live = self._pro_paused[k][0]
        canvas.snapshot_all()

        def height(row):   # 下の物から足す
            uid, rank = row[1].uid, pro.rank(row[0])
            return (0, order.index(uid)) if uid in order else (1, rank if rank is not None else len(pro.KINDS))
        for kind, layer in sorted(lost, key=height):
            count, copy = kept.get(layer.uid, (layer.put_backs, None))
            if copy is not None and layer.put_backs != count:
                layer.put_back(copy.share())   # 何回も戻すと、消える前に古い画素へ戻っている。止めたときの画素にする
            canvas.layers.insert(self._pro_place_of(kind, layer, order, live, here), layer)
        for layer in live.values():
            # 消えた工程が隠していた下描きや線画は、元に戻すでまた見えている。止めたときと同じく隠す。
            # そのあと利用者が描いた物と、止めたあとに利用者が表示を替えた物は隠さない
            copy = kept.get(layer.uid, (0, None))[1]
            if copy is not None and not copy.visible and layer.visible and layer.seen_at < mark and layer.image.cacheKey() == copy.image.cacheKey():
                layer.visible, layer.hid_for_result = False, copy.hid_for_result
        self._pro_paused[k] = (live, self._pro_paused[k][1], None, *self._pro_paused[k][3:])   # 利用者の 1 手を、描き終わりの置き換えの 1 手にまとめない
        canvas.rebuild()
        if hasattr(self, "_refresh_layers"):
            self._refresh_layers()
        self.notify("元に戻した工程のレイヤーを足して続けます", "info",
                    f"「{'」「'.join(kind for kind, _layer in lost)}」を元の位置に足しました。あとから描いた物はそのままです")

    def _pro_place_of(self, kind: str, layer, order: list, live: dict, here: dict) -> int:
        """工程のレイヤーを足し戻す位置。止めたときにすぐ下にあった物の上、無ければすぐ上にあった物の下。止めたあとに筆が足した物は工程の順で決める"""
        from atelier.paint import pro_layers as pro
        canvas = self.canvas
        at = {x.uid: i for i, x in enumerate(canvas.layers)}
        for name, x in live.items():   # 止めたときの工程のレイヤーの代わりに前の物が戻っていれば、それを目印にする
            if x.uid not in at and name in here:
                at[x.uid] = at[here[name].uid]
        if layer.uid in order:
            n = order.index(layer.uid)
            place = next((at[uid] + 1 for uid in reversed(order[:n]) if uid in at), None)
            if place is None:
                place = next((at[uid] for uid in order[n + 1:] if uid in at), None)
        else:
            me = pro.rank(kind)
            under = [at[x.uid] + 1 for name, x in {**live, **here}.items()
                     if x.uid in at and me is not None and pro.rank(name) is not None and pro.rank(name) < me]
            place = max(under, default=None)
        place = len(canvas.layers) if place is None else place
        # 止めたときには無く、元に戻すで戻った工程（消したまま先へ進んだ塗りなど）は、止めたときの並びに目印が無い。工程の順でその上か下に置く。
        # 見ないと、影が戻った塗りの下に隠れた
        me = pro.rank(kind)
        back = [(pro.rank(name), at[x.uid]) for name, x in here.items() if x.uid in at and x.uid not in order and pro.rank(name) is not None]
        if me is not None:
            place = min([place, *(i for rank, i in back if rank > me)])
            place = max([place, *(i + 1 for rank, i in back if rank < me)])
        if place <= canvas.current:
            canvas.current += 1   # 利用者が選んでいるレイヤーを選んだままにする
        return place

    def _pro_resume(self, k: str):
        """一時停止した回を再開するとき、その回の Pro のレイヤーがまだキャンバスにあれば、覚えを戻して続きをそこに描く"""
        got = (getattr(self, "_pro_paused", None) or {}).pop(k, None)
        (getattr(self, "_pro_paused_look", None) or {}).pop(k, None)
        if got:
            lost = list(got[5]) if len(got) > 5 else []
            self._pro_layers, self._pro_src, self._pro_lost = dict(got[0]), dict(got[1]), list(lost)
            self._pro_left = dict(got[3]) if len(got) > 3 else {}
            self._pro_drawn = set(got[4]) if len(got) > 4 else set()
            self._pro_prior, self._pro_prior_at = got[6] if len(got) > 6 else None, None
            self._pro_made = set(got[7]) if len(got) > 7 else set()
            from atelier.paint import pro_guard
            # 止めている間に消したレイヤーも渡す。再開したあとに元に戻すで戻ると、見張りが利用者のレイヤーとみて次の直しを断った
            pro_guard.adopt(self.canvas, [*got[0].values(), *(l for _k, l, _image in lost)])
            if self._pro_live():   # 元に戻すなどで消えたレイヤーは外す
                # 止める前の初めの 1 手（描く前の並び）を戻す。描き終わりの置き換えをこの 1 手にまとめ、元に戻す 1 回で描く前に戻す。
                # 前の版の覚え（2 つ組）には無いので None のまま（そのときは置き換えを別の 1 手で積む前の動き）
                self._pro_undo = got[2] if len(got) > 2 else None
            gone = [name for name, x in got[0].items() if not any(x is y for y in self.canvas.layers)]
            if gone:
                # 止めている間に利用者が消した・結合したレイヤー。戻すと、結合した絵が 2 重に重なるので戻さず、欠けていることを知らせる。
                # 描き終わりの置き換えを描く前の 1 手にまとめると、消した・結合した 1 手まで履歴から消えるので、まとめない
                self._pro_undo = None
                live = self._pro_live()
                gone = [name for name in gone if name not in live]   # 止めている間に元に戻して、前の同じ種類のレイヤーが戻った物は欠けていない
            if gone:
                self.notify(f"「{'」「'.join(gone)}」のレイヤーは無いまま続けます", "warn",
                            "止めている間に消したか、結合したレイヤーです。戻すときは、描き終えたあとに「元に戻す」で、消す・結合する前まで戻れます")

    @staticmethod
    def _pro_color_stages(saved, checkpoint) -> dict:
        """途中保存から、色の工程ごとの描き終えた絵（レイヤーの種類 → 絵。下から順）を取り出す。工程の絵は、次の工程の入り口の控え
        （entry）が持つ。今の工程（checkpoint）より先の控えは、前に進んだ回の古い絵なので使わない。取り出せなければ空"""
        from PIL import Image
        from atelier.ai.phases import layer_of, phase_name
        from atelier.paint import pro_layers as pro

        entry = {int(i): e for i, e in (saved.get("entry") or {}).items() if isinstance(e, dict)}
        names = {int(i): phase_name(row.get("phase", "")) for i, row in (saved.get("final") or {}).items()}
        plan = saved.get("plan") or {}
        steps, pos = plan.get("steps") or [], int(plan.get("pos", 0))
        drawn = False
        if checkpoint is saved.get("st") and steps:
            step = steps[min(pos, len(steps) - 1)]
            now = int(step["phase"])
            # 描く工程の途中なら、絵は前の工程を描き終えた物。確かめ・直し・出口（exit_pending）なら、今の工程を描き終えた物
            drawn = pos >= len(steps) or step.get("kind") != "draw" or bool(step.get("exit_pending"))
        else:
            now = next((i for i, e in entry.items() if e is checkpoint), None)
        if now is None or not isinstance(checkpoint.get("image"), Image.Image):
            return {}
        done = sorted(i for i in names if i < now or (i == now and drawn))
        out, kind, last = {}, None, None
        for i in done:
            own = layer_of(names[i])
            if names[i] in pro.KINDS or names[i] == "下塗り":   # 光源のように絵を描かない工程は、前の工程の絵のまま
                kind = own if own in pro.COLOR_KINDS else None
            if kind is None:
                continue
            later = [k for k in entry if i < k <= now]
            image = checkpoint["image"] if i == done[-1] else entry[min(later)].get("image") if later else None
            if not isinstance(image, Image.Image):
                continue
            pixels = (image.size, image.convert("RGB").tobytes())
            if kind in out or pixels != last:   # 何も描き足さなかった工程のレイヤーは立てない
                out[kind], last = image, pixels
        for kind, (moved, under) in (checkpoint.get("splits") or {}).items():
            image = out.get(kind)
            if image is not None and moved.shape == (image.height, image.width):   # 落ち影とトーンは、描いた回と同じく別のレイヤーに分ける
                out[kind], out[pro.SPLITS[kind]] = pro.split_off(image, moved, under), image
        return {kind: out[kind] for kind in pro.COLOR_KINDS if kind in out}

    @staticmethod
    def _pro_resume_checkpoint(saved, answer=None):
        """Locate the accepted picture, never the raw generated reference."""
        from PIL import Image
        from atelier.ai.phases import RETRY_FINAL

        current = saved["st"]
        target = (saved.get("asked") or {}).get("retry_from") if answer == RETRY_FINAL else None
        if target:
            entries=saved.get("entry") or {}
            for index,row in (saved.get("final") or {}).items():
                if row.get("phase")==target:
                    slot=entries.get(index,entries.get(str(index)))
                    if isinstance(slot,dict) and isinstance(slot.get("image"),Image.Image):
                        return slot
        if isinstance(current.get("image"),Image.Image):
            return current
        layers=current.get("layers") or {}
        for name in ("仕上げ","塗り","下塗り","清書","線画","アタリ","ラフ"):
            if isinstance(layers.get(name),Image.Image):
                return {**current,"image":layers[name]}
        return None

    def _pro_restore_snapshot(self, checkpoint, stages=None):
        """Rebuild the editable phase layers if the old window no longer holds them.
        stages は色の工程ごとの絵（_pro_color_stages）。無ければ、止めたときの絵を「塗り」1 枚に置く"""
        from PIL import Image
        from PySide6.QtGui import QColor
        from atelier.app.window.image_convert import qimage_to_pil
        from atelier.paint.canvas import Layer, blank
        from atelier.paint import pro_layers as pro

        picture = checkpoint["image"].convert("RGB")
        size = picture.size
        payload = checkpoint.get("layers") or {}
        sources={}
        live={pro.PAPER:Layer(pro.PAPER,blank(*size,QColor("white")))}
        for name in pro.LINE_KINDS:
            image=payload.get("ラフ" if name=="構図ラフ" else name)
            if not isinstance(image,Image.Image):
                continue
            if image.size!=size:   # 途中で絵を大きくした回の、前の大きさの線。飛ばすと、その工程のレイヤーが知らせずに消えた
                white=Image.new("RGBA",size,"white")
                white.alpha_composite(pro.fit(image,size))
                image=white.convert("RGB")
            sources[name]=image.copy()
            layer=Layer(name,blank(*size))
            self._set_layer_image(layer,pro.line_layer(image,mono=name in pro.PENCIL_KINDS))
            live[name]=layer
        top=next((name for name in reversed(pro.LINE_KINDS) if name in live),None)
        same_line=top is not None and sources[top].convert("RGB").tobytes()==picture.tobytes()
        if "線画" in live or "清書" in live or not same_line:
            # Construction stays editable but is not baked into the restored
            # artwork. Choosing an earlier phase never recreates it as ink.
            for name in pro.SKETCH_KINDS:
                if name in live and name!=top:
                    live[name].visible=False
        if "清書" in live and "線画" in live:
            live["線画"].visible=False
        canvas=self.canvas
        had=bool(canvas.layers)
        if had:
            canvas.snapshot_all(whole=True)
        canvas._reset(list(live.values()),len(live)-1,keep_undo=had)
        # ラフの工程で止めた回の絵は、次の工程へ渡す鉛筆の下描きで、色の絵ではない。色の工程の絵も線画も無ければ「塗り」に置かない
        # （置くと、描き終わりまで線画の上に鉛筆の絵が重なり、描いていない塗りのレイヤーが残った。B-611）
        sketch=not stages and top in pro.SKETCH_KINDS
        if not same_line and not sketch:
            below=qimage_to_pil(canvas.flatten())
            # どの工程のレイヤーも、下の見え方と違う画素だけを持つ。重ねると、その工程を描き終えた絵と画素まで同じになる
            for name,image in (stages or {"塗り":picture}).items():
                image=image.convert("RGB") if image.size==size else image.convert("RGB").resize(size,Image.LANCZOS)
                layer=Layer(name,blank(*size))
                self._set_layer_image(layer,pro.paint_layer(image,below,exact=True))
                canvas.layers.append(layer)
                live[name]=layer
                sources[name]=image.copy()
                below=image
            canvas.current=len(canvas.layers)-1
            canvas.rebuild()
        self._pro_layers,self._pro_src=live,sources
        self._pro_drawn=set(live)
        self._pro_undo=canvas.undo_stack[-1] if had and canvas.undo_stack else None
        self._pro_prior,self._pro_prior_at=frozenset(),None   # 前の絵のレイヤーは、もう並びから外した
        self._pro_draw_on_layer=True
        self.project_path,self.source_path=None,None
        if hasattr(self,"_refresh_layers"):
            self._refresh_layers()
        canvas.fit()


    def _pro_live(self) -> dict:
        """この回の Pro モードのレイヤーのうち、まだキャンバスにある物（元に戻すで消えた物は外す）。種類 → レイヤー"""
        got = getattr(self, "_pro_layers", None) or {}
        # 消えた工程のレイヤー（種類, レイヤー, 工程の絵）。元に戻すで戻れば覚えに戻す。消えている間に同じ種類のレイヤーを新しく
        # 立てても捨てない（元に戻すを続けると、新しい物が消えて前の物が戻る。捨てると戻った物が追跡から外れた。B-695）
        sources = getattr(self, "_pro_src", None) or {}
        known = [(k, l, sources.get(k)) for k, l in got.items()] + list(getattr(self, "_pro_lost", None) or [])
        here = {x.uid: x for x in self.canvas.layers}
        live, src, self._pro_lost, moved = {}, {}, [], []
        for k, l, image in known:
            now = here.get(l.uid)
            if now is None:
                self._pro_lost.append((k, l, image))
                continue
            if now is not l:
                moved.append(now)   # 絵が丸ごと替わる手を戻してやり直すと、同じレイヤーが別の実物になる
            if any(now is x for x in live.values()):
                continue
            # 隠した工程を描き直すと前の物は「塗り（前）」に付け直され、元に戻す・やり直すで行き来する。追跡もそれに合わせる（合わせないと、
            # 次の筆が「塗り」をもう 1 枚立てた）。レイヤーの名前では見ない（利用者が「塗り」と改名すると、今の塗りとぶつかった）
            stage = k.partition("（前")[0]
            k, n = now.stage_key or stage, 1
            while k in live:   # 画面にある物は追跡から外さない（外すと、描き終わりの置き換えが捨てた）
                k, n = f"{stage}（前）" if n == 1 else f"{stage}（前{n}）", n + 1
            live[k] = now
            if image is not None:
                src[k] = image
        self.__dict__.setdefault("_pro_made", set()).update(l.uid for l in got.values())
        for k in [k for k in live if "（前" in k]:   # 今の塗りが無く、利用者が「塗り（前）」を「塗り」と改名したら、それを今の塗りにする
            stage = k.partition("（前")[0]
            if live[k].name == stage and stage not in live:
                live[stage] = live.pop(k)
                if k in src:
                    src[stage] = src.pop(k)
        if moved:
            from atelier.paint import pro_guard
            pro_guard.adopt(self.canvas, moved)   # 見張りにも、Pro が立てたレイヤーとして覚え直させる
        # 種類の名前と数だけで比べると、新しい「塗り」が消えて前の「塗り」が戻った回に覚えを書き換えず、次に読んだときに両方を失った
        if len(live) != len(got) or any(got.get(k) is not l for k, l in live.items()):
            self._pro_layers, self._pro_src = live, src
        return live

    def show_draft_preview(self, job, img, drawn):
        """作業側は、今の工程の筆跡が画面に描き終わるまで次の仕事を待つ。"""
        from atelier.ai.phases import PHASE_TAG
        from PySide6.QtCore import QTimer
        mandatory = bool(getattr(drawn, "mandatory", False))

        def owned():
            return (self.thread is not None and job is self._worker and
                    (not mandatory or job.phase_document_epoch == self.canvas.document_epoch))

        if not owned():
            if mandatory:
                drawn.stale = True
            drawn.set()
            return

        rollback = ownership = installed = None
        if mandatory:
            self._mandatory_pro_ack = drawn

        def release():
            if getattr(self, "_mandatory_pro_ack", None) is drawn:
                self._mandatory_pro_ack = None
            player = getattr(self, "_phase_player", None)
            if getattr(player, "_mandatory_pro_ack", None) is drawn:
                player._mandatory_pro_ack = None
                player._mandatory_pro_ownership = None
            drawn.set()

        def failed(e):
            try:
                if mandatory:
                    drawn.error = str(e)
                    if not owned():
                        drawn.stale = True
                    elif rollback is not None and (installed is None or ownership() == installed):
                        rollback(preserve_selection=True)
                else:
                    self._brush_failed(str(e))
            finally:
                release()

        tag = img.info[PHASE_TAG]
        if self._pro_tool_way() and self._wants_tool_draw(tag):
            # 道具で描く Pro の工程は、手本を道具の順番待ち（ToolQueue）に入れ、道具が描き終えるまで描き手を待たせる
            # （筆の見せ方の回と同じく、工程の筆跡が画面に描き終わってから次の工程へ進む）。
            # 置いた画素を確かめて巻き戻す仕組み（筆の見せ方の回の物）は、道具が筆で描くので当てはまらない
            queue = self._tool_queue()
            told = len(queue.failures)
            try:
                if not tag.get("wait_only"):   # 前に渡した絵のまま工程が終わった回は、筆の残りを待つだけ
                    self.show_phase_work(img, tag, require_install=True)
            except Exception as e:  # noqa: BLE001
                failed(f"{type(e).__name__}: {e}")
                return
            if tag.get("go_on"):
                # 描き手は筆を待たずに、裏で続きを考える（アタリの線を引く間の、元の絵の直し）。筆は順番待ちの残りを引き続け、
                # 次の印の無い工程の絵は、その全部を引き終わるまで今まで通り待つ
                release()
                return

            def wait_for_tool():
                if owned() and self._tool_drawing():
                    QTimer.singleShot(50, self, wait_for_tool)
                    return
                if mandatory and not owned():
                    drawn.stale = True
                why = queue.failures[told:]
                if mandatory and why and owned():
                    # 道具がこの工程を描き終えずに止まった（計算が落ちた、描いていたレイヤーが無くなった）。描き終えたことにして
                    # 次の工程へ進まず、描き手を止めてこの工程から再開できるようにする（描いた所までのレイヤーは残す）
                    failed(why[-1])
                    return
                release()
            wait_for_tool()
            return
        if tag.get("wait_only"):   # 筆の見せ方の回は、前の絵を渡したときに描き終わりまで待ってある
            release()
            return
        try:
            if mandatory:
                rollback, signature = self._before_mandatory_pro_install()
                self.show_phase_work(img, tag, require_install=True)
                from atelier.paint import pro_layers as pro
                installed_layer = self._pro_live().get(pro.kind_of(tag))
                ownership = lambda: signature(installed_layer)
                installed = ownership()
                player = getattr(self, "_phase_player", None)
                if player is not None and player.active():
                    player._mandatory_pro_ack = drawn
                    player._mandatory_pro_ownership = lambda: owned() and ownership() == installed
            else:
                tag = img.info[PHASE_TAG]
                # Plus の構図ラフとアタリも、同じ受け取りの確かめを通す（描く途中で作品を替えても、替えた先へ置かない）。
                # 段の一覧は設計の表から読む（書き写した一覧に細部が無く、細部の段で受け取りが返らずに止まった。#493）
                from atelier.ai import pro_design
                if tag.get("plus_trace") and tag.get("layer") in tuple(p.layer for p in pro_design.PHASES):
                    drawn.plus_receipt = {}
                    tag = dict(tag, _plus_receipt=drawn.plus_receipt, _plus_job=job)
                self.show_phase_work(img, tag)
        except Exception as e:  # noqa: BLE001
            failed(f"{type(e).__name__}: {e}")
            return

        def wait_until_drawn():
            if not owned():
                if mandatory:
                    drawn.stale = True
                release()
                return
            player = getattr(self, "_phase_player", None)
            if mandatory and ownership is not None and ownership() != installed:
                if player is not None and player.active():
                    player.finish()
                failed("描く途中でレイヤーの状態が変更されました")
            elif player is not None and player.active():
                QTimer.singleShot(player.TICK_MS, self, wait_until_drawn)
            elif mandatory and player is not None and player.failed:
                failed(player.failed)
            elif (mandatory and getattr(drawn, "expected_local_paint", None) is not None
                  and (installed_layer is None or installed_layer.image != drawn.expected_local_paint)):
                failed("確定する塗りの画素が、最後まで描かれていません")
            elif not mandatory and getattr(drawn, "plus_receipt", {}).get("again"):
                # 描いている間に利用者がレイヤーを変えた（隠す・足す・描き足すなど）。絵全体を止めず、変わったあとのキャンバスから
                # この工程を描き直す（B-600）。利用者が線を引いている間は、引き終わるまで待つ
                if self.canvas.buffer is None:
                    drawn.plus_receipt.clear()
                    try:
                        self.show_phase_work(img, tag)
                    except Exception as e:  # noqa: BLE001
                        failed(f"{type(e).__name__}: {e}")
                        return
                QTimer.singleShot(self.PLUS_AGAIN_MS, self, wait_until_drawn)
            else:
                if mandatory and len(job.seeds) == 1:
                    job.pro_final_canvas = self._pro_final_canvas_stamp()
                release()
        wait_until_drawn()

    PLUS_AGAIN_MS = 30   # Plus の工程を描き直すかを見る間（ミリ秒。私の推測）

    def _pro_final_canvas_stamp(self):
        """State accepted by the just-finished native stage, not by final PNG."""
        canvas = self.canvas
        return (canvas.document_epoch,
                tuple((id(layer), layer.image.cacheKey(), layer.name, layer.opacity, layer.visible,
                       layer.locked, layer.path) for layer in canvas.layers),
                tuple(map(id, canvas.undo_stack)), tuple(map(id, canvas.redo_stack)))

    def _pro_canvas_edited_after_last_stage(self):
        job = getattr(self, "_worker", None)
        stamp = getattr(job, "pro_final_canvas", None)
        return stamp is not None and (self.canvas.buffer is not None or stamp != self._pro_final_canvas_stamp())

    def _before_mandatory_pro_install(self, *, clear_overlay=True):
        canvas = self.canvas
        from PySide6.QtGui import QImage
        layers = [(l, QImage(l.image), l.path, l.visible, l.opacity, l.hand) for l in canvas.layers]
        current = canvas.current
        history = [(stack, list(stack)) for stack in
                   (canvas.undo_stack, canvas.undo_names, canvas.redo_stack, canvas.redo_names)]
        prior = dict(_pro_layers=dict(getattr(self, "_pro_layers", {}) or {}),
                     _pro_src=dict(getattr(self, "_pro_src", {}) or {}),
                     _pro_lost=list(getattr(self, "_pro_lost", None) or []),
                     _pro_undo=getattr(self, "_pro_undo", None),
                     _pro_prior=getattr(self, "_pro_prior", None),
                     _pro_prior_at=getattr(self, "_pro_prior_at", None),
                     _pro_tool=getattr(self, "_pro_tool", None),
                     _pro_draw_on_layer=getattr(self, "_pro_draw_on_layer", False))

        def rollback(*, preserve_selection=False):
            selected = canvas.layers[canvas.current] if preserve_selection and 0 <= canvas.current < len(canvas.layers) else None
            canvas.layers[:] = [l for l, *_ in layers]
            for layer, image, path, visible, opacity, hand in layers:
                layer.image, layer.path, layer.visible, layer.opacity, layer.hand = image, path, visible, opacity, hand
            canvas.current = next((i for i, l in enumerate(canvas.layers) if l is selected), current)
            for stack, snapshot in history:
                stack[:] = snapshot
            for key, val in prior.items():
                setattr(self, key, val)
            canvas.rebuild()
            self._refresh_layers()
            canvas.history_changed.emit()

        def signature(drawing_layer):
            # Native replay changes only the working image. An edit, deletion,
            # layer property change or undo while waiting belongs to the user.
            return (tuple((id(l), l.name, l.visible, l.opacity, l.locked, l.path,
                           None if l is drawing_layer else l.image.cacheKey()) for l in canvas.layers),
                    tuple(tuple(map(id, stack)) for stack, _snapshot in history))

        return rollback, signature

    def show_phase_work(self, img, tag: dict, *, require_install=False):
        """Pro モードで工程の絵が描けたら、人の描き方と同じレイヤー（下から 紙・ラフ画・アタリ・線画・清書・塗り）に置き、
        置く前に見えていた絵から、その工程の画材（印の tool。鉛筆・色鉛筆・細いペン・G ペン・筆）で描き込む様子を見せる
        （atelier/paint/brush_reveal.py）。
        新しい種類の絵は一番上に新規レイヤーを足し、下のレイヤーの不透明度を下げる（色を置くときは、清書か線画の線を残して下描きを隠す）。
        線のレイヤーは線だけ（紙は透明）、「塗り」は下の見え方と違う所だけを持つので、白で塗りつぶさない。
        同じ種類の絵がもう一度来たら、そのレイヤーの中身を替える（レイヤーを増やさない）。
        初めの 1 枚を足すときだけ「元に戻す」に積む（元に戻すで全部消せる。前の絵には触らない）"""
        from atelier.app.window.image_convert import qimage_to_pil
        from atelier.paint import pro_layers as pro
        canvas = self.canvas
        kind = pro.kind_of(tag)
        if pro.known_kind(tag) is None:
            self._tell_unknown_phase((tag or {}).get("phase") or (tag or {}).get("layer") or "名前の無い工程", kind)
        live = self._pro_live()
        if self._wants_tool_draw(tag):
            # 工程の絵は手本としてだけ使い、道具で工程のレイヤーに 1 本ずつ描く（atelier/app/window/pro_tool_draw.py）
            if not (kind in pro.SKETCH_KINDS and any(k in live for k in pro.KINDS[pro.KINDS.index("線画"):])):
                self.tool_draw_phase(img, tag)
            return
        if kind in pro.SKETCH_KINDS and any(k in live for k in ("線画", "清書", "塗り")) and not (tag or {}).get("plus_trace"):
            # Pro の直しで来た古い下描きは置かない。Plus は 2 枚目の絵もラフ画から描くので通す（前は 2 枚目のラフ画とアタリを黙って飛ばした）
            return
        plus = bool((tag or {}).get("plus_trace"))
        if not plus:
            # 筆の出発点（before）と下の見え方（flatten）を測る前に隠す。見えているラフ画とアタリを清書の下地に入れない
            self._retire_sketches(kind, live)
        job = getattr(self, "job", None)
        batch = getattr(self, "batch", None)
        if (plus and job is not None and job is getattr(self, "_worker", None)
                and self.job_kind == "draw" and len(job.seeds) > 1 and batch
                and self.work_key == batch[0] and not self.pin_action.isChecked()
                and not hasattr(job, "plus_first_preview")):
            # A later sheet reuses the live layers. Stop them from becoming
            # edits to the first file, which has just been placed and selected.
            self.work_save()
            job.plus_first_preview = (batch[0], canvas.document_epoch)
            job.plus_first_layers = {layer.uid: i for i, layer in enumerate(canvas.layers)}   # 1 枚目と一緒に残した並び（_carry_added）
            self.work_key = None
        if tag.get("_plus_receipt") is not None:
            return self._show_guarded_plus_stage(img, tag, kind, live)
        direct = bool((tag or {}).get("draw_on_layer"))
        separate_ink = (plus or direct) and kind in ("線画", "清書")
        existing = kind in live
        if separate_ink and not existing and plus:
            # Plus は、アタリとラフを編集用に残すが、線画と清書の表示に混ぜない。
            # Pro は隠さず、下の工程を薄くして（pro.FADE）その上に描く。前は線画の筆の入りでラフ画とアタリが消え、
            # キャンバスが一度白紙に戻ってから描き始めたように見えた
            for guide in pro.SKETCH_KINDS:
                if guide in live:
                    live[guide].visible = False
        mandatory = require_install and direct and not plus and kind in ("線画", "清書") + pro.COLOR_KINDS
        if direct and existing and not live[kind].visible and not live[kind].locked:
            # 前の絵（2 枚描くときの 1 枚目）で清書のあとに隠した線画を、次の絵の線画の筆がそのまま使うと、
            # 隠れたレイヤーには描けずに工程が止まった。描く工程の前に見える状態へ戻す（ロックは利用者の物なので触らない）
            live[kind].visible = True
        prior =live[kind].image.copy() if direct and existing else None
        player = self._player()
        if mandatory and not player.active():
            player.failed = ""
        player.placing = True   # 工程の絵を置いてレイヤーが変わっても、描いている筆を飛ばさない
        # 前の再生が終わる前に工程が届いても、古い重ね絵をペン再生へ持ち込まない。
        before = (None if separate_ink else player.visible()) or (qimage_to_pil(canvas.flatten()) if canvas.layers else None)
        if not direct and before is not None and not player.active():
            player.cover(before)   # 置く前に覆う。置く途中の更新で工程の完成絵が画面や欄に先に出ないように
        # A painterly Pro result may cover ink, but the brush should do the
        # covering locally. Never hide the whole accepted ink on entry to paint.
        live_pro_color = direct and not plus and (tag or {}).get("phase") == "下塗り"
        try:
            self._pro_put(img, kind, keep_ink=live_pro_color or (tag or {}).get("keep_ink", True), refresh=not direct,
                          exact_color=live_pro_color or (plus and kind in pro.COLOR_KINDS),
                          # Plus の keep_ink は「塗りの間に清書を隠さない」の印で、線を強調する画風の印ではない。Plus は生成の絵を
                          # そのままなぞるので、線の重ねを置くと描き終わりが生成の絵・保存した絵と違った（B-211）
                          line_overlay=False if plus else (tag or {}).get("keep_ink"))
        except (OSError, ValueError) as e:
            if mandatory:
                player.placing = False
                raise
            self.say(f"描けた工程の絵をレイヤーに置けませんでした（{e}）")
            player.placing = False
            return
        self._pro_tool = pro.tool_of(tag)
        try:
            replay = None
            strokes = (tag or {}).get("strokes")
            layer = self._pro_live().get(kind)
            local_edit = direct and not plus and existing and (
                kind in ("線画", "清書") or (kind in pro.COLOR_KINDS and not strokes)
            )
            # 差分は現在の透明なレイヤー上にだけ反映。消す線には白を置かない。
            if local_edit:
                replay = pro.LocalCorrectionReplay(lambda: layer.image, layer.image)
            elif direct and strokes and kind in pro.COLOR_KINDS:
                from atelier.paint.stroke_render import Replay

                replay = Replay(strokes, img.size, canvas.flatten(), layer.opacity, transparent=True)
            elif (strokes or kind in ("線画", "清書")) and not existing and kind in pro.LINE_KINDS and layer is canvas.layers[-1] and layer.visible:
                layer.visible = False
                try:
                    paper = canvas.flatten()
                finally:
                    layer.visible = True
                if strokes:
                    from atelier.paint.stroke_render import Replay
                    replay = Replay(strokes, img.size, paper, layer.opacity, transparent=direct,
                                    rapid=plus and kind in pro.SKETCH_KINDS, paced=plus, quick=kind in pro.PENCIL_KINDS,
                                    careful=not plus and kind in ("線画", "清書"))
                else:
                    # この工程の線を抜いた薄い下絵から、採用された線をペンで描く。
                    before = qimage_to_pil(paper)
            after = qimage_to_pil(canvas.flatten())
            retrace = (plus and kind in ("線画", "清書")
                       and str((tag or {}).get("phase", "")).startswith("修正後なぞり・"))
            if ((tag or {}).get("plus_follow_ink") or retrace) and before is not None and strokes:
                from atelier.paint.plus_reveal import InkTraceReplay
                if retrace:
                    # A local edit need not change the structural lines. Show
                    # a faint guide in the overlay so the accepted ink can be
                    # seen being traced again, without changing saved layers.
                    from PIL import Image
                    target = after.convert("RGB")
                    before = Image.blend(target, Image.new("RGB", target.size, "white"), .74)
                replay = InkTraceReplay(before, after, strokes, img.size)
            if kind in pro.COLOR_KINDS and (tag or {}).get("plus_trace") and before is not None:
                from atelier.paint.plus_reveal import ColorReplay
                replay = ColorReplay(before, after, repaired=bool((tag or {}).get("plus_local_repair")))
            if plus and replay is not None and hasattr(replay, "pace_px_s"):
                from atelier.paint.tool_motion import plus_pace_px_s, plus_travel_px_s
                # 工程と直しの回数の速さの表（tool_motion.stage_speed）。補修となぞり直しが直しの回
                n = self._plus_round(kind, retrace or bool((tag or {}).get("plus_local_repair")))
                replay.pace_px_s = plus_pace_px_s(self._pro_tool, img.size, kind, n)
                replay.travel_px_s = plus_travel_px_s(img.size, kind, n)
            drawing = {}
            if direct:
                if layer is None:
                    raise ValueError("工程のレイヤーがありません")
                if prior is None:
                    from atelier.paint.canvas import blank
                    prior = blank(*canvas.size_px())
                if prior.size() != layer.image.size():
                    prior = prior.scaled(layer.image.size())
                if mandatory and local_edit and kind in pro.COLOR_KINDS and not live_pro_color:
                    # LocalCorrectionReplay promises the exact target raster on
                    # its last frame; never apply this rule to native strokes.
                    self._mandatory_pro_ack.expected_local_paint = layer.image.copy()
                layer.image = prior
                canvas.rebuild()
                if hasattr(self, "_refresh_layers"):
                    self._refresh_layers()
                writer = self._stroke_layer_writer(layer)
                if local_edit:
                    drawing["paint_into"] = lambda frame: writer(frame, replace=True)
                else:
                    # 筆が描いた画素が、そのまま工程の結果。前は描き終わりのコマで工程の絵（settled）に差し替え、
                    # 筆で塗っていない色までまとめて出た
                    drawing["paint_into"] = writer
                self._pro_draw_on_layer = True
            player.placing = False
            player.show(before, after, keep=False, tool=self._pro_tool, ordered=True, replay=replay,
                        skip_on_input=not plus, **drawing)
            if plus and player.active() and self.activity.started is not None:
                self.progress_popup.keep_canvas_visible(str(tag.get("phase") or kind))
        except Exception as e:   # noqa: BLE001  見せ方の失敗で絵を出さないことはしない（絵はもうレイヤーにある）
            player.placing = False
            if mandatory:
                raise
            self._brush_failed(f"{type(e).__name__}: {e}")
        self.recorder.add(img)

    def _plus_round(self, kind: str, repair: bool) -> int:
        """Plus の工程の回数（描く様子の速さの表 tool_motion.stage_speed の 0 が初回、1 が直しの 1 回目、2 から直しの n 回目）。
        Plus は 2 枚目の絵も同じレイヤーにラフ画から描くので、届いた数ではなく直しの印（補修・なぞり直し）の付いた回だけを数える"""
        if not repair:
            return 0
        rounds = getattr(self, "_pro_rounds", None)
        if rounds is None:
            rounds = self._pro_rounds = {}
        key = ("Plus の直し", kind)
        rounds[key] = rounds.get(key, 0) + 1
        return rounds[key]

    PLUS_RECOMPUTE = 2   # Plus の色の工程を仮に置くとき、下の見え方が変わっていたら裏で求め直す回数の上限（私の推測）

    def _show_guarded_plus_stage(self, image, tag, kind, live):
        """Reveal to an overlay first; commit only positively presented pixels."""
        import numpy as np
        from PIL import Image, ImageChops
        from PySide6.QtCore import QRectF
        from atelier.ai.engine import STOP
        from atelier.app.window.image_convert import qimage_from_pil, qimage_to_pil, qimage_to_pil_rgba
        from atelier.paint import pro_layers as pro
        from atelier.paint.canvas import Layer, blank
        from atelier.paint.plus_reveal import ColorReplay, InkTraceReplay
        from atelier.paint.stroke_marks import dilate

        canvas = self.canvas
        player = self._player()
        receipt = tag["_plus_receipt"]
        job = tag["_plus_job"]
        if player.active():
            receipt["reason"] = "前の筆の工程がまだ終わっていません"
            return
        epoch = canvas.document_epoch
        job_epoch = getattr(job, "phase_document_epoch", epoch)
        if job_epoch is not None and job_epoch != epoch:
            receipt["reason"] = "作業中の作品が切り替わりました"
            return
        # The target composite is a hypothetical stage, not an edit to
        # the live document. Restore membership and history, not just pixels.
        tool = pro.tool_of(tag)
        # 色の工程の中身（pro.layer_target と塗りの膜）は重く、832×1216 で 1 回 3〜3.5 秒、混んだ機械で 20 秒を超える。
        # 前は筆を始める前と確定の 2 回、画面のスレッドで求め、窓が止まって Windows で「応答なし」になった（B-462。Pro は B-204）。
        # 下見で計算に渡す物だけを受け取って戻し、裏の糸で 1 回だけ求める。待つ間も窓は動かす。
        # 置くときは、いつも求めた物を使う。前は渡す物が画素まで同じでないと、その場（画面のスレッド）で 3 秒以上求め直した（B-552）。
        # 仮に置くとき（筆を始める前）に違えば、置かずに戻し、裏の糸で求め直す。確定のときに違っても、筆が見せた物をそのまま
        # 置く（確定は、置いた見え方が筆の見せた絵と画素まで同じときだけ採る。plus_finish）
        computed = {}

        def may_again():
            # 変わったのがレイヤーだけなら、同じ作品・同じ仕事の続きとして描き直せる（別の作品に替わった、仕事が終わったときは描き直さない）
            return job is self._worker and self.thread is not None and canvas.document_epoch == epoch

        def compute():
            got = self._plus_stage_content(image, kind, tag, job, epoch, player) if kind in pro.COLOR_KINDS else {}
            if got is None:
                if not receipt.get("reason"):
                    receipt["reason"] = "作品かレイヤーが変更されました"
                receipt["again"] = may_again()
                return False
            computed.clear()
            computed.update(got)
            return True
        if not compute():
            return
        presenting = [False]   # 筆が見せ始めたか（ここから先は、求めた中身を替えない）

        def content_of(*args):
            if not presenting[0] and not _same_inputs(args, computed["args"]):
                raise _StageInputs(args)
            return computed["content"]

        def install():
            self._pro_put(image, kind, refresh=False, keep_ink=tag.get("keep_ink", True),
                          exact_color=kind in pro.COLOR_KINDS, line_overlay=False,   # Plus は線の重ねを置かない（B-211）
                          content_of=content_of)

        def preview():
            """仮に置いた見え方を読み、元に戻す。返りは (置いた見え方, 影・明暗の膜, 下のレイヤーの見え方)"""
            rollback, _ = self._before_mandatory_pro_install(clear_overlay=False)
            player.placing = True
            existing = list(canvas.layers)
            try:
                install()
                after = qimage_to_pil(canvas.flatten()).convert("RGB")
                # 影・明暗は、確定で置く膜そのもの（明度の膜）を、筆が置いた画素だけ筆の途中のレイヤーに写す（#449）。
                # 筆の途中で膜を求め直すと、確定の膜と丸めが 1 ずつ違い、筆を上げている間に画素が変わった
                placed = getattr(self, "_pro_layers", {}).get(kind) if kind in pro.LIGHT_KINDS else None
                film = np.asarray(qimage_to_pil_rgba(placed.image)).copy() if placed is not None else None
                # 工程を置くと下のレイヤーが薄くなる・隠れる（清書で線画を 0.3 に、塗りで線画を隠す）。
                # 前は筆の間ずっと下の線画が元の濃さのまま残り、新しい線と少しずれて 2 本に見えた
                return after, film, {id(item): (item.visible, item.opacity) for item in existing}
            finally:
                try:
                    rollback()
                finally:
                    player.placing = False

        for left in range(self.PLUS_RECOMPUTE, -1, -1):
            try:
                after, film, settled = preview()
                break
            except _StageInputs:
                if not left:
                    receipt["reason"] = "下のレイヤーの見え方が、工程を置くたびに変わりました"
                    return
                if not compute():
                    return
        presenting[0] = True
        original = qimage_to_pil(canvas.flatten()).convert("RGB")
        # 筆が見せるのは、下のレイヤーを描き終わりの濃さにした見え方（before）から先の画素。確定と途中で止めた回は、元の見え方に
        # 戻してから扱う（install が同じ見え方を付け直す）
        dimmed = [(item, item.visible, item.opacity) for item in canvas.layers
                  if id(item) in settled and settled[id(item)] != (item.visible, item.opacity)]
        for item, *_ in dimmed:
            item.visible, item.opacity = settled[id(item)]
        before = qimage_to_pil(canvas.flatten()).convert("RGB") if dimmed else original
        # 見えているレイヤーは、筆の通った所から薄くする（under_fade）。前は筆を入れる前の 1 コマで丸ごと薄くし・隠し、描けていた
        # 線がまとめて消えたように見えた（B-820）。清書から後に見せないと決めた下描き（構図ラフ・アタリ・描き込みラフ）だけは、
        # 今までどおり清書に入るときに隠す
        slow = [(item, visible, opacity) for item, visible, opacity in dimmed
                if visible and opacity > 0 and not (item.name in pro.SKETCH_KINDS and not settled[id(item)][0])]
        for item, visible, opacity in slow:
            item.visible, item.opacity = visible, opacity
        shows = {id(item) for item, *_ in slow}
        dimmed = [d for d in dimmed if id(d[0]) not in shows]
        fade = None
        if slow:
            from atelier.paint.under_fade import UnderFade
            now, dim, goal = (np.asarray(x.convert("RGB"), np.int16) for x in (qimage_to_pil(canvas.flatten()), before, after))
            needed = np.abs(now - goal).max(axis=2) < np.abs(dim - goal).max(axis=2)
            fade = UnderFade(canvas, [(item, settled[id(item)][1] / opacity if settled[id(item)][0] else 0.0)
                                      for item, _visible, opacity in slow], needed)
        # 筆が通った画素を描き込むレイヤー。覗く窓（show_overlay）を外したあと、筆の途中の絵の行き先が無く、
        # 筆の間はキャンバスが変わらず、描き終わりに工程の絵が一度に出ていた。確定と途中の保存の前に外す。
        # 同じ名前のレイヤーが既にある（同じ種類の工程をもう一度描く）ときは、名前を分けて 2 枚に見せない
        taken = {item.name for item in canvas.layers}
        brushed = Layer(kind if kind not in taken else f"{kind}（筆の途中）", blank(*canvas.size_px()))
        canvas.layers.append(brushed)
        canvas.rebuild()
        canvas.set_ai_brush_layer(brushed)   # レイヤーの欄で、筆が描き込んでいる行に鉛筆の印と光る縁を出す

        def undim():
            if fade is not None:
                fade.restore()
            for item, visible, opacity in dimmed:
                # 筆の間に利用者が変えた表示と不透明度は、元に戻さない（戻すと、隠したレイヤーがまた出た）
                if item.visible == settled[id(item)][0]:
                    item.visible = visible
                if item.opacity == settled[id(item)][1]:
                    item.opacity = opacity
            dimmed.clear()

        def unbrush():
            if getattr(canvas, "ai_brush_layer", None) is brushed:
                canvas.set_ai_brush_layer(None)
            shown = any(item is brushed for item in canvas.layers)
            canvas.drop_tool_layer(brushed)   # 筆の間に積んだ元に戻すの控えからも外す。残すと、戻したときに工程が 2 枚になった（B-710）
            if shown or dimmed or fade is not None:
                # 外す処理でレイヤーの知らせが出ても、筆を先に終わらせない（途中の保存より前に終わりの知らせが出ていた）
                player.placing = True
                try:
                    undim()
                    canvas.rebuild()
                finally:
                    player.placing = False

        before_rgb = np.asarray(before)
        light = film is not None and film.shape[:2] == before_rgb.shape[:2]
        if light:
            # 膜は「このレイヤーの下の見え方」に重ねる物で、筆の途中のレイヤーは一番上に足して before（筆を入れる前の見え方）に重ねる。
            # 同じ種類のレイヤーが先にある回（検品のあとの直し、2 枚目の絵）は、before に前の影の膜が残っていて、新しい膜が
            # その上に重なり、暗い所がさらに暗くなって黒い点に見えた。膜を before に重ねて描き終わりの見え方になるときだけ膜を写し、
            # ならないときは前と同じく見え方の色を写す（筆の途中のレイヤーは確定で外す。確定のレイヤーは膜のまま）
            alpha = film[..., 3:4].astype(np.float32) / 255.0
            over = before_rgb.astype(np.float32) * (1.0 - alpha) + film[..., :3].astype(np.float32) * alpha
            light = float(np.abs(over - np.asarray(after, np.float32)).max()) <= 2.0

        def film_where(drawn, box=None):
            # 筆が置いた画素（drawn が真の所）だけに確定の膜を置き、ほかは透明
            part = film if box is None else film[box[1]:box[3], box[0]:box[2]]
            return np.where(drawn[..., None], part, 0).astype(np.uint8)
        inked = {}   # 筆の途中のレイヤーに写し終えた QImage（同じ物なら、変わった所の箱だけを写し直す）

        def paint_into(frame):
            index = next((i for i, item in enumerate(canvas.layers) if item is brushed), None)
            if index is None:
                return
            box = replay.take_dirty()
            if inked.get("image") is not brushed.image:
                # 初めのコマ（と、レイヤーの絵が替えられたとき）は絵全体。色は今の絵、透明度は前の絵と違う画素だけ 255
                fields = ImageChops.difference(before, replay.current).split()
                ink = replay.current.convert("RGBA")
                ink.putalpha(ImageChops.lighter(ImageChops.lighter(fields[0], fields[1]), fields[2]).point(
                    lambda p: 255 if p else 0))
                if light:
                    ink = Image.fromarray(film_where(np.asarray(ink)[..., 3] > 0), "RGBA")   # 影・明暗は筆の途中も明度の膜だけ（#449）
                brushed.image = inked["image"] = qimage_from_pil(ink)
                canvas.items[index].update()
            elif box is not None:
                # 2 コマ目からは、前のコマから筆が画素を置いた箱だけを同じ決まりで写し直す。前は毎コマ絵全体
                # （768×1152 で 3.5 MB）の差・合成・写しを 8 回ほど行い、画面の糸がコマの間ずっと埋まっていた
                x0, y0, x1, y1 = box
                img = brushed.image
                w = img.width()
                px = np.frombuffer(img.bits(), np.uint8).reshape(img.height(), img.bytesPerLine())[:, :w * 4]
                px = px.reshape(img.height(), w, 4)[y0:y1, x0:x1]
                now = replay.region(box)
                if light:
                    px[...] = film_where((now != before_rgb[y0:y1, x0:x1]).any(axis=2), box)
                else:
                    px[..., :3] = now
                    px[..., 3] = np.where((now != before_rgb[y0:y1, x0:x1]).any(axis=2), 255, 0)
                canvas.items[index].update(QRectF(x0, y0, x1 - x0, y1 - y0))
            if fade is not None and box is not None:
                r = fade.reach if kind in pro.LINE_KINDS else 0
                x0, y0, x1, y1 = max(0, box[0] - r), max(0, box[1] - r), min(before.width, box[2] + r), min(before.height, box[3] + r)
                part = brushed.image
                drawn = np.frombuffer(part.constBits(), np.uint8).reshape(part.height(), part.bytesPerLine())[y0:y1, x0 * 4 + 3:x1 * 4:4] > 0
                near = np.zeros(drawn.shape, bool)
                near[box[1] - y0:box[3] - y0, box[0] - x0:box[2] - x0] = True
                near = dilate(near & drawn, r) if r else drawn
                fade.passed(near, drawn, (y0, y1, x0, x1))
            canvas.replay_frame_changed.emit()

        restored = {id(item): (visible, opacity) for item, visible, opacity in dimmed}

        def shown_as(item):
            # 筆の間だけ合わせた見え方は、利用者の変更と取り違えない（戻したあとの見え方で比べる）
            props = (item.visible, item.opacity)
            if dimmed and id(item) in restored and props == settled[id(item)]:
                return restored[id(item)]
            return props

        def stamp():
            # 絵の見え方が変わる物だけを比べる。選んでいるレイヤー・名前・ロック・履歴まで比べると、描いている間にレイヤーを
            # 選んだだけで「変更された」と数え、Plus の絵全体が途中で終わった（B-600）
            return tuple((id(item), item.image.cacheKey(), *shown_as(item)) for item in canvas.layers if item is not brushed)

        expected = stamp()

        def owned():
            return (job is self._worker and self.thread is not None and canvas.document_epoch == epoch
                    and canvas.buffer is None and stamp() == expected)

        # 塗りの筆の通り道は裏の糸で先に塗って並べ（ahead）、画面の糸は並んだコマを写すだけにする（1 コマに数秒かかる形があった）
        replay = (ColorReplay(before, after, repaired=bool(tag.get("plus_local_repair")), ahead=ColorReplay.AHEAD) if kind in pro.COLOR_KINDS
                  else InkTraceReplay(before, after, tag.get("strokes", ()), image.size))
        from atelier.paint.tool_motion import plus_pace_px_s, plus_travel_px_s
        # 工程と直しの回数の速さの表（tool_motion.stage_speed）。補修となぞり直しが直しの回
        if "_plus_n" not in tag:   # 同じ工程を描き直す回（again）は、直しの回数に数えない（数えると筆が速くなる）
            tag["_plus_n"] = self._plus_round(kind, bool(tag.get("plus_local_repair"))
                                              or str(tag.get("phase", "")).startswith("修正後なぞり・"))
        n = tag["_plus_n"]
        replay.pace_px_s = plus_pace_px_s(tool, after.size, kind, n)
        replay.travel_px_s = plus_travel_px_s(after.size, kind, n)
        outer = self
        run_frame = replay.frame
        run_step = replay.step
        class Guard:
            paper = replay.paper
            visual_rate = 1
            last_frame = None
            terminal = False

            def frame(self):
                if not owned():
                    raise RuntimeError("作品かレイヤーが変更されました")
                return run_frame()

            def step(self):
                if not owned():
                    raise RuntimeError("作品かレイヤーが変更されました")
                return run_step()

            def plus_presented(self, frame):
                # The frame just offered to the overlay is a new QImage.
                # Convert it only once at the terminal commit.
                self.last_frame = frame

            def plus_finish(self, why):
                if self.terminal:
                    return
                self.terminal = True
                receipt["reason"] = why
                same = owned()   # 筆の間だけの見え方を戻す前に比べる。戻したあとでは、利用者が隠したことが分からない
                unbrush()
                if not (same and owned()):
                    receipt["reason"] = "作品かレイヤーが変更されました"
                    receipt["again"] = may_again()
                    return
                if why == player.INTERRUPTED and may_again() and not STOP.is_set():
                    # 描いている間に、ほかの加工（背景を消す・透過・エフェクト）の結果が届き、置く前に筆を終わらせた。絵全体を
                    # 止めず、置いたあとのキャンバスからこの工程を描き直す（B-708）。利用者が止めたときは描き直さない
                    receipt["again"] = True
                    return
                player.placing = True
                try:
                    shown = before if self.last_frame is None else qimage_to_pil(self.last_frame).convert("RGB")
                    drew = self.last_frame is not None   # 筆のコマを 1 枚でも見せたか
                    if (why == "exhausted" and not replay.remaining.getbbox()
                            and shown.tobytes() == after.tobytes()):
                        undo_install, _ = outer._before_mandatory_pro_install(clear_overlay=False)
                        try:
                            install()
                            if qimage_to_pil(canvas.flatten()).convert("RGB").tobytes() != shown.tobytes():
                                raise ValueError("表示と確定の画素が異なります")
                            outer._pro_tool = tool
                            canvas.rebuild()
                        except Exception:
                            undo_install()
                            raise
                        receipt["accepted"] = True
                        # Never record the pending full target or an aborted
                        # frame as a successful drawing stage.
                        outer.recorder.add_presented(shown)
                        return
                    if why == "exhausted":
                        receipt["reason"] = "筆で描いた画素から工程の完了を確認できません"
                    # Persist the actual last presented frame independently of
                    # the guide/target. Preserve the user's prior layers.
                    # 下のレイヤーは元の見え方に戻したので、戻した絵との差を途中のレイヤーに置く
                    fields = ImageChops.difference(original, shown).split()
                    mask = ImageChops.lighter(ImageChops.lighter(fields[0], fields[1]), fields[2])
                    # 筆が 1 コマも出ないうちに止まった回は、描いた画素が無い。before は下のレイヤーを仮に薄くした・隠した
                    # 見え方なので、元の絵との差を途中のレイヤーに焼き込むと、描いていない減光が絵に残った
                    if drew and mask.getbbox():
                        mask = mask.point(lambda p: 255 if p else 0)
                        partial = shown.convert("RGBA")
                        partial.putalpha(mask)
                        if light:
                            drawn = (np.asarray(shown) != before_rgb).any(axis=2)
                            partial = Image.fromarray(film_where(drawn), "RGBA")   # 途中で止めた影・明暗も明度の膜だけ（#449）
                        canvas.snapshot_all()
                        canvas.layers.append(Layer(f"途中（Plus・{kind}）", qimage_from_pil(partial)))
                        # 道具の物として覚える。描けなかった枚の途中の絵は、次の枚の描き終わりに残さない
                        outer.__dict__.setdefault("_pro_made", set()).add(canvas.layers[-1].uid)
                        canvas.rebuild()
                        receipt["partial"] = shown.copy()
                    elif mask.getbbox():
                        # 下のレイヤーを戻した今の見え方（元の絵）を、途中の PNG としてだけ残す（レイヤーには足さない）
                        receipt["partial"] = original.copy()
                except Exception as error:
                    receipt["reason"] = f"表示途中を確定できません（{error}）"
                finally:
                    player.placing = False
        guard = Guard()
        replay.frame = guard.frame
        replay.step = guard.step
        replay.plus_presented = guard.plus_presented
        replay.plus_finish = guard.plus_finish
        replay.plus_owned = owned   # 範囲を選ぶなど、絵の変わらない知らせで筆を切らない（B-600）
        player.show(before, after, keep=False, tool=tool, ordered=True, replay=replay, skip_on_input=False,
                    paint_into=paint_into)
        if player.active() and self.activity.started is not None:
            self.progress_popup.keep_canvas_visible(str(tag.get("phase") or kind))

    def _plus_stage_content(self, image, kind, tag, job, epoch, player):
        """Plus の色の工程で、レイヤーに置く中身を裏の糸で求める。返りは {"args": 計算に渡した物, "content": 中身}。
        待つ間に作品・レイヤー・描く仕事が変わったら None（置かない）。計算の失敗は、前と同じく呼び手へ投げる"""
        import threading
        from PySide6.QtCore import QEventLoop, QTimer
        from atelier.paint import pro_layers as pro
        canvas = self.canvas

        def capture(*args):
            raise _StageInputs(args)
        rollback, signature = self._before_mandatory_pro_install(clear_overlay=False)
        player.placing = True
        try:
            # 置くときと同じ手順（レイヤーを足す、下の工程を薄くする・隠す）で下の見え方を求め、計算の手前で戻る
            self._pro_put(image, kind, refresh=False, keep_ink=tag.get("keep_ink", True),
                          exact_color=kind in pro.COLOR_KINDS, line_overlay=False, content_of=capture)
        except _StageInputs as got:
            args = got.args
        else:
            args = None
        finally:
            try:
                rollback()
            finally:
                player.placing = False
        if args is None:
            return {}
        state = signature(None)
        done = threading.Event()
        out = {}

        def work():
            try:
                out["content"] = _stage_layer_content(*args)
            except BaseException as error:  # noqa: BLE001  画面のスレッドで投げ直す
                out["error"] = error
            finally:
                done.set()
        threading.Thread(target=work, daemon=True, name="plus-stage-layer").start()
        if not done.is_set():
            # 計算の間も画面のスレッドは知らせを回す（止める・閉じるにも答える）。終わりは 10 ミリ秒ごとに見る
            loop = QEventLoop()
            beat = QTimer()
            beat.setInterval(10)
            beat.timeout.connect(lambda: done.is_set() and loop.quit())
            beat.start()
            try:
                if not done.is_set():
                    loop.exec()
            finally:
                beat.stop()
        if "error" in out:
            raise out["error"]
        if (job is not self._worker or self.thread is None or canvas.document_epoch != epoch
                or player.active() or signature(None) != state):
            return None
        return {"args": args, "content": out["content"]}

    def _stroke_layer_writer(self, layer):
        """筆の透明なインクを工程のレイヤーに重ねる。再生開始時の下地を一度だけ控える。"""
        from PySide6.QtGui import QPainter

        canvas = self.canvas
        under = None
        begun = layer.put_backs

        def write(ink, *, replace=False):
            nonlocal under
            index = next((i for i, item in enumerate(canvas.layers) if item is layer), None)
            if index is None or layer.put_backs != begun:   # 見せている間に元に戻された。戻した絵の上に書かない
                return
            if replace:
                layer.image = ink.copy()
                canvas.items[index].update()
                canvas.replay_frame_changed.emit()
                return
            if under is None:
                under = layer.image.copy()
            out = under.copy()
            q = QPainter(out)
            q.drawImage(0, 0, ink)
            q.end()
            layer.image = out
            canvas.items[index].update()
            canvas.replay_frame_changed.emit()

        return write

    def _retire_sketches(self, kind: str, live: dict) -> list:
        """Pro の工程が線画から先へ進んだら、ラフ画とアタリのレイヤーを隠す。返りは隠した名前。
        清書に入ったとき（清書から後の種類が、清書より前の種類の次に来たとき）と、色の工程（塗り）に入ったときの、移り目の 1 回だけ隠す。
        見えたままだと、清書がラフ画とアタリの線まで清書しようとし、下塗りの間もラフ画が見え続けた。
        清書の元の線画は、ここでは隠さない。清書を描き終えたときに隠してある（pro_tool_draw の _under_end。塗り以降は何も隠さない）。
        表示に戻すのは利用者だけで、同じ工程の中で利用者が出したレイヤーは隠し直さない。選んだレイヤーと並びには触らない。
        Pro の見張り（atelier/paint/pro_guard.py）があれば、ラフ画とアタリは見張りの通す口（retire_sketches）で隠す"""
        from atelier.paint import pro_layers as pro
        last = getattr(self, "_pro_last_kind", None)
        self._pro_last_kind = kind
        entering = pro.after_clean(kind) and (not pro.after_clean(last) or (kind == "塗り" and last != "塗り"))
        if not entering:
            return []
        try:
            from atelier.paint import pro_guard
        except ImportError:
            hidden = pro.retire_sketches(live)
        else:
            hidden = pro_guard.retire_sketches(live, kind)
        if hidden:
            self.canvas.rebuild()
            if hasattr(self, "_refresh_layers"):
                self._refresh_layers()
        return hidden

    def _pro_phase_status(self, msg: str) -> list:
        """工程の知らせ（「工程 i/N「名前／…」」）で、Pro の工程が清書か色の工程に入ったことを知り、絵が届く前にラフ画とアタリ
        を隠す。工程の絵が届くのは描き終えてからなので、絵を待つと清書を描いている間ずっとラフ画が見えた"""
        import re
        m = re.search(r"工程 \d+/\d+「([^」／]+)", msg or "")
        if m is None:
            return []
        from atelier.ai import phases
        name = phases.phase_name(m.group(1))
        if name not in phases.NAMES or name in phases.HIDDEN:
            return []
        if not self._pro_drawing():
            return []
        from atelier.app.settings import PLUS
        if getattr(self, "settings", None) is not None and self.settings.get("draw_way") == PLUS:
            return []
        queue = getattr(self, "_pro_tool_queue", None)
        if queue is not None and (queue.active() or queue.waiting()):
            return []   # 道具がまだ前の工程を描いている。描いている線のレイヤーを隠さない（届いた絵の側で隠す）
        return self._retire_sketches(phases.layer_of(name), self._pro_live())

    def _pro_put(self, img, kind: str, *, keep_ink: bool = True, refresh: bool = True,
                 exact_color: bool = False, line_overlay: bool | None = None, content_of=None):
        """工程の絵を、その種類のレイヤーに置く（無ければ足す）。見せ方（筆）は呼び手が受け持つ。
        content_of は色の工程の中身の求め方（既定は _stage_layer_content）。Plus は裏の糸で先に求めた物を渡す"""
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QColor
        from atelier.app.window.image_convert import qimage_to_pil, qimage_to_pil_rgba
        from atelier.paint import hand_ink, pro_layers as pro
        from atelier.paint.canvas import Layer, blank
        canvas = self.canvas
        if not canvas.layers:
            canvas.new_canvas(*img.size)
        selection = canvas.layers[canvas.current] if 0 <= canvas.current < len(canvas.layers) else None
        live = self._pro_live()
        self._pro_layers = live
        src = self._pro_src = getattr(self, "_pro_src", None) or {}
        if not live:
            # この回の初めの 1 枚。ここだけ「元に戻す」に積み、紙も同じ 1 手で足す
            canvas.snapshot_all()
            self._pro_undo = canvas.undo_stack[-1] if canvas.undo_stack else None
            self._pro_know_prior()
            if pro.is_blank(qimage_to_pil_rgba(canvas.flatten())):
                # 白いだけのキャンバスは、そのまま紙にする（紙を足さない）。新しく描く回は描き終えるとキャンバスを置き換えるので、
                # 絵の大きさに合わせておく（余白や縦横の歪みの無い線を描ける）。元に戻すで前の大きさに戻る
                if getattr(getattr(self, "mode", None), "currentIndex", lambda: 0)() == 0 and canvas.size_px() != img.size:
                    for layer in canvas.layers:
                        hand_ink.reshape(layer, lambda image: image.scaled(img.width, img.height, Qt.IgnoreAspectRatio, Qt.FastTransformation))
                    canvas.rebuild()
                    canvas.fit()
            else:
                # 前の絵があるキャンバスでは、白い紙を 1 枚足してから描く（前の絵には触らない）
                w, h = canvas.size_px()
                live[pro.PAPER] = Layer(pro.PAPER, blank(w, h, QColor("white")))
                canvas.layers.append(live[pro.PAPER])
        size = canvas.size_px()
        fitted = pro.fit(img, size)
        layer = live.get(kind)
        if layer is None:
            earlier = pro.KINDS[:pro.KINDS.index(kind)]
            for name, value in pro.FADE.get(kind, {}).items():
                previous = 1.0
                for stage in earlier:
                    if stage in live:
                        previous = pro.FADE.get(stage, {}).get(name, previous)
                if name in live and live[name].opacity == previous:
                    live[name].opacity = value
            # 構図ラフ・アタリ・描き込みラフは線画までの物。清書から後は隠す（pro.HIDE。消さない）
            for name in pro.hide_for(kind, live, keep_ink=keep_ink):
                if name in live:
                    live[name].visible = False
                    live[name].hid_for_result = False   # 工程の決まりで隠した物は、描き終わりに出し直さない
            layer = Layer(kind, blank(*size))
            rank = pro.KINDS.index(kind)
            above = [live[k] for k in pro.KINDS[rank + 1:] if k in live]
            if above:   # 上の種類が先にある（工程を戻った）ときは、その下に差し込む。番号がずれるので並びを積む
                canvas.snapshot_all()
                at = next(i for i, x in enumerate(canvas.layers) if any(x is a for a in above))
                canvas.layers.insert(at, layer)
            else:
                canvas.layers.append(layer)
            live[kind] = layer
        src[kind] = img.copy()
        if kind in pro.LINE_KINDS:
            content = pro.line_layer(fitted, mono=kind in pro.PENCIL_KINDS)
        else:
            was = layer.visible
            layer.visible = False   # 下の見え方（紙と線画）と違う所だけを置く
            below = qimage_to_pil(canvas.flatten())
            layer.visible = was
            fill = pro.fit(src["塗り"], size) if src.get("塗り") is not None else None
            content = (content_of or _stage_layer_content)(kind, fitted, below, fill, exact_color)
        self._set_layer_image(layer, content)
        if kind == "塗り" and line_overlay is not None:
            # 線を強調する画風の回か（描く側が塗りの印に入れた keep_ink）。線の重ねのレイヤーを置くかを決める。
            # 印に無い回（前の版の印、筆の経路の下塗り）は置かない
            self._pro_keep_ink = bool(line_overlay)
        if kind in pro.COLOR_KINDS:
            self._pro_line_overlay(refresh=False)
        active = next((i for i, x in enumerate(canvas.layers) if x is selection), None)
        canvas.current = active if active is not None else next(i for i, x in enumerate(canvas.layers) if x is layer)
        if refresh:
            canvas.rebuild()
            if hasattr(self, "_refresh_layers"):
                self._refresh_layers()

    def _pro_line_overlay(self, refresh: bool = True):
        """線を強調する画風の回で、塗りの上に「線の重ね」のレイヤー（清書の線を周りの色で色トレスした線）を一番上に置く。
        塗り・影・仕上げが線を埋めても、線が絵に残る。線を強調しない画風の回、清書が無い回は置かない。
        置いたあとは普通のレイヤーなので、利用者が隠す・消す・不透明度を変えられる"""
        from atelier.app.window.image_convert import qimage_to_pil, qimage_to_pil_rgba
        from atelier.paint import pro_layers as pro
        from atelier.paint.canvas import Layer, blank
        if not getattr(self, "_pro_keep_ink", False):
            return None
        live = self._pro_live()
        ink = live.get("清書")
        if ink is None:
            return None
        canvas = self.canvas
        layer = live.get(pro.OVERLAY)
        below = qimage_to_pil(canvas.flatten(without=layer) if layer is not None else canvas.flatten())
        content = pro.line_overlay(qimage_to_pil_rgba(ink.image), below)
        if layer is None:
            layer = Layer(pro.OVERLAY, blank(*canvas.size_px()))
            canvas.layers.append(layer)
            live[pro.OVERLAY] = layer
            self._pro_layers = live
        elif canvas.layers[-1] is not layer:   # 後から足した色のレイヤーより上に置き直す
            canvas.layers.remove(layer)
            canvas.layers.append(layer)
        self._set_layer_image(layer, content)
        if refresh:
            canvas.rebuild()
            if hasattr(self, "_refresh_layers"):
                self._refresh_layers()
        return None

    @staticmethod
    def _set_layer_image(layer, content):
        from PySide6.QtGui import QImage
        from atelier.app.window.image_convert import qimage_from_pil
        layer.image = qimage_from_pil(content).convertToFormat(QImage.Format_ARGB32_Premultiplied)
        layer.path = ""

    def _put_pro_final(self, path: str, replace: bool, reveal: bool = True, note: str = "", stopped: bool = False,
                       exact_color: bool = False) -> bool:
        """Pro モードで描き終えた絵を置く。Pro のレイヤー（紙・ラフ画・アタリ・線画・清書・塗り）を残したまま、
        replace なら前の絵を置き換える（元に戻すで戻せる）。見えている絵は最後の絵と同じにする（「塗り」に違う所を置く）。
        崩れが残った回も、replace を付けずにここを通し、見えている絵をその回で最後に描けた絵にそろえる。
        reveal を外すと筆を動かさない（止めた回。止めたあとに筆が動き出さないように）。
        note は見えている一番上のレイヤーの名前の後ろに足す言葉（検品を通っていない絵に付ける。Pro のレイヤーでも名前で見分けられるように）。
        stopped は止めた回: 止めた瞬間の見え方（レイヤーの表示と不透明度）を変えず、線で終わる頼みの処理も通さない
        （前は通していて、止めると薄くしたラフ画・アタリ・線画が隠れ、ラフ画だけの回には「線画」のレイヤーまで足した）。
        元に戻すの手も新しく積まず、この回の初めの 1 手にまとめる（_fold_pro_undo。止めずに描き終えた回と同じ手の数にする）。
        この回に Pro のレイヤーが無ければ何もせず False（呼び手が今までどおり置く）"""
        self._pro_rounds = {}   # 次の絵（2 枚描く回の 2 枚目）の工程は初回から数え直す（1 枚目の工程を直しに数えない）
        if getattr(self, "_pro_tool_used", False) and getattr(self, "_pro_draw_on_layer", False) and not stopped:
            # 道具で工程のレイヤーに直に描いた回（精度優先の既定）は、道具が描いた物がこの回の結果。描き終わりの絵で描き直さず、
            # 検品を通っていない絵は、描いている工程を描き終えたあとに名前だけを足す
            self._tool_settle_left()
            if note:
                self._tool_queue().add("名前", lambda: self._tool_note(note))
            return True
        if getattr(self, "_pro_tool_used", False) or (reveal and not stopped and not self._pro_live() and self._pro_tool_turn()):
            # 道具で描く Pro の回は、工程の絵がまだ道具に届いていなくても、描き終わりの絵を手本にして道具で描く（なぞって見せない）
            return self.tool_draw_final(path, reveal=reveal and not stopped, replace=replace and not stopped, note=note)
        live = self._pro_live()
        if not live:
            return False
        from PIL import Image
        from PySide6.QtGui import QColor
        from atelier.app.window.image_convert import qimage_to_pil
        from atelier.paint import pro_layers as pro
        from atelier.paint.canvas import Layer, blank
        with Image.open(path) as f:
            final = f.convert("RGB")
        canvas = self.canvas
        selection = canvas.layers[canvas.current] if 0 <= canvas.current < len(canvas.layers) else None
        src = dict(getattr(self, "_pro_src", None) or {})
        direct = bool(reveal and getattr(self, "_pro_draw_on_layer", False)
                      and (not replace or final.size == canvas.size_px()))
        if getattr(self, "_pro_draw_on_layer", False) and not stopped:
            # 筆で工程のレイヤーに描いた回は、筆が描いた物がこの回の結果。最後の絵で画素を差し替えない・前の絵のレイヤーを外さない
            # （前は描き終わりに「塗り」を最後の絵に作り直して筆で出し直し、まとめて絵が出てきた）。名前だけで見分ける
            self._pro_layers = live
            layers = canvas.layers
            top = max((i for i, x in enumerate(layers) if x.visible and any(x is v for v in live.values())), default=None)
            kind = next((k for k, v in live.items() if top is not None and v is layers[top]), None)
            if note and kind is not None and kind != pro.PAPER:
                layers[top].name = kind + note
                if hasattr(self, "_refresh_layers"):
                    self._refresh_layers()
            return True
        prior_ink = {k: layer.image.copy() for k, layer in live.items()} if direct else {}
        before = self._reveal_start(cover=not direct) if reveal else None
        if stopped:
            if not self._fold_pro_undo():
                canvas.snapshot_all()
        elif not (replace and self._merge_pro_undo()):
            canvas.snapshot_all(whole=replace)
        added = self._pro_added(live)
        if replace:
            canvas._clear_marks()   # 前の絵の赤ペンの枠を新しい絵の上に残さない（place_result の置き換えと同じ）
            size, canvas_size = final.size, canvas.size_px()
            resized = size != canvas_size
            paper = live.get(pro.PAPER) or Layer(pro.PAPER, blank(*size, QColor("white")))
            if resized:
                paper.image = blank(*size, QColor("white"))
            stack = [paper] + [live[k] for k in pro.KINDS if k in live]
            if resized:   # 線は元の工程の絵から、新しい大きさで作り直す（縮めた線を引き伸ばさない）
                for k in pro.LINE_KINDS:
                    if k in live and k in src:
                        self._set_layer_image(live[k], pro.line_layer(pro.fit(src[k], size), mono=k in pro.PENCIL_KINDS))
            swapped = self._pro_only_drawn(added)
            selection = next((new for (old, _), (new, _) in zip(added, swapped) if old is selection), selection)
            added = swapped
            for layer, under in added:   # 描いている間の並びのまま、すぐ下にあった工程のレイヤーの上に戻す
                if resized:
                    self._refit_added(layer, canvas_size, size)
                at = next((i for i, x in enumerate(stack) if x is under), 0)
                stack.insert(at + 1, layer)
            canvas.layers = stack
            live[pro.PAPER] = paper
            if self._pro_prior is not None:   # 2 枚目の絵では、1 枚目に足した物も前の絵の物
                self._pro_prior = frozenset(layer.uid for layer, _under in added)
                self._pro_watch()
            canvas.set_selection(None)
        else:
            size, resized = canvas.size_px(), False
        if not stopped:
            # 描いている間の「背景を消す」などが結果を見せるために隠した、工程のレイヤーと利用者が足したレイヤーを出す
            # （利用者が隠した物と、工程の決まりで隠す下描きは出さない）。隠れたままだと、仕上げを隠したときに塗りも影も無い絵になった（B-710）
            retired = {name for k in live for name in pro.hide_for(k, live)}
            for k, layer in [*live.items(), *((None, layer) for layer, _under in added)]:
                if layer.hid_for_result:
                    layer.hid_for_result = False
                    layer.visible = layer.visible or k not in retired
        picture = pro.fit(final, size)
        if not pro.has_color(live) and not stopped:
            # 線で終わる頼み: 最後の絵は線の絵。一番上の線（清書があれば清書、無ければ線画）のレイヤーを最後の線にし、
            # その下の線のレイヤーは隠す（消さない）
            top = pro.top_line(live)
            for k in pro.hide_for("塗り", live):
                if k in live and k != top:
                    live[k].visible = False
            if top not in live:
                live[top] = Layer(top, blank(*size))
                canvas.layers.append(live[top])
            self._set_layer_image(live[top], pro.line_layer(picture))
            live[top].visible = True
        # 影・明暗・ハイライトのレイヤーがあれば、最後の絵との違いは一番上の「仕上げ」に置く（塗りに戻すと上の影の分まで塗りに入る）
        last = pro.final_kind(live)
        paint = live.get(last)
        shown = paint.visible if paint is not None else True
        if paint is not None:
            paint.visible = False
        # 仕上げより上に利用者が足したレイヤーは、下の見え方に入れない（入れると、そのレイヤーの分だけ仕上げの色がずれる）
        over = canvas.layers[next((i for i, x in enumerate(canvas.layers) if x is paint), len(canvas.layers)):] if replace else []
        over = [x for x in over if x is not paint and x.visible]
        for x in over:
            x.visible = False
        below = qimage_to_pil(canvas.flatten())
        for x in over:
            x.visible = True
        content = pro.paint_layer(picture, below, exact=exact_color)
        if paint is None and content.getbbox() is not None and not stopped:
            # 今のレイヤーだけでは最後の絵と見え方が違う所（紙が白でない線の絵など）が残った。違う所だけを置いて合わせる
            paint = live[last] = Layer(last, blank(*size))
            canvas.layers.append(paint)
        if paint is not None:
            self._set_layer_image(paint, content)
            paint.visible = shown if stopped else True
        self._pro_layers = live
        top = max(i for i, x in enumerate(canvas.layers) if any(x is v for v in live.values()))
        canvas.current = next((i for i, x in enumerate(canvas.layers) if x is selection), top)
        kind = next((k for k, v in live.items() if v is canvas.layers[top]), None)
        if note and kind is not None:
            canvas.layers[top].name = kind + note   # 検品を通っていない絵は、見えている一番上のレイヤーの名前で見分ける
        if direct and kind in pro.KINDS:
            layer = canvas.layers[top]
            after = qimage_to_pil(canvas.flatten())
            settled = layer.image.copy()
            layer.image = prior_ink.get(kind) or blank(*size)
        canvas.rebuild()
        if resized:
            canvas.fit()
        if hasattr(self, "_refresh_layers"):
            self._refresh_layers()
        if direct and kind in pro.KINDS:
            player = self._player()
            player.placing = False
            replay = pro.LocalCorrectionReplay(lambda: layer.image, settled, settle_unchanged=True)
            write = self._stroke_layer_writer(layer)
            player.show(before, after, keep=False, tool=getattr(self, "_pro_tool", None),
                        ordered=True, replay=replay, paint_into=lambda frame: write(frame, replace=True))
        elif reveal:
            self._reveal_placed(before)
        return True

    def _pro_added(self, live: dict) -> list:
        """描いている間に足されたレイヤー（加工の結果、利用者のレイヤー）と、利用者が描き足した前からあるレイヤー、
        それぞれのすぐ下にある工程のレイヤーの組。上から順。
        描き終わりの置き換えは前の絵のレイヤーを外す物で、描いている間に足した物まで外すと、元に戻すにも残らず消えた（B-710）。
        描く前の並びが分からない回は空（前と同じく、紙と工程のレイヤーだけにする）"""
        from atelier.paint import hand_ink
        prior = getattr(self, "_pro_prior", None)
        if prior is None:
            return []
        work = {layer.uid for layer in getattr(self.canvas, "_phase_layers", [])}   # 工程の絵の隠したレイヤーは、道具が足した物
        work |= set(getattr(self, "_pro_made", None) or ())
        got, under = [], None
        for layer in self.canvas.layers:
            if any(layer is x for x in live.values()):
                under = layer
            elif layer.uid not in work and (layer.uid not in prior or hand_ink.drew_on(layer)):
                got.append((layer, under))
        return got[::-1]

    def _pro_only_drawn(self, added: list) -> list:
        """残すレイヤー（_pro_added）のうち描く前からあった物を、利用者が描き足した分だけの絵のレイヤーに替えて、同じ形の並びで返す
        （前の絵を戻さない）。描いている間は利用者のレイヤーの画素を書き換えない決まり（pro_guard）なので、元のレイヤーには触らず、
        同じ番号の新しいレイヤーをその場所に置く。並び（canvas.layers）、選択、ピックアップも付け替える"""
        from atelier.paint import hand_ink, pro_guard
        canvas, out = self.canvas, []
        for layer, under in added:
            if layer.uid in self._pro_prior and hand_ink.drew_on(layer):
                mine = layer.share()
                mine.image, mine.hand, mine.path = hand_ink.only_own(layer), None, ""
                pro_guard.stand_in(canvas, layer, mine)
                if canvas.front_layer is layer:
                    canvas.front_layer = mine
                layer = mine
            out.append((layer, under))
        return out

    def _carry_added(self, job) -> list:
        """1 枚目の描き終わりに戻る前に、2 枚目からを描いている間に利用者が足した・描き足したレイヤーを控える。
        返りは（1 枚目と一緒に残した並びでの番号。足した物は None、レイヤー）。戻したあとに _put_carried で置く"""
        known = getattr(job, "plus_first_layers", None) or {}
        self._pro_live()
        tools = {*self._pro_made, *(layer.uid for layer in getattr(self.canvas, "_phase_layers", []))}
        return [(known.get(layer.uid), layer) for layer in self.canvas.layers if layer.uid not in tools]

    def _put_carried(self, carried: list):
        """1 枚目の絵に戻したキャンバスへ、_carry_added で控えたレイヤーを置く。1 枚ずつ描く回と同じく仕上げの下に入れ、
        見える絵は 1 枚目の絵のままにする。元に戻す 1 回で、持ってくる前の並びに戻る。
        控えずに戻すと、2 枚目の間に足したレイヤーと加工の結果がレイヤーの欄から消えた（B-710）"""
        from atelier.app.window.image_convert import qimage_to_pil
        from atelier.paint import pro_layers as pro
        canvas = self.canvas

        def state(layer):
            return layer.name, layer.image, layer.visible, layer.opacity, layer.mask, layer.mask_on
        size = canvas.size_px()
        news = []
        for i, layer in carried:
            old = (layer.image.width(), layer.image.height())
            if old != size:
                self._refit_added(layer, old, size)
            if layer.hid_for_result:   # 加工が結果を見せるために隠した物
                layer.visible, layer.hid_for_result = True, False
            if i is None or i >= len(canvas.layers):
                news.append((None, layer))
            elif state(canvas.layers[i]) != state(layer):
                news.append((i, layer))
        if not news:
            return
        canvas.snapshot_all()
        stages = [i for i, x in enumerate(canvas.layers) if x.name.partition("（")[0] in pro.KINDS and x.visible]
        at = stages[-1] if stages else len(canvas.layers)   # 見えている一番上の工程のレイヤー（仕上げ）のすぐ下に入れる
        top = canvas.layers[at] if stages else None
        fits = top is not None and top.name.partition("（")[0] in pro.COLOR_KINDS and top.opacity == 1.0 and top.mask is None
        look = qimage_to_pil(canvas.flatten(without=canvas.layers[at + 1:])) if fits else None
        chosen = canvas.layers[canvas.current]
        for i, layer in (x for x in news if x[0] is not None):   # 1 枚目にもあり、描き足した物は、その場所で置き換える
            chosen = layer if canvas.layers[i] is chosen else chosen
            canvas.layers[i] = layer
        canvas.layers[at:at] = [layer for i, layer in news if i is None]
        canvas.current = next(i for i, x in enumerate(canvas.layers) if x is chosen)
        if fits:   # 仕上げは下の見え方と違う所だけを持つので、下に物が入った分を作り直す
            over = canvas.layers[next(i for i, x in enumerate(canvas.layers) if x is top):]
            self._set_layer_image(top, pro.paint_layer(look, qimage_to_pil(canvas.flatten(without=over)), exact=True))
        canvas.rebuild()
        self._refresh_layers()

    @staticmethod
    def _refit_added(layer, old: tuple, new: tuple):
        """描いている間に足したレイヤーを、描き終わりの絵の大きさ new に合わせる。工程の絵はキャンバス old の真ん中に縦横比を保って
        収めてある（pro.fit）ので、その四角を切り出して広げ、絵の同じ所に重なるようにする"""
        from PySide6.QtCore import Qt
        k = min(old[0] / new[0], old[1] / new[1])
        w, h = max(1, round(new[0] * k)), max(1, round(new[1] * k))

        def refit(image):
            return image.copy((old[0] - w) // 2, (old[1] - h) // 2, w, h).scaled(*new, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        layer.image = refit(layer.image)
        if layer.mask is not None:
            layer.mask = refit(layer.mask)

    def _fold_pro_undo(self) -> bool:
        """止めた回で、この回の初めの 1 手（描く前の並び）のあとに積んだ並びの手を、その 1 手にまとめる。
        元に戻す 1 回で、この回が置いた物（Pro のレイヤーと隠したレイヤー）を全部外すため。初めの 1 手はそのまま残す
        （白紙の 1 手は別に残り、止めずに描き終えた回と同じ 2 手になる）。初めの 1 手が見つからないか、
        そのあとに利用者の描いた 1 手がある回はまとめず False"""
        canvas = self.canvas
        first, self._pro_undo = getattr(self, "_pro_undo", None), None
        stack = canvas.undo_stack
        at = next((k for k, e in enumerate(stack) if e is first), None)
        if at is None or any(e[0] != "all" for e in stack[at + 1:]):
            return False
        if len(stack) > at + 1:
            del stack[at + 1:]
            del canvas.undo_names[at + 1:]
            canvas.history_changed.emit()
        canvas.redo_stack.clear()
        canvas.redo_names.clear()
        return True

    def _merge_pro_undo(self) -> bool:
        """描き終わりの置き換えを、この回の初めの 1 枚で積んだ 1 手（描く前の並び）にまとめる。元に戻す 1 回で描く前の絵に戻すため。
        前は置き換えを別の 1 手で積んだので、1 回目の元に戻すは置き換えだけを戻し、Pro のレイヤーと描いた絵が残った。
        まとめた 1 手には、置き換えと同じく赤ペンの印と保存先も持たせる（まだ前の絵の物。印を消す・保存先を替えるのはこのあと）。
        初めの 1 手が見つからない（履歴の上限で押し出された）か、そのあとに利用者の描いた 1 手がある回はまとめず False"""
        canvas = self.canvas
        first, self._pro_undo = getattr(self, "_pro_undo", None), None
        stack = canvas.undo_stack
        at = next((k for k, e in enumerate(stack) if e is first), None)
        if at is None or any(e[0] != "all" for e in stack[at + 1:]):
            return False
        del stack[at + 1:]
        del canvas.undo_names[at + 1:]
        stack[at] = tuple(first[:4]) + (canvas._whole_state(),)
        canvas.redo_stack.clear()
        canvas.redo_names.clear()
        canvas.history_changed.emit()
        return True

    def put_result(self, path: str, name: str, replace: bool = False, whole: bool = False, reveal: bool = False) -> bool:
        """AI の結果を置く。設定「AI の結果の置き場」が「別ファイル」なら新しい作業ファイル（別のウィンドウ）で開き、
        今のキャンバスには触らない。既定の「上のレイヤー」なら一番上の新しいレイヤーに置いて選ぶ。キャンバスに置いたら True。
        結果は筆を通さず、置いた所でそのままキャンバスに出す（加工・修正・AI モード・Select モード）。
        reveal は Pro モードで描いている回の描いた絵だけ（place が立てる）で、置く前の絵から筆で描き込む様子を見せる"""
        if self.settings.get("result_place") == "別ファイル":
            self.open_in_new_file(path)
            return False
        if reveal:
            before = self._reveal_start()
            self.canvas.place_result(path, name, replace=replace, whole=whole)
            self._reveal_placed(before)
        else:
            self._reveal_end()
            self.canvas.place_result(path, name, replace=replace, whole=whole)
        return True

    def _pro_drawing(self) -> bool:
        """今の回が、Pro モード（工程に分けて描く）で描いている回か。筆で描き込む見せ方（brush_reveal）を動かすのはこの回だけ。
        裏で動いているのが描く仕事（Job の「描く」）で、その描き手がこの回を工程に分けて描いている・描いたとき（工程の記録が
        ある）だけ True。描き方の設定は見ない。設定が Pro モードでも、ラフ・参考画像から描く回は 1 回で描くので False。
        直し（赤ペン）・ちびキャラ・加工の裏の処理・描き終えたあとも False（描き手に残った前の回の工程の記録では True にしない）。
        枚数が 2 枚以上の回は、次の枚を描き始めると描き手の記録が戻る。前の枚を工程に分けて描いたこと（Job の phased）も見る"""
        job = getattr(self, "job", None)
        if self.thread is None or job is None or getattr(self, "_worker", None) is not job or getattr(self, "job_kind", None) != "draw":
            return False
        studio = getattr(self, "job_studio", None) or self.studio
        return (getattr(job, "phased", False) is True or getattr(studio, "last_phase_keep", None) is not None
                or bool(getattr(studio, "last_phases", None)))

    def _reveal_end(self):
        """筆を通さない結果・途中の絵を出す前に呼ぶ。前の Pro モードの回の筆がまだ動いていれば見せ終え、
        残っている重ね絵（置く前の覆い、見せ終えた途中の絵）も外す。残すと、置いた結果が重ね絵の下に隠れる"""
        player = getattr(self, "_phase_player", None)
        if player is not None:
            player.finish()
            player.shown = None   # 外した重ね絵を、次の見せ方の出発点にしない
        queue = getattr(self, "_pro_tool_queue", None)
        if queue is not None and queue.active() and not (self.thread is not None and self._pro_drawing()):
            # 前の Pro の回の道具がまだ描いている所へ、ほかの結果を置く・別の回を描く。道具を上げ、残りの工程は描かない
            # （描いた所までは残る）。描き続けると、置いた結果のあとに前の回の工程のレイヤーを立てて上から描いた
            queue.finish()

    def _reveal_start(self, *, cover: bool = True):
        """Pro モードで描いている回の結果を置く前に呼ぶ（put_result の reveal）。
        置く前にキャンバスに見えている絵（途中の絵を見せていれば、その絵）。筆で描き込む出発点にする。
        見せ方が止まっているときは、置く前にその絵で重ね絵を覆っておく。置く処理の途中で
        画面やレイヤーの欄の更新が走っても、置いた完成絵が先に出ないようにするため"""
        try:
            from atelier.app.window.image_convert import qimage_to_pil
            from atelier.paint.brush_reveal import Player
            player = getattr(self, "_phase_player", None)
            if player is None:
                player = Player(self.canvas)
                self._phase_player = player
            player.placing = True   # 置くことでレイヤーが変わっても、描いている筆を飛ばさない
            shown = player.visible()
            before = shown if shown is not None else (qimage_to_pil(self.canvas.flatten()) if self.canvas.layers else None)
            if cover and before is not None and not player.active():
                player.cover(before)
            return before
        except Exception:   # noqa: BLE001  見せ方の失敗で置くのを止めない
            return None

    def _reveal_placed(self, before):
        """Pro モードで描いている回の結果を置いたあと、置く前の絵から筆（消すときは消しゴム）で描き込む様子を見せる。
        絵はもうレイヤーにあるので、見せ終えたら重ね絵を外す。加工・修正・AI モードの結果はここを通さない（そのまま出す）"""
        try:
            from atelier.app.window.image_convert import qimage_to_pil
            from PIL import Image
            from atelier.paint.brush_reveal import Player
            if getattr(self, "_phase_player", None) is None:
                self._phase_player = Player(self.canvas)
            player = self._phase_player
            player.placing = False
            canvas = self.canvas
            after = qimage_to_pil(canvas.flatten())
            # 覗く窓（重ね絵）を外したので、置いた絵はそのままではすぐ見えてしまう（いきなり結果が出た）。
            # 筆が描いている間の絵は一番上の見えているレイヤーに描き込み、描き終えたら（飛ばしたときも）レイヤーを置いた絵に戻す
            shown = [i for i, x in enumerate(canvas.layers) if x.visible]
            if before is None or not shown or before.size != after.size:
                before = Image.new("RGB", after.size, "white")   # 前の絵が無い回は白い紙から描く
            layer = canvas.layers[shown[-1]] if shown else None
            if layer is None:
                return
            settled, was, begun = layer.image.copy(), (layer.opacity, layer.visible), layer.put_backs
            from atelier.app.window.image_convert import qimage_from_pil
            from PySide6.QtGui import QImage
            layer.image = qimage_from_pil(before.convert("RGB")).convertToFormat(QImage.Format_ARGB32_Premultiplied)
            layer.opacity = 1.0
            canvas.rebuild()
            write = self._stroke_layer_writer(layer)
            done = []

            def settle():
                if done:
                    return
                done.append(True)
                try:
                    canvas.replay_finished.disconnect(settle)
                except (RuntimeError, TypeError):
                    pass
                if layer.put_backs == begun and any(x is layer for x in canvas.layers):   # 見せている間に元に戻されたら書かない
                    layer.image = settled
                    layer.opacity, layer.visible = was
                    canvas.rebuild()
                    if hasattr(self, "_refresh_layers"):
                        self._refresh_layers()
            canvas.replay_finished.connect(settle)
            # 描き終わりの絵は最後の工程の絵から出来ているので、最後に届いた工程の画材で描き込む（色の工程なら筆、線で終わる頼みなら G ペン）。
            # 前は画材を渡さず、既定のペンと筆の筆になっていた
            player.show(before, after, keep=False, tool=getattr(self, "_pro_tool", None),
                        paint_into=lambda frame: write(frame, replace=True))
            if not player.active():
                settle()
        except Exception:   # noqa: BLE001  見せ方の失敗で絵を出さないことはしない（絵はもうレイヤーにある）
            settle_now = locals().get("settle")
            if callable(settle_now):
                settle_now()

    def _put_fix(self, path: str, name: str) -> bool:
        """囲んだ所の直しは、直した所だけのレイヤーにして置く。絵全体の写しを重ねると、
        囲みの外まで同じ絵のレイヤーが積み重なり、邪魔で見分けにくかった"""
        import os
        import tempfile
        from PySide6.QtGui import QImage, QPainter
        if self.settings.get("result_place") == "別ファイル":
            return self.put_result(path, name)
        masks = list(self.canvas.redpen.masks())
        sel = self.canvas.selection_mask()
        if sel is not None:
            masks.append(sel)
        img = QImage(path)
        if not masks or img.isNull():
            return self.put_result(path, name)
        had_alpha = img.hasAlphaChannel()
        img = img.convertToFormat(QImage.Format_ARGB32_Premultiplied if had_alpha else QImage.Format_ARGB32)
        alpha = QImage(img.size(), QImage.Format_Grayscale8)
        alpha.fill(0)
        q = QPainter(alpha)
        q.setCompositionMode(QPainter.CompositionMode_Lighten)
        for m in masks:   # 見えている印ごとの直す所を重ねる（白が直す所。隠した印は空なので出ない）
            q.drawImage(0, 0, m.scaled(img.size()))
        q.end()
        if had_alpha:
            # Studio.fix は直した所だけを不透明にして返すが、継ぎ目をなじませる縁が囲みの外へ数画素はみ出し、
            # 囲みの外が変わった（窓で直して 2,114 画素）。返った透明度を囲みの中だけに絞り、囲みの外は 1 画素も変えない
            cut = QImage(img.size(), QImage.Format_ARGB32)
            cut.fill(0xFFFFFFFF)
            cut.setAlphaChannel(alpha)
            q = QPainter(img)
            q.setCompositionMode(QPainter.CompositionMode_DestinationIn)
            q.drawImage(0, 0, cut)
            q.end()
        else:
            img.setAlphaChannel(alpha)
        fd, tmp = tempfile.mkstemp(suffix=".png")
        os.close(fd)
        try:
            img.save(tmp)
            return self.put_result(tmp, name)
        finally:
            Path(tmp).unlink(missing_ok=True)

    def open_in_new_file(self, path: str) -> bool:
        """絵を新しい作業ファイルとして、別のウィンドウで開く。今の作業ファイルはそのまま残る。
        開けたら True。開けなかったら知らせて False（呼ぶ側が「開きました」と知らせるのは True のときだけ）"""
        from PySide6.QtCore import QProcess
        args = ["--open", str(path)] if getattr(sys, "frozen", False) else [str(Path(__file__).resolve()), "--open", str(path)]
        started = QProcess.startDetached(sys.executable, args)
        # PySide6 の静的な startDetached は (成否, pid) の組を返す（6.12.0 で確かめた）。組のまま真偽を見ると、
        # 開けなかったときの (False, -1) も真になり、開けなかったことを知らせていなかった
        if isinstance(started, tuple):
            started = started[0]
        if not started:
            self.notify("別ファイルで開けませんでした", "error", str(path))
            return False
        return True

    def place(self, path: str, note: str = ""):
        """描けた絵を置く。新しく描いて、まだ何も描いていないキャンバスなら絵を開く。
        キャンバスを元に描いたときと、描いている途中なら、元の絵を残して新しいレイヤーとして重ねる。
        note はレイヤーの名前の後ろに足す言葉（検品を通っていない絵に付ける）"""
        # 筆でなぞって見せるのは Plus の回の結果だけ。Pro の回は工程を道具で描き（_put_pro_final）、道具で描けない結果
        # （工程の絵が 1 枚も届かなかった回など）はそのまま出す（なぞって見せる描き方はしない）
        reveal = self._pro_drawing() and not self._pro_tool_way()
        saved_plus = False
        if reveal:
            from atelier.ai.finishers import embedded
            meta = embedded(path)
            saved_plus = meta.get("drawing_route") == "plus" and meta.get("interim") is False
        # この時点で Plus の塗りの再生は終わっている。保存画像へ揃えるときに再度筆を動かさない。
        reveal = reveal and not saved_plus
        if self.mode.currentIndex() == 0:
            # 新しく描いた絵は、いつも同じ形で置く（キャンバスを置き換え、前の状態は元に戻すで戻せる）。
            # 前は、キャンバスの状態で置き換えたり上に重ねたりが変わり、大きさの違う絵が重なった
            self.work_save()   # 前の絵の作業を残してから置き換える
            epoch = self.canvas.document_epoch
            # 保存先（作業ファイル）も丸ごとの 1 手に積み、元に戻すで戻す。新しく描いた絵は作業ファイルではないので、
            # 置いたあとに保存先を外す（残すと、保存で開いていた作業ファイルを新しい絵で確かめも無く上書きした）
            # Pro モードで描いた回は、工程のレイヤー（紙・ラフ画・アタリ・線画・清書・塗り）を残したまま前の絵を置き換える（_put_pro_final）
            if (self.settings.get("result_place") != "別ファイル" and
                    self._put_pro_final(path, replace=True, reveal=not saved_plus, note=note, exact_color=saved_plus)) \
                    or self.put_result(path, f"AI の絵 {len(self.images)}{note}", replace=True, whole=True, reveal=reveal):
                self.work_opened(path)
                self.project_path = None
                worker = getattr(self, "_worker", None)
                # 置き換えを別の 1 手で積むと作品の番号が進む。描いている回の続き（2 枚目）が、別の作品に替わったとみて止まらないようにする。
                # Plus は渡しておらず、1 枚目の間に利用者がレイヤーを隠すか線を引くだけで、2 枚目が描けなかった（B-710）
                if self.thread is not None and (getattr(worker, "phase_confirm", None) is not None
                                                or getattr(worker, "phase_document_epoch", None) == epoch):
                    worker.phase_document_epoch = self.canvas.document_epoch
            self.origin_prompt = getattr(self, "last_text", "")   # 直しのときに、元の頼みと食い違いを見る
        else:
            if (self.settings.get("result_place") == "別ファイル" or
                    not self._put_pro_final(path, replace=False, reveal=not saved_plus, note=note, exact_color=saved_plus)):
                self.put_result(path, f"AI の絵 {len(self.images)}{note}", reveal=reveal)
            self.canvas.fit()   # 結果は全体表示で見せる
        self._pro_drawn = set()   # 1 枚を描き終えた。次の絵（2 枚描く回の 2 枚目）の工程は、まだ何も描いていない
        self._placed = path
        self._fix_from = path   # 赤ペンで直すときに、この絵を描いたときの言葉を渡す

    def stop(self):
        """緊急停止。押したら必ず止まる。
        1. 止める旗を立てる（工程の区切りで止まる）
        2. 旗を見ない重い工程（模型の読み込み、言葉の模型の答え待ち、検品、仕上げ）の裏の糸へ Stopped を投げ込む
        3. 裏の糸の終わりを待たずに、画面をすぐ待機に戻す。止めた回の答えは捨てる（キャンバスは元のまま）
        4. 裏の糸が終わったら、メモリを返す（_reap）"""
        if getattr(self, "_pro_tool_queue", None) is not None and self._pro_tool_queue.active():
            self._pro_tool_queue.finish()   # 道具を上げ、残りの工程は描かない（描いた所までは残る）
            if self.thread is None:
                self.statusBar().showMessage("道具で描くのを止めました", 4000)
                return
        player = getattr(self, "_phase_player", None)
        if self.thread is None and not getattr(self, "asking", False) and player is not None and player.active():
            player.finish()
            self.statusBar().showMessage("筆の表示を止めました", 4000)
            return
        t0 = time.time()
        if not self._halt("止めました"):
            return
        if getattr(self, "_adopting", None):   # 採用した案を仕上げている途中で止めた。小さい案は履歴に残っている
            self._adopting = None
            self.say("仕上げを止めました。採用した案は履歴にあります（押すとキャンバスに出ます）")
        if hasattr(self, "_pick_settle"):
            self._pick_settle()   # 案を描いている途中で止めたら、描けた案だけを選ぶ窓に残す
        # 目に見える物を何も置かずに止めた回は、描く仕事が作った白紙を前の絵に戻す。Pro モードで工程の絵がまだキャンバスに出ていない回
        # （サムネイル・アタリを描いている間）も同じで、隠したレイヤーは戻した前の絵の上に足す。前は白紙のまま残し、
        # 知らせには「キャンバスは元のままです」と出ていた。工程の絵を置いた回は白紙が変わっているので戻らない（back_from_blank が見分ける）
        self.back_from_blank()
        stopped = self._put_stopped_phases() if hasattr(self, "_put_stopped_phases") else None
        if stopped:   # Pro モードで描いていた回は、止めた所までの絵をレイヤーに置き、残った崩れと何工程目で止めたかを出す
            self.progress_popup.tell(stopped[0], stopped[1])
            self.notify(stopped[0], "info", stopped[1])
        elif hasattr(self, "_pro_live") and self._pro_live():
            # 止める前に描き込んだ工程のレイヤー（ラフ画・アタリなど）はキャンバスに残っている。「元のまま」と言わない
            kinds = "・".join(self._pro_live())
            self.progress_popup.tell("止めました", f"描いた所までのレイヤー（{kinds}）はキャンバスに残しています")
            self.notify("止めました", "info", "")
        else:
            self.progress_popup.tell("止めました", "キャンバスは元のままです")
            self.notify("止めました", "info", "")
        self.hide_progress_if_idle()
        self.last_stop_ui = time.time() - t0
        self.statusBar().showMessage(f"止めました（{self.last_stop_ui:.2f} 秒）", 4000)

    def _halt(self, end: str = "止めました") -> bool:
        """裏で動いている 1 回分を止めて、画面をすぐ待機に戻す（stop の 1〜3）。知らせは呼び手が出す。
        止める物が無ければ False。案を選んだときに残りの案を描くのを止めるのにも使う（end は進みの欄に出す終わりの言葉）"""
        from atelier.ai import engine
        t0 = time.time()
        engine.STOP.set()
        player = getattr(self, "_phase_player", None)
        if player is not None:
            player.finish()   # 見せている筆と、順番を待っている工程の絵も止める（止めたあとに古い工程を見せ続けない）
        for st in (self.studio, getattr(self, "job_studio", None)):
            painter = getattr(st, "painter", None)
            if painter is not None:
                try:
                    painter.stop = True
                except AttributeError:
                    pass
        was_asking = bool(getattr(self, "asking", False))
        if was_asking:   # 言葉の模型に頼みの種類を聞いている途中
            self.asking = False
            self._ask_token = getattr(self, "_ask_token", 0) + 1   # 返ってきた答えは捨てる
            self.button.setEnabled(True)
        worker, obj = self.thread, getattr(self, "_worker", None)
        if worker is None:
            # 聞いている途中に押したときだけ「止めました」。前は一度でも聞いたことがあると（asking が False で残る）、
            # 何も動いていなくても「止めました」と出した
            self.statusBar().showMessage("止めました" if was_asking else "動いている処理はありません", 3000)
            self.activity.idle_check()
            return False
        engine.kill_thread(getattr(obj, "tid", None))
        if obj is not None:
            obj.failed.connect(worker.quit)
            obj.done.connect(worker.quit)
        self._zombies = getattr(self, "_zombies", [])
        self._zombies.append((worker, obj, t0))
        worker.finished.connect(self._reap)
        # 走っていても、いつも quit を呼ぶ。止める前に done / failed が出ていると上の接続には届かず、
        # 画面への知らせも止めた回として捨てられて、事件の輪が終わらずに閉じられなかった（#530）。
        # run は started から同じ糸で直に呼ばれるので、run の途中の quit は run が戻ってから効く（処理を途中で切らない）
        worker.quit()
        self.thread, self._worker = None, None
        if hasattr(self, "_apply_way"):
            self._apply_way()   # 止めた回の糸は受け付けた描き方を持っている（Job.way）。次の依頼は今の設定で描く
        if self.activity.started is not None:
            self.activity.end(end)
        self.stop_button.setEnabled(False)
        self.button.setEnabled(True)
        if hasattr(self, "_offer_after_halt"):
            self._offer_after_halt(obj)
        return True

    def finish_threads_before_close(self, wait_ms: int = 5000) -> bool:
        """描いている途中に閉じたら、止めて裏の糸の終わりを待つ。動いている QThread を消すと、Qt がアプリごと落とす
        （QThread: Destroyed while thread is still running）。待っても終わらなければ窓だけ隠し、終わってから閉じ直す。閉じてよければ True"""
        if self.thread is not None:
            self.stop()
        left = [w for w, _o, _t in getattr(self, "_zombies", []) if w.isRunning()]
        for w in left:
            w.wait(wait_ms)
        left = [w for w in left if w.isRunning()]
        if not left:
            return True
        self.closing_checked = True   # 保存を聞くのは 1 回だけ
        self.hide()
        for w in left:
            w.finished.connect(self.close, Qt.QueuedConnection)
        return False

    def _stale(self) -> bool:
        """止めた回の裏の処理から遅れて届いた知らせか。止めた回の絵はキャンバスに置かない"""
        src = self.sender()
        return src is not None and isinstance(src, (Job, Task)) and src is not getattr(self, "_worker", None)

    def _reap(self):
        """止めた回の裏の糸が終わった。糸を片付け、描きかけの物を捨ててメモリを返す"""
        import gc
        left = []
        for worker, obj, t0 in getattr(self, "_zombies", []):
            if worker.isRunning():
                left.append((worker, obj, t0))
                continue
            self.last_stop_secs = time.time() - t0
            worker.deleteLater()
            if obj is not None:
                obj.deleteLater()
        self._zombies = left
        if self.thread is None and not self.activity.resume_tool.isHidden():
            self.offer_paused(quiet=True, open_panel=False)   # 止めた一括生成などの記録は裏の片付けで消える。消えた記録の「再開」を残さない
        gc.collect()
        torch = sys.modules.get("torch")
        if torch is not None:
            try:
                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
            except Exception:   # noqa: BLE001  返せなくても止めたことは変わらない
                pass
        self.gc_guard()
        # 次の回がもう描いていれば、ここでは降ろさない（描いている最中の模型を降ろしてしまう）。次の回の _end で降ろす
        if getattr(self, "_unload_after", False) and not left and self.thread is None:
            self._unload_after = False
            self.studio.painter.unload()

    def drawing(self) -> bool:
        return self.thread is not None

    def unload_model(self, repo: str | None = None) -> str:
        """読んだ絵の模型をメモリから降ろす。描いている途中なら止めて、終わってから降ろす"""
        painter = self.studio.painter
        if repo is not None and painter.model != repo:
            return "その模型は読んでいません"
        if self.drawing():
            self._unload_after = True
            self.stop()
            return "止めてから、メモリから降ろします"
        painter.unload()
        return "メモリから降ろしました。次に描くときに読み直します"

    def _redpen_changed(self):
        """赤ペンの印が増えた・消えたとき。印が無くなったら「直す」をやめて新しく描くに戻す。
        印が無いのに「直す」のままだと、次の頼みまで直しとして扱われた。
        道具はここでは替えない。印を付けたあと・直したあとに勝手にペンへ戻ると、続けて囲めなかった"""
        if hasattr(self, "layer_panel"):
            self._refresh_layers()
        c = self.canvas
        box = getattr(self, "note_box", None)
        fewer = len(c.redpen.marks) < getattr(self, "_marks_seen", 0)
        self._marks_seen = len(c.redpen.marks)
        if box is not None and box.isVisible() and (fewer or not 1 <= getattr(self, "note_n", 0) <= len(c.redpen.marks)):
            box.hide()   # 消えた印の指示の欄を残さない（印を消した・直し終えた・絵を替えたあとも枠と欄が残っていた）
        if c.redpen.marks or c.selection is not None:
            return
        if self.mode.currentIndex() == 2:
            self.mode.setCurrentIndex(0)

    def _mode_changed(self, i: int):
        # 直すとき（赤ペン）は描くボタンの文字を替え、押せば囲んだ所を直すと分かるようにする
        if hasattr(self, "button"):
            self.button.setText(" 囲んだ所を直す" if i == 2 else " 描く")
            self.button.setToolTip("赤ペンで囲んだ所だけを、書いた指示どおりに直します（Enter）。囲みの外は変えません" if i == 2
                                   else "AI で描く（Enter）")
        if i == 1 and hasattr(self, "layout_store"):
            self.feature_tour("rough")
        if i == 2 and hasattr(self, "layout_store"):
            self.feature_tour("redpen")
        self.size_pick.setEnabled(i == 0)          # 元に描くときはキャンバスの大きさで描く
        self.strength.setEnabled(i in (1, 2))
        self.strength_label.setEnabled(i in (1, 2))
        if i == 2 and self.strength.value() > 60:
            self.strength.setValue(45)   # 直すときは元の絵を土台に少しだけ変える（微調整）。足りなければもう一度直す
        self.strength.setToolTip("直す強さ。小さいほど元の絵のまま少しだけ直す" if i == 2 else
                                 "ラフに沿う強さ。大きいほどラフの線の形どおりに描く")

    def fail(self, why: str):
        if self._stale():
            return
        try:
            self._fail(why)
        except Exception as e:   # noqa: BLE001  片付けの途中で落ちても、窓を「描いている途中」のまま残さない（finish と同じ）
            self._end_after_crash("描けなかったときの片付け", e)

    def _fail(self, why: str):
        if getattr(self, "_fix_hid", None):
            self._end_fix_only()
        self._adopting = None
        if hasattr(self, "_pick_settle"):
            self._pick_settle()   # 案を描いている途中で落ちたら、描けた案だけを選ぶ窓に残す
        self.back_from_blank()   # 絵を置けずに落ちた回は、描く仕事が作った白紙を前の絵に戻す
        why = (why or "うまくいきませんでした").strip().splitlines()[0]   # 何が起きたかを 1 行で出す（「描けませんでした」の決まり文句は出さない）
        if why.startswith(PAUSED_HEAD) or "一時停止" in why:   # 止めて捨てずに残した。進みの欄に「再開」を出す
            self._pro_keep_paused()
            if getattr(getattr(self, "job", None), "resume", False):
                self._offer_after_resume(quiet=False)
            else:
                self.offer_paused()
        elif getattr(getattr(self, "job", None), "resume", False):
            self._offer_after_resume()   # 続きが失敗しても、残っている記録の「再開」を出し直す（始めたときに隠している）
        elif getattr(getattr(self, "job", None), "held", None):
            self.offer_paused(quiet=True)   # あとの枚で落ちても、先に保留になった枚の「再開」を出す
        stop = "止め" in why and "一時停止" not in why
        self.say(why)
        if not stop:
            self._debug_failure("描けませんでした", why, getattr(self.sender(), "trace", "") or getattr(getattr(self, "job", None), "trace", ""))
        if self.activity.started is not None:
            self.activity.end("止めました" if stop else why)
        # 進みの欄の 1 回分の外で落ちたときも、理由を右下に出す（出さないと何も起きなかったように見えた）
        self.progress_popup.tell("止めました" if stop else why, "" if stop else why)
        self.notify("止めました" if stop else why, "info" if stop or "一時停止" in why else "error", "")
        self._end(why)

    def ask_text(self, pos):
        """文字の道具で押した所に置く文字を聞く。空なら何もしない"""
        from PySide6.QtWidgets import QInputDialog
        text, ok = QInputDialog.getText(self, "文字", "置く文字（描く色・太さの 4 倍の大きさで置きます）")
        if ok and text:
            self.canvas.place_text(pos, text)

    def _brush_selected(self, name: str):
        if name not in self.canvas.brushes:
            return
        self.canvas.set_brush(name)
        b = self.canvas.brush
        for w, v in ((self.hardness, b.hardness), (self.flow_s, b.flow), (self.spacing, b.spacing)):
            w.blockSignals(True)
            w.setValue(int(v * 100))
            w.blockSignals(False)
        for w, v in ((self.size_pressure, b.size_pressure), (self.opacity_pressure, b.opacity_pressure)):
            w.blockSignals(True)
            w.setChecked(v)
            w.blockSignals(False)
        key = "eraser" if name == "消しゴム" else "pen"
        if key in getattr(self, "tool_actions", {}):
            self.tool_actions[key].setChecked(True)

    def _tool_changed(self, key: str):
        """上の道具の設定の見出しを、選んだ道具の名前にする"""
        label = next(lb for k, lb, _s in TOOLS if k == key)
        if getattr(self, "_start_tool_done", False):   # 起動の途中で持ち替えた道具は覚えない（前に使った道具を消さない）
            self.layout_store.setValue("last_tool", key)
        self.tool_name.setText(label)
        if hasattr(self, "st_tool"):
            self.st_tool.setText(label)
        if hasattr(self, "fill_shapes_act"):
            self.fill_shapes_act.setVisible(key in ("rect", "ellipse", "polyshape", "regpoly"))
        if hasattr(self, "poly_sides_act"):
            self.poly_sides_act.setVisible(key == "regpoly")
        if hasattr(self, "redpen_shape_bar"):
            self.redpen_shape_bar.setVisible(key == "redpen")
        if hasattr(self, "brush_preview"):
            self.brush_preview.update()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if hasattr(self, "progress_popup"):
            self.progress_popup.place()
        if not getattr(self, "_settle_queued", False):   # 大きさが変わったら、収まらなくなった欄の高さを配り直す
            self._settle_queued = True
            from PySide6.QtCore import QTimer

            def again():
                self._settle_queued = False
                from atelier.ui.layouts import settle
                settle(self)
            QTimer.singleShot(0, again)

    def hide_progress_if_idle(self, ms: int = 4000):
        """進みの欄は自分では隠さない。描き終わると消えて、結果も今の状態も分からなかった。閉じるのは利用者だけ"""

    def watch_fetch(self, fetcher, what: str = "模型"):
        """模型を取る進みを、描く進みと同じ右下のポップアップに出す。模型の管理を閉じたあとも、取り終わるまで進みが見える"""
        # 取り始めは新しい 1 回分。前の 1 回分を × で閉じたままだと、取る進みが一度も出なかった
        self.progress_popup._new_run()
        fetcher.progress.connect(lambda msg, pct: self.progress_popup.tell(f"{what}を取っています", msg, pct), Qt.QueuedConnection)
        fetcher.finished.connect(lambda err: self.progress_popup.tell("取れませんでした" if err else "取りました",
                                                                      err or f"{what}を取り終わりました"), Qt.QueuedConnection)

    def show_progress(self, text: str, pct: int):
        """進みをウィンドウの外にも出す。タイトル（タスクバーに出る）、通知の領域のアイコン、終わったときの知らせ"""
        from atelier.app import updater
        base = updater.app_title()   # 進みを出している間も、今の版が題名で分かるように
        if pct == -2:
            self.setWindowTitle(base)
        else:
            self.setWindowTitle(f"{pct}% {text} - {base}" if pct >= 0 else f"{text} - {base}")
        tray = self._tray()
        if tray is not None:
            tray.setToolTip(text if pct < 0 else f"{text}（{pct}%）")
        if pct == -2:
            self.tell_outside("AtelIer", text)

    def _tray(self):
        from PySide6.QtWidgets import QSystemTrayIcon
        if getattr(self, "tray", None) is None:
            if not QSystemTrayIcon.isSystemTrayAvailable():
                return None
            self.tray = QSystemTrayIcon(self.windowIcon() if not self.windowIcon().isNull() else icon("ai"), self)
            self.tray.activated.connect(lambda *_: (self.showNormal() if self.isMinimized() else None, self.raise_(),
                                                    self.activateWindow()))
            self.tray.show()
        return self.tray

    def tell_outside(self, title: str, text: str):
        """ほかのウィンドウを見ている間に終わったら、デスクトップの通知とタスクバーの点滅で知らせる（設定の「知らせ」）"""
        if self.settings.get("notify") == "画面の中だけ" or (self.isActiveWindow() and not self.isMinimized()):
            return
        QApplication.alert(self, 0)
        tray = self._tray()
        if tray is not None:
            tray.showMessage(title, text, tray.icon(), 8000)

    def _replay_finished(self):
        if self.thread is None and not getattr(self, "asking", False):
            self.stop_button.setEnabled(False)

    def _end(self, msg: str):
        self.statusBar().showMessage(msg, 4000)
        # 加工などで始めた進みの表示も終える。終えないと「確認中」のまま止まって見えた
        act = getattr(self, "activity", None)
        if act is not None and getattr(act, "started", None):
            act.end(msg, None, record=False)
        if self.thread is not None:
            self.thread.quit()
            self.thread.wait()
            self.thread = None
        if hasattr(self, "_apply_way"):
            self._apply_way()   # 描いている間に切り替えた描き方を、ここから効かせる
        player = getattr(self, "_phase_player", None)
        self.stop_button.setEnabled(player is not None and player.active())
        self.button.setEnabled(True)
        self.hide_progress_if_idle()
        if getattr(self, "_unload_after", False):
            self._unload_after = False
            self.studio.painter.unload()
