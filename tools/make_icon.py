"""Draws the BB2 Soul Link icon and writes bb2soullink/app.ico (+ icon.png).

Each Windows icon size is drawn separately (not shrunk from 256 px), with
thicker lines at small sizes so it stays crisp on the taskbar.

usage: python tools/make_icon.py [preview.png]   (a preview sheet of every variant/size)
"""
from __future__ import annotations

import struct
import sys
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPointF, QRectF, Qt
from PySide6.QtGui import (QColor, QGuiApplication, QImage, QLinearGradient, QPainter, QPainterPath,
                           QPen, QRadialGradient)

SIZES = [16, 20, 24, 32, 40, 48, 64, 96, 128, 256]
OUT = Path(__file__).resolve().parent.parent / "bb2soullink"

BLUE_HI, BLUE, BLUE_DEEP = QColor("#7cc4ff"), QColor("#2f8cff"), QColor("#1446c8")
INK = QColor("#080b12")


def _ball(p: QPainter, c: QPointF, r: float, top_a: QColor, top_b: QColor, small: bool, glint=True):
    """A capsule ball: coloured top, dark bottom, band and button. Drawn on a 256 grid."""
    rect = QRectF(c.x() - r, c.y() - r, 2 * r, 2 * r)
    rim = r * (0.16 if small else 0.10)
    # dark outline disc (also separates overlapping balls)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(INK)
    p.drawEllipse(rect.adjusted(-rim, -rim, rim, rim))
    # bottom half
    bot = QLinearGradient(c.x(), c.y(), c.x(), c.y() + r)
    bot.setColorAt(0, QColor("#2a3346"))
    bot.setColorAt(1, QColor("#121722"))
    p.setBrush(bot)
    p.drawEllipse(rect)
    # top half
    top = QLinearGradient(c.x(), c.y() - r, c.x(), c.y())
    top.setColorAt(0, top_a)
    top.setColorAt(1, top_b)
    p.setBrush(top)
    p.drawPie(rect, 0, 180 * 16)
    # band
    band = r * (0.30 if small else 0.20)
    p.setBrush(INK)
    p.drawRect(QRectF(c.x() - r, c.y() - band / 2, 2 * r, band))
    # button: dark ring, white face, coloured pip
    b_out, b_in = r * (0.40 if small else 0.34), r * (0.25 if small else 0.22)
    p.drawEllipse(c, b_out, b_out)
    face = QRadialGradient(c - QPointF(b_in * 0.3, b_in * 0.3), b_in * 1.4)
    face.setColorAt(0, QColor("#ffffff"))
    face.setColorAt(1, QColor("#cfdcf2"))
    p.setBrush(face)
    p.drawEllipse(c, b_in, b_in)
    if not small:
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(top_b, r * 0.045))
        p.drawEllipse(c, b_in * 0.55, b_in * 0.55)
        p.setPen(Qt.PenStyle.NoPen)
    if glint and not small:   # soft shine on the top half
        shine = QPainterPath()
        shine.addEllipse(QRectF(c.x() - r * 0.62, c.y() - r * 0.82, r * 0.62, r * 0.36))
        p.setBrush(QColor(255, 255, 255, 70))
        p.drawPath(shine)


def _tile(p: QPainter, small: bool):
    tile = QRectF(10, 10, 236, 236)
    rad = 60 if not small else 52
    bg = QLinearGradient(tile.topLeft(), tile.bottomRight())
    bg.setColorAt(0, QColor("#1d3266"))
    bg.setColorAt(0.55, QColor("#0d1426"))
    bg.setColorAt(1, QColor("#05070d"))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(bg)
    p.drawRoundedRect(tile, rad, rad)
    if not small:
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(120, 175, 255, 60), 3))
        p.drawRoundedRect(tile.adjusted(1.5, 1.5, -1.5, -1.5), rad - 1.5, rad - 1.5)
        p.setPen(Qt.PenStyle.NoPen)


def _glow(p: QPainter, c: QPointF, r: float, alpha: int):
    g = QRadialGradient(c, r)
    g.setColorAt(0, QColor(47, 140, 255, alpha))
    g.setColorAt(1, QColor(47, 140, 255, 0))
    p.setBrush(g)
    p.setPen(Qt.PenStyle.NoPen)
    p.drawEllipse(c, r, r)


def _bolt(p: QPainter, small: bool):
    """A lightning bolt in the free top-right corner: Black Kyurem's electric blue,
    and the app's turbo. Drawn before the balls so its tip tucks behind them."""
    if small:
        return
    bolt = QPainterPath(QPointF(204, 22))
    for x, y in [(168, 76), (191, 76), (176, 118), (224, 58), (200, 58), (218, 22)]:
        bolt.lineTo(x, y)
    bolt.closeSubpath()
    for width, alpha in ((16, 40), (9, 70)):   # soft glow
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(80, 170, 255, alpha), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                      Qt.PenJoinStyle.RoundJoin))
        p.drawPath(bolt)
    fill = QLinearGradient(QPointF(204, 22), QPointF(190, 118))
    fill.setColorAt(0, QColor("#ffffff"))
    fill.setColorAt(1, QColor("#7cc4ff"))
    p.setPen(QPen(QColor("#0b1a3a"), 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.setBrush(fill)
    p.drawPath(bolt)
    p.setPen(Qt.PenStyle.NoPen)


def draw(size: int, variant: str = "pair") -> QImage:
    img = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(size / 256, size / 256)
    small = size <= 32
    _tile(p, small)
    clip = QPainterPath()
    clip.addRoundedRect(QRectF(10, 10, 236, 236), 60, 60)
    p.setClipPath(clip)   # glow and bolt stay inside the tile
    if small:
        variant = "single"   # two balls turn to mush at taskbar sizes
    if variant == "single":
        _bolt(p, small)
        c = QPointF(128, 130)
        _glow(p, c, 118, 120)
        _ball(p, c, 80 if not small else 86, BLUE_HI, BLUE_DEEP, small)
    else:   # "pair": two linked balls, the Soul Link
        _bolt(p, small)
        _glow(p, QPointF(150, 150), 120, 110)
        back = QPointF(96, 98) if not small else QPointF(94, 94)
        front = QPointF(158, 160) if not small else QPointF(160, 162)
        rb, rf = (56, 66) if not small else (58, 70)
        _ball(p, back, rb, QColor("#ffffff"), QColor("#aebfdc"), small, glint=False)
        _ball(p, front, rf, BLUE_HI, BLUE_DEEP, small)
    p.setClipping(False)
    p.end()
    return img


def _png(img: QImage) -> bytes:
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    return bytes(ba.data())


def write_ico(path: Path, variant: str) -> None:
    """ICO with one PNG-compressed image per size (supported since Windows Vista)."""
    pngs = [(s, _png(draw(s, variant))) for s in SIZES]
    head = struct.pack("<HHH", 0, 1, len(pngs))
    offset = 6 + 16 * len(pngs)
    entries, blobs = b"", b""
    for s, data in pngs:
        entries += struct.pack("<BBBBHHII", s % 256, s % 256, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
        blobs += data
    path.write_bytes(head + entries + blobs)


def preview(path: Path) -> None:
    show = [256, 96, 48, 32, 24, 16]
    w = sum(show) + 30 * len(show) + 30
    sheet = QImage(w, 2 * 300 + 30, QImage.Format.Format_ARGB32_Premultiplied)
    sheet.fill(QColor("#202020"))   # roughly the Windows 11 dark taskbar
    p = QPainter(sheet)
    for row, variant in enumerate(("single", "pair")):
        x, y = 30, 30 + row * 300
        p.setPen(QColor("#cccccc"))
        p.drawText(x, y - 8, variant)
        for s in show:
            p.drawImage(x, y + (256 - s), draw(s, variant))
            x += s + 30
    p.end()
    sheet.save(str(path))


if __name__ == "__main__":
    app = QGuiApplication(sys.argv[:1])
    if len(sys.argv) > 1 and sys.argv[1].endswith(".png"):
        preview(Path(sys.argv[1]))
        print("preview:", sys.argv[1])
    else:
        variant = sys.argv[1] if len(sys.argv) > 1 else "pair"
        write_ico(OUT / "app.ico", variant)
        draw(256, variant).save(str(OUT / "icon.png"))
        print("wrote", OUT / "app.ico", "and icon.png", f"({variant})")
