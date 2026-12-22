"""Builds bb2soullink/names.json: Boundless Black 2's move, item, ability and species names,
by the numbers the game uses. The battle reader needs them to understand the game's
messages. Opens the ROM read-only. Rerun it for a new version of the hack.

usage: python tools/build_names.py <rom.nds> [--check]   (--check writes nothing)

It also checks every battle message the reader looks for against the ROM's own text, so
a reworded message shows up here instead of being missed in a battle.
"""
import json
import re
import sys
from pathlib import Path

from build_species import PKG, TEXT_NARC, narc_files, read_text, rom_file, species_names, struct
from bb2soullink import scout

# list -> entries that identify it (number: name)
LISTS = {"moves": {1: "Pound", 115: "Reflect"}, "items": {1: "Master Ball", 234: "Leftovers"},
         "abilities": {1: "Stench", 22: "Intimidate"}}
SINGULAR = {4: "Poké Ball"}      # the item list comes twice, as "Poké Ball" and "Poké Balls"


def templates(data: bytes) -> list[str]:
    """A text bank as the reader sees it on screen, with every filled-in part as "Xx"."""
    count = struct.unpack_from("<H", data, 2)[0]
    sec = struct.unpack_from("<I", data, 12)[0]
    out = []
    for i in range(count):
        off, n = struct.unpack_from("<IH", data, sec + 4 + i * 8)
        words = list(struct.unpack_from(f"<{n}H", data, sec + off))
        key = words[-1] ^ 0xFFFF if words else 0
        for j in range(n - 1, -1, -1):
            words[j] ^= key
            key = ((key >> 3) | (key << 13)) & 0xFFFF
        out.append(scout.plain_text(words, fill="Xx"))
    return out


def main():
    with open(sys.argv[1], "rb") as f:
        banks = narc_files(rom_file(f, TEXT_NARC))
    names, messages = {"species": species_names(Path(sys.argv[1]))}, set()
    for b in banks:
        try:
            t = read_text(b)
        except (struct.error, IndexError):
            continue
        for key, want in LISTS.items():
            if key == "items":
                want = want | SINGULAR
            if key not in names and all(len(t) > i and t[i] == n for i, n in want.items()):
                names[key] = t
        if any("used Pound!" in x.replace("\ufffe", " ") for x in t[:20]) or any("sandstorm" in x.lower() for x in t):
            messages.update(templates(b))
    missing = [k for k in LISTS if k not in names]
    unused = [p for p in scout.all_patterns() if not any(re.fullmatch(p, m) for m in messages)]
    print({k: len(v) for k, v in names.items()}, f"{len(messages)} messages, {len(scout.all_patterns())} patterns")
    for p in unused:
        print("  PROBLEM no message in the ROM matches", p)
    if missing or unused:
        sys.exit(f"not written (missing lists: {missing})")
    if "--check" not in sys.argv:
        with open(PKG / "names.json", "w", encoding="utf-8") as f:
            json.dump(names, f, ensure_ascii=False, separators=(",", ":"))
        print("wrote", PKG / "names.json")


if __name__ == "__main__":
    main()
