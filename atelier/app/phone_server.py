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
import hashlib
import hmac
import json
import secrets
import socket
import threading
import time

from atelier.app.phone_link import phone_label as phone_label_of
from atelier.app.phone_link import private_client
from atelier.app import phone_words
from atelier.app.phone_page import PAGE
from atelier.ui import i18n

ICON_DIR = Path(__file__).resolve().parents[1] / "assets" / "phone"
ICONS = {"/icon-180.png", "/icon-192.png", "/icon-512.png"}   # ホーム画面のアイコン。合言葉が無くても渡す（iPhone はアイコンを合言葉なしで取りに来る）

DEFAULT_PORT = 8771   # Company は 8765、拡張の窓口は 8766・8768・8770 を使うので、重ならない番号にする
MAX_ASK_BYTES = 4000   # 頼みの言葉は短い。大きな本文で糸を塞がれないように切る
MAX_QUEUE = 5   # 描いている間に並べておける頼みの数。際限なく溜めない
MAX_DO_BYTES = 2000   # 操作の口（/do）の本文。操作の名前と短い値だけなので小さく切る
DO_OPS = frozenset({"way", "undo", "redo", "save"})   # スマホから PC の窓に頼める操作。ここに無い名前は 404 で断る
DO_WAIT_S = 30   # 窓の操作が返るまで待つ秒。保存は裏の糸で PNG に書くので少しかかる（私の推測の上限）
PAIR_WAIT_S = 120   # スマホの「つなぐ」を PC で受けるまで待つ秒。過ぎた頼みは捨てる（溜めない）
MAX_PAIRS = 3   # 同時に待たせておける「つなぐ」の数。同じ Wi-Fi のだれかに PC の窓を出し続けさせない
IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}

# 合言葉なし・合言葉違いでページを開いたときに出す説明。なぜ使えないかと、どうすればよいかを出す
# （前は「合言葉が違います」の 1 行だけで、URL の打ち直し方が分からなかった）
NO_TOKEN_PAGE = """<!doctype html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>AtelIer-Remote</title>
<style>
body { margin:0; padding:24px 16px; font-family: system-ui, -apple-system, "Hiragino Sans", "Noto Sans JP", sans-serif;
       background:#fafafa; color:#111; }
@media (prefers-color-scheme: dark) { body { background:#111; color:#eee; } }
h1 { font-size:20px; margin:0 0 12px; } h1 b { color:#d9381e; }
p, li { font-size:15px; line-height:1.7; }
</style>
</head>
<body>
<h1><b>A</b>tel<b>I</b>er-Remote</h1>
<p>このページは、そのままでは使えません。PC の AtelIer とつなぐための<b>合言葉</b>が、開いた URL に入っていない（か、合っていません）。</p>
<p>使うには:</p>
<ol>
<li>PC の AtelIer で「ファイル」→「スマホから頼む」を入れます</li>
<li>出た QR コードを、スマホのカメラで読みます（開いた画面が、そのまま AtelIer-Remote です）</li>
<li>スマホと PC が同じ Wi-Fi につながっていることも確かめてください</li>
</ol>
<p>ホーム画面のアイコンから開いてこの画面が出たときは、PC で合言葉が取り消されています。新しい QR コードを読み直してください。</p>
<script>
// 前につないだときに覚えた合言葉があれば、それで開き直す（URL に合言葉が無いときだけ。違う合言葉で回り続けないように）
try {
  const p = new URLSearchParams(location.search), saved = localStorage.getItem("atelier-remote-k");
  if (!p.get("k") && saved) location.replace("/?k=" + encodeURIComponent(saved));
  else if (p.get("k") && p.get("k") === saved) localStorage.removeItem("atelier-remote-k");   // 取り消された合言葉は忘れる
} catch (e) {}
</script>
</body>
</html>
"""


def manifest(k: str) -> dict:
    return {"name": "AtelIer-Remote", "short_name": "AtelIer-Remote", "lang": "ja", "start_url": f"/?k={k}", "scope": "/",
            "display": "standalone", "background_color": "#17181b", "theme_color": "#17181b",
            "icons": [{"src": "/icon-192.png", "sizes": "192x192", "type": "image/png"},
                      {"src": "/icon-512.png", "sizes": "512x512", "type": "image/png"}]}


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


def picture_id(path: str) -> str:
    """絵の置き場所から作る識別子。一覧の番号は新しい絵が来るとずれるので、開いた絵はこれで指す（#497）"""
    return hashlib.sha256(str(path).encode("utf-8")).hexdigest()[:16]


def _picture(path: str | None) -> Path | None:
    """絵のファイルなら Path、そうでなければ None。ファイルの置き場を見に行くので、鍵の外で呼ぶ"""
    if not path:
        return None
    p = Path(path)
    return p if p.suffix.lower() in IMAGE_TYPES and p.is_file() else None


class PhoneServer:
    """start で裏の糸に立て、stop で止めて糸の終わりを待つ。合言葉の合わない頼みは 403 で断る"""

    def __init__(self, on_ask, token: str, port: int = DEFAULT_PORT, host: str = "0.0.0.0", on_stop=None, name: str = "",
                 on_pair=None, on_command=None, lang: str = ""):
        self.on_ask = on_ask
        self.lang = lang or i18n.current()   # 画面の言語。受け口を作る画面の糸で 1 回だけ決め、裏の糸では Qt の設定を読まない
        # スマホアプリの「つなぐ」（合言葉を知らないスマホ）を、画面の糸へ渡す橋。PC で利用者が「つなぐ」を押したときだけ
        # approve_pair(id, True) が呼ばれ、スマホに合言葉を渡す。無ければ /pair は閉じる
        self.on_pair = on_pair
        self._pairs: dict[str, dict] = {}
        # スマホの操作（描き方を選ぶ・元に戻す・やり直す・保存）を画面の糸へ渡し、答え（dict）を待って返す口。
        # 無ければ操作の口は閉じる（見るだけの受け口。Company の口など）
        self.on_command = on_command
        self.name = name   # 同じ Wi-Fi の中で見つける名前（<name>.local）。mDNS の口が開けなかったときは空
        self.seen: list[str] = []   # 合言葉の合ったページを開いた相手の User-Agent。画面の糸が取り出して控えに書く
        self.on_stop = on_stop   # スマホの「止める」が押されたときに、画面の糸へ渡す橋（無ければ止める口は閉じる）
        self.token = token
        self.port = port
        self.host = host
        self._status: dict = {"title": "", "text": "", "busy": False}
        self._extra: dict = {}   # 画面の糸が置く窓の様子（描き方の一覧・頼んだ言葉の履歴・元に戻せるか）
        self._images: list[str] = []
        self._queue: list[str] = []   # 描いている間に並べた頼み。画面の糸が、空いたときに先頭から取り出して描く
        self._now: str | None = None   # 描いている最中の絵（写しのファイル）の置き場所
        self._current = ""   # 今描いている頼みの言葉（PC から入れた頼みでもスマホで追えるように）
        self._now_rev = 0   # 今の絵を書き直した回数。スマホは替わったときだけ絵を読み直す（同じ絵を毎回取り直さない）
        self._lock = threading.Lock()
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    # ---- 画面の糸から呼ぶ ----
    def put_status(self, title: str, text: str, busy: bool, images: list[str], now: str | None = None, current: str = "",
                   now_rev: int = 0, extra: dict | None = None):
        with self._lock:
            if extra is not None:
                self._extra = dict(extra)
            self._status = {"title": title, "text": text, "busy": bool(busy)}
            self._images = [str(p) for p in images]
            self._now = str(now) if now else None
            self._current = str(current or "")
            self._now_rev = int(now_rev or 0)

    def queued(self) -> list[str]:
        """並んでいる頼みの写し（古い順）"""
        with self._lock:
            return list(self._queue)

    def pop_queued(self) -> str | None:
        """並んだ頼みを先頭から 1 つ取り出す。画面の糸が、描いていないときに呼んで描き始める"""
        with self._lock:
            return self._queue.pop(0) if self._queue else None

    def request_pair(self, address: str, label: str) -> str | None:
        """合言葉を知らないスマホの「つなぐ」を控え、画面の糸へ知らせる。待たせすぎ・溜めすぎなら None"""
        if self.on_pair is None:
            return None
        now = time.monotonic()
        with self._lock:
            for pid in [k for k, v in self._pairs.items() if now - v["t"] > PAIR_WAIT_S]:
                del self._pairs[pid]
            for pid, v in self._pairs.items():
                if v["address"] == address and v["state"] == "wait":
                    return pid   # 同じスマホが押し直しても、PC の窓を 2 つ出さない
            if sum(v["state"] == "wait" for v in self._pairs.values()) >= MAX_PAIRS:
                return None
            pid = secrets.token_urlsafe(9)
            self._pairs[pid] = {"state": "wait", "t": now, "address": address, "label": label}
        self.on_pair(pid, label)
        return pid

    def approve_pair(self, pid: str, ok: bool):
        """画面の糸から呼ぶ。PC で「つなぐ」を押したら True、「断る」なら False"""
        with self._lock:
            if pid in self._pairs and self._pairs[pid]["state"] == "wait":
                self._pairs[pid]["state"] = "ok" if ok else "no"

    def pair_state(self, pid: str, address: str) -> dict:
        """スマホが「つなぐ」の答えを聞きに来たときの答え。合言葉は、頼んだのと同じ住所の相手に 1 度だけ渡す"""
        with self._lock:
            v = self._pairs.get(pid)
            if v is None or v["address"] != address or time.monotonic() - v["t"] > PAIR_WAIT_S:
                return {"state": "gone"}
            if v["state"] == "wait":
                return {"state": "wait"}
            del self._pairs[pid]
            if v["state"] == "ok":
                return {"state": "ok", "k": self.token, "port": self.port, "name": self.name}
            return {"state": "no"}

    def start(self) -> str:
        """立てて、スマホで開く URL を返す。決めた番号の口が埋まっていれば、空いている口を使う"""
        handler = self._handler()
        self._httpd = None
        # 前に使った番号 → 既定の番号 → 空いている番号の順。番号が変わるとホーム画面のアイコンがつながらないので、前の番号を先に試す
        # 0 を渡されたとき（試験）は、空いている番号だけを使う
        for port in (dict.fromkeys(p for p in (self.port, DEFAULT_PORT) if p) if self.port else ()):
            try:
                self._httpd = ThreadingHTTPServer((self.host, port), handler)
                break
            except OSError:
                continue
        if self._httpd is None:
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

    def take_seen(self) -> list[str]:
        with self._lock:
            out, self.seen = self.seen, []
            return out

    # ---- サーバーの糸 ----
    # 鍵を持つのは写しの値を取る間だけにし、ファイルの有る無しは鍵の外で確かめる。鍵を持ったまま確かめると、
    # 遅い置き場（ネットワークのドライブ、ウイルス対策の検査中）で、同じ鍵を待つ画面の糸と筆まで止まった（#425）
    def _snapshot(self) -> dict:
        with self._lock:
            names = [Path(p).name for p in self._images]
            out = dict(self._extra)
            out["control"] = self.on_command is not None
            out.update(self._status, images=list(range(len(names))), names=names,
                       ids=[picture_id(p) for p in self._images],
                       queue=list(self._queue), current=self._current)
            now, rev = self._now, self._now_rev
        picture = _picture(now)
        out["now"] = picture is not None
        if picture is not None and not rev:
            # 書いた回数を渡されない呼び手（Company の口など）は、ファイルの時刻と大きさで替わったかを知らせる
            try:
                st = picture.stat()
                rev = f"{st.st_mtime_ns}-{st.st_size}"
            except OSError:
                rev = 0
        out["now_rev"] = str(rev) if picture is not None else ""
        return out

    def _image_path(self, n: int, pid: str = "") -> Path | None:
        """pid があれば識別子で引き、番号は使わない。一覧がずれて同じ番号を別の絵が使っていても、
        別の絵を開いていた絵として返さない（外れた絵は None）。pid の無い古いリンクだけ番号で引く"""
        with self._lock:
            if pid:
                p = next((x for x in self._images if picture_id(x) == pid), None)
            else:
                p = self._images[n] if 0 <= n < len(self._images) else None
        return _picture(p)

    def _now_path(self) -> Path | None:
        """描いている最中の絵の写し。絵のファイルでなければ渡さない（出来た絵と同じ見分け）"""
        with self._lock:
            now = self._now
        return _picture(now)

    def _handler(self):
        server = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_a):   # 標準の出力に 1 行ずつ書かない
                pass

            def _private(self) -> bool:
                """同じ Wi-Fi の外（グローバルの IP）からの頼みは、合言葉が合っていても断る"""
                if private_client(self.client_address[0]):
                    return True
                self._send(403, "text/plain; charset=utf-8", "同じ Wi-Fi の中からだけ受けます".encode())
                return False

            def _token_ok(self) -> bool:
                k = parse_qs(urlparse(self.path).query).get("k", [""])[0]
                return hmac.compare_digest(k.encode(), server.token.encode())

            def _allowed(self) -> bool:
                if self._token_ok():
                    return True
                self._send(403, "text/plain; charset=utf-8", "合言葉が違います。PC の AtelIer に出ている URL を開いてください".encode())
                return False

            def _send(self, code: int, ctype: str, body: bytes, headers: dict | None = None):
                if ctype.startswith("text/plain"):   # 1 行の返事は、PC の画面の言語で返す
                    body = phone_words.say(body.decode(), server.lang).encode()
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                for name, value in (headers or {}).items():
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if not self._private():
                    return
                parsed = urlparse(self.path)
                path = parsed.path
                if path == "/hello":
                    # IP で開いたページが、名前（.local）でも同じ PC に届くかを確かめる口。合言葉も絵も返さない
                    self._send(200, "application/json; charset=utf-8",
                               json.dumps({"app": "AtelIer-Remote", "name": server.name}).encode(),
                               {"Access-Control-Allow-Origin": "*"})
                    return
                if path in ICONS:
                    self._send(200, "image/png", (ICON_DIR / path[1:]).read_bytes())
                    return
                if path == "/pair":
                    # スマホアプリが「つなぐ」の答えを聞きに来る口。PC で「つなぐ」が押されるまでは wait だけを返す
                    pid = parse_qs(parsed.query).get("id", [""])[0]
                    self._send(200, "application/json; charset=utf-8",
                               json.dumps(server.pair_state(pid, self.client_address[0])).encode())
                    return
                if path == "/" and not self._token_ok():
                    # ページだけは、なぜ使えないかを説明する画面を返す（頼みや状態の口は今までどおり 403 の 1 行）
                    self._send(403, "text/html; charset=utf-8", phone_words.page(NO_TOKEN_PAGE, server.lang).encode())
                    return
                if not self._allowed():
                    return
                k = quote(server.token)
                if path == "/":
                    with server._lock:
                        server.seen.append(self.headers.get("User-Agent", ""))
                    host = f"{server.name}.local:{server.port}" if server.name else ""
                    self._send(200, "text/html; charset=utf-8", phone_words.page(PAGE, server.lang).replace("{{K}}", k).replace("{{HOST}}", host).encode())
                elif path == "/now":
                    p = server._now_path()
                    if p is None:
                        self._send(404, "text/plain; charset=utf-8", "今描いている絵はまだありません".encode())
                    else:
                        self._send(200, IMAGE_TYPES[p.suffix.lower()], p.read_bytes())
                elif path == "/manifest.webmanifest":
                    # 始めの URL に合言葉を入れ、ホーム画面から開いたときも合言葉付きで開く
                    self._send(200, "application/manifest+json; charset=utf-8", json.dumps(manifest(k), ensure_ascii=False).encode())
                elif path == "/status":
                    self._send(200, "application/json; charset=utf-8", json.dumps(phone_words.state(server._snapshot(), server.lang), ensure_ascii=False).encode())
                elif path.startswith("/image/") and path[7:].isdigit():
                    pid = parse_qs(parsed.query).get("id", [""])[0]
                    p = server._image_path(int(path[7:]), pid)
                    if p is None and pid:
                        # 開いていた絵が最新の一覧から外れた。別の絵で代えず、外れたことを返す（#497）
                        self._send(410, "text/plain; charset=utf-8", "その絵は一覧から外れました".encode())
                    elif p is None:
                        self._send(404, "text/plain; charset=utf-8", "その絵はありません".encode())
                    elif parse_qs(parsed.query).get("dl", [""])[0] == "1":
                        # 「保存」が押されたときだけ、添付として返して端末に残させる（普段の表示は今までどおり）
                        self._send(200, IMAGE_TYPES[p.suffix.lower()], p.read_bytes(),
                                   {"Content-Disposition": f'attachment; filename="{p.name}"'})
                    else:
                        self._send(200, IMAGE_TYPES[p.suffix.lower()], p.read_bytes())
                else:
                    self._send(404, "text/plain; charset=utf-8", b"not found")

            def do_POST(self):
                if not self._private():
                    return
                path = urlparse(self.path).path
                if path == "/pair":
                    # 合言葉を知らないスマホ（入れ直したアプリ）の「つなぐ」。合言葉はここでは返さず、PC の利用者が認めたら GET /pair で渡す
                    pid = server.request_pair(self.client_address[0], phone_label_of(self.headers.get("User-Agent", "")))
                    if pid is None:
                        self._send(409, "text/plain; charset=utf-8", "今はつなげません。PC の AtelIer で QR を出してつないでください".encode())
                    else:
                        self._send(202, "application/json; charset=utf-8", json.dumps({"id": pid}).encode())
                    return
                if not self._allowed():
                    return
                if path == "/stop":
                    self._stop()
                    return
                if path == "/do":
                    self._do()
                    return
                if path != "/ask":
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
                    # 描いている間は断らず、並べておく。今の絵が終わると、画面の糸が先頭から描き始める
                    with server._lock:
                        if len(server._queue) >= MAX_QUEUE:
                            self._send(409, "text/plain; charset=utf-8",
                                       f"並べる頼みがいっぱいです（{MAX_QUEUE} 件まで）。終わってから頼んでください".encode())
                            return
                        server._queue.append(text)
                        n = len(server._queue)
                    self._send(202, "text/plain; charset=utf-8",
                               f"並べました（{n} 番目に描きます）。今の絵が終わると始めます".encode())
                    return
                server.on_ask(text)
                self._send(202, "text/plain; charset=utf-8", "受けました。PC の AtelIer が描きます".encode())

            def _do(self):
                """スマホの操作を窓に渡し、窓が返した答えをそのまま返す。答えの ok が偽なら 409 で、理由の文を付ける"""
                if server.on_command is None:
                    self._send(409, "text/plain; charset=utf-8", "この受け口では PC を操作できません".encode())
                    return
                size = int(self.headers.get("Content-Length") or 0)
                if size <= 0 or size > MAX_DO_BYTES:
                    self._send(400, "text/plain; charset=utf-8", "操作の中身が空か、長すぎます".encode())
                    return
                try:
                    body = json.loads(self.rfile.read(size).decode("utf-8"))
                except ValueError:
                    body = None
                op = body.get("op") if isinstance(body, dict) else None
                if op not in DO_OPS:
                    self._send(404, "text/plain; charset=utf-8", "知らない操作です".encode())
                    return
                value = body.get("value", "")
                try:
                    got = server.on_command(op, value if isinstance(value, str) else "")
                except TimeoutError:
                    self._send(504, "text/plain; charset=utf-8", "PC の AtelIer が答えませんでした。PC の画面を確かめてください".encode())
                    return
                got = dict(got or {})
                self._send(200 if got.get("ok") else 409, "application/json; charset=utf-8",
                           json.dumps(phone_words.state(got, server.lang), ensure_ascii=False).encode())

            def _stop(self):
                """スマホの「止める」。描いている物を止め、並べた頼みも取り消す（止めたのに次が始まると、止めたことにならない）"""
                with server._lock:
                    busy = bool(server._status["busy"])
                    n = len(server._queue)
                if not busy and not n:
                    self._send(409, "text/plain; charset=utf-8", "止める物がありません（描いていません）".encode())
                    return
                if busy and server.on_stop is None:
                    self._send(409, "text/plain; charset=utf-8", "この受け口では止められません".encode())
                    return
                with server._lock:
                    server._queue.clear()
                if busy:
                    server.on_stop()
                note = f"並べた頼み {n} 件も取り消しました" if n else ""
                self._send(202, "text/plain; charset=utf-8", ("止めます。" + note).encode())

        return Handler
