"""スマホとつなぐための控え（合言葉・口の番号・つないだスマホ）と、QR と、同じ Wi-Fi の中で名前で見つける口（mDNS）。

Qt に触らない。控えはアプリ本体の置き場ではなく、利用者のデータの置き場（`data_home()/phone.json`）に置く。
アンインストールと入れ直しで合言葉が変わると、スマホのホーム画面のアイコンが全部つながらなくなるため。
合言葉が変わるのは、利用者が「合言葉を取り消す」を押したときだけにする。
"""
from __future__ import annotations

import ipaddress
import json
import secrets
import socket
import struct
import threading
import time
from pathlib import Path

AUTO_MODES = ("used", "always", "never")   # 前に使った人だけ自動 / いつも / 立てない
AUTO_LABELS = {"used": "前につないだことがあれば自動で立てる", "always": "いつも自動で立てる", "never": "自動では立てない"}
MAX_PHONES = 10   # 覚えておくスマホの数（新しい順）。際限なく溜めない


def store_file() -> Path:
    from atelier.files.paths import data_home
    return data_home() / "phone.json"


def new_token() -> str:
    return secrets.token_urlsafe(12)


def load(path: Path | None = None, old_token: str = "") -> dict:
    """控えを読む。無ければ作る。前の版が QSettings に持っていた合言葉（old_token）があれば引き継ぐ
    （引き継がないと、前の版でホーム画面に入れたスマホがつながらなくなる）"""
    path = path or store_file()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            data = {}
    except (OSError, ValueError):
        data = {}
    changed = False
    if not data.get("token"):
        data["token"] = old_token or new_token()
        changed = True
    if not data.get("name"):
        # 同じ Wi-Fi に AtelIer の PC が 2 台あっても名前がぶつからないよう、短い印を付ける
        data["name"] = "atelier-" + secrets.token_hex(2)
        changed = True
    if data.get("auto") not in AUTO_MODES:
        data["auto"] = "used"
        changed = True
    data.setdefault("used", False)
    data.setdefault("port", 0)
    data.setdefault("phones", [])
    if changed:
        save(data, path)
    return data


def save(data: dict, path: Path | None = None):
    path = path or store_file()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(path)
    except OSError:
        pass   # 書けない置き場でも、受け口そのものは動かす（次の起動で合言葉が変わるだけ）


def revoke(data: dict) -> dict:
    """合言葉を取り消して新しくする。つないだスマホの控えも消す（取り消したスマホは、もう前に使った人ではない）"""
    data["token"] = new_token()
    data["phones"] = []
    data["used"] = False
    return data


def note_phone(data: dict, label: str, when: float | None = None) -> dict:
    """つないだスマホを控える。同じ名前なら最後の時刻だけを新しくする"""
    when = time.time() if when is None else when
    phones = [p for p in data.get("phones", []) if p.get("label") != label]
    phones.insert(0, {"label": label, "last": int(when)})
    data["phones"] = phones[:MAX_PHONES]
    data["used"] = True
    return data


def should_autostart(data: dict) -> bool:
    mode = data.get("auto", "used")
    return mode == "always" or (mode == "used" and bool(data.get("used")))


def phone_label(user_agent: str) -> str:
    """User-Agent から、利用者が見分けられる短い名前を作る（型番の細目は出さない）"""
    ua = user_agent or ""
    if "iPhone" in ua:
        return "iPhone"
    if "iPad" in ua:
        return "iPad"
    if "Android" in ua:
        return "Android"
    if "Windows" in ua or "Macintosh" in ua or "Linux" in ua:
        return "PC のブラウザー"
    return "スマホ"


def private_client(address: str) -> bool:
    """同じ Wi-Fi の中（プライベート・この PC・リンクローカル）の相手だけを受ける"""
    try:
        ip = ipaddress.ip_address(address.split("%", 1)[0])
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    if ip.is_unspecified or ip.is_multicast:
        return False
    return ip.is_loopback or ip.is_link_local or (ip.is_private and not ip.is_reserved)


def qr_rows(text: str, border: int = 4) -> list[list[bool]] | None:
    """QR の黒白の並び（True が黒）。QR を作る部品（segno）が無ければ None を返し、URL だけを見せる"""
    try:
        import segno
    except ImportError:
        return None
    qr = segno.make(text, error="m", micro=False)
    return [[bool(v) for v in row] for row in qr.matrix_iter(scale=1, border=border)]


# ---- mDNS: 同じ Wi-Fi の中で「<名前>.local」を聞かれたら、この PC の住所を答える ----
MDNS_GROUP = "224.0.0.251"
MDNS_PORT = 5353
TYPE_A, TYPE_ANY, CLASS_IN = 1, 255, 1
TYPE_PTR, TYPE_TXT, TYPE_SRV = 12, 16, 33
# スマホアプリ（AtelIer-Remote）が NsdManager で探す受け口の種類（DNS-SD）。「_名前._tcp」の名前は 15 字まで
SERVICE_TYPE = "_atelier-remote._tcp.local"


def _read_name(buf: bytes, pos: int) -> tuple[str, int]:
    labels, jumped, end, guard = [], False, pos, 0
    while True:
        guard += 1
        if guard > 64 or pos >= len(buf):
            raise ValueError("bad name")
        n = buf[pos]
        if n & 0xC0 == 0xC0:
            if pos + 1 >= len(buf):
                raise ValueError("bad pointer")
            if not jumped:
                end = pos + 2
            pos, jumped = ((n & 0x3F) << 8) | buf[pos + 1], True
            continue
        if n == 0:
            return ".".join(labels), (end if jumped else pos + 1)
        labels.append(buf[pos + 1:pos + 1 + n].decode("utf-8", "replace"))
        pos += 1 + n


def _name_bytes(name: str) -> bytes:
    return b"".join(bytes([len(p)]) + p.encode() for p in name.strip(".").split(".")) + b"\0"


def parse_questions(buf: bytes) -> tuple[int, int, list[tuple[str, int, int]]]:
    """(id, flags, [(名前, 種類, 組)]) を返す。読めない包みは ValueError"""
    if len(buf) < 12:
        raise ValueError("short")
    qid, flags, qd = struct.unpack("!HHH", buf[:6])
    pos, out = 12, []
    for _ in range(qd):
        name, pos = _read_name(buf, pos)
        if pos + 4 > len(buf):
            raise ValueError("short question")
        qtype, qclass = struct.unpack("!HH", buf[pos:pos + 4])
        out.append((name, qtype, qclass))
        pos += 4
    return qid, flags, out


def answer_a(name: str, address: str, qid: int = 0, question: bool = False, ttl: int = 120) -> bytes:
    """A の答え。question=True なら、問い（legacy unicast の相手に返す形）も入れる"""
    qd = 1 if question else 0
    head = struct.pack("!HHHHHH", qid, 0x8400, qd, 1, 0, 0)
    body = _name_bytes(name) + struct.pack("!HH", TYPE_A, CLASS_IN) if question else b""
    # 0x8001 は cache-flush の印（この名前の住所はこれだけ、と知らせる）。legacy unicast には付けない
    rclass = CLASS_IN if question else 0x8001
    rr = _name_bytes(name) + struct.pack("!HHIH", TYPE_A, rclass, ttl, 4) + socket.inet_aton(address)
    return head + body + rr


def _rr(name: str, rtype: int, rdata: bytes, ttl: int, flush: bool) -> bytes:
    # flush（cache-flush の印）は、その名前の答えがこれだけのとき（A・SRV・TXT）に付ける。PTR は共有なので付けない
    return _name_bytes(name) + struct.pack("!HHIH", rtype, (0x8001 if flush else CLASS_IN), ttl, len(rdata)) + rdata


def service_records(host: str, address: str, port: int, ttl: int = 120) -> dict[str, bytes]:
    """DNS-SD の答えの部品。instance は「atelier-xxxx._atelier-remote._tcp.local」。TXT に app=AtelIer-Remote を入れ、
    スマホアプリが同じ種類のほかの物と見分けられるようにする（合言葉は入れない。同じ Wi-Fi のだれでも読めるので）"""
    inst = host[:-len(".local")] + "." + SERVICE_TYPE if host.endswith(".local") else host + "." + SERVICE_TYPE
    txt = b"".join(bytes([len(t)]) + t for t in (b"app=AtelIer-Remote", b"v=1"))
    return {
        "ptr": _rr(SERVICE_TYPE, TYPE_PTR, _name_bytes(inst), ttl * 37, False),
        "srv": _rr(inst, TYPE_SRV, struct.pack("!HHH", 0, 0, port) + _name_bytes(host), ttl, True),
        "txt": _rr(inst, TYPE_TXT, txt, ttl * 37, True),
        "a": _rr(host, TYPE_A, socket.inet_aton(address), ttl, True),
        "instance": inst.encode(),
    }


def answer_records(answers: list[bytes], additionals: list[bytes], qid: int = 0, question: bytes = b"") -> bytes:
    head = struct.pack("!HHHHHH", qid, 0x8400, 1 if question else 0, len(answers), 0, len(additionals))
    return head + question + b"".join(answers) + b"".join(additionals)


class MdnsResponder:
    """「<名前>.local」の A だけを答える小さな mDNS の口。標準ライブラリだけで書く（zeroconf を足さない理由は decisions.md）。
    開けない（5353 が使えない）ときは黙って何もしない。そのときスマホは IP の URL で開く"""

    def __init__(self, name: str, address, port: int = MDNS_PORT, group: str | None = MDNS_GROUP, service_port=None):
        # service_port（受け口の番号を返す関数）を渡すと、DNS-SD（SERVICE_TYPE）でも答える。スマホアプリが名前を知らなくても探せる
        self.service_port = service_port
        self.name = name.rstrip(".").lower()
        if not self.name.endswith(".local"):
            self.name += ".local"   # 控えには「atelier-xxxx」だけを持ち、聞かれる名前は「atelier-xxxx.local」
        self.address = address if callable(address) else (lambda: address)
        self.port = port
        self.group = group
        self._sock: socket.socket | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()

    def start(self) -> bool:
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            if hasattr(socket, "SO_REUSEPORT"):
                try:
                    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
                except OSError:
                    pass
            s.bind(("", self.port))
            if self.group:
                mreq = struct.pack("4s4s", socket.inet_aton(self.group), socket.inet_aton("0.0.0.0"))
                s.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)
                s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 255)
            s.settimeout(0.5)
        except OSError:
            return False
        self._sock = s
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="phone-mdns", daemon=True)
        self._thread.start()
        self._announce()
        return True

    def stop(self):
        self._stop.set()
        t, s = self._thread, self._sock
        self._thread = self._sock = None
        if t is not None:
            t.join(3)
        if s is not None:
            s.close()

    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def _records(self) -> dict[str, bytes] | None:
        port = self.service_port() if self.service_port is not None else 0
        return service_records(self.name, self.address(), port) if port else None

    def _announce(self):
        if self.group and self._sock is not None:
            try:
                self._sock.sendto(answer_a(self.name, self.address()), (self.group, MDNS_PORT))
                rec = self._records()
                if rec is not None:
                    self._sock.sendto(answer_records([rec["ptr"], rec["srv"], rec["txt"]], [rec["a"]]), (self.group, MDNS_PORT))
            except OSError:
                pass

    def service_answer(self, qname: str, qtype: int) -> tuple[list[bytes], list[bytes]] | None:
        """DNS-SD の問いへの答え（answers, additionals）。この PC の受け口の問いでなければ None"""
        rec = self._records()
        if rec is None:
            return None
        q = qname.rstrip(".").lower()
        if q == SERVICE_TYPE and qtype in (TYPE_PTR, TYPE_ANY):
            return [rec["ptr"]], [rec["srv"], rec["txt"], rec["a"]]
        if q == rec["instance"].decode().lower():
            if qtype == TYPE_SRV:
                return [rec["srv"]], [rec["a"]]
            if qtype == TYPE_TXT:
                return [rec["txt"]], []
            if qtype == TYPE_ANY:
                return [rec["srv"], rec["txt"]], [rec["a"]]
        return None

    def _loop(self):
        while not self._stop.is_set():
            try:
                buf, src = self._sock.recvfrom(9000)
            except socket.timeout:
                continue
            except OSError:
                return
            try:
                qid, flags, questions = parse_questions(buf)
            except ValueError:
                continue
            if flags & 0x8000:   # 答えの包み（ほかの機械の答え）は読まない
                continue
            for qname, qtype, qclass in questions:
                if not private_client(src[0]):
                    continue
                sd = self.service_answer(qname, qtype)
                if sd is not None:
                    self._send_sd(sd, qid, qname, qtype, qclass, src)
                    continue
                if qname.rstrip(".").lower() != self.name or qtype not in (TYPE_A, TYPE_ANY):
                    continue
                try:
                    if src[1] != MDNS_PORT:   # legacy unicast（普通の DNS の問い合わせの形）は、問いの相手へ直接返す
                        self._sock.sendto(answer_a(self.name, self.address(), qid, question=True, ttl=10), src)
                    elif qclass & 0x8000 or not self.group:   # QU（直接返して）の印
                        self._sock.sendto(answer_a(self.name, self.address()), src)
                    else:
                        self._sock.sendto(answer_a(self.name, self.address()), (self.group, MDNS_PORT))
                except OSError:
                    pass

    def _send_sd(self, sd, qid: int, qname: str, qtype: int, qclass: int, src):
        answers, additionals = sd
        try:
            if src[1] != MDNS_PORT:   # legacy unicast は問いを入れて相手へ直接返す
                question = _name_bytes(qname) + struct.pack("!HH", qtype, CLASS_IN)
                self._sock.sendto(answer_records(answers, additionals, qid, question), src)
            elif qclass & 0x8000 or not self.group:
                self._sock.sendto(answer_records(answers, additionals), src)
            else:
                self._sock.sendto(answer_records(answers, additionals), (self.group, MDNS_PORT))
        except OSError:
            pass
