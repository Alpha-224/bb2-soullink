"""Tests for the battle reader: python -m unittest discover -s tests -t .

They build a small fake DS memory laid out like the game's, so no game files are needed.
The messages are ones recorded from real battles.
"""
import random
import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bb2soullink import battle, scout

MAIN, SETUP, DISPLAY, WINDOW, WEATHER = 0x02200000, 0x02201000, 0x02202000, 0x02203000, 0x02204000
TRAINER, MESSAGE, INTRO, MONS = 0x02205000, 0x02206000, 0x02207000, 0x02210000
ID = {k: {n: i for i, n in reversed(list(enumerate(scout.names(k))))} for k in ("species", "items", "abilities", "moves")}


def text(s: str) -> tuple:
    return tuple(0xFFFE if c == "/" else ord(c) for c in s) + (0xFFFF,)


class Game:
    """A fake battle. Change it, then call see()."""

    def __init__(self, foes, mine=(("Darkrai", {}),), style=0, kind=1):
        self.mem = bytearray(0x400000)
        self.scout = scout.Scout()
        self.style, self.kind = style, kind
        self.parties = [[self.mon(n, i, **kw) for i, (n, kw) in enumerate(mine)],
                        [self.mon(n, 12 + i, **kw) for i, (n, kw) in enumerate(foes)], [], []]
        self.message, self.intro, self.popups = (), (), [(0, battle.NO_SLOT)] * 2
        self.weather = (0, 255, 255)

    @staticmethod
    def mon(name, slot, item=None, ability="Overgrow", moves=("Tackle", "Growl", "Reflect", "Pound"), hp=100, level=30):
        return {"species": ID["species"][name], "slot": slot, "item": ID["items"][item] if item else 0, "used_item": 0,
                "ability": ID["abilities"][ability], "ability_now": ID["abilities"][ability], "hp": hp, "max_hp": 100,
                "level": level, "moves": [[ID["moves"][m], 20, 20, 0] for m in moves], "stats": [50] * 5,
                "stages": [6] * 7, "cond": {}, "types": (0, 0), "sex": 0}

    def read(self, addr, n):
        return bytes(self.mem[addr - 0x02000000:addr - 0x02000000 + n])

    def u32(self, addr):
        return struct.unpack("<I", self.read(addr, 4))[0]

    def put(self, addr, fmt, *v):
        struct.pack_into("<" + fmt, self.mem, addr - 0x02000000, *v)

    def put_text(self, addr, codes):
        self.put(addr, f"HHI{len(codes)}H", 256, len(codes), 0xB6F8D2EC, *codes)

    def write(self):
        self.put(battle.MAIN, "I", MAIN)
        self.put(MAIN, "II", SETUP, DISPLAY)
        self.put(MAIN + 0xC8, "I", MAIN)
        self.put(MAIN + 0x2BC, "I", WEATHER)
        self.put(SETUP, "II", self.kind, self.style)
        self.put(SETUP + 0x4C, "I", TRAINER)
        self.put(TRAINER, "I", 162)
        self.put(WEATHER, "II", *self.weather[:2])
        self.put(battle.WEATHER_LEFT, "I", self.weather[2])
        self.put(DISPLAY + 0xAC, "I", MESSAGE)
        self.put(DISPLAY + 0x1C0, "I", WINDOW)
        self.put(WINDOW + 0x34, "I", INTRO)
        self.put_text(MESSAGE, self.message)
        self.put_text(INTRO, self.intro)
        for o, (ability, slot) in zip((0x90, 0xB4), self.popups):
            self.put(WINDOW + o, "I", WINDOW)
            self.put(WINDOW + o + 8, "H", ability)
            self.put(WINDOW + o + 12, "B", slot)
        for p, party in enumerate(self.parties):
            o = MAIN + 0xC8 + 4 + p * 0x1C
            self.put(o + 0x18, "B", len(party))
            for i, m in enumerate(party):
                a = MONS + m["slot"] * 0x224
                self.put(o + 4 * i, "I", a)
                self.mem[a - 0x02000000:a - 0x02000000 + 0x1F8] = bytes(0x1F8)
                self.put(a + 0x0C, "6H2B", m["species"], m["max_hp"], m["hp"], m["item"], m["used_item"], m["ability"],
                         m["level"], m["slot"])
                for c, v in m["cond"].items():
                    self.put(a + 0x1C + 4 * c, "I", v)
                self.put(a + 0xEE, "5H3B", *m["stats"], *m["types"], m["sex"])
                self.put(a + 0xFC, "7B", *m["stages"])
                self.put(a + 0x13C, "H", m["ability_now"])
                for j, (mid, pp, top, used) in enumerate(m["moves"]):
                    self.put(a + 0x104 + 14 * j, "HBBBB", mid, pp, top, 0, used)

    def see(self, message=None):
        """What the player knows now, after `message` if there is one."""
        if message is not None:
            self.message = text(message)
        self.write()
        self.scout.update(battle.read(self))
        return self.scout.update(battle.read(self))

    def start(self):
        self.see()
        self.intro = text("Trainer Hugh sent/out something!")
        return self.see()

    def popup(self, ability, slot):
        self.popups[slot >= 12] = (ID["abilities"][ability], slot)
        return self.see()

    @property
    def foe(self):
        return self.parties[1][0]


def foe(view, i=0):
    return view.foe.party[i]


class Seen(unittest.TestCase):
    def test_nothing_before_the_first_pokemon_is_sent_out(self):
        g = Game([("Boldore", {}), ("Wingull", {})])
        v = g.see()
        self.assertEqual(v.foe.party, ())
        self.assertFalse(v.joined_late)
        v = g.start()
        self.assertEqual([m.species for m in v.foe.party], [ID["species"]["Boldore"]])
        self.assertFalse(v.joined_late)

    def test_wild(self):
        g = Game([("Boldore", {"item": "Leftovers"})], kind=0)
        self.assertEqual(g.see().foe.party, ())
        g.intro = text("A wild Boldore appeared!")
        v = g.see()
        self.assertEqual((v.kind, v.trainer, len(v.foe.party), v.joined_late), ("wild", 0, 1, False))
        v = g.see("The wild Boldore restored/a little HP using its Leftovers!")
        self.assertEqual(foe(v).item.id, ID["items"]["Leftovers"])

    def test_no_battle(self):
        g = Game([("Boldore", {})])
        self.assertIsNone(battle.read(g))
        g.start()
        self.assertIsNone(g.scout.update(None))

    def test_joining_partway(self):
        g = Game([("Boldore", {})])
        v = g.see("What will Reol do?")
        self.assertTrue(v.joined_late)
        self.assertEqual(len(v.foe.party), 1)

    def test_moves_once_used(self):
        g = Game([("Boldore", {})])
        self.assertEqual(foe(g.start()).moves, ())
        g.foe["moves"][2][1:] = [19, 20, 17]
        self.assertEqual([m.id for m in foe(g.see()).moves], [ID["moves"]["Reflect"]])

    def test_hp_is_a_bar(self):
        g = Game([("Boldore", {})])
        g.foe["hp"] = 50
        self.assertEqual(foe(g.start()).bar, 24)
        g.foe["hp"] = 1
        self.assertEqual((foe(g.see()).bar, foe(g.see()).fainted), (1, False))
        g.foe["hp"] = 0
        self.assertEqual((foe(g.see()).bar, foe(g.see()).fainted), (0, True))

    def test_bench_stays_as_it_left(self):
        g = Game([("Boldore", {}), ("Wingull", {})])
        g.foe["hp"] = 50
        g.start()
        g.parties[1].reverse()
        v = g.see()
        self.assertEqual([(m.slot, m.out) for m in v.foe.party], [(12, False), (13, True)])
        g.parties[1][1]["hp"] = 80          # Regenerator, say: not on screen
        self.assertEqual(foe(g.see()).bar, 24)

    def test_doubles(self):
        g = Game([("Boldore", {}), ("Wingull", {}), ("Granbull", {})], [("Darkrai", {}), ("Pawmot", {})], style=1)
        v = g.start()
        self.assertEqual((v.foe.out, v.you.out, len(v.foe.party)), ((12, 13), (0, 1), 2))


class Items(unittest.TestCase):
    def reveal(self, item, message, foes=None, **kw):
        g = Game(foes or [("Boldore", {"item": item})], **kw)
        self.assertIsNone(foe(g.start()).item)
        v = g.see(message)
        return g, v

    def test_named_in_a_message(self):
        for item, message in [
                ("Leftovers", "The foe's Boldore restored/a little HP using its Leftovers!"),
                ("Sitrus Berry", "The foe's Boldore restored its/health using its Sitrus Berry!"),
                ("Focus Sash", "The foe's Boldore hung on/using its Focus Sash!"),
                ("Lum Berry", "The foe's Boldore restored its/status using its Lum Berry!"),
                ("Quick Claw", "The foe's Boldore's Quick Claw/let it move first!"),
                ("Salac Berry", "The Salac Berry raised/the foe's Boldore's Speed!"),
                ("Air Balloon", "The foe's Boldore floats in the air/with its Air Balloon!"),
                ("Rocky Helmet", "Reol was hurt/by the Rocky Helmet!"),
                ("Life Orb", "The foe's Boldore lost/some of its HP!"),
                ("Leftovers", "Reol knocked off the foe's/Boldore's Leftovers!"),
                ("Oran Berry", "Reol stole and/ate its target's Oran Berry!"),
                ("Fire Gem", "The Fire Gem strengthened/Tackle's power!")]:
            with self.subTest(message=message):
                _, v = self.reveal(item, message)
                self.assertEqual(foe(v).item, scout.KnownItem(ID["items"][item], True))

    def test_used_up(self):
        g, v = self.reveal("Focus Sash", "The foe's Boldore hung on/using its Focus Sash!")
        g.foe["item"], g.foe["used_item"] = 0, g.foe["item"]
        self.assertEqual(foe(g.see()).item, scout.KnownItem(ID["items"]["Focus Sash"], False))

    def test_message_after_the_item_is_gone(self):
        g = Game([("Boldore", {"item": "Leftovers"})])
        g.start()
        g.foe["item"] = 0
        v = g.see("Reol knocked off the foe's/Boldore's Leftovers!")
        self.assertEqual(foe(v).item, scout.KnownItem(ID["items"]["Leftovers"], False))

    def test_yours_doesnt_give_theirs_away(self):
        for item, message in [("Leftovers", "Reol restored/a little HP using its Leftovers!"),
                              ("Life Orb", "Reol lost/some of its HP!"),
                              ("Rocky Helmet", "The foe's Boldore was hurt/by the Rocky Helmet!"),
                              ("Fire Gem", "The Fire Gem strengthened/Tackle's power!")]:
            with self.subTest(message=message):
                _, v = self.reveal(item, message, mine=[("Darkrai", {"item": item})])
                self.assertIsNone(foe(v).item)

    def test_the_right_one_in_doubles(self):
        _, v = self.reveal(None, "The foe's Wingull restored/a little HP using its Leftovers!", style=1,
                           foes=[("Boldore", {"item": "Leftovers"}), ("Wingull", {"item": "Leftovers"})])
        self.assertEqual([bool(m.item) for m in v.foe.party], [False, True])

    def test_half_written_message_is_ignored(self):
        g = Game([("Boldore", {"item": "Leftovers"})])
        g.start()
        g.message = text("The foe")
        g.write()
        self.assertNotEqual(g.scout.update(battle.read(g)).message, "The foe")


class Abilities(unittest.TestCase):
    def test_popup(self):
        g = Game([("Boldore", {"ability": "Intimidate"})])
        self.assertIsNone(foe(g.start()).ability)
        v = g.popup("Intimidate", 12)
        self.assertEqual(foe(v).ability, ID["abilities"]["Intimidate"])

    def test_yours_isnt_theirs(self):
        g = Game([("Boldore", {"ability": "Intimidate"})], [("Darkrai", {"ability": "Intimidate"})])
        g.start()
        self.assertIsNone(foe(g.popup("Intimidate", 0)).ability)

    def test_trace(self):
        g = Game([("Ivysaur", {"ability": "Trace"}), ("Wingull", {})])
        g.start()
        g.popup("Trace", 12)
        g.foe["ability_now"] = ID["abilities"]["Thermal Exchange"]
        v = g.popup("Thermal Exchange", 12)
        self.assertEqual((foe(v).ability, foe(v).ability_now),
                         (ID["abilities"]["Trace"], ID["abilities"]["Thermal Exchange"]))
        g.parties[1].reverse()
        g.see()
        g.parties[1].reverse()
        self.assertEqual(foe(g.see()).ability_now, ID["abilities"]["Trace"])

    def test_illusion(self):
        g = Game([("Zoroark", {"ability": "Illusion"}), ("Wingull", {}), ("Granbull", {})])
        v = g.start()
        self.assertEqual((foe(v).species, foe(v).ability), (ID["species"]["Granbull"], None))
        self.assertEqual(foe(g.see("The foe's Granbull used/Tackle!")).species, ID["species"]["Granbull"])
        v = g.see("The foe's Zoroark's/illusion wore off!")
        self.assertEqual(foe(v).species, ID["species"]["Zoroark"])
        self.assertEqual(foe(v).ability, ID["abilities"]["Illusion"])


class Field(unittest.TestCase):
    def test_sides(self):
        g = Game([("Boldore", {})])
        g.start()
        g.see("Spikes were scattered all around/your team's feet!")
        g.see("The foe's Boldore used/Spikes!")
        v = g.see("Spikes were scattered all around/your team's feet!")
        self.assertEqual((v.you.effects, v.foe.effects), ({"Spikes": 2}, {}))
        g.see("Pointed stones float in the air/around your foe's team!")
        v = g.see("Light Screen raised/the opposing team's Special Defense!")
        self.assertEqual(v.foe.effects, {"Stealth Rock": 1, "Light Screen": 1})
        g.see("The opposing team's Light Screen/wore off!")
        v = g.see("The spikes disappeared from/around your team's feet!")
        self.assertEqual((v.you.effects, v.foe.effects), ({}, {"Stealth Rock": 1}))

    def test_terrain_and_rooms(self):
        g = Game([("Boldore", {})])
        g.start()
        self.assertEqual(g.see("Grass grew to cover/the battlefield!").terrain, "Grassy")
        self.assertIsNone(g.see("The grass disappeared/from the battlefield.").terrain)
        self.assertEqual(g.see("The foe's Boldore twisted/the dimensions!").rooms, ("Trick Room",))
        self.assertEqual(g.see("The twisted dimensions returned/to normal!").rooms, ())

    def test_weather_counts_up(self):
        g = Game([("Boldore", {})])
        g.start()
        g.weather = (2, 8, 6)
        v = g.see()
        self.assertEqual((v.weather, v.weather_turns), ("rain", 2))


class NoLeaks(unittest.TestCase):
    """Change everything the player hasn't seen: what comes out must not change at all."""

    SCRIPT = ["What will Reol do?", "The foe's Boldore used/Tackle!", "Reol lost/some of its HP!", "A critical hit!",
              "Reol restored/a little HP using its Leftovers!", "Reol was hurt/by the Rocky Helmet!",
              "The foe's Boldore was hurt/by the Rocky Helmet!", "The Fire Gem strengthened/Tackle's power!"]

    def play(self, seed, abilities=("Overgrow",)):
        rnd = random.Random(seed)
        items = [x for x in ID["items"] if x not in ("Rocky Helmet", "Fire Gem", "Life Orb")]
        moves = [x for x in ID["moves"] if x.strip("-")]
        species = list(ID["species"])[1:600]

        def secret(name):
            m = {"item": rnd.choice(items), "ability": rnd.choice(abilities),
                 "moves": ["Tackle"] + rnd.sample(moves, 3)}
            return name, m
        g = Game([secret("Boldore")] + [secret(rnd.choice(species)) for _ in range(rnd.randint(1, 5))],
                 [("Darkrai", {"item": "Leftovers"})])
        for m in g.parties[1]:
            m["stats"] = [rnd.randint(5, 200) for _ in range(5)]
            m["max_hp"] = rnd.randint(1, 4) * 48
            m["hp"] = m["max_hp"] // 2
        out = [g.start()]
        g.foe["moves"][0][1:] = [19, 20, 17]
        g.foe["cond"] = {2: rnd.randint(1, 200)}
        g.weather = (2, *rnd.choice([(5, 4), (8, 7)]))
        out += [g.see(m) for m in self.SCRIPT]
        return out

    def test_hidden_things_never_show(self):
        abilities = [a for a in ID["abilities"] if a.strip("-") and a != "Illusion"]
        first = self.play(0, abilities)
        for seed in range(1, 60):
            self.assertEqual(self.play(seed, abilities), first)


class Bad(unittest.TestCase):
    def test_nonsense_is_refused(self):
        g = Game([("Boldore", {})])
        g.start()
        g.put(MONS + 12 * 0x224 + 0x10, "H", 999)      # more HP than its maximum
        self.assertRaises(battle.Unreadable, battle.read, g)
        g.put(battle.MAIN, "I", 0x12345678)
        self.assertRaises(battle.Unreadable, battle.read, g)


if __name__ == "__main__":
    unittest.main()
