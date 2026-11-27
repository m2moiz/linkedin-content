#!/usr/bin/env python3
"""Write assets/fonts/metrics.json: advance width per character, in em, for the Heading and Body fonts.

Usage: python3 font_metrics.py
render.py measures text with these widths to decide line counts and font sizes, so rerun this after
swapping a font file. Reads the TrueType tables directly (head, hhea, hmtx, cmap format 4); stdlib only.
"""

import json
import struct
from pathlib import Path

FONTS = Path(__file__).resolve().parents[1] / "assets" / "fonts"
FILES = {"Heading": "PlusJakartaSans-ExtraBold.ttf", "Body": "Inter-Regular.ttf"}
CHARS = [chr(c) for c in range(32, 0x250)] + [chr(c) for c in (0x2013, 0x2014, 0x2018, 0x2019, 0x201C, 0x201D, 0x2026, 0x20AC, 0x2192)]


def tables(data):
    count = struct.unpack(">H", data[4:6])[0]
    out = {}
    for i in range(count):
        tag, _, offset, _ = struct.unpack(">4sIII", data[12 + 16 * i:28 + 16 * i])
        out[tag.decode()] = offset
    return out


def segments(data, offset):
    """The first format 4 cmap subtable as (starts, ends, deltas, offsets, range_at)."""
    count = struct.unpack(">H", data[offset + 2:offset + 4])[0]
    for i in range(count):
        sub = offset + struct.unpack(">I", data[offset + 8 + 8 * i:offset + 12 + 8 * i])[0]
        if struct.unpack(">H", data[sub:sub + 2])[0] != 4:
            continue
        seg = struct.unpack(">H", data[sub + 6:sub + 8])[0] // 2
        u16 = [struct.unpack(f">{seg}H", data[at:at + 2 * seg]) for at in (sub + 16 + 2 * seg, sub + 14)]
        deltas, range_at = struct.unpack(f">{seg}H", data[sub + 16 + 4 * seg:sub + 16 + 6 * seg]), sub + 16 + 6 * seg
        return u16[0], u16[1], deltas, struct.unpack(f">{seg}H", data[range_at:range_at + 2 * seg]), range_at
    raise ValueError("no format 4 cmap subtable")


def glyph(data, seg, ch):
    starts, ends, deltas, offsets, range_at = seg
    c = ord(ch)
    for k in range(len(starts)):
        if starts[k] <= c <= ends[k]:
            if offsets[k] == 0:
                return (c + deltas[k]) & 0xFFFF
            at = range_at + 2 * k + offsets[k] + 2 * (c - starts[k])
            g = struct.unpack(">H", data[at:at + 2])[0]
            return (g + deltas[k]) & 0xFFFF if g else 0
    return 0


def metrics(path):
    data = path.read_bytes()
    t = tables(data)
    upem = struct.unpack(">H", data[t["head"] + 18:t["head"] + 20])[0]
    count = struct.unpack(">H", data[t["hhea"] + 34:t["hhea"] + 36])[0]
    advances = [struct.unpack(">H", data[t["hmtx"] + 4 * i:t["hmtx"] + 4 * i + 2])[0] for i in range(count)]
    seg, out = segments(data, t["cmap"]), {}
    for ch in CHARS:
        g = glyph(data, seg, ch)
        if g:
            out[ch] = round(advances[min(g, count - 1)] / upem, 4)
    return out


if __name__ == "__main__":
    result = {family: metrics(FONTS / name) for family, name in FILES.items()}
    (FONTS / "metrics.json").write_text(json.dumps(result, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    print("metrics:", {k: len(v) for k, v in result.items()}, "->", FONTS / "metrics.json")
