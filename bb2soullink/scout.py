"""What the player has seen of a battle, and nothing more.

battle.py reads the whole battle, secrets included. Scout.update() takes each reading and
gives back a View that holds only what has been on screen:

  opponent's Pokemon   once it's been sent out
  moves                once used
  HP                   the bar, in its 48 pixels, never the number
  item, ability        once the game names it in a message or an ability pop-up
  field and sides      from the game's messages
  never                exact stats, EVs, IVs, nature, how long sleep lasts, how long
                       weather still has (that would give away a weather rock)

Your own side is shown in full, since you can look all of it up in the game.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path

from . import battle as raw

BAR = 48                       # width of an HP bar in pixels
ILLUSION = 149


@lru_cache(maxsize=None)
def names(kind: str) -> tuple:
    """"moves", "items", "abilities" or "species", by the game's numbers."""
    with open(Path(__file__).with_name("names.json"), encoding="utf-8") as f:
        return tuple(json.load(f)[kind])


@lru_cache(maxsize=None)
def _ids(kind: str) -> dict:
    out = {}
    for i, n in enumerate(names(kind)):
        if n.strip("-? ") and i:
            out.setdefault(n, i)
    return out


# ---------------- the game's messages ----------------

def plain_text(codes, fill: str = "") -> str:
    """Character codes -> one line of text. 0xF000 starts a control code: its number, how
    many values follow, and the values. `fill` stands in for the ones that insert a name."""
    out, i = [], 0
    while i < len(codes):
        c = codes[i]
        if c == 0xFFFF:
            break
        if c == 0xF000 and i + 2 < len(codes):
            if codes[i + 1] >> 8 == 1:         # 0x01xx puts in a name or number
                out.append(fill)
            i += 3 + codes[i + 2]
            continue
        out.append(" " if c == 0xFFFE else chr(c) if 32 <= c < 0xF000 else "")
        i += 1
    return re.sub(r" +", " ", "".join(out)).strip()


W = r"(?P<side>[Tt]he foe's |[Tt]he wild |)(?P<who>.+?)"
W2 = r"(?P<side2>[Tt]he foe's |[Tt]he wild |)(?P<who2>.+?)"
I = r"(?P<item>.+?)"
A = r"(?P<ability>.+?)"

# (message, who held the item). "who"/"who2" are named in the message; "other" is someone
# on the other side; "unsaid" could be anyone.
ITEM_MESSAGES = [
    (rf"{W} (?:restored|cured|hung on|fled|boosted) ?.*using its {I}!", "who"),
    (rf"{W}'s {I} (?:cured its|woke it|defrosted it|healed its|snapped it|let it|was burnt).*!", "who"),
    (rf"The {I} (?:sharply |drastically )?raised {W}'s (?:Attack|Defense|Special Attack|Special Defense|Speed|accuracy"
     r"|evasiveness)!", "who"),
    (rf"The {I} weakened the damage to {W}!", "who"),
    (rf"{W} used the {I} to get pumped!", "who"),
    (rf"{W} became fully charged due to its {I}!", "who"),
    (rf"{W} is hurt by its {I}!", "who"),
    (rf"{W} is hurt by {W2}'s {I}!", "who2"),
    (rf"{W} was badly poisoned by the {I}!", "who"),
    (rf"{W} was burned by {I}!", "who"),
    (rf"{W} fell in love from the {I}!", "other"),
    (rf"{W} knocked off {W2}'s {I}!", "who2"),
    (rf"{W} stole {W2}'s {I}!", "who2"),
    (rf"It stole {W}'s {I}!", "who"),
    (rf"{W} stole and ate its target's {I}!", "other"),
    (rf"{W} frisked its target and found one {I}!", "other"),
    (rf"{W} (?:obtained|found|harvested) one {I}[.!]", "who"),
    (rf"{W} received {I} from {W2}!", "who"),
    (rf"{W} dropped its {I}!", "who"),
    (rf"{W} flung its {I}!", "who"),
    (rf"The {I} (?:strengthened|weakened) .+'s power!", "unsaid"),
]
# messages that only one item can cause
ONE_ITEM_MESSAGES = [
    (rf"{W} floats in the air with its Air Balloon!", "who", "Air Balloon"),
    (rf"{W}'s Air Balloon popped!", "who", "Air Balloon"),
    (rf"{W} is switched out with the Eject Button!", "who", "Eject Button"),
    (rf"{W} held up its Red Card against {W2}!", "who", "Red Card"),
    (rf"{W} was hurt by the Rocky Helmet!", "other", "Rocky Helmet"),
    (rf"{W} lost some of its HP!", "who", "Life Orb"),
]
# most abilities get a pop-up; these name one in the message box
ABILITY_MESSAGES = [
    (rf"{W} prevents escape with {A}!", "who"),
    (rf"It traced {W}'s {A}!", "who"),
    (rf"{W} copied {W2}'s {A}!", "who2"),
]

_T = r"(?P<team>your|the foe's|your foe's|the opposing) team"
# (message, what it is, +1 a layer or start / 0 over)
SIDE_MESSAGES = [(p, k, on) for k, on, p in [
    ("Reflect", 1, rf"Reflect raised {_T}'s Defense!"),
    ("Reflect", 0, rf"{_T}'s Reflect wore off!"),
    ("Light Screen", 1, rf"Light Screen raised {_T}'s Special Defense!"),
    ("Light Screen", 0, rf"{_T}'s Light Screen wore off!"),
    ("Aurora Veil", 1, rf"Aurora Veil protected {_T}!"),
    ("Aurora Veil", 0, rf"{_T}'s Aurora Veil wore off!"),
    ("Safeguard", 1, rf"{_T} became cloaked in a mystical veil!"),
    ("Safeguard", 0, rf"{_T} is no longer protected by Safeguard!"),
    ("Mist", 1, rf"{_T} became shrouded in mist!"),
    ("Mist", 0, rf"{_T} is no longer protected by mist!"),
    ("Tailwind", 1, rf"The tailwind blew from behind {_T}!"),
    ("Tailwind", 0, rf"{_T}'s tailwind petered out!"),
    ("Lucky Chant", 1, rf"The Lucky Chant shielded {_T} from critical hits!"),
    ("Lucky Chant", 0, rf"{_T}'s Lucky Chant wore off!"),
    ("Spikes", 1, rf"Spikes were scattered all around (?:the feet of )?{_T}(?:'s feet)?!"),
    ("Spikes", 0, rf"The spikes disappeared from around {_T}'s feet!"),
    ("Toxic Spikes", 1, rf"Poison spikes were scattered all around {_T}'s feet!"),
    ("Toxic Spikes", 0, rf"The poison spikes disappeared from around {_T}'s feet!"),
    ("Stealth Rock", 1, rf"Pointed stones float in the air around {_T}!"),
    ("Stealth Rock", 0, rf"The pointed stones disappeared from around {_T}!"),
    ("Sticky Web", 1, rf"A sticky web spreads out on the ground around {_T}!"),
    ("Sticky Web", 0, rf"The sticky web disappeared from the ground around {_T}!"),
]]
LAYERS = {"Spikes": 3, "Toxic Spikes": 2}
# (message, which part of the field, its new value)
FIELD_MESSAGES = [
    (r"An electric current runs across the battlefield!", "terrain", "Electric"),
    (r"Grass grew to cover the battlefield!", "terrain", "Grassy"),
    (r"Mist swirled around the battlefield!", "terrain", "Misty"),
    (r"The battlefield got weird!", "terrain", "Psychic"),
    (r"The (?:electricity|grass|mist|weirdness) disappeared from the battlefield[.!]", "terrain", None),
    (rf"{W} twisted the dimensions!", "Trick Room", True),
    (r"The twisted dimensions returned to normal!", "Trick Room", False),
    (r"Gravity intensified!", "Gravity", True),
    (r"Gravity returned to normal!", "Gravity", False),
    (r"It created a bizarre area in which the Defense and Sp\. Def stats are swapped!", "Wonder Room", True),
    (r"Wonder Room wore off, and the Defense and Sp\. Def stats returned to normal!", "Wonder Room", False),
    (r"It created a bizarre area in which Pokémon's held items lose their effects!", "Magic Room", True),
    (r"Magic Room wore off, and the held items' effects returned to normal!", "Magic Room", False),
]


def _i(p: str) -> str:
    return p.replace("(?P<team>your|the", "(?P<team>[Yy]our|[Tt]he").replace("|the opposing", "|[Tt]he opposing")


SIDE_MESSAGES = [(_i(p), k, on) for p, k, on in SIDE_MESSAGES]


def all_patterns() -> list[str]:
    """Every message looked for, for tools/build_names.py to check against the ROM."""
    return [p for p, *_ in ITEM_MESSAGES + ONE_ITEM_MESSAGES + ABILITY_MESSAGES + SIDE_MESSAGES + FIELD_MESSAGES]


@lru_cache(maxsize=256)
def _match(pattern: str, text: str):
    m = re.fullmatch(pattern, text)
    return m.groupdict() if m else None


# ---------------- what comes out ----------------

@dataclass(frozen=True)
class KnownItem:
    id: int
    held: bool                 # False once it's been used up, knocked off or taken


@dataclass(frozen=True)
class FoeMon:
    """One of the opponent's Pokemon, as far as it's been seen. On the bench it stays as
    it was when it left."""
    slot: int
    out: bool
    species: int
    level: int
    bar: int                   # HP bar in pixels, 0-48
    fainted: bool
    sex: int
    types: tuple
    stages: tuple
    status: str | None
    effects: tuple
    moves: tuple               # the ones used: battle.Move
    item: KnownItem | None     # None = not known
    ability: int | None        # the one it was sent out with; None = not known
    ability_now: int | None    # differs from it after Trace and the like
    form: int = 0


@dataclass(frozen=True)
class Side:
    party: tuple               # yours: battle.Mon; the opponent's: FoeMon, only those seen
    out: tuple                 # slots of the ones that are out
    effects: dict = field(default_factory=dict)      # "Spikes": 2, "Reflect": 1 ...


@dataclass(frozen=True)
class View:
    kind: str                  # "wild", "trainer", "demo" (the catching lesson) or "other"
    per_side: int
    trainer: int
    you: Side
    foe: Side
    weather: str | None
    weather_turns: int | None  # how long it has lasted, not how long it has left
    terrain: str | None
    rooms: tuple               # "Trick Room", "Gravity" ...
    message: str
    joined_late: bool          # the start was missed, so screens and hazards may be too


@dataclass
class _Notes:
    """What's known about one of the opponent's Pokemon."""
    shown: FoeMon | None = None
    item: int | None = None
    last_item: int = 0         # what it really held last; only to check a message against
    ability: int | None = None
    ability_now: int | None = None
    entry_ability: int = 0     # really has; only to tell its own ability from a changed one
    disguise: raw.Mon | None = None


class Scout:
    """Follows battles from one reading to the next."""

    def __init__(self):
        self._reset()

    def _reset(self):
        self._notes: dict[int, _Notes] = {}
        self._out: tuple = ()
        self._sides = {"you": {}, "foe": {}}
        self._field: dict = {}
        self._started = self._fresh = False
        self._seen_message = self._pending = ()
        self._popups: tuple = ()
        self._text = ""

    def update(self, b: raw.Battle | None) -> View | None:
        if b is None:
            self._reset()
            return None
        if not self._started:
            if not self._begin(b):
                return self._view(b)
        foes = self._foes_out(b)
        self._arrivals(b, foes)
        for m in b.parties[1] + b.parties[3]:
            if m.slot in self._notes and m.item:
                self._notes[m.slot].last_item = m.item
        for p in b.popups:
            if p not in self._popups:
                self._popup(*p)
        self._popups = b.popups
        # a message can be caught half-written, so it has to read the same twice
        if b.message == self._pending and b.message != self._seen_message:
            self._seen_message = b.message
            self._text = plain_text(b.message)
            self._message(self._text, b, foes)
        self._pending = b.message
        for m in foes:
            self._notes[m.slot].shown = self._show(m)
        return self._view(b)

    # ---- following the battle ----

    def _begin(self, b) -> bool:
        """The opponent's Pokemon are in memory a few seconds before they're on screen."""
        if b.message:
            self._started = True             # the first turn's messages: joined partway if unseen before
        elif re.search(r"appeared|sent out", plain_text(b.intro)):
            self._started = self._fresh = True
        else:
            self._fresh = True
        return self._started

    @staticmethod
    def _foes_out(b) -> list:
        sides = [p for p in (b.parties[1], b.parties[3]) if p]
        n = max(1, b.per_side // len(sides))
        return [m for p in sides for m in p[:n]]

    def _arrivals(self, b, foes):
        out = tuple(m.slot for m in foes)
        for m in foes:
            if m.slot in self._out:
                continue
            n = self._notes.setdefault(m.slot, _Notes())
            n.ability_now, n.entry_ability, n.disguise = n.ability, m.ability, None
            if m.ability == ILLUSION:
                party = b.parties[1] if m in b.parties[1] else b.parties[3]
                last = [x for x in party if x.hp][-1:]
                if last and last[0].slot != m.slot:
                    n.disguise = last[0]
        for slot in set(self._out) - set(out):
            n = self._notes[slot]
            n.shown = replace(n.shown, out=False) if n.shown else None
        self._out = out

    def _popup(self, ability: int, slot: int):
        n = self._notes.get(slot)
        if n and slot in self._out:
            self._know_ability(n, ability)

    @staticmethod
    def _know_ability(n: _Notes, ability: int):
        n.ability_now = ability
        if ability == n.entry_ability:
            n.ability = ability

    def _message(self, text: str, b, foes):
        for p, owner in ITEM_MESSAGES:
            m = _match(p, text)
            if m and m["item"] in _ids("items"):
                self._item(_ids("items")[m["item"]], owner, m, b, foes)
        for p, owner, item in ONE_ITEM_MESSAGES:
            m = _match(p, text)
            if m:
                self._item(_ids("items")[item], owner, m, b, foes)
        for p, owner in ABILITY_MESSAGES:
            m = _match(p, text)
            ability = m and _ids("abilities").get(m["ability"])
            if ability and m["side2" if owner == "who2" else "side"]:
                for f in self._named(m[owner], foes):
                    if ability in (f.ability, f.ability_now):
                        self._know_ability(self._notes[f.slot], ability)
        for f in foes:
            # "The foe's Zoroark's illusion wore off!", or any later message by its real name
            if self._notes[f.slot].disguise and re.search(rf"(foe's|wild) {re.escape(names('species')[f.species])}\b", text):
                self._notes[f.slot].disguise = None
                self._know_ability(self._notes[f.slot], ILLUSION)
        for p, key, on in SIDE_MESSAGES:
            m = _match(p, text)
            if m:
                effects = self._sides["you" if m["team"].lower() == "your" else "foe"]
                if on:
                    effects[key] = min(effects.get(key, 0) + 1, LAYERS.get(key, 1))
                else:
                    effects.pop(key, None)
        for p, key, value in FIELD_MESSAGES:
            if _match(p, text) is not None:      # {} when there is nothing to fill in
                self._field[key] = value

    def _named(self, name: str, foes) -> list:
        """The opponent's Pokemon a message means. Two of the same species share a name."""
        species = names("species")
        hits = [f for f in foes if species[(self._notes[f.slot].disguise or f).species] == name]
        return hits or (foes if len(foes) == 1 else [])

    def _item(self, item: int, owner: str, m: dict, b, foes):
        if owner in ("who", "who2"):
            if not m["side" if owner == "who" else "side2"]:
                return                                  # yours
            who = self._named(m[owner], foes)
        elif owner == "other":
            if m["side"]:
                return                                  # happened to them, so it's yours
            who = foes
        else:
            # the message doesn't say whose: leave it if it could be yours
            mine = [x for p in (b.parties[0], b.parties[2]) for x in p[:b.per_side]]
            if any(item in (x.item, x.used_item) for x in mine):
                return
            who = foes
        for f in who:
            n = self._notes[f.slot]
            if item in (f.item, f.used_item, n.last_item):      # guards against a misread message
                n.item = item
                return

    # ---- the result ----

    def _show(self, m: raw.Mon) -> FoeMon:
        n = self._notes[m.slot]
        looks = n.disguise or m
        return FoeMon(slot=m.slot, out=True, species=looks.species, level=m.level,
                      bar=max(1, m.hp * BAR // m.max_hp) if m.hp else 0, fainted=not m.hp, sex=looks.sex,
                      types=looks.types, stages=m.stages, status=m.status, effects=m.effects,
                      moves=tuple(x for x in m.moves if x.used),
                      item=KnownItem(n.item, m.item == n.item) if n.item else None,
                      ability=n.ability, ability_now=n.ability_now, form=looks.form)

    def _view(self, b) -> View:
        yours = b.parties[0]
        weather = raw.WEATHER.get(b.weather, "other") if b.weather else None
        return View(kind=b.kind, per_side=b.per_side, trainer=b.trainer,
                    you=Side(yours, tuple(m.slot for m in yours[:b.per_side]), dict(self._sides["you"])),
                    foe=Side(tuple(n.shown for n in self._notes.values() if n.shown), self._out,
                             dict(self._sides["foe"])),
                    weather=weather, weather_turns=b.weather_turns if weather else None,
                    terrain=self._field.get("terrain"),
                    rooms=tuple(k for k, v in self._field.items() if v is True),
                    message=self._text, joined_late=self._started and not self._fresh)
