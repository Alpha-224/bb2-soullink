"""Damage, worked out the way the game does it: whole numbers, rounded at every step.

`damage(attacker, defender, move, field)` gives a Hit, or None for a status move. An
ability or item left as "" counts as having no effect, which is how something the player
hasn't seen yet is treated.

The hack runs newer battle rules on the Gen 5 game. The numbers here that differ between
generations were measured in the game itself (see tests/test_calc.py).
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace

from .romdata import PHYSICAL, SPECIAL, STATUS, TYPES, MoveData

NORMAL, FIGHTING, FLYING, POISON, GROUND, ROCK, BUG, GHOST, STEEL, FIRE, WATER, GRASS, ELECTRIC, PSYCHIC, ICE, \
    DRAGON, DARK, FAIRY = range(18)
ATK, DEF, SPA, SPD, SPE = range(5)

# type chart: attacking type -> (doubled, halved, no effect)
_CHART = {
    NORMAL: ((), (ROCK, STEEL), (GHOST,)),
    FIGHTING: ((NORMAL, ROCK, STEEL, ICE, DARK), (FLYING, POISON, BUG, PSYCHIC, FAIRY), (GHOST,)),
    FLYING: ((FIGHTING, BUG, GRASS), (ROCK, STEEL, ELECTRIC), ()),
    POISON: ((GRASS, FAIRY), (POISON, GROUND, ROCK, GHOST), (STEEL,)),
    GROUND: ((POISON, ROCK, STEEL, FIRE, ELECTRIC), (BUG, GRASS), (FLYING,)),
    ROCK: ((FLYING, BUG, FIRE, ICE), (FIGHTING, GROUND, STEEL), ()),
    BUG: ((GRASS, PSYCHIC, DARK), (FIGHTING, FLYING, POISON, GHOST, STEEL, FIRE, FAIRY), ()),
    GHOST: ((GHOST, PSYCHIC), (DARK,), (NORMAL,)),
    STEEL: ((ROCK, ICE, FAIRY), (STEEL, FIRE, WATER, ELECTRIC), ()),
    FIRE: ((BUG, STEEL, GRASS, ICE), (ROCK, FIRE, WATER, DRAGON), ()),
    WATER: ((GROUND, ROCK, FIRE), (WATER, GRASS, DRAGON), ()),
    GRASS: ((GROUND, ROCK, WATER), (FLYING, POISON, BUG, STEEL, FIRE, GRASS, DRAGON), ()),
    ELECTRIC: ((FLYING, WATER), (GRASS, ELECTRIC, DRAGON), (GROUND,)),
    PSYCHIC: ((FIGHTING, POISON), (STEEL, PSYCHIC), (DARK,)),
    ICE: ((FLYING, GROUND, GRASS, DRAGON), (STEEL, FIRE, WATER, ICE), ()),
    DRAGON: ((DRAGON,), (STEEL,), (FAIRY,)),
    DARK: ((GHOST, PSYCHIC), (FIGHTING, DARK, FAIRY), ()),
    FAIRY: ((FIGHTING, DRAGON, DARK), (POISON, STEEL, FIRE), ()),
}


def type_effect(attacking: int, defending: int) -> float:
    double, half, none = _CHART[attacking]
    return 2.0 if defending in double else 0.5 if defending in half else 0.0 if defending in none else 1.0


@dataclass(frozen=True)
class Fighter:
    level: int
    types: tuple
    stats: tuple                       # Attack, Defense, Sp. Atk, Sp. Def, Speed, before stages
    hp: int
    max_hp: int
    stages: tuple = (0,) * 7
    ability: str = ""
    item: str = ""
    status: str | None = None
    weight: int = 0                    # tenths of a kilo
    evolves: bool = False
    sex: int = 2
    name: str = ""


@dataclass(frozen=True)
class Field:
    weather: str | None = None
    terrain: str | None = None
    rooms: tuple = ()
    doubles: bool = False              # two targets in reach: moves that hit both are weaker
    screens: frozenset = field(default_factory=frozenset)      # on the side that's being hit


@dataclass(frozen=True)
class Hit:
    low: int                           # the whole move, all of its strikes
    high: int
    rolls: tuple = ()                  # one strike's possible damage, lowest first
    hits: tuple = (1, 1)               # how many strikes
    effect: float = 1.0                # type matchup: 0 = no effect, 2 = super effective
    note: str = ""                     # "unknown": depends on something that can't be told
    type: int = 0                      # the type it really hits with


# ---------------- groups of moves, by name ----------------
# The game marks contact, punching and sound moves itself; these newer groups it doesn't.

BITING = {"Bite", "Crunch", "Hyper Fang", "Fire Fang", "Ice Fang", "Thunder Fang", "Poison Fang", "Psychic Fangs"}
PULSE = {"Aura Sphere", "Dark Pulse", "Dragon Pulse", "Water Pulse", "Origin Pulse"}
SLICING = {"Cut", "Razor Leaf", "Slash", "Fury Cutter", "Air Cutter", "Aerial Ace", "Leaf Blade", "Night Slash",
           "Air Slash", "X-Scissor", "Psycho Cut", "Cross Poison", "Sacred Sword", "Razor Shell", "Secret Sword",
           "Solar Blade", "Behemoth Blade", "Aqua Cutter", "Kowtow Cleave", "Bitter Blade"}
BALLS = {"Egg Bomb", "Barrage", "Sludge Bomb", "Octazooka", "Zap Cannon", "Shadow Ball", "Mist Ball", "Ice Ball",
         "Weather Ball", "Bullet Seed", "Rock Blast", "Gyro Ball", "Aura Sphere", "Seed Bomb", "Focus Blast",
         "Energy Ball", "Mud Bomb", "Rock Wrecker", "Magnet Bomb", "Electro Ball", "Acid Spray", "Searing Shot",
         "Pyro Ball"}
WIND = {"Gust", "Twister", "Whirlwind", "Icy Wind", "Heat Wave", "Air Cutter", "Hurricane", "Petal Blizzard",
        "Fairy Wind", "Blizzard"}
MOVE_GROUPS = (BITING, PULSE, SLICING, BALLS, WIND)

# the game's effect numbers (MoveData.effect)
E_BIDE, E_OHKO, E_HALF, E_40, E_LEVEL, E_PSYWAVE, E_COUNTER, E_LOW_HP = 26, 38, 40, 41, 87, 88, 89, 99
E_RISING, E_FRIENDSHIP, E_PRESENT, E_FRUSTRATION, E_MAGNITUDE, E_20, E_HIDDEN_POWER = 104, 121, 122, 123, 126, 130, 135
E_MIRROR_COAT, E_CHARGE_SPA, E_EARTHQUAKE, E_SOLAR, E_BEAT_UP, E_SPIT_UP = 144, 145, 147, 151, 154, 161
E_FACADE, E_SMELLING_SALT, E_BREAK_SCREENS, E_ENDEAVOR, E_HIGH_HP = 169, 171, 186, 189, 190
E_WEIGHT, E_WEATHER_BALL, E_WAKE_UP, E_GYRO, E_BRINE, E_NATURAL_GIFT, E_METAL_BURST = 196, 203, 217, 219, 221, 222, 227
E_FLING, E_TRUMP, E_TARGET_HP, E_PUNISHMENT, E_PLATE, E_HITS_DEFENSE, E_VENOSHOCK = 233, 235, 237, 245, 268, 282, 283
E_ALWAYS_CRITS, E_WEIGHT_RATIO, E_ELECTRO_BALL, E_FOUL_PLAY, E_IGNORES_STAGES, E_STORED = 288, 291, 293, 297, 303, 305
E_HEX, E_ACROBATICS, E_FINAL_GAMBIT, E_BULLDOZE = 310, 317, 320, 70
RECOIL = {45, 48, 198, 253, 262, 269}
CANT_TELL = {E_BIDE, E_COUNTER, E_HIDDEN_POWER, E_MIRROR_COAT, E_BEAT_UP, E_SPIT_UP, E_NATURAL_GIFT, E_METAL_BURST,
             E_FLING, E_TRUMP}

TYPE_ITEMS = {
    "SilverPowder": BUG, "Metal Coat": STEEL, "Soft Sand": GROUND, "Hard Stone": ROCK, "Miracle Seed": GRASS,
    "BlackGlasses": DARK, "Black Belt": FIGHTING, "Magnet": ELECTRIC, "Mystic Water": WATER, "Sharp Beak": FLYING,
    "Poison Barb": POISON, "NeverMeltIce": ICE, "Spell Tag": GHOST, "TwistedSpoon": PSYCHIC, "Charcoal": FIRE,
    "Dragon Fang": DRAGON, "Silk Scarf": NORMAL, "Sea Incense": WATER, "Wave Incense": WATER, "Odd Incense": PSYCHIC,
    "Rock Incense": ROCK, "Rose Incense": GRASS, "Flame Plate": FIRE, "Splash Plate": WATER, "Zap Plate": ELECTRIC,
    "Meadow Plate": GRASS, "Icicle Plate": ICE, "Fist Plate": FIGHTING, "Toxic Plate": POISON, "Earth Plate": GROUND,
    "Sky Plate": FLYING, "Mind Plate": PSYCHIC, "Insect Plate": BUG, "Stone Plate": ROCK, "Spooky Plate": GHOST,
    "Draco Plate": DRAGON, "Dread Plate": DARK, "Iron Plate": STEEL}
PINCH = {"Overgrow": GRASS, "Blaze": FIRE, "Torrent": WATER, "Swarm": BUG}
SKINS = {"Refrigerate": ICE, "Pixilate": FAIRY, "Aerilate": FLYING, "Galvanize": ELECTRIC, "Dragonize": DRAGON}
TYPE_BOOSTS = {"Steelworker": (STEEL, 6144), "Transistor": (ELECTRIC, 5325), "Dragon's Maw": (DRAGON, 6144),
               "Rocky Payload": (ROCK, 6144), "Water Bubble": (WATER, 8192), "Steely Spirit": (STEEL, 6144),
               "Fire Mane": (FIRE, 6144)}
# abilities that take no damage from a type
ABSORB = {"Volt Absorb": (ELECTRIC,), "Lightningrod": (ELECTRIC,), "Motor Drive": (ELECTRIC,),
          "Thunder Fist": (ELECTRIC,), "Water Absorb": (WATER,), "Storm Drain": (WATER,), "Dry Skin": (WATER,),
          "Storm Commander": (WATER,), "Flash Fire": (FIRE,), "Well-Baked Body": (FIRE,),
          "Molten Core": (FIRE, GROUND), "Sap Sipper": (GRASS,), "Earth Eater": (GROUND,), "Levitate": (GROUND,),
          "Eelevate": (GROUND,)}
GROUNDED_NOT = {"Levitate", "Eelevate"}
IGNORES_ABILITIES = {"Mold Breaker", "Turboblaze", "Teravolt"}
# the defender's abilities that those don't switch off
FIRM = {"Shadow Shield", "Prism Armor", "Tablets of Ruin", "Vessel of Ruin"}
HITS_GHOSTS = {"Scrappy", "Mind's Eye"}


# ---------------- arithmetic ----------------

def _apply(value: int, mod: int) -> int:
    """value * mod/4096, exact halves rounded down."""
    return (value * mod + 2047) >> 12


def _chain(mods) -> int:
    m = 4096
    for x in mods:
        m = (m * x + 2048) >> 12
    return m


def _staged(stat: int, stage: int) -> int:
    return stat * (2 + stage) // 2 if stage >= 0 else stat * 2 // (2 - stage)


def grounded(f: Fighter, field: Field) -> bool:
    if "Gravity" in field.rooms or f.item == "Iron Ball":
        return True
    return not (FLYING in f.types or f.ability in GROUNDED_NOT or f.item == "Air Balloon")


def speed(f: Fighter, field: Field, tailwind: bool = False) -> int:
    """How fast it is right now."""
    s = _staged(f.stats[SPE], f.stages[SPE])
    a, w = f.ability, field.weather
    if (a == "Swift Swim" and w == "rain") or (a == "Chlorophyll" and w == "sun") \
            or (a == "Sand Rush" and w == "sandstorm") or (a == "Slush Rush" and w == "hail") \
            or (a == "Rapid Flow" and w == "rain") or (a == "Surge Surfer" and field.terrain == "Electric"):
        s *= 2
    if a == "Quick Feet" and f.status:
        s = s * 3 // 2
    if a == "Slow Start":
        s //= 2
    if f.item == "Choice Scarf":
        s = s * 3 // 2
    elif f.item in ("Iron Ball", "Macho Brace") or f.item.startswith("Power ") and f.item != "Power Herb":
        s //= 2
    if tailwind:
        s *= 2
    if f.status == "paralyzed" and a != "Quick Feet":
        s = s // 2 if PARALYSIS_HALVES else s // 4
    return max(1, s)


PARALYSIS_HALVES = True
CRIT = 6144                    # 1.5x
SPREAD = 3072                  # 0.75x
TERRAIN = 5325                 # 1.3x


# ---------------- the move itself ----------------

def _power(m: MoveData, name: str, a: Fighter, d: Fighter, field: Field) -> tuple:
    """(lowest, highest) base power, for moves whose power varies."""
    e, p = m.effect, m.power
    if e == E_LOW_HP:
        x = 48 * a.hp // a.max_hp
        p = 200 if x < 2 else 150 if x < 5 else 100 if x < 10 else 80 if x < 17 else 40 if x < 33 else 20
    elif e == E_HIGH_HP:
        p = max(1, p * a.hp // a.max_hp)
    elif e in (E_FRIENDSHIP, E_FRUSTRATION):
        p = 102
    elif e == E_PRESENT:
        return 40, 120
    elif e == E_MAGNITUDE:
        return 10, 150
    elif e == E_WEIGHT:
        w = d.weight
        p = 20 if w < 100 else 40 if w < 250 else 60 if w < 500 else 80 if w < 1000 else 100 if w < 2000 else 120
    elif e == E_WEIGHT_RATIO:
        r = a.weight // max(1, d.weight)
        p = 40 if r < 2 else 60 if r < 3 else 80 if r < 4 else 100 if r < 5 else 120
    elif e == E_GYRO:
        p = min(150, 25 * speed(d, field) // speed(a, field) + 1)
    elif e == E_ELECTRO_BALL:
        r = speed(a, field) // speed(d, field)
        p = 40 if r < 1 else 60 if r < 2 else 80 if r < 3 else 120 if r < 4 else 150
    elif e == E_TARGET_HP:
        p = max(1, (100 if name == "Hard Press" else 120) * d.hp // d.max_hp)
    elif e == E_PUNISHMENT:
        p = min(200, 60 + 20 * sum(max(0, s) for s in d.stages))
    elif e == E_STORED:
        p = 20 + 20 * sum(max(0, s) for s in a.stages)
    elif e == E_WEATHER_BALL and field.weather:
        p = 100
    elif e == E_ACROBATICS and not a.item:
        p *= 2
    elif (e == E_FACADE and a.status in ("burned", "poisoned", "paralyzed") or e == E_HEX and d.status
          or e == E_VENOSHOCK and d.status == "poisoned" or e == E_BRINE and d.hp * 2 <= d.max_hp
          or e == E_SMELLING_SALT and d.status == "paralyzed" or e == E_WAKE_UP and d.status == "asleep"):
        p *= 2
    elif e == E_SOLAR and field.weather in ("rain", "sandstorm", "hail"):
        p //= 2
    return p, p


def _type(m: MoveData, name: str, a: Fighter, field: Field) -> int:
    t = m.type
    if m.effect == E_WEATHER_BALL:
        t = {"sun": FIRE, "rain": WATER, "hail": ICE, "sandstorm": ROCK}.get(field.weather, NORMAL)
    elif name == "Judgment" and a.item.endswith("Plate"):
        t = TYPE_ITEMS[a.item]
    elif name == "Techno Blast":
        t = {"Douse Drive": WATER, "Shock Drive": ELECTRIC, "Burn Drive": FIRE, "Chill Drive": ICE}.get(a.item, NORMAL)
    elif name == "RevelationDance":
        t = a.types[0]
    if a.ability == "Normalize":
        t = NORMAL
    elif a.ability == "Liquid Voice" and m.sound:
        t = WATER
    elif a.ability in SKINS and t == NORMAL and m.effect not in (E_WEATHER_BALL, E_PLATE):
        t = SKINS[a.ability]
    return t


def effectiveness(m: MoveData, name: str, t: int, a: Fighter, d: Fighter, field: Field) -> float:
    """How well a move of type `t` does against the defender, its ability and item included."""
    out = 1.0
    for x in dict.fromkeys(d.types):
        e = type_effect(t, x)
        if e == 0 and ((x == GHOST and a.ability in HITS_GHOSTS) or d.item == "Ring Target"
                       or (x == FLYING and grounded(d, field)) or (x == FAIRY and a.ability == "Nihil Core")):
            e = 1.0
        if name == "Freeze-Dry" and x == WATER:
            e = 2.0
        out *= e
    ability = "" if a.ability in IGNORES_ABILITIES and d.ability not in FIRM else d.ability
    if t == GROUND and not grounded(replace(d, ability=ability), field):
        return 0.0
    if t in ABSORB.get(ability, ()) and not (ability in GROUNDED_NOT and grounded(d, field)):
        return 0.0
    if (ability == "Soundproof" and m.sound or ability == "Bulletproof" and name in BALLS
            or ability == "Wind Rider" and name in WIND or ability == "Wonder Guard" and out <= 1
            or ability in ("Queenly Majesty", "Dazzling", "Armor Tail") and m.priority > 0):
        return 0.0
    if field.terrain == "Psychic" and m.priority > 0 and grounded(d, field):
        return 0.0
    if ability == "Tera Shell" and d.hp == d.max_hp and out >= 1:
        out = 0.5
    return out


def _power_mods(m, name, t, power, a, d, field, dab) -> list:
    out = []
    ab, it = a.ability, a.item
    if ab == "Technician" and power <= 60:
        out.append(6144)
    if ab == "Iron Fist" and m.punch:
        out.append(4915)
    if ab == "Thunder Fist" and m.punch:
        out.append(4915)
    if ab == "Reckless" and m.effect in RECOIL:
        out.append(4915)
    if ab == "Sheer Force" and m.secondary:
        out.append(5325)
    if ab == "Sand Force" and field.weather == "sandstorm" and t in (ROCK, GROUND, STEEL):
        out.append(5325)
    if ab in ("Tough Claws", "One Blow") and m.contact:
        out.append(5325)
    if ab == "Strong Jaw" and name in BITING or ab == "Mega Launcher" and name in PULSE \
            or ab == "Sharpness" and name in SLICING:
        out.append(6144)
    if ab in ("Punk Rock", "Stun Shock") and m.sound:
        out.append(5325)
    if ab in SKINS and m.type == NORMAL and t == SKINS[ab]:
        out.append(4915)
    if ab == "Toxic Boost" and a.status == "poisoned" and m.category == PHYSICAL \
            or ab == "Flare Boost" and a.status == "burned" and m.category == SPECIAL:
        out.append(6144)
    if ab == "Rivalry" and 2 not in (a.sex, d.sex):
        out.append(5120 if a.sex == d.sex else 3072)
    if "Dark Aura" in (ab, d.ability) and t == DARK or "Fairy Aura" in (ab, d.ability) and t == FAIRY:
        out.append(5448)
    if dab == "Heatproof" and t == FIRE:
        out.append(2048)
    if dab == "Dry Skin" and t == FIRE:
        out.append(5120)
    if TYPE_ITEMS.get(it) == t:
        out.append(4915)
    if it == TYPES[t] + " Gem":
        out.append(5325)
    if it == "Muscle Band" and m.category == PHYSICAL or it == "Wise Glasses" and m.category == SPECIAL:
        out.append(4505)
    if it == "Adamant Orb" and "Dialga" == a.name and t in (DRAGON, STEEL) \
            or it == "Lustrous Orb" and "Palkia" == a.name and t in (DRAGON, WATER) \
            or it == "Griseous Orb" and "Giratina" == a.name and t in (DRAGON, GHOST) \
            or it == "Soul Dew" and a.name in ("Latios", "Latias") and t in (DRAGON, PSYCHIC):
        out.append(4915)
    if grounded(a, field) and field.terrain == {ELECTRIC: "Electric", GRASS: "Grassy", PSYCHIC: "Psychic"}.get(t, "-"):
        out.append(TERRAIN)
    if grounded(d, field) and (field.terrain == "Misty" and t == DRAGON or field.terrain == "Grassy"
                               and (m.effect in (E_EARTHQUAKE, E_MAGNITUDE) or name == "Bulldoze")):
        out.append(2048)
    return out


def _attack_mods(m, t, a, d, field, dab) -> list:
    out = []
    ab, it, physical = a.ability, a.item, m.category == PHYSICAL
    if ab in ("Huge Power", "Pure Power") and physical:
        out.append(8192)
    if ab in ("Hustle", "Gorilla Tactics") and physical or ab == "Guts" and a.status and physical \
            or ab == "Solar Power" and field.weather == "sun" and not physical \
            or ab == "Flower Gift" and field.weather == "sun" and physical:
        out.append(6144)
    if PINCH.get(ab) == t and a.hp * 3 <= a.max_hp:
        out.append(6144)
    if ab in TYPE_BOOSTS and TYPE_BOOSTS[ab][0] == t:
        out.append(TYPE_BOOSTS[ab][1])
    if ab == "Defeatist" and a.hp * 2 <= a.max_hp or ab == "Slow Start" and physical:
        out.append(2048)
    if ab == "Orichalcum Pulse" and field.weather == "sun" and physical \
            or ab == "Hadron Engine" and field.terrain == "Electric" and not physical:
        out.append(5461)
    if ab == "Protosynthesis" and field.weather == "sun" or ab == "Quark Drive" and field.terrain == "Electric":
        best = max(range(5), key=lambda i: _staged(a.stats[i], a.stages[i]))
        if best == (ATK if physical else SPA):
            out.append(5325)
    if dab == "Thick Fat" and t in (FIRE, ICE) or dab == "Water Bubble" and t == FIRE \
            or dab == "Purifying Salt" and t == GHOST:
        out.append(2048)
    if d.ability == ("Tablets of Ruin" if physical else "Vessel of Ruin") != ab:
        out.append(3072)
    if it == "Choice Band" and physical or it == "Choice Specs" and not physical:
        out.append(6144)
    if it == "Light Ball" and a.name == "Pikachu" or it == "Thick Club" and a.name in ("Cubone", "Marowak") and physical \
            or it == "DeepSeaTooth" and a.name == "Clamperl" and not physical:
        out.append(8192)
    return out


def _defense_mods(physical_def, m, d, field, dab, a) -> list:
    out = []
    if physical_def:
        if dab == "Marvel Scale" and d.status or dab == "Grass Pelt" and field.terrain == "Grassy":
            out.append(6144)
        if dab == "Fur Coat":
            out.append(8192)
        if a.ability == "Sword of Ruin" != d.ability:
            out.append(3072)
        if d.item == "Metal Powder" and d.name == "Ditto":
            out.append(8192)
    else:
        if d.item == "DeepSeaScale" and d.name == "Clamperl":
            out.append(8192)
        if a.ability == "Beads of Ruin" != d.ability:
            out.append(3072)
        if dab == "Flower Gift" and field.weather == "sun":
            out.append(6144)
    if d.item == "Eviolite" and d.evolves:
        out.append(6144)
    if dab == "Protosynthesis" and field.weather == "sun" or dab == "Quark Drive" and field.terrain == "Electric":
        best = max(range(5), key=lambda i: _staged(d.stats[i], d.stages[i]))
        if best == (DEF if physical_def else SPD):
            out.append(5325)
    return out


def _final_mods(m, name, t, effect, crit, a, d, field, dab) -> list:
    out = []
    physical = m.category == PHYSICAL
    screen = "Reflect" if physical else "Light Screen"
    if (screen in field.screens or "Aurora Veil" in field.screens) and not crit and a.ability != "Infiltrator" \
            and m.effect != E_BREAK_SCREENS:
        out.append(2732 if field.doubles else 2048)
    if a.ability == "Neuroforce" and effect > 1:
        out.append(5120)
    if a.ability in ("Sniper", "Deadeye") and crit:
        out.append(6144)
    if a.ability == "Tinted Lens" and effect < 1:
        out.append(8192)
    if dab in ("Multiscale", "Shadow Shield") and d.hp == d.max_hp or dab == "Fluffy" and m.contact \
            or dab in ("Punk Rock", "Stun Shock") and m.sound or dab == "Ice Scales" and not physical \
            or dab == "Aura Guard" and m.contact:
        out.append(2048)
    if dab in ("Filter", "Solid Rock", "Prism Armor") and effect > 1:
        out.append(3072)
    if dab == "Fluffy" and t == FIRE:
        out.append(8192)
    if a.item == "Expert Belt" and effect > 1:
        out.append(4915)
    if a.item == "Life Orb":
        out.append(5324)
    return out


def uses(m: MoveData, name: str) -> tuple:
    """Which stats a move goes by: (whose attacking stat, which one, the defender's stat).
    `whose` is "attacker", or "defender" for Foul Play."""
    physical = m.category == PHYSICAL
    whose, attack = ("defender", ATK) if m.effect == E_FOUL_PLAY else \
        ("attacker", DEF if name == "Body Press" else ATK if physical else SPA)
    return whose, attack, DEF if physical or m.effect == E_HITS_DEFENSE else SPD


def _strike(power, t, m, name, a, d, field, crit, effect) -> tuple:
    """The 16 possible results of one strike."""
    dab = "" if a.ability in IGNORES_ABILITIES and d.ability not in FIRM else d.ability
    physical = m.category == PHYSICAL
    power = max(1, _apply(power, _chain(_power_mods(m, name, t, power, a, d, field, dab))))

    ignore_def = m.effect == E_IGNORES_STAGES or a.ability in ("Unaware", "Nihil Core") and (
        a.ability == "Unaware" or t == DRAGON)
    whose, i, against = uses(m, name)
    who = d if whose == "defender" else a
    stage = who.stages[i] + (1 if m.effect == E_CHARGE_SPA and not physical else 0)
    stage = 0 if dab == "Unaware" and who is a else max(0, stage) if crit else stage
    attack = _staged(who.stats[i], min(6, stage))
    if a.ability == "Hustle" and physical:          # the only one that's rounded on its own
        attack = attack * 3 // 2
    attack = max(1, _apply(attack, _chain(x for x in _attack_mods(m, t, a, d, field, dab)
                                          if not (a.ability == "Hustle" and x == 6144 and a.item != "Choice Band"))))

    hits_def = against == DEF
    j = DEF if hits_def != ("Wonder Room" in field.rooms) else SPD
    stage = 0 if ignore_def else min(0, d.stages[DEF if hits_def else SPD]) if crit else d.stages[DEF if hits_def else SPD]
    defense = _staged(d.stats[j], stage)
    if field.weather == "sandstorm" and ROCK in d.types and not hits_def \
            or field.weather == "hail" and ICE in d.types and hits_def and SNOW:
        defense = defense * 3 // 2
    defense = max(1, _apply(defense, _chain(_defense_mods(hits_def, m, d, field, dab, a))))

    base = (2 * a.level // 5 + 2) * power * attack // defense // 50 + 2
    if field.doubles and m.spread:
        base = _apply(base, SPREAD)
    if t in (FIRE, WATER) and field.weather in ("sun", "rain"):
        base = _apply(base, 6144 if (t == FIRE) == (field.weather == "sun") else 2048)
    if crit:
        base = base * CRIT >> 12
    stab = 4096
    if t in a.types:
        stab = 8192 if a.ability == "Adaptability" else 6144
    burned = a.status == "burned" and physical and a.ability != "Guts"
    final = _chain(_final_mods(m, name, t, effect, crit, a, d, field, dab))
    out = []
    for r in range(85, 101):
        x = _apply(base * r // 100, stab)
        x = int(x * effect)
        if burned:
            x //= 2
        out.append(max(1, _apply(x, final)))
    return tuple(out)


SNOW = False                   # does "hail" raise Ice types' Defense, as snow does in newer games?


def damage(a: Fighter, d: Fighter, m: MoveData, name: str, field: Field = Field(), crit: bool = False) -> Hit | None:
    if m.category == STATUS:
        return None
    if "Cloud Nine" in (a.ability, d.ability) or "Air Lock" in (a.ability, d.ability):
        field = replace(field, weather=None)
    if "Magic Room" in field.rooms:
        a, d = replace(a, item=""), replace(d, item="")
    if a.ability == "Klutz":
        a = replace(a, item="")
    if d.ability == "Klutz":
        d = replace(d, item="")
    if a.ability == "Mega Sol":
        field = replace(field, weather="sun")
    t = _type(m, name, a, field)
    effect = effectiveness(m, name, t, a, d, field)
    if m.effect in CANT_TELL:
        return Hit(0, 0, effect=1.0, note="unknown", type=t)
    if effect == 0:
        return Hit(0, 0, effect=0.0, type=t)

    fixed = None
    if m.effect == E_LEVEL:
        fixed = (a.level, a.level)
    elif m.effect == E_20:
        fixed = (20, 20)
    elif m.effect == E_40:
        fixed = (40, 40)
    elif m.effect == E_HALF:
        fixed = (max(1, d.hp // 2),) * 2
    elif m.effect == E_PSYWAVE:
        fixed = (max(1, a.level // 2), a.level * 3 // 2)
    elif m.effect == E_FINAL_GAMBIT:
        fixed = (a.hp, a.hp)
    elif m.effect == E_ENDEAVOR:
        fixed = (max(0, d.hp - a.hp),) * 2
    elif m.effect == E_OHKO:
        if d.level > a.level or d.ability == "Sturdy" and a.ability not in IGNORES_ABILITIES:
            return Hit(0, 0, effect=0.0, type=t)
        fixed = (d.hp, d.hp)
    if fixed:
        return Hit(*fixed, rolls=fixed, effect=1.0, type=t, note="fixed")

    crit = (crit or m.effect == E_ALWAYS_CRITS) and d.ability not in ("Battle Armor", "Shell Armor")
    lo_p, hi_p = _power(m, name, a, d, field)
    lo = _strike(lo_p, t, m, name, a, d, field, crit, effect)
    hi = lo if hi_p == lo_p else _strike(hi_p, t, m, name, a, d, field, crit, effect)
    hits = m.hits
    if hits[0] != hits[1]:
        hits = (hits[1],) * 2 if a.ability == "Skill Link" else hits
    if m.effect == E_RISING:                        # each strike is stronger than the last
        steps = [_strike(m.power * k, t, m, name, a, d, field, crit, effect) for k in (1, 2, 3)]
        return Hit(sum(s[0] for s in steps), sum(s[-1] for s in steps), steps[0], hits, effect, type=t)
    low, high = lo[0] * hits[0], hi[-1] * hits[1]
    if a.ability == "Parental Bond" and hits == (1, 1) and not m.spread:
        low, high = low + max(1, lo[0] // 4), high + max(1, hi[-1] // 4)
    return Hit(low, high, tuple(sorted({*lo, *hi})) if hi is not lo else lo, hits, effect, type=t)
