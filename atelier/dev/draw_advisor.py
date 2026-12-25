"""次の一筆を問い合わせる相手を選び、問い合わせる。

順は docs/knowledge/model-roles.md の「デバッグ時の検出」の表のとおり:
描画モデルがあれば描画モデル、無くて言語モデルがあれば言語モデルによる補助、どちらも無ければ原因を出して問い合わせない。
どちらを使ったかは必ず表示に出し、途中で失敗しても黙ってもう一方へ切り替えない（どの判断で描いたかが分からなくなるため）。

描画モデルへの頼み（標準入力の JSON）:
    {"protocol": 1, "state_id": 状態の識別子, "part": 部位名, "layer": {"index", "name"},
     "region": [x, y, w, h], "canvas_size": [w, h], "tools": [道具の名前],
     "canvas": 今の絵（PNG のパス）, "layer_image": 対象のレイヤー（PNG のパス）, "reference": 参照の絵のパスか null}
答え（標準出力の JSON）:
    {"state_id": 同じ識別子, "kind": "stroke", "stroke": {"points": [[x, y], ...], "pressures": [...] か null,
     "size": 太さ, "color": "#rrggbb", "brush": 道具の名前}}
    または {"state_id": 同じ識別子, "kind": "hold", "reason": 保留の理由}
長く考える描画モデルは、進むたびに標準エラーへ 1 行書く。何も書かない間が STALL_SECONDS 続くと、固まったとみて止める。
"""
from __future__ import annotations

import json
import os
import signal
import subprocess  # nosec B404  利用者が置いた描画モデルを、決めた命令の並びで動かす（シェルは通さない）
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from atelier.dev import draw_model_find, draw_proposal
from atelier.dev.draw_proposal import BadReply, Proposal
from atelier.dev.draw_state import Target


# 描画モデルが何も書かず、AtelIer のほかの描く作業も進まない間が、この秒だけ続いたら止める。考えた長さの全体では切らない。
# 本体の言葉の模型の見張り（180 秒）は模型の中の進みを見るが、外の処理は中が見えないので、黙って考える物を切らないよう長くする（私の推測の値）
STALL_SECONDS = 600.0


def end_all(proc) -> None:
    """描画モデルの処理を、その中で始まった処理ごと止める。command が sh や bat の包みだと、直接の子だけ止めても本物のモデルが動き続ける"""
    try:
        if os.name == "nt":
            taskkill = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "taskkill.exe"
            subprocess.run([str(taskkill), "/PID", str(proc.pid), "/T", "/F"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,  # nosec B603
                           stderr=subprocess.DEVNULL, timeout=10, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        else:
            os.killpg(proc.pid, signal.SIGKILL)   # start_new_session で始めたので、組の番号は処理の番号と同じ
    except (OSError, subprocess.TimeoutExpired):   # もう 1 つも残っていないか、まとめて止められない。下で直接の子だけは必ず止める
        pass
    proc.kill()   # 終わった処理には何もしない


@dataclass
class Request:
    target: Target
    part: str
    tools: list[str]
    canvas_size: tuple[int, int]
    canvas_image: object          # QImage（今の絵を重ねた物）
    layer_image: object           # QImage（対象のレイヤー）
    reference: str = ""           # 参照の絵のパス（無ければ空）


class DrawModelAdvisor:
    label = draw_proposal.DRAW_MODEL

    def __init__(self, model: draw_model_find.DrawModel):
        self.model = model
        self._proc = None
        self._stopped = False

    def tools(self, available: list[str]) -> list[str]:
        return [t for t in available if t in self.model.tools]

    def stop(self):
        self._stopped = True
        proc = self._proc
        if proc is not None:
            end_all(proc)

    def propose(self, req: Request) -> Proposal:
        with tempfile.TemporaryDirectory(prefix="atelier-dev-") as tmp:
            canvas_png, layer_png = Path(tmp) / "canvas.png", Path(tmp) / "layer.png"
            if not req.canvas_image.save(str(canvas_png)) or not req.layer_image.save(str(layer_png)):
                raise RuntimeError("描画モデルに渡す絵を書き出せませんでした")
            t = req.target
            payload = {"protocol": draw_model_find.PROTOCOL, "state_id": t.state_id, "part": req.part,
                       "layer": {"index": t.layer, "name": t.layer_name}, "region": list(t.region),
                       "canvas_size": list(req.canvas_size), "tools": req.tools, "canvas": str(canvas_png),
                       "layer_image": str(layer_png), "reference": req.reference or None}
            self._proc = subprocess.Popen(list(self.model.command), cwd=str(self.model.folder), stdin=subprocess.PIPE,  # nosec B603
                                          stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                          start_new_session=os.name != "nt")   # end_all が、中で始まった処理まで届くように
            finished = False
            try:
                out, err = self._talk(self._proc, json.dumps(payload, ensure_ascii=False).encode("utf-8"))
                finished = not self._stopped
            finally:
                if not finished:
                    end_all(self._proc)   # 固まった・止めた処理を残さない
                self._proc.wait()   # 渡した絵を消す前に、読んでいる処理が終わるのを待つ
                code, self._proc = self._proc.returncode, None
        if self._stopped:
            raise RuntimeError("止めました")
        if code != 0:
            tail = err.decode("utf-8", "replace").strip().splitlines()[-3:]
            raise RuntimeError(f"描画モデルが終了コード {code} で止まりました: " + " / ".join(tail))
        try:
            reply = json.loads(out.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as e:
            raise BadReply(f"描画モデルの答えが JSON ではありません: {e}") from e
        return draw_proposal.from_draw_model(reply, t.state_id, req.tools)

    def _talk(self, proc, asked: bytes) -> tuple[bytes, bytes]:
        """頼みを渡し、終わるまでに書いた (標準出力, 標準エラー) を返す。進みが止まったら TimeoutError。止められたら途中で返る"""
        from atelier.ai import progress_watch
        got = {proc.stdout: [], proc.stderr: []}

        def give():
            try:
                with proc.stdin:
                    proc.stdin.write(asked)
            except OSError:   # 頼みを読まずに終わった。訳は終了コードと標準エラーで出す
                pass

        def read(pipe):
            with pipe:
                while piece := pipe.read1(65536):
                    got[pipe].append(piece)

        readers = [threading.Thread(target=read, args=(pipe,), daemon=True) for pipe in got]
        watch = progress_watch.StallClock(STALL_SECONDS, lambda: sum(map(len, got.values())))
        for t in (threading.Thread(target=give, daemon=True), *readers):
            t.start()
        while not self._stopped and (proc.poll() is None or any(t.is_alive() for t in readers)):
            if watch.stalled():
                raise TimeoutError(f"描画モデルが {STALL_SECONDS:g} 秒の間進みませんでした。処理を止めました")
            time.sleep(0.05)
        return b"".join(got[proc.stdout]), b"".join(got[proc.stderr])


_SYSTEM = ("あなたはペイントソフトの描画の補助です。あなたは絵を見ていません。渡された部位名・範囲・状態・選べる道具だけから、"
           "次の一筆に使う道具・太さ・色と、何をどう描くかの短い説明を考えます。座標は決めません。"
           "答えは 1 行の JSON だけにします: {\"brush\": 道具の名前, \"size\": 太さの整数, \"color\": \"#rrggbb\", "
           "\"note\": 説明}。決められないときは {\"hold\": 理由} だけを返します。")


class WordsAdvisor:
    """言語モデルによる補助。絵は渡さず、文と構造だけを渡して、提案（助言）だけを受ける"""
    label = draw_proposal.WORDS_MODEL

    def __init__(self, words):
        self.words = words

    def tools(self, available: list[str]) -> list[str]:
        return list(available)

    def stop(self):
        """言語モデルの生成は途中で切れないので、窓の側で答えを捨てる"""

    def propose(self, req: Request) -> Proposal:
        from atelier.ai import engine
        t = req.target
        x, y, w, h = t.region
        text = (f"部位: {req.part or '（指定なし）'}\n対象のレイヤー: {t.layer_name}\n"
                f"利用者が示した範囲: 左上 ({x}, {y})、幅 {w}、高さ {h}（キャンバスは {req.canvas_size[0]}×{req.canvas_size[1]}）\n"
                f"AtelIer が確かめた状態: 識別子 {t.state_id}、レイヤーはロックされておらず表示中\n"
                f"選べる道具: {'、'.join(req.tools)}")
        # 描く仕組みが言語モデルを使っている間は割り込まない（同じ模型を 2 つの糸で動かさない）
        if not engine.WORK.acquire(blocking=False):
            raise RuntimeError("ほかの AI の作業が言語モデルを使っています。終わってから、もう一度押してください")
        try:
            answer = self.words.ask(_SYSTEM, text, max_tokens=160, one_line=False)
        finally:
            engine.WORK.release()
        return draw_proposal.from_words(answer, t.state_id, req.tools)


def detect(words, where: Path | None = None):
    """(相手, 表示, 理由) を返す。相手が無いときは (None, "使えません", 原因)"""
    model, why = draw_model_find.find(where)
    if model is not None:
        return DrawModelAdvisor(model), draw_proposal.DRAW_MODEL, f"描画モデル「{model.name}」" + (f"。ほかの{why}" if why else "")
    ready = False
    try:
        ready = words is not None and callable(getattr(words, "ask", None)) and bool(words.ready())
    except OSError:
        ready = False
    if ready:
        return WordsAdvisor(words), draw_proposal.WORDS_MODEL, f"{why}。言語モデルで次の操作の提案だけを受けます"
    return None, "使えません", f"{why}。言語モデルも入っていません"


class Worker(threading.Thread):
    """問い合わせを裏で動かし、終わったら done(提案か None, 原因) を呼ぶ（窓は止めない）"""

    def __init__(self, advisor, request: Request, done):
        super().__init__(daemon=True)
        self.advisor, self.request, self.done = advisor, request, done

    def run(self):
        try:
            self.done(self.advisor.propose(self.request), "")
        except BadReply as e:
            self.done(None, f"回答が不正です: {e}")
        except Exception as e:   # noqa: BLE001  相手の失敗は原因を出して適用しない
            self.done(None, f"{type(e).__name__}: {e}")
