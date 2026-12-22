"""The launcher's look, taken from Pokémon Black 2's own menus (the Unova style).

Colours, the pixel font, the stylesheet, and the painted pieces every screen is
built from: the grid backdrop, the white message box, slanted header tabs, the
party panels, the notched command buttons and Options-menu rows."""
from __future__ import annotations

import ctypes
import math
import re
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QPointF, QRect, QRectF, QSize, Qt, QThread, Signal
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QIcon, QLinearGradient, QPainter, QPainterPath, QPalette,
                           QPen, QPixmap, QPolygonF)
from PySide6.QtWidgets import (QAbstractButton, QButtonGroup, QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy,
                               QVBoxLayout, QWidget)

FONT_DIR = Path(__file__).with_name("fonts")
FAMILY = "Pixelify Sans"                # OFL, see fonts/OFL.txt

# ---- palette, sampled from Black 2's menus ----
NAVY, GRID = "#161b26", QColor(130, 175, 230, 34)
BAR, BAR_EDGE, PALE = "#22304a", "#8fb8e8", "#bcd6f2"
PAPER, FRAME = "#f8f8f8", "#5f8fd0"
INK, INK_SHADOW, LABEL_BLUE, CODE_BLUE, BAD_INK = "#283040", "#d4d4d4", "#2f5aa8", "#1f4a8a", "#c8302a"
WHITE, SHADOW, SOFT = "#ffffff", "#0b1422", "#cfd8e6"
OPT_BG, OPT_EDGE, OPT_SEP, OPT_LABEL, OPT_OFF, OPT_ON = "#0f1522", "#4a6a96", "#26344c", "#cfe3ff", "#8ea6c8", "#2a7fd0"
GREEN, GREEN_IN, RED, RED_IN = "#58d048", "#1d3324", "#ff5a4e", "#3a1519"
SLOT_TOP, SLOT_BOTTOM, SLOT_EDGE = "#3ab8ee", "#1b6cc2", "#eaf6ff"
FAINT_TOP, FAINT_BOTTOM = "#e8707a", "#a8283a"
EMPTY, EMPTY_EDGE = "#2e2944", "#4d4470"
HP_GREEN, HP_YELLOW, HP_RED, HP_TRACK = "#58e050", "#f8d030", "#f05030", "#203048"
MALE, FEMALE = "#8cc8ff", "#ff9ab4"
OK, BAD, WARN = "#58e050", "#ff7a6e", "#f8d030"        # status words on the dark backdrop

QSS = f"""
QWidget {{ color: {WHITE}; }}
QLabel {{ background: transparent; }}
QToolTip {{ background: {PAPER}; color: {INK}; border: 2px solid {FRAME}; padding: 3px 6px; }}
QFrame#bar {{ background: {BAR}; border: none; border-bottom: 3px solid {BAR_EDGE}; }}
QFrame#box {{ background: {PAPER}; border: 3px solid {FRAME}; border-radius: 5px; }}
QFrame#errbox {{ background: {PAPER}; border: 3px solid #e05048; border-radius: 5px; }}
QFrame#row, QFrame#tag {{ background: {PAPER}; border: 2px solid {FRAME}; border-radius: 3px; }}
QFrame#panel {{ background: {OPT_BG}; border: 2px solid {OPT_EDGE}; border-radius: 3px; }}
QFrame#sep {{ background: {OPT_SEP}; border: none; min-height: 2px; max-height: 2px; }}
QPushButton#key {{ background: {PAPER}; color: {INK}; border: 2px solid {FRAME}; border-radius: 3px;
    padding: 3px 10px; }}
QPushButton#key:hover {{ background: #e3eefc; }}
QPushButton#key:pressed {{ background: #c8dbf5; }}
QPushButton#key:disabled {{ background: #c3cad6; color: #6f798b; border-color: #7f93b3; }}
QPushButton#ch {{ background: transparent; border: 2px solid transparent; color: {OPT_OFF}; padding: 1px 7px; }}
QPushButton#ch:hover {{ color: {WHITE}; }}
QPushButton#ch:checked {{ background: {OPT_ON}; border-color: {SLOT_EDGE}; color: {WHITE}; }}
QLineEdit, QSpinBox {{ background: {PAPER}; color: {CODE_BLUE}; border: 2px solid {FRAME}; border-radius: 3px;
    padding: 3px 8px; selection-background-color: {OPT_ON}; selection-color: {WHITE}; }}
QLineEdit:focus, QSpinBox:focus {{ border-color: {OPT_ON}; }}
QLineEdit:disabled {{ background: #c3cad6; color: #5f697b; }}
QPlainTextEdit {{ background: {OPT_BG}; border: 2px solid {OPT_EDGE}; border-radius: 3px; color: {OPT_OFF};
    font-family: "Cascadia Mono", "Consolas"; font-size: 11px; padding: 4px; }}
QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: {OPT_BG}; width: 10px; margin: 0; border: none; }}
QScrollBar::handle:vertical {{ background: {FRAME}; min-height: 24px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
QMenu {{ background: {PAPER}; color: {INK}; border: 2px solid {FRAME}; padding: 2px; }}
QMenu::item {{ padding: 4px 18px; }}
QMenu::item:selected {{ background: {OPT_ON}; color: {WHITE}; }}
QMenu::item:disabled {{ color: #9aa3b3; }}
QMenu::separator {{ height: 2px; background: #d6deea; margin: 3px 6px; }}
"""


def load_fonts() -> None:
    for f in sorted(FONT_DIR.glob("*.ttf")):
        QFontDatabase.addApplicationFont(str(f))


def stylesheet() -> str:
    return QSS


def pfont(px: int, bold: bool = False) -> QFont:
    f = QFont(FAMILY)
    f.setPixelSize(px)
    f.setWeight(QFont.Weight.DemiBold if bold else QFont.Weight.Normal)
    for tag in ("liga", "clig"):    # its "fi" ligature reads as an "A" ("first" -> "Arst")
        f.setFeature(QFont.Tag(tag), 0)
    return f


# ---------------- pixel glyphs (the font has no ♂ ♀ ▼ ▶ ✓) ----------------

GLYPHS = {
    "male": ["...####", ".....##", "....#.#", ".###...", "#...#..", "#...#..", ".###..."],
    "female": [".###.", "#...#", "#...#", ".###.", "..#..", "#####", "..#.."],
    "down": ["#######", ".#####.", "..###..", "...#..."],
    "right": ["#...", "##..", "###.", "####", "###.", "##..", "#..."],
    "left": ["...#", "..##", ".###", "####", ".###", "..##", "...#"],
    "check": ["......#", ".....##", "#...##.", "##.##..", ".###...", "..#...."],
    "cross": ["#....#", "##..##", ".####.", ".####.", "##..##", "#....#"],
    "dash": ["#####"],
    "star": ["...#...", "..###..", "#######", ".#####.", ".##.##.", "##...##"],
    "up": ["...#...", "..###..", ".#####.", "#######"],
    "H": ["#.#", "#.#", "###", "#.#", "#.#"],
    "P": ["##.", "#.#", "##.", "#..", "#.."],
}

# The font's 5 is easily taken for an 8 or an S, so numbers that matter use these.
DIGITS = {
    "0": [".##.", "#..#", "#..#", "#..#", "#..#", "#..#", ".##."],
    "1": [".#.", "##.", ".#.", ".#.", ".#.", ".#.", "###"],
    "2": [".##.", "#..#", "...#", "..#.", ".#..", "#...", "####"],
    "3": [".##.", "#..#", "...#", ".##.", "...#", "#..#", ".##."],
    "4": ["..##", ".#.#", "#..#", "#..#", "####", "...#", "...#"],
    "5": ["####", "#...", "###.", "...#", "...#", "#..#", ".##."],
    "6": [".##.", "#...", "#...", "###.", "#..#", "#..#", ".##."],
    "7": ["####", "...#", "...#", "..#.", "..#.", ".#..", ".#.."],
    "8": [".##.", "#..#", "#..#", ".##.", "#..#", "#..#", ".##."],
    "9": [".##.", "#..#", "#..#", ".###", "...#", "...#", ".##."],
    "%": ["##..#", "##..#", "...#.", "..#..", ".#...", "#..##", "#..##"],
    "–": ["...", "...", "...", "###", "...", "...", "..."],
    "+": ["...", "...", ".#.", "###", ".#.", "...", "..."],
    "/": ["...#", "...#", "..#.", "..#.", ".#..", ".#..", "#..."],
}
GLYPHS.update(DIGITS)


def _dpr(p: QPainter) -> float:
    return p.device().devicePixelRatioF() if p.device() else 1.0


def _unit(p: QPainter, scale: float, half: bool = False) -> float:
    """A glyph pixel as close to `scale` as whole screen pixels allow, so it stays sharp.
    `half` allows half pixels too: at 100% scaling, whole ones are a big jump."""
    steps, dpr = 2 if half else 1, _dpr(p)
    return max(1, round(scale * dpr * steps) / steps) / dpr


def draw_glyph(p: QPainter, name: str, x: float, y: float, scale: float, color, shadow=None, half=False) -> float:
    """Draws a glyph with its top-left at (x, y); returns its width."""
    u, dpr = _unit(p, scale, half), _dpr(p)
    size = math.ceil(u * dpr - 0.01) / dpr           # with half pixels, neighbours overlap to keep lines even
    at = [math.floor(i * u * dpr + 0.51) / dpr for i in range(16)]
    rows, t = GLYPHS[name], p.deviceTransform()      # a widget can start halfway through a screen pixel
    x, y = (round(x * dpr + t.dx()) - t.dx()) / dpr, (round(y * dpr + t.dy()) - t.dy()) / dpr
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
    p.setPen(Qt.PenStyle.NoPen)
    for col, off in ((shadow, math.floor(u * dpr + 0.01) / dpr), (color, 0)):
        if col is None:
            continue
        p.setBrush(QColor(col))
        for r, row in enumerate(rows):
            for c, ch in enumerate(row):
                if ch == "#":
                    p.drawRect(QRectF(x + at[c] + off, y + at[r] + off, size, size))
    p.restore()
    return len(rows[0]) * u


def shadow_text(p: QPainter, rect, flags: int, text: str, color, shadow=SHADOW, off: int = 1) -> None:
    """Text the way the game draws it: a solid shadow one pixel down and right."""
    if shadow:
        p.setPen(QColor(shadow))
        p.drawText(rect.translated(off, off), flags, text)
    p.setPen(QColor(color))
    p.drawText(rect, flags, text)


def num_text(p: QPainter, rect, flags: int, text: str, color, shadow=SHADOW, scale: float = 1.5) -> float:
    """shadow_text for a line with numbers in it, using DIGITS. Returns how wide it came out."""
    u, fm, dpr = _unit(p, scale, True), p.fontMetrics(), _dpr(p)
    runs = re.findall(r"[0-9%–+/]|[^0-9%–+/]+", text)
    gap = math.ceil(u * dpr - 0.01) / dpr
    widths = [(len(DIGITS[r][0]) - 1) * u + 2 * gap if r in DIGITS else fm.horizontalAdvance(r) for r in runs]
    total = sum(widths) - (gap if runs and runs[-1] in DIGITS else 0)
    x = float(rect.x())
    if flags & Qt.AlignmentFlag.AlignRight.value:
        x += rect.width() - total
    elif flags & Qt.AlignmentFlag.AlignHCenter.value:
        x += (rect.width() - total) / 2
    base = rect.y() + (rect.height() - fm.height()) / 2 + fm.ascent()
    top = round((base - 7 * u) * dpr) / dpr
    for r, w in zip(runs, widths):
        if r in DIGITS:
            draw_glyph(p, r, round(x * dpr) / dpr, top, scale, color, shadow, True)
        else:
            shadow_text(p, QRect(round(x), rect.y(), int(w) + 4, rect.height()), ALIGN_LEFT, r, color, shadow)
        x += w
    return total


def draw_hp_bar(p: QPainter, x: int, y: int, right: int, frac: float) -> None:
    """The yellow HP tag and the bar beside it, ending at `right`."""
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
    p.fillRect(QRect(x, y - 1, 19, 9), QColor("#1b2840"))
    u, dpr = _unit(p, 1.25), _dpr(p)
    tx, ty = (round(v * dpr) / dpr for v in (x + (19 - 7 * u) / 2, y + (7 - 5 * u) / 2))
    draw_glyph(p, "H", tx, ty, 1.25, "#f8e048")
    draw_glyph(p, "P", tx + 4 * u, ty, 1.25, "#f8e048")
    bar = QRect(x + 23, y, max(10, right - x - 23), 7)
    p.fillRect(bar, QColor(SHADOW))
    inner = bar.adjusted(1, 1, -1, -1)
    p.fillRect(inner, QColor(HP_TRACK))
    if frac > 0:
        col = HP_GREEN if frac > 0.5 else HP_YELLOW if frac > 0.2 else HP_RED
        p.fillRect(QRect(inner.x(), inner.y(), max(1, round(inner.width() * frac)), inner.height()), QColor(col))
    p.restore()


def paint_backdrop(w: QWidget, p: QPainter) -> None:
    """The dark blue grid behind every screen."""
    p.fillRect(w.rect(), QColor(NAVY))
    p.setPen(QPen(GRID, 0))
    for x in range(0, w.width(), 24):
        p.drawLine(x, 0, x, w.height())
    for y in range(0, w.height(), 24):
        p.drawLine(0, y, w.width(), y)


def slant_poly(w: float, h: float, inset: float = 1.0) -> QPolygonF:
    """The parallelogram of Black 2's panels and tabs (leaning 14°)."""
    s = h * 0.25
    return QPolygonF([QPointF(s + inset, inset), QPointF(w - inset, inset),
                      QPointF(w - inset - s, h - inset), QPointF(inset, h - inset)])


ALIGN_LEFT = (Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter).value
ALIGN_RIGHT = (Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter).value
ALIGN_CENTER = Qt.AlignmentFlag.AlignCenter.value


# ---------------- simple pieces ----------------

class Text(QLabel):
    """A label with the game's 1px text shadow."""

    def __init__(self, text: str = "", px: int = 15, color=WHITE, shadow=SHADOW, bold: bool = False,
                 wrap: bool = False, select: bool = False, elide: bool = False, offset: int = 1,
                 align=None, rich: bool = False):
        super().__init__(text)
        self.setFont(pfont(px, bold))
        self.setWordWrap(wrap)
        self.setTextFormat(Qt.TextFormat.RichText if rich else Qt.TextFormat.PlainText)
        if align is not None:
            self.setAlignment(align)
        self._off, self._elide = offset, elide
        if elide:
            self.setMinimumWidth(1)
        if select:
            self.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self.setCursor(Qt.CursorShape.IBeamCursor)
        self._shadow = None
        self.set_color(color, shadow)

    def set_color(self, color, shadow=...):
        self._color = QColor(color)
        if shadow is not ...:
            self._shadow = QColor(shadow) if shadow else None
        self.setStyleSheet(f"color: {self._color.name()};")   # used when Qt paints it (selectable/rich)
        m = self._off if self._shadow is not None else 0
        self.setContentsMargins(0, 0, m, m)
        self.update()

    def paintEvent(self, e):
        if (self.textFormat() == Qt.TextFormat.RichText
                or self.textInteractionFlags() & Qt.TextInteractionFlag.TextSelectableByMouse):
            return super().paintEvent(e)
        p = QPainter(self)
        r = self.contentsRect()
        flags = self.alignment().value | (Qt.TextFlag.TextWordWrap.value if self.wordWrap() else 0)
        text = self.text()
        if self._elide and not self.wordWrap():
            text = self.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, r.width())
        shadow_text(p, r, flags, text, self._color, self._shadow, self._off)


class Glyph(QWidget):
    def __init__(self, name: str, scale: float = 2, color=INK, shadow=None):
        super().__init__()
        self.name, self.scale, self.color, self.shadow = name, scale, color, shadow
        rows = GLYPHS[name]
        extra = scale if shadow else 0
        self.setFixedSize(int(len(rows[0]) * scale + extra + 2), int(len(rows) * scale + extra + 2))

    def set_color(self, color):
        self.color = color
        self.update()

    def paintEvent(self, e):
        draw_glyph(QPainter(self), self.name, 0, 0, self.scale, self.color, self.shadow)


def key(text: str, slot=None, tip: str | None = None) -> QPushButton:
    """A small white button, like the touch-screen keys."""
    b = QPushButton(text)
    b.setObjectName("key")
    b.setFont(pfont(14))
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.setFocusPolicy(Qt.FocusPolicy.TabFocus)
    if slot:
        b.clicked.connect(slot)
    if tip:
        b.setToolTip(tip)
    return b


def separator() -> QFrame:
    f = QFrame()
    f.setObjectName("sep")
    return f


def box(name: str = "box", margins=(14, 8, 14, 8), spacing: int = 4):
    """A white box with the blue frame (or #errbox, #row)."""
    f = QFrame()
    f.setObjectName(name)
    lay = QVBoxLayout(f)
    lay.setContentsMargins(*margins)
    lay.setSpacing(spacing)
    return f, lay


def panel(rows) -> QFrame:
    """A dark Options-menu panel: rows with lines between them."""
    f = QFrame()
    f.setObjectName("panel")
    lay = QVBoxLayout(f)
    lay.setContentsMargins(0, 1, 0, 1)
    lay.setSpacing(0)
    for i, r in enumerate(rows):
        if i:
            lay.addWidget(separator())
        lay.addWidget(r)
    return f


def repolish(w: QWidget) -> None:
    w.style().unpolish(w)
    w.style().polish(w)


def set_placeholder_color(edit, color="#8a96aa") -> None:
    pal = edit.palette()
    pal.setColor(QPalette.ColorRole.PlaceholderText, QColor(color))
    edit.setPalette(pal)


class Tab(QWidget):
    """A slanted header tab over a section, as in Black 2's menus."""

    def __init__(self, text: str, px: int = 14):
        super().__init__()
        self.setFont(pfont(px))
        self.setText(text)

    def setText(self, text: str) -> None:
        self._text = text
        fm = self.fontMetrics()
        h = fm.height() + 6
        self.setFixedSize(fm.horizontalAdvance(text) + 26 + int(h * 0.25), h)
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(BAR_EDGE), 2))
        p.setBrush(QColor(BAR))
        p.drawPolygon(slant_poly(self.width(), self.height()))
        shadow_text(p, self.rect().adjusted(0, 0, -1, -1), ALIGN_CENTER, self._text, WHITE)


class Bar(QFrame):
    """The title bar across the top of a screen."""

    def __init__(self, title: str, px: int = 24, height: int = 46, logo: QPixmap | None = None, sub: str = ""):
        super().__init__()
        self.setObjectName("bar")
        self.setFixedHeight(height + 3)
        self.lay = QHBoxLayout(self)
        self.lay.setContentsMargins(14, 0, 14, 0)
        self.lay.setSpacing(12)
        if logo is not None:
            lb = QLabel()
            lb.setPixmap(logo)
            self.lay.addWidget(lb)
        self.title = Text(title, px, bold=True, offset=2)
        self.lay.addWidget(self.title)
        if sub:
            self.lay.addWidget(Text(sub, 15, PALE))
        self.lay.addStretch(1)

    def add(self, w: QWidget) -> None:
        self.lay.addWidget(w, 0, Qt.AlignmentFlag.AlignVCenter)


class Backdrop(QWidget):
    def paintEvent(self, e):
        paint_backdrop(self, QPainter(self))


class MessageBox(QFrame):
    """The white text box along the bottom of the screen, as in the games."""

    def __init__(self, px: int = 17, lines: int = 1):
        super().__init__()
        self.setObjectName("box")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 7, 12, 8)
        lay.setSpacing(10)
        self.text = Text("", px, INK, INK_SHADOW, wrap=True)
        self.text.setMinimumHeight(self.text.fontMetrics().lineSpacing() * lines + 1)
        lay.addWidget(self.text, 1)
        self.arrow = Glyph("down", 1.6, INK)
        lay.addWidget(self.arrow, 0, Qt.AlignmentFlag.AlignBottom)

    def say(self, text: str, warn: bool = False) -> None:
        self.text.setText(text)
        self.text.set_color(BAD_INK if warn else INK)


class HoverTips(QObject):
    """Shows a widget's "hoverTip" property in a message box while the mouse is over it,
    like the Options menu explaining the highlighted line."""

    def __init__(self, show, parent=None):
        super().__init__(parent)
        self.show = show

    def watch(self, w: QWidget, tip: str) -> None:
        w.setProperty("hoverTip", tip)
        w.installEventFilter(self)

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Type.Enter:
            self.show(obj.property("hoverTip") or "")
        elif ev.type() == QEvent.Type.Leave:
            self.show("")
        return False


# ---------------- buttons ----------------

class OctButton(QAbstractButton):
    """The big notched command button (PLAY, RESET RUN)."""
    KINDS = {"go": (GREEN, GREEN_IN, "#28472f", "#132519"),
             "stop": (RED, RED_IN, "#521d23", "#250c0f")}

    def __init__(self, text: str, kind: str = "go", px: int = 28, height: int = 62, slot=None, tip=None):
        super().__init__()
        self.setText(text)
        self.kind = kind
        self.setFont(pfont(px))
        self.setFixedHeight(height)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        if slot:
            self.clicked.connect(slot)
        if tip:
            self.setToolTip(tip)

    def sizeHint(self):
        return QSize(self.fontMetrics().horizontalAdvance(self.text()) + 64, self.height())

    def minimumSizeHint(self):
        return self.sizeHint()

    def paintEvent(self, e):
        edge, inner, hover, down = self.KINDS[self.kind]
        color = WHITE
        if not self.isEnabled():
            edge, inner, color = "#46536a", "#1a2130", "#7d8aa0"
        elif self.isDown():
            inner = down
        elif self.underMouse():
            inner = hover
        w, h = self.width(), self.height()
        k = min(16.0, h * 0.3)
        path = QPainterPath()
        path.addPolygon(QPolygonF([QPointF(k, 0), QPointF(w - k, 0), QPointF(w, h / 2), QPointF(w - k, h),
                                   QPointF(k, h), QPointF(0, h / 2), QPointF(k, 0)]))
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setClipPath(path)
        p.fillPath(path, QColor(inner))
        p.strokePath(path, QPen(QColor(edge), 6))      # half of it lands inside: a 3px edge
        p.setClipping(False)
        r = self.rect().adjusted(0, 0, -2, -2)
        if self.isDown():
            r.translate(1, 1)
        shadow_text(p, r, ALIGN_CENTER, self.text(), color, SHADOW if self.isEnabled() else None, 2)


class ArrowButton(QAbstractButton):
    """◀ / ▶ for stepping through a setting's values."""

    def __init__(self, direction: str):
        super().__init__()
        self.direction = direction
        self.setFixedSize(16, 22)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)

    def paintEvent(self, e):
        p = QPainter(self)
        u = _unit(p, 1.6)
        draw_glyph(p, self.direction, (self.width() - 4 * u) / 2, (self.height() - 7 * u) / 2, 1.6,
                   WHITE if self.underMouse() else OPT_OFF)


class PickPanel(QAbstractButton):
    """A slanted panel that lights up when chosen (the party-panel shape)."""

    def __init__(self, title: str, sub: str):
        super().__init__()
        self.title, self.sub = title, sub
        self.setCheckable(True)
        self.setFixedHeight(62)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        on = self.isChecked()
        if on:
            g = QLinearGradient(0, 0, 0, h)
            g.setColorAt(0, QColor(SLOT_TOP))
            g.setColorAt(1, QColor(SLOT_BOTTOM))
            p.setBrush(g)
            p.setPen(QPen(QColor(SLOT_EDGE), 2))
        else:
            p.setBrush(QColor(BAR))
            p.setPen(QPen(QColor(BAR_EDGE if self.underMouse() else OPT_EDGE), 2))
        p.drawPolygon(slant_poly(w, h))
        s = int(h * 0.25)
        p.setFont(pfont(16))
        shadow_text(p, QRect(s + 8, 6, w - 2 * s - 12, 20), ALIGN_LEFT, self.title, WHITE if on else OPT_LABEL)
        p.setFont(pfont(13))
        shadow_text(p, QRect(s + 2, 28, w - 2 * s - 4, h - 30),
                    (Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop).value | Qt.TextFlag.TextWordWrap.value,
                    self.sub, WHITE if on else OPT_OFF)


# ---------------- Options-menu rows ----------------

class ChoiceRow(QWidget):
    """One line of an Options menu: its name, then its choices with the current one lit."""
    changed = Signal(object)

    def __init__(self, name: str, options, current):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 4, 8, 4)
        lay.setSpacing(3)
        lay.addWidget(Text(name, 15, OPT_LABEL))
        lay.addStretch(1)
        self.group = QButtonGroup(self)
        self.buttons = {}
        for k, text in options:
            b = QPushButton(text)
            b.setObjectName("ch")
            b.setFont(pfont(15))
            b.setCheckable(True)
            b.setChecked(k == current)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            b.clicked.connect(lambda _=False, kk=k: self.changed.emit(kk))
            self.group.addButton(b)
            self.buttons[k] = b
            lay.addWidget(b)

    def set(self, k) -> None:
        if k in self.buttons:
            self.buttons[k].setChecked(True)

    def value(self):
        return next((k for k, b in self.buttons.items() if b.isChecked()), None)


class CycleRow(QWidget):
    """An Options line whose value is stepped with ◀ ▶ (for longer lists)."""
    changed = Signal(int)

    def __init__(self, name: str, names, index: int):
        super().__init__()
        self.names, self.index = list(names), int(index)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 4, 8, 4)
        lay.setSpacing(4)
        lay.addWidget(Text(name, 15, OPT_LABEL))
        lay.addStretch(1)
        left, right = ArrowButton("left"), ArrowButton("right")
        left.clicked.connect(lambda: self._step(-1))
        right.clicked.connect(lambda: self._step(1))
        self.value_text = Text("", 15, WHITE, align=Qt.AlignmentFlag.AlignCenter)
        fm = self.value_text.fontMetrics()
        self.value_text.setFixedWidth(max(fm.horizontalAdvance(n) for n in self.names) + 14)
        lay.addWidget(left)
        lay.addWidget(self.value_text)
        lay.addWidget(right)
        self._show()

    def _step(self, d: int) -> None:
        self.set(self.index + d)
        self.changed.emit(self.index)

    def set(self, index: int) -> None:
        self.index = index % len(self.names)
        self._show()

    def _show(self):
        self.value_text.setText(self.names[self.index])
        self.value_text.set_color(OPT_OFF if self.index == 0 else WHITE)


class ValueRow(QWidget):
    """An Options line that only shows a value (or holds a small widget)."""

    def __init__(self, name: str, value: str = "", widget: QWidget | None = None):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 5, 10, 5)
        lay.setSpacing(8)
        lay.addWidget(Text(name, 15, OPT_LABEL))
        if widget:
            lay.addStretch(1)
        self.value = widget or Text(value, 15, WHITE, elide=True,
                                    align=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        lay.addWidget(self.value, 0 if widget else 1)


# ---------------- the launcher's own pieces ----------------

class Badges(QWidget):
    """Eight badge cases, the earned ones gold."""

    def __init__(self):
        super().__init__()
        self.n = 0
        self.setFixedSize(8 * 15 + 2, 16)

    def set(self, n: int) -> None:
        self.n = n
        self.setToolTip(f"{n} badge{'s' * (n != 1)}")
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        for i in range(8):
            cx, cy, r = 8 + i * 15, 8, 6.5
            poly = QPolygonF([QPointF(cx, cy - r), QPointF(cx + r, cy), QPointF(cx, cy + r), QPointF(cx - r, cy)])
            on = i < self.n
            p.setPen(QPen(QColor("#8a6010" if on else "#9aa8bc"), 2))
            p.setBrush(QColor("#f0c030" if on else "#e8edf4"))
            p.drawPolygon(poly)


class RunTag(QFrame):
    """'RUN No. 003', like the ID number on a Trainer Card."""

    def __init__(self):
        super().__init__()
        self.setObjectName("tag")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(9, 1, 10, 1)
        lay.setSpacing(6)
        lay.addWidget(Text("RUN No.", 13, "#4a5a78", None))
        self.num = Text("", 18, INK, INK_SHADOW)
        lay.addWidget(self.num)

    def set(self, n: int) -> None:
        self.num.setText(f"{n:03d}")


class StepIcon(QWidget):
    """Where a step of a reset is: waiting, under way, done, failed or skipped."""
    COLORS = {"pending": OPT_EDGE, "active": WHITE, "done": OK, "failed": BAD, "skipped": "#5d6b82"}
    GLYPH = {"active": ("right", 2), "done": ("check", 1.8), "failed": ("cross", 2), "skipped": ("dash", 2)}

    def __init__(self):
        super().__init__()
        self.state = "pending"
        self.setFixedSize(20, 20)

    def set_state(self, state: str) -> None:
        self.state = state
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        c = self.COLORS.get(self.state, OPT_EDGE)
        if self.state not in self.GLYPH:
            p.setPen(QPen(QColor(c), 2))
            p.drawRect(QRectF(5, 5, 10, 10))
            return
        name, scale = self.GLYPH[self.state]
        u = _unit(p, scale)
        rows = GLYPHS[name]
        draw_glyph(p, name, (20 - len(rows[0]) * u) / 2, (20 - len(rows) * u) / 2, scale, c, SHADOW)


# ---------------- icon, title bar, misc ----------------

def app_icon_pixmap(size: int = 256) -> QPixmap:
    """A ball split Zekrom-blue over black, with a link through the middle."""
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    s, m = size, size * 0.06
    r = QRect(int(m), int(m), int(s - 2 * m), int(s - 2 * m))
    top = QLinearGradient(0, 0, 0, s / 2)
    top.setColorAt(0, QColor("#4aa8ff"))
    top.setColorAt(1, QColor("#1d5fe0"))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#151a24"))
    p.drawEllipse(r)
    p.setBrush(top)
    p.drawPie(r, 0, 180 * 16)
    band = s * 0.085
    p.setBrush(QColor("#0c0e13"))
    p.drawRect(int(m), int(s / 2 - band / 2), int(s - 2 * m), int(band))
    p.setPen(QPen(QColor("#0c0e13"), s * 0.05))
    p.setBrush(QColor("#f2f5fa"))
    c = s * 0.17
    p.drawEllipse(int(s / 2 - c), int(s / 2 - c), int(2 * c), int(2 * c))
    p.setPen(QPen(QColor("#1d5fe0"), s * 0.035))
    p.setBrush(Qt.BrushStyle.NoBrush)
    c2 = s * 0.075
    p.drawEllipse(int(s / 2 - c2), int(s / 2 - c2), int(2 * c2), int(2 * c2))
    p.end()
    return pm


ICON_FILE = Path(__file__).with_name("app.ico")      # made by tools/make_icon.py
LOGO_FILE = Path(__file__).with_name("icon.png")


def app_icon() -> QIcon:
    if ICON_FILE.exists():
        return QIcon(str(ICON_FILE))
    icon = QIcon()
    for sz in (16, 24, 32, 48, 64, 128, 256):
        icon.addPixmap(app_icon_pixmap(sz))
    return icon


def logo_pixmap(px: int, dpr: float) -> QPixmap:
    """The icon artwork for a title bar, px logical pixels wide."""
    pm = QPixmap(str(LOGO_FILE)) if LOGO_FILE.exists() else app_icon_pixmap(256)
    pm = pm.scaled(int(px * dpr), int(px * dpr), Qt.AspectRatioMode.KeepAspectRatio,
                   Qt.TransformationMode.SmoothTransformation)
    pm.setDevicePixelRatio(dpr)
    return pm


def dark_titlebar(widget: QWidget) -> None:
    """Windows 11: a title bar in the same blue as the app's own title bar."""
    try:
        hwnd = int(widget.winId())
        dwm = ctypes.windll.dwmapi

        def put(attr, value):
            v = ctypes.c_int(value)
            dwm.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(v), ctypes.sizeof(v))

        def ref(hex_color):
            c = QColor(hex_color)
            return c.red() | (c.green() << 8) | (c.blue() << 16)
        put(20, 1)                       # dark mode
        put(35, ref(BAR))                # caption colour
        put(36, ref(WHITE))              # caption text
        put(34, ref("#0a0e16"))          # border
    except Exception:
        pass


def fmt_time(iso: str | None, with_time: bool = True) -> str:
    if not iso:
        return "unknown"
    try:
        d = datetime.fromisoformat(iso)
    except ValueError:
        return iso
    out = f"{d.day} {d.strftime('%b')}"
    return out + (d.strftime(", %H:%M") if with_time else "")


def fmt_span(start: str | None, end: str | None) -> str:
    """'18 Dec', '18–21 Dec' or '28 Nov – 2 Dec'."""
    try:
        a, b = datetime.fromisoformat(start), datetime.fromisoformat(end)
    except (TypeError, ValueError):
        return fmt_time(start or end, False)
    if a.date() == b.date():
        return f"{a.day} {a.strftime('%b')}"
    if (a.year, a.month) == (b.year, b.month):
        return f"{a.day}–{b.day} {b.strftime('%b')}"
    return f"{a.day} {a.strftime('%b')} – {b.day} {b.strftime('%b')}"


class Task(QThread):
    """Runs fn(step, line) on a worker thread and reports back through signals."""
    step = Signal(str, str, str)
    line = Signal(str)
    succeeded = Signal(object)
    failed = Signal(str)

    def __init__(self, fn, parent=None):
        super().__init__(parent)
        self.fn = fn

    def run(self):
        try:
            res = self.fn(lambda sid, status, detail="": self.step.emit(sid, status, detail), self.line.emit)
        except Exception as e:   # reported to the UI, never swallowed
            self.failed.emit(str(e) or type(e).__name__)
        else:
            self.succeeded.emit(res)
