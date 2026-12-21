# Vendored from sidtharthj/boundless-black-randomiser v1.7.0 (tracker/savefile.py), GPL-3.0.
# Unmodified below this header. Used read-only to show playtime, badges and party.
"""
Black 2 / White 2 save-file reader (works for Boundless Black 2 saves).

Offsets follow PKHeX's B2W2 block layout:
  boxes      0x00400 + box*0x1000 (30 x 136-byte stored Pokemon), names at 0x00004 + box*0x28
  party      0x18E00 (count at +4, 6 x 220-byte party Pokemon from +8)
  trainer    0x19400 (name +0x04, TID/SID +0x14, play time +0x24)
  position   0x19500 (zone id +0x04)
  misc       0x21100 (badge bitmask +0x04)
Pokemon data is XOR-encrypted (LCRNG seeded with the checksum; party stats
seeded with the PID) and its four 32-byte blocks are shuffled by the PID.
"""
import struct

SIZE_STORED, SIZE_PARTY = 136, 220
# Gen 5 keeps two copies of the general save block (main + backup). The gap
# between them differs by cart/emulator and dump size (e.g. the backup sits at a
# different offset in melonDS's 1 MB image than in a 512 KB dump), so copies are
# located by their block checksums at load time rather than by a fixed offset.
PART_ALIGN = 0x1000
OFF_BOXES, OFF_BOX_NAMES, OFF_PARTY = 0x400, 0x4, 0x18E00
OFF_TRAINER, OFF_POSITION, OFF_MISC = 0x19400, 0x19500, 0x21100
BOX_COUNT, BOX_SLOTS = 24, 30
VALID_SIZES = (0x80000, 0x100000)  # 512 KB, or 1 MB as written by melonDS

_BLOCK_POSITION = [
    0, 1, 2, 3, 0, 1, 3, 2, 0, 2, 1, 3, 0, 3, 1, 2, 0, 2, 3, 1, 0, 3, 2, 1,
    1, 0, 2, 3, 1, 0, 3, 2, 2, 0, 1, 3, 3, 0, 1, 2, 2, 0, 3, 1, 3, 0, 2, 1,
    1, 2, 0, 3, 1, 3, 0, 2, 2, 1, 0, 3, 3, 1, 0, 2, 2, 3, 0, 1, 3, 2, 0, 1,
    1, 2, 3, 0, 1, 3, 2, 0, 2, 1, 3, 0, 3, 1, 2, 0, 2, 3, 1, 0, 3, 2, 1, 0,
]

# Experience curves by growth rate (personal byte 0x15)
def _exp_for_level(rate, n):
    if n <= 1:
        return 0
    if rate == 0:
        return n ** 3
    if rate == 1:  # erratic
        if n < 50:
            return n ** 3 * (100 - n) // 50
        if n < 68:
            return n ** 3 * (150 - n) // 100
        if n < 98:
            return n ** 3 * ((1911 - 10 * n) // 3) // 500
        return n ** 3 * (160 - n) // 100
    if rate == 2:  # fluctuating
        if n < 15:
            return n ** 3 * ((n + 1) // 3 + 24) // 50
        if n < 36:
            return n ** 3 * (n + 14) // 50
        return n ** 3 * (n // 2 + 32) // 50
    if rate == 3:
        return 6 * n ** 3 // 5 - 15 * n ** 2 + 100 * n - 140
    if rate == 4:
        return 4 * n ** 3 // 5
    if rate == 5:
        return 5 * n ** 3 // 4
    return n ** 3


def level_from_exp(rate, exp):
    lv = 1
    while lv < 100 and _exp_for_level(rate, lv + 1) <= exp:
        lv += 1
    return lv


class SaveError(Exception):
    pass


def _crypt(data, seed):
    out = bytearray(data)
    for i in range(0, len(out) - 1, 2):
        seed = (0x41C64E6D * seed + 0x6073) & 0xFFFFFFFF
        x = seed >> 16
        out[i] ^= x & 0xFF
        out[i + 1] ^= x >> 8
    return out


def decrypt_pokemon(raw):
    """Decrypt + unshuffle a 136/220-byte Pokemon. Returns (data, checksum_ok)."""
    pid, chk = struct.unpack_from("<I", raw, 0)[0], struct.unpack_from("<H", raw, 6)[0]
    body = _crypt(raw[8:SIZE_STORED], chk)
    # Gen 5 block-shuffle order: ((PID >> 13) & 31) has 32 possible values but
    # only 24 orderings exist, so it must be taken mod 24. Without the %24, any
    # Pokemon whose PID lands in 24..31 indexes past _BLOCK_POSITION and crashes
    # (IndexError) -- that is ~1 in 4 of all Pokemon.
    sv = ((pid >> 13) & 31) % 24
    blocks = [body[i * 32:(i + 1) * 32] for i in range(4)]
    body = b"".join(blocks[_BLOCK_POSITION[sv * 4 + i]] for i in range(4))
    extra = bytes(_crypt(raw[SIZE_STORED:], pid)) if len(raw) > SIZE_STORED else b""
    ok = (sum(struct.unpack_from("<64H", body, 0)) & 0xFFFF) == chk
    return bytes(raw[:8]) + body + extra, ok


# Gen 5's font stores the gender symbols as enclosed-number code points
GEN5_GLYPHS = {0x246D: "♂", 0x246E: "♀"}


def fix_glyphs(s):
    return "".join(GEN5_GLYPHS.get(ord(c), c) for c in s)


def read_string(b):
    out = []
    for i in range(0, len(b) - 1, 2):
        c = struct.unpack_from("<H", b, i)[0]
        if c in (0xFFFF, 0x0000):
            break
        out.append(GEN5_GLYPHS.get(c) or (chr(c) if c < 0xD800 else "?"))
    return "".join(out)


def ability_of(d):
    """A Pokemon's ability as Boundless Black 2 reads it: 16-bit, low byte at
    0x15 plus a high byte at 0x43 when the hack's "B2A\\x01" marker sits at
    0x44-0x47 (the hack's own GetBoxMonData hook does exactly this)."""
    ab = d[0x15]
    if d[0x44:0x48] == b"B2A\x01":
        ab |= d[0x43] << 8
    return ab


def parse_pokemon(raw, growth_of=None):
    """Returns a dict, or None for an empty/invalid slot."""
    if not any(raw[:8]):
        return None
    d, ok = decrypt_pokemon(raw)
    species = struct.unpack_from("<H", d, 0x08)[0]
    if not ok or species == 0:
        return None
    iv32 = struct.unpack_from("<I", d, 0x38)[0]
    exp = struct.unpack_from("<I", d, 0x10)[0]
    mon = {
        "pid": struct.unpack_from("<I", d, 0)[0],
        "species": species,
        "form": d[0x40] >> 3,
        # byte 0x40 also holds the gender: bit 1 female, bit 2 genderless
        "gender": None if d[0x40] & 4 else ("F" if d[0x40] & 2 else "M"),
        "nickname": read_string(d[0x48:0x48 + 22]),
        "held_item": struct.unpack_from("<H", d, 0x0A)[0],
        "tid": struct.unpack_from("<H", d, 0x0C)[0],
        "ability": ability_of(d),
        "exp": exp,
        "is_egg": bool((iv32 >> 30) & 1),
        "egg_location": struct.unpack_from("<H", d, 0x7E)[0],
        "met_location": struct.unpack_from("<H", d, 0x80)[0],
        "met_level": d[0x84] & 0x7F,
        "ball": d[0x83],
        "moves": list(struct.unpack_from("<4H", d, 0x28)),
    }
    if len(d) >= SIZE_PARTY:
        mon["level"] = d[0x8C]
        mon["hp"], mon["hp_max"] = struct.unpack_from("<HH", d, 0x8E)
    elif growth_of is not None:
        mon["level"] = level_from_exp(growth_of(species), exp)
    return mon


def _crc16_ccitt(b):
    c = 0xFFFF
    for x in b:
        c ^= x << 8
        for _ in range(8):
            c = ((c << 1) ^ 0x1021) & 0xFFFF if c & 0x8000 else (c << 1) & 0xFFFF
    return c


# (block offset, length, where its CRC16 is stored) for the blocks we read
BLOCK_PARTY = (OFF_PARTY, 0x534, 0x19336)
BLOCK_TRAINER = (OFF_TRAINER, 0xB0, 0x194B2)
BLOCK_MISC = (OFF_MISC, 0xF0, 0x211F2)


def _block_ok(data, base, block):
    off, length, crc_at = block
    return _crc16_ccitt(data[base + off:base + off + length]) == struct.unpack_from("<H", data, base + crc_at)[0]


def _plausible(data, base):
    """A partition holds a real game if its party + trainer blocks pass their
    checksums and a trainer name has been set (a freshly formatted save has none)."""
    if not (_block_ok(data, base, BLOCK_PARTY) and _block_ok(data, base, BLOCK_TRAINER)):
        return False
    return data[base + OFF_PARTY + 4] <= 6 and bool(read_string(data[base + OFF_TRAINER + 4:base + OFF_TRAINER + 0x14]))


def parse_save(data, growth_of=None):
    """Parse a BW2/BB2 .sav (bytes). growth_of(species) -> growth rate, used to
    work out levels of boxed Pokemon from their EXP."""
    if len(data) not in VALID_SIZES:
        raise SaveError(f"Not a DS save file ({len(data)} bytes; expected 512 KB or 1 MB).")
    cands = [b for b in range(0, len(data) - 0x21200 + 1, PART_ALIGN) if _plausible(data, b)]
    if not cands:
        raise SaveError("No valid save data found. Save in-game at least once, then upload the .sav.")

    def playtime(b):
        t = b + OFF_TRAINER + 0x24
        return struct.unpack_from("<H", data, t)[0] * 3600 + data[t + 2] * 60 + data[t + 3]
    base = max(cands, key=playtime)
    tr = base + OFF_TRAINER
    hours = struct.unpack_from("<H", data, tr + 0x24)[0]
    save = {
        "trainer": read_string(data[tr + 0x04:tr + 0x14]),
        "tid": struct.unpack_from("<H", data, tr + 0x14)[0],
        "sid": struct.unpack_from("<H", data, tr + 0x16)[0],
        "playtime": f"{hours}:{data[tr + 0x26]:02d}",
        "badge_mask": data[base + OFF_MISC + 4] if _block_ok(data, base, BLOCK_MISC) else 0,
        "zone": struct.unpack_from("<H", data, base + OFF_POSITION + 4)[0],
        "party": [],
        "boxes": [],
    }
    save["badges"] = bin(save["badge_mask"]).count("1")
    count = data[base + OFF_PARTY + 4]
    for i in range(count):
        o = base + OFF_PARTY + 8 + i * SIZE_PARTY
        mon = parse_pokemon(data[o:o + SIZE_PARTY])
        if mon:
            mon["slot"] = i
            save["party"].append(mon)
    for b in range(BOX_COUNT):
        name = read_string(data[base + OFF_BOX_NAMES + b * 0x28:base + OFF_BOX_NAMES + b * 0x28 + 0x28])
        mons = []
        for s in range(BOX_SLOTS):
            o = base + OFF_BOXES + b * 0x1000 + s * SIZE_STORED
            mon = parse_pokemon(data[o:o + SIZE_STORED], growth_of)
            if mon:
                mon["slot"] = s
                mons.append(mon)
        save["boxes"].append({"name": name or f"BOX {b + 1}", "mons": mons})
    return save
