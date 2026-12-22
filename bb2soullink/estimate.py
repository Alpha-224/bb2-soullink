"""What the opponent's stats look like, judged only from what you've seen happen.

The game never shows them, so the calculator starts from a baseline: perfect IVs, no EVs, a
neutral nature. Each hit then rules out the stats that couldn't have done that much damage.
Who moves first does the same for Speed.

    e = Estimator(rom)
    e.update(view)             # every scout.View, in order
    e.stat(foe, calc.ATK)      # -> Estimate
    e.effect(foe, calc.DEF)    # the same, but only good for working out damage

You see the opponent's HP as a bar, so a hit that takes a big part of it can mean a low Defense
or simply little HP. `stat` allows for any HP it could have. `effect` puts it all down to the
stat, which gives the right damage without knowing which of the two it is.

It sees nothing but scout.View, so it can't give away more than the player could work out.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, replace

from . import battle, calc, scout
from .calc import DEF, SPD, SPE
from .romdata import STATUS, RomData

BASELINE, ABOVE, BELOW, UNCLEAR = "baseline", "above", "below", "unclear"


@dataclass(frozen=True)
class Estimate:
    low: int
    high: int
    base: int                  # the baseline
    verdict: str = BASELINE
    beyond: bool = False       # further off than any IVs, EVs and nature could explain
    hits: int = 0              # how many hits (or turns) it's based on


# ---------------- turning what's seen into calculator input ----------------

def name_of(kind: str, i) -> str:
    return scout.names(kind)[i] if i else ""


def yours(m: battle.Mon, rom: RomData) -> calc.Fighter:
    """Your own Pokemon, exactly as it is."""
    sp = rom.species(m.species, m.form)
    return calc.Fighter(m.level, m.types, m.stats, m.hp, m.max_hp, m.stages, name_of("abilities", m.ability_now),
                        name_of("items", m.item), m.status, sp.weight, sp.evolves, m.sex, name_of("species", m.species))


def bar_hp(bar: int, max_hp: int) -> tuple:
    """The least and most HP that a bar this long can mean."""
    if bar <= 0:
        return 0, 0
    if bar >= scout.BAR:
        return max_hp, max_hp
    low = 1 if bar == 1 else -(-bar * max_hp // scout.BAR)
    return low, max(low, ((bar + 1) * max_hp - 1) // scout.BAR)


def _max_hps(sp, level: int) -> tuple:
    """The least and most HP one of its kind can have."""
    return sp.stats(level, 0)[0], sp.stats(level, 31, 252)[0]


def theirs(f: scout.FoeMon, rom: RomData, stats: dict | None = None) -> calc.Fighter:
    """One of the opponent's: baseline stats, or `stats` ({calc.ATK: 80}) where given.
    An ability or item that hasn't been seen counts as none."""
    sp = rom.species(f.species, f.form)
    max_hp, *base = sp.stats(f.level)
    for i, v in (stats or {}).items():
        base[i] = v
    return calc.Fighter(f.level, f.types, tuple(base), bar_hp(f.bar, max_hp)[1], max_hp, f.stages,
                        name_of("abilities", f.ability_now), name_of("items", f.item.id) if f.item and f.item.held else "",
                        f.status, sp.weight, sp.evolves, f.sex, name_of("species", f.species))


def field_for(view: scout.View, target: scout.Side) -> calc.Field:
    """The field, for a move aimed at that side."""
    doubles = view.per_side > 1 and sum(1 for m in target.party if m.slot in target.out
                                        and (m.bar if isinstance(m, scout.FoeMon) else m.hp)) > 1
    return calc.Field(view.weather, view.terrain, view.rooms, doubles,
                      frozenset(k for k in ("Reflect", "Light Screen", "Aurora Veil") if target.effects.get(k)))


# ---------------- watching the battle ----------------

@dataclass(frozen=True)
class _Blow:
    by_foe: bool
    foe: scout.FoeMon          # as they were when the move was used
    mine: battle.Mon
    move: int
    field: calc.Field
    crit: bool
    amount: int = 0            # to you: HP lost
    at_least: bool = False     # it was cut short: a faint, or left on 1 HP
    bars: tuple = ()           # to them: HP bar before and after


@dataclass
class _Pending:
    by_foe: bool
    attacker: object
    move: int
    view: scout.View           # just before it
    strikes: list
    crit: bool = False
    odd: bool = False          # something else had a hand in it, like a gem


USED = re.compile(r"(?P<side>[Tt]he foe's |[Tt]he wild |)(?P<who>.+) used (?P<move>[^!]+)!")
PART_OF_A_HIT = re.compile(r"A critical hit.*!|It's (?:super|not very) effective.*|Hit \d* ?time\(s\)!")
YOUR_TURN = re.compile(r"What will .+ do\?")
# these change who goes first
ORDER_ABILITIES = {"Prankster", "Gale Wings", "Triage", "Stall", "Mycelium Might", "Quick Draw"}
ORDER_ITEMS = {"Quick Claw", "Custap Berry", "Lagging Tail", "Full Incense"}


class Estimator:
    def __init__(self, rom: RomData):
        self.rom = rom
        self._reset()

    def _reset(self):
        self._prev: scout.View | None = None
        self._pending: _Pending | None = None
        self._blows: dict[int, list] = {}
        self._speed: dict[int, list] = {}
        self._first = None                 # who used the first move this turn
        self._cache: dict = {}

    def update(self, view: scout.View | None) -> None:
        prev = self._prev
        if view is None or (prev and (view.trainer, view.kind) != (prev.trainer, prev.kind)):
            self._reset()
            prev = None
        if view is None:
            return
        if prev:
            if view.message != prev.message:
                self._message(view.message, prev)
            self._changes(prev, view)
        self._prev = view

    def _message(self, text: str, view: scout.View) -> None:
        m = USED.fullmatch(text)
        if m:
            self._finish()
            self._used(bool(m["side"]), m["who"], m["move"], view)
        elif YOUR_TURN.fullmatch(text):
            self._finish()
            self._first = None
        elif not text or not self._pending:
            return
        elif PART_OF_A_HIT.fullmatch(text):
            self._pending.crit |= text.startswith("A critical")
        elif self._pending.strikes:
            self._finish()
        else:
            self._pending.odd = True

    def _used(self, by_foe: bool, who: str, move_name: str, view: scout.View) -> None:
        move = scout._ids("moves").get(move_name)
        if not move:
            return
        if by_foe:
            users = [f for f in view.foe.party if f.slot in view.foe.out and name_of("species", f.species) == who]
        else:
            users = [m for m in view.you.party if m.slot in view.you.out and any(x.id == move for x in m.moves)]
            users = [m for m in users if m.name == who] or users
        if len(users) != 1:
            self._first = "?"
            return
        self._pending = _Pending(by_foe, users[0], move, view, [])
        if view.per_side == 1:
            self._order(by_foe, move, view)

    def _changes(self, a: scout.View, b: scout.View) -> None:
        """HP lost since the last look."""
        p = self._pending
        if not p:
            return
        if p.by_foe:
            was = {m.slot: m for m in a.you.party}
            for m in b.you.party:
                old = was.get(m.slot)
                if m.slot in a.you.out and old and m.hp < old.hp:
                    p.strikes.append((m.slot, old.hp - m.hp, m.hp <= 1))
        else:
            was = {f.slot: f for f in a.foe.party}
            for f in b.foe.party:
                old = was.get(f.slot)
                if f.slot in a.foe.out and old and f.bar < old.bar:
                    p.strikes.append((f.slot, (old.bar, f.bar), f.fainted))

    def _finish(self) -> None:
        p, self._pending = self._pending, None
        if not p or p.odd or not p.strikes:
            return
        m = self.rom.moves[p.move]
        targets = {s for s, *_ in p.strikes}
        # a crit in a move that hit more than once could have been any of the hits
        if m.category == STATUS or p.crit and len(p.strikes) > 1 or m.hits == (1, 1) and len(p.strikes) > len(targets):
            return
        side = p.view.you if p.by_foe else p.view.foe
        field = field_for(p.view, side)
        for slot, lost, ended in p.strikes:
            target = next((x for x in side.party if x.slot == slot), None)
            if target is None:
                continue
            foe, mine = (p.attacker, target) if p.by_foe else (target, p.attacker)
            blow = _Blow(p.by_foe, foe, mine, p.move, field, p.crit, lost if p.by_foe else 0, ended,
                         () if p.by_foe else lost)
            self._blows.setdefault(foe.slot, []).append(blow)

    # ---- Speed ----

    def _order(self, by_foe: bool, move: int, view: scout.View) -> None:
        if self._first is None:
            self._first = (by_foe, move, view)
            return
        if self._first == "?" or self._first[0] == by_foe:
            self._first = "?"
            return
        first_foe, first_move, before = self._first
        self._first = "?"          # one comparison a turn
        mine = next(m for m in before.you.party if m.slot in before.you.out)
        foe = next(f for f in before.foe.party if f.slot in before.foe.out)
        me = yours(mine, self.rom)
        if (self.rom.moves[move].priority != self.rom.moves[first_move].priority or me.ability in ORDER_ABILITIES
                or name_of("abilities", foe.ability_now) in ORDER_ABILITIES or me.item in ORDER_ITEMS
                or foe.item and name_of("items", foe.item.id) in ORDER_ITEMS):
            return
        faster = first_foe != ("Trick Room" in before.rooms)
        self._speed.setdefault(foe.slot, []).append((faster, foe, before, calc.speed(
            me, field_for(before, before.foe), bool(before.you.effects.get("Tailwind")))))

    # ---- what it adds up to ----

    def _known(self, then: scout.FoeMon, now: scout.FoeMon) -> scout.FoeMon:
        """As it was then, with what has come out about it since."""
        item = then.item or (replace(now.item, held=True) if now.item else None)
        return replace(then, ability=now.ability, ability_now=then.ability_now or now.ability, item=item)

    def _fits(self, blow: _Blow, foe: scout.FoeMon, stat: int, values: range, max_hps: tuple) -> frozenset | None:
        """The values of the stat that could have given this hit; None if it says nothing about it."""
        m, name = self.rom.moves[blow.move], name_of("moves", blow.move)
        whose, attack, defense = calc.uses(m, name)
        if blow.by_foe:
            if whose != "attacker" or stat != attack:
                return None
        elif stat != defense or whose == "defender":
            return None
        known = self._known(blow.foe, foe)
        key = (blow, known.ability_now, known.item, stat, values, max_hps)
        if key not in self._cache:
            self._cache[key] = self._work_out(blow, known, stat, values, max_hps, m, name)
        return self._cache[key]

    def _work_out(self, blow, known, stat, values, max_hps, m, name) -> frozenset | None:
        mine, out = yours(blow.mine, self.rom), set()
        base = theirs(known, self.rom)
        if not blow.by_foe:                    # the least and most HP it can have lost
            spans = [(bar_hp(blow.bars[0], h), bar_hp(blow.bars[1], h)) for h in max_hps]
            least = min(before[0] - (0 if blow.at_least else after[1]) for before, after in spans)
            most = max(before[1] - after[0] for before, after in spans)
        for v in values:
            them = replace(base, stats=base.stats[:stat] + (v,) + base.stats[stat + 1:])
            hit = calc.damage(*((them, mine) if blow.by_foe else (mine, them)), m, name, blow.field, blow.crit)
            if hit is None or hit.note or not hit.effect or m.effect == calc.E_RISING:
                return None
            if blow.by_foe:
                ok = hit.rolls[-1] >= blow.amount if blow.at_least else blow.amount in hit.rolls
            else:
                ok = hit.rolls[-1] >= least and (blow.at_least or hit.rolls[0] <= most)
            if ok:
                out.add(v)
        return frozenset(out)

    def stat(self, foe: scout.FoeMon, stat: int) -> Estimate:
        sp = self.rom.species(foe.species, foe.form)
        return self._estimate(foe, stat, sp, _max_hps(sp, foe.level))

    def effect(self, foe: scout.FoeMon, stat: int) -> Estimate:
        sp = self.rom.species(foe.species, foe.form)
        return self._estimate(foe, stat, sp, (sp.stats(foe.level)[0],))

    def _estimate(self, foe: scout.FoeMon, stat: int, sp, max_hps: tuple) -> Estimate:
        base = sp.stats(foe.level)[stat + 1]
        least, most = sp.stats(foe.level, 0, 0, 0.9)[stat + 1], sp.stats(foe.level, 31, 252, 1.1)[stat + 1]
        if stat == SPE:
            return self._speed_estimate(foe, base, least, most)
        if stat in (DEF, SPD) and len(max_hps) == 1:      # HP counts as part of the stat here
            fewest, highest = _max_hps(sp, foe.level)
            least, most = least * fewest // max_hps[0], -(-most * highest // max_hps[0])
        # wider than stats can really go, so that a hidden item or ability shows up as such
        values = range(max(1, least * 2 // 5), most * 5 // 2 + 1)
        left, n = None, 0
        for blow in self._blows.get(foe.slot, []):
            if blow.foe.species != foe.species:
                continue                                  # it looked like something else then
            fits = self._fits(blow, foe, stat, values, max_hps)
            if fits:
                n += 1
                left = fits if left is None else left & fits
        if left is None:
            return Estimate(base, base, base)
        if not left:
            return Estimate(base, base, base, UNCLEAR, hits=n)
        if min(left) <= base <= max(left):
            return Estimate(base, base, base, hits=n)
        lo, hi = min(left), max(left)
        natural = [v for v in left if least <= v <= most]
        if natural:
            lo, hi = min(natural), max(natural)
        return Estimate(lo, hi, base, ABOVE if lo > base else BELOW, not natural, n)

    def _speed_estimate(self, foe, base, least, most) -> Estimate:
        left, n = set(range(least, most + 1)), 0
        for faster, then, view, mine in self._speed.get(foe.slot, []):
            if then.species != foe.species:
                continue
            f, field = theirs(self._known(then, foe), self.rom), field_for(view, view.you)
            tail = bool(view.foe.effects.get("Tailwind"))
            left = {v for v in left if (lambda s: s >= mine if faster else s <= mine)(
                calc.speed(replace(f, stats=f.stats[:SPE] + (v,)), field, tail))}
            n += 1
        if not left:
            return Estimate(base, base, base, UNCLEAR, hits=n)
        if min(left) > base:
            return Estimate(min(left), max(left), base, ABOVE, hits=n)
        if max(left) < base:
            return Estimate(min(left), max(left), base, BELOW, hits=n)
        return Estimate(base, base, base, hits=n)
