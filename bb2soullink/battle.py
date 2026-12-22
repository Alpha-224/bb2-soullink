"""A battle as it is in the game's memory (Boundless Black 2 v1.0.8).

WARNING: this holds everything, including the opponent's whole team, unused moves, items,
abilities and exact stats. Nothing here may be shown to the player directly: scout.py
turns it into what they have seen, and that is the only thing the rest of the launcher
should use.

The game keeps two copies of a battle. One is the game's own working copy, where a whole
turn is worked out at once. The other follows the screen, changing as the animations play.
Only the second is ever read; the first would give away the turn before it's shown.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass
from functools import lru_cache

from . import savefile

MAIN = 0x021DD87C              # pointer to the battle's main block; 0 outside battles
WEATHER_LEFT = 0x021DD8EC      # turns of weather left; 255 = no end

# in the main block
_DISPLAY, _SCREEN_COPY, _FIELD, _MAIN_SIZE = 0x04, 0xC8, 0x2BC, 0x2C0
_PARTY_SIZE, _PARTIES = 0x1C, 4
# in the display block, and the block for the message window that it points to
_MESSAGE, _WINDOW = 0xAC, 0x1C0
_INTRO, _POPUPS, _WINDOW_SIZE = 0x34, (0x90, 0xB4), 0xD8
_TEXT_MAGIC = 0xB6F8D2EC
_MON_SIZE = 0x1F8
NO_SLOT = 0x1F
FOE_SLOT = 12                  # Pokemon numbers: 0-11 are your side, 12 and up the opponent's

KINDS = {0: "wild", 1: "trainer", 4: "demo"}
STYLES = {0: 1, 1: 2, 2: 3, 3: 3}           # battle format -> Pokemon out per side
STATUS = {1: "paralyzed", 2: "asleep", 3: "frozen", 4: "burned", 5: "poisoned"}
EFFECTS = {6: "confused", 7: "in love", 9: "nightmare", 10: "cursed", 11: "taunted", 12: "tormented", 13: "disabled",
           14: "drowsy", 15: "heal block", 18: "seeded"}
WEATHER = {1: "sun", 2: "rain", 3: "hail", 4: "sandstorm"}


class Unreadable(Exception):
    """The memory doesn't look like a battle: it was caught mid-change, or isn't this version."""


@dataclass(frozen=True)
class Move:
    id: int
    pp: int
    max_pp: int
    used: bool


@dataclass(frozen=True)
class Mon:
    slot: int                  # stays with the Pokemon for the whole battle
    species: int               # the hack's number, not the National Dex's
    level: int
    hp: int
    max_hp: int
    item: int
    used_item: int
    ability: int
    ability_now: int           # differs after Trace, Skill Swap and so on
    stats: tuple               # Attack, Defense, Sp. Atk, Sp. Def, Speed, before stages
    types: tuple
    sex: int                   # 0 male, 1 female, 2 none
    stages: tuple              # Attack, Defense, Sp. Atk, Sp. Def, Speed, accuracy, evasion
    status: str | None
    effects: tuple
    moves: tuple
    form: int = 0
    name: str = ""             # its nickname, or the species if it hasn't got one


@dataclass(frozen=True)
class Battle:
    kind: str
    per_side: int              # how many Pokemon each side has out
    trainer: int
    parties: tuple             # you, opponent, your partner, second opponent; those out come first
    weather: int
    weather_turns: int | None  # turns it has lasted so far
    message: tuple             # the message box, as character codes
    intro: tuple               # the same for the messages before the first turn
    popups: tuple              # ability pop-ups: (ability, slot of its Pokemon)


def _pointer(v: int) -> bool:
    return 0x02200000 <= v < 0x02400000 and not v & 3


def _check(cond, what):
    if not cond:
        raise Unreadable(what)


@lru_cache(maxsize=64)          # most of them are the same from one look to the next
def parse_mon(b: bytes, form: int = 0, name: str = "") -> Mon:
    species, max_hp, hp, item, used_item, ability = struct.unpack_from("<6H", b, 0x0C)
    level, slot = b[0x18], b[0x19]
    stages = b[0xFC:0x103]
    _check(0 < species < 2000 and 0 < level <= 100 and hp <= max_hp and max_hp and slot < 24 and max(stages) <= 12,
           "Pokemon")
    cond = [i for i in range(1, 19) if any(b[0x1C + 4 * i:0x20 + 4 * i])]
    moves = []
    for o in range(0x104, 0x104 + 4 * 14, 14):
        mid = struct.unpack_from("<H", b, o)[0]
        if mid:
            moves.append(Move(mid, b[o + 2], b[o + 3], bool(b[o + 5])))
    return Mon(slot, species, level, hp, max_hp, item, used_item, ability, struct.unpack_from("<H", b, 0x13C)[0],
               struct.unpack_from("<5H", b, 0xEE), (b[0xF8], b[0xF9]), b[0xFA], tuple(s - 6 for s in stages),
               next((STATUS[i] for i in cond if i in STATUS), None), tuple(EFFECTS[i] for i in cond if i in EFFECTS),
               tuple(moves), form, name)


@lru_cache(maxsize=64)
def _identity(party_data: bytes) -> tuple:
    """(form, nickname) from the party's own record of it, which is stored as in a save file."""
    if not any(party_data[:8]):
        return 0, ""
    d, ok = savefile.decrypt_pokemon(party_data)
    return (d[0x40] >> 3, savefile.read_string(d[0x48:0x48 + 22])) if ok else (0, "")


def _mon(ram, at: int) -> Mon:
    b = ram.read(at, _MON_SIZE)
    party = struct.unpack_from("<I", b)[0]
    return parse_mon(b, *(_identity(ram.read(party, savefile.SIZE_STORED)) if _pointer(party) else (0, "")))


def _text(ram, ptr: int) -> tuple:
    """A text buffer's characters. Empty if it isn't one."""
    if not _pointer(ptr):
        return ()
    size, n, magic = struct.unpack("<HHI", ram.read(ptr, 8))
    if magic != _TEXT_MAGIC or n > size:
        return ()
    n = min(n, 256)
    return struct.unpack(f"<{n}H", ram.read(ptr + 8, 2 * n))


def read(ram) -> Battle | None:
    """The battle on screen, or None outside one. `ram` needs read(addr, n) and u32(addr)."""
    main = ram.u32(MAIN)
    if not main:
        return None
    _check(_pointer(main), "main block")
    head = ram.read(main, _MAIN_SIZE)
    u32 = lambda o: struct.unpack_from("<I", head, o)[0]
    setup, display, weather_at = u32(0), u32(_DISPLAY), u32(_FIELD)
    _check(_pointer(setup) and _pointer(weather_at) and u32(_SCREEN_COPY) == main, "main block")
    kind, style = struct.unpack("<II", ram.read(setup, 8))
    _check(style in STYLES, "battle format")

    parties = []
    for p in range(_PARTIES):
        o = _SCREEN_COPY + 4 + p * _PARTY_SIZE
        n = head[o + 0x18]
        ptrs = struct.unpack_from("<6I", head, o)[:n]
        _check(n <= 6 and all(map(_pointer, ptrs)), "party")
        parties.append(tuple(_mon(ram, a) for a in ptrs))
    _check(parties[0] and parties[1], "party")

    trainer = 0
    if kind == 1:
        block = struct.unpack("<I", ram.read(setup + 0x4C, 4))[0]
        trainer = ram.u32(block) if _pointer(block) else 0
    weather, lasts = struct.unpack("<II", ram.read(weather_at, 8))
    left = ram.u32(WEATHER_LEFT)
    turns = lasts - left if weather and left <= lasts < 255 else None

    message = intro = ()
    popups = []
    if _pointer(display):
        message = _text(ram, ram.u32(display + _MESSAGE))
        window = ram.u32(display + _WINDOW)
        if _pointer(window):
            w = ram.read(window, _WINDOW_SIZE)
            intro = _text(ram, struct.unpack_from("<I", w, _INTRO)[0])
            for o in _POPUPS:
                # each pop-up starts with a pointer back to its window, once it's set up
                if struct.unpack_from("<I", w, o)[0] == window and w[o + 0x0C] != NO_SLOT:
                    popups.append((struct.unpack_from("<H", w, o + 8)[0], w[o + 0x0C]))
    return Battle(KINDS.get(kind, "other"), STYLES[style], trainer, tuple(parties), weather, turns, message, intro,
                  tuple(popups))
