"""Starting other programs from the packaged launcher.

A PyInstaller app puts its own library folder on PATH and in Windows's DLL search
order, and every program it starts inherits both. melonDS is a Qt program too and the
randomizer is another PyInstaller one, so they get the environment they'd have had if
you'd double-clicked them.
"""
from __future__ import annotations

import ctypes
import os
import subprocess
import sys


def _clean_env() -> dict:
    own = os.path.normcase(sys._MEIPASS)
    env = {k: v for k, v in os.environ.items()
           if not k.upper().startswith(("_PYI", "QML", "QT_PLUGIN", "QT_QPA_PLATFORM_PLUGIN"))}
    env["PATH"] = os.pathsep.join(p for p in env.get("PATH", "").split(os.pathsep)
                                  if not os.path.normcase(p).startswith(own))
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


def popen(args, **kw) -> subprocess.Popen:
    if not getattr(sys, "frozen", False):
        return subprocess.Popen(args, **kw)
    kernel32 = ctypes.windll.kernel32
    kernel32.SetDllDirectoryW(None)
    try:
        return subprocess.Popen(args, env=_clean_env(), **kw)
    finally:
        kernel32.SetDllDirectoryW(ctypes.c_wchar_p(sys._MEIPASS))
