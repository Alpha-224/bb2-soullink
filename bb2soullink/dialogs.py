"""Reset/Restore, Options, randomizer options and share-code dialogs, plus yes/no prompts."""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QGuiApplication, QPainter
from PySide6.QtWidgets import (QApplication, QButtonGroup, QDialog, QFileDialog, QGridLayout, QHBoxLayout, QLineEdit,
                               QPlainTextEdit, QSizePolicy, QSpinBox, QStackedWidget, QVBoxLayout, QWidget)

from . import __version__, config, melon, procs, rando, runs
from .ui_kit import (BAD, BAD_INK, CODE_BLUE, INK, INK_SHADOW, LABEL_BLUE, OK, OPT_LABEL, OPT_OFF, PALE, SOFT, WARN,
                     WHITE, Bar, ChoiceRow, CycleRow, HoverTips, MessageBox, OctButton, PickPanel, StepIcon, Tab,
                     Task, Text, ValueRow, box, dark_titlebar, key, paint_backdrop, panel, pfont)


class Dialog(QDialog):
    """A screen in the launcher's style: title bar, content on the grid, and optionally
    a message box at the bottom that explains whatever the mouse is over."""

    def __init__(self, parent, title: str, message: str | None = None, width: int = 560):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self.setMinimumWidth(width)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.bar = Bar(title.upper(), px=20, height=40)
        outer.addWidget(self.bar)
        body = QWidget()
        self.lay = QVBoxLayout(body)
        self.lay.setContentsMargins(18, 14, 18, 14)
        self.lay.setSpacing(8)
        outer.addWidget(body, 1)
        self.msg, self._idle = None, message or ""
        if message is not None:
            self.msg = MessageBox(15, lines=2)
            self.msg.say(message)
            foot = QVBoxLayout()
            foot.setContentsMargins(14, 0, 14, 12)
            foot.addWidget(self.msg)
            outer.addLayout(foot)
        self.tips = HoverTips(self._hovered, self)

    def paintEvent(self, e):
        paint_backdrop(self, QPainter(self))

    def showEvent(self, e):
        super().showEvent(e)
        dark_titlebar(self)

    def _hovered(self, text):
        if self.msg:
            self.msg.say(text or self._idle)

    def say(self, text: str, warn: bool = False) -> None:
        """Changes the message box's resting text."""
        self._idle = text
        if self.msg:
            self.msg.say(text, warn)

    def section(self, title: str, *right) -> None:
        row = QHBoxLayout()
        row.addWidget(Tab(title))
        row.addStretch(1)
        for w in right:
            row.addWidget(w)
        self.lay.addSpacing(4)
        self.lay.addLayout(row)

    def buttons(self, *btns, left=(), into=None):
        row = QHBoxLayout()
        row.setSpacing(10)
        for b in left:
            row.addWidget(b, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addStretch(1)
        for b in btns:
            if isinstance(b, OctButton):
                b.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
                b.setFixedWidth(max(170, b.sizeHint().width()))
            row.addWidget(b, 0, Qt.AlignmentFlag.AlignVCenter)
        lay = into or self.lay
        lay.addSpacing(8)
        lay.addLayout(row)


def confirm(parent, title: str, text: str, ok_text: str) -> bool:
    """A yes/no question in the game's message box."""
    d = Dialog(parent, title.rstrip("?"), width=500)
    m = MessageBox(16)
    m.say(f"{title}\n\n{text}")
    d.lay.addWidget(m)
    d.buttons(key("CANCEL", d.reject), OctButton(ok_text, "stop", 16, 40, d.accept))
    return d.exec() == QDialog.DialogCode.Accepted


def tell(parent, title: str, text: str) -> None:
    d = Dialog(parent, title, width=480)
    m = MessageBox(16)
    m.say(text)
    d.lay.addWidget(m)
    d.buttons(key("OK", d.accept))
    d.exec()


ON_OFF = [(True, "ON"), (False, "OFF")]


# ---------------- randomizer options ----------------

class OptionsDialog(Dialog):
    def __init__(self, parent, options: dict):
        super().__init__(parent, "Randomizer", "Used when you make a new seed. Your partner gets the same "
                                               "options from your share code.", width=600)
        self.rows = {}
        rows = []
        for k, text, tip in rando.TOGGLES:
            r = ChoiceRow(text, ON_OFF, bool(options.get(k)))
            self.tips.watch(r, tip[0].upper() + tip[1:] + ".")
            self.rows[k] = r
            rows.append(r)
        self.section("RANDOMIZE")
        self.lay.addWidget(panel(rows))
        self.section("DIFFICULTY")
        self.combos = {}
        crow = []
        for k, text, names in rando.CHOICES:
            c = CycleRow(text, names, int(options.get(k, 0)))
            self.combos[k] = c
            crow.append(c)
        self.lay.addWidget(panel(crow))
        self.buttons(key("CANCEL", self.reject), OctButton("USE THESE", "go", 17, 40, self.accept),
                     left=[key("DEFAULTS", self.defaults, "The BB2 Randomizer app's own defaults")])

    def defaults(self):
        for k, r in self.rows.items():
            r.set(rando.DEFAULT_OPTIONS[k])
        for k, c in self.combos.items():
            c.set(rando.DEFAULT_OPTIONS[k])

    def options(self) -> dict:
        o = {k: bool(r.value()) for k, r in self.rows.items()}
        o.update({k: c.index for k, c in self.combos.items()})
        return o


# ---------------- settings ----------------

class SettingsDialog(Dialog):
    def __init__(self, main):
        super().__init__(main, "Options", "The launcher only changes melonDS's settings while melonDS is closed.",
                         width=780)
        self.main, self.store = main, main.store
        cfg = self.store.config
        self.bar.add(Text(f"v{__version__}", 14, PALE))
        if config.FROZEN:
            self.bar.add(key("CHECK FOR UPDATES", self.check_updates))
        self.section("FILES")
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(6)
        self.edits, self.marks = {}, {}
        for i, (k, text, kind) in enumerate(config.PATHS):
            e = QLineEdit(cfg[k])
            e.setFont(pfont(14))
            mark = Text("", 14, OK)
            mark.setFixedWidth(64)
            e.textChanged.connect(lambda _t, kk=k: self._check(kk))
            self.edits[k], self.marks[k] = e, mark
            grid.addWidget(Text(text, 15, OPT_LABEL), i, 0)
            grid.addWidget(e, i, 1)
            grid.addWidget(key("BROWSE", lambda _=False, kk=k, kd=kind: self._browse(kk, kd)), i, 2)
            grid.addWidget(mark, i, 3)
            self._check(k)
        grid.setColumnStretch(1, 1)
        self.lay.addLayout(grid)

        self.section("RUN")
        self.run = QSpinBox()
        self.run.setRange(1, 9999)
        self.run.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        self.run.setFixedWidth(70)
        self.run.setFont(pfont(15))
        self.run.setValue(int(self.store.state["run"]))
        run_row = ValueRow("CURRENT RUN No.", widget=self.run)
        self.tips.watch(run_row, "Match the run counter on your Soul Link tracker.")
        self.lay.addWidget(panel([run_row]))

        self.section("MELONDS")
        self.scale = ChoiceRow("HD RESOLUTION", [(s, f"{s}×") for s in melon.HD_SCALES], int(cfg["hd_scale"]))
        self.tips.watch(self.scale, "How sharp HD mode is. 4× already fills a 1080p screen; higher only costs speed.")
        self.tab = ChoiceRow("TAB SWITCHES TURBO ON/OFF", ON_OFF, bool(cfg["tab_toggle"]))
        self.tips.watch(self.tab, "Tap Tab to switch turbo on and off, besides holding the turbo key. "
                                  "Only if Tab isn't already used in melonDS.")
        walker = ValueRow("FRIENDSHIP WALKER", widget=key("START", self.start_walker))
        self.tips.watch(walker, "Walks up and down in melonDS with turbo held, even while you use other windows. "
                                "Close its window to stop.")
        self.lay.addWidget(panel([self.scale, self.tab, walker]))
        self.buttons(key("CANCEL", self.reject), OctButton("SAVE", "go", 17, 40, self.save),
                     left=[key("SETUP", self.open_setup, "Download melonDS and the randomizer, or bring over "
                                                         "another copy's runs")])

    def open_setup(self):
        """Setup saves as it goes, so this screen's own unsaved edits are dropped."""
        self.reject()
        QTimer.singleShot(0, self.main.open_setup)

    def check_updates(self):
        self.say("Checking for updates...")
        self.main.check_updates(self.say)

    def start_walker(self):
        if not melon.running(self.store.path("melonds_exe")):
            return self.say("Start melonDS and load your game first.", warn=True)
        if config.FROZEN:
            args = [str(config.ROOT / "Friendship Walker.exe")]
        else:
            args = [str(Path(sys.executable).with_name("python.exe")), str(config.ROOT / "tools" / "friendship.py")]
        try:
            procs.popen(args, creationflags=subprocess.CREATE_NEW_CONSOLE)
        except OSError as e:
            self.say(f"The walker couldn't start: {e}", warn=True)

    def _check(self, k):
        p = Path(self.edits[k].text().strip())
        if k == "runs_dir":
            state, tip = ("FOUND", "This folder exists.") if p.exists() else ("NEW", "Will be created.")
        elif k == "play_rom":
            if not p.parent.exists():
                state, tip = "MISSING", "Its folder doesn't exist."
            elif p.exists():
                state, tip = "FOUND", "The ROM you play."
            else:
                state, tip = "NEW", "The next reset will create it."
        elif k == "template_save" and not p.is_file():
            state, tip = "MISSING", "Not found."
        elif k == "template_save":
            problem = runs.template_problem(p)
            state, tip = ("BAD", f"Can't use it: {problem}.") if problem else ("FOUND", "A save from before the starter.")
        else:
            state, tip = ("FOUND", "Found.") if p.is_file() else ("MISSING", "Not found.")
        self.marks[k].setText(state)
        self.marks[k].set_color({"FOUND": OK, "NEW": WARN}.get(state, BAD))
        self.tips.watch(self.edits[k], tip)
        self.tips.watch(self.marks[k], tip)

    def _browse(self, k, kind):
        cur = self.edits[k].text().strip()
        start = str(Path(cur).parent) if cur else str(Path.home())
        if kind == "dir":
            p = QFileDialog.getExistingDirectory(self, "Choose folder", cur or start)
        else:
            mode, filt = kind.split(":", 1)
            fn = QFileDialog.getSaveFileName if mode == "save" else QFileDialog.getOpenFileName
            p = fn(self, "Choose file", start, filt)[0]
        if p:
            self.edits[k].setText(str(Path(p)))

    def save(self):
        cfg = self.store.config
        for k, e in self.edits.items():
            cfg[k] = e.text().strip()
        cfg["hd_scale"] = int(self.scale.value())
        cfg["tab_toggle"] = bool(self.tab.value())
        self.store.state["run"] = self.run.value()
        self.accept()


# ---------------- this run's share code ----------------

class SetCodeDialog(Dialog):
    """Saves a share code for the current run, but only after proving it rebuilds
    exactly the ROM being played (same fingerprint)."""
    INTRO = ("Paste the code the randomizer showed when it made the ROM you're playing. With it, this exact "
             "game can be rebuilt any time, so a reset won't need to keep the 512 MB ROM.")

    def __init__(self, main):
        super().__init__(main, "Share code", self.INTRO, width=600)
        self.main, self.store = main, main.store
        self.section("THIS RUN'S CODE")
        self.edit = QLineEdit(self.store.state.get("code") or "")
        self.edit.setFont(pfont(16))
        self.edit.setPlaceholderText("BB2R7-123456789-100E7B-52C01A46")
        self.edit.textChanged.connect(self._validate)
        self.lay.addWidget(self.edit)
        self.status = Text("", 14, SOFT, wrap=True)
        self.lay.addWidget(self.status)
        self.lay.addStretch(1)
        self.go = OctButton("CHECK CODE", "go", 17, 40, self.check)
        self.buttons(key("CANCEL", self.reject), self.go)
        self._validate()

    def _validate(self):
        try:
            _, seed, o, crc = rando.parse_code(self.edit.text())
        except ValueError as e:
            self.status.setText(str(e) if self.edit.text().strip() else "")
            self.status.set_color(BAD)
            self.go.setEnabled(False)
        else:
            self.status.setText(f"Seed {seed}. " + ", ".join(rando.describe(o)) + ".")
            self.status.set_color(SOFT)
            self.go.setEnabled(True)

    def check(self):
        code = self.edit.text().strip()
        cfg = self.store.config
        exe, base, rom = Path(cfg["randomizer_exe"]), Path(cfg["base_rom"]), Path(cfg["play_rom"])
        out = Path(tempfile.gettempdir()) / "bb2soullink-check.nds"
        self.go.setEnabled(False)
        self.edit.setEnabled(False)
        self.say("Rebuilding the ROM from this code to compare (about 5 seconds)...")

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
                self.say(f"That code builds a different game (ROM check {res['fingerprint']}, yours is {mine}). "
                         "Check the code, the options, and that the randomizer version matches the one that "
                         "made this ROM.", warn=True)
                self.edit.setEnabled(True)
                self.go.setEnabled(True)

        def fail(e):
            self.say(e, warn=True)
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

class ResetDialog(Dialog):
    def __init__(self, main, restoring: dict | None = None):
        self.first = not restoring and runs.is_first(main.store)
        title = (f"Restore Run {restoring['run']}" if restoring else
                 f"Start run {main.store.state['run']}" if self.first else "Reset run")
        super().__init__(main, title, "", width=660)
        self.main, self.store, self.restoring = main, main.store, restoring
        self.running = False
        self.base_crc = None
        self.options = dict(self.store.config.get("options") or self._current_options() or rando.DEFAULT_OPTIONS)
        self.stack = QStackedWidget()
        self.lay.addWidget(self.stack, 1)
        self.stack.addWidget(self._setup_page())
        self.stack.addWidget(self._progress_page())
        self.dots = 0
        self.ticker = QTimer(self, interval=350, timeout=self._tick)
        if restoring:
            self.set_step_text("randomize", "Rebuild this run's ROM" if restoring.get("code")
                               else "Bring back this run's ROM")
            self.set_step_text("save", "Put this run's save back")
            self.stack.setCurrentIndex(1)
            QTimer.singleShot(150, self.start)
        else:
            start = "starts from the Bianca save with a freshly randomized ROM."
            self.say(f"Your first run {start}" if self.first else
                     f"Run {self.store.state['run']} ends here. Run {runs.next_run(self.store)} {start}")
            self._update_plan()
            base = Path(self.store.config["base_rom"])
            if base.exists():
                self._crc_task = Task(lambda s, l: rando.file_crc32(base), self)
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
        lay.setSpacing(8)

        lay.addWidget(Tab("SEED"))
        picks = QHBoxLayout()
        picks.setSpacing(10)
        self.pick_new = PickPanel("NEW SEED", "A fresh game. You get a code to send to your partner.")
        self.pick_code = PickPanel("PARTNER'S CODE", "They randomized first? Use their code to play the same game.")
        self.seed_group = QButtonGroup(self)
        for b in (self.pick_new, self.pick_code):
            self.seed_group.addButton(b)
            picks.addWidget(b)
        self.pick_new.setChecked(True)
        self.seed_group.buttonToggled.connect(lambda *_: self._seed_changed())
        lay.addLayout(picks)
        self.code_edit = QLineEdit()
        self.code_edit.setFont(pfont(15))
        self.code_edit.setPlaceholderText("Paste the share code, e.g. BB2R7-123456789-100E7B-52C01A46")
        self.code_edit.textChanged.connect(lambda: (self.pick_code.setChecked(True), self._update_plan()))
        lay.addWidget(self.code_edit)
        self.code_msg = Text("", 14, SOFT, wrap=True)
        lay.addWidget(self.code_msg)

        row = QHBoxLayout()
        row.addWidget(Tab("RANDOMIZER"))
        row.addStretch(1)
        self.change_opts = key("CHANGE", self._edit_options)
        row.addWidget(self.change_opts)
        lay.addSpacing(4)
        lay.addLayout(row)
        self.opts_text = Text("", 14, WHITE, wrap=True)
        lay.addWidget(self.opts_text)

        lay.addSpacing(4)
        lay.addWidget(Tab("WHAT HAPPENS"))
        plan_box, pl = box(margins=(14, 8, 14, 6))
        self.plan = Text("", 14, INK, INK_SHADOW, wrap=True, rich=True,
                         align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        pl.addWidget(self.plan)
        lay.addWidget(plan_box)
        self.launch_row = ChoiceRow("START MELONDS AFTERWARDS", [(True, "YES"), (False, "NO")],
                                    bool(self.store.config.get("launch_after_reset", True)))
        self.launch_row.changed.connect(lambda _: self._update_plan())
        lay.addWidget(panel([self.launch_row]))
        lay.addStretch(1)
        self.go = (OctButton(f"START RUN {self.store.state['run']}", "go", 17, 40, self.start) if self.first else
                   OctButton("RESET RUN", "stop", 17, 40, self.start))
        self.buttons(key("CANCEL", self.reject), self.go, into=lay)
        return page

    def _seed_changed(self):
        if self.pick_new.isChecked():
            self.code_edit.clearFocus()
        else:
            self.code_edit.setFocus()
        self._update_plan()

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
            warn = (f"Made from a different base ROM ({crc}, yours is {self.base_crc}), so your games won't "
                    "match. You both need the same patched v1.0.8 ROM.")
        return o, None, warn

    def _update_plan(self):
        new = self.pick_new.isChecked()
        if new:
            opts, err, warn = self.options, None, None
            self.code_msg.setText("")
        else:
            opts, err, warn = self._partner()
            if err:
                self.code_msg.setText(err)
                self.code_msg.set_color(BAD)
            elif warn:
                self.code_msg.setText(warn)
                self.code_msg.set_color(WARN)
            elif opts:
                self.code_msg.setText("A valid code" + (", from the same base ROM as yours." if self.base_crc else "."))
                self.code_msg.set_color(OK)
            else:
                self.code_msg.setText("")
        self.code_msg.setVisible(bool(self.code_msg.text()))
        self.change_opts.setVisible(new)
        self.opts_text.setText(", ".join(rando.describe(opts)) + "." if opts else "They come from your partner's code.")
        self.opts_text.set_color(WHITE if opts else SOFT)
        self.go.setEnabled(bool(new or (opts and not err)))
        self.plan.setText(self._plan_html())
        self._fit_plan()

    @staticmethod
    def _fit(label):
        # a wrapped rich-text label's height doesn't reach the window through the page stack, and
        # Qt's own estimate for it runs a few pixels short at 125% scaling: pin it, with a line spare
        # (before the first layout its width isn't known yet: assume a little narrower)
        w = label.width() if label.isVisible() else 560
        label.setMinimumHeight(0)           # QLabel's estimate includes its current minimum
        label.setMinimumHeight(label.heightForWidth(max(w, 300)) + label.fontMetrics().lineSpacing())

    def _fit_plan(self):
        self._fit(self.plan)

    def showEvent(self, e):
        super().showEvent(e)
        if not self.restoring:
            QTimer.singleShot(0, self._fit_plan)

    def _plan_html(self):
        st, cfg = self.store.state, self.store.config
        exe, rom = Path(cfg["melonds_exe"]), Path(cfg["play_rom"])
        sav = melon.save_path(exe, rom)
        s = runs.save_summary(sav) if sav.exists() else None
        tpl = Path(cfg["template_save"])
        untouched = sav.exists() and tpl.exists() and sav.read_bytes() == tpl.read_bytes()
        running = bool(melon.running(exe)) if exe.exists() else False
        dim = "#6a7487"
        items = [f"Build the new randomized ROM (about 5 seconds). <span style='color:{dim}'>If this fails, "
                 "nothing is changed.</span>"]
        items.append(f"Close melonDS. <span style='color:{BAD_INK}'>Anything since your last in-game save is "
                     "lost.</span>" if running else "melonDS is closed, so there's nothing to close.")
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
        items.append("Start melonDS." if self.launch_row.value() else "Leave melonDS closed.")
        return "".join(f"<p style='margin:0 0 4px 0'><span style='color:{LABEL_BLUE}'>{i}</span>"
                       f"&nbsp;&nbsp;{t}</p>" for i, t in enumerate(items, 1))

    # ----- progress page -----
    def _progress_page(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self.p_title = Text("", 20, WHITE, bold=True, offset=2)
        lay.addWidget(self.p_title)
        lay.addSpacing(2)
        self.rows, self.step_text = {}, {}
        for sid, text in runs.STEPS:
            r = QHBoxLayout()
            r.setSpacing(10)
            icon = StepIcon()
            col = QVBoxLayout()
            col.setSpacing(0)
            t = Text(text, 15, OPT_OFF)
            d = Text("", 13, SOFT, wrap=True)
            d.hide()
            col.addWidget(t)
            col.addWidget(d)
            r.addWidget(icon, 0, Qt.AlignmentFlag.AlignTop)
            r.addLayout(col, 1)
            lay.addLayout(r)
            self.rows[sid] = (icon, t, d)
            self.step_text[sid] = text
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setFixedHeight(96)
        lay.addWidget(self.log)

        self.err, el = box("errbox", (14, 8, 14, 8))
        self.err_text = Text("", 15, BAD_INK, INK_SHADOW, wrap=True, select=True)
        el.addWidget(self.err_text)
        self.err.hide()
        lay.addWidget(self.err)

        self.result, rl = box(margins=(14, 8, 14, 10), spacing=6)
        self.r_caption = Text("SEND THIS CODE TO YOUR PARTNER", 14, LABEL_BLUE, INK_SHADOW)
        rl.addWidget(self.r_caption)
        cr = QHBoxLayout()
        self.r_code = Text("", 22, CODE_BLUE, None, select=True)
        cr.addWidget(self.r_code)
        cr.addStretch(1)
        self.r_copy = key("COPY", self._copy)
        cr.addWidget(self.r_copy)
        rl.addLayout(cr)
        self.r_note = Text("", 14, INK, INK_SHADOW, wrap=True, rich=True)
        rl.addWidget(self.r_note)
        self.result.hide()
        lay.addWidget(self.result)
        lay.addStretch(1)
        self.close_btn = OctButton("DONE", "go", 17, 40, self.accept)
        self.close_btn.setEnabled(False)
        self.buttons(self.close_btn, into=lay)
        return page

    def set_step_text(self, sid, text):
        self.step_text[sid] = text
        self.rows[sid][1].setText(text)

    def _tick(self):
        self.dots = (self.dots + 1) % 4
        for sid, (icon, t, _) in self.rows.items():
            if icon.state == "active":
                t.setText(self.step_text[sid] + "." * self.dots)

    def on_step(self, sid, status, detail):
        if sid not in self.rows:
            return
        icon, t, d = self.rows[sid]
        icon.set_state(status if status in StepIcon.COLORS else "pending")
        t.setText(self.step_text[sid])
        t.set_color({"active": WHITE, "done": WHITE, "failed": BAD, "skipped": "#5d6b82"}.get(status, OPT_OFF))
        if detail:
            d.setText(detail)
            d.show()

    def start(self):
        cfg, st = self.store.config, self.store.state
        if self.restoring:
            e = self.restoring
            code, save_from = e.get("code"), Path(e["folder"]) / e["save"]
            self.p_title.setText(f"Restoring Run {e['run']}...")
        else:
            cfg["launch_after_reset"] = bool(self.launch_row.value())
            if self.pick_new.isChecked():
                cfg["options"] = self.options
                code = rando.make_code(rando.new_seed(), self.options)
            else:
                code = self.code_edit.text().strip()
            save_from = Path(cfg["template_save"])
            self.p_title.setText(f"Starting Run {runs.next_run(self.store)}...")
        self.say("Please wait. Don't close the launcher until this is done.")
        self.store.save()
        self.stack.setCurrentIndex(1)
        self.running = True
        self.main.busy = True
        self.ticker.start()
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
        self.ticker.stop()
        for sid, (icon, t, _) in self.rows.items():
            t.setText(self.step_text[sid])
        self.close_btn.setEnabled(True)
        self.close_btn.setFocus()

    def on_done(self, res):
        self._finish()
        self.log.setVisible(bool(self.log.toPlainText().strip()))
        if self.restoring:
            self.p_title.setText(f"Run {res['run']} is back!")
            self.r_caption.setText("THIS RUN'S CODE")
            note = "Your partner can rebuild the same game from this code."
            self.say("Its save and ROM are back in place.")
        else:
            self.p_title.setText(f"Run {res['run']} is ready!")
            note = (f"After they randomize with it, their ROM check should also say <b>{res['fingerprint']}</b>. "
                    "That proves you're playing the same game.<br>On the Soul Link tracker, press <b>New run</b>.")
            self.say("Good luck!")
        if res.get("code"):
            self.r_code.setText(res["code"])
            self.r_note.setText(note)
            self.result.show()
            QTimer.singleShot(0, lambda: self._fit(self.r_note))

    def on_fail(self, err):
        self._finish()
        self.p_title.setText("The reset stopped")
        untouched = self.rows["randomize"][0].state != "done"
        self.err_text.setText(err + ("\n\nNothing was changed: your current run is exactly as it was."
                                     if untouched else "\n\nThe steps with a tick were done. Check Past runs."))
        self.err.show()
        self.say("Something went wrong. The details are above.", warn=True)

    def _copy(self):
        QGuiApplication.clipboard().setText(self.r_code.text())
        self.r_copy.setText("COPIED")
        QTimer.singleShot(1500, lambda: self.r_copy.setText("COPY"))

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
    elif view == "setup":
        from .setup import SetupDialog
        show(SetupDialog(win))
    elif view == "update" and config.SANDBOX:       # sandbox-only: check for an update and download it
        win.check_updates(lambda text, warn=False: (Path(path).with_suffix(".txt").write_text(text, encoding="utf-8"),
                                                    QTimer.singleShot(300, lambda: snap(win))))
    elif view == "update-now" and config.SANDBOX:   # sandbox-only: ...and press UPDATE (it quits by itself)
        win.check_updates(lambda text, warn=False: win.update_now() if win.updater.version else snap(win))
    elif view == "firstrun" and config.SANDBOX:     # sandbox-only: setup with the real downloads
        from .setup import SetupDialog
        d = SetupDialog(win)
        d.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
        d.show()
        d.download("melonds_exe")
        d.download("randomizer_exe")
        if os.environ.get("BB2SL_SHOT_ROM"):
            d.use_rom(Path(os.environ["BB2SL_SHOT_ROM"]))
        if os.environ.get("BB2SL_SHOT_SAVE"):
            d.use_save(Path(os.environ["BB2SL_SHOT_SAVE"]))
        wait = QTimer(d, interval=300)
        wait.timeout.connect(lambda: d.jobs or (wait.stop(), d.store.save(), QTimer.singleShot(300, lambda: snap(d))))
        wait.start()
    elif view == "panel":
        from .panel import example
        p = example()
        p.resize(p.width(), 800)
        show(p)
    elif view == "settings":
        show(SettingsDialog(win))
    elif view == "options":
        show(OptionsDialog(win, rando.DEFAULT_OPTIONS))
    elif view == "confirm":
        d = Dialog(win, "Restore Run 2", width=500)
        m = MessageBox(16)
        m.say("Restore Run 2?\n\nRun 1 moves to Past runs first, so you can switch back to it later.\n\n"
              "melonDS will be closed: save in game first if you want to keep recent progress.")
        d.lay.addWidget(m)
        d.buttons(key("CANCEL", d.reject), OctButton("RESTORE RUN 2", "stop", 16, 40, d.accept))
        show(d)
    elif view == "setcode" and config.SANDBOX and os.environ.get("BB2SL_SHOT_CODE"):
        d = SetCodeDialog(win)            # sandbox-only: type a code and press Check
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
        d.launch_row.set(False)           # never open a melonDS window during a test
        d.task = None
        d.start()
        d.task.succeeded.connect(lambda _: QTimer.singleShot(600, lambda: snap(d)))
        d.task.failed.connect(lambda _: QTimer.singleShot(600, lambda: snap(d)))
    else:
        QApplication.instance().quit()
