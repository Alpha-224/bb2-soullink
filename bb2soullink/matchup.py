"""One of the opponent's Pokemon against one of yours, as the lines the battle panel shows.

Everything about the opponent comes from scout.View and estimate.Estimator, so it's only
ever what the player has seen."""
from __future__ import annotations

from dataclasses import dataclass, replace

from . import battle, calc, scout
from .estimate import ABOVE, BASELINE, BELOW, UNCLEAR, Estimate, Estimator, bar_hp, field_for, name_of, theirs, yours
from .romdata import RomData

STAT_NAMES = ("ATTACK", "DEFENSE", "SP. ATK", "SP. DEF", "SPEED")
STAGE_NAMES = ("ATK", "DEF", "SP.A", "SP.D", "SPE", "ACC", "EVA")


@dataclass(frozen=True)
class Line:
    """A move and what it would do."""
    move: int
    name: str
    type: int
    text: str                  # "68–81%", "no effect", "status", "varies"
    ko: str = ""               # "KO", "may KO", "2 hits", "2–3 hits"
    likely: bool = False       # one of the four it most likely has
    pp: tuple = ()             # yours only: (left, most)
    share: float = 0.0         # the most it could do, as a part of full HP; for sorting


@dataclass(frozen=True)
class StatLine:
    name: str
    value: str                 # "77", or "101–104"
    verdict: str               # estimate.ABOVE and so on
    known: bool                # False = nothing has shown it yet, so it's only the baseline


@dataclass(frozen=True)
class Matchup:
    foe: scout.FoeMon
    mine: battle.Mon
    foe_name: str
    ability: str               # "" = not known
    could_be: tuple            # abilities it might have, while that isn't known
    item: str                  # "" = not known
    item_held: bool
    used: tuple                # Lines for the moves it has used
    could_have: tuple          # Lines for the ones it might also have
    yours: tuple               # Lines for your moves
    stats: tuple               # StatLines
    hint: str                  # what an unexpected stat could mean
    order: str                 # who goes first


def percent(low: int, high: int, max_hp: int) -> str:
    a, b = 100 * low // max_hp, 100 * high // max_hp
    if not b:
        return "<1%"
    return f"{a}%" if a == b else f"{a}–{b}%"


def ko_text(low: int, high: int, hp_low: int, hp_high: int) -> str:
    """How many hits it takes, if the target has somewhere from hp_low to hp_high HP."""
    if high <= 0 or hp_high <= 0:
        return ""
    if low >= hp_high:
        return "KO"
    if high >= hp_low:
        return "may KO"
    few, many = -(-hp_low // high), -(-hp_high // max(1, low))
    if few > 5:
        return ""
    return f"{few} hits" if few == many else f"{few}–{many} hits" if many <= 9 else f"{few}+ hits"


def _damage(a_low, a_high, d_low, d_high, move, name, field) -> calc.Hit | None:
    """Lowest and highest over a range of stats: the weaker attacker against the sturdier
    defender, and the other way round."""
    worst = calc.damage(a_low, d_high, move, name, field)
    if worst is None or (a_low, d_high) == (a_high, d_low):
        return worst
    best = calc.damage(a_high, d_low, move, name, field)
    return replace(best, low=worst.low)


def _line(hit, move, name, max_hp, hp, **more) -> Line:
    if hit is None:
        return Line(move.id, name, move.type, "status", **more)
    if hit.note == "unknown":
        return Line(move.id, name, move.type, "varies", **more)
    if not hit.effect:
        return Line(move.id, name, hit.type, "no effect", **more)
    return Line(move.id, name, hit.type, percent(hit.low, hit.high, max_hp), ko_text(hit.low, hit.high, *hp),
                share=hit.high / max_hp, **more)


def build(view: scout.View, est: Estimator, rom: RomData, foe: scout.FoeMon, mine: battle.Mon) -> Matchup:
    stats = {i: est.stat(foe, i) for i in range(5)}
    effect = {i: est.effect(foe, i) for i in range(5)}
    low = theirs(foe, rom, {i: s.low for i, s in effect.items()})
    high = theirs(foe, rom, {i: s.high for i, s in effect.items()})
    me = yours(mine, rom)
    if mine.slot not in view.you.out:
        me = replace(me, stages=(0,) * 7)
    foe_hp = bar_hp(foe.bar, low.max_hp)

    def from_foe(i, likely=False):
        m, name = rom.moves[i], name_of("moves", i)
        return _line(_damage(low, high, me, me, m, name, at_you), m, name, me.max_hp, (me.hp, me.hp), likely=likely)

    def from_you(x):
        m, name = rom.moves[x.id], name_of("moves", x.id)
        return _line(_damage(me, me, low, high, m, name, at_foe), m, name, low.max_hp, foe_hp, pp=(x.pp, x.max_pp))

    at_you, at_foe = field_for(view, view.you), field_for(view, view.foe)
    seen = [x.id for x in foe.moves if x.id < len(rom.moves)]
    likely, others = rom.could_have(foe.species, foe.level, foe.form) if len(seen) < 4 else ((), ())
    if any(i not in likely for i in seen):         # its moves were picked by hand, so nothing's likelier
        likely, others = (), likely + others
    could = [from_foe(i, True) for i in likely if i not in seen]
    could += sorted((from_foe(i) for i in others if i not in seen), key=lambda x: -x.share)
    return Matchup(
        foe=foe, mine=mine, foe_name=name_of("species", foe.species),
        ability=name_of("abilities", foe.ability_now),
        could_be=() if foe.ability_now else tuple(name_of("abilities", a) for a in rom.species(foe.species, foe.form).abilities),
        item=name_of("items", foe.item.id) if foe.item else "", item_held=bool(foe.item and foe.item.held),
        used=tuple(from_foe(i) for i in seen), could_have=tuple(could), yours=tuple(from_you(x) for x in mine.moves),
        stats=tuple(_stat_line(i, s) for i, s in stats.items()), hint=_hint(stats, effect, foe),
        order=_order(view, est, rom, foe, mine, me, at_foe, at_you, stats[calc.SPE]))


def _stat_line(i: int, s: Estimate) -> StatLine:
    value = f"{s.low}" if s.low == s.high else f"{s.low}–{s.high}"
    return StatLine(STAT_NAMES[i], value, s.verdict, bool(s.hits))


def _hint(stats: dict, effect: dict, foe) -> str:
    odd = [s for i, s in stats.items() if s.verdict in (ABOVE, BELOW)]
    if any(s.beyond for s in odd):
        return "Too far off for its stats alone: a hidden item or ability."
    if any(s.verdict == ABOVE for s in odd):
        unseen = [w for w, k in (("item", foe.item), ("ability", foe.ability_now)) if not k]
        return ("Higher than usual: EVs, nature, or a hidden " + " or ".join(unseen) + "." if unseen
                else "Higher than usual: EVs or nature.")
    if odd:
        return "Lower than usual: worse IVs or nature."
    bulk = {effect[i].verdict for i in (calc.DEF, calc.SPD)}      # it could be HP, so no stat is named
    if bulk & {ABOVE, BELOW}:
        return "Takes more than usual: less HP, or worse IVs." if BELOW in bulk else "Takes less than usual: more HP, or EVs."
    if any(s.verdict == UNCLEAR for s in stats.values()):
        return "Its hits don't add up to one stat. Something changed."
    return ""


def _order(view, est, rom, foe, mine, me, at_foe, at_you, s: Estimate) -> str:
    """Who goes first, going by Speed alone."""
    if mine.slot not in view.you.out and foe.slot not in view.foe.out:
        return ""
    if s.verdict == BASELINE and not s.hits:       # anything from no IVs to perfect ones
        lo, hi = rom.species(foe.species, foe.form).stats(foe.level, 0)[5], s.base
    else:
        lo, hi = s.low, s.high
    their = [calc.speed(theirs(foe, rom, {calc.SPE: v}), at_you, bool(view.foe.effects.get("Tailwind"))) for v in (lo, hi)]
    my = calc.speed(me, at_foe, bool(view.you.effects.get("Tailwind")))
    trick = "Trick Room" in view.rooms
    if my > their[1] or my < their[0]:
        return "You're faster" if (my > their[1]) != trick else "It's faster"
    return "Too close to call"
