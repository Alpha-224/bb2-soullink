"""Tests for the damage calculator, the stat estimates and the battle panel's numbers.

measured.json holds real hits: what a move did in the game itself, with everything about both
Pokemon known. The rest uses a made-up ROM, so no game files are needed.
"""
import json
import random
import sys
import unittest
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bb2soullink import calc, estimate, matchup, scout
from bb2soullink.romdata import PHYSICAL, SPECIAL, STATUS, TYPES, MoveData, Species
from tests.test_battle import ID, Game

T = {n: i for i, n in enumerate(TYPES)}
MEASURED = json.loads(Path(__file__).with_name("measured.json").read_text(encoding="utf-8"))


def tuples(d):
    return {k: tuple(v) if isinstance(v, list) else v for k, v in d.items()}


class Measured(unittest.TestCase):
    """Every one of these numbers came out of the game."""

    def test_all(self):
        moves = {k: MoveData(**tuples(v)) for k, v in MEASURED["moves"].items()}
        self.assertGreater(len(MEASURED["hits"]), 150)
        for i, case in enumerate(MEASURED["hits"]):
            a, d = (calc.Fighter(**tuples(case[k])) for k in ("a", "d"))
            f = tuples(case.get("field", {}))
            field = calc.Field(**{**f, "screens": frozenset(f.get("screens", ()))})
            hit = calc.damage(a, d, moves[case["move"]], case["move"], field, case.get("crit", False))
            seen = case["seen"]
            with self.subTest(i, move=case["move"], by=a.ability or a.item, on=d.ability, seen=seen):
                self.assertLessEqual(hit.low, sum(seen))
                self.assertGreaterEqual(hit.high, sum(seen))
                if hit.hits == (1, 1) and hit.note != "fixed" and hit.effect:
                    self.assertIn(sum(seen), hit.rolls)


class Names(unittest.TestCase):
    def test_everything_named_in_the_calculator_exists(self):
        """A misspelt name would never match anything, and nobody would notice."""
        groups = {"moves": set().union(*calc.MOVE_GROUPS), "items": set(calc.TYPE_ITEMS),
                  "abilities": {*calc.PINCH, *calc.SKINS, *calc.TYPE_BOOSTS, *calc.ABSORB, *calc.GROUNDED_NOT,
                                *calc.IGNORES_ABILITIES, *calc.FIRM, *calc.HITS_GHOSTS, *estimate.ORDER_ABILITIES}}
        groups["items"] |= estimate.ORDER_ITEMS
        for kind, wanted in groups.items():
            self.assertEqual(sorted(wanted - set(scout.names(kind))), [], kind)


def move(name, type_, category, power, **kw):
    base = dict(accuracy=100, priority=0, hits=(1, 1), effect=0, secondary=False, target=0, contact=False, punch=False,
                sound=False)
    return MoveData(ID["moves"][name], T[type_], category, power, **{**base, **kw})


class Rom:
    """A small stand-in for the ROM's data."""

    def __init__(self):
        known = [move("Tackle", "Normal", PHYSICAL, 50), move("Growl", "Normal", STATUS, 0),
                 move("Reflect", "Psychic", STATUS, 0), move("Pound", "Normal", PHYSICAL, 40),
                 move("Swift", "Normal", SPECIAL, 60), move("Quick Attack", "Normal", PHYSICAL, 40, priority=1),
                 move("Earthquake", "Ground", PHYSICAL, 100, target=4), move("Rock Slide", "Rock", PHYSICAL, 75),
                 move("Double Kick", "Fighting", PHYSICAL, 30, hits=(2, 2))]
        size = max(m.id for m in known) + 1
        table = {m.id: m for m in known}
        blank = move("Pound", "Normal", STATUS, 0)
        self.moves = tuple(table.get(i, blank) for i in range(size))

    def species(self, species, form=0):
        types = (T["Rock"],) * 2 if species == ID["species"]["Boldore"] else (T["Dark"],) * 2
        return Species((70, 105, 105, 50, 40, 20) if types[0] == T["Rock"] else (70, 90, 90, 135, 90, 125), types,
                       (ID["abilities"]["Sturdy"], ID["abilities"]["Sand Force"]), 1020, True)

    def could_have(self, species, level, form=0):
        ids = [ID["moves"][n] for n in ("Rock Slide", "Tackle", "Earthquake", "Growl", "Pound")]
        return tuple(ids[:4]), tuple(ids[4:])


class Battle:
    """A fake battle fought with the calculator's own damage, so the truth is known."""

    def __init__(self, foes=1, moves=("Rock Slide", "Tackle", "Swift", "Earthquake"), **true_stats):
        self.rom = Rom()
        self.g = g = Game([("Boldore", {"moves": moves, "ability": "Sturdy"})] * foes,
                          mine=(("Darkrai", {"moves": ("Pound", "Swift", "Growl", "Quick Attack")}),))
        for m in g.parties[0] + g.parties[1]:
            sp = self.rom.species(m["species"])
            m["max_hp"], *m["stats"] = sp.stats(30)
            m["hp"], m["types"] = m["max_hp"], sp.types
        self.baseline = list(g.foe["stats"])
        for k, v in true_stats.items():
            g.foe["stats"][getattr(calc, k)] = v
        self.me, self.foe = g.parties[0][0], g.foe
        self.est = estimate.Estimator(self.rom)
        self.view = None
        self.look(g.start())
        self.say("What will Darkrai do?")

    def look(self, view=None):
        self.view = view or self.g.see()
        self.est.update(self.view)
        return self.view

    def say(self, text):
        return self.look(self.g.see(text))

    def fighter(self, m, hidden=""):
        return calc.Fighter(30, m["types"], tuple(m["stats"]), m["hp"], m["max_hp"], item=hidden)

    def use(self, by_foe, name, rnd, hidden="", crit=False):
        a, d = (self.foe, self.me) if by_foe else (self.me, self.foe)
        for m in a["moves"]:
            m[3] = m[3] or m[0] == ID["moves"][name]
        self.say(f"The foe's Boldore used {name}!" if by_foe else f"Darkrai used {name}!")
        hit = calc.damage(self.fighter(a, hidden), self.fighter(d), self.rom.moves[ID["moves"][name]], name, crit=crit)
        lost = rnd.choice(hit.rolls)
        d["hp"] = max(0, d["hp"] - lost)
        self.look()
        if crit:
            self.say("A critical hit!")
        return lost

    def turn(self):
        self.say("What will Darkrai do?")

    def heal(self):
        self.me["hp"], self.foe["hp"] = self.me["max_hp"], self.foe["max_hp"]
        self.look()

    def stat(self, i):
        return self.est.stat(self.view.foe.party[0], i)


class Estimates(unittest.TestCase):
    def fight(self, b, turns=5, seed=1, **kw):
        rnd = random.Random(seed)
        for _ in range(turns):
            b.use(False, "Pound", rnd)
            b.use(True, kw.get("foe_move", "Tackle"), rnd, kw.get("hidden", ""), kw.get("crit", False))
            b.turn()
            b.heal()

    def test_nothing_known_at_first(self):
        s = Battle().stat(calc.ATK)
        self.assertEqual((s.verdict, s.hits, s.low, s.high), (estimate.BASELINE, 0, s.base, s.base))

    def test_ordinary_stats_are_as_expected(self):
        for seed in range(6):
            b = Battle()
            self.fight(b, seed=seed)
            for i in (calc.ATK, calc.DEF):
                self.assertEqual(b.stat(i).verdict, estimate.BASELINE)
                self.assertGreater(b.stat(i).hits, 0)
            self.assertEqual(b.stat(calc.SPA).hits, 0)

    def test_high_and_low_attack(self):
        for true, verdict in ((104, estimate.ABOVE), (64, estimate.BELOW)):
            for seed in range(6):
                b = Battle(ATK=true)
                self.fight(b, 8, seed)
                s = b.stat(calc.ATK)
                self.assertEqual(s.verdict, verdict, (true, seed, s))
                self.assertTrue(s.low <= true <= s.high, (true, s))
                self.assertLess(s.high - s.low, 20)

    def test_the_real_stat_is_always_in_the_range(self):
        """Any IVs, EVs and nature, in HP too, which looks just like Defense on an HP bar."""
        rnd, told = random.Random(5), 0
        for _ in range(60):
            b = Battle(moves=("Tackle",))
            sp = b.rom.species(b.foe["species"])
            hp, *_ = sp.stats(30, rnd.randint(0, 31), rnd.choice((0, 0, 252)))
            b.foe["hp"] = b.foe["max_hp"] = hp
            true = sp.stats(30, rnd.randint(0, 31), rnd.choice((0, 0, 252)), rnd.choice((0.9, 1, 1.1)))[1 + calc.DEF]
            b.foe["stats"][calc.DEF] = true
            b.look()
            for _ in range(4):
                b.use(False, "Pound", rnd)
                b.turn()
                b.heal()
            s = b.stat(calc.DEF)
            self.assertGreater(s.hits, 0)
            if s.verdict != estimate.BASELINE:
                told += 1
                self.assertLessEqual(s.low, true)
                self.assertGreaterEqual(s.high, true)
                self.assertEqual(s.verdict, estimate.ABOVE if true > s.base else estimate.BELOW)
            # and the damage comes out right whichever of the two it was, to about a pixel of the bar
            m = matchup.build(b.view, b.est, b.rom, b.view.foe.party[0], b.view.you.party[0])
            pound = next(x for x in m.yours if x.name == "Pound")
            hit = calc.damage(b.fighter(b.me), b.fighter(b.foe), b.rom.moves[pound.move], "Pound")
            low, high = (int(x) for x in pound.text.rstrip("%").split("–"))
            self.assertLessEqual(low, 100 * hit.low // hp + 3)
            self.assertGreaterEqual(high, 100 * hit.high // hp - 3)
        self.assertGreater(told, 5)

    def test_a_hidden_item_is_beyond_what_stats_can_do(self):
        b = Battle(ATK=104)
        self.fight(b, 8, hidden="Choice Band")
        self.assertTrue(b.stat(calc.ATK).beyond)
        m = matchup.build(b.view, b.est, b.rom, b.view.foe.party[0], b.view.you.party[0])
        self.assertIn("hidden item or ability", m.hint)

    def test_critical_hits_are_allowed_for(self):
        for seed in range(4):
            b = Battle()
            self.fight(b, 5, seed, crit=True)
            self.assertEqual((b.stat(calc.ATK).verdict, b.stat(calc.ATK).hits), (estimate.BASELINE, 5))

    def test_a_faint_only_says_at_least(self):
        b = Battle(ATK=104)
        b.me["hp"] = 1
        b.look()
        b.use(True, "Tackle", random.Random(1))
        self.assertEqual(b.me["hp"], 0)
        b.turn()
        self.assertEqual(b.stat(calc.ATK).verdict, estimate.BASELINE)

    def test_damage_from_something_else_is_left_out(self):
        b = Battle()
        b.say("The foe's Boldore used Tackle!")
        b.say("The Normal Gem strengthened Tackle's power!")
        b.me["hp"] -= 60
        b.look()
        b.turn()
        self.assertEqual(b.stat(calc.ATK).hits, 0)
        b.heal()
        b.say("Darkrai is hurt by poison!")
        b.me["hp"] -= 12
        b.look()
        b.turn()
        self.assertEqual(b.stat(calc.ATK).hits, 0)

    def test_speed_from_who_moves_first(self):
        rnd = random.Random(1)
        b = Battle()
        b.me["stats"][calc.SPE] = 30
        b.look()
        b.use(True, "Tackle", rnd)
        b.use(False, "Pound", rnd)
        s = b.stat(calc.SPE)
        self.assertEqual((s.verdict, s.low), (estimate.ABOVE, 30))
        self.assertEqual(s.hits, 1)

    def test_priority_says_nothing_about_speed(self):
        rnd = random.Random(1)
        b = Battle()
        b.use(False, "Quick Attack", rnd)
        b.use(True, "Tackle", rnd)
        self.assertEqual(b.stat(calc.SPE).hits, 0)

    def test_starts_over_with_the_next_battle(self):
        b = Battle(ATK=104)
        self.fight(b)
        self.assertGreater(b.stat(calc.ATK).hits, 0)
        foe = b.view.foe.party[0]
        b.est.update(None)
        self.assertEqual(b.est.stat(foe, calc.ATK).hits, 0)

    def test_hp_bar(self):
        for top in (17, 48, 95, 300, 714):
            for hp in range(top + 1):
                bar = max(1, hp * scout.BAR // top) if hp else 0
                lo, hi = estimate.bar_hp(bar, top)
                self.assertTrue(lo <= hp <= hi, (top, hp, bar, lo, hi))


class Lines(unittest.TestCase):
    def build(self, b):
        return matchup.build(b.view, b.est, b.rom, b.view.foe.party[0], b.view.you.party[0])

    def test_only_used_moves_are_listed_as_used(self):
        b = Battle(moves=("Swift", "Double Kick", "Pound", "Growl"))
        m = self.build(b)
        self.assertEqual(m.used, ())
        self.assertEqual([x.name for x in m.could_have if x.likely], ["Rock Slide", "Tackle", "Earthquake", "Growl"])
        self.assertNotIn("Double Kick", [x.name for x in m.could_have])      # it has it, but nobody's seen it
        b.use(True, "Double Kick", random.Random(1))
        m = self.build(b)
        self.assertEqual([x.name for x in m.used], ["Double Kick"])
        self.assertFalse(any(x.likely for x in m.could_have))                # it doesn't have the usual four
        self.assertIn("Rock Slide", [x.name for x in m.could_have])

    def test_the_likely_ones_stay_likely(self):
        b = Battle()
        b.use(True, "Tackle", random.Random(1))
        self.assertEqual([x.name for x in self.build(b).could_have if x.likely], ["Rock Slide", "Earthquake", "Growl"])

    def test_an_unseen_ability_is_only_a_list_of_possibilities(self):
        b = Battle()
        m = self.build(b)
        self.assertEqual((m.ability, m.could_be), ("", ("Sturdy", "Sand Force")))
        b.look(b.g.popup("Sturdy", 12))
        self.assertEqual((self.build(b).ability, self.build(b).could_be), ("Sturdy", ()))

    def test_the_estimate_is_used_in_the_damage(self):
        rnd, b = random.Random(1), Battle(ATK=104)
        first = next(x for x in self.build(b).could_have if x.name == "Tackle").share
        for _ in range(6):
            b.use(True, "Tackle", rnd)
            b.turn()
            b.heal()
        self.assertGreater(self.build(b).used[0].share, first * 1.2)

    def test_ko_text(self):
        for args, want in (((50, 60, 40, 40), "KO"), ((35, 45, 40, 40), "may KO"), ((20, 24, 40, 40), "2 hits"),
                           ((15, 20, 40, 40), "2–3 hits"), ((3, 4, 40, 40), ""), ((0, 0, 40, 40), ""),
                           ((35, 45, 38, 42), "may KO"), ((1, 10, 30, 30), "3+ hits")):
            self.assertEqual(matchup.ko_text(*args), want, args)

    def test_percent(self):
        self.assertEqual(matchup.percent(27, 33, 100), "27–33%")
        self.assertEqual(matchup.percent(5, 5, 100), "5%")
        self.assertEqual(matchup.percent(1, 1, 300), "<1%")


class Rules(unittest.TestCase):
    def setUp(self):
        self.a = calc.Fighter(50, (T["Psychic"],) * 2, (100,) * 5, 150, 150)

    def hit(self, m, name, a=None, d=None, **field):
        return calc.damage(a or self.a, d or self.a, m, name, calc.Field(**field))

    def test_a_status_move_does_nothing(self):
        self.assertIsNone(self.hit(move("Growl", "Normal", STATUS, 0), "Growl"))

    def test_hitting_two_at_once_is_weaker(self):
        eq = move("Earthquake", "Ground", PHYSICAL, 100, target=4)
        self.assertLess(self.hit(eq, "Earthquake", doubles=True).high, self.hit(eq, "Earthquake").high * .8)

    def test_levitate(self):
        eq = move("Earthquake", "Ground", PHYSICAL, 100)
        floating = replace(self.a, ability="Levitate")
        self.assertEqual(self.hit(eq, "Earthquake", d=floating).high, 0)
        self.assertGreater(self.hit(eq, "Earthquake", d=floating, rooms=("Gravity",)).high, 0)
        self.assertGreater(self.hit(eq, "Earthquake", a=replace(self.a, ability="Mold Breaker"), d=floating).high, 0)

    def test_screens(self):
        tackle = move("Tackle", "Normal", PHYSICAL, 50)
        plain, behind = (self.hit(tackle, "Tackle", screens=frozenset(s)).high for s in ((), ("Reflect",)))
        self.assertAlmostEqual(behind / plain, 0.5, delta=.03)


if __name__ == "__main__":
    unittest.main()
