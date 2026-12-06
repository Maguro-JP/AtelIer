"""Company から AtelIer に頼む口（この PC の中だけ）。

Company は共有の登録簿（services.json）に書かれた口を読み、MCP の道具を `atelier__draw` のように役職の AI へ渡す。
AtelIer は起動のたびに自分の口を登録簿に書き、127.0.0.1 だけで MCP（JSON-RPC を POST で受ける）と /api/state を開く。
Qt に触らない。頼みは on_ask に渡し、進み具合と出来た絵は、画面の糸が put_status で置いた写しだけを返す。
"""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler
from http.server import ThreadingHTTPServer
from pathlib import Path
import json
import os
import threading
import time

from atelier.app.window.process_check import pid_alive   # Qt に触らない（処理の番号だけを見る）

DEFAULT_PORT = 8772   # Company は 8765、拡張の窓口は 8766・8768・8770、スマホの受け口は 8771
SERVICE_ID = "atelier"
MCP_PROTOCOL = "2024-11-05"
MAX_BODY = 64_000

TOOLS = [
    {"name": "draw",
     "description": "AtelIer に絵を描いてもらう。頼みの言葉はそのまま描く模型への頼みになる（アプリで頼んだときと同じ経路）。"
                    "描き終わりは status で見る",
     "inputSchema": {"type": "object", "properties": {"request": {"type": "string", "description": "描いてほしい絵（日本語でよい）"}},
                     "required": ["request"]}},
    {"name": "status",
     "description": "今の進み具合（工程 i/N と名前）、描いている途中か、出来た絵のファイルの一覧（新しい順）を返す",
     "inputSchema": {"type": "object", "properties": {}}},
]


def registry_path(env: dict | None = None) -> Path:
    """Company と同じ置き場の決まり（Company の partners.registry_path と合わせる）"""
    env = os.environ if env is None else env
    if env.get("MAGURO_SERVICES"):
        return Path(env["MAGURO_SERVICES"])
    if os.name == "nt":
        return Path(env.get("ProgramData") or "C:\\ProgramData") / "Maguro" / "services.json"
    return Path(env.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "maguro" / "services.json"


def _read(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8") or "{}")
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def _entry(base_url: str, pid: int) -> dict:
    return {"name": "AtelIer", "dept": "アトリエ",
            "about": "人が使う、AI が使う、AI を使うペイントソフト。言葉で頼んで絵を描く",
            "http": {"base_url": base_url, "probe": "/api/state"}, "mcp": {"url": f"{base_url}/mcp"},
            "pid": pid, "updated_at": int(time.time())}


def _others(entry: dict, me: int) -> list[dict]:
    """項目に控えた、ほかに動いている AtelIer の口（古い順）。自分と、もう動いていない物は外す"""
    out = []
    for o in entry.get("others") or []:
        if isinstance(o, dict) and isinstance(o.get("pid"), int) and o.get("base_url") and o["pid"] != me and pid_alive(o["pid"]):
            out.append({"pid": o["pid"], "base_url": str(o["base_url"])})
    return out


def _put(data: dict, entry: dict, others: list[dict]) -> None:
    entry.pop("others", None)
    if others:
        entry["others"] = others
    data[SERVICE_ID] = entry


def register(base_url: str, path: Path | None = None) -> str:
    """自分の口だけを書く（他のツールの項目には触らない）。書けなければ理由を返す。

    「別ファイルで開く」で AtelIer が 2 つ動くと、後から起動した方が "atelier" を書き直す。書き直される側の口は
    others に控えておき、後の方が閉じたときに戻す（控えずに消すと、動いている方に Company から頼めなくなった）"""
    path = path or registry_path()
    data = _read(path)
    me = os.getpid()
    prev = data.get(SERVICE_ID)
    prev = prev if isinstance(prev, dict) else {}
    others = _others(prev, me)
    prev_pid, prev_url = prev.get("pid"), (prev.get("http") or {}).get("base_url")
    if isinstance(prev_pid, int) and prev_pid != me and prev_url and pid_alive(prev_pid) \
            and all(o["pid"] != prev_pid for o in others):
        others.append({"pid": prev_pid, "base_url": str(prev_url)})
    _put(data, {**prev, **_entry(base_url, me)}, others)
    try:
        _write(path, data)
    except OSError as e:
        return f"登録簿に書けません（{path}）: {e}"
    return ""


def unregister(path: Path | None = None) -> None:
    """閉じるときに自分の口を消す。別の AtelIer が書き直した項目（pid が違う）は残し、控えから自分だけを外す。
    自分が書いた項目なら、控えのうち一番新しい、まだ動いている AtelIer の口に戻す"""
    path = path or registry_path()
    data = _read(path)
    me = os.getpid()
    cur = data.get(SERVICE_ID)
    if not isinstance(cur, dict):
        return
    others = _others(cur, me)
    if cur.get("pid") == me:
        if others:
            back = others.pop()
            _put(data, {**cur, **_entry(back["base_url"], back["pid"])}, others)
        else:
            data.pop(SERVICE_ID)
    elif others != (cur.get("others") or []):
        _put(data, cur, others)
    else:
        return
    try:
        _write(path, data)
    except OSError:
        pass


class CompanyLink:
    """start で 127.0.0.1 に立て、stop で止めて糸の終わりを待つ"""

    def __init__(self, on_ask, port: int = DEFAULT_PORT):
        self.on_ask = on_ask
        self.port = port
        self._status: dict = {"title": "", "text": "", "busy": False, "images": []}
        self._lock = threading.Lock()
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    def put_status(self, title: str, text: str, busy: bool, images: list[str]):
        with self._lock:
            self._status = {"title": title, "text": text, "busy": bool(busy), "images": [str(p) for p in images]}

    def status(self) -> dict:
        with self._lock:
            return dict(self._status, images=list(self._status["images"]))

    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def start(self) -> str:
        handler = self._handler()
        try:
            self._httpd = ThreadingHTTPServer(("127.0.0.1", self.port), handler)
        except OSError:
            self._httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self._httpd.daemon_threads = True
        self.port = self._httpd.server_address[1]
        self._thread = threading.Thread(target=self._httpd.serve_forever, name="company-link", daemon=True)
        self._thread.start()
        return self.base_url()

    def stop(self):
        httpd, thread = self._httpd, self._thread
        self._httpd = self._thread = None
        if httpd is not None:
            httpd.shutdown()
            httpd.server_close()
        if thread is not None:
            thread.join(5)

    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    # ---- MCP ----
    def call(self, name: str, args: dict) -> tuple[str, bool]:
        """道具を呼ぶ。返すのは (答えの文, 誤りか)"""
        if name == "status":
            return json.dumps(self.status(), ensure_ascii=False), False
        if name == "draw":
            text = str(args.get("request") or "").strip()
            if not text:
                return "頼みの言葉が空です", True
            if self.status()["busy"]:
                return "描いている途中です。status で終わりを確かめてから頼んでください", True
            self.on_ask(text)
            return "受けました。AtelIer が描きます。出来たかは status で見てください", False
        return f"知らない道具です: {name}", True

    def rpc(self, msg: dict) -> dict | None:
        mid, method = msg.get("id"), msg.get("method")
        if mid is None:
            return None   # 知らせ（notifications/initialized など）には返事をしない
        if method == "initialize":
            result = {"protocolVersion": MCP_PROTOCOL, "capabilities": {"tools": {}},
                      "serverInfo": {"name": "atelier", "version": _version()}}
        elif method == "tools/list":
            result = {"tools": TOOLS}
        elif method == "tools/call":
            p = msg.get("params") or {}
            text, err = self.call(str(p.get("name")), p.get("arguments") or {})
            result = {"content": [{"type": "text", "text": text}], "isError": err}
        elif method == "ping":
            result = {}
        else:
            return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"知らない呼び出しです: {method}"}}
        return {"jsonrpc": "2.0", "id": mid, "result": result}

    def _handler(self):
        link = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_a):
                pass

            def _local_host(self) -> bool:
                """Host が 127.0.0.1 か localhost のときだけ受ける。外のページが DNS の付け替えでこの口に届くのを防ぐ"""
                host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
                if host in ("127.0.0.1", "localhost"):
                    return True
                self._send(403, {"error": "この PC の中からだけ受けます"})
                return False

            def _send(self, code: int, body: dict | None):
                raw = b"" if body is None else json.dumps(body, ensure_ascii=False).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self):
                if not self._local_host():
                    return
                if self.path in ("/", "/api/state"):
                    self._send(200, dict(link.status(), app="AtelIer", version=_version()))
                else:
                    self._send(404, {"error": "not found"})

            def do_POST(self):
                if not self._local_host():
                    return
                if self.path != "/mcp":
                    self._send(404, {"error": "not found"})
                    return
                if self.headers.get("Origin") is not None:
                    # ブラウザは POST に必ず Origin を付け、Company の McpClient（urllib）は付けない。
                    # 外のページから送られた頼みを、本文の型の確かめだけに頼らずに断る
                    self._send(403, {"error": "ブラウザからの頼みは受けません"})
                    return
                media = (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
                if media != "application/json":
                    # 部分一致では、ブラウザが事前確認なしで送れる型まで通ってしまう。
                    # 媒体の型そのもの（; より前、大文字と小文字は区別しない）を比べ、フォームや text/plain の送信で届かないようにする
                    self._send(415, {"error": "Content-Type は application/json にしてください"})
                    return
                size = int(self.headers.get("Content-Length") or 0)
                if size <= 0 or size > MAX_BODY:
                    self._send(400, {"error": "本文が空か、大きすぎます"})
                    return
                try:
                    msg = json.loads(self.rfile.read(size))
                except json.JSONDecodeError:
                    self._send(400, {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "JSON ではありません"}})
                    return
                reply = link.rpc(msg) if isinstance(msg, dict) else None
                if reply is None:
                    self._send(202, None)
                else:
                    self._send(200, reply)

        return Handler


def _version() -> str:
    from atelier.app.updater import current   # 版は根の VERSION の 1 か所から読む（配った物でも同じ置き場）
    return current()
