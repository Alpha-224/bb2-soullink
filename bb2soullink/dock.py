"""Runs the battle panel: watches the battle, works it out, and keeps the panel at
melonDS's side while there's one to show.

The panel follows melonDS's window: on its right if there's room, else on its left, else
over its right edge. It sits just above melonDS and below whatever covers melonDS, and
goes away when melonDS is minimised.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes

from PySide6.QtCore import QObject, QTimer, Signal

from . import melon, watch
from .estimate import Estimator, name_of
from .matchup import build
from .panel import WIDTH, BattlePanel
from .romdata import RomData

FOLLOW_MS, REDRAW_MS = 30, 40
MIN_HEIGHT = 600
GAP = 4

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_dwm = ctypes.WinDLL("dwmapi")
_HWND = wintypes.HWND


class _MonitorInfo(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("monitor", wintypes.RECT), ("work", wintypes.RECT), ("flags", wintypes.DWORD)]


for _fn, _res, _args in (
        ("IsWindow", wintypes.BOOL, [_HWND]), ("IsWindowVisible", wintypes.BOOL, [_HWND]),
        ("IsIconic", wintypes.BOOL, [_HWND]), ("GetForegroundWindow", _HWND, []),
        ("GetWindow", _HWND, [_HWND, wintypes.UINT]), ("GetWindowLongW", wintypes.LONG, [_HWND, ctypes.c_int]),
        ("MonitorFromWindow", wintypes.HMONITOR, [_HWND, wintypes.DWORD]),
        ("GetMonitorInfoW", wintypes.BOOL, [wintypes.HMONITOR, ctypes.POINTER(_MonitorInfo)]),
        ("GetWindowRect", wintypes.BOOL, [_HWND, ctypes.POINTER(wintypes.RECT)]),
        ("SetWindowPos", wintypes.BOOL, [_HWND, _HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                         wintypes.UINT])):
    getattr(_user32, _fn).restype, getattr(_user32, _fn).argtypes = _res, _args
_dwm.DwmGetWindowAttribute.argtypes = [_HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
_FRAME_BOUNDS, _GW_PREV, _EXSTYLE, _TOPMOST = 9, 3, -20, 0x8
_HWND_TOPMOST, _HWND_NOTOPMOST = _HWND(-1), _HWND(-2)
_NOMOVESIZE, _NOZORDER, _NOACTIVATE = 0x3, 0x4, 0x10


def _rect(r: wintypes.RECT) -> tuple:
    return r.left, r.top, r.right, r.bottom


def _window_rect(hwnd) -> tuple:
    """The window as it looks, without the invisible border Windows adds around it."""
    r = wintypes.RECT()
    if _dwm.DwmGetWindowAttribute(hwnd, _FRAME_BOUNDS, ctypes.byref(r), ctypes.sizeof(r)) != 0:
        _user32.GetWindowRect(hwnd, ctypes.byref(r))
    return _rect(r)


def _work_area(hwnd) -> tuple:
    info = _MonitorInfo(size=ctypes.sizeof(_MonitorInfo))
    _user32.GetMonitorInfoW(_user32.MonitorFromWindow(hwnd, 2), ctypes.byref(info))
    return _rect(info.work)


def place(game: tuple, work: tuple, width: int, min_height: int, gap: int = GAP) -> tuple:
    """(x, y, width, height) of the panel, for the game window and the screen it's on."""
    left, top, right, bottom = game
    wl, wt, wr, wb = work
    height = min(max(bottom - top, min_height), wb - wt)
    y = max(wt, min(top, wb - height))
    if right + gap + width <= wr:
        x = right + gap
    elif left - gap - width >= wl:
        x = left - gap - width
    else:                          # no room at either side: over its right edge
        x = min(right, wr) - width
    return x, y, width, height


class BattleDock(QObject):
    """turn_on() and turn_off() follow the BATTLE PANEL option."""
    _seen = Signal(str, object)              # from the watcher's thread
    problem = Signal(str)                    # something to tell the player; "" = all well again

    def __init__(self, exe, rom, run_task, parent=None):
        """exe, rom: functions giving the current paths. run_task: MainWindow.run_task."""
        super().__init__(parent)
        self._exe, self._rom_path, self._run_task = exe, rom, run_task
        self._watcher = None
        self._panel: BattlePanel | None = None
        self._rom = self._rom_key = self._estimator = self._loading = None
        self._view, self._late = None, []
        self._foe_at = None                  # slot of the foe that was picked
        self._mine_at = None                 # slot of your Pokemon that was picked
        self._hwnd = None
        self._said = ""
        self._seen.connect(self._on_seen)
        self._follow = QTimer(self, interval=FOLLOW_MS, timeout=self._keep_in_place)
        self._redraw = QTimer(self, singleShot=True, interval=REDRAW_MS, timeout=self._show)

    # ---- on and off ----

    def turn_on(self) -> None:
        exe = self._exe()
        if self._watcher and self._watcher.exe == exe:
            return
        self.turn_off()
        w = watch.Watcher(exe, lambda state, view: self._tell(w, state, view))
        self._watcher = w
        w.start()

    def _tell(self, watcher, state, view) -> None:
        if watcher is self._watcher:
            self._seen.emit(state, view)

    def turn_off(self) -> None:
        w, self._watcher = self._watcher, None
        if w:
            w.stop()
        self._leave()
        self._say("")

    def _say(self, problem: str) -> None:
        if problem != self._said:
            self._said = problem
            self.problem.emit(problem)

    def _leave(self) -> None:
        """No battle to show."""
        self._view, self._late = None, []
        self._foe_at = self._mine_at = self._hwnd = None
        self._estimator = None
        self._follow.stop()
        self._redraw.stop()
        if self._panel:
            self._panel.hide()

    # ---- the battle ----

    def _on_seen(self, state: str, view) -> None:
        if not self._watcher:
            return                           # turned off with this one still on its way
        if state == "unreadable":
            self._say("The battle panel can't read this battle. It's made for Boundless Black 2 v1.0.8.")
        elif view is None:
            self._say("")
        if view is None:
            if self._view is not None:
                self._leave()
            return
        if self._view is None:
            self._load_rom()
        self._view = view
        if self._estimator:
            self._estimator.update(view)
        elif self._loading:
            self._late.append(view)          # until the ROM has been read
        if not self._redraw.isActive():
            self._redraw.start()

    def _load_rom(self) -> None:
        """The ROM's data, read again only if the file has changed (a reset makes a new one)."""
        path = self._rom_path()
        try:
            st = path.stat()
            key = (str(path), st.st_size, st.st_mtime_ns)
        except OSError:
            self._say("The battle panel needs your game ROM, and it wasn't found.")
            return
        if key == self._rom_key:
            return self._rom_ready(self._rom)
        if self._loading == key:
            return
        self._loading = key

        def done(rom):
            self._loading, self._rom, self._rom_key = None, rom, key
            self._rom_ready(rom)

        def failed(e):
            self._loading, self._late = None, []
            self._say(f"The battle panel couldn't read your game ROM: {e}")
        self._run_task(lambda step, line: RomData(path), done, failed)

    def _rom_ready(self, rom) -> None:
        self._say("")
        self._estimator = Estimator(rom)
        late, self._late = self._late, []
        for v in late:
            self._estimator.update(v)
        if late and not self._redraw.isActive():
            self._redraw.start()

    # ---- the panel ----

    def _foes(self) -> list:
        """The ones to choose from: those that are out, or the last one that was."""
        party, out = self._view.foe.party, self._view.foe.out
        return sorted((f for f in party if f.slot in out), key=lambda f: out.index(f.slot)) or list(party[-1:])

    def _show(self) -> None:
        v = self._view
        if v is None or self._estimator is None:
            return
        foes = self._foes()
        if not foes or not v.you.party:
            return
        slots = [f.slot for f in foes]
        if self._foe_at not in slots:        # it left: go to one that can still fight
            self._foe_at = next((f.slot for f in foes if not f.fainted), slots[0])
        mine = self._my_mon()
        i = slots.index(self._foe_at)
        if not self._panel:
            self._panel = BattlePanel()
            self._panel.pick_foe.connect(self._pick_foe)
            self._panel.step_mine.connect(self._step_mine)
        self._panel.show_battle(v, foes, i, mine.name or name_of("species", mine.species), len(v.you.party) > 1,
                                build(v, self._estimator, self._rom, foes[i], mine))
        if not self._follow.isActive():
            self._hwnd = None
            self._keep_in_place()
            self._follow.start()

    def _my_mon(self):
        """The one that's out, unless you've stepped to another. A switch goes back to following."""
        you = self._view.you
        if self._mine_at and self._mine_at[1] == you.out:
            for m in you.party:
                if m.slot == self._mine_at[0]:
                    return m
        self._mine_at = None
        out = [m for m in you.party if m.slot in you.out]
        return next((m for m in out if m.hp), out[0] if out else you.party[0])

    def _pick_foe(self, i: int) -> None:
        foes = self._foes() if self._view else []
        if i < len(foes):
            self._foe_at = foes[i].slot
            self._show()

    def _step_mine(self, d: int) -> None:
        if self._view:
            party = self._view.you.party
            at = party.index(self._my_mon())
            self._mine_at = (party[(at + d) % len(party)].slot, self._view.you.out)
            self._show()

    # ---- staying beside melonDS ----

    def _find_window(self):
        if self._hwnd and _user32.IsWindow(self._hwnd):
            return self._hwnd
        procs = melon.running(self._exe())
        found = [w for w in melon._windows(procs[0].pid, titled=True) if _user32.GetWindow(w, 4) is None] if procs else []
        self._hwnd = found[0] if found else None
        return self._hwnd

    def _keep_in_place(self) -> None:
        panel, game = self._panel, self._find_window()
        if not panel:
            return
        if not game or _user32.IsIconic(game) or not _user32.IsWindowVisible(game):
            panel.hide()
            return
        me = int(panel.winId())
        dpr = panel.devicePixelRatioF()
        x, y, w, h = place(_window_rect(game), _work_area(game), round(WIDTH * dpr), round(MIN_HEIGHT * dpr),
                           round(GAP * dpr))
        if _window_rect(me) != (x, y, x + w, y + h):
            _user32.SetWindowPos(me, None, x, y, w, h, _NOZORDER | _NOACTIVATE)
        if not panel.isVisible():
            panel.show()
        self._put_above(me, game)

    @staticmethod
    def _put_above(me, game) -> None:
        """Directly above melonDS, and so below anything that covers it."""
        above = _user32.GetWindow(game, _GW_PREV)
        if above == me or _user32.GetWindowLongW(game, _EXSTYLE) & _TOPMOST:
            return
        if above and not _user32.GetWindowLongW(above, _EXSTYLE) & _TOPMOST:
            _user32.SetWindowPos(me, above, 0, 0, 0, 0, _NOMOVESIZE | _NOACTIVATE)
            return
        # melonDS is in front. Windows can refuse to put a background program's window on top
        # of it, but going above everything and straight back down always works.
        for where in (_HWND_TOPMOST, _HWND_NOTOPMOST):
            _user32.SetWindowPos(me, where, 0, 0, 0, 0, _NOMOVESIZE | _NOACTIVATE)
