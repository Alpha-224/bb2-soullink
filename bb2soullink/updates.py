"""Automatic updates from this project's GitHub Releases, through Velopack.

New versions download in the background and are put in place on the next start, or
straight away with the UPDATE key. Velopack force-closes every program inside the app
folder while it swaps the files. In the portable version melonDS lives in there too, so
an update only ever starts when nothing else in that folder is running, and never while
your melonDS is open.

Only the packaged app updates itself. Run from source, everything here does nothing.
"""
from __future__ import annotations

import os

import psutil

from . import config, melon

REPO = "https://github.com/Alpha-224/bb2-soullink"


def _source():
    import velopack
    feed = os.environ.get("BB2SL_FEED")     # a folder or URL to test updates from
    return feed if feed else velopack.GithubSource(REPO)


def others_running() -> list[str]:
    """Names of the other programs running from the app folder (Velopack would close them)."""
    root = os.path.normcase(str(config.APP_DIR)) + os.sep
    out = []
    for p in psutil.process_iter(["pid", "name", "exe"]):
        exe = os.path.normcase(p.info["exe"] or "")
        # files directly in the app folder are Velopack's own starter and updater
        if exe.startswith(root) and os.sep in exe[len(root):] and p.info["pid"] != os.getpid():
            out.append(p.info["name"])
    return out


def startup() -> None:
    """Must run before anything else in the packaged app: the installer and updater start
    the program with their own arguments, which this answers. It also puts a downloaded
    update in place, when that's safe."""
    if not config.FROZEN:
        return
    import velopack
    try:
        cfg = config.Store().config
        safe = not others_running() and not melon.running(cfg["melonds_exe"])
    except Exception:       # e.g. unreadable settings: the main window reports it
        safe = False
    velopack.App().set_auto_apply_on_startup(safe).run()


class Updater:
    """check() runs on a worker thread; the rest is for the window."""

    def __init__(self):
        self.manager = None
        self.ready = None           # the downloaded update, waiting to be put in place

    @property
    def version(self) -> str | None:
        return self.ready.Version if self.ready else None

    def check(self, on_progress=None) -> str | None:
        """Looks for a newer version and downloads it. Returns its number, or None."""
        import velopack
        if self.manager is None:
            self.manager = velopack.UpdateManager(_source())
        info = self.manager.check_for_updates()
        if info:
            self.manager.download_updates(info, on_progress)
            self.ready = info.TargetFullRelease
        return self.version

    def restart_into_it(self) -> None:
        """Velopack waits for this program to exit, swaps the files and starts it again."""
        self.manager.wait_exit_then_apply_updates(self.ready, silent=False, restart=True)
