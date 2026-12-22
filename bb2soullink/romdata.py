"""What the battle panel needs from the ROM: base stats, types, abilities, level-up moves
and move data. Read from the ROM you play, because the randomizer changes abilities and
learnsets with every seed. The ROM is only ever opened for reading."""
from __future__ import annotations

import struct
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

PERSONAL, LEARNSETS, EVOLUTIONS, MOVES = "a/0/1/6", "a/0/1/8", "a/0/1/9", "a/0/2/1"
TYPES = ("Normal", "Fighting", "Flying", "Poison", "Ground", "Rock", "Bug", "Ghost", "Steel", "Fire", "Water",
         "Grass", "Electric", "Psychic", "Ice", "Dragon", "Dark", "Fairy")
STATUS, PHYSICAL, SPECIAL = 0, 1, 2


class RomDataError(Exception):
    pass


def rom_file(f, path: str) -> bytes:
    """One file out of an NDS ROM's file system."""
    f.seek(0)
    head = f.read(0x200)
    fnt_off, fnt_len, fat_off, _ = struct.unpack_from("<4I", head, 0x40)
    f.seek(fnt_off)
    fnt = f.read(fnt_len)
    folder = 0xF000
    parts = path.split("/")
    for depth, want in enumerate(parts):
        sub, file_id = struct.unpack_from("<IH", fnt, (folder & 0xFFF) * 8)
        while True:
            t = fnt[sub]
            if t == 0:
                raise KeyError(path)
            name = fnt[sub + 1:sub + 1 + (t & 0x7F)].decode("ascii")
            sub += 1 + (t & 0x7F)
            if t & 0x80:
                child = struct.unpack_from("<H", fnt, sub)[0]
                sub += 2
                if name == want and depth < len(parts) - 1:
                    folder = child
                    break
            else:
                if name == want and depth == len(parts) - 1:
                    f.seek(fat_off + file_id * 8)
                    start, end = struct.unpack("<II", f.read(8))
                    f.seek(start)
                    return f.read(end - start)
                file_id += 1


def narc_files(data: bytes) -> list[bytes]:
    if data[:4] != b"NARC":
        raise ValueError("not a NARC archive")
    btaf = struct.unpack_from("<H", data, 0x0C)[0]
    count = struct.unpack_from("<H", data, btaf + 8)[0]
    btnf = btaf + struct.unpack_from("<I", data, btaf + 4)[0]
    gmif = btnf + struct.unpack_from("<I", data, btnf + 4)[0] + 8
    spans = (struct.unpack_from("<II", data, btaf + 12 + i * 8) for i in range(count))
    return [data[gmif + a:gmif + b] for a, b in spans]


@dataclass(frozen=True)
class MoveData:
    id: int
    type: int                  # index into TYPES
    category: int              # STATUS, PHYSICAL or SPECIAL
    power: int                 # 1 = worked out in some other way
    accuracy: int              # over 100 = never misses
    priority: int
    hits: tuple                # (fewest, most) strikes
    effect: int                # the game's number for what the move does
    secondary: bool            # has an added effect (what Sheer Force gives up)
    target: int                # 4 = everyone around, 5 = both opponents, else one Pokemon
    contact: bool
    punch: bool
    sound: bool

    @property
    def spread(self) -> bool:
        return self.target in (4, 5)


@dataclass(frozen=True)
class Species:
    base: tuple                # HP, Attack, Defense, Sp. Atk, Sp. Def, Speed
    types: tuple
    abilities: tuple           # the different ones it can have
    weight: int                # tenths of a kilo
    evolves: bool

    def stats(self, level: int, iv: int = 31, ev: int = 0, nature: float = 1.0) -> tuple:
        """Max HP, then Attack, Defense, Sp. Atk, Sp. Def, Speed."""
        core = [(2 * b + iv + ev // 4) * level // 100 for b in self.base]
        if self.base[0] == 1:      # Shedinja
            return (1, *(int((c + 5) * nature) for c in core[1:]))
        return (core[0] + level + 10, *(int((c + 5) * nature) for c in core[1:]))


def _abilities(b: bytes) -> tuple:
    """The hack has over 255 abilities, so entries marked "B2\\x01" keep the high bytes elsewhere."""
    high = b[0x35:0x38] if b[0x39:0x3C] == b"B2\x01" else bytes(3)
    return tuple(dict.fromkeys(lo | hi << 8 for lo, hi in zip(b[0x18:0x1B], high) if lo | hi << 8))


def _move(i: int, b: bytes) -> MoveData:
    effect = struct.unpack_from("<H", b, 0x10)[0]
    flags = struct.unpack_from("<I", b, 0x20)[0]
    # an added effect: flinching, a status (8 is only being trapped), lowering the target's
    # stats, or raising your own. Lowering your own (Overheat) is a cost, not an effect.
    added = b[0x0F] or (b[1] == 4 and b[8] != 8) or b[1] == 6 or (b[1] == 7 and b[0x18] < 0x80)
    return MoveData(id=i, type=b[0], category=b[2], power=b[3], accuracy=b[4], priority=struct.unpack_from("b", b, 6)[0],
                    hits=(b[7] & 15 or 1, b[7] >> 4 or 1), effect=effect,
                    secondary=bool(b[2] and added),
                    target=b[0x14], contact=bool(flags & 1), punch=bool(flags & 0x80), sound=bool(flags & 0x100))


class RomData:
    def __init__(self, path):
        self.path = Path(path)
        try:
            with open(path, "rb") as f:
                self._personal, self._learnsets, self._evolutions, moves = (
                    narc_files(rom_file(f, p)) for p in (PERSONAL, LEARNSETS, EVOLUTIONS, MOVES))
            self.moves = tuple(_move(i, b) for i, b in enumerate(moves))
            self.species(1)
        except (OSError, ValueError, KeyError, IndexError, struct.error) as e:
            raise RomDataError(f"{self.path.name} couldn't be read: {e or type(e).__name__}") from e

    def _entry(self, species: int, form: int) -> int:
        """Forms with their own data come after all the species."""
        b = self._personal[species]
        first, count = struct.unpack_from("<H", b, 0x1C)[0], b[0x20]
        return first + form - 1 if first and 0 < form < count else species

    @lru_cache(maxsize=512)
    def species(self, species: int, form: int = 0) -> Species:
        i = self._entry(species, form)
        b = self._personal[i]
        hp, atk, dfn, spe, spa, spd = b[:6]
        evo = self._evolutions[i]
        return Species((hp, atk, dfn, spa, spd, spe), (b[6], b[7]), _abilities(b), struct.unpack_from("<H", b, 0x26)[0],
                       any(struct.unpack_from("<H", evo, o)[0] for o in range(0, len(evo) - 5, 6)))

    @lru_cache(maxsize=512)
    def learnset(self, species: int, form: int = 0) -> tuple:
        """((move, level), ...) in the order they're learned."""
        out = []
        for move, level in struct.iter_unpack("<HH", self._learnsets[self._entry(species, form)]):
            if move == 0xFFFF:
                break
            out.append((move, level))
        return tuple(out)

    def could_have(self, species: int, level: int, form: int = 0) -> tuple:
        """(likely, others): the last four moves it would have learned by now, which is what
        the game gives wild and trainer Pokemon, and the earlier ones. Newest first."""
        known = [m for m, lv in self.learnset(species, form) if lv <= level]
        likely = tuple(dict.fromkeys(reversed(known[-4:])))
        return likely, tuple(m for m in dict.fromkeys(reversed(known[:-4])) if m not in likely)
