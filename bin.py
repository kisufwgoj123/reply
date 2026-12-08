#!/usr/bin/env python3
"""
Encode a single string (URL or command) into a framed binary blob.
Framing:  magic(2) | version(1) | length(2, BE) | payload(N, XOR'd)

Usage:
    python encode_blob.py --cmd "ls -la" --py
    python encode_blob.py --cmd "dir" --py
    python encode_blob.py --url "http://127.0.0.1:5000" --py
    python encode_blob.py --decode-hex "5a3c0100064e5a5d5d4d57"
"""

import argparse
import sys

_RK = bytes([0x5A, 0x3C])   # b"Z<"  — must match _RK in the target
_VERSION = 0x01


def _xor(data: bytes, key: bytes = _RK) -> bytes:
    klen = len(key)
    return bytes(b ^ key[i % klen] for i, b in enumerate(data))


def encode(text: str) -> bytes:
    payload = text.encode("utf-8")
    if len(payload) > 0xFFFF:
        raise ValueError("payload too large (max 65535)")
    return _RK + bytes([_VERSION]) + len(payload).to_bytes(2, "big") + _xor(payload)


def decode(blob: bytes) -> str:
    n = len(blob)
    if n < 5:
        raise ValueError(f"blob too short ({n} bytes)")
    if blob[0:2] != _RK:
        raise ValueError(f"bad magic: {blob[0:2]!r}")
    if blob[2] != _VERSION:
        raise ValueError(f"unsupported version {blob[2]}")
    length = int.from_bytes(blob[3:5], "big")
    if 5 + length > n:
        raise ValueError(f"payload overflow (declared {length}, have {n - 5})")
    return _xor(blob[5:5 + length]).decode("utf-8", errors="replace")


def main() -> None:
    p = argparse.ArgumentParser()
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--url")
    g.add_argument("--cmd")
    g.add_argument("--decode-hex", metavar="HEX")
    g.add_argument("--decode-file", metavar="FILE")
    p.add_argument("--py", action="store_true")
    p.add_argument("--hex", action="store_true")
    a = p.parse_args()

    if a.decode_hex or a.decode_file:
        if a.decode_file:
            with open(a.decode_file, "rb") as f:
                blob = f.read()
        else:
            blob = bytes.fromhex(a.decode_hex.replace(" ", "").replace("\n", ""))
        try:
            print(decode(blob))
        except ValueError as e:
            sys.exit(f"decode failed: {e}")
        return

    text = a.url if a.url is not None else a.cmd
    blob = encode(text)
    if a.py:
        print("b\"" + "".join(f"\\x{b:02X}" for b in blob) + "\"")
    else:
        print(blob.hex())


if __name__ == "__main__":
    main()