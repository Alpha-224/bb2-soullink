"""Shared look: colours, the stylesheet, the app icon and small reusable widgets."""
from __future__ import annotations

import ctypes
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QPoint, QRect, QSize, Qt, QThread, Signal
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QButtonGroup, QFrame, QHBoxLayout, QLabel, QLayout, QPushButton,
                               QVBoxLayout, QWidget)

BG, CARD, LINE = "#0c0e13", "#141822", "#222938"
TEXT, MUTED, DIM = "#e6e9ef", "#8b95a7", "#5b6476"
BLUE, BLUE_DEEP, CODE = "#2f8cff", "#1d5fe0", "#8fd0ff"
GREEN, RED, AMBER = "#3ddc97", "#ff6b7a", "#ffb84d"

QSS = f"""
* {{ font-family: "Segoe UI Variable Text", "Segoe UI"; }}
QMainWindow, QDialog {{ background: {BG}; }}
QWidget {{ color: {TEXT}; font-size: 10pt; }}
QLabel {{ background: transparent; }}
QFrame#card {{ background: {CARD}; border: 1px solid {LINE}; border-radius: 16px; }}
QFrame#dangerCard {{ background: #17131a; border: 1px solid #3a2230; border-radius: 16px; }}
QFrame#row {{ background: #11151d; border: 1px solid #1d2330; border-radius: 12px; }}
QFrame#row:hover {{ border-color: #2b3446; }}
QFrame#hline {{ background: {LINE}; border: none; min-height: 1px; max-height: 1px; }}
QLabel#caption {{ color: #7f8aa0; font-size: 8pt; font-weight: 700; letter-spacing: 1.6px; }}
QLabel#brand {{ color: {BLUE}; font-size: 8.5pt; font-weight: 800; letter-spacing: 3px; }}
QLabel#title {{ font-family: "Segoe UI Variable Display", "Segoe UI"; font-size: 21pt; font-weight: 700; }}
QLabel#h2 {{ font-family: "Segoe UI Variable Display", "Segoe UI"; font-size: 15pt; font-weight: 700; }}
QLabel#h3 {{ font-size: 11pt; font-weight: 600; }}
QLabel#muted {{ color: {MUTED}; }}
QLabel#small {{ color: {MUTED}; font-size: 9pt; }}
QLabel#ok {{ color: {GREEN}; }}
QLabel#bad {{ color: {RED}; }}
QLabel#warn {{ color: {AMBER}; }}
QLabel#code {{ font-family: "Cascadia Mono", "Consolas"; font-size: 11.5pt; color: {CODE}; }}
QLabel#bigcode {{ font-family: "Cascadia Mono", "Consolas"; font-size: 16pt; font-weight: 600; color: {CODE}; }}
QLabel#runnum {{ font-family: "Segoe UI Variable Display", "Segoe UI"; font-size: 20pt; font-weight: 700; color: {TEXT}; }}
QLabel#chip {{ background: #1a2030; border: 1px solid #263045; border-radius: 9px; padding: 3px 9px;
              color: #c7cfdd; font-size: 9pt; }}
QLabel#monName {{ font-size: 9pt; font-weight: 600; }}
QLabel#monLv {{ color: {MUTED}; font-size: 8.5pt; }}
QFrame#mon {{ background: #181d29; border: 1px solid #242b3b; border-radius: 12px; }}
QFrame#mon[empty="true"] {{ background: transparent; border: 1px dashed #262d3d; }}
QFrame#pill {{ background: #121722; border: 1px solid {LINE}; border-radius: 12px; }}
QFrame#segbox {{ background: #0f1219; border: 1px solid {LINE}; border-radius: 10px; }}
QFrame#option {{ background: #11151d; border: 1px solid {LINE}; border-radius: 12px; }}
QFrame#option[selected="true"] {{ background: #111a2a; border-color: {BLUE}; }}
QFrame#errbox {{ background: #23141a; border: 1px solid #4a2230; border-radius: 10px; }}
QFrame#resultbox {{ background: #0f1a2b; border: 1px solid #1f3d66; border-radius: 12px; }}
QPushButton {{ background: #1d2331; border: 1px solid #2b3446; border-radius: 9px; padding: 7px 14px; color: {TEXT}; }}
QPushButton:hover {{ background: #242c3d; border-color: #3a4560; }}
QPushButton:pressed {{ background: #191f2b; }}
QPushButton:disabled {{ color: {DIM}; background: #151922; border-color: #1f2533; }}
QPushButton#primary {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #3797ff, stop:1 {BLUE_DEEP});
    border: none; color: white; font-size: 14pt; font-weight: 700; padding: 13px; border-radius: 12px; }}
QPushButton#primary:hover {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #52a6ff, stop:1 #2a6ff0); }}
QPushButton#primary:disabled {{ background: #1b2232; color: {DIM}; }}
QPushButton#danger {{ background: transparent; border: 1px solid #c94656; color: #ff7d8b; font-weight: 700; padding: 9px 18px; }}
QPushButton#danger:hover {{ background: rgba(255, 90, 108, 0.10); }}
QPushButton#dangerFill {{ background: #d94a5a; border: none; color: white; font-weight: 700; padding: 9px 22px; }}
QPushButton#dangerFill:hover {{ background: #e65d6c; }}
QPushButton#dangerFill:disabled {{ background: #3a2229; color: #8a6870; }}
QPushButton#accent {{ background: {BLUE_DEEP}; border: none; color: white; font-weight: 600; padding: 8px 20px; }}
QPushButton#accent:hover {{ background: #2a6ff0; }}
QPushButton#seg {{ background: transparent; border: none; border-radius: 7px; padding: 6px 10px; color: #aab3c5; }}
QPushButton#seg:hover {{ color: {TEXT}; background: #171c27; }}
QPushButton#seg:checked {{ background: {BLUE_DEEP}; color: white; font-weight: 600; }}
QPushButton#ghost {{ background: transparent; border: none; color: {MUTED}; padding: 4px 8px; }}
QPushButton#ghost:hover {{ color: {TEXT}; }}
QPushButton#small {{ padding: 4px 10px; font-size: 9pt; border-radius: 7px; }}
QLineEdit, QComboBox, QSpinBox {{ background: #0f1219; border: 1px solid #2b3446; border-radius: 8px;
    padding: 6px 10px; selection-background-color: {BLUE_DEEP}; }}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{ border-color: {BLUE}; }}
QLineEdit#codeEdit {{ font-family: "Cascadia Mono", "Consolas"; font-size: 11pt; color: {CODE}; padding: 8px 10px; }}
QComboBox::drop-down {{ border: none; width: 26px; }}
QComboBox::down-arrow {{ image: url(ARROW_IMG); width: 10px; height: 8px; }}
QComboBox QAbstractItemView {{ background: {CARD}; border: 1px solid #2b3446; selection-background-color: {BLUE_DEEP}; outline: none; }}
QCheckBox, QRadioButton {{ spacing: 9px; background: transparent; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border: 1px solid #3a4560; border-radius: 4px; background: #0f1219; }}
QCheckBox::indicator:checked {{ background: {BLUE}; border-color: {BLUE}; image: url(CHECK_IMG); }}
QRadioButton::indicator {{ width: 16px; height: 16px; border: 1px solid #3a4560; border-radius: 9px; background: #0f1219; }}
QRadioButton::indicator:checked {{ border: 5px solid {BLUE}; background: white; width: 8px; height: 8px; }}
QPlainTextEdit {{ background: #0e1117; border: 1px solid {LINE}; border-radius: 10px; padding: 6px;
    font-family: "Cascadia Mono", "Consolas"; font-size: 8.5pt; color: #8f9ab0; }}
QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #2b3446; border-radius: 3px; min-height: 30px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
QToolTip {{ background: #1d2331; color: {TEXT}; border: 1px solid #2b3446; padding: 6px; }}
"""

def _draw_asset(path: Path, w: int, h: int, scale: int, draw) -> None:
    from PySide6.QtGui import QImage
    img = QImage(w * scale, h * scale, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(scale, scale)
    draw(p)
    p.end()
    img.save(str(path))


def _check(p):
    pen = QPen(QColor("white"), 2.2)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.drawPolyline([QPoint(4, 8), QPoint(7, 11), QPoint(12, 5)])


def _arrow(p):
    pen = QPen(QColor(MUTED), 1.6)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.drawPolyline([QPoint(1, 2), QPoint(5, 6), QPoint(9, 2)])


def stylesheet(asset_dir: Path) -> str:
    """The stylesheet, with its check-mark and arrow images drawn into asset_dir
    (this Qt build has no SVG support, so they're PNGs, with @2x for HiDPI)."""
    asset_dir.mkdir(parents=True, exist_ok=True)
    for name, w, h, fn in (("check", 16, 16, _check), ("arrow", 10, 8, _arrow)):
        _draw_asset(asset_dir / f"{name}.png", w, h, 1, fn)
        _draw_asset(asset_dir / f"{name}@2x.png", w, h, 2, fn)
    return (QSS.replace("CHECK_IMG", (asset_dir / "check.png").as_posix())
               .replace("ARROW_IMG", (asset_dir / "arrow.png").as_posix()))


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
    top.setColorAt(1, QColor(BLUE_DEEP))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#151a24"))
    p.drawEllipse(r)
    p.setBrush(top)
    p.drawPie(r, 0, 180 * 16)
    band = s * 0.085
    p.setBrush(QColor(BG))
    p.drawRect(int(m), int(s / 2 - band / 2), int(s - 2 * m), int(band))
    p.setPen(QPen(QColor(BG), s * 0.05))
    p.setBrush(QColor("#f2f5fa"))
    c = s * 0.17
    p.drawEllipse(int(s / 2 - c), int(s / 2 - c), int(2 * c), int(2 * c))
    p.setPen(QPen(QColor(BLUE_DEEP), s * 0.035))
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
    """The icon artwork for the window header, px logical pixels wide."""
    pm = QPixmap(str(LOGO_FILE)) if LOGO_FILE.exists() else app_icon_pixmap(256)
    pm = pm.scaled(int(px * dpr), int(px * dpr), Qt.AspectRatioMode.KeepAspectRatio,
                   Qt.TransformationMode.SmoothTransformation)
    pm.setDevicePixelRatio(dpr)
    return pm


def dark_titlebar(widget: QWidget) -> None:
    """Windows 11: dark title bar in the app's background colour."""
    try:
        hwnd = int(widget.winId())
        dwm = ctypes.windll.dwmapi
        on = ctypes.c_int(1)
        dwm.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(on), ctypes.sizeof(on))
        c = QColor(BG)
        colorref = ctypes.c_int(c.red() | (c.green() << 8) | (c.blue() << 16))
        dwm.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(colorref), ctypes.sizeof(colorref))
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


def label(text: str = "", name: str | None = None, wrap: bool = False, select: bool = False) -> QLabel:
    lb = QLabel(text)
    if name:
        lb.setObjectName(name)
    lb.setWordWrap(wrap)
    if select:
        lb.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lb.setCursor(Qt.CursorShape.IBeamCursor)
    return lb


def hline() -> QFrame:
    f = QFrame()
    f.setObjectName("hline")
    return f


def card(name: str = "card", margins=(20, 18, 20, 18), spacing: int = 10):
    f = QFrame()
    f.setObjectName(name)
    lay = QVBoxLayout(f)
    lay.setContentsMargins(*margins)
    lay.setSpacing(spacing)
    return f, lay


def button(text: str, name: str | None = None, slot=None, tip: str | None = None) -> QPushButton:
    b = QPushButton(text)
    if name:
        b.setObjectName(name)
    if slot:
        b.clicked.connect(slot)
    if tip:
        b.setToolTip(tip)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


def repolish(w: QWidget) -> None:
    w.style().unpolish(w)
    w.style().polish(w)


class Segmented(QFrame):
    """A row of mutually exclusive buttons."""
    changed = Signal(str)

    def __init__(self, options, current):
        super().__init__()
        self.setObjectName("segbox")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(3, 3, 3, 3)
        lay.setSpacing(3)
        self.group = QButtonGroup(self)
        self.buttons = {}
        for key, text in options:
            b = button(text, "seg")
            b.setCheckable(True)
            b.setChecked(key == current)
            b.clicked.connect(lambda _=False, k=key: self.changed.emit(k))
            self.group.addButton(b)
            self.buttons[key] = b
            lay.addWidget(b)

    def set(self, key):
        if key in self.buttons:
            self.buttons[key].setChecked(True)


class FlowLayout(QLayout):
    """Lays chips out left to right, wrapping onto new lines."""

    def __init__(self, parent=None, spacing: int = 6):
        super().__init__(parent)
        self._items, self._sp = [], spacing
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, i):
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i):
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, w):
        return self._place(QRect(0, 0, w, 0), dry=True)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._place(rect, dry=False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        s = QSize()
        for it in self._items:
            s = s.expandedTo(it.minimumSize())
        return s

    def _place(self, rect, dry):
        x, y, line_h = rect.x(), rect.y(), 0
        for it in self._items:
            hint = it.sizeHint()
            if x + hint.width() > rect.right() + 1 and line_h > 0:
                x, y, line_h = rect.x(), y + line_h + self._sp, 0
            if not dry:
                it.setGeometry(QRect(QPoint(x, y), hint))
            x += hint.width() + self._sp
            line_h = max(line_h, hint.height())
        return y + line_h - rect.y()

    def clear(self):
        while self._items:
            it = self._items.pop()
            if it.widget():
                it.widget().deleteLater()


def chips_widget(texts) -> QWidget:
    w = QWidget()
    flow = FlowLayout(w)
    for t in texts:
        flow.addWidget(label(t, "chip"))
    return w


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
