"""スマホから頼みを受ける小さな HTTP サーバー（同じ Wi-Fi の中だけ）。

Qt に触らない。頼みは on_ask に渡し、進み具合と出来た絵は、画面の糸が put_status で置いた写しだけを返す。
裏の糸から Qt の部品を読むと落ちることがあるので、画面の糸が写しを置き、サーバーの糸は写しを読むだけにしている。
標準ライブラリの http.server を使い、新しい依存を足さない。
"""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs
from urllib.parse import quote
from urllib.parse import urlparse
import hmac
import json
import secrets
import socket
import threading

from atelier.app.phone_page import PAGE

ICON_DIR = Path(__file__).resolve().parents[1] / "assets" / "phone"
ICONS = {"/icon-180.png", "/icon-192.png", "/icon-512.png"}   # ホーム画面のアイコン。合言葉が無くても渡す（iPhone はアイコンを合言葉なしで取りに来る）

DEFAULT_PORT = 8771   # Company は 8765、拡張の窓口は 8766・8768・8770 を使うので、重ならない番号にする
MAX_ASK_BYTES = 4000   # 頼みの言葉は短い。大きな本文で糸を塞がれないように切る
IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}


def manifest(k: str) -> dict:
    return {"name": "AtelIer に頼む", "short_name": "AtelIer", "lang": "ja", "start_url": f"/?k={k}", "scope": "/",
            "display": "standalone", "background_color": "#17181b", "theme_color": "#17181b",
            "icons": [{"src": "/icon-192.png", "sizes": "192x192", "type": "image/png"},
                      {"src": "/icon-512.png", "sizes": "512x512", "type": "image/png"}]}


def new_token() -> str:
    return secrets.token_urlsafe(12)


def lan_address() -> str:
    """同じ Wi-Fi のスマホから届く、この PC の住所。UDP の connect は何も送らず、使う口だけを決める"""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


class PhoneServer:
    """start で裏の糸に立て、stop で止めて糸の終わりを待つ。合言葉の合わない頼みは 403 で断る"""

    def __init__(self, on_ask, token: str, port: int = DEFAULT_PORT, host: str = "0.0.0.0"):
        self.on_ask = on_ask
        self.token = token
        self.port = port
        self.host = host
        self._status: dict = {"title": "", "text": "", "busy": False}
        self._images: list[str] = []
        self._lock = threading.Lock()
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    # ---- 画面の糸から呼ぶ ----
    def put_status(self, title: str, text: str, busy: bool, images: list[str]):
        with self._lock:
            self._status = {"title": title, "text": text, "busy": bool(busy)}
            self._images = [str(p) for p in images]

    def start(self) -> str:
        """立てて、スマホで開く URL を返す。決めた番号の口が埋まっていれば、空いている口を使う"""
        handler = self._handler()
        try:
            self._httpd = ThreadingHTTPServer((self.host, self.port), handler)
        except OSError:
            self._httpd = ThreadingHTTPServer((self.host, 0), handler)
        self._httpd.daemon_threads = True
        self.port = self._httpd.server_address[1]
        self._thread = threading.Thread(target=self._httpd.serve_forever, name="phone-server", daemon=True)
        self._thread.start()
        return self.url()

    def stop(self):
        """止めて、糸が終わるのを待つ。待たずに戻ると、閉じる途中で糸が画面の糸に知らせかけて落ちた（模型を取る見張りの糸で起きた）"""
        httpd, thread = self._httpd, self._thread
        self._httpd = self._thread = None
        if httpd is not None:
            httpd.shutdown()
            httpd.server_close()
        if thread is not None:
            thread.join(5)

    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def url(self, address: str | None = None) -> str:
        return f"http://{address or lan_address()}:{self.port}/?k={self.token}"

    # ---- サーバーの糸 ----
    def _snapshot(self) -> dict:
        with self._lock:
            names = [Path(p).name for p in self._images]
            return dict(self._status, images=list(range(len(names))), names=names)

    def _image_path(self, n: int) -> Path | None:
        with self._lock:
            if 0 <= n < len(self._images):
                p = Path(self._images[n])
                return p if p.suffix.lower() in IMAGE_TYPES and p.is_file() else None
        return None

    def _handler(self):
        server = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_a):   # 標準の出力に 1 行ずつ書かない
                pass

            def _allowed(self) -> bool:
                k = parse_qs(urlparse(self.path).query).get("k", [""])[0]
                if hmac.compare_digest(k.encode(), server.token.encode()):
                    return True
                self._send(403, "text/plain; charset=utf-8", "合言葉が違います。PC の AtelIer に出ている URL を開いてください".encode())
                return False

            def _send(self, code: int, ctype: str, body: bytes):
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                path = urlparse(self.path).path
                if path in ICONS:
                    self._send(200, "image/png", (ICON_DIR / path[1:]).read_bytes())
                    return
                if not self._allowed():
                    return
                k = quote(server.token)
                if path == "/":
                    self._send(200, "text/html; charset=utf-8", PAGE.replace("{{K}}", k).encode())
                elif path == "/manifest.webmanifest":
                    # 始めの URL に合言葉を入れ、ホーム画面から開いたときも合言葉付きで開く
                    self._send(200, "application/manifest+json; charset=utf-8", json.dumps(manifest(k), ensure_ascii=False).encode())
                elif path == "/status":
                    self._send(200, "application/json; charset=utf-8", json.dumps(server._snapshot(), ensure_ascii=False).encode())
                elif path.startswith("/image/") and path[7:].isdigit():
                    p = server._image_path(int(path[7:]))
                    if p is None:
                        self._send(404, "text/plain; charset=utf-8", "その絵はありません".encode())
                    else:
                        self._send(200, IMAGE_TYPES[p.suffix.lower()], p.read_bytes())
                else:
                    self._send(404, "text/plain; charset=utf-8", b"not found")

            def do_POST(self):
                if not self._allowed():
                    return
                if urlparse(self.path).path != "/ask":
                    self._send(404, "text/plain; charset=utf-8", b"not found")
                    return
                size = int(self.headers.get("Content-Length") or 0)
                if size <= 0 or size > MAX_ASK_BYTES:
                    self._send(400, "text/plain; charset=utf-8", "頼みの言葉が空か、長すぎます".encode())
                    return
                text = self.rfile.read(size).decode("utf-8", "replace").strip()
                if not text:
                    self._send(400, "text/plain; charset=utf-8", "頼みの言葉が空です".encode())
                    return
                if server._snapshot()["busy"]:
                    self._send(409, "text/plain; charset=utf-8", "描いている途中です。終わってから頼んでください".encode())
                    return
                server.on_ask(text)
                self._send(202, "text/plain; charset=utf-8", "受けました。PC の AtelIer が描きます".encode())

        return Handler
