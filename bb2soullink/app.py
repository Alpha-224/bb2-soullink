"""The launcher's main window."""
from __future__ import annotations

import os
import sys
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication, QImage, QPixmap
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import (QApplication, QFrame, QGridLayout, QHBoxLayout, QLabel, QMainWindow,
                               QMessageBox, QScrollArea, QVBoxLayout, QWidget)

from . import __version__, config, melon, rando, runs, winshell
from .ui_kit import (ICON_FILE, Segmented, Task, app_icon, button, logo_pixmap, card, chips_widget,
                     dark_titlebar, fmt_time, hline, label, repolish, stylesheet)

SPRITE_URL = "https://raw.githubusercontent.com/PokeAPI/sprites/master/sprites/pokemon/{}.png"


class Sprites(QObject):
    """Pokémon sprites from PokeAPI (the same source the Soul Link tracker uses),
    cached on disk and trimmed to the drawing so they fill their slot."""

    def __init__(self, folder: Path, parent=None):
        super().__init__(parent)
        self.folder, self.mem, self.waiting = Path(folder), {}, {}
        self.net = QNetworkAccessManager(self)

    def get(self, dex: int, cb) -> None:
        if dex in self.mem:
            return cb(self.mem[dex])
        f = self.folder / f"{dex}.png"
        if f.exists():
            img = QImage(str(f))
            if not img.isNull():
                self.mem[dex] = self._trim(img)
                return cb(self.mem[dex])
        if not 1 <= dex <= 1025:
            return
        self.waiting.setdefault(dex, []).append(cb)
        if len(self.waiting[dex]) == 1:
            reply = self.net.get(QNetworkRequest(QUrl(SPRITE_URL.format(dex))))
            reply.finished.connect(lambda r=reply, d=dex: self._done(r, d))

    def _done(self, reply, dex):
        cbs = self.waiting.pop(dex, [])
        if reply.error() == QNetworkReply.NetworkError.NoError:
            data = bytes(reply.readAll().data())
            img = QImage.fromData(data)
            if not img.isNull():
                self.folder.mkdir(parents=True, exist_ok=True)
                (self.folder / f"{dex}.png").write_bytes(data)
                self.mem[dex] = self._trim(img)
                for cb in cbs:
                    cb(self.mem[dex])
        reply.deleteLater()

    @staticmethod
    def _trim(img: QImage) -> QImage:
        img = img.convertToFormat(QImage.Format.Format_ARGB32)
        w, h = img.width(), img.height()
        xs, ys = [], []
        for y in range(h):
            for x in range(w):
                if (img.pixel(x, y) >> 24) > 16:
                    xs.append(x)
                    ys.append(y)
        if not xs:
            return img
        return img.copy(min(xs), min(ys), max(xs) - min(xs) + 1, max(ys) - min(ys) + 1)


def scaled_sprite(img: QImage, box_w: int, box_h: int, dpr: float) -> QPixmap:
    """Pixel art: integer scaling where it fits (crisp), smooth otherwise."""
    bw, bh = box_w * dpr, box_h * dpr
    f = min(bw / img.width(), bh / img.height())
    mode = Qt.TransformationMode.FastTransformation if f >= 1 else Qt.TransformationMode.SmoothTransformation
    if f >= 1:
        f = int(f)
    pm = QPixmap.fromImage(img.scaled(max(1, int(img.width() * f)), max(1, int(img.height() * f)),
                                      Qt.AspectRatioMode.KeepAspectRatio, mode))
    pm.setDevicePixelRatio(dpr)
    return pm


class MonSlot(QFrame):
    W, H = 84, 106

    def __init__(self, sprites: Sprites):
        super().__init__()
        self.setObjectName("mon")
        self.sprites = sprites
        self.setFixedSize(self.W, self.H)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 8, 4, 7)
        lay.setSpacing(1)
        self.pic = QLabel()
        self.pic.setFixedHeight(58)
        self.pic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.name = label("", "monName")
        self.name.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lv = label("", "monLv")
        self.lv.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.pic)
        lay.addWidget(self.name)
        lay.addWidget(self.lv)
        self._dex = None
        self.set_mon(None)

    def set_mon(self, mon):
        self.setProperty("empty", mon is None)
        repolish(self)
        if mon is None:
            self._dex = None
            self.pic.clear()
            self.name.setText("")
            self.lv.setText("")
            self.setToolTip("")
            return
        fm = self.name.fontMetrics()
        self.name.setText(fm.elidedText(mon["name"], Qt.TextElideMode.ElideRight, self.W - 10))
        self.lv.setText(f"Lv {mon['level']}" if mon.get("level") else "")
        self.setToolTip(mon["species_name"] if mon["species_name"] != mon["name"] else "")
        dex = mon["dex"]
        if dex is None or dex != self._dex:
            self._dex = dex
            self.pic.clear()   # never leave the previous Pokémon's picture up while this one loads
            if dex is not None:
                self.sprites.get(dex, lambda img, d=dex: self._show(img, d))

    def _show(self, img, dex):
        try:
            if dex == self._dex:
                self.pic.setPixmap(scaled_sprite(img, self.W - 16, 56, self.devicePixelRatioF()))
        except RuntimeError:   # slot was deleted while the sprite downloaded
            pass


class MainWindow(QMainWindow):
    def __init__(self, store: config.Store):
        super().__init__()
        self.store = store
        self.busy = False                 # a reset/restore is running: don't poll or save
        self._tasks = set()
        self._running_pids: list[int] = []
        self._save_sig = None             # (path, mtime) of the save last summarised
        self._fp_job = None
        self.summary = None
        self.sprites = Sprites(store.sprite_dir, self)

        self.setWindowTitle("BB2 Soul Link")
        self.setWindowIcon(app_icon())
        self.resize(1060, 750)
        self.setMinimumSize(980, 690)

        root = QWidget()
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(24, 18, 24, 14)
        outer.setSpacing(14)
        outer.addLayout(self._header())

        body = QHBoxLayout()
        body.setSpacing(14)
        left = QVBoxLayout()
        left.setSpacing(14)
        left.addWidget(self._run_card())
        left.addWidget(self._history_card(), 1)
        right = QVBoxLayout()
        right.setSpacing(14)
        right.addWidget(self._play_card())
        right.addWidget(self._reset_card())
        right.addStretch(1)
        body.addLayout(left, 3)
        body.addLayout(right, 2)
        outer.addLayout(body, 1)

        foot = QHBoxLayout()
        self.status = label("", "small")
        foot.addWidget(self.status, 1)
        foot.addWidget(label(f"v{__version__}", "small"))
        outer.addLayout(foot)

        self._status_timer = QTimer(self, singleShot=True, timeout=lambda: self.status.setText(""))
        self.poll = QTimer(self, interval=1500, timeout=self.refresh_live)
        self.poll.start()
        self.refresh_all()

    # ---------- layout ----------

    def _header(self):
        h = QHBoxLayout()
        h.setSpacing(12)
        logo = QLabel()
        logo.setPixmap(logo_pixmap(46, self.devicePixelRatioF()))
        h.addWidget(logo)
        t = QVBoxLayout()
        t.setSpacing(0)
        t.addWidget(label("BOUNDLESS BLACK 2", "brand"))
        t.addWidget(label("Soul Link", "title"))
        h.addLayout(t)
        h.addStretch(1)
        pill = QFrame()
        pill.setObjectName("pill")
        pl = QHBoxLayout(pill)
        pl.setContentsMargins(14, 4, 16, 4)
        pl.setSpacing(8)
        pl.addWidget(label("RUN", "caption"))
        self.run_num = label("1", "runnum")
        pl.addWidget(self.run_num)
        pill.setToolTip("Your Soul Link run number. Change it in Settings.")
        h.addWidget(pill)
        h.addWidget(button("⚙  Settings", None, self.open_settings))
        return h

    def _run_card(self):
        f, lay = card()
        top = QHBoxLayout()
        top.addWidget(label("CURRENT RUN", "caption"))
        top.addStretch(1)
        self.started = label("", "small")
        top.addWidget(self.started)
        lay.addLayout(top)

        trainer = QHBoxLayout()
        trainer.setSpacing(8)
        self.trainer = label("", "h2")
        trainer.addWidget(self.trainer)
        self.stats_box = QHBoxLayout()
        self.stats_box.setSpacing(6)
        trainer.addLayout(self.stats_box)
        trainer.addStretch(1)
        lay.addLayout(trainer)

        party = QHBoxLayout()
        party.setSpacing(8)
        self.slots = [MonSlot(self.sprites) for _ in range(6)]
        for s in self.slots:
            party.addWidget(s)
        party.addStretch(1)
        lay.addLayout(party)
        self.no_save = label("", "muted", wrap=True)
        lay.addWidget(self.no_save)

        lay.addSpacing(2)
        lay.addWidget(hline())
        lay.addSpacing(2)
        codes = QGridLayout()
        codes.setHorizontalSpacing(18)
        codes.setVerticalSpacing(4)
        codes.addWidget(label("SHARE CODE", "caption"), 0, 0)
        codes.addWidget(label("ROM FINGERPRINT", "caption"), 0, 1)
        code_row = QHBoxLayout()
        code_row.setSpacing(8)
        self.code = label("", "code", select=True)
        code_row.addWidget(self.code)
        self.copy_btn = button("Copy", "small", self.copy_code)
        self.setcode_btn = button("Set code…", "small", self.open_set_code)
        code_row.addWidget(self.copy_btn)
        code_row.addWidget(self.setcode_btn)
        code_row.addStretch(1)
        codes.addLayout(code_row, 1, 0)
        self.fp = label("", "code", select=True)
        self.fp.setToolTip("CRC32 of the ROM you play. Your partner's should be the same,\n"
                           "which proves you're both playing the identical game.")
        codes.addWidget(self.fp, 1, 1)
        codes.setColumnStretch(0, 1)
        lay.addLayout(codes)
        self.code_hint = label("", "small", wrap=True)
        lay.addWidget(self.code_hint)
        return f

    def _play_card(self):
        f, lay = card(spacing=9)
        top = QHBoxLayout()
        self.dot = label("●")
        top.addWidget(self.dot)
        self.melon_state = label("", "muted")
        top.addWidget(self.melon_state)
        top.addStretch(1)
        lay.addLayout(top)
        self.play_btn = button("▶   Play", "primary", self.play)
        lay.addWidget(self.play_btn)
        lay.addSpacing(4)
        lay.addWidget(label("GRAPHICS", "caption"))
        self.mode = Segmented([("speed", "⚡  Speed"), ("hd", "✦  HD")], self.store.config["speed_mode"])
        self.mode.changed.connect(lambda k: self.set_cfg("speed_mode", k))
        lay.addWidget(self.mode)
        self.mode_desc = label("", "small", wrap=True)
        lay.addWidget(self.mode_desc)
        lay.addSpacing(2)
        lay.addWidget(label("TURBO LIMIT", "caption"))
        self.turbo = Segmented(melon.TURBO_CHOICES, self.store.config["turbo"])
        self.turbo.changed.connect(lambda k: self.set_cfg("turbo", k))
        lay.addWidget(self.turbo)
        self.turbo_keys = label("", "small", wrap=True)
        lay.addWidget(self.turbo_keys)
        self.pending = label("", "warn", wrap=True)
        lay.addWidget(self.pending)
        return f

    def _reset_card(self):
        f, lay = card("dangerCard", spacing=8)
        lay.addWidget(label("RUN OVER?", "caption"))
        lay.addWidget(label("Start again from the Bianca save with a freshly randomized ROM. "
                            "Your current save moves to Past runs, so nothing is lost.", "muted", wrap=True))
        row = QHBoxLayout()
        self.template_state = label("", "small", wrap=True)
        row.addWidget(self.template_state, 1)
        self.reset_btn = button("⟲  Reset run", "danger", self.open_reset)
        row.addWidget(self.reset_btn)
        lay.addLayout(row)
        return f

    def _history_card(self):
        f, lay = card(spacing=8)
        top = QHBoxLayout()
        top.addWidget(label("PAST RUNS", "caption"))
        top.addStretch(1)
        top.addWidget(button("Open folder", "ghost", self.open_runs_folder))
        lay.addLayout(top)
        self.hist_area = QScrollArea()
        self.hist_area.setWidgetResizable(True)
        self.hist_area.setFrameShape(QFrame.Shape.NoFrame)
        self.hist_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.hist_inner = QWidget()
        self.hist_lay = QVBoxLayout(self.hist_inner)
        self.hist_lay.setContentsMargins(0, 0, 4, 0)
        self.hist_lay.setSpacing(6)
        self.hist_area.setWidget(self.hist_inner)
        lay.addWidget(self.hist_area, 1)
        f.setMinimumHeight(140)
        return f

    # ---------- refresh ----------

    def refresh_all(self):
        st, cfg = self.store.state, self.store.config
        self.run_num.setText(str(st["run"]))
        self.started.setText(f"started {fmt_time(st['started'])}" if st.get("started") else "")
        code = st.get("code")
        self.code.setText(code or "unknown")
        self.code.setObjectName("code" if code else "muted")
        repolish(self.code)
        self.copy_btn.setVisible(bool(code))
        self.setcode_btn.setText("Change…" if code else "Set code…")
        self.code_hint.setText("" if code else
                               "Paste the code the randomizer showed for this ROM, so this run can be "
                               "rebuilt later. Without it, Reset keeps this run's 512 MB ROM in Past runs.")
        self.code_hint.setVisible(not code)
        self.mode.set(cfg["speed_mode"])
        self.turbo.set(cfg["turbo"])
        self.mode_desc.setText(
            "Fastest turbo (about 6–8×), at the DS's own sharp pixels."
            if cfg["speed_mode"] == "speed" else
            f"Smooth {cfg['hd_scale']}× graphics, but a slower turbo.")
        self._refresh_template()
        self._refresh_history()
        self.refresh_live(force=True)
        self._check_fingerprint()

    def refresh_live(self, force: bool = False):
        if self.busy:
            return
        exe, rom = self.store.path("melonds_exe"), self.store.path("play_rom")
        procs = melon.running(exe) if exe.exists() else []
        pids = [p.pid for p in procs]
        if self._running_pids and not pids:       # melonDS just closed: settings can be applied now
            changed = self._apply_profile()
            if changed:
                self.flash(f"melonDS settings updated ({len(changed)} changed).")
        self._running_pids = pids
        running = bool(pids)
        self.dot.setStyleSheet(f"color: {'#3ddc97' if running else '#5b6476'}; font-size: 11pt;")
        self.melon_state.setText("melonDS is running" if running else "melonDS is closed")
        self.play_btn.setText("⧉   Show melonDS" if running else "▶   Play")
        pend = melon.pending_profile(exe, self.store.config) if exe.exists() else {}
        self.pending.setText("These changes apply the next time melonDS starts." if running and pend else "")
        self.pending.setVisible(bool(running and pend))
        self.turbo_keys.setText("Turbo: " + melon.turbo_keys(exe) if exe.exists() else "")
        # the live save: re-read only when melonDS writes it
        sav = melon.save_path(exe, rom)
        try:
            sig = (str(sav), sav.stat().st_mtime_ns)
        except OSError:
            sig = (str(sav), None)
        if force or sig != self._save_sig:
            self._save_sig = sig
            self.summary = runs.save_summary(sav) if sig[1] else None
            self._show_summary(sav)

    def _show_summary(self, sav: Path):
        s = self.summary
        while self.stats_box.count():
            w = self.stats_box.takeAt(0).widget()
            if w:
                w.deleteLater()
        if not s:
            self.trainer.setText("No save yet")
            self.no_save.setText(f"melonDS will create {sav.name} when you save in game."
                                 if not sav.exists() else "The save couldn't be read (melonDS may be writing it).")
            self.no_save.show()
            for slot in self.slots:
                slot.set_mon(None)
            return
        self.no_save.hide()
        self.trainer.setText(s["trainer"] or "Trainer")
        for t in (f"{s['playtime']} played", f"{s['badges']} badge{'s' * (s['badges'] != 1)}",
                  f"{len(s['party'])} in party" + (f" · {s['boxed']} boxed" if s["boxed"] else "")):
            self.stats_box.addWidget(label(t, "chip"))
        for i, slot in enumerate(self.slots):
            slot.set_mon(s["party"][i] if i < len(s["party"]) else None)
        if not s["party"]:
            self.no_save.setText("No Pokémon yet: this is the start of the run.")
            self.no_save.show()

    def _refresh_template(self):
        tpl = self.store.path("template_save")
        problem = runs.template_problem(tpl)
        if problem:
            self.template_state.setText(f"⚠  Bianca save: {problem}. Fix it in Settings.")
            self.template_state.setObjectName("warn")
        else:
            s = runs.save_summary(tpl)
            self.template_state.setText(f"✓  Bianca save ready ({s['playtime']} played, no Pokémon)")
            self.template_state.setObjectName("small")
        repolish(self.template_state)
        self.reset_btn.setEnabled(problem is None)

    def _refresh_history(self):
        while self.hist_lay.count():
            it = self.hist_lay.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        hist = self.store.state["history"]
        if not hist:
            self.hist_lay.addWidget(label("No past runs yet. When you reset, the run you're leaving shows up here "
                                          "and can be restored.", "muted", wrap=True))
        for h in hist:
            self.hist_lay.addWidget(self._history_row(h))
        self.hist_lay.addStretch(1)

    def _history_row(self, h):
        row = QFrame()
        row.setObjectName("row")
        lay = QHBoxLayout(row)
        lay.setContentsMargins(14, 9, 10, 9)
        lay.setSpacing(14)
        lay.addWidget(label(f"Run {h['run']}", "h3"))
        info = QVBoxLayout()
        info.setSpacing(1)
        s = h.get("summary")
        bits = [f"{fmt_time(h.get('started'), False)} → {fmt_time(h.get('ended'), False)}"]
        if s:
            bits += [f"{s['playtime']} played", f"{s['badges']} badge{'s' * (s['badges'] != 1)}"]
        info.addWidget(label("  ·  ".join(bits), "muted", wrap=True))
        party = ", ".join(f"{m['name']} {m['level']}" for m in (s or {}).get("party", [])) or "no Pokémon"
        info.addWidget(label(party, "small", wrap=True))
        code = label(h.get("code") or "code unknown, so its ROM was kept", "small", wrap=True)
        code.setStyleSheet('font-family: "Cascadia Mono", "Consolas"; font-size: 8.5pt;' if h.get("code") else "")
        info.addWidget(code)
        for i in range(info.count()):   # let text wrap instead of widening the row
            info.itemAt(i).widget().setMinimumWidth(1)
        lay.addLayout(info, 1)
        can = bool(h.get("save")) and (bool(h.get("code")) or h.get("has_rom"))
        rb = button("Restore", "small", lambda _=False, e=h: self.restore(e),
                    tip="Bring this run back. Your current run moves to Past runs first."
                    if can else "This run can't be rebuilt (no save, or no code and no ROM).")
        rb.setEnabled(can)
        lay.addWidget(rb)
        lay.addWidget(button("Folder", "small", lambda _=False, p=h["folder"]: self.open_path(p)))
        return row

    def _check_fingerprint(self):
        """Fingerprint = CRC32 of the game ROM, recomputed (0.5 s) only when the file changes.
        If the ROM changed outside the launcher, its stored share code no longer applies."""
        st, rom = self.store.state, self.store.path("play_rom")
        try:
            stat = rom.stat()
        except OSError:
            self.fp.setText("ROM missing")
            return
        key = [stat.st_size, stat.st_mtime_ns]
        if st.get("fingerprint_key") == key and st.get("fingerprint"):
            self.fp.setText(st["fingerprint"])
            return
        if self._fp_job:
            return
        self.fp.setText("checking…")

        def done(crc):
            self._fp_job = None
            if self.busy:
                return
            if st.get("code") and st.get("fingerprint") and crc != st["fingerprint"]:
                st["code"] = None
                self.flash("Your ROM was changed outside the launcher, so the old share code was cleared.", 9000)
            st["fingerprint"], st["fingerprint_key"] = crc, key
            self.store.save()
            self.refresh_all()
        self._fp_job = self.run_task(lambda step, line: rando.file_crc32(rom), done,
                                     lambda e: (setattr(self, "_fp_job", None), self.fp.setText("unreadable")))

    # ---------- actions ----------

    def run_task(self, fn, ok, fail=None):
        t = Task(fn, self)
        t.succeeded.connect(ok)
        t.failed.connect(fail or (lambda e: self.flash(e)))
        t.finished.connect(lambda: self._tasks.discard(t))
        self._tasks.add(t)
        t.start()
        return t

    def flash(self, text, ms=5000):
        self.status.setText(text)
        self._status_timer.start(ms)

    def set_cfg(self, key, value):
        self.store.config[key] = value
        self.store.save()
        exe = self.store.path("melonds_exe")
        if exe.exists() and not melon.running(exe):
            if self._apply_profile():
                self.flash("melonDS settings updated.")
        self.refresh_all()

    def _apply_profile(self):
        exe = self.store.path("melonds_exe")
        try:
            return melon.apply_profile(exe, self.store.config) if exe.exists() else {}
        except OSError as e:
            self.flash(f"Couldn't update melonDS settings: {e}")
            return {}

    def play(self):
        exe, rom = self.store.path("melonds_exe"), self.store.path("play_rom")
        procs = melon.running(exe) if exe.exists() else []
        if procs:
            if not melon.bring_to_front(procs[0].pid):
                self.flash("melonDS is running but its window couldn't be focused.")
            return
        for what, p in (("melonDS", exe), ("Game ROM", rom)):
            if not p.exists():
                return self.warn(f"{what} not found", f"{p}\n\nFix it in Settings.")
        self._apply_profile()
        melon.launch(exe, rom)
        self.flash("Starting melonDS…")

    def copy_code(self):
        QGuiApplication.clipboard().setText(self.store.state.get("code") or "")
        self.copy_btn.setText("Copied ✓")
        QTimer.singleShot(1500, lambda: self.copy_btn.setText("Copy"))

    def open_path(self, p):
        p = Path(p)
        if p.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(p)))
        else:
            self.flash(f"Not found: {p}")

    def open_runs_folder(self):
        d = self.store.path("runs_dir")
        d.mkdir(parents=True, exist_ok=True)
        self.open_path(d)

    def warn(self, title, text):
        box = QMessageBox(QMessageBox.Icon.Warning, title, text, QMessageBox.StandardButton.Ok, self)
        dark_titlebar(box)
        box.exec()

    def open_settings(self):
        from .dialogs import SettingsDialog
        if SettingsDialog(self).exec():
            self.store.save()
            self._save_sig = None
            if not melon.running(self.store.path("melonds_exe")):
                self._apply_profile()
            self.refresh_all()

    def open_set_code(self):
        from .dialogs import SetCodeDialog
        if SetCodeDialog(self).exec():
            self.refresh_all()

    def open_reset(self):
        from .dialogs import ResetDialog
        ResetDialog(self).exec()
        self.refresh_all()

    def restore(self, entry):
        from .dialogs import ResetDialog, confirm
        cur = self.summary
        now = f"Run {self.store.state['run']}" + (f" ({cur['playtime']} played)" if cur else "")
        if confirm(self, f"Restore Run {entry['run']}?",
                   f"{now} moves to Past runs first, so you can switch back to it later.\n\n"
                   "melonDS will be closed: save in game first if you want to keep recent progress.",
                   f"Restore Run {entry['run']}"):
            ResetDialog(self, restoring=entry).exec()
            self.refresh_all()

    def showEvent(self, e):
        super().showEvent(e)
        dark_titlebar(self)
        if not getattr(self, "_identity_set", False):
            self._identity_set = True
            pyw = config.ROOT / ".venv" / "Scripts" / "pythonw.exe"
            exe = pyw if pyw.exists() else Path(sys.executable)
            try:   # lets a pin made from the running window relaunch the launcher, with its icon
                winshell.set_window_identity(int(self.winId()),
                                             f'"{exe}" "{config.ROOT / "BB2 Soul Link.pyw"}"',
                                             "BB2 Soul Link", f"{ICON_FILE},0")
            except OSError:
                pass


def main():
    try:   # our own taskbar identity instead of Python's (must be set before any window)
        winshell.set_process_app_id()
    except Exception:
        pass
    app = QApplication(sys.argv)
    app.setApplicationName("BB2 Soul Link")
    try:
        store = config.Store()
    except config.ConfigError as e:
        QMessageBox.critical(None, "BB2 Soul Link", str(e))
        sys.exit(1)
    app.setStyleSheet(stylesheet(store.data_dir / "ui"))
    app.setWindowIcon(app_icon())
    win = MainWindow(store)
    shot = os.environ.get("BB2SL_SHOT")
    if shot:
        win.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
    win.show()
    if shot:   # dev aid: BB2SL_SHOT=out.png [BB2SL_SHOT_VIEW=main|settings|options|reset|progress]
        from .dialogs import dev_screenshot
        QTimer.singleShot(2500, lambda: dev_screenshot(win, shot, os.environ.get("BB2SL_SHOT_VIEW", "main")))
    sys.exit(app.exec())
