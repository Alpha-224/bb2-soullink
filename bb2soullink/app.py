"""The launcher's main window."""
from __future__ import annotations

import os
import sys
from pathlib import Path

from PySide6.QtCore import QObject, QPointF, QRect, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QGuiApplication, QImage, QLinearGradient, QPainter, QPen, QPixmap
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import (QApplication, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMainWindow,
                               QMessageBox, QScrollArea, QSizePolicy, QToolTip, QVBoxLayout, QWidget)

from . import config, melon, rando, runs, updates, winshell
from .dock import BattleDock
from .ui_kit import (ALIGN_LEFT, ALIGN_RIGHT, EMPTY, EMPTY_EDGE, FAINT_BOTTOM, FAINT_TOP, FEMALE, ICON_FILE, INK,
                     INK_SHADOW, LABEL_BLUE, MALE, SHADOW, SLOT_BOTTOM, SLOT_EDGE, SLOT_TOP, SOFT, WHITE, Backdrop,
                     Badges, Bar, ChoiceRow, HoverTips, MessageBox, OctButton, RunTag, Tab, Task, Text, ValueRow,
                     app_icon, box, dark_titlebar, draw_glyph, draw_hp_bar, fmt_span, fmt_time, key, load_fonts,
                     logo_pixmap, panel, pfont, set_placeholder_color, shadow_text, slant_poly, stylesheet)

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


def mon_dex(m: dict):
    """National Dex number of a party entry (older run records have only the save's species)."""
    if m.get("dex"):
        return m["dex"]
    return runs.national_dex(m["species"]) if m.get("species") else None


class PartySlot(QWidget):
    """A party panel from Black 2's party screen: sprite, name, HP bar, level and HP."""
    H, SPRITE = 58, 48

    def __init__(self, sprites: Sprites):
        super().__init__()
        self.sprites = sprites
        self.mon, self._dex, self._pix = None, None, None
        self.setFixedHeight(self.H)
        self.setMinimumWidth(200)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_mon(self, mon):
        self.mon = mon
        self.setToolTip(mon["species_name"] if mon and mon["species_name"] != mon["name"] else "")
        dex = mon_dex(mon) if mon else None
        if dex != self._dex:
            self._dex, self._pix = dex, None    # never leave the previous Pokémon up while this one loads
            if dex is not None:
                self.sprites.get(dex, lambda img, d=dex: self._got(img, d))
        self.update()

    def _got(self, img, dex):
        try:
            if dex == self._dex:
                self._pix = scaled_sprite(img, self.SPRITE, self.SPRITE + 2, self.devicePixelRatioF())
                self.update()
        except RuntimeError:   # the slot was deleted while the sprite downloaded
            pass

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h, m = self.width(), self.height(), self.mon
        s = h * 0.25
        if m is None:
            p.setPen(QPen(QColor(EMPTY_EDGE), 2))
            p.setBrush(QColor(EMPTY))
            p.drawPolygon(slant_poly(w, h))
            return
        hp, hp_max = m.get("hp"), m.get("hp_max")
        fainted = bool(hp_max) and hp == 0
        g = QLinearGradient(0, 0, 0, h)
        g.setColorAt(0, QColor(FAINT_TOP if fainted else SLOT_TOP))
        g.setColorAt(1, QColor(FAINT_BOTTOM if fainted else SLOT_BOTTOM))
        p.setPen(QPen(QColor(SLOT_EDGE), 2))
        p.setBrush(g)
        p.drawPolygon(slant_poly(w, h))

        x0 = int(s * 0.5) + 6
        if self._pix is not None:
            dpr = self._pix.devicePixelRatio()
            pw, ph = self._pix.width() / dpr, self._pix.height() / dpr
            p.drawPixmap(QPointF(x0 + (self.SPRITE - pw) / 2, (h - ph) / 2), self._pix)
        tx = x0 + self.SPRITE + 8
        right = int(w - s - 10)

        # name, then the gender mark
        p.setFont(pfont(17))
        fm = p.fontMetrics()
        name = fm.elidedText(m["name"], Qt.TextElideMode.ElideRight, right - tx - 16)
        shadow_text(p, QRect(tx, 3, right - tx, 21), ALIGN_LEFT, name, WHITE)
        if m.get("gender"):
            female = m["gender"] == "F"
            draw_glyph(p, "female" if female else "male", tx + fm.horizontalAdvance(name) + 5, 7, 1.6,
                       FEMALE if female else MALE, SHADOW)

        draw_hp_bar(p, tx, 27, right, (hp / hp_max) if hp_max else 1.0)

        # level and HP numbers
        p.setFont(pfont(14))
        line = QRect(tx, 36, right - tx, 19)
        if m.get("level"):
            shadow_text(p, line, ALIGN_LEFT, f"Lv.{m['level']}", WHITE)
        if hp_max:
            shadow_text(p, line, ALIGN_RIGHT, f"{hp}/{hp_max}", WHITE)


class ContinueBox(QFrame):
    """Player, play time, badges and box: laid out like the game's Continue screen."""

    def __init__(self):
        super().__init__()
        self.setObjectName("box")
        g = QGridLayout(self)
        g.setContentsMargins(14, 6, 14, 6)
        g.setHorizontalSpacing(14)
        g.setVerticalSpacing(3)
        self.player, self.time, self.boxed = (Text("", 16, INK, INK_SHADOW) for _ in range(3))
        self.badges = Badges()
        for r, c, name, w in ((0, 0, "PLAYER", self.player), (0, 2, "BADGES", self.badges),
                              (1, 0, "TIME", self.time), (1, 2, "BOX", self.boxed)):
            g.addWidget(Text(name, 16, LABEL_BLUE, INK_SHADOW), r, c)
            g.addWidget(w, r, c + 1)
        g.setColumnStretch(1, 1)
        g.setColumnStretch(3, 1)

    def show_summary(self, s):
        self.player.setText((s["trainer"] or "Trainer") if s else "—")
        self.time.setText(s["playtime"] if s else "—")
        self.badges.set(s["badges"] if s else 0)
        self.boxed.setText(f"{s['boxed']} Pokémon" if s else "—")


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
        self.updater = updates.Updater()
        self._flash_text, self._hover_text, self._idle = "", "", ("", False)
        self.sprites = Sprites(store.sprite_dir, self)
        self.tips = HoverTips(self._hovered, self)

        self.setWindowTitle("BB2 Soul Link")
        self.setWindowIcon(app_icon())
        self.resize(960, 660)
        self.setMinimumSize(900, 620)

        root = Backdrop()
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        bar = Bar("SOUL LINK", logo=logo_pixmap(30, self.devicePixelRatioF()), sub="Boundless Black 2")
        self.update_btn = key("UPDATE", self.update_now)
        self.update_btn.hide()
        bar.add(self.update_btn)
        self.run_tag = RunTag()
        bar.add(self.run_tag)
        bar.add(key("OPTIONS", self.open_settings))
        outer.addWidget(bar)

        body = QHBoxLayout()
        body.setContentsMargins(16, 14, 16, 0)
        body.setSpacing(22)
        body.addLayout(self._left(), 1)
        body.addWidget(self._right())
        outer.addLayout(body, 1)

        self.msg = MessageBox(17)
        foot = QVBoxLayout()
        foot.setContentsMargins(14, 10, 14, 12)
        foot.addWidget(self.msg)
        outer.addLayout(foot)

        self._panel_problem = ""
        self.dock = BattleDock(lambda: store.path("melonds_exe"), lambda: store.path("play_rom"), self.run_task, self)
        self.dock.problem.connect(self._on_panel_problem)
        self._flash_timer = QTimer(self, singleShot=True, timeout=self._end_flash)
        self.poll = QTimer(self, interval=1500, timeout=self.refresh_live)
        self.poll.start()
        self.refresh_all()
        if config.FROZEN:
            QTimer.singleShot(3000, self.check_updates)

    # ---------- layout ----------

    def _left(self):
        v = QVBoxLayout()
        v.setSpacing(0)
        self.cont = ContinueBox()
        v.addWidget(self.cont)

        grid = QGridLayout()
        grid.setContentsMargins(6, 12, 6, 0)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(8)
        self.slots = [PartySlot(self.sprites) for _ in range(6)]
        for i, slot in enumerate(self.slots):
            grid.addWidget(slot, i // 2, i % 2)
        v.addLayout(grid)
        v.addSpacing(16)

        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(Tab("SHARE CODE"))
        self.code = QLineEdit()
        self.code.setReadOnly(True)
        self.code.setPlaceholderText("unknown")
        set_placeholder_color(self.code)
        self.code.setFont(pfont(16))
        row.addWidget(self.code, 1)
        self.copy_btn = key("COPY", self.copy_code)
        self.setcode_btn = key("SET", self.open_set_code)
        row.addWidget(self.copy_btn)
        row.addWidget(self.setcode_btn)
        v.addLayout(row)
        v.addSpacing(8)

        row = QHBoxLayout()
        row.setSpacing(10)
        fp_tab = Tab("ROM CHECK")
        row.addWidget(fp_tab)
        self.fp = Text("", 16, WHITE, select=True)
        row.addWidget(self.fp)
        row.addStretch(1)
        tip = ("CRC32 of the ROM you play. Your partner's should be the same, "
               "which proves you're both playing the identical game.")
        for w in (fp_tab, self.fp):
            self.tips.watch(w, tip)
        v.addLayout(row)
        self.code_hint = Text("Paste the code the randomizer showed for this ROM, so this run can be rebuilt "
                              "later. Without it, a reset keeps this run's 512 MB ROM in Past runs.",
                              13, SOFT, wrap=True)
        v.addSpacing(6)
        v.addWidget(self.code_hint)
        v.addSpacing(14)

        row = QHBoxLayout()
        row.addWidget(Tab("PAST RUNS"))
        row.addStretch(1)
        row.addWidget(key("FOLDER", self.open_runs_folder, "Open the Past runs folder"))
        v.addLayout(row)
        v.addSpacing(6)
        self.hist_area = QScrollArea()
        self.hist_area.setWidgetResizable(True)
        self.hist_area.setFrameShape(QFrame.Shape.NoFrame)
        self.hist_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.hist_inner = QWidget()
        self.hist_lay = QVBoxLayout(self.hist_inner)
        self.hist_lay.setContentsMargins(0, 0, 0, 0)
        self.hist_lay.setSpacing(6)
        self.hist_area.setWidget(self.hist_inner)
        self.hist_area.setMinimumHeight(44)
        v.addWidget(self.hist_area, 1)
        return v

    def _right(self):
        w = QWidget()
        w.setFixedWidth(320)
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.play_btn = OctButton("PLAY", "go", 28, 62, self.play)
        v.addWidget(self.play_btn)
        v.addSpacing(14)
        cfg = self.store.config
        self.mode = ChoiceRow("GRAPHICS", [("speed", "SPEED"), ("hd", "HD")], cfg["speed_mode"])
        self.mode.changed.connect(lambda k: self.set_cfg("speed_mode", k))
        self.turbo = ChoiceRow("TURBO", [(k, t.upper()) for k, t in melon.TURBO_CHOICES], cfg["turbo"])
        self.turbo.changed.connect(lambda k: self.set_cfg("turbo", k))
        self.turbo_key = ValueRow("TURBO KEY")
        self.panel_row = ChoiceRow("BATTLE PANEL", [(True, "ON"), (False, "OFF")], cfg["battle_panel"])
        self.panel_row.changed.connect(lambda k: self.set_cfg("battle_panel", k))
        self.tips.watch(self.turbo, "The fastest melonDS may run while turbo is on.")
        self.tips.watch(self.turbo_key, "Set in melonDS under Config, Input and hotkeys.")
        self.tips.watch(self.panel_row, "In battles, shows what every move would do and both sides' boosts, in melonDS's "
                        "black areas. It only knows what you've seen. Keep this launcher open for it.")
        v.addWidget(panel([self.mode, self.turbo, self.turbo_key, self.panel_row]))
        v.addSpacing(16)
        self.reset_btn = OctButton("RESET RUN", "stop", 19, 46, self.open_reset)
        v.addWidget(self.reset_btn)
        v.addSpacing(7)
        self.after = Text("", 14, SOFT, wrap=True,
                          align=Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        v.addWidget(self.after)
        v.addStretch(1)
        return w

    # ---------- the message box ----------

    def _hovered(self, text):
        self._hover_text = text
        self._show_message()

    def _on_panel_problem(self, text):
        self._panel_problem = text
        self.refresh_live()

    def _end_flash(self):
        self._flash_text = ""
        self._show_message()

    def flash(self, text, ms=5000):
        self._flash_text = text
        self._flash_timer.start(ms)
        self._show_message()

    def _show_message(self):
        if self._hover_text:
            self.msg.say(self._hover_text)
        elif self._flash_text:
            self.msg.say(self._flash_text)
        else:
            self.msg.say(*self._idle)

    # ---------- refresh ----------

    def refresh_all(self):
        st, cfg = self.store.state, self.store.config
        self.run_tag.set(st["run"])
        self.run_tag.setToolTip(f"Started {fmt_time(st['started'])}" if st.get("started") else "")
        code = st.get("code")
        self.code.setText(code or "")
        self.copy_btn.setVisible(bool(code))
        first = runs.is_first(self.store)
        self.setcode_btn.setText("EDIT" if code else "SET")
        self.setcode_btn.setVisible(not first)
        self.code.setPlaceholderText("made with your first run" if first else "unknown")
        self.code_hint.setVisible(not code and not first)
        self.mode.set(cfg["speed_mode"])
        self.turbo.set(cfg["turbo"])
        self.panel_row.set(cfg["battle_panel"])
        if cfg["battle_panel"]:
            self.dock.turn_on()
        else:
            self.dock.turn_off()
        self.tips.watch(self.mode, self._mode_text())
        self.reset_btn.setText(f"START RUN {st['run']}" if first else "RESET RUN")
        self.tips.watch(self.reset_btn, "Make your first game from the Bianca save and a freshly randomized ROM."
                        if first else "Start again from the Bianca save with a freshly randomized ROM.")
        self.after.setText("Makes your randomized game." if first else "Your current save moves to Past runs.")
        self._refresh_history()
        self.refresh_live(force=True)
        self._check_fingerprint()

    def _mode_text(self):
        cfg = self.store.config
        return ("SPEED: the fastest turbo (about 6–8×), at the DS's own sharp pixels."
                if cfg["speed_mode"] == "speed" else
                f"HD: smooth {cfg['hd_scale']}× graphics, but a slower turbo.")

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
        self.play_btn.setText("BACK TO GAME" if running else "PLAY")
        self.play_btn.setToolTip("Bring melonDS to the front" if running else "")
        self.turbo_key.value.setText(melon.turbo_keys(exe) if exe.exists() else "—")
        # the live save: re-read only when melonDS writes it
        sav = melon.save_path(exe, rom)
        try:
            sig = (str(sav), sav.stat().st_mtime_ns)
        except OSError:
            sig = (str(sav), None)
        if force or sig != self._save_sig:
            self._save_sig = sig
            self.summary = runs.save_summary(sav) if sig[1] else None
            self._show_summary()
        if force or not hasattr(self, "_tpl_problem"):
            self._tpl_problem = runs.template_problem(self.store.path("template_save"))
            self._missing = self.store.missing()
            self.reset_btn.setEnabled(self._tpl_problem is None and not self._missing)
        self._idle = self._idle_message(running, exe, sav)
        self._show_message()

    def _idle_message(self, running, exe, sav):
        if self._missing:
            names = {"melonds_exe": "melonDS", "randomizer_exe": "the BB2 Randomizer", "base_rom": "your base ROM",
                     "template_save": "the Bianca save"}
            return ("Not found yet: " + ", ".join(names[k] for k in self._missing)
                    + ". Open OPTIONS, then SETUP."), True
        if self._tpl_problem:
            return f"The Bianca save can't be used: {self._tpl_problem}. Fix it in OPTIONS.", True
        if running and self._panel_problem:
            return self._panel_problem, True
        if running and melon.pending_profile(exe, self.store.config):
            return "melonDS is running. Your new settings apply the next time it starts.", False
        if self.updater.version and not running:
            return f"Version {self.updater.version} is ready. Press UPDATE to restart into it.", False
        if runs.is_first(self.store):
            return f"Ready for your first run! Press {self.reset_btn.text()}.", False
        if not self.summary:
            if sav.exists():
                return "The save couldn't be read (melonDS may be writing it).", False
            return f"No save yet. melonDS makes {sav.name} when you save in game.", False
        if not self.summary["party"]:
            return ("melonDS is running. " if running else "") + "No Pokémon yet: this is the start of the run.", False
        return ("melonDS is running." if running else "melonDS is closed. Ready to play!"), False

    def _show_summary(self):
        s = self.summary
        self.cont.show_summary(s)
        party = s["party"] if s else []
        for i, slot in enumerate(self.slots):
            slot.set_mon(party[i] if i < len(party) else None)

    def _refresh_history(self):
        while self.hist_lay.count():
            it = self.hist_lay.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        hist = self.store.state["history"]
        if not hist:
            self.hist_lay.addWidget(Text("None yet. When you reset, the run you leave is kept here and can be "
                                         "restored.", 14, SOFT, wrap=True))
        for h in hist:
            self.hist_lay.addWidget(self._history_row(h))
        self.hist_lay.addStretch(1)

    def _history_row(self, h):
        row, outer = box("row", (12, 3, 5, 3))
        lay = QHBoxLayout()
        lay.setSpacing(12)
        outer.addLayout(lay)
        s = h.get("summary") or {}
        lay.addWidget(Text(f"RUN {h['run']}", 15, INK, INK_SHADOW))
        lay.addWidget(Text(fmt_span(h.get("started"), h.get("ended")), 14, INK, INK_SHADOW))
        if s.get("playtime"):
            lay.addWidget(Text(s["playtime"], 14, INK, INK_SHADOW))
        party = s.get("party") or []
        if party:
            icons = QHBoxLayout()
            icons.setSpacing(0)
            for m in party:
                icons.addWidget(self._mini_sprite(m))
            lay.addLayout(icons)
        else:
            lay.addWidget(Text("no Pokémon", 14, "#6a7487", None))
        lay.addStretch(1)
        can = bool(h.get("save")) and (bool(h.get("code")) or h.get("has_rom"))
        rb = key("RESTORE", lambda _=False, e=h: self.restore(e),
                 "Bring this run back. Your current run moves to Past runs first."
                 if can else "This run can't be rebuilt (no save, or no code and no ROM).")
        rb.setEnabled(can)
        lay.addWidget(rb)
        lay.addWidget(key("FOLDER", lambda _=False, p=h["folder"]: self.open_path(p), "Open this run's folder"))
        bits = [f"Run {h['run']}: {fmt_time(h.get('started'))} to {fmt_time(h.get('ended'))}"]
        if s:
            n = s.get("badges", 0)
            bits.append(f"{s.get('playtime', '?')} played, {n} badge{'s' * (n != 1)}")
        if party:
            bits.append(", ".join(f"{m['name']} Lv.{m.get('level') or '?'}" for m in party))
        bits.append(h.get("code") or "Code unknown, so its ROM was kept.")
        row.setToolTip("\n".join(bits))
        return row

    def _mini_sprite(self, m):
        lb = QLabel()
        lb.setFixedSize(28, 28)
        lb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        dex = mon_dex(m)

        def show(img, label=lb):
            try:
                label.setPixmap(scaled_sprite(img, 26, 26, label.devicePixelRatioF()))
            except RuntimeError:   # the row was rebuilt while the sprite downloaded
                pass
        if dex:
            self.sprites.get(dex, show)
        return lb

    def _check_fingerprint(self):
        """Fingerprint = CRC32 of the game ROM, recomputed (0.5 s) only when the file changes.
        If the ROM changed outside the launcher, its stored share code no longer applies."""
        st, rom = self.store.state, self.store.path("play_rom")
        try:
            stat = rom.stat()
        except OSError:
            self.fp.setText("no ROM yet" if runs.is_first(self.store) else "ROM missing")
            return
        k = [stat.st_size, stat.st_mtime_ns]
        if st.get("fingerprint_key") == k and st.get("fingerprint"):
            self.fp.setText(st["fingerprint"])
            return
        if self._fp_job:
            return
        self.fp.setText("checking...")

        def done(crc):
            self._fp_job = None
            if self.busy:
                return
            if st.get("code") and st.get("fingerprint") and crc != st["fingerprint"]:
                st["code"] = None
                self.flash("Your ROM was changed outside the launcher, so the old share code was cleared.", 9000)
            st["fingerprint"], st["fingerprint_key"] = crc, k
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

    def set_cfg(self, k, value):
        self.store.config[k] = value
        self.store.save()
        exe = self.store.path("melonds_exe")
        if exe.exists() and not melon.running(exe):
            self._apply_profile()
        self.refresh_all()
        if k == "speed_mode":
            self.flash(self._mode_text())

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
                self.flash("melonDS is running but its window couldn't be brought to the front.")
            return
        if exe.exists() and runs.is_first(self.store):
            return self.flash(f"There's no game to play yet. Press {self.reset_btn.text()} to make one.")
        for what, p in (("melonDS", exe), ("The game ROM", rom)):
            if not p.exists():
                return self.warn(f"{what} wasn't found", f"{p}\n\nFix it in OPTIONS.")
        self._apply_profile()
        melon.launch(exe, rom)
        self.flash("Starting melonDS...")

    def copy_code(self):
        QGuiApplication.clipboard().setText(self.store.state.get("code") or "")
        self.copy_btn.setText("COPIED")
        QTimer.singleShot(1500, lambda: self.copy_btn.setText("COPY"))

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
        from .dialogs import tell
        tell(self, title, text)

    def open_settings(self):
        from .dialogs import SettingsDialog
        if SettingsDialog(self).exec():
            self.store.save()
            self._save_sig = None
            if not melon.running(self.store.path("melonds_exe")):
                self._apply_profile()
            self.refresh_all()

    def open_setup(self):
        from .setup import SetupDialog
        SetupDialog(self).exec()
        self._save_sig = None
        self.refresh_all()

    def check_updates(self, report=lambda text, warn=False: None):
        """Looks for a new version and downloads it, without getting in the way.
        report: told how it went (used by OPTIONS; the check at startup stays quiet)."""
        def done(version):
            if version:
                self.update_btn.setText(f"UPDATE TO {version}")
                self.update_btn.show()
                self.refresh_live()
                report(f"Version {version} is downloaded. Close OPTIONS and press UPDATE to restart into it.")
            else:
                report("You have the newest version.")
        self.run_task(lambda step, line: self.updater.check(), done,
                      lambda e: report(f"Couldn't check for updates: {e}", True))

    def update_now(self):
        if self.busy:
            return
        others = updates.others_running()
        if melon.running(self.store.path("melonds_exe")) or others:
            what = "melonDS" if not others or "melonds.exe" in [n.lower() for n in others] else others[0]
            return self.flash(f"Save in game and close {what} first, then press UPDATE again.")
        try:
            self.updater.restart_into_it()
        except Exception as e:      # the updater reports every problem as a plain exception
            return self.flash(f"The update couldn't start: {e}")
        QApplication.instance().quit()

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
                   f"RESTORE RUN {entry['run']}"):
            ResetDialog(self, restoring=entry).exec()
            self.refresh_all()

    def closeEvent(self, e):
        self.dock.turn_off()
        super().closeEvent(e)

    def showEvent(self, e):
        super().showEvent(e)
        dark_titlebar(self)
        if not getattr(self, "_identity_set", False):
            self._identity_set = True
            pyw = config.ROOT / ".venv" / "Scripts" / "pythonw.exe"
            exe = pyw if pyw.exists() else Path(sys.executable)
            command = f'"{exe}"' if config.FROZEN else f'"{exe}" "{config.ROOT / "BB2 Soul Link.pyw"}"'
            try:   # lets a pin made from the running window relaunch the launcher, with its icon
                winshell.set_window_identity(int(self.winId()), command, "BB2 Soul Link", f"{ICON_FILE},0")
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
    load_fonts()
    app.setFont(pfont(15))
    QToolTip.setFont(pfont(14))
    app.setStyleSheet(stylesheet())
    app.setWindowIcon(app_icon())
    win = MainWindow(store)
    shot = os.environ.get("BB2SL_SHOT")
    if shot:
        win.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
    win.show()
    if shot:   # dev aid: BB2SL_SHOT=out.png [BB2SL_SHOT_VIEW=main|settings|options|reset|progress|...]
        from .dialogs import dev_screenshot
        QTimer.singleShot(2500, lambda: dev_screenshot(win, shot, os.environ.get("BB2SL_SHOT_VIEW", "main")))
    elif store.is_new:
        QTimer.singleShot(200, win.open_setup)
    sys.exit(app.exec())
