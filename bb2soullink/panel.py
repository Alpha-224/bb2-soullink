"""The battle panel: what the opponent's moves could do to you, what yours would do to it,
and both sides' stat boosts.

It's two sections, theirs and yours, that sit in the black areas around the DS screens.
arrange() picks where they go and in which shape, for any layout melonDS can draw;
column() stacks them for beside the window when there's no room inside. Each section is a
small window that never takes the keyboard. The look is Black 2's: slanted header tabs,
the Fight menu's notched buttons, the white summary box.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

from PySide6.QtCore import QEvent, QObject, QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QToolTip, QWidget

from . import battle, scout, ui_kit
from .estimate import ABOVE, BELOW
from .matchup import STAT_NAMES, Line, Matchup, StatLine
from .romdata import TYPES
from .screens import BIG_TOP, HORIZONTAL, Settings, place
from .ui_kit import (ALIGN_CENTER, ALIGN_LEFT, ALIGN_RIGHT, BAR, BAR_EDGE, FRAME, GRID, HP_YELLOW, INK, INK_SHADOW,
                     LABEL_BLUE, NAVY, OPT_BG, OPT_EDGE, OPT_OFF, OPT_SEP, PAPER, RED, SHADOW, SOFT, WHITE, draw_glyph,
                     num_text, shadow_text, slant_poly)

# type -> (edge, fill), after the colours of the game's type labels
TYPE_COLORS = dict(zip(TYPES, (
    ("#a8a878", "#5f5f40"), ("#d8453c", "#7d1a16"), ("#a08ef0", "#4f4490"), ("#b85ab4", "#642463"),
    ("#d8b860", "#7a642c"), ("#c0aa48", "#6b5e1e"), ("#a8bc28", "#5c6810"), ("#8c70b4", "#47355e"),
    ("#a0a0bc", "#55556e"), ("#f08838", "#8f4512"), ("#6c98f4", "#33559e"), ("#74c84c", "#3a6f22"),
    ("#ecc62c", "#7d6608"), ("#fa6494", "#a8284f"), ("#80d0d0", "#3d7a78"), ("#8050fc", "#421da0"),
    ("#8c705c", "#43332a"), ("#e094b8", "#8a4768"))))
UP, DOWN, NO_CHANGE = "#d0302a", LABEL_BLUE, "#8a93a3"
KO_GREEN = "#b4ff9e"                       # readable on every type's colour


@dataclass(frozen=True)
class Scene:
    """Everything the panel shows."""
    foes: tuple                # names of the opponent's Pokemon to choose from
    foe_at: int                # the one it's about
    mine: tuple
    mine_at: int
    can_step: bool             # there are more of yours to step to
    m: Matchup

    @property
    def moves(self) -> tuple:
        return self.m.used + self.m.could_have


# ---------------- drawing ----------------
# Sizes are at scale 1. A section is painted straight at its final size, so it stays sharp.
# `hits` collects (rectangle, "foe" / "mine" / "", which one, tooltip) for the mouse.

PAD, HEAD, ROW, COL = 8, 25, 21, 232
TOP = HEAD + 5                             # where a section's contents start


def _font(px: int) -> QFont:
    """The launcher's font without hinting, which leaves gaps between letters at in-between sizes."""
    f = ui_kit.pfont(px)
    f.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    return f


def _elide(p: QPainter, text: str, width: float) -> str:
    return p.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, max(0, int(width)))


def _tab(p, x, y, text, lit, arrow, widest) -> int:
    """A slanted name tab; returns its width."""
    p.setFont(_font(14))
    text = _elide(p, text, widest - 30 - 11 * arrow)
    wide = p.fontMetrics().horizontalAdvance(text)
    w = wide + 30 + 11 * arrow
    p.save()
    p.translate(x, y)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QPen(QColor(BAR_EDGE if lit else "#46597a"), 2))
    p.setBrush(QColor(BAR if lit else "#182133"))
    p.drawPolygon(slant_poly(w, 22))
    shadow_text(p, QRect(0, 0, w - 1 - 11 * arrow, 21), ALIGN_CENTER, text, WHITE if lit else OPT_OFF)
    if arrow:
        draw_glyph(p, "right", 15 + wide + 6, 6, 1.3, BAR_EDGE, SHADOW, True)
    p.restore()
    return w


def _tabs(p, hits, scene: Scene, who: str, x, y, right, down=False) -> int:
    """The names of one side, the chosen one lit. Side by side, or one under the other if
    `down`. Returns where the next thing goes."""
    names, at = (scene.foes, scene.foe_at) if who == "foe" else (scene.mine, scene.mine_at)
    widest = right - x if down else (right - x) // max(1, len(names))
    for i, name in enumerate(names):
        lit = i == at
        step = who == "mine" and lit and scene.can_step
        w = _tab(p, x, y, name, lit, step, widest)
        if step or not lit:
            hits.append((QRect(x, y, w, 22), who, i,
                         "Click for the next Pokémon in your party." if step else f"Click to switch to {name}."))
        x, y = (x, y + 26) if down else (x + w - 2, y)
    return y if down else x


def _heading(p, hits, scene, who, w, note, known="") -> None:
    x = _tabs(p, hits, scene, who, PAD, 5, w - PAD)
    room = w - PAD - x
    p.setFont(_font(13))
    wide = 0
    if note and p.fontMetrics().horizontalAdvance(note) + 8 <= room:
        wide = num_text(p, QRect(x, 5, room, 22), ALIGN_RIGHT, note, SOFT) + 12
    if known and room - wide > 50:
        shadow_text(p, QRect(x + 10, 5, room, 22), ALIGN_LEFT, _elide(p, known, room - wide - 10), WHITE)
        hits.append((QRect(x + 10, 5, room - wide - 10, 22), "", 0, known))


def _seen(m: Matchup) -> str:
    return f"{len(m.used)} of 4 seen" if m.used else ""


def _known(m: Matchup) -> str:
    """Its ability and item, once the game has shown them."""
    return ", ".join(x for x in (m.ability, m.item + ("" if m.item_held else " (gone)") if m.item else "") if x)


def _damage_color(ln: Line) -> str:
    if ln.ko in ("KO", "may KO"):
        return RED if ln.ko == "KO" else HP_YELLOW
    return SOFT if ln.text in ("status", "varies", "no effect") else WHITE


def _notched(p, x, y, w, h, k, edge, fill) -> None:
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QPen(QColor(edge), 2))
    p.setBrush(QColor(fill))
    p.drawPolygon(QPolygonF([QPointF(x + a, y + b) for a, b in (
        (k, 1), (w - k, 1), (w - 1, k), (w - 1, h - k), (w - k, h - 1), (k, h - 1), (1, h - k), (1, k))]))
    p.restore()


def _type_label(p, x, y, type_: str) -> int:
    """Returns where the next thing goes."""
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
    p.fillRect(QRect(x, y, 58, 15), QColor(SHADOW))
    p.fillRect(QRect(x + 1, y + 1, 56, 13), QColor(TYPE_COLORS[type_][1]))
    p.setFont(_font(11))
    shadow_text(p, QRect(x, y, 58, 14), ALIGN_CENTER, type_.upper(), WHITE)
    p.restore()
    return x + 64


def _move_row(p, hits, x, y, w, ln: Line, used: bool) -> None:
    """Moves it has used are filled in like the Fight menu's; the rest have a type label."""
    edge, fill = TYPE_COLORS[TYPES[ln.type]]
    if used:
        _notched(p, x + 1, y, w - 2, ROW - 1, 4, edge, fill)
        left, tip = x + 10, f"{TYPES[ln.type]}. It has used this move."
    else:
        p.fillRect(QRect(x + 4, y + ROW - 1, w - 8, 1), QColor(OPT_SEP))
        left = _type_label(p, x + 4, y + 2, TYPES[ln.type])
        tip = ("One of the four newest moves it knows at this level, so it probably has it." if ln.likely
               else "It could know this move at its level.")
    hits.append((QRect(x, y, w, ROW), "", 0, tip))
    p.setFont(_font(14))
    fm, side = p.fontMetrics(), 52 if len(ln.text) < 7 else 74
    name = _elide(p, ln.name, x + w - left - side - 16 * ln.likely)
    shadow_text(p, QRect(left, y, w, ROW - 1), ALIGN_LEFT, name, WHITE if used or ln.likely else SOFT)
    if ln.likely:
        draw_glyph(p, "star", left + 5 + fm.horizontalAdvance(name), y + 4, 1.5, HP_YELLOW, SHADOW, True)
    p.setFont(_font(13))
    num_text(p, QRect(x, y, w - 9, ROW - 1), ALIGN_RIGHT, ln.text, _damage_color(ln))
    if w > 380 and ln.ko:
        num_text(p, QRect(x, y, w - 90, ROW - 1), ALIGN_RIGHT, ln.ko, _damage_color(ln) if "KO" in ln.ko else SOFT)


def _move_list(p, hits, x, y, w, h, scene: Scene) -> None:
    moves, used = scene.moves, len(scene.m.used)
    rows = max(1, (h - 6) // ROW)
    cols = min(max(1, w // COL), max(-(-len(moves) // rows), 1 if len(moves) <= 4 else 2))
    p.save()
    p.setPen(QPen(QColor(OPT_EDGE), 2))
    p.setBrush(QColor(OPT_BG))
    p.drawRect(QRectF(x + 1, y + 1, w - 2, h - 2))
    p.restore()
    room, cw = cols * rows, (w - 4) // cols
    shown = moves if len(moves) <= room else moves[:room - 1]
    if cols > 1:                           # as even as it comes out, but no shorter than four
        rows = min(rows, max(4, -(-len(shown) // cols)))
    for i, ln in enumerate(shown):
        _move_row(p, hits, x + 2 + i // rows * cw, y + 3 + i % rows * ROW, cw, ln, i < used)
    rest = moves[len(shown):]
    if rest:
        r = QRect(x + 2 + (cols - 1) * cw, y + 3 + (rows - 1) * ROW, cw - 9, ROW - 1)
        p.setFont(_font(13))
        num_text(p, r, ALIGN_RIGHT, f"+{len(rest)} more", SOFT)
        hits.append((r, "", 0, ", ".join(f"{ln.name} ({ln.text})" for ln in rest)))


def _tile(p, hits, x, y, w, h, ln: Line | None) -> None:
    """One of your moves, as in the Fight menu."""
    edge, fill = TYPE_COLORS[TYPES[ln.type]] if ln else ("#3a4a60", "#141b26")
    _notched(p, x, y, w, h, 7, edge, fill)
    p.setFont(_font(15))
    if ln is None:
        shadow_text(p, QRect(x, y, w, h), ALIGN_CENTER, "-----", OPT_OFF)
        return
    pp = f", {ln.pp[0]}/{ln.pp[1]} PP" if ln.pp else ""
    hits.append((QRect(x, y, w, h), "", 0, f"{ln.name}: {TYPES[ln.type]}{pp}"))
    top = y + (h - 42) // 2
    shadow_text(p, QRect(x + 9, top + 3, w - 16, 19), ALIGN_LEFT, _elide(p, ln.name, w - 16), WHITE)
    p.setFont(_font(13))
    wide = num_text(p, QRect(x + 9, top + 21, w - 16, 17), ALIGN_LEFT, ln.text, WHITE)
    if wide + p.fontMetrics().horizontalAdvance(ln.ko) <= w - 26:      # else the damage matters more
        num_text(p, QRect(x + 9, top + 21, w - 18, 17), ALIGN_RIGHT, ln.ko,
                 KO_GREEN if ln.ko == "KO" else HP_YELLOW if ln.ko == "may KO" else SOFT)


def _tiles(p, hits, x, y, w, h, moves, cols) -> None:
    rows, gap = 4 // cols, 5
    tw, th = (w - gap * (cols - 1)) // cols, (h - gap * (rows - 1)) // rows
    for i, ln in enumerate((moves + (None,) * 4)[:4]):
        _tile(p, hits, x + i % cols * (tw + gap), y + i // cols * (th + gap), tw, th, ln)


def _boost(p, r: QRect, n: int, verdict: str = "") -> None:
    p.setFont(_font(14))
    text = f"{n:+d}".replace("-", "–") if n else "–"
    wide = num_text(p, r, ALIGN_CENTER, text, UP if n > 0 else DOWN if n < 0 else NO_CHANGE, INK_SHADOW)
    if verdict in (ABOVE, BELOW):
        draw_glyph(p, "up" if verdict == ABOVE else "down", r.x() + (r.width() + wide) / 2 + 5,
                   r.y() + (r.height() - 6) / 2, 1.5, UP if verdict == ABOVE else DOWN, None, True)


def _stat_tip(s: StatLine, hint: str) -> str:
    name = s.name.title().replace("Sp. Atk", "Special Attack").replace("Sp. Def", "Special Defense")
    if not s.known:
        return f"Nothing has shown its {name} yet."
    if s.verdict in (ABOVE, BELOW):
        return f"Its {name} is about {s.value}, {s.verdict} usual. {hint}".strip()
    return f"Nothing unusual about its {name} so far."


def _stat_table(p, hits, x, y, w, h, scene: Scene, flat=False) -> None:
    """Both sides' boosts. An arrow marks a stat that isn't what its species should have."""
    m = scene.m
    lines = [(s.name, m.foe.stages[i], m.mine.stages[i], s) for i, s in enumerate(m.stats)]
    lines += [(name, m.foe.stages[i], m.mine.stages[i], None) for i, name in ((5, "ACCURACY"), (6, "EVASION"))
              if m.foe.stages[i] or m.mine.stages[i]]
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QPen(QColor(FRAME), 3))
    p.setBrush(QColor(PAPER))
    p.drawRoundedRect(QRectF(x + 1.5, y + 1.5, w - 3, h - 3), 4, 4)
    p.restore()
    x, y, w, h = x + 8, y + 5, w - 16, h - 10
    label, n = (40, len(lines)) if flat else (70, 2)
    cw, rh = (w - label) / n, h / (3 if flat else len(lines) + 1)
    small = _font(14 if len(lines) == 5 else 13)

    def cell(col, row, width=cw) -> QRect:
        left = x + label + col * cw if col >= 0 else x
        return QRect(round(left), round(y + row * rh), round(width), round(rh))
    for r, name in enumerate(("Foe", "You")):
        p.setFont(_font(14))
        shadow_text(p, cell(-1, r + 1, label) if flat else cell(r, 0), ALIGN_LEFT if flat else ALIGN_CENTER, name, INK,
                    INK_SHADOW)
    for i, (name, theirs, yours, s) in enumerate(lines):
        if not flat:
            p.fillRect(QRect(x, round(y + (i + 1) * rh), w, 1), QColor("#dde3ec"))
        p.setFont(_font(13) if flat else small)
        shadow_text(p, cell(i, 0) if flat else cell(-1, i + 1, label), ALIGN_CENTER if flat else ALIGN_LEFT, name,
                    LABEL_BLUE, INK_SHADOW)
        spots = [cell(i, 1), cell(i, 2)] if flat else [cell(0, i + 1), cell(1, i + 1)]
        _boost(p, spots[0], theirs, s.verdict if s and s.known else "")
        _boost(p, spots[1], yours)
        if s:
            hits.append((spots[0], "", 0, _stat_tip(s, m.hint)))


# ---- the sections, in each shape ----

def foe_block(p, hits, w, h, scene) -> None:
    _heading(p, hits, scene, "foe", w, _seen(scene.m), _known(scene.m))
    n = len(scene.moves)
    cols = max(1, (w - 2 * PAD) // COL) if n > 4 else 1
    _move_list(p, hits, PAD, TOP, w - 2 * PAD, min(h - TOP - PAD, max(4, -(-n // cols)) * ROW + 6), scene)


def foe_strip(p, hits, w, h, scene) -> None:
    notes = [(t, c) for t, c in ((_known(scene.m), WHITE), (_seen(scene.m), SOFT)) if t and len(scene.foes) == 1]
    y = max(3, (h - 26 * len(scene.foes) - 17 * len(notes)) // 2)
    y = _tabs(p, hits, scene, "foe", PAD, y, 152, down=True)
    p.setFont(_font(13))
    for i, (text, color) in enumerate(notes):
        num_text(p, QRect(PAD + 4, y - 1 + i * 17, 140, 17), ALIGN_LEFT, _elide(p, text, 138), color)
        hits.append((QRect(PAD + 4, y - 1 + i * 17, 140, 17), "", 0, text))
    _move_list(p, hits, 156, 5, w - 156 - PAD, h - 10, scene)


def you_wide(p, hits, w, h, scene) -> None:
    _heading(p, hits, scene, "mine", w, scene.m.order)
    body, table = min(h - TOP - PAD, 160), min(210, int(w * .39))
    _tiles(p, hits, PAD, TOP, w - 2 * PAD - table - 6, body, scene.m.yours, 2)
    _stat_table(p, hits, w - PAD - table, TOP, table, body, scene)


def you_tall(p, hits, w, h, scene) -> None:
    _heading(p, hits, scene, "mine", w, scene.m.order)
    room = h - TOP - PAD - 6
    tiles = min(54, max(42, (room - 121) // 2)) * 2 + 5
    _tiles(p, hits, PAD, TOP, w - 2 * PAD, tiles, scene.m.yours, 2)
    _stat_table(p, hits, PAD, TOP + tiles + 6, w - 2 * PAD, min(room - tiles, 134), scene)


def you_strip(p, hits, w, h, scene) -> None:
    note = scene.m.order if len(scene.mine) == 1 else ""
    y = max(3, (h - 26 * len(scene.mine) - 17 * bool(note)) // 2)
    y = _tabs(p, hits, scene, "mine", PAD, y, 152, down=True)
    p.setFont(_font(13))
    shadow_text(p, QRect(PAD + 4, y - 1, 140, 17), ALIGN_LEFT, note, SOFT)
    body, table = min(h - 10, 90), min(460, int((w - 156) * .36))
    y = (h - body) // 2
    _tiles(p, hits, 156, y, w - 156 - PAD - table - 6, body, scene.m.yours, 4)
    _stat_table(p, hits, w - PAD - table, y, table, body, scene, flat=True)


# ---------------- where they go ----------------

SMALLEST, READABLE, LARGEST = 0.70, 0.86, 1.35
SLACK = 2                                  # what rounding to whole pixels can take away
COLUMN = 300                               # how wide it is beside the window
_YOU_TALL = 249


def _foe_height(moves: int, cols: int = 1) -> int:
    return TOP + PAD + 6 + -(-moves // cols) * ROW


def _foe_shapes(moves: int):
    """(smallest width, height, how it's drawn)"""
    for cols in (1, 2, 3):
        yield cols * COL + 2 * PAD, _foe_height(moves, cols), foe_block
    for cols in (3, 4, 5):
        yield 160 + PAD + cols * COL, -(-moves // cols) * ROW + 16, foe_strip


_YOU_SHAPES = ((470, 165, you_wide), (262, _YOU_TALL, you_tall), (1180, 78, you_strip))


def _best(shapes, w, h) -> tuple:
    """(scale, draw) of the shape that comes out biggest in that space."""
    return max(((min(w / (sw + SLACK), h / (sh + SLACK), LARGEST), draw) for sw, sh, draw in shapes), key=lambda x: x[0])


def _overlap(a, b) -> bool:
    return a[0] < b[0] + b[2] - .5 and b[0] < a[0] + a[2] - .5 and a[1] < b[1] + b[3] - .5 and b[1] < a[1] + a[3] - .5


def _spaces(w, h, taken) -> list:
    """The biggest empty rectangles around the screens."""
    xs = sorted({0, w, *(v for r in taken for v in (r[0], r[0] + r[2]))})
    ys = sorted({0, h, *(v for r in taken for v in (r[1], r[1] + r[3]))})
    out = [r for r in ((a, c, b - a, d - c) for a in xs for b in xs for c in ys for d in ys if b - a >= 60 and d - c >= 60)
           if r[0] >= 0 and r[1] >= 0 and r[0] + r[2] <= w and r[1] + r[3] <= h and not any(_overlap(r, t) for t in taken)]

    def inside(p, q):
        return p != q and q[0] <= p[0] and q[1] <= p[1] and q[0] + q[2] >= p[0] + p[2] and q[1] + q[3] >= p[1] + p[3]
    return [r for r in out if not any(inside(r, q) for q in out)]


def _halves(r):
    """Ways to put both sections in one space: one above the other, or side by side."""
    x, y, w, h = r
    for k in (.4, .45, .5, .55, .6):
        if h >= w * .55:
            yield (x, y, w, h * k), (x, y + h * k, w, h * (1 - k))
        else:
            yield (x, y, w * k, h), (x + w * k, y, w * (1 - k), h)


@lru_cache(maxsize=64)
def arrange(width: int, height: int, screens: tuple, moves: int) -> tuple:
    """((rectangle, scale, draw) for theirs, the same for yours) in the black areas around the
    screens (as screens.place() gives them), or () if they don't fit. `moves`: how many there
    are to list. Theirs is always the one higher up, or further left."""
    taken = [r for _, r in screens]
    if len(screens) == 3:                  # Hybrid shows one screen twice, so its small copy can be covered
        taken = [r for i, (kind, r) in enumerate(screens) if i == 2 or kind != screens[2][0]]
    spaces = _spaces(width, height, taken)
    pairs = [(p, q) for p in spaces for q in spaces if (p[1], p[0]) < (q[1], q[0]) and not _overlap(p, q)]
    pairs += [halves for r in spaces for halves in _halves(r)]
    top, chosen, moves = 0, (), max(8, moves)      # room for eight, so it doesn't change size for every Pokemon
    for p, q in pairs:
        theirs, draw = _best(_foe_shapes(moves), *p[2:])
        if theirs < READABLE:              # rather leave out the last few than make it hard to read
            few, draw = _best(_foe_shapes(8), *p[2:])
            theirs = max(theirs, min(READABLE, few))
        yours, draw_mine = _best(_YOU_SHAPES, *q[2:])
        scale = min(theirs, yours)
        if scale > top + .02:
            top, chosen = scale, ((p, scale, draw), (q, scale, draw_mine))
    return chosen if top >= SMALLEST else ()


def column(moves: int, room: int) -> tuple:
    """The same for a column COLUMN wide and at most `room` high."""
    scale = COLUMN / 262
    yours = _YOU_TALL * scale
    theirs = max(_foe_height(4) * scale, min((_foe_height(max(4, moves)) + SLACK) * scale, room - yours))
    return ((0, 0, COLUMN, theirs), scale, foe_block), ((0, theirs, COLUMN, yours), scale, you_tall)


# ---------------- the windows ----------------

def render(draw, scale: float, size: tuple, dpr: float, scene: Scene) -> tuple:
    """(picture, hits) of a section that's `size` screen pixels big. The hits are in units of 1/dpr."""
    art = QPixmap(*size)
    unit = dpr * scale
    art.setDevicePixelRatio(unit)
    w, h, hits = int(size[0] / unit), int(size[1] / unit), []
    p = QPainter(art)
    p.fillRect(QRect(0, 0, w + 2, h + 2), QColor(NAVY))
    p.setPen(QPen(GRID, 0))
    for x in range(0, w + 2, 24):
        p.drawLine(x, 0, x, h + 2)
    for y in range(0, h + 2, 24):
        p.drawLine(0, y, w + 2, y)
    draw(p, hits, w, h, scene)
    p.end()
    return art, [(QRectF(r.x() * scale, r.y() * scale, r.width() * scale, r.height() * scale), who, i, tip)
                 for r, who, i, tip in hits]


class Section(QWidget):
    """One section, as a window that never takes the keyboard."""
    picked = Signal(str, int)              # "foe" or "mine", and which name was clicked

    def __init__(self):
        super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowDoesNotAcceptFocus | Qt.WindowType.NoDropShadowWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_AlwaysShowToolTips)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.setWindowTitle("BB2 Soul Link battle panel")
        self.setMouseTracking(True)
        self._what, self._art, self._hits = None, None, []

    def set(self, *what) -> None:
        """draw, scale, size in screen pixels, dpr, scene"""
        if what != self._what:
            self._what, self._art = what, None
            self.update()

    def paintEvent(self, e):
        if self._what is None:
            return
        if self._art is None:
            self._art, self._hits = render(*self._what)
        dpr = self.devicePixelRatioF()
        QPainter(self).drawPixmap(QRectF(0, 0, self._art.width() / dpr, self._art.height() / dpr), self._art,
                                  QRectF(self._art.rect()))

    def _hit(self, pos):
        return next((h for h in self._hits if h[0].contains(QPointF(pos))), None)

    def event(self, e):
        if e.type() == QEvent.Type.ToolTip:
            hit = self._hit(e.pos())
            if hit:
                QToolTip.showText(e.globalPos(), hit[3], self, hit[0].toAlignedRect())
            else:
                QToolTip.hideText()
            return True
        return super().event(e)

    def mouseMoveEvent(self, e):
        hit = self._hit(e.position())
        self.setCursor(Qt.CursorShape.PointingHandCursor if hit and hit[1] else Qt.CursorShape.ArrowCursor)

    def mousePressEvent(self, e):
        hit = self._hit(e.position())
        if hit and hit[1] and e.button() == Qt.MouseButton.LeftButton:
            self.picked.emit(hit[1], hit[2])


class BattlePanel(QObject):
    """The two windows. The dock decides where they go."""
    picked = Signal(str, int)

    def __init__(self):
        super().__init__()
        self.scene: Scene | None = None
        self.sections = (Section(), Section())
        for s in self.sections:
            s.picked.connect(self.picked)

    def show_battle(self, scene: Scene) -> None:
        self.scene = scene

    def isVisible(self) -> bool:
        return any(s.isVisible() for s in self.sections)

    def hide(self) -> None:
        for s in self.sections:
            s.hide()


# ---------------- to check its looks without a game ----------------

def example_scene() -> Scene:
    ids = {k: {n: i for i, n in enumerate(scout.names(k))} for k in ("species", "moves")}
    t = {n: i for i, n in enumerate(TYPES)}

    def line(name, type_, text, ko="", **kw):
        return Line(ids["moves"][name], name, t[type_], text, ko, **kw)

    foe = scout.FoeMon(12, True, ids["species"]["Lucario"], 42, 31, False, 0, (t["Fighting"], t["Steel"]),
                       (2, 0, 0, 0, 0, 0, 0), None, (), (), None, None, None)
    mine = battle.Mon(0, ids["species"]["Volcarona"], 41, 97, 132, 0, 0, 0, 0, (90,) * 5, (t["Bug"], t["Fire"]), 2,
                      (0, 0, 1, 1, 1, 0, 0), None, (), (), name="Staedtler")
    m = Matchup(foe=foe, mine=mine, ability="", item="Leftovers", item_held=True,
                used=(line("Bone Rush", "Ground", "34–102%", "may KO"), line("Swords Dance", "Normal", "status")),
                could_have=(line("Heal Pulse", "Psychic", "status", likely=True), line("Quick Guard", "Fighting", "status", likely=True),
                            line("Force Palm", "Fighting", "24–29%", "4–5 hits"), line("Metal Claw", "Steel", "21–25%", "4–5 hits"),
                            line("Dark Pulse", "Dark", "19–23%"), line("Quick Attack", "Normal", "17–21%"),
                            line("Feint", "Normal", "13–16%"), line("Counter", "Fighting", "varies"),
                            line("Metal Sound", "Steel", "status"), line("Detect", "Fighting", "status"),
                            line("Foresight", "Normal", "status")),
                yours=(line("Fiery Dance", "Fire", "108–127%", "KO", pp=(9, 10)), line("Bug Buzz", "Bug", "24–29%", "4–5 hits", pp=(10, 10)),
                       line("Giga Drain", "Grass", "20–24%", "5 hits", pp=(8, 10)), line("Quiver Dance", "Bug", "status", pp=(19, 20))),
                stats=(StatLine(STAT_NAMES[0], "118–131", ABOVE, True),
                       *(StatLine(n, "80", "baseline", False) for n in STAT_NAMES[1:])),
                hint="Higher than usual: EVs, nature, or a hidden ability.", order="You're faster")
    return Scene(("Lucario",), 0, ("Staedtler",), 0, True, m)


class Preview(QWidget):
    """The panel around blank DS screens."""

    def __init__(self, scene: Scene | None = None, settings=Settings(HORIZONTAL, BIG_TOP), size=(1536, 768)):
        super().__init__()
        self.scene, self.settings = scene or example_scene(), settings
        self.resize(*size)

    def paintEvent(self, e):
        p, dpr = QPainter(self), self.devicePixelRatioF()
        p.fillRect(self.rect(), QColor("#000000"))
        screens = tuple(place(self.width(), self.height(), self.settings))
        for kind, r in screens:
            p.fillRect(QRectF(*r), QColor("#46505d" if kind else "#5b6675"))
        for r, scale, draw in arrange(self.width(), self.height(), screens, len(self.scene.moves)):
            x, y, right, bottom = (round(v * dpr) for v in (r[0], r[1], r[0] + r[2], r[1] + r[3]))
            art, _ = render(draw, scale, (right - x, bottom - y), dpr, self.scene)
            p.drawPixmap(QRectF(x / dpr, y / dpr, (right - x) / dpr, (bottom - y) / dpr), art, QRectF(art.rect()))
