"""Reset/Restore, Settings, randomizer options and share-code dialogs."""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QComboBox, QDialog, QFileDialog, QFrame,
                               QGridLayout, QHBoxLayout, QLineEdit, QMessageBox, QPlainTextEdit,
                               QRadioButton, QSpinBox, QStackedWidget, QVBoxLayout, QWidget)

from . import config, melon, rando, runs
from .ui_kit import (Task, button, chips_widget, dark_titlebar, hline, label, repolish)


class Dialog(QDialog):
    def __init__(self, parent, title):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(26, 22, 26, 20)
        self.lay.setSpacing(10)

    def showEvent(self, e):
        super().showEvent(e)
        dark_titlebar(self)

    def buttons(self, *btns, left=()):
        row = QHBoxLayout()
        for b in left:
            row.addWidget(b)
        row.addStretch(1)
        for b in btns:
            row.addWidget(b)
        self.lay.addSpacing(6)
        self.lay.addLayout(row)


def confirm(parent, title, text, ok_text) -> bool:
    box = QMessageBox(parent)
    box.setWindowTitle(title)
    box.setText(f"<b style='font-size:12pt'>{title}</b>")
    box.setInformativeText(text)
    ok = box.addButton(ok_text, QMessageBox.ButtonRole.AcceptRole)
    ok.setObjectName("dangerFill")
    box.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
    dark_titlebar(box)
    box.exec()
    return box.clickedButton() is ok


class ClickFrame(QFrame):
    clicked = Signal()

    def mousePressEvent(self, e):
        self.clicked.emit()
        super().mousePressEvent(e)


# ---------------- randomizer options ----------------

class OptionsDialog(Dialog):
    def __init__(self, parent, options: dict):
        super().__init__(parent, "Randomizer options")
        self.lay.addWidget(label("Randomizer options", "h2"))
        self.lay.addWidget(label("Used when you make a new seed. These are the same choices as in the BB2 "
                                 "Randomizer app, and your partner gets them automatically through the "
                                 "share code.", "muted", wrap=True))
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(5)
        self.boxes = {}
        for i, (key, text, tip) in enumerate(rando.TOGGLES):
            cb = QCheckBox(text.replace("&", "&&"))   # a lone & would become a shortcut marker
            cb.setChecked(bool(options.get(key)))
            self.boxes[key] = cb
            grid.addWidget(cb, i, 0)
            grid.addWidget(label(tip, "small"), i, 1)
        self.lay.addLayout(grid)
        self.lay.addSpacing(4)
        self.lay.addWidget(label("DIFFICULTY", "caption"))
        form = QGridLayout()
        form.setHorizontalSpacing(14)
        self.combos = {}
        for i, (key, text, names) in enumerate(rando.CHOICES):
            c = QComboBox()
            c.addItems(names)
            c.setCurrentIndex(int(options.get(key, 0)))
            self.combos[key] = c
            form.addWidget(label(text), i, 0)
            form.addWidget(c, i, 1)
        form.setColumnStretch(2, 1)
        self.lay.addLayout(form)
        self.buttons(button("Cancel", None, self.reject), button("Use these", "accent", self.accept),
                     left=[button("Randomizer defaults", "ghost", self.defaults)])

    def defaults(self):
        for k, cb in self.boxes.items():
            cb.setChecked(rando.DEFAULT_OPTIONS[k])
        for k, c in self.combos.items():
            c.setCurrentIndex(rando.DEFAULT_OPTIONS[k])

    def options(self) -> dict:
        o = {k: cb.isChecked() for k, cb in self.boxes.items()}
        o.update({k: c.currentIndex() for k, c in self.combos.items()})
        return o


# ---------------- settings ----------------

class SettingsDialog(Dialog):
    def __init__(self, main):
        super().__init__(main, "Settings")
        self.main, self.store = main, main.store
        cfg = self.store.config
        self.setMinimumWidth(760)
        self.lay.addWidget(label("Settings", "h2"))
        self.lay.addWidget(label("FILES", "caption"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(6)
        self.edits, self.marks = {}, {}
        for i, (key, text, kind) in enumerate(config.PATHS):
            e = QLineEdit(cfg[key])
            mark = label("")
            mark.setFixedWidth(18)
            e.textChanged.connect(lambda _t, k=key: self._check(k))
            self.edits[key], self.marks[key] = e, mark
            grid.addWidget(label(text), i, 0)
            grid.addWidget(e, i, 1)
            grid.addWidget(button("Browse…", "small", lambda _=False, k=key, kd=kind: self._browse(k, kd)), i, 2)
            grid.addWidget(mark, i, 3)
            self._check(key)
        grid.setColumnStretch(1, 1)
        self.lay.addLayout(grid)

        self.lay.addSpacing(6)
        self.lay.addWidget(label("RUN", "caption"))
        row = QHBoxLayout()
        row.addWidget(label("Current run number"))
        self.run = QSpinBox()
        self.run.setRange(1, 9999)
        self.run.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        self.run.setFixedWidth(80)
        self.run.setValue(int(self.store.state["run"]))
        row.addWidget(self.run)
        row.addWidget(label("  match the run counter on your Soul Link tracker", "small"))
        row.addStretch(1)
        self.lay.addLayout(row)

        self.lay.addSpacing(6)
        self.lay.addWidget(label("MELONDS", "caption"))
        row = QHBoxLayout()
        row.addWidget(label("HD mode resolution"))
        self.scale = QComboBox()
        for s in melon.HD_SCALES:
            self.scale.addItem(f"{s}×", s)
        self.scale.setCurrentIndex(max(0, self.scale.findData(int(cfg["hd_scale"]))))
        row.addWidget(self.scale)
        row.addWidget(label("  4× already fills a 1080p screen; higher only costs speed", "small"))
        row.addStretch(1)
        self.lay.addLayout(row)
        self.tab = QCheckBox("Tap Tab to switch turbo on and off (only if Tab isn't already bound in melonDS)")
        self.tab.setChecked(bool(cfg["tab_toggle"]))
        self.lay.addWidget(self.tab)
        self.lay.addWidget(label("The launcher sets JIT on, the renderer, the turbo limit and this key in melonDS. "
                                 "It only edits melonDS's settings while melonDS is closed.", "small", wrap=True))
        self.buttons(button("Cancel", None, self.reject), button("Save", "accent", self.save))

    def _check(self, key):
        p = Path(self.edits[key].text().strip())
        if key == "runs_dir":
            ok, tip = True, "exists" if p.exists() else "will be created"
        elif key == "play_rom":
            ok, tip = p.parent.exists(), "exists" if p.exists() else "will be created by the next reset"
        elif key == "template_save":
            problem = runs.template_problem(p)
            ok, tip = problem is None, problem or "a save from before the starter ✓"
        else:
            ok, tip = p.is_file(), "found" if p.is_file() else "not found"
        m = self.marks[key]
        m.setText("✓" if ok else "✕")
        m.setObjectName("ok" if ok else "bad")
        m.setToolTip(tip)
        self.edits[key].setToolTip(tip)
        repolish(m)

    def _browse(self, key, kind):
        cur = self.edits[key].text().strip()
        start = str(Path(cur).parent) if cur else str(Path.home())
        if kind == "dir":
            p = QFileDialog.getExistingDirectory(self, "Choose folder", cur or start)
        else:
            mode, filt = kind.split(":", 1)
            fn = QFileDialog.getSaveFileName if mode == "save" else QFileDialog.getOpenFileName
            p = fn(self, "Choose file", start, filt)[0]
        if p:
            self.edits[key].setText(str(Path(p)))

    def save(self):
        cfg = self.store.config
        for key, e in self.edits.items():
            cfg[key] = e.text().strip()
        cfg["hd_scale"] = int(self.scale.currentData())
        cfg["tab_toggle"] = self.tab.isChecked()
        self.store.state["run"] = self.run.value()
        self.accept()


# ---------------- this run's share code ----------------

class SetCodeDialog(Dialog):
    """Saves a share code for the current run, but only after proving it rebuilds
    exactly the ROM being played (same fingerprint)."""

    def __init__(self, main):
        super().__init__(main, "This run's share code")
        self.main, self.store = main, main.store
        self.setMinimumWidth(600)
        self.lay.addWidget(label("This run's share code", "h2"))
        self.lay.addWidget(label("Paste the code the randomizer showed when it made the ROM you're playing. "
                                 "With it, this exact game can be rebuilt any time, so a reset won't need "
                                 "to keep the 512 MB ROM.", "muted", wrap=True))
        self.edit = QLineEdit(self.store.state.get("code") or "")
        self.edit.setObjectName("codeEdit")
        self.edit.setPlaceholderText("BB2R7-123456789-100E7B-52C01A46")
        self.edit.textChanged.connect(self._validate)
        self.lay.addWidget(self.edit)
        self.msg = label("", "small", wrap=True)
        self.lay.addWidget(self.msg)
        self.go = button("Check and save", "accent", self.check)
        self.buttons(button("Cancel", None, self.reject), self.go)
        self._validate()

    def _validate(self):
        try:
            _, seed, o, crc = rando.parse_code(self.edit.text())
        except ValueError as e:
            self.msg.setText(str(e) if self.edit.text().strip() else "")
            self.msg.setObjectName("bad")
            self.go.setEnabled(False)
        else:
            self.msg.setText(f"Seed {seed} · " + ", ".join(rando.describe(o)))
            self.msg.setObjectName("small")
            self.go.setEnabled(True)
        repolish(self.msg)

    def check(self):
        code = self.edit.text().strip()
        cfg = self.store.config
        exe, base, rom = Path(cfg["randomizer_exe"]), Path(cfg["base_rom"]), Path(cfg["play_rom"])
        out = Path(tempfile.gettempdir()) / "bb2soullink-check.nds"
        self.go.setEnabled(False)
        self.edit.setEnabled(False)
        self.msg.setText("Rebuilding the ROM from this code to compare (about 5 seconds)…")
        self.msg.setObjectName("small")
        repolish(self.msg)

        def work(step, line):
            try:
                res = rando.run(exe, base, out, code)
            finally:
                out.unlink(missing_ok=True)
            return res, rando.file_crc32(rom)

        def done(r):
            res, mine = r
            if res["fingerprint"] == mine:
                self.store.state["code"] = res["code"]
                self.store.state["fingerprint"] = mine
                self.store.save()
                self.accept()
            else:
                self.msg.setText(f"✕  That code builds a different game (fingerprint {res['fingerprint']}, "
                                 f"yours is {mine}). Check the code, the options, and that the randomizer "
                                 "version matches the one that made this ROM.")
                self.msg.setObjectName("bad")
                repolish(self.msg)
                self.edit.setEnabled(True)
                self.go.setEnabled(True)

        def fail(e):
            self.msg.setText("✕  " + e)
            self.msg.setObjectName("bad")
            repolish(self.msg)
            self.edit.setEnabled(True)
            self.go.setEnabled(True)
        self.task = Task(work, self)
        self.task.succeeded.connect(done)
        self.task.failed.connect(fail)
        self.task.start()

    def reject(self):
        if getattr(self, "task", None) and self.task.isRunning():
            return
        super().reject()


# ---------------- reset / restore ----------------

SPIN = "◐◓◑◒"


class ResetDialog(Dialog):
    def __init__(self, main, restoring: dict | None = None):
        super().__init__(main, f"Restore Run {restoring['run']}" if restoring else "Reset run")
        self.main, self.store, self.restoring = main, main.store, restoring
        self.running = False
        self.base_crc = None
        self.setMinimumWidth(660)
        if not restoring:
            self.setMinimumHeight(730)
        self.options = dict(self.store.config.get("options") or self._current_options() or rando.DEFAULT_OPTIONS)
        self.stack = QStackedWidget()
        self.lay.addWidget(self.stack)
        self.stack.addWidget(self._setup_page())
        self.stack.addWidget(self._progress_page())
        self.spin_i = 0
        self.spinner = QTimer(self, interval=130, timeout=self._spin)
        if restoring:
            self.rows["randomize"][1].setText("Rebuild this run's ROM" if restoring.get("code")
                                              else "Bring back this run's ROM")
            self.rows["save"][1].setText("Put this run's save back")
            self.stack.setCurrentIndex(1)
            QTimer.singleShot(150, self.start)
        else:
            self._update_plan()
            exe_base = Path(self.store.config["base_rom"])
            if exe_base.exists():
                self._crc_task = Task(lambda s, l: rando.file_crc32(exe_base), self)
                self._crc_task.succeeded.connect(self._got_base_crc)
                self._crc_task.start()

    def _current_options(self):
        try:
            return rando.parse_code(self.store.state.get("code") or "")[2]
        except ValueError:
            return None

    # ----- setup page -----
    def _setup_page(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        n = self.store.state["run"]
        lay.addWidget(label("Reset run", "h2"))
        lay.addWidget(label(f"Run {n} ends here. Run {self._next_run()} starts from the Bianca save "
                            "with a freshly randomized ROM.", "muted", wrap=True))
        lay.addWidget(label("SEED", "caption"))
        self.opt_new, self.radio_new = self._choice("New random seed",
                                                "A fresh game. You'll get a code to send to your partner.")
        lay.addWidget(self.opt_new)
        self.opt_code, self.radio_code = self._choice("My partner's code",
                                                  "They randomized first? Use their code so you both play "
                                                  "the same game.")
        self.code_edit = QLineEdit()
        self.code_edit.setObjectName("codeEdit")
        self.code_edit.setMinimumHeight(38)
        self.code_edit.setPlaceholderText("Paste the share code, e.g. BB2R7-123456789-100E7B-52C01A46")
        self.code_edit.textChanged.connect(lambda: (self.radio_code.setChecked(True), self._update_plan()))
        self.opt_code.layout().addWidget(self.code_edit)
        self.code_msg = label("", "small", wrap=True)
        self.opt_code.layout().addWidget(self.code_msg)
        lay.addWidget(self.opt_code)
        self.seed_group = QButtonGroup(self)   # the radios sit in separate cards, so group them
        self.seed_group.addButton(self.radio_new)
        self.seed_group.addButton(self.radio_code)
        self.radio_new.setChecked(True)
        self.radio_new.toggled.connect(self._update_plan)

        head = QHBoxLayout()
        head.addWidget(label("RANDOMIZER OPTIONS", "caption"))
        head.addStretch(1)
        self.change_opts = button("Change…", "ghost", self._edit_options)
        head.addWidget(self.change_opts)
        lay.addLayout(head)
        self.chips_holder = QVBoxLayout()
        lay.addLayout(self.chips_holder)

        lay.addWidget(label("WHAT HAPPENS", "caption"))
        self.plan = label("", None, wrap=True)
        self.plan.setTextFormat(Qt.TextFormat.RichText)
        lay.addWidget(self.plan)
        self.launch_cb = QCheckBox("Start melonDS when it's done")
        self.launch_cb.setChecked(bool(self.store.config.get("launch_after_reset", True)))
        self.launch_cb.toggled.connect(self._update_plan)
        lay.addWidget(self.launch_cb)
        lay.addStretch(1)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(button("Cancel", None, self.reject))
        self.go = button("⟲  Reset run", "dangerFill", self.start)
        row.addWidget(self.go)
        lay.addSpacing(4)
        lay.addLayout(row)
        return page

    def _choice(self, title, sub):
        f = ClickFrame()
        f.setObjectName("option")
        lay = QVBoxLayout(f)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(4)
        r = QRadioButton(title)
        r.setStyleSheet("font-weight: 600;")
        lay.addWidget(r)
        s = label(sub, "small", wrap=True)
        s.setContentsMargins(25, 0, 0, 0)
        lay.addWidget(s)
        f.clicked.connect(lambda: r.setChecked(True))
        return f, r

    def _next_run(self):
        st = self.store.state
        return max([h["run"] for h in st["history"]] + [st["run"]]) + 1

    def _got_base_crc(self, crc):
        self.base_crc = crc
        self._update_plan()

    def _edit_options(self):
        d = OptionsDialog(self, self.options)
        if d.exec():
            self.options = d.options()
            self._update_plan()

    def _partner(self):
        """(options, error, warning) for the pasted code."""
        text = self.code_edit.text().strip()
        if not text:
            return None, "", None
        try:
            _, seed, o, crc = rando.parse_code(text)
        except ValueError as e:
            return None, str(e), None
        warn = None
        if crc and self.base_crc and crc != self.base_crc:
            warn = (f"⚠  Made from a different base ROM ({crc}, yours is {self.base_crc}), so your games "
                    "won't match. You both need the same patched v1.0.8 ROM.")
        return o, None, warn

    def _update_plan(self):
        new = self.radio_new.isChecked()
        for f, on in ((self.opt_new, new), (self.opt_code, not new)):
            f.setProperty("selected", on)
            repolish(f)
        if new:
            opts, err, warn = self.options, None, None
            self.code_msg.setText("")
        else:
            opts, err, warn = self._partner()
            if err:
                self.code_msg.setText(err)
                self.code_msg.setObjectName("bad")
            elif warn:
                self.code_msg.setText(warn)
                self.code_msg.setObjectName("warn")
            elif opts:
                self.code_msg.setText("✓  Valid code" + (", same base ROM as yours" if self.base_crc else ""))
                self.code_msg.setObjectName("ok")
            else:
                self.code_msg.setText("")
            repolish(self.code_msg)
        self.change_opts.setVisible(new)
        while self.chips_holder.count():
            w = self.chips_holder.takeAt(0).widget()
            if w:
                w.deleteLater()
        self.chips_holder.addWidget(chips_widget(rando.describe(opts)) if opts else
                                    label("They come from your partner's code.", "small"))
        self.go.setEnabled(bool(new or (opts and not err)))
        self.plan.setText(self._plan_html())

    def _plan_html(self):
        st, cfg = self.store.state, self.store.config
        exe, rom = Path(cfg["melonds_exe"]), Path(cfg["play_rom"])
        sav = melon.save_path(exe, rom)
        s = runs.save_summary(sav) if sav.exists() else None
        tpl = Path(cfg["template_save"])
        untouched = sav.exists() and tpl.exists() and sav.read_bytes() == tpl.read_bytes()
        running = bool(melon.running(exe)) if exe.exists() else False
        items = ["Build the new randomized ROM (about 5 seconds). <span style='color:#8b95a7'>If this fails, "
                 "nothing is changed.</span>"]
        items.append("Close melonDS. <span style='color:#ffb84d'>Anything since your last in-game save is "
                     "lost.</span>" if running else "melonDS is closed, nothing to close.")
        if untouched and not st.get("code"):
            items.append("Your save is still the untouched Bianca save. This run's ROM is kept in Past runs, "
                         "since its share code is unknown.")
        elif untouched:
            items.append("Your save is still the untouched Bianca save, so it's simply replaced.")
        elif s:
            keep = "" if st.get("code") else " Its ROM is kept too, since its share code is unknown."
            items.append(f"Move Run {st['run']}'s save ({s['playtime']} played, {len(s['party'])} in party) "
                         f"to Past runs.{keep}")
        elif sav.exists():
            items.append(f"Move Run {st['run']}'s save to Past runs.")
        else:
            items.append("There's no current save to keep.")
        items.append("Put the Bianca save in place and swap in the new ROM.")
        items.append("Start melonDS." if self.launch_cb.isChecked() else "Leave melonDS closed.")
        return "".join(f"<p style='margin:0 0 5px 0'><span style='color:#2f8cff; font-weight:700'>{i}</span>"
                       f"&nbsp;&nbsp;{t}</p>" for i, t in enumerate(items, 1))

    # ----- progress page -----
    def _progress_page(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        self.p_title = label("Resetting…", "h2")
        lay.addWidget(self.p_title)
        self.p_sub = label("", "muted", wrap=True)
        lay.addWidget(self.p_sub)
        self.rows = {}
        box = QVBoxLayout()
        box.setSpacing(7)
        for sid, text in runs.STEPS:
            r = QHBoxLayout()
            r.setSpacing(10)
            icon = label("○", "muted")
            icon.setFixedWidth(20)
            icon.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)
            col = QVBoxLayout()
            col.setSpacing(0)
            t = label(text)
            d = label("", "small", wrap=True)
            d.hide()
            col.addWidget(t)
            col.addWidget(d)
            r.addWidget(icon)
            r.addLayout(col, 1)
            box.addLayout(r)
            self.rows[sid] = (icon, t, d)
        lay.addLayout(box)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setFixedHeight(96)
        lay.addWidget(self.log)

        self.err = QFrame()
        self.err.setObjectName("errbox")
        el = QVBoxLayout(self.err)
        el.setContentsMargins(14, 10, 14, 10)
        self.err_text = label("", "bad", wrap=True, select=True)
        el.addWidget(self.err_text)
        self.err.hide()
        lay.addWidget(self.err)

        self.result = QFrame()
        self.result.setObjectName("resultbox")
        rl = QVBoxLayout(self.result)
        rl.setContentsMargins(16, 12, 16, 14)
        rl.setSpacing(6)
        self.r_caption = label("SEND THIS CODE TO YOUR PARTNER", "caption")
        rl.addWidget(self.r_caption)
        cr = QHBoxLayout()
        self.r_code = label("", "bigcode", select=True)
        cr.addWidget(self.r_code)
        cr.addStretch(1)
        self.r_copy = button("Copy", None, self._copy)
        cr.addWidget(self.r_copy)
        rl.addLayout(cr)
        self.r_note = label("", "small", wrap=True)
        rl.addWidget(self.r_note)
        self.result.hide()
        lay.addWidget(self.result)
        lay.addStretch(1)
        row = QHBoxLayout()
        row.addStretch(1)
        self.close_btn = button("Close", "accent", self.accept)
        self.close_btn.setEnabled(False)
        row.addWidget(self.close_btn)
        lay.addLayout(row)
        return page

    def _spin(self):
        self.spin_i = (self.spin_i + 1) % len(SPIN)
        for icon, _, _ in self.rows.values():
            if icon.property("active"):
                icon.setText(SPIN[self.spin_i])

    def on_step(self, sid, status, detail):
        if sid not in self.rows:
            return
        icon, t, d = self.rows[sid]
        glyph, color = {"active": (SPIN[0], "#2f8cff"), "done": ("✓", "#3ddc97"),
                        "failed": ("✕", "#ff6b7a"), "skipped": ("–", "#5b6476")}.get(status, ("○", "#5b6476"))
        icon.setText(glyph)
        icon.setProperty("active", status == "active")
        icon.setStyleSheet(f"color: {color}; font-weight: 700;")
        t.setStyleSheet("color: #5b6476;" if status == "skipped" else "")
        if detail:
            d.setText(detail)
            d.show()

    def start(self):
        cfg, st = self.store.config, self.store.state
        if self.restoring:
            e = self.restoring
            code, save_from = e.get("code"), Path(e["folder"]) / e["save"]
            self.p_title.setText(f"Restoring Run {e['run']}…")
        else:
            cfg["launch_after_reset"] = self.launch_cb.isChecked()
            if self.radio_new.isChecked():
                cfg["options"] = self.options
                code = rando.make_code(rando.new_seed(), self.options)
            else:
                code = self.code_edit.text().strip()
            save_from = Path(cfg["template_save"])
            self.p_title.setText(f"Starting Run {self._next_run()}…")
        self.store.save()
        self.stack.setCurrentIndex(1)
        self.running = True
        self.main.busy = True
        self.spinner.start()
        self.task = Task(lambda step, line: runs.start_run(self.store, code=code, save_from=save_from,
                                                            restoring=self.restoring, step=step, log=line), self)
        self.task.step.connect(self.on_step)
        self.task.line.connect(self.log.appendPlainText)
        self.task.succeeded.connect(self.on_done)
        self.task.failed.connect(self.on_fail)
        self.task.start()

    def _finish(self):
        self.running = False
        self.main.busy = False
        self.spinner.stop()
        for icon, _, _ in self.rows.values():
            if icon.property("active"):
                icon.setProperty("active", False)
        self.close_btn.setEnabled(True)
        self.close_btn.setFocus()

    def on_done(self, res):
        self._finish()
        self.log.setVisible(bool(self.log.toPlainText().strip()))
        if self.restoring:
            self.p_title.setText(f"Run {res['run']} is back")
            self.r_caption.setText("THIS RUN'S CODE")
            note = "Your partner can rebuild the same game from this code."
        else:
            self.p_title.setText(f"Run {res['run']} is ready")
            note = ("After they randomize with it, their ROM fingerprint should also be "
                    f"<b>{res['fingerprint']}</b>. That proves you're playing the same game.<br>"
                    "On the Soul Link tracker, press <b>↻ New run</b>.")
        self.p_sub.setText("Good luck." if not self.restoring else "Its save and ROM are back in place.")
        if res.get("code"):
            self.r_code.setText(res["code"])
            self.r_note.setText(note)
            self.result.show()

    def on_fail(self, err):
        self._finish()
        self.p_title.setText("The reset stopped")
        icon_r = self.rows["randomize"][0].text()
        untouched = icon_r != "✓"
        self.err_text.setText(err + ("\n\nNothing was changed: your current run is exactly as it was."
                                     if untouched else "\n\nThe steps marked ✓ were done. Check Past runs."))
        self.err.show()

    def _copy(self):
        QGuiApplication.clipboard().setText(self.r_code.text())
        self.r_copy.setText("Copied ✓")
        QTimer.singleShot(1500, lambda: self.r_copy.setText("Copy"))

    def reject(self):
        if self.running:
            return
        super().reject()

    def closeEvent(self, e):
        if self.running:
            e.ignore()
        else:
            super().closeEvent(e)


# ---------------- dev aid ----------------

def dev_screenshot(win, path, view):
    """Render a view offscreen to a PNG and quit (used to check the layout)."""
    def snap(w):
        w.grab().save(path)
        QApplication.instance().quit()

    def show(d, delay=900):
        d.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
        d.show()
        QTimer.singleShot(delay, lambda: snap(d))

    if view == "main":
        snap(win)
    elif view == "settings":
        show(SettingsDialog(win))
    elif view == "options":
        show(OptionsDialog(win, rando.DEFAULT_OPTIONS))
    elif view == "setcode" and config.SANDBOX and os.environ.get("BB2SL_SHOT_CODE"):
        d = SetCodeDialog(win)            # sandbox-only: type a code and press Check and save
        d.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
        d.show()
        d.edit.setText(os.environ["BB2SL_SHOT_CODE"])
        d.check()
        d.finished.connect(lambda _: (win.refresh_all(), QTimer.singleShot(400, lambda: snap(win))))
        d.task.failed.connect(lambda _: QTimer.singleShot(400, lambda: snap(d)))
        d.task.succeeded.connect(lambda _: QTimer.singleShot(400, lambda: d.isVisible() and snap(d)))
    elif view == "setcode":
        show(SetCodeDialog(win))
    elif view == "restore" and config.SANDBOX:   # sandbox-only: restore the newest past run
        d = ResetDialog(win, restoring=win.store.state["history"][0])
        d.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
        d.show()
        QTimer.singleShot(300, lambda: (d.task.succeeded.connect(lambda _: QTimer.singleShot(600, lambda: snap(d))),
                                        d.task.failed.connect(lambda _: QTimer.singleShot(600, lambda: snap(d)))))
    elif view == "reset":
        d = ResetDialog(win)
        if os.environ.get("BB2SL_SHOT_CODE"):
            d.code_edit.setText(os.environ["BB2SL_SHOT_CODE"])
        show(d, 1500)
    elif view == "progress" and config.SANDBOX:   # runs a real reset: sandbox-only (paths checked)
        d = ResetDialog(win)
        d.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
        d.show()
        d.task = None
        d.start()
        d.task.succeeded.connect(lambda _: QTimer.singleShot(600, lambda: snap(d)))
        d.task.failed.connect(lambda _: QTimer.singleShot(600, lambda: snap(d)))
    else:
        QApplication.instance().quit()
