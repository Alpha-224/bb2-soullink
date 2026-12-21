"""Launcher settings (data/config.json) and run state + history (data/runs.json).

Set the BB2SL_DATA environment variable to use another data folder (the sandbox
used for testing does this, so tests never touch the real run).
"""
from __future__ import annotations

import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("BB2SL_DATA") or ROOT / "data")
# Test mode: when set, every path the launcher can write to, close or launch must
# be inside this folder, or nothing runs at all.
SANDBOX = os.environ.get("BB2SL_SANDBOX")
GUARDED = ("play_rom", "template_save", "melonds_exe", "runs_dir")

# Until they're set in Settings, every file is expected inside the data folder. On a
# fresh install none of them exist yet, so Settings shows them as missing; nothing
# ever defaults to a file outside the launcher's own folder.
_GAME = DATA / "game"

DEFAULT_CONFIG = {
    "base_rom": str(_GAME / "Boundless Black 2 v1.0.8.nds"),
    "play_rom": str(_GAME / "Boundless Black 2 v1.0.8 (randomized).nds"),
    "template_save": str(DATA / "start.sav"),
    "randomizer_exe": str(DATA / "randomizer" / "BB2-Randomizer.exe"),
    "melonds_exe": str(DATA / "melonDS" / "melonDS.exe"),
    "runs_dir": str(DATA / "runs"),
    "speed_mode": "speed",       # "speed" (software renderer) | "hd" (OpenGL, upscaled)
    "turbo": "10",               # fast-forward cap: "4" "6" "8" "10" or "max"
    "tab_toggle": True,          # bind Tab as a turbo on/off toggle (if Tab is free)
    "hd_scale": 4,               # OpenGL internal resolution in HD mode
    "launch_after_reset": True,
    "options": None,             # randomizer options for new seeds; None = randomizer defaults
}

# (config key, label, kind) for the paths shown in Settings
PATHS = [
    ("base_rom", "Base ROM (unrandomized)", "file:Nintendo DS ROM (*.nds)"),
    ("play_rom", "Game ROM (the one you play)", "save:Nintendo DS ROM (*.nds)"),
    ("template_save", "Bianca save (start of every run)", "file:DS save (*.sav)"),
    ("randomizer_exe", "BB2 Randomizer", "file:Program (*.exe)"),
    ("melonds_exe", "melonDS", "file:Program (*.exe)"),
    ("runs_dir", "Past runs folder", "dir"),
]

DEFAULT_STATE = {
    "run": 1,                    # current run number
    "code": None,                # current run's share code (None = unknown)
    "fingerprint": None,         # CRC32 of the game ROM, as the randomizer reports it
    "fingerprint_key": None,     # [size, mtime_ns] the fingerprint was computed for
    "started": None,             # ISO time the current run started
    "history": [],               # past runs, newest first
}


class ConfigError(Exception):
    pass


def _read_json(path: Path, default):
    """A missing file means "first run" and gives `default`. A file that exists but
    can't be read is an error: silently falling back to the defaults would point the
    launcher at your real game files without you knowing."""
    if not path.exists():
        return default
    try:
        with open(path, encoding="utf-8-sig") as f:   # -sig: tolerate a BOM from Notepad/PowerShell
            data = json.load(f)
    except (OSError, ValueError) as e:
        raise ConfigError(f"Couldn't read {path}:\n{e}\n\nFix or delete that file, then start again.") from e
    if not isinstance(data, type(default)):
        raise ConfigError(f"{path} doesn't contain the expected settings. Fix or delete it, then start again.")
    return data


def check_sandbox(cfg: dict) -> None:
    """In test mode, refuse any configured path outside the sandbox folder."""
    if not SANDBOX:
        return
    root = os.path.normcase(os.path.realpath(SANDBOX))
    for key in GUARDED:
        p = os.path.normcase(os.path.realpath(cfg[key]))
        if os.path.commonpath([root, p]) != root:
            raise ConfigError(f"Test mode: {key} points outside the sandbox ({cfg[key]}). Refusing to run.")


def _write_json(path: Path, data) -> None:
    """Write atomically: a crash mid-write never leaves a half-written file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, path)


class Store:
    def __init__(self, data_dir: Path = DATA):
        self.data_dir = Path(data_dir)
        self.config = {**DEFAULT_CONFIG, **_read_json(self.data_dir / "config.json", {})}
        self.state = {**DEFAULT_STATE, **_read_json(self.data_dir / "runs.json", {})}
        check_sandbox(self.config)

    def path(self, key: str) -> Path:
        return Path(self.config[key])

    def save(self) -> None:
        _write_json(self.data_dir / "config.json", self.config)
        _write_json(self.data_dir / "runs.json", self.state)

    @property
    def sprite_dir(self) -> Path:
        return self.data_dir / "sprites"
