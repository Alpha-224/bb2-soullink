"""Watches melonDS in the background and reports what's seen of each battle.

    w = Watcher(exe, on_change)
    w.start()  ...  w.stop()

on_change(state, view) is called from the watcher's own thread each time something
changes. `state` is "closed" (melonDS isn't running), "no game", "idle" (no battle),
"battle", or "unreadable" (a battle this version can't make sense of, so probably another
version of the hack). `view` is a scout.View during a battle and None otherwise.
"""
from __future__ import annotations

import threading
import time

from . import battle, melon, scout
from .gameram import GameRam, RamError

IN_BATTLE, IDLE, LOOKING = 0.01, 0.2, 3.0      # seconds between looks
UNREADABLE_AFTER = 3.0                         # a moment of nonsense is normal while a battle loads


class Watcher(threading.Thread):
    def __init__(self, exe, on_change):
        super().__init__(name="battle watcher", daemon=True)
        self.exe, self.on_change = exe, on_change
        self._stop_event = threading.Event()
        self._last = None

    def stop(self) -> None:
        self._stop_event.set()

    def _tell(self, state: str, view=None) -> None:
        if (state, view) != self._last:
            self._last = (state, view)
            self.on_change(state, view)

    def run(self) -> None:
        while not self._stop_event.is_set():
            procs = melon.running(self.exe)
            if not procs:
                self._tell("closed")
            else:
                try:
                    ram = GameRam(procs[0].pid)
                except RamError:
                    self._tell("no game")
                else:
                    try:
                        self._follow(ram)
                    except RamError:
                        pass                   # closed: look again
                    finally:
                        ram.close()
                    continue
            self._stop_event.wait(LOOKING)

    def _follow(self, ram: GameRam) -> None:
        """Until melonDS closes or loads another game."""
        seen, bad_since = scout.Scout(), None
        while not self._stop_event.is_set() and ram.ok():
            try:
                b = battle.read(ram)
                view = seen.update(b)
            except (battle.Unreadable, ValueError):
                now = time.monotonic()
                bad_since = bad_since or now
                if now - bad_since > UNREADABLE_AFTER:
                    self._tell("unreadable")
                self._stop_event.wait(IN_BATTLE if now - bad_since < UNREADABLE_AFTER else IDLE)
                continue
            bad_since = None
            self._tell("battle" if b else "idle", view)
            self._stop_event.wait(IN_BATTLE if b else IDLE)
