"""melonDS control: its melonDS.toml settings, save locations, and the process.

melonDS rewrites melonDS.toml when it exits, so settings are only ever edited
while it is closed. Edits are line-based and touch only the keys named, so
everything else in the file (controls, window layout...) is left as it was.
"""
from __future__ import annotations

import ctypes
import json
import os
import subprocess
import time
from pathlib import Path

import psutil

from . import procs

QT_KEY_TAB = 0x01000001          # Qt::Key_Tab, as melonDS stores key binds
TURBO_CHOICES = [("4", "4×"), ("6", "6×"), ("8", "8×"), ("10", "10×"), ("max", "Max")]
HD_SCALES = [2, 3, 4, 6, 8, 10]


# ---------------- melonDS.toml ----------------

def config_path(exe) -> Path:
    return Path(exe).parent / "melonDS.toml"


def _fmt(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float):
        return f"{v:.1f}"
    if isinstance(v, int):
        return str(v)
    return json.dumps(str(v))


def _parse(raw: str):
    raw = raw.strip()
    if raw in ("true", "false"):
        return raw == "true"
    if raw.startswith('"'):
        try:
            return json.loads(raw)
        except ValueError:
            return raw.strip('"')
    try:
        return float(raw) if "." in raw else int(raw)
    except ValueError:
        return raw


def toml_read(path) -> dict:
    """{(section, key): value} for the flat key = value lines melonDS writes."""
    out, section = {}, ""
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except OSError:
        return out
    for line in lines:
        s = line.strip()
        if s.startswith("[") and s.endswith("]"):
            section = s[1:-1].strip()
        elif "=" in s and not s.startswith("#"):
            k, v = s.split("=", 1)
            out[(section, k.strip())] = _parse(v)
    return out


def toml_set(path, values: dict) -> None:
    """Set {(section, key): value}. Existing lines are replaced in place; missing
    keys are added to the end of their section (created if absent).

    A new section gets a header for its parents too: melonDS 1.1 crashes while saving,
    leaving an empty file, if [Instance0.Keyboard] is there without [Instance0]."""
    path = Path(path)
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    pending = dict(values)
    out, section = [], ""

    def flush(sec):
        for (s, k), v in list(pending.items()):
            if s == sec:
                out.append(f"{k} = {_fmt(v)}")
                del pending[(s, k)]

    for line in lines:
        s = line.strip()
        if s.startswith("[") and s.endswith("]"):
            # leaving `section`: add its missing keys before the blank lines that end it
            trail = []
            while out and not out[-1].strip():
                trail.append(out.pop())
            flush(section)
            out.extend(trail)
            section = s[1:-1].strip()
        elif "=" in s and not s.startswith("#"):
            k = s.split("=", 1)[0].strip()
            if (section, k) in pending:
                line = f"{k} = {_fmt(pending.pop((section, k)))}"
        out.append(line)
    flush(section)
    have = {s.strip()[1:-1].strip() for s in out if s.strip().startswith("[") and s.strip().endswith("]")}
    for sec in sorted({s for s, _ in pending}):      # sorted: parents come before their children
        parts = sec.split(".")
        for name in (".".join(parts[:i]) for i in range(1, len(parts) + 1)):
            if name not in have:
                have.add(name)
                out += ["", f"[{name}]"]
                flush(name)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text("\n".join(out) + "\n", encoding="utf-8", newline="\n")
    os.replace(tmp, path)


# melonDS starts with no keys bound at all, so a copy the launcher downloaded gets these.
DEFAULT_KEYS = {"Up": 0x01000013, "Down": 0x01000015, "Left": 0x01000012, "Right": 0x01000014,
                "A": ord("X"), "B": ord("Z"), "X": ord("S"), "Y": ord("A"), "L": ord("Q"), "R": ord("W"),
                "Start": 0x01000004, "Select": 0x01000003, "HK_FastForward": ord(" ")}
DEFAULT_KEYS_TEXT = ("Arrows move, X is A, Z is B, S is X, A is Y, Q and W are L and R, Enter is Start, "
                     "Backspace is Select, and holding Space is turbo.")


def set_default_keys(exe) -> bool:
    """Bind keys in a brand new melonDS. One that has been used keeps its own."""
    if config_path(exe).exists():
        return False
    toml_set(config_path(exe), {("Instance0.Keyboard", k): v for k, v in DEFAULT_KEYS.items()})
    return True


def profile_values(cfg: dict, current: dict) -> dict:
    """The melonDS settings for the launcher's Speed/HD mode and turbo cap."""
    turbo = cfg["turbo"]
    v = {
        ("JIT", "Enable"): True,                       # biggest single speed win
        ("", "LimitFPS"): True,                        # normal play stays at 60 fps
        ("", "FastForwardFPS"): 1000.0 if turbo == "max" else 60.0 * int(turbo),
        ("3D.Soft", "Threaded"): True,
    }
    if cfg["speed_mode"] == "speed":
        v[("3D", "Renderer")] = 0                      # software: fastest turbo
    else:
        v[("3D", "Renderer")] = 1                      # OpenGL, upscaled
        v[("3D.GL", "ScaleFactor")] = int(cfg["hd_scale"])
    tab = current.get(("Instance0.Keyboard", "HK_FastForwardToggle"), -1)
    if cfg["tab_toggle"] and tab == -1:
        v[("Instance0.Keyboard", "HK_FastForwardToggle")] = QT_KEY_TAB
    elif not cfg["tab_toggle"] and tab == QT_KEY_TAB:
        v[("Instance0.Keyboard", "HK_FastForwardToggle")] = -1
    return v


def pending_profile(exe, cfg: dict) -> dict:
    """Settings that differ from what melonDS.toml has now (empty = up to date)."""
    cur = toml_read(config_path(exe))
    return {k: v for k, v in profile_values(cfg, cur).items() if cur.get(k) != v}


def apply_profile(exe, cfg: dict) -> dict:
    changes = pending_profile(exe, cfg)
    if changes:
        toml_set(config_path(exe), changes)
    return changes


def turbo_keys(exe) -> str:
    """Human text for the fast-forward keys bound in melonDS."""
    cur = toml_read(config_path(exe))
    names = {32: "Space", QT_KEY_TAB: "Tab", 0x01000003: "Backspace", 0x01000020: "Shift"}
    hold = cur.get(("Instance0.Keyboard", "HK_FastForward"), -1)
    tog = cur.get(("Instance0.Keyboard", "HK_FastForwardToggle"), -1)

    def name(k):
        if k in names:
            return names[k]
        if isinstance(k, int) and 32 < k < 127:
            return chr(k)
        return "a key"
    parts = []
    if hold not in (-1, None):
        parts.append(f"hold {name(hold)}")
    if tog not in (-1, None):
        parts.append(f"tap {name(tog)}")
    return " or ".join(parts) or "set a key in melonDS (Config → Input and hotkeys)"


# ---------------- save files ----------------

def _asset_dir(exe, rom, cfg_key: str) -> Path:
    configured = toml_read(config_path(exe)).get(("Instance0", cfg_key), "") or ""
    if not configured:
        return Path(rom).parent
    d = Path(configured)
    return d if d.is_absolute() else Path(exe).parent / d


def save_path(exe, rom) -> Path:
    """Where melonDS keeps this ROM's save: <SaveFilePath or ROM folder>/<ROM name>.sav"""
    return _asset_dir(exe, rom, "SaveFilePath") / (Path(rom).stem + ".sav")


def savestate_paths(exe, rom) -> list[Path]:
    d = _asset_dir(exe, rom, "SavestatePath")
    return [d / f"{Path(rom).stem}.ml{i}" for i in range(10) if (d / f"{Path(rom).stem}.ml{i}").exists()]


# ---------------- the process ----------------

def _same(a, b) -> bool:
    try:
        return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))
    except OSError:
        return False


def running(exe) -> list[psutil.Process]:
    """melonDS processes started from this exe (another melonDS copy is ignored)."""
    out = []
    for p in psutil.process_iter(["name", "exe"]):
        try:
            if (p.info["name"] or "").lower() == "melonds.exe" and p.info["exe"] and _same(p.info["exe"], exe):
                out.append(p)
        except (psutil.Error, OSError):
            pass
    return out


def close(procs, timeout: float = 10.0) -> str:
    """Ask melonDS to close like clicking X (it flushes the save and its settings),
    then force it if it hasn't exited in time. Returns 'closed' or 'forced'."""
    if not procs:
        return "closed"
    for p in procs:
        subprocess.run(["taskkill", "/PID", str(p.pid)], capture_output=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    _, alive = psutil.wait_procs(procs, timeout=timeout)
    if not alive:
        return "closed"
    for p in alive:
        try:
            p.kill()
        except psutil.Error:
            pass
    psutil.wait_procs(alive, timeout=5)
    return "forced"


def launch(exe, rom) -> int:
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    p = procs.popen([str(exe), str(rom)], cwd=str(Path(exe).parent), creationflags=flags, close_fds=True)
    return p.pid


def _windows(pid: int, titled: bool = False) -> list:
    """Visible top-level windows of a process (titled=True: only ones with a title)."""
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    for fn in (user32.IsWindowVisible, user32.GetWindowTextLengthW, user32.IsIconic,
               user32.SetForegroundWindow):
        fn.argtypes = [wintypes.HWND]
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    found = []

    def cb(hwnd, _):
        wpid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(wpid))
        if wpid.value == pid and user32.IsWindowVisible(hwnd) and (not titled or user32.GetWindowTextLengthW(hwnd)):
            found.append(hwnd)
        return True
    user32.EnumWindows(proc(cb), 0)
    return found


def bring_to_front(pid: int) -> bool:
    """Focus melonDS's main window (allowed because the launcher is in front when clicked)."""
    wins = _windows(pid, titled=True)
    if not wins:
        return False
    user32 = ctypes.windll.user32
    if user32.IsIconic(wins[0]):
        user32.ShowWindow(wins[0], 9)   # SW_RESTORE
    return bool(user32.SetForegroundWindow(wins[0]))


def wait_for_window(pid: int, timeout: float = 15.0) -> bool:
    """True once the launched melonDS shows its window; False if it exits first."""
    end = time.time() + timeout
    while time.time() < end:
        if not psutil.pid_exists(pid):
            return False
        if _windows(pid):
            return True
        time.sleep(0.3)
    return False
