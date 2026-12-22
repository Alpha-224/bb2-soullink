"""The setup screen: gets melonDS and the randomizer, and asks for your ROM and start save."""
from __future__ import annotations

import hashlib
import os
import shutil
import zipfile
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QUrl, Signal
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QVBoxLayout, QWidget

from . import config, melon, rando, runs
from .dialogs import Dialog
from .ui_kit import BAD, OK, OPT_LABEL, SOFT, WHITE, OctButton, StepIcon, Task, Text, key, panel

# The exact files this version of the launcher was made for, with the SHA-256 GitHub lists for them.
DOWNLOADS = {
    "melonds_exe": {
        "url": "https://github.com/melonDS-emu/melonDS/releases/download/1.1/melonDS-1.1-windows-x86_64.zip",
        "sha256": "9f3f8a244103be20b5b657af5b0ed1b2a66bb20a7181476a6d294c9a53d4f8c8", "mb": 19},
    "randomizer_exe": {
        "url": "https://github.com/sidtharthj/boundless-black-randomiser/releases/download/v1.7.0/BB2-Randomizer.exe",
        "sha256": "1d3497edf599c97aab3def108ab2421ef0a3a2419a3459fe82ec27ed80eb6949", "mb": 12},
}


def install_download(kind: str, part: Path, data_dir: Path) -> Path:
    """Checks a finished download and puts it in the data folder. Returns the program."""
    with open(part, "rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    if digest != DOWNLOADS[kind]["sha256"]:
        part.unlink()
        raise ValueError("The download was damaged or isn't the expected file, so it was deleted. Try again.")
    if kind == "randomizer_exe":
        exe = data_dir / "randomizer" / "BB2-Randomizer.exe"
        exe.parent.mkdir(parents=True, exist_ok=True)
        os.replace(part, exe)
        return exe
    exe = data_dir / "melonDS" / "melonDS.exe"
    exe.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(part) as z:
        name = next(n for n in z.namelist() if n.rsplit("/", 1)[-1].lower() == "melonds.exe")
        tmp = exe.with_suffix(".tmp")
        with z.open(name) as src, open(tmp, "wb") as dst:
            shutil.copyfileobj(src, dst)
        os.replace(tmp, exe)
    part.unlink()
    melon.set_default_keys(exe)
    return exe


class Download(QObject):
    """One file from the internet to a .part file. Qt's network code trusts the same
    certificates as Windows, which Python's doesn't always manage on a fresh PC."""
    progress = Signal(int)
    finished = Signal(object)       # the .part file
    failed = Signal(str)

    def __init__(self, net: QNetworkAccessManager, url: str, part: Path, parent=None):
        super().__init__(parent)
        part.parent.mkdir(parents=True, exist_ok=True)
        self.part, self.file = part, open(part, "wb")
        self.reply = net.get(QNetworkRequest(QUrl(url)))
        self.reply.readyRead.connect(lambda: self.file.write(self.reply.readAll().data()))
        self.reply.downloadProgress.connect(lambda got, total: total > 0 and self.progress.emit(got * 100 // total))
        self.reply.finished.connect(self._done)

    def cancel(self):
        self.reply.abort()

    def _done(self):
        self.file.write(self.reply.readAll().data())
        self.file.close()
        if self.reply.error() == QNetworkReply.NetworkError.NoError:
            self.finished.emit(self.part)
        else:
            self.part.unlink(missing_ok=True)
            self.failed.emit(self.reply.errorString())
        self.reply.deleteLater()


class SetupRow(QWidget):
    """A thing the launcher needs: whether it's there, what it is, and how to get it.
    The note stays on one line; anything longer goes in the message box."""

    def __init__(self, name: str, about: str, *keys):
        super().__init__()
        self.about = about
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 6, 8, 6)
        lay.setSpacing(8)
        self.icon = StepIcon()
        lay.addWidget(self.icon)
        col = QVBoxLayout()
        col.setSpacing(0)
        col.addWidget(Text(name, 15, OPT_LABEL))
        self.note = Text(about, 13, SOFT, elide=True)
        col.addWidget(self.note)
        lay.addLayout(col, 1)
        self.keys = keys
        for k in keys:
            lay.addWidget(k, 0, Qt.AlignmentFlag.AlignVCenter)

    def show_state(self, state: str, note: str | None = None):
        self.icon.set_state(state)
        self.note.setText(note or self.about)
        self.note.set_color({"failed": BAD, "done": OK, "active": WHITE}.get(state, SOFT))


class SetupDialog(Dialog):
    def __init__(self, main):
        super().__init__(main, "Setup", "", width=680)
        self.main, self.store = main, main.store
        self.net = QNetworkAccessManager(self)
        self.jobs = {}              # config key -> the Download or Task working on it
        self.errors = {}            # config key -> what went wrong last time

        def get(k):
            return key("DOWNLOAD", lambda: self.download(k))

        def browse(slot):
            return key("BROWSE", slot)
        self.rows = {
            "melonds_exe": SetupRow("MELONDS", "The emulator. Get it here, or pick the one you use.",
                                    get("melonds_exe"), browse(lambda: self.pick("melonds_exe", "Program (*.exe)"))),
            "randomizer_exe": SetupRow("BB2 RANDOMIZER", "Version 1.7.0, by sidtharthj.",
                                       get("randomizer_exe"),
                                       browse(lambda: self.pick("randomizer_exe", "Program (*.exe)"))),
            "base_rom": SetupRow("BASE ROM", "Your own Boundless Black 2 v1.0.8 ROM, before randomizing.",
                                 browse(self.pick_rom)),
            "template_save": SetupRow("BIANCA SAVE", "A save from before you choose your starter. Every run starts "
                                                     "from it.", browse(self.pick_save)),
        }
        self.section("NEEDED FOR EVERY RUN")
        self.lay.addWidget(panel(list(self.rows.values())))
        self.section("ALREADY IN A RUN?")
        self.playing = SetupRow("THE ROM YOU'RE PLAYING", "Pick your randomized ROM to carry on from its save.",
                                browse(self.pick_playing))
        self.tips.watch(self.playing, "Pick the melonDS you play it in above, too, so the launcher finds the save.")
        self.other = SetupRow("ANOTHER COPY OF THE LAUNCHER", "Bring over its settings and past runs.", key("IMPORT", self.import_copy))
        self.lay.addWidget(panel([self.playing, self.other]))
        self.done_btn = OctButton("DONE", "go", 17, 40, self.accept)
        self.later = key("LATER", self.reject)
        self.buttons(self.later, self.done_btn)
        self.refresh()

    # ----- state -----
    def refresh(self):
        missing = self.store.missing()
        for k, row in self.rows.items():
            for b in row.keys:
                b.setEnabled(k not in self.jobs)
            if k in self.jobs:
                continue
            if k in self.errors:
                row.show_state("failed", "That didn't work.")
            elif k in missing:
                row.show_state("pending")
            else:
                row.show_state("done", self.store.path(k).name)
        rom = self.store.path("play_rom")
        self.playing.show_state("done" if rom.exists() else "skipped", rom.name if rom.exists() else None)
        self.other.icon.set_state("skipped")
        self.done_btn.setEnabled(not missing and not self.jobs)
        n = len(missing)
        self.say("All set! Press DONE, then make your first game." if not n and runs.is_first(self.store) else
                 "All set!" if not n else
                 f"{'One more thing is' if n == 1 else f'{n} things are'} needed before you can start a run.")

    def _set(self, k: str, path) -> None:
        self.errors.pop(k, None)
        self.store.config[k] = str(path)
        self.store.save()

    def _fail(self, k: str, text: str) -> None:
        self.jobs.pop(k, None)
        self.errors[k] = text
        self.refresh()
        self.say(text, warn=True)

    # ----- downloads -----
    def download(self, k: str) -> None:
        d = DOWNLOADS[k]
        self.errors.pop(k, None)
        row = self.rows[k]
        try:
            job = Download(self.net, d["url"], self.store.data_dir / "downloads" / f"{k}.part", self)
        except OSError as e:
            return self._fail(k, f"Couldn't save the download: {e}")
        self.jobs[k] = job
        row.show_state("active", f"Downloading {d['mb']} MB from GitHub...")
        job.progress.connect(lambda pct: row.show_state("active", f"Downloading {d['mb']} MB from GitHub: {pct}%"))
        job.failed.connect(lambda e: self._fail(k, f"The download failed: {e}"))
        job.finished.connect(lambda part: self._install(k, part))
        self.refresh()

    def _install(self, k: str, part: Path) -> None:
        self.rows[k].show_state("active", "Checking the file...")
        t = Task(lambda step, line: install_download(k, part, self.store.data_dir), self)

        def ok(exe):
            self.jobs.pop(k, None)
            self._set(k, exe)
            self.refresh()
            if k == "melonds_exe":
                self.say(f"melonDS is ready. {melon.DEFAULT_KEYS_TEXT} You can change them in melonDS.")
        t.succeeded.connect(ok)
        t.failed.connect(lambda e: self._fail(k, e))
        self.jobs[k] = t
        t.start()

    # ----- your own files -----
    def _ask(self, filt: str) -> str:
        return QFileDialog.getOpenFileName(self, "Choose file", str(Path.home() / "Downloads"), filt)[0]

    def pick(self, k: str, filt: str) -> None:
        p = self._ask(filt)
        if p:
            if k == "melonds_exe":
                melon.set_default_keys(p)       # only if this melonDS has never been opened
            self._set(k, Path(p))
            self.refresh()

    def pick_rom(self) -> None:
        p = self._ask("Nintendo DS ROM (*.nds)")
        if p:
            self.use_rom(Path(p))

    def use_rom(self, p: Path) -> None:
        self.errors.pop("base_rom", None)
        self.rows["base_rom"].show_state("active", "Checking the ROM...")
        t = Task(lambda step, line: rando.file_crc32(p), self)

        def ok(crc):
            self.jobs.pop("base_rom", None)
            if crc != rando.BASE_CRC:
                return self._fail("base_rom", f"That's not the unrandomized v1.0.8 ROM (its check is {crc}, it "
                                              f"should be {rando.BASE_CRC}).")
            self._set("base_rom", p)
            self.refresh()
        t.succeeded.connect(ok)
        t.failed.connect(lambda e: self._fail("base_rom", e))
        self.jobs["base_rom"] = t
        self.refresh()
        t.start()

    def pick_save(self) -> None:
        p = self._ask("DS save (*.sav)")
        if p:
            self.use_save(Path(p))

    def use_save(self, p: Path) -> None:
        """Keeps its own copy: runs start from this file for months, wherever the original goes."""
        problem = runs.template_problem(p)
        if problem:
            return self._fail("template_save", f"Can't use that one: {problem}.")
        own = self.store.data_dir / "start.sav"
        try:
            if p.resolve() != own.resolve():
                own.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(p, own)
        except OSError as e:
            return self._fail("template_save", f"Couldn't copy it: {e}")
        self._set("template_save", own)
        self.refresh()

    def pick_playing(self) -> None:
        p = self._ask("Nintendo DS ROM (*.nds)")
        if not p:
            return
        base = self.store.path("base_rom")
        if base.exists() and base.samefile(p):      # a reset replaces this file, so never the base ROM
            return self.say("That's your base ROM. Pick the randomized one you play.", warn=True)
        self._set("play_rom", Path(p))
        self.refresh()

    def import_copy(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Choose the other copy's folder", str(Path.home()))
        if not d:
            return
        try:
            self.store.import_from(Path(d))
        except config.ConfigError as e:
            return self.say(str(e), warn=True)
        self.errors.clear()
        self.refresh()
        self.other.show_state("done", "Imported.")
        self.say("Imported! Use only this copy from now on, so the two don't get out of step.")

    # ----- closing -----
    def done(self, result: int) -> None:
        for job in list(self.jobs.values()):
            if isinstance(job, Download):
                job.cancel()
            else:
                job.wait()
        self.store.save()           # setup has been seen: don't open it by itself again
        super().done(result)
