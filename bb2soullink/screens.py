"""Where melonDS is drawing the two DS screens right now.

melonDS writes its settings to its file only when it closes, so a change of layout, or a
press of the "swap screen emphasis" key, can only be seen in the running program. Its
ScreenPanel keeps the settings and, right after them, the positions it worked out from
them. ScreenReader looks at both, and place() works the positions out the same way, which
is how we know we're looking at the real thing.

Read-only, like gameram.py.
"""
from __future__ import annotations

import ctypes
import math
import struct
from ctypes import wintypes
from dataclasses import dataclass

from .gameram import ProcessMemory, RamError

# ---------------- melonDS's rule (its ScreenLayout.cpp) ----------------

NATURAL, VERTICAL, HORIZONTAL, HYBRID = range(4)
EVEN, BIG_TOP, BIG_BOTTOM, AUTO, TOP_ONLY, BOTTOM_ONLY = range(6)
ASPECTS = {0: 1.0, 4: (5 / 3) / (4 / 3), 1: (16 / 9) / (4 / 3), 2: (21 / 9) / (4 / 3), 3: 0.0}      # 0 = the window's


@dataclass(frozen=True)
class Settings:
    layout: int = NATURAL
    sizing: int = EVEN
    swap: bool = False
    rotation: int = 0          # quarter turns
    gap: int = 0
    integer: bool = False      # only whole-number scales
    aspect_top: int = 0
    aspect_bottom: int = 0
    auto: int = 0              # what AUTO means at the moment


def place(width: int, height: int, s: Settings) -> list:
    """[(0 = top screen or 1 = bottom, (x, y, width, height)), ...] in a drawing area of that
    size. In Hybrid the third one is the big copy."""
    layout, sizing, rot, swap = s.layout, s.sizing, s.rotation, s.swap
    if sizing == AUTO:
        sizing = s.auto
    aspects = [ASPECTS[a] or (width / height) / (4 / 3) for a in (s.aspect_top, s.aspect_bottom)]
    hybrid, big_kind = layout == HYBRID, int(swap)
    if hybrid:
        layout, sizing, swap, aspects = NATURAL, EVEN, False, [1.0, 1.0]
    turned = rot % 2
    across = turned if layout == NATURAL else layout - 1       # 0 = one above the other, 1 = side by side
    whole = math.floor if s.integer else float

    boxes = []                                                 # [left, top, right, bottom] around (0, 0)
    for a in aspects:
        w, h = (192, 256 * a) if turned else (256 * a, 192)
        boxes.append([-w / 2, -h / 2, w / 2, h / 2])

    if sizing in (TOP_ONLY, BOTTOM_ONLY):
        kind = sizing - TOP_ONLY
        b = boxes[kind]
        scale = whole(min(width / (b[2] - b[0]), height / (b[3] - b[1])))
        out = [(kind, [v * scale for v in b])]
    else:
        axis = 0 if across else 1
        lengths = [192.0, 192.0] if turned == across else [256 * a for a in aspects]
        shift = [-(lengths[0] + s.gap) / 2, (lengths[1] + s.gap) / 2]
        if (rot in (1, 2)) != swap:
            shift = [-v for v in shift]
        for b, v in zip(boxes, shift):
            b[axis] += v
            b[axis + 2] += v
        out = (_even(width, height, boxes, across, rot, whole, big_kind if hybrid else None) if sizing == EVEN
               else _one_big(width, height, boxes, across, whole, sizing - BIG_TOP))
    left, top = min(b[0] for _, b in out), min(b[1] for _, b in out)
    right, bottom = max(b[2] for _, b in out), max(b[3] for _, b in out)
    dx, dy = width // 2 - (right - left) / 2 - left, height // 2 - (bottom - top) / 2 - top
    return [(k, (b[0] + dx, b[1] + dy, b[2] - b[0], b[3] - b[1])) for k, b in out]


def _even(width, height, boxes, across, rot, whole, big_kind) -> list:
    """Both at the same size; with big_kind (Hybrid), a big copy of that one beside them."""
    left, top = min(b[0] for b in boxes), min(b[1] for b in boxes)
    right, bottom = max(b[2] for b in boxes), max(b[3] for b in boxes)
    w, h = right - left, bottom - top
    copy = 0 if big_kind is None else (w if across else h) * 4 / 3
    scale = whole(min(width / (w + (0 if across else copy)), height / (h + (copy if across else 0))))
    out = [(k, [v * scale for v in b]) for k, b in enumerate(boxes)]
    if big_kind is not None:
        move, axis = scale * copy * (-1 if rot > 1 else 1), 1 if across else 0
        for _, b in out:
            b[axis] += move
            b[axis + 2] += move
        m = scale * copy / (h if across else w)
        bw, bh = (192 * m, 256 * m) if rot % 2 else (256 * m, 192 * m)
        x = scale * left if rot in (0, 3) else scale * right - bw
        y = scale * top if rot in (0, 1) else scale * bottom - bh
        out.append((big_kind, [x, y, x + bw, y + bh]))
    return out


def _one_big(width, height, boxes, across, whole, big) -> list:
    """One as big as it goes, the other in what's left."""
    def size(b):
        return (max(b[2], -b[0]) if across else b[2] - b[0], b[3] - b[1] if across else max(b[3], -b[1]))
    (bw, bh), (sw, sh) = size(boxes[big]), size(boxes[1 - big])
    large, small = whole(min(width / bw, height / bh)), 1.0
    if across:
        if width - bw * large < sw:
            large = min((width - sw) / bw, height / bh)
        else:
            small = min((width - bw * large) / sw, height / sh)
    elif height - bh * large < sh:
        large = min(width / bw, (height - sh) / bh)
    else:
        small = min((height - bh * large) / sh, width / sw)
    scales = {big: whole(large), 1 - big: whole(small)}
    return [(k, [v * scales[k] for v in b]) for k, b in enumerate(boxes)]


# ---------------- finding it in melonDS ----------------
# Offsets in melonDS 1.1's 64-bit Windows build (Qt 6).

_DATA, _MAIN_WINDOW, _SETTINGS = 0x20, 0x30, 0x44      # in ScreenPanel: Qt's record of it, its window, its settings
_RECT = 0x14                                           # in Qt's record: left, top, right, bottom in the window
_MATRICES, _KINDS, _COUNT, _END = _SETTINGS + 168, _SETTINGS + 240, _SETTINGS + 252, _SETTINGS + 256
_WINDOW_SIZE = 0x1000                                  # more than a MainWindow takes
_BIGGEST, _CHUNK = 64 << 20, 1 << 20                   # heap blocks are smaller than the first
_PATIENCE = 20                                         # looks that make no sense before giving up

_user32 = ctypes.WinDLL("user32")
_user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
_user32.GetDpiForWindow.argtypes = [wintypes.HWND]


@dataclass(frozen=True)
class Drawn:
    """melonDS's drawing area in its window, before display scaling, and the screens in it."""
    x: int
    y: int
    width: int
    height: int
    screens: tuple             # as place() gives them


def _parse(d: bytes):
    """(Settings, the positions beside them) from a ScreenPanel, or None if it can't be one."""
    rot, gap, layout, swap, sizing, integer, top, bottom, auto = struct.unpack_from("<3iB3xiB3x3i", d, _SETTINGS)
    n, = struct.unpack_from("<i", d, _COUNT)
    if not (0 <= rot < 4 and 0 <= gap < 1000 and 0 <= layout < 4 and 0 <= sizing < 6 and top in ASPECTS
            and bottom in ASPECTS and (sizing != AUTO or 0 <= auto < 3) and 1 <= n <= 3):
        return None
    drawn = []
    for i, kind in enumerate(struct.unpack_from(f"<{n}i", d, _KINDS)):
        a, b, c, e, x, y = struct.unpack_from("<6f", d, _MATRICES + 24 * i)
        xs, ys = (x, a * 256 + c * 192 + x), (y, b * 256 + e * 192 + y)
        drawn.append((kind, (min(xs), min(ys), abs(xs[1] - xs[0]), abs(ys[1] - ys[0]))))
    return Settings(layout, sizing, bool(swap), rot, gap, bool(integer), top, bottom, auto), drawn


def _alike(a, b) -> bool:
    return len(a) == len(b) and all(j == k and all(abs(v - w) < 0.6 for v, w in zip(p, q)) for (j, p), (k, q) in zip(a, b))


class ScreenReader:
    """Follows the screens of one melonDS window. Takes a second or two to find them, so make
    it in the background; read() takes no time. Raises RamError if they can't be found."""

    def __init__(self, pid: int, hwnd):
        self.pid, self.hwnd = pid, hwnd
        self._memory = ProcessMemory(pid)
        self._last, self._odd = None, 0
        try:
            self._panel_at = self._find()              # MainWindow::panel, which always has the current one
        except BaseException:
            self.close()
            raise

    def close(self) -> None:
        self._memory.close()

    def read(self) -> Drawn | None:
        """None once they can't be followed any more: melonDS has closed, most likely."""
        at = self._u64(self._panel_at)
        drawn = self._look(at) if at else None
        if drawn:
            self._last, self._odd = drawn, 0
        else:                                          # caught halfway through a change, if it's only a moment
            self._odd += 1
            if self._odd > _PATIENCE:
                return None
        return self._last

    def _u64(self, addr: int) -> int:
        d = self._memory.raw(addr, 8)
        return struct.unpack("<Q", d)[0] if len(d) == 8 else 0

    def _look(self, at: int) -> Drawn | None:
        """What the ScreenPanel at this address says, if there is one and it adds up."""
        d = self._memory.raw(at, _END)
        found = _parse(d) if len(d) == _END else None
        if not found:
            return None
        rect = self._memory.raw(struct.unpack_from("<Q", d, _DATA)[0] + _RECT, 16)
        if len(rect) < 16:
            return None
        left, top, right, bottom = struct.unpack("<4i", rect)
        w, h = right - left + 1, bottom - top + 1
        if not (0 <= left < 1000 and 0 <= top < 1000 and 50 < w < 20000 and 50 < h < 20000):
            return None
        settings, drawn = found
        return Drawn(left, top, w, h, tuple(drawn)) if _alike(drawn, place(w, h, settings)) else None

    def _chunks(self):
        for start, size, _ in self._memory.regions():
            for off in range(0, size if size <= _BIGGEST else 0, _CHUNK):
                yield start + off, self._memory.raw(start + off, min(_CHUNK + 16, size - off))

    def _find(self) -> int:
        """Qt keeps a record of where each widget is in its window. The screens fill the window up
        to its bottom right corner, so: records ending there, the widgets they belong to, and of
        those the one that's a ScreenPanel and that its window calls its panel."""
        client = wintypes.RECT()
        _user32.GetClientRect(self.hwnd, ctypes.byref(client))
        dpr = _user32.GetDpiForWindow(self.hwnd) / 96
        if not client.right or not dpr:
            raise RamError("melonDS's window can't be measured.")
        ends = [struct.pack("<2i", w - 1, h - 1) for w in {int(client.right / dpr), round(client.right / dpr)}
                for h in {int(client.bottom / dpr), round(client.bottom / dpr)}]
        records = {start + i - 8 - _RECT for start, data in self._chunks() for end in ends
                   for i in _places(data, end) if i >= 8 and data[i - 8:i - 4] == bytes(4)}
        for start, data in self._chunks():
            for record in records.intersection(memoryview(data[:len(data) & ~7]).cast("Q")):
                for i in _places(data, struct.pack("<Q", record)):
                    slot = self._slot(start + i - _DATA)
                    if slot:
                        return slot
        raise RamError("melonDS's screens weren't found.")

    def _slot(self, at: int) -> int:
        """Where MainWindow keeps its pointer to this ScreenPanel, if it's one that's in use."""
        if not self._look(at):
            return 0
        window = self._u64(at + _MAIN_WINDOW)
        i = self._memory.raw(window, _WINDOW_SIZE).find(struct.pack("<Q", at)) if window else -1
        return window + i if i >= 0 else 0


def _places(data: bytes, what: bytes):
    i = data.find(what)
    while i >= 0:
        yield i
        i = data.find(what, i + 1)
