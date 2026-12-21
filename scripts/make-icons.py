#!/usr/bin/env python3
"""Draw Hikma's icon (an eight-pointed star, the khatam of Islamic geometric art) as SVG and PNG. No dependencies."""

import math
import struct
import zlib
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "src/hikma/static"
BG, FG, CORE = (0x11, 0x12, 0x14), (0xF5, 0xA5, 0x24), (0x11, 0x12, 0x14)
R, INNER, DOT = 0.33, 0.150, 0.062  # star half-side, dark centre, bright dot; fractions of the icon size


def colour(x, y):
    """Colour at (x, y), both -0.5..0.5 from the centre."""
    r = math.hypot(x, y)
    if r < DOT:
        return FG
    if r < INNER:
        return CORE
    u, v = (x + y) / math.sqrt(2), (x - y) / math.sqrt(2)
    half = R / math.sqrt(2) * 1.18
    return FG if max(abs(x), abs(y)) < half or max(abs(u), abs(v)) < half else BG


def png(size, ss=4):
    rows = bytearray()
    for py in range(size):
        rows.append(0)
        for px in range(size):
            acc = [0, 0, 0]
            for sy in range(ss):
                for sx in range(ss):
                    c = colour((px + (sx + 0.5) / ss) / size - 0.5, (py + (sy + 0.5) / ss) / size - 0.5)
                    for i in range(3):
                        acc[i] += c[i]
            rows += bytes(round(a / ss / ss) for a in acc)

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(bytes(rows), 9))
        + chunk(b"IEND", b"")
    )


def svg():
    s = R / math.sqrt(2) * 1.18 * 64
    sq = f"<rect x='{32 - s:.2f}' y='{32 - s:.2f}' width='{2 * s:.2f}' height='{2 * s:.2f}' fill='#f5a524'"
    return (
        f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'><rect width='64' height='64' rx='14' fill='#111214'/>"
        f"{sq}/>{sq} transform='rotate(45 32 32)'/><circle cx='32' cy='32' r='{INNER * 64:.2f}' fill='#111214'/>"
        f"<circle cx='32' cy='32' r='{DOT * 64:.2f}' fill='#f5a524'/></svg>\n"
    )


if __name__ == "__main__":
    (OUT / "icon.svg").write_text(svg())
    for n in (192, 512):
        (OUT / f"icon-{n}.png").write_bytes(png(n))
    print("icons written to", OUT)
