"""APK の署名の証明書（v2・v3 の署名のブロックの最初の証明書）の SHA-256 を出し、2 つの APK で同じかを比べる。

    python3 scripts/apk_signer.py new.apk              証明書の SHA-256 を出す
    python3 scripts/apk_signer.py old.apk new.apk      違えば終了コード 1（Android は上書きで入れられない）

Android は、入っているアプリと証明書の違う APK を上書きで入れない。組むたびに debug の鍵で署名していたので、
Release ごとに証明書が変わり、利用者はアプリを消してから入れるしかなかった。apksigner は Android SDK の中にあり、
ランナーの版で道が変わるので、標準ライブラリだけで署名のブロックを読む（v1 の署名は minSdk 24 では付かない）。
"""
from __future__ import annotations

import hashlib
import struct
import sys

MAGIC = b"APK Sig Block 42"
SCHEMES = (0x7109871A, 0xF05368C0)   # v2、v3


def _chunk(buf: bytes, at: int) -> tuple[bytes, int]:
    n, = struct.unpack_from("<I", buf, at)
    return buf[at + 4:at + 4 + n], at + 4 + n


def signer_sha256(path: str) -> str:
    data = open(path, "rb").read()
    eocd = data.rfind(b"PK\x05\x06")
    if eocd < 0:
        raise ValueError(f"{path}: zip の終わりが無い")
    cd, = struct.unpack_from("<I", data, eocd + 16)
    if data[cd - 16:cd] != MAGIC:
        raise ValueError(f"{path}: 署名のブロック（v2・v3）が無い")
    size, = struct.unpack_from("<Q", data, cd - 24)
    at, end = cd - size - 8 + 8, cd - 24
    while at < end:
        length, = struct.unpack_from("<Q", data, at)
        kind, = struct.unpack_from("<I", data, at + 8)
        value = data[at + 12:at + 8 + length]
        at += 8 + length
        if kind in SCHEMES:
            signers, _ = _chunk(value, 0)
            signer, _ = _chunk(signers, 0)
            signed, _ = _chunk(signer, 0)
            _digests, o = _chunk(signed, 0)
            certs, _ = _chunk(signed, o)
            cert, _ = _chunk(certs, 0)
            return hashlib.sha256(cert).hexdigest()
    raise ValueError(f"{path}: v2・v3 の署名が無い")


def main(argv: list[str]) -> int:
    if len(argv) not in (1, 2):
        print(__doc__, file=sys.stderr)
        return 2
    sums = [signer_sha256(p) for p in argv]
    for p, s in zip(argv, sums):
        print(f"{s}  {p}")
    return 0 if len(set(sums)) == 1 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
