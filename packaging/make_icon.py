"""Draw packaging/windows/ex-stat.ico: three bars of different heights on a blue tile.

Standard library only. Run it again only to change the icon; the .ico is committed.

    python packaging/make_icon.py
"""
from __future__ import annotations

import struct
import zlib
from pathlib import Path

SIZES = (16, 20, 24, 32, 40, 48, 64, 256)
TILE = (31, 95, 191)        # the report's accent blue
BAR = (255, 255, 255)
SAMPLES = 4                 # supersampling per axis


def inside_round_rect(x: float, y: float, x0: float, y0: float, x1: float, y1: float, r: float) -> bool:
    if not (x0 <= x <= x1 and y0 <= y <= y1):
        return False
    cx = min(max(x, x0 + r), x1 - r)
    cy = min(max(y, y0 + r), y1 - r)
    return (x - cx) ** 2 + (y - cy) ** 2 <= r * r


def shapes() -> list[tuple[tuple[int, int, int], tuple[float, float, float, float, float]]]:
    """In a 1x1 square: the tile, then three bars standing on one baseline."""
    out = [(TILE, (0.03, 0.03, 0.97, 0.97, 0.20))]
    width, gap, base = 0.17, 0.085, 0.79
    left = (1 - 3 * width - 2 * gap) / 2
    for i, top in enumerate((0.47, 0.23, 0.35)):
        x0 = left + i * (width + gap)
        out.append((BAR, (x0, top, x0 + width, base, 0.035)))
    return out


def draw(size: int) -> list[list[tuple[int, int, int, int]]]:
    """size x size rows of (r, g, b, a), top row first."""
    drawn = shapes()
    n = SAMPLES
    rows = []
    for py in range(size):
        row = []
        for px in range(size):
            r = g = b = a = 0
            for sy in range(n):
                for sx in range(n):
                    x = (px + (sx + 0.5) / n) / size
                    y = (py + (sy + 0.5) / n) / size
                    colour = None
                    for c, rect in drawn:
                        if inside_round_rect(x, y, *rect):
                            colour = c
                    if colour:
                        r, g, b, a = r + colour[0], g + colour[1], b + colour[2], a + 1
            row.append((round(r / a), round(g / a), round(b / a), round(255 * a / (n * n))) if a else (0, 0, 0, 0))
        rows.append(row)
    return rows


def png(rows) -> bytes:
    size = len(rows)

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    raw = b"".join(b"\x00" + bytes(v for px in row for v in px) for row in rows)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def dib(rows) -> bytes:
    """A 32-bit bitmap as .ico stores it: doubled height, bottom row first, then a 1-bit mask."""
    size = len(rows)
    header = struct.pack("<IiiHHIIiiII", 40, size, size * 2, 1, 32, 0, 0, 0, 0, 0, 0)
    pixels = b"".join(bytes(v for (r, g, b, a) in row for v in (b, g, r, a)) for row in reversed(rows))
    stride = ((size + 31) // 32) * 4
    mask = b"".join(
        (sum(1 << (7 - i % 8) << (8 * (stride - 1 - i // 8)) for i, px in enumerate(row) if px[3] == 0)
         ).to_bytes(stride, "big") for row in reversed(rows))
    return header + pixels + mask


def ico() -> bytes:
    images = []
    for size in SIZES:
        rows = draw(size)
        images.append((size, png(rows) if size >= 256 else dib(rows)))
    out = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    for size, data in images:
        out += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    return out + b"".join(data for _, data in images)


if __name__ == "__main__":
    target = Path(__file__).parent / "windows" / "ex-stat.ico"
    target.write_bytes(ico())
    print(f"wrote {target} ({target.stat().st_size:,} bytes)")
