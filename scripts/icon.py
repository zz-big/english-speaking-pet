"""Draw the cat and its ball as assets/icon.png, icon.ico, the menu bar's pictures and, on macOS, icon.icns.

Run: uv run python scripts/icon.py
"""
import struct
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
POSE = ROOT / "pet" / "desktop" / "web" / "cat" / "poses" / "cat-alert.png"
BALL = (6, 135, 15)  # its centre and radius in the pose's pixels, as in the window
ROOM = 16  # added on every side of the pose, which the ball reaches past
FINE = 8  # the pose is redrawn this much finer, so its edge stays sharp at 1024
INK, GROUND = (17, 17, 17), (247, 241, 234)
# The icon's square, its corners and the drawing's width, as parts of the icon's side.
TILE, CORNER, WIDE = 0.8, 0.18, 0.64
MENU_BAR = (60, 51)  # three times its size in points, see pet/desktop/macos.py; narrow, as a full menu bar hides it
BEFORE = 2  # empty columns left of the cat in it; right of it the tail needs more to wag
STANDING = 45  # the height of the cat in it, standing; pleased, its ears reach higher
TAIL = (1090, 510)  # where the tail joins the body, in the drawing of POSE
ASSETS = ROOT / "assets"
ICONSET = (16, 32, 128, 256, 512)  # each also at twice the size
ICO = (16, 24, 32, 48, 64, 128, 256)


def read_png(path):
    """An 8-bit RGBA PNG as an array of rows, 0 to 1."""
    data, at, packed = path.read_bytes(), 8, b""
    while at < len(data):
        length, kind = struct.unpack(">I4s", data[at:at + 8])
        body = data[at + 8:at + 8 + length]
        if kind == b"IHDR":
            width, height, *form = struct.unpack(">IIBBBBB", body)
            if form != [8, 6, 0, 0, 0]:
                raise ValueError(f"{path}: not an 8-bit RGBA PNG")
        elif kind == b"IDAT":
            packed += body
        at += length + 12
    raw, stride = zlib.decompress(packed), width * 4
    rows, above = [], bytearray(stride)
    for y in range(height):
        start = y * (stride + 1)
        how, row = raw[start], bytearray(raw[start + 1:start + 1 + stride])
        for i in range(stride):
            left, up, corner = row[i - 4] if i > 3 else 0, above[i], above[i - 4] if i > 3 else 0
            if how == 4:
                near = [abs(up - corner), abs(left - corner), abs(left + up - 2 * corner)]
                guess = (left, up, corner)[near.index(min(near))]
            else:
                guess = (0, left, up, (left + up) // 2)[how]
            row[i] = (row[i] + guess) & 255
        rows.append(row)
        above = row
    return np.array(rows, float).reshape(height, width, 4) / 255


def drawing(pose=POSE):
    """The cat and its ball, 1 where there is ink, cropped; the eye is a hole."""
    pose = read_png(pose)
    ink = np.pad(pose[..., 3] * (1 - pose[..., 0]), ROOM)
    size = len(ink)
    fine = (np.arange(size * FINE) + 0.5) / FINE
    for _ in range(2):  # each axis in turn
        ink = np.array([np.interp(fine - 0.5, np.arange(size), row) for row in ink]).T
    x, y, radius = BALL
    away = np.hypot(fine[None, :] - x - ROOM, fine[:, None] - y - ROOM)
    ink = (ink > 0.5) | (away < radius)
    ys, xs = np.nonzero(ink)
    return ink[ys.min():ys.max() + 1, xs.min():xs.max() + 1].astype(float)


def fitted(ink, width, height, wide):
    """How much of each pixel the drawing covers, `wide` pixels wide in the middle of width by height."""
    total = np.pad(ink.cumsum(0).cumsum(1), ((1, 0), (1, 0)))
    scale = ink.shape[1] / wide

    def edges(count, length):
        return np.clip((np.arange(count + 1) - count / 2) * scale + length / 2, 0, length)
    rows, columns = edges(height, ink.shape[0]), edges(width, ink.shape[1])
    total = np.array([np.interp(columns, np.arange(total.shape[1]), row) for row in total])
    total = np.array([np.interp(rows, np.arange(total.shape[0]), column) for column in total.T]).T
    return np.clip(np.diff(np.diff(total, axis=0), axis=1) / scale ** 2, 0, 1)


def png(rgba):
    height, width = rgba.shape[:2]
    raw = b"".join(b"\0" + row.tobytes() for row in np.round(rgba).astype(np.uint8))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def icon(ink, size):
    """The drawing on a rounded square, smoothed at its edge."""
    half, radius = size * TILE / 2, size * CORNER
    off = np.abs(np.arange(size) + 0.5 - size / 2) - (half - radius)
    x, y = off[None, :], off[:, None]
    edge = np.hypot(np.maximum(x, 0), np.maximum(y, 0)) + np.minimum(np.maximum(x, y), 0) - radius
    cover = fitted(ink, size, size, size * WIDE)[..., None]
    return png(np.dstack([cover * INK + (1 - cover) * GROUND, np.clip(0.5 - edge, 0, 1) * 255]))


def wagged(ink, degrees):
    """The drawing with its tail bent, more towards the tip."""
    rows, columns = np.indices(ink.shape)
    x, y = columns - TAIL[0], rows - TAIL[1]
    tail = ink * ((x > 0) & (y < 40))
    angle = np.radians(degrees) * np.clip(np.hypot(x, y) / 350, 0, 1)
    near = (np.rint(y * np.cos(angle) - x * np.sin(angle) + TAIL[1]).astype(int),
            np.rint(x * np.cos(angle) + y * np.sin(angle) + TAIL[0]).astype(int))
    inside = (near[0] >= 0) & (near[0] < ink.shape[0]) & (near[1] >= 0) & (near[1] < ink.shape[1])
    bent = np.where(inside, tail[np.clip(near[0], 0, ink.shape[0] - 1), np.clip(near[1], 0, ink.shape[1] - 1)], 0)
    return np.maximum(ink - tail, bent)


def alone(ink):
    """The drawing without the ball, which an empty column parts from the cat."""
    return ink[:, np.flatnonzero(~ink.any(axis=0))[0]:]


def menu_bar(ink, plain):
    """The cat alone, black on nothing, for macOS to tint; every picture at one scale, that at which `plain`, the cat
    standing, is STANDING high, and in one place."""
    ink = alone(ink)
    ink = ink[:, np.flatnonzero(alone(plain).any(axis=0))[0]:]
    width, height = MENU_BAR
    scale = len(plain) / STANDING
    room = np.zeros((round(height * scale), round(width * scale)))
    left = round(BEFORE * scale)
    ink = ink[:, :room.shape[1] - left]
    room[-ink.shape[0]:, left:left + ink.shape[1]] = ink
    cover = fitted(room, width, height, width)
    return png(np.dstack([np.zeros((height, width, 3)), cover * 255]))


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
    ink = drawing()
    wide = np.pad(ink, ((0, 0), (0, 150)))  # room for the tail to lean
    pleased = drawing(POSE.with_name("cat-pleased.png"))
    for name, picture in (("menubar", wide), ("menubar-left", wagged(wide, -24)), ("menubar-right", wagged(wide, 18)),
                          ("menubar-pleased", pleased)):
        (ASSETS / f"{name}.png").write_bytes(menu_bar(picture, ink))
    (ASSETS / "icon.png").write_bytes(icon(ink, 1024))
    (ASSETS / "icon.ico").write_bytes(ico([(s, icon(ink, s)) for s in ICO]))
    if sys.platform == "darwin":
        with tempfile.TemporaryDirectory() as tmp:
            iconset = Path(tmp, "icon.iconset")
            iconset.mkdir()
            for s in ICONSET:
                (iconset / f"icon_{s}x{s}.png").write_bytes(icon(ink, s))
                (iconset / f"icon_{s}x{s}@2x.png").write_bytes(icon(ink, 2 * s))
            subprocess.run(["iconutil", "-c", "icns", str(iconset), "-o", str(ASSETS / "icon.icns")], check=True)
    elif not (ASSETS / "icon.icns").exists():
        print("icon.icns is made on macOS (iconutil)")
    print("wrote", ", ".join(sorted(p.name for p in ASSETS.iterdir())))


if __name__ == "__main__":
    main()
