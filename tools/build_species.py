"""Builds bb2soullink/species.json: Boundless Black 2 species number -> National Dex number.

The hack keeps Gen 1-5 in National Dex order (1-649), fills 650-709 with studio
props, then stores Gen 6-9 in an order of its own. So the numbers in a save can't
be used as dex numbers directly. This reads the ROM's species name list and
matches each name to natdex.json. Opens the ROM read-only. Rerun it if a new
version of the hack adds or moves Pokemon.

usage: python tools/build_species.py <rom.nds> [--check]   (--check writes nothing)
"""
import json
import struct
import sys
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent / "bb2soullink"
TEXT_NARC = "a/0/0/2"
FIRST_NEW, PROPS = 710, range(650, 710)


def norm(s: str) -> str:
    # \u246e and \u246d are the game font's female and male signs (Nidoran)
    s = s.lower().replace("\u246e", "f").replace("\u246d", "m").replace("\u00e9", "e")
    return "".join(c for c in s if c.isalnum())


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
    assert data[:4] == b"NARC"
    btaf = struct.unpack_from("<H", data, 0x0C)[0]
    count = struct.unpack_from("<H", data, btaf + 8)[0]
    btnf = btaf + struct.unpack_from("<I", data, btaf + 4)[0]
    gmif = btnf + struct.unpack_from("<I", data, btnf + 4)[0] + 8
    spans = (struct.unpack_from("<II", data, btaf + 12 + i * 8) for i in range(count))
    return [data[gmif + a:gmif + b] for a, b in spans]


def read_text(data: bytes) -> list[str]:
    """A Gen 5 text bank (first section). Each string is XORed with a rolling key;
    the terminator is always 0xFFFF, so the last word gives the key away."""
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
        out.append("".join(chr(w) for w in words if w < 0xF000).strip())
    return out


def species_names(rom: Path) -> list[str]:
    with open(rom, "rb") as f:
        banks = narc_files(rom_file(f, TEXT_NARC))
    best = []
    for b in banks:
        try:
            t = read_text(b)
        except (struct.error, IndexError):
            continue
        if len(t) > max(700, len(best)) and t[1].lower() == "bulbasaur" and t[4].lower() == "charmander":
            best = t
    if not best:
        sys.exit("couldn't find the species name list in this ROM")
    return best


def shortened(short: str, full: str) -> bool:
    """True if `short` is `full` with letters left out ("ironvalint" / "ironvaliant").
    The hack squeezes names over 10 letters this way."""
    rest = iter(full)
    return all(c in rest for c in short)


def build(names: list[str]):
    """({rom number: dex number}, [problems]). Each species may be used only once."""
    dex = {int(k): norm(v) for k, v in json.load(open(PKG / "natdex.json", encoding="utf-8")).items()}
    roms = {i: norm(n) for i, n in enumerate(names) if i and i not in PROPS}
    by_name = {v: k for k, v in dex.items()}
    table = {i: by_name[n] for i, n in roms.items() if n in by_name}
    left = set(dex) - set(table.values())
    problems = []
    for i, n in roms.items():
        if i in table:
            continue
        hits = [d for d in left if shortened(n, dex[d])]
        if len(hits) == 1:
            table[i] = hits[0]
        else:
            problems.append(f"{i} {names[i]!r} matches {[dex[d] for d in hits]}")
    if len(set(table.values())) != len(table):
        problems.append("two ROM entries matched the same species")
    problems += [f"dex {d} {dex[d]} isn't in the ROM" for d in sorted(set(dex) - set(table.values()))]
    problems += [f"{i} {names[i]!r} should be dex {i}" for i, d in table.items() if i < PROPS.start and i != d]
    return table, problems


def main():
    names = species_names(Path(sys.argv[1]))
    table, problems = build(names)
    print(f"{len(names)} names in the ROM, {len(table)} matched to {len(set(table.values()))} different species")
    for p in problems:
        print("  PROBLEM", p)
    if "--check" in sys.argv:
        return
    if problems:
        sys.exit("not written")
    new = {str(i): d for i, d in sorted(table.items()) if i >= FIRST_NEW}
    with open(PKG / "species.json", "w", encoding="utf-8") as f:
        json.dump(new, f, separators=(",", ":"))
    print("wrote", PKG / "species.json", f"({len(new)} entries, {sum(int(i) != d for i, d in new.items())} of them not in dex order)")


if __name__ == "__main__":
    main()
