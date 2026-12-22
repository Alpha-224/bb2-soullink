"""Talks to the friend's BB2-Randomizer.exe (v1.7.0) through its headless --cli mode.

New seeds are passed to the exe as a share code built here, so the exe's own
code parser decides the options. That keeps the launcher from ever building a
game that differs from what the randomizer app (and your partner) would build.
"""
from __future__ import annotations

import random
import re
import subprocess
import zlib
from pathlib import Path

from . import procs

# Mirrors the randomizer GUI (bb2rando/gui.py, v1.7.0): key, label, hint.
TOGGLES = [
    ("wild", "Wild encounters", "random Pokémon on every route (levels kept)"),
    ("starters", "Starters", "3 random starters"),
    ("trainers", "Trainers", "random teams, using their own moves"),
    ("abilities", "Abilities", "every Pokémon gets random abilities"),
    ("tm_moves", "TM moves", "random move per TM (HMs unchanged)"),
    ("tm_compat", "TM compatibility", "random who-can-learn-which-TM"),
    ("grottos", "Hidden Grottos", "random Pokémon in every grotto"),
    ("statics", "Static & gift Pokémon", "legendaries, gifts and in-game trades"),
    ("trade_evos", "No trade evolutions", "evolve by level / holding the item instead"),
    ("starters_any", "Starters can be ANY Pokémon", "default: unevolved ones that evolve"),
    ("rival_starter", "Rival keeps & evolves his starter", "uses the starters you didn't pick"),
]
CHOICES = [
    ("power", "Power scaling", ["Off", "Strict (same base stats)", "Lenient (±10 base stats)"]),
    ("catch_min", "Minimum catch rate", ["Off", "At least 75", "At least 150", "255 (max)"]),
    ("trainer_level", "Trainer levels", ["Normal", "+10%", "+20%", "+30%", "+50%"]),
    ("force_evolve", "Fully evolved trainers from", ["Off", "Lv 30", "Lv 35", "Lv 40", "Lv 45", "Lv 50"]),
]
# The randomizer app's defaults: every toggle on except "any starters"; rival on.
DEFAULT_OPTIONS = {k: k != "starters_any" for k, _, _ in TOGGLES}
DEFAULT_OPTIONS.update(power=0, catch_min=0, trainer_level=0, force_evolve=0)

_FLAG_ORDER = ("wild", "starters", "starters_any", "trainers", "abilities", "tm_moves", "tm_compat")
CODE_RE = re.compile(r"\s*BB2R(\d+)-(\d+)-([0-9A-Fa-f]+)(?:-([0-9A-Fa-f]{8}))?\s*")
CODE_VERSION = 7  # BB2R7 = randomizer v1.7.0
BASE_CRC = "52C01A46"  # Boundless Black 2 v1.0.8, the only ROM randomizer v1.7.0 is made for


def flags_of(o: dict) -> int:
    bits = sum(1 << i for i, n in enumerate(_FLAG_ORDER) if o.get(n))
    return (bits | (o["power"] << 7) | (int(o["rival_starter"]) << 9)
            | (int(o["grottos"]) << 10) | (int(o["statics"]) << 11)
            | (o["catch_min"] << 12) | (o["trainer_level"] << 14) | (o["force_evolve"] << 17)
            | (int(o["trade_evos"]) << 20))


def make_code(seed: int, o: dict) -> str:
    return f"BB2R{CODE_VERSION}-{seed}-{flags_of(o):02X}"


def parse_code(code: str):
    """Returns (version, seed, options, base_crc or None). Raises ValueError."""
    m = CODE_RE.fullmatch(code or "")
    if not m:
        raise ValueError("Not a share code. They look like BB2R7-123456789-100E7B-52C01A46.")
    ver, seed, fl = int(m.group(1)), int(m.group(2)), int(m.group(3), 16)
    if not 1 <= ver <= CODE_VERSION:
        raise ValueError(f"This is a BB2R{ver} code; your randomizer (v1.7.0) only reads BB2R1 to BB2R7. "
                         "Update BB2-Randomizer.exe to the same version as your partner.")
    o = {n: bool(fl & (1 << i)) for i, n in enumerate(_FLAG_ORDER)}
    o.update(power=(fl >> 7) & 3 if ver >= 2 else 0,
             rival_starter=bool(fl & (1 << 9)) if ver >= 3 else False,
             grottos=False, statics=False, catch_min=0, trainer_level=0, force_evolve=0,
             trade_evos=False)
    if ver >= 4:
        o.update(grottos=bool(fl & (1 << 10)), statics=bool(fl & (1 << 11)),
                 catch_min=(fl >> 12) & 3, trainer_level=(fl >> 14) & 7, force_evolve=(fl >> 17) & 7)
    if ver >= 5:
        o["trade_evos"] = bool(fl & (1 << 20))
    if o["power"] > 2 or o["trainer_level"] > 4 or o["force_evolve"] > 5:
        raise ValueError("This code has a setting this randomizer version doesn't know.")
    return ver, seed, o, (m.group(4).upper() if m.group(4) else None)


def describe(o: dict) -> list[str]:
    """Short labels for the options that are on, for the UI's option chips."""
    short = {"wild": "Wild", "starters": "Starters", "trainers": "Trainers", "abilities": "Abilities",
             "tm_moves": "TM moves", "tm_compat": "TM compat", "grottos": "Grottos",
             "statics": "Statics & gifts", "trade_evos": "No trade evos",
             "starters_any": "Any starters", "rival_starter": "Rival keeps starter"}
    out = [short[k] for k, _, _ in TOGGLES if o.get(k)]
    for key, label, names in CHOICES:
        if o.get(key):
            out.append(f"{label.split(' from')[0]}: {names[o[key]]}")
    return out


def new_seed() -> int:
    return random.SystemRandom().randrange(1, 10**9)


def file_crc32(path, chunk: int = 1 << 22) -> str:
    crc = 0
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(chunk), b""):
            crc = zlib.crc32(block, crc)
    return f"{crc & 0xFFFFFFFF:08X}"


class RandomizerError(Exception):
    pass


def run(exe, base_rom, out_rom, code: str, on_line=lambda s: None) -> dict:
    """Randomize base_rom into out_rom with a share code. Streams the exe's
    progress lines to on_line. Returns {"code", "fingerprint"}."""
    args = [str(exe), "--cli", str(base_rom), str(out_rom), "--code", code]
    try:
        p = procs.popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                        encoding="utf-8", errors="replace", bufsize=1,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except OSError as e:
        raise RandomizerError(f"Couldn't start the randomizer: {e}") from e
    result, tail = {}, []
    for line in p.stdout:
        line = line.rstrip()
        if not line:
            continue
        tail = (tail + [line])[-15:]
        on_line(line)
        if line.startswith("Share code:"):
            result["code"] = line.split(":", 1)[1].strip()
        elif line.startswith("Output fingerprint:"):
            result["fingerprint"] = line.split(":", 1)[1].strip()
    rc = p.wait()
    if rc != 0 or "code" not in result or not Path(out_rom).exists():
        raise RandomizerError("The randomizer failed:\n" + "\n".join(tail[-6:]))
    return result
