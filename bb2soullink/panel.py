"""The battle panel: what you know about the opponent's Pokemon, and what every move would do.

It's a window beside melonDS (dock.py keeps it there) that never takes the keyboard, laid out
from Black 2's own battle screen: the HP box, the four-move Fight menu, slanted header tabs.
"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (QAbstractButton, QFrame, QGridLayout, QHBoxLayout, QScrollArea, QSizePolicy,
                               QVBoxLayout, QWidget)

from . import battle, scout
from .estimate import ABOVE, BELOW, UNCLEAR, name_of
from .matchup import STAGE_NAMES, Line, Matchup, StatLine
from .romdata import TYPES
from .ui_kit import (ALIGN_CENTER, ALIGN_LEFT, ALIGN_RIGHT, BAR_EDGE, FEMALE, GREEN, HP_YELLOW, INK, INK_SHADOW,
                     LABEL_BLUE, MALE, OPT_OFF, OPT_SEP, RED, SHADOW, SOFT, WHITE, ArrowButton,
                     Tab, Text, box, draw_glyph, draw_hp_bar, num_text, paint_backdrop, pfont, shadow_text)

WIDTH = 320
# type -> (edge, fill), after the colours of the game's type labels
TYPE_COLORS = dict(zip(TYPES, (
    ("#a8a878", "#5f5f40"), ("#d8453c", "#7d1a16"), ("#a08ef0", "#4f4490"), ("#b85ab4", "#642463"),
    ("#d8b860", "#7a642c"), ("#c0aa48", "#6b5e1e"), ("#a8bc28", "#5c6810"), ("#8c70b4", "#47355e"),
    ("#a0a0bc", "#55556e"), ("#f08838", "#8f4512"), ("#6c98f4", "#33559e"), ("#74c84c", "#3a6f22"),
    ("#ecc62c", "#7d6608"), ("#fa6494", "#a8284f"), ("#80d0d0", "#3d7a78"), ("#8050fc", "#421da0"),
    ("#8c705c", "#43332a"), ("#e094b8", "#8a4768"))))
STATUS_TAGS = {"paralyzed": ("PAR", "#a88a10"), "asleep": ("SLP", "#6a6f80"), "frozen": ("FRZ", "#3a8fb0"),
               "burned": ("BRN", "#c04a28"), "poisoned": ("PSN", "#8a3a90")}


def _tag(p: QPainter, x: int, y: int, w: int, text: str, fill: str) -> int:
    """A type or status label; returns where the next one goes."""
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
    p.fillRect(QRect(x, y, w, 15), QColor(SHADOW))
    p.fillRect(QRect(x + 1, y + 1, w - 2, 13), QColor(fill))
    p.setFont(pfont(11))
    shadow_text(p, QRect(x, y, w, 14), ALIGN_CENTER, text, WHITE)
    p.restore()
    return x + w + 4


class FoeBox(QAbstractButton):
    """The opponent's HP box. In double battles, clicking one picks which the panel is about."""

    def __init__(self):
        super().__init__()
        self.foe: scout.FoeMon | None = None
        self.setCheckable(True)
        self.setFixedHeight(66)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_foe(self, foe: scout.FoeMon, chosen: bool, several: bool) -> None:
        self.foe = foe
        self.setChecked(chosen)
        self.lit = chosen and several
        self.setCursor(Qt.CursorShape.PointingHandCursor if several else Qt.CursorShape.ArrowCursor)
        self.setFixedHeight(66 if chosen else 44)
        self.update()

    def paintEvent(self, e):
        f = self.foe
        if f is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        p.setPen(QPen(QColor(HP_YELLOW if self.lit else "#dfe8f5"), 2))
        p.setBrush(QColor(INK))
        p.drawPolygon(QPolygonF([QPointF(1, 1), QPointF(w - 14, 1), QPointF(w - 1, 14), QPointF(w - 1, h - 1),
                                 QPointF(1, h - 1)]))
        p.setFont(pfont(18))
        name = name_of("species", f.species)
        shadow_text(p, QRect(10, 3, w - 80, 22), ALIGN_LEFT, name, WHITE)
        if f.sex in (0, 1):
            draw_glyph(p, "female" if f.sex else "male", 16 + p.fontMetrics().horizontalAdvance(name), 8, 1.6,
                       FEMALE if f.sex else MALE, SHADOW)
        p.setFont(pfont(15))
        num_text(p, QRect(0, 3, w - 16, 22), ALIGN_RIGHT, f"Lv.{f.level}", WHITE)
        draw_hp_bar(p, 10, 29, w - 12, f.bar / scout.BAR)
        if not self.isChecked():
            return
        x = 10
        for t in dict.fromkeys(f.types):
            if t < len(TYPES):
                x = _tag(p, x, 44, 58, TYPES[t].upper(), TYPE_COLORS[TYPES[t]][1])
        if f.status in STATUS_TAGS:
            x = _tag(p, x, 44, 32, *STATUS_TAGS[f.status])
        p.setFont(pfont(12))
        num_text(p, QRect(x, 43, w - 12 - x, 17), ALIGN_RIGHT, stage_text(f.stages), WHITE)


def stage_text(stages: tuple) -> str:
    return "  ".join(f"{n} {s:+d}".replace("-", "–") for n, s in zip(STAGE_NAMES, stages) if s)


class MoveTile(QWidget):
    """One of the four moves, as in the Fight menu."""

    def __init__(self):
        super().__init__()
        self.line: Line | None = None
        self.setFixedHeight(42)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setAttribute(Qt.WidgetAttribute.WA_AlwaysShowToolTips)

    def set_line(self, line: Line | None, ko_color=RED) -> None:
        self.line, self.ko_color = line, ko_color
        tip = ""
        if line:
            tip = f"{line.name}: {TYPES[line.type]}"
            tip += f", {line.pp[0]}/{line.pp[1]} PP" if line.pp else ""
        self.setToolTip(tip)
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h, k = self.width(), self.height(), 7
        ln = self.line
        edge, fill = TYPE_COLORS[TYPES[ln.type]] if ln else ("#3a4a60", "#141b26")
        p.setPen(QPen(QColor(edge), 2))
        p.setBrush(QColor(fill))
        p.drawPolygon(QPolygonF([QPointF(k, 1), QPointF(w - k, 1), QPointF(w - 1, k), QPointF(w - 1, h - k),
                                 QPointF(w - k, h - 1), QPointF(k, h - 1), QPointF(1, h - k), QPointF(1, k)]))
        p.setFont(pfont(15))
        if ln is None:
            shadow_text(p, self.rect(), ALIGN_CENTER, "-----", OPT_OFF)
            return
        name = p.fontMetrics().elidedText(ln.name, Qt.TextElideMode.ElideRight, w - 16)
        shadow_text(p, QRect(9, 3, w - 16, 19), ALIGN_LEFT, name, WHITE)
        p.setFont(pfont(13))
        num_text(p, QRect(9, 21, w - 16, 17), ALIGN_LEFT, ln.text, WHITE)
        num_text(p, QRect(9, 21, w - 18, 17), ALIGN_RIGHT, ln.ko, _ko_color(ln.ko, self.ko_color))


def _ko_color(ko: str, color: str) -> str:
    return color if ko == "KO" else HP_YELLOW if ko == "may KO" else SOFT


class MoveRow(QWidget):
    """A line of the "could also have" list."""
    H = 21

    def __init__(self, line: Line):
        super().__init__()
        self.line = line
        self.setFixedHeight(self.H)
        self.setAttribute(Qt.WidgetAttribute.WA_AlwaysShowToolTips)
        if line.likely:
            self.setToolTip("One of the four newest moves it knows at this level, so it probably has it.")

    def paintEvent(self, e):
        p = QPainter(self)
        ln, w, h = self.line, self.width(), self.height()
        p.fillRect(QRect(6, h - 1, w - 12, 1), QColor(OPT_SEP))
        x = _tag(p, 7, 2, 58, TYPES[ln.type].upper(), TYPE_COLORS[TYPES[ln.type]][1])
        p.setFont(pfont(14))
        right = w - 8
        fm = p.fontMetrics()
        name = fm.elidedText(ln.name, Qt.TextElideMode.ElideRight, right - x - 78 - (14 if ln.likely else 0))
        shadow_text(p, QRect(x + 2, 0, w, h - 2), ALIGN_LEFT, name, WHITE if ln.likely else SOFT)
        if ln.likely:
            draw_glyph(p, "star", x + 7 + fm.horizontalAdvance(name), 5, 1.3, HP_YELLOW, SHADOW)
        p.setFont(pfont(13))
        color = _ko_color(ln.ko, RED) if "KO" in ln.ko else SOFT if ln.text in ("status", "varies") else WHITE
        num_text(p, QRect(x, 0, right - x, h - 2), ALIGN_RIGHT, ln.text, color)


class StatRow(QWidget):
    """A stat and what's been learned about it."""

    def __init__(self):
        super().__init__()
        self.stat = None
        self.setFixedHeight(17)

    def set_stat(self, stat) -> None:
        self.stat = stat
        self.update()

    def paintEvent(self, e):
        s = self.stat
        if s is None:
            return
        p = QPainter(self)
        p.setFont(pfont(14))
        r = self.rect().adjusted(0, 0, -1, -1)
        shadow_text(p, r, ALIGN_LEFT, s.name, LABEL_BLUE, INK_SHADOW)
        glyph = None
        if not s.known:
            text, color = "–", INK
        elif s.verdict == ABOVE:
            text, color, glyph = f"above usual: {s.value}", "#d0302a", "up"
        elif s.verdict == BELOW:
            text, color, glyph = f"below usual: {s.value}", LABEL_BLUE, "down"
        elif s.verdict == UNCLEAR:
            text, color = "unclear", INK
        else:
            text, color = "as expected", INK
        wide = num_text(p, r, ALIGN_RIGHT, text, color, INK_SHADOW)
        if glyph:
            draw_glyph(p, glyph, self.width() - wide - 16, 5, 1.4, color)


class Numbers(QWidget):
    """A right-aligned line with numbers in it."""

    def __init__(self):
        super().__init__()
        self.text = ""

    def setText(self, text: str) -> None:
        self.text = text
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setFont(pfont(13))
        num_text(p, self.rect().adjusted(0, 0, -2, 0), ALIGN_RIGHT, self.text, WHITE)


def field_text(view: scout.View) -> str:
    """Weather, terrain, rooms and what's on each side."""
    bits = []
    if view.weather:
        name = {"sun": "Harsh sunlight", "rain": "Rain", "hail": "Hail", "sandstorm": "Sandstorm"}.get(view.weather, "Weather")
        n = view.weather_turns
        bits.append(name + (f" (turn {n + 1})" if n is not None else ""))
    if view.terrain:
        bits.append(f"{view.terrain} Terrain")
    bits += view.rooms
    for who, side in (("Its side", view.foe), ("Your side", view.you)):
        if side.effects:
            bits.append(f"{who}: " + ", ".join(k + (f" ×{n}" if n > 1 else "") for k, n in side.effects.items()))
    return ". ".join(bits)


class BattlePanel(QWidget):
    pick_foe = Signal(int)              # a place in the list given to show_battle
    step_mine = Signal(int)             # -1 or +1

    def __init__(self):
        super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowDoesNotAcceptFocus | Qt.WindowType.NoDropShadowWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_AlwaysShowToolTips)
        self.setWindowTitle("BB2 Soul Link battle panel")
        self.setFixedWidth(WIDTH)
        v = QVBoxLayout(self)
        v.setContentsMargins(10, 10, 10, 10)
        v.setSpacing(0)

        self.foes = [FoeBox() for _ in range(3)]
        for i, b in enumerate(self.foes):
            b.clicked.connect(lambda _=False, n=i: self.pick_foe.emit(n))
            b.hide()
            v.addWidget(b)
            v.addSpacing(4)
        self.field = Text("", 13, SOFT, wrap=True)
        v.addWidget(self.field)
        v.addSpacing(4)

        self.ability, self.item = Text("", 16), Text("", 16)
        self.item_tab = Tab("ITEM", 13)
        self.could_be = Text("", 13, SOFT, wrap=True)
        for tab, value in ((Tab("ABILITY", 13), self.ability), (self.item_tab, self.item)):
            row = QHBoxLayout()
            row.setSpacing(8)
            row.addWidget(tab)
            row.addWidget(value, 1)
            v.addLayout(row)
            v.addSpacing(3)
            if value is self.ability:
                v.addWidget(self.could_be)
        v.addSpacing(5)

        v.addWidget(Tab("USED MOVES", 13))
        v.addSpacing(3)
        self.used = self._tiles(v)
        v.addSpacing(7)

        self.could_tab = Tab("COULD ALSO HAVE", 13)
        v.addWidget(self.could_tab)
        v.addSpacing(3)
        self.could = QScrollArea()
        self.could.setObjectName("panel")
        self.could.setWidgetResizable(True)
        self.could.setFrameShape(QFrame.Shape.NoFrame)
        self.could.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.could.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        inner = QWidget()
        self.could_rows = QVBoxLayout(inner)
        self.could_rows.setContentsMargins(0, 2, 0, 2)
        self.could_rows.setSpacing(0)
        self.could.setWidget(inner)
        self.could.setMinimumHeight(3 * MoveRow.H + 6)
        v.addWidget(self.could, 1)
        v.addSpacing(7)

        row = QHBoxLayout()
        row.setSpacing(4)
        self.my_tab = Tab("", 13)
        self.left, self.right = ArrowButton("left"), ArrowButton("right")
        self.left.clicked.connect(lambda: self.step_mine.emit(-1))
        self.right.clicked.connect(lambda: self.step_mine.emit(1))
        self.my_hp = Numbers()
        row.addWidget(self.left)
        row.addWidget(self.my_tab)
        row.addWidget(self.right)
        row.addWidget(self.my_hp, 1)
        v.addLayout(row)
        v.addSpacing(3)
        self.mine = self._tiles(v)
        v.addSpacing(8)

        stats, lay = box("box", (10, 4, 10, 5), 0)
        self.stats = [StatRow() for _ in range(5)]
        for r in self.stats:
            lay.addWidget(r)
        self.hint = Text("", 13, INK, INK_SHADOW, wrap=True)
        lay.addSpacing(2)
        lay.addWidget(self.hint)
        v.addWidget(stats)
        v.addStretch(0)
        self._could = None

    @staticmethod
    def _tiles(v) -> list:
        g = QGridLayout()
        g.setSpacing(5)
        tiles = [MoveTile() for _ in range(4)]
        for i, t in enumerate(tiles):
            g.addWidget(t, i // 2, i % 2)
        v.addLayout(g)
        return tiles

    def paintEvent(self, e):
        p = QPainter(self)
        paint_backdrop(self, p)
        p.setPen(QPen(QColor(BAR_EDGE), 2))
        p.drawRect(QRectF(self.rect()).adjusted(1, 1, -1, -1))

    # ---- filling it in ----

    def show_battle(self, view: scout.View, foes: list, chosen: int, mine_name: str, can_step: bool,
                    m: Matchup) -> None:
        for i, b in enumerate(self.foes):
            b.setVisible(i < len(foes))
            if i < len(foes):
                b.set_foe(foes[i], i == chosen, len(foes) > 1)
        text = field_text(view)
        self.field.setText(text)
        self.field.setVisible(bool(text))
        self.ability.setText(m.ability or "???")
        self.could_be.setText("Could be " + _either(m.could_be) + "." if m.could_be else "")
        self.could_be.setVisible(bool(m.could_be))
        self.item.setText(m.item + ("" if m.item_held else " (gone)"))
        for w in (self.item, self.item_tab):
            w.setVisible(bool(m.item))
        for t, ln in zip(self.used, m.used + (None,) * 4):
            t.set_line(ln)
        self._show_could(m.could_have)

        self.my_tab.setText(mine_name)
        for b in (self.left, self.right):
            b.setVisible(can_step)
        stages = stage_text(m.mine.stages) if m.mine.slot in view.you.out else ""
        self.my_hp.setText(stages or f"{m.mine.hp}/{m.mine.max_hp}")
        for t, ln in zip(self.mine, m.yours + (None,) * 4):
            t.set_line(ln, GREEN)

        for r, s in zip(self.stats, m.stats):
            r.set_stat(s)
        hint = ". ".join(x.rstrip(".") for x in (m.order, m.hint) if x)
        self.hint.setText(hint + "." if hint else "")
        self.hint.setVisible(bool(hint))

    def _show_could(self, lines: tuple) -> None:
        if lines == self._could:
            return
        old = [x.name for x in self._could or ()]
        self._could = lines
        at = self.could.verticalScrollBar().value() if old == [x.name for x in lines] else 0
        while self.could_rows.count():
            w = self.could_rows.takeAt(0).widget()
            if w:
                w.deleteLater()
        for ln in lines:
            self.could_rows.addWidget(MoveRow(ln))
        self.could_rows.addStretch(1)
        self.could.verticalScrollBar().setValue(at)
        self.could.setMaximumHeight(max(1, len(lines)) * MoveRow.H + 8)
        for w in (self.could, self.could_tab):
            w.setVisible(bool(lines))


def _either(names: tuple) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " or " + names[-1]


def example() -> BattlePanel:
    """The panel with a made-up battle in it, to check its looks without a game."""
    ids = {k: {n: i for i, n in enumerate(scout.names(k))} for k in ("species", "moves")}
    t = {n: i for i, n in enumerate(TYPES)}

    def line(name, type_, text, **kw):
        return Line(ids["moves"][name], name, t[type_], text, **kw)

    foe = scout.FoeMon(12, True, ids["species"]["Lucario"], 42, 31, False, 0, (t["Fighting"], t["Steel"]),
                       (1, 0, 0, 0, 0, 0, 0), "burned", (), (), None, None, None)
    mine = battle.Mon(0, ids["species"]["Darkrai"], 41, 97, 132, 0, 0, 0, 0, (90,) * 5, (t["Dark"],) * 2, 2, (0,) * 7,
                      None, (), (), name="Reol")
    m = Matchup(foe=foe, mine=mine, foe_name="Lucario", ability="", could_be=("Steadfast", "Inner Focus", "Justified"),
                item="Leftovers", item_held=True,
                used=(line("Close Combat", "Fighting", "68–81%", ko="may KO"), line("Bullet Punch", "Steel", "21–25%", ko="3–4 hits")),
                could_have=(line("Dragon Pulse", "Dragon", "40–47%", likely=True), line("Swords Dance", "Normal", "status", likely=True),
                            line("Bone Rush", "Ground", "18–55%")),
                yours=(line("Dark Pulse", "Dark", "28–33%", ko="2–3 hits", pp=(12, 15)), line("Psychic", "Psychic", "92–110%", ko="KO", pp=(9, 10)),
                       line("Hypnosis", "Psychic", "status", pp=(20, 20)), line("Ice Beam", "Ice", "15–18%", ko="4–5 hits", pp=(10, 10))),
                stats=(StatLine("ATTACK", "118–131", ABOVE, True), StatLine("DEFENSE", "70", "baseline", True),
                       StatLine("SP. ATK", "108", "baseline", False), StatLine("SP. DEF", "52–58", BELOW, True),
                       StatLine("SPEED", "88", "baseline", False)),
                hint="Higher than usual: EVs, nature, or a hidden ability.", order="You're faster")
    view = scout.View("trainer", 1, 1, scout.Side((mine,), (0,)), scout.Side((foe,), (12,), {"Reflect": 1}), "rain", 2, None,
                      (), "", False)
    p = BattlePanel()
    p.show_battle(view, [foe], 0, "Reol", True, m)
    return p
