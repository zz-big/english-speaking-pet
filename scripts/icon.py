"""Draw the app icon from the cat's pixels: assets/icon.png, icon.ico and, on macOS, icon.icns.

Run: uv run python scripts/icon.py
"""
import math
import struct
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from pet.desktop.cat import CAT, CELL, CORNER, GROUND, PAINT, TILE  # noqa: E402

ASSETS = ROOT / "assets"
ICONSET = (16, 32, 128, 256, 512)  # each also at twice the size
ICO = (16, 24, 32, 48, 64, 128, 256)


def rgb(hex_):
    return tuple(int(hex_[i:i + 2], 16) for i in (1, 3, 5))


def pixels(size):
    """Rows of RGBA: the rounded square smoothed at its edge, the cat's cells sampled at each pixel's centre."""
    half, radius, cell = size * TILE / 2, size * CORNER, size * CELL
    left, top = (size - 12 * cell) / 2, (size - 10 * cell) / 2
    ground, paint = rgb(GROUND), {c: rgb(v) for c, v in PAINT.items()}
    rows = []
    for y in range(size):
        row = bytearray()
        for x in range(size):
            px, py = x + 0.5, y + 0.5
            qx, qy = abs(px - size / 2) - (half - radius), abs(py - size / 2) - (half - radius)
            edge = math.hypot(max(qx, 0), max(qy, 0)) + min(max(qx, qy), 0) - radius
            cover = min(max(0.5 - edge, 0), 1)
            cx, cy = math.floor((px - left) / cell), math.floor((py - top) / cell)
            c = CAT[cy][cx] if 0 <= cy < 10 and 0 <= cx < 12 else "."
            row += bytes((*paint.get(c, ground), round(cover * 255)))
        rows.append(bytes(row))
    return rows


def png(size):
    raw = b"".join(b"\0" + row for row in pixels(size))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def ico(images):
    """An .ico of PNG images, which Windows reads since Vista."""
    head = struct.pack("<HHH", 0, 1, len(images))
    at, entries, data = 6 + 16 * len(images), b"", b""
    for size, image in images:
        entries += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(image), at + len(data))
        data += image
    return head + entries + data


def main():
    ASSETS.mkdir(exist_ok=True)
    (ASSETS / "icon.png").write_bytes(png(1024))
    (ASSETS / "icon.ico").write_bytes(ico([(s, png(s)) for s in ICO]))
    if sys.platform == "darwin":
        with tempfile.TemporaryDirectory() as tmp:
            iconset = Path(tmp, "icon.iconset")
            iconset.mkdir()
            for s in ICONSET:
                (iconset / f"icon_{s}x{s}.png").write_bytes(png(s))
                (iconset / f"icon_{s}x{s}@2x.png").write_bytes(png(2 * s))
            subprocess.run(["iconutil", "-c", "icns", str(iconset), "-o", str(ASSETS / "icon.icns")], check=True)
    elif not (ASSETS / "icon.icns").exists():
        print("icon.icns is made on macOS (iconutil)")
    print("wrote", ", ".join(sorted(p.name for p in ASSETS.iterdir())))


if __name__ == "__main__":
    main()
