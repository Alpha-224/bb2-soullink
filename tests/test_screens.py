"""Where melonDS draws the screens, and where the battle panel goes around them."""
import itertools
import os
import struct
import unittest
from dataclasses import replace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication

from bb2soullink import panel, screens, ui_kit
from bb2soullink.screens import (AUTO, BIG_BOTTOM, BIG_TOP, BOTTOM_ONLY, EVEN, HORIZONTAL, HYBRID, NATURAL, TOP_ONLY,
                                 VERTICAL, Settings, place)

TOP, BOTTOM = 0, 1
# Read out of melonDS 1.1 itself, with a drawing area 1533 wide and 759 high, or 768 for Hybrid on
# its side, which melonDS doesn't let get any smaller
MEASURED = (
    (Settings(HORIZONTAL, BIG_TOP), [(TOP, (0, 0, 1012, 759)), (BOTTOM, (1012, 184, 521, 391))]),
    (Settings(HORIZONTAL, BIG_BOTTOM), [(TOP, (0, 184, 521, 391)), (BOTTOM, (520, 0, 1012, 759))]),
    (Settings(HYBRID), [(TOP, (1019, 0, 506, 380)), (BOTTOM, (1019, 379, 506, 380)), (TOP, (7, 0, 1012, 759))]),
    (Settings(HYBRID, swap=True), [(TOP, (1019, 0, 506, 380)), (BOTTOM, (1019, 379, 506, 380)), (BOTTOM, (7, 0, 1012, 759))]),
    (Settings(HYBRID, rotation=1), [(TOP, (766, 512, 192, 256)), (BOTTOM, (574, 512, 192, 256)), (TOP, (574, 0, 384, 512))]),
    (Settings(HYBRID, rotation=2, swap=True),
     [(TOP, (7, 379, 506, 380)), (BOTTOM, (7, 0, 506, 380)), (BOTTOM, (513, 0, 1012, 759))]),
    (Settings(HYBRID, rotation=3), [(TOP, (574, 0, 192, 256)), (BOTTOM, (766, 0, 192, 256)), (TOP, (574, 256, 384, 512))]),
    (Settings(NATURAL, BIG_BOTTOM, rotation=1, gap=64), [(TOP, (861, 0, 569, 759)), (BOTTOM, (102, 0, 569, 759))]),
    (Settings(VERTICAL, BIG_BOTTOM, rotation=2, gap=90), [(TOP, (638, 566, 256, 192)), (BOTTOM, (484, 0, 564, 423))]),
    (Settings(HORIZONTAL, EVEN, rotation=3, swap=True), [(TOP, (766, 0, 569, 759)), (BOTTOM, (197, 0, 569, 759))]),
    (Settings(NATURAL, AUTO, aspect_bottom=3, auto=BIG_TOP), [(TOP, (388, 0, 756, 567)), (BOTTOM, (572, 566, 388, 192))]),
    (Settings(NATURAL, BIG_TOP, integer=True, aspect_top=1), [(TOP, (425, 91, 683, 384)), (BOTTOM, (638, 475, 256, 192))]),
    (Settings(HORIZONTAL, TOP_ONLY, integer=True, aspect_top=2), [(TOP, (94, 91, 1344, 576))]),
)


def boxes(size, settings):
    return tuple(place(*size, settings))


def overlap(a, b, slack=0.6):
    return (a[0] < b[0] + b[2] - slack and b[0] < a[0] + a[2] - slack
            and a[1] < b[1] + b[3] - slack and b[1] < a[1] + a[3] - slack)


class Place(unittest.TestCase):
    def test_the_same_as_melonds(self):
        for settings, want in MEASURED:
            got = place(1533, 768 if settings.layout == HYBRID and settings.rotation % 2 else 759, settings)
            self.assertEqual([k for k, _ in got], [k for k, _ in want], settings)
            for (_, a), (_, b) in zip(got, want):
                for x, y in zip(a, b):
                    self.assertLess(abs(x - y), 1.1, (settings, a, b))


class FakeMemory:
    """One ScreenPanel, its Qt record and its window, in a pretend melonDS."""
    PANEL, OTHER, RECORD, WINDOW = 0x5000, 0x5800, 0x7000, 0x9000

    def __init__(self, settings):
        self.data = bytearray(0xB000)
        self.reads = 0
        self.put("<Q", self.WINDOW + 0xD0, self.PANEL)
        self.draw(self.PANEL, settings)

    def put(self, fmt, at, *values):
        struct.pack_into(fmt, self.data, at, *values)

    def draw(self, at, s, size=(1533, 759)):
        self.put("<Q", at + screens._DATA, self.RECORD)
        self.put("<Q", at + screens._MAIN_WINDOW, self.WINDOW)
        self.put("<4i", self.RECORD + screens._RECT, 0, 25, size[0] - 1, size[1] + 24)
        self.put("<3iB3xiB3x3i", at + screens._SETTINGS, s.rotation, s.gap, s.layout, s.swap, s.sizing, s.integer,
                 s.aspect_top, s.aspect_bottom, s.auto)
        drawn = place(*size, s)
        for i, (kind, (x, y, w, h)) in enumerate(drawn):       # not rotated, so the matrix is only a scale and a move
            self.put("<6f", at + screens._MATRICES + 24 * i, w / 256, 0, 0, h / 192, x, y)
            self.put("<i", at + screens._KINDS + 4 * i, kind)
        self.put("<i", at + screens._COUNT, len(drawn))

    def raw(self, addr, n):
        return bytes(self.data[addr:addr + n]) if 0 <= addr <= len(self.data) - n else b""

    def regions(self):
        yield 0, len(self.data), 0

    def close(self):
        pass


def reader(memory):
    r = screens.ScreenReader.__new__(screens.ScreenReader)
    r.pid = r.hwnd = 1
    r._memory, r._last, r._odd = memory, None, 0
    r._panel_at = memory.WINDOW + 0xD0
    return r


class Reader(unittest.TestCase):
    def test_follows_a_swap(self):
        m = FakeMemory(Settings(HORIZONTAL, BIG_TOP))
        r = reader(m)
        d = r.read()
        self.assertEqual((d.x, d.y, d.width, d.height), (0, 25, 1533, 759))
        self.assertGreater(d.screens[TOP][1][2], d.screens[BOTTOM][1][2])
        m.draw(m.PANEL, Settings(HORIZONTAL, BIG_BOTTOM))
        d = r.read()
        self.assertLess(d.screens[TOP][1][2], d.screens[BOTTOM][1][2])

    def test_goes_along_when_melonds_makes_a_new_panel(self):
        """Switching the renderer does that. The old one's bytes can still be there."""
        m = FakeMemory(Settings(HORIZONTAL, BIG_TOP))
        r = reader(m)
        r.read()
        m.draw(m.OTHER, Settings(NATURAL, EVEN))
        m.put("<Q", m.WINDOW + 0xD0, m.OTHER)
        self.assertEqual(len({b[2] for _, b in r.read().screens}), 1)

    def test_a_moment_of_nonsense_changes_nothing(self):
        m = FakeMemory(Settings(HORIZONTAL, BIG_TOP))
        r = reader(m)
        good = r.read()
        m.put("<f", m.PANEL + screens._MATRICES, 99.0)
        self.assertEqual(r.read(), good)
        for _ in range(screens._PATIENCE):
            last = r.read()
        self.assertIsNone(last)                  # but it doesn't trust old positions forever

    def test_gone_when_melonds_closes(self):
        m = FakeMemory(Settings())
        r = reader(m)
        r.read()
        m.data = bytearray()
        self.assertIsNone([r.read() for _ in range(screens._PATIENCE + 1)][-1])

    def test_only_the_panel_its_window_uses(self):
        m = FakeMemory(Settings())
        r = reader(m)
        self.assertEqual(r._slot(m.PANEL), m.WINDOW + 0xD0)
        m.draw(m.OTHER, Settings())
        self.assertEqual(r._slot(m.OTHER), 0)

    def test_random_bytes_are_not_a_panel(self):
        m = FakeMemory(Settings())
        r = reader(m)
        for at in range(0, 0x4000, 8):
            self.assertIsNone(r._look(at))
        m.data[m.PANEL + screens._SETTINGS:m.PANEL + screens._END] = b"\x08" * (screens._END - screens._SETTINGS)
        self.assertIsNone(r._look(m.PANEL))


class Arrange(unittest.TestCase):
    MAXED = (1533, 759)                          # 1920 x 1080 at 125%

    def go(self, settings, moves=15, size=MAXED):
        return panel.arrange(*size, boxes(size, settings), moves)

    def test_never_over_a_screen_in_use(self):
        sizes = (self.MAXED, (1536, 864), (1920, 984), (1920, 1080), (1280, 680), (1000, 580), (700, 460), (300, 600))
        count = 0
        for size, layout, sizing, swap, gap, rot, integer, moves in itertools.product(
                sizes, range(4), (EVEN, BIG_TOP, BIG_BOTTOM, TOP_ONLY, BOTTOM_ONLY), (False, True), (0, 64), range(4),
                (False, True), (2, 15, 25)):
            s = Settings(layout, sizing, swap, rot, gap, integer)
            drawn = boxes(size, s)
            parts = panel.arrange(*size, drawn, moves)
            if not parts:
                continue
            count += 1
            keep = [r for i, (k, r) in enumerate(drawn) if len(drawn) < 3 or i == 2 or k != drawn[2][0]]
            a, b = (r for r, _, _ in parts)
            self.assertFalse(overlap(a, b), s)
            for r in (a, b):
                self.assertFalse(any(overlap(r, k) for k in keep), (size, s, r))
                self.assertTrue(r[0] >= -.01 and r[1] >= -.01 and r[0] + r[2] <= size[0] + .01 and r[1] + r[3] <= size[1] + .01, s)
        self.assertGreater(count, 5000)

    def test_above_and_below_the_small_screen(self):
        for sizing, side in ((BIG_TOP, 1012), (BIG_BOTTOM, 0)):
            (theirs, _, _), (yours, _, _) = self.go(Settings(HORIZONTAL, sizing))
            self.assertAlmostEqual(theirs[0], side, delta=1)
            self.assertAlmostEqual(yours[0], side, delta=1)
            self.assertLess(theirs[1], yours[1])

    def test_a_swap_only_moves_it(self):
        a, b = (self.go(Settings(HORIZONTAL, s)) for s in (BIG_TOP, BIG_BOTTOM))
        self.assertEqual([(scale, draw) for _, scale, draw in a], [(scale, draw) for _, scale, draw in b])

    def test_shapes(self):
        for settings, want in ((Settings(HORIZONTAL, BIG_TOP), (panel.foe_block, panel.you_wide)),
                               (Settings(NATURAL, EVEN), (panel.foe_block, panel.you_tall)),
                               (Settings(HORIZONTAL, EVEN), (panel.foe_strip, panel.you_strip)),
                               (Settings(NATURAL, TOP_ONLY), (panel.foe_block, panel.you_tall))):
            size = (1920, 960) if settings.sizing == EVEN and settings.layout == HORIZONTAL else self.MAXED
            self.assertEqual(tuple(p[2] for p in self.go(settings, size=size)), want, settings)

    def test_hybrid_uses_the_copy_that_is_shown_twice(self):
        for swap in (False, True):
            drawn = boxes((1536, 768), Settings(HYBRID, swap=swap))
            twice = next(r for k, r in drawn[:2] if k == drawn[2][0])
            for r, _, _ in panel.arrange(1536, 768, drawn, 15):
                self.assertTrue(overlap(r, twice))

    def test_room_for_eight_moves_wherever_it_fits(self):
        """Rounding to whole pixels mustn't cost it a row or a column."""
        app = QApplication.instance() or QApplication([])
        ui_kit.load_fonts()
        s = panel.example_scene()
        s = replace(s, m=replace(s.m, could_have=s.m.could_have[:6]))
        drawn = 0
        for layout, sizing in ((HYBRID, EVEN), (HORIZONTAL, BIG_TOP), (NATURAL, EVEN), (HORIZONTAL, EVEN)):
            for w in range(1000, 1960, 61):
                for dpr in (1, 1.25, 1.5):
                    size = w, round(w * .5)
                    parts = panel.arrange(*size, boxes(size, Settings(layout, sizing)), 8)
                    for (x, y, pw, ph), scale, draw in parts[:1]:
                        px = round((x + pw) * dpr) - round(x * dpr), round((y + ph) * dpr) - round(y * dpr)
                        _, hits = panel.render(draw, scale, px, dpr, s)
                        self.assertIn("could know this move", hits[-1][3], (layout, sizing, size, dpr))
                        drawn += 1
        for dpr in (1, 1.25, 1.5, 1.75):
            (r, scale, draw), _ = panel.column(8, 900)
            _, hits = panel.render(draw, scale, (round(r[2] * dpr), round(r[3] * dpr)), dpr, s)
            self.assertIn("could know this move", hits[-1][3], dpr)
        self.assertGreater(drawn, 100)

    def test_no_room(self):
        self.assertEqual(self.go(Settings(NATURAL, EVEN), size=(256, 384)), ())
        self.assertEqual(self.go(Settings(HORIZONTAL, BIG_TOP), size=(520, 220)), ())

    def test_the_column_beside_it(self):
        for moves, room in ((1, 1000), (15, 1000), (25, 560)):
            (a, _, _), (b, _, _) = panel.column(moves, room)
            self.assertEqual((a[2], b[2], a[3]), (panel.COLUMN, panel.COLUMN, b[1]))
            self.assertLessEqual(a[3] + b[3], room)


if __name__ == "__main__":
    unittest.main()
