"""時間の上限のあるジョブで Pro を最後まで描くために、上限の前で途中を残して止め、次のジョブが続きから描く（hires_bench と phase_bench が使う）。

本物の模型を CPU で描くと、手の描き直し 1 回が 41〜56 分掛かり、1 枚が 1 ジョブ（360 分）に収まらない。描く中身・検品・回数・大きさを
減らさずに終わらせるため、アプリの一時停止と再開（atelier/files/pause_keep.py）をそのまま使う。

  環境変数: BENCH_PAUSE_MINUTES（この分を過ぎたら、次に模型で描く前・次の工程の前で止める。空なら止めない）、
            BENCH_CUT_MINUTES（この分を過ぎたら、描いている途中でも止める。その 1 回だけは続きで描き直す）
出力の置き場に残す物:
- paused/ : 一時停止の件（工程の絵と直しの数え）
- state.json : {"state": "paused" か "done", "seconds": ここまでの秒の合計, "said": 知らせ, "parts": 描いた処理の数}

  python -m atelier.bench.continued run 台の名前 出力の置き場   （台を動かし、記録を run.log、終了コードを exit に残す。環境変数 BENCH_ENV の JSON を台に渡す）
  python -m atelier.bench.continued state 出力の置き場   （続きが要るか。GITHUB_OUTPUT に state=paused / done / failed を書く。failed は落とす）
  python -m atelier.bench.continued judge 出力の置き場   （描き終わって検品を通ったか。通っていなければ落とす）
"""
from __future__ import annotations

import functools
import json
import os
import subprocess
import sys
import time
from pathlib import Path


class Timed:
    """描き手を包み、時間の上限を見張る。stop_and_keep が True になると、phases.draw が途中を残して止める"""

    def __init__(self, painter, tries: Path | None = None):
        """tries を渡すと、囲みの描き直しで模型が返した絵を、採られなかった物も含めてその置き場に残す。検品が捨てた絵が残らないと、
        絵が悪かったのか、検品が良い絵を捨てたのかを見分けられない"""
        now = time.time()
        soft, hard = (float(os.environ.get(k) or 0) for k in ("BENCH_PAUSE_MINUTES", "BENCH_CUT_MINUTES"))
        self.__dict__.update(_p=painter, _tries=tries, _soft=now + soft * 60 if soft else None, _hard=now + hard * 60 if hard else None)

    @property
    def stop_and_keep(self) -> bool:
        return self._soft is not None and time.time() > self._soft

    def __getattr__(self, name):
        got = getattr(self._p, name)
        return self._cut(got) if name in ("paint", "refine", "redraw") else got

    def __setattr__(self, name, value):
        setattr(self._p, name, value)

    def _cut(self, call):
        # 引数の一覧も元のまま見せる。隠すと、工程の流れが「広げる倍率を持たない描き手」とみて標準の画質の指定を渡さず、
        # 本物の模型の台だけが広げて描いて、アプリより遅い時間を測った
        @functools.wraps(call)
        def run(*args, on_step=None, **kw):
            def step(i, n):
                if self._hard is not None and time.time() > self._hard:
                    from atelier.ai.engine import StopAndKeep
                    raise StopAndKeep("時間の上限の前で、描いている途中で止めました")
                if on_step:
                    on_step(i, n)
            got = call(*args, on_step=step, **kw)
            if self._tries is not None and call.__name__ == "redraw" and hasattr(got, "save"):
                self._tries.mkdir(parents=True, exist_ok=True)
                n = len(list(self._tries.glob("*.jpg"))) + 1
                got.convert("RGB").save(self._tries / f"{n:02d}-{kw.get('strength') or 0}.jpg", quality=92)
            return got
        return run


def before(out: Path) -> dict:
    """前の処理が残した記録。無ければ、初めから描く回の空の記録"""
    f = out / "state.json"
    got = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    return {"state": None, "seconds": 0.0, "said": [], "parts": 0, **got}


def keep_here(out: Path) -> None:
    """一時停止の件を出力の置き場に残す（artifact で次のジョブへ渡す）"""
    from atelier.files import pause_keep
    pause_keep.ROOT = out / "paused"


def key(was: dict) -> str | None:
    """続きから描く件。前の処理が途中で止めたと書いたときだけ。件が読めなければ落とす（初めから描き直した絵を続きに見せない）"""
    if was["state"] != "paused":
        return None
    from atelier.files import pause_keep
    if not isinstance(pause_keep.state(was["key"]), dict):
        raise RuntimeError("前の処理が残した途中を読めない")
    return was["key"]


def note(out: Path, was: dict, state: str, seconds: float, said: list, paused: str | None = None) -> None:
    (out / "state.json").write_text(json.dumps(
        {"state": state, "key": paused, "seconds": round(was["seconds"] + seconds, 1), "said": was["said"] + [str(m) for m in said],
         "parts": was["parts"] + 1}, ensure_ascii=False), encoding="utf-8")


def outcome(out: Path) -> str:
    """この処理の終わり方。台が落ちた・終わらなかったときは failed（途中で止めたことと混ぜない）"""
    code = out / "exit"
    if not code.exists() or code.read_text().strip() != "0":
        return "failed"
    return before(out)["state"] or "done"   # state.json を書かない台（face_bench）は、終了コードだけで見る


def why_failed(out: Path) -> str:
    """failed の訳。落ちた台は終了コードと記録の最後の行、終わりの記録が無い回は、分かっている所まで（混ぜて言うと、長い記録を開くまで分からない）"""
    log = out / "run.log"
    if not log.exists():
        return "台は始まっていません（この前の段で落ちたか、起動できませんでした）"
    lines = [x for x in log.read_text(encoding="utf-8", errors="replace").splitlines() if x.strip()]
    last = lines[-1] if lines else "何も書いていません"
    if not (out / "exit").exists():   # 時間切れと、起動役ごとの強制終了は、残った物からは見分けられない
        return f"台の終わりの記録がありません（時間切れか、起動役ごと強制終了されました）。記録の最後の行: {last}"
    return f"台が終了コード {(out / 'exit').read_text().strip()} で落ちました: {last}"


def passed(out: Path) -> bool:
    """bench.json の検品の結果。hires_bench は passed_all_checks、phase_bench は工程の回の summary"""
    got = json.loads((out / "bench.json").read_text(encoding="utf-8"))
    if "passed_all_checks" in got:
        return bool(got["passed_all_checks"])
    rows = [r for r in got.get("runs", []) if r.get("way") == "phases"]
    return bool(rows) and all((r.get("summary") or {}).get("passed") for r in rows)


def launch(script: str, out: Path) -> int:
    out.mkdir(parents=True, exist_ok=True)
    for name in ("exit", ".log_offset"):   # 前のジョブの終わり方を、この処理の物と読み違えない
        (out / name).unlink(missing_ok=True)
    # 入力を付けずに動かした回は、空の欄が null で届く。文字の「None」にすると、その名前の模型を取りに行って落ちる
    env = {**os.environ, **{k: "" if v is None else str(v) for k, v in json.loads(os.environ.get("BENCH_ENV") or "{}").items()}}
    with (out / "run.log").open("wb") as log:
        code = subprocess.run([sys.executable, "-u", "-m", f"atelier.bench.{script}", str(out)], env=env, stdout=log, stderr=subprocess.STDOUT).returncode
    (out / "exit").write_text(str(code))
    return code


def main(what: str, out: Path) -> int:
    was, end = before(out), outcome(out)
    if what == "state":
        if os.environ.get("GITHUB_OUTPUT"):
            with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
                f.write(f"state={end}\n")
        print({"paused": "時間の上限の前で止めました。絵はまだ描き終わっていません。次のジョブが続きから描きます",
               "done": "台は最後まで動きました"}.get(end) or why_failed(out))
        return int(end == "failed")
    if end != "done":
        print(f"絵は描き終わっていません（{end}、{was['parts']} 回に分けて {was['seconds'] / 60:.0f} 分）")
        return 1
    if not (out / "state.json").exists():
        return 0
    ok = passed(out)
    print(f"{was['parts']} 回に分けて {was['seconds'] / 60:.0f} 分で描き終わりました。検品は{'通りました' if ok else '通りませんでした'}")
    return int(not ok)


if __name__ == "__main__":
    if sys.argv[1] == "run":
        sys.exit(launch(sys.argv[2], Path(sys.argv[3])))
    sys.exit(main(sys.argv[1], Path(sys.argv[2])))
