# BB2 Soul Link

A Windows launcher for **Pokémon Boundless Black 2** randomizer Soul Link runs, played in [melonDS](https://melonds.kuribo64.net/).

Resetting a Soul Link run normally means deleting your save, copying in a fresh one, re-randomizing the ROM with your partner's seed and starting the emulator again. This does all of that with one button, and keeps every old run so you can go back to it.

## Features

- **Reset run.** Builds a freshly randomized ROM with the [BB2 Randomizer](https://github.com/sidtharthj/boundless-black-randomiser), using a new seed or your partner's share code. It then moves your current save to Past runs, puts your start-of-run save in place and starts melonDS.
- **Past runs.** Nothing is ever deleted. Each reset archives the old save, plus the ROM if its share code isn't known, so any run can be restored.
- **Share codes.** Copy yours for your partner. A partner's code is checked against your base ROM before anything is built.
- **Current run at a glance:** your party with sprites, play time and badges.
- **Battle panel.** During a battle, melonDS's black areas show what the opponent's moves could do to you, what yours would do to it, and both sides' stat boosts. See [below](#the-battle-panel).
- **Speed and HD graphics profiles** with a turbo limit of 4×, 6×, 8×, 10× or Max. These are written to melonDS's settings while it's closed. Speed mode uses the software renderer and JIT, which measured about 1.5× faster than OpenGL in fast-forward.
- **Friendship walker** (under OPTIONS). Walks your character up and down in melonDS while it's in the background, holding fast-forward. Your other windows never receive the keys.

## The battle panel

It appears when a battle starts and goes away afterwards, in the black areas around the DS screens. It fits itself to melonDS's screen layout and follows along when you change it, such as with the key that swaps the big screen. In Hybrid it covers the small copy of the screen that's already shown big. If there isn't enough black space, it goes beside the window instead.

Keep the launcher open while you play. You can turn the panel off with BATTLE PANEL in the launcher.

**It only knows what you've seen.** The opponent's moves are listed once used, and its ability and item once the game shows them. Unused moves, hidden items, exact stats and the rest of its team never reach the panel.

- **Its moves:** the ones it has used are filled in with their type's color. Below them are the level-up moves it could know at its level, read from your own randomized ROM. A star marks the four newest, which are the ones trainers' Pokémon nearly always have.
- **Damage:** the lowest and highest percentage of full HP, and how many hits a KO takes. Your side uses your real stats. The opponent is assumed to have perfect IVs, no EVs and a neutral nature.
- **Stat boosts:** both sides' stages. A small arrow beside one of the opponent's means that stat is above or below the assumption. The panel works that out from the damage you see and from who moves first, and uses it from then on. Point at it for the details. A weaker hit than expected can also mean more HP, which looks the same on an HP bar, so its Defense ranges allow for that.
- **Choosing Pokémon:** in a double battle, click a name to switch to it. Clicking your own lit name goes to the next Pokémon in your party.

The damage formula was checked against hits measured in Boundless Black 2 v1.0.8 itself (see `tests/measured.json`). It doesn't know about things that depend on the past, such as Supreme Overlord or Stakeout, and it was made for single and double battles.

## Download

From the [latest release](https://github.com/Alpha-224/bb2-soullink/releases/latest), take one of these:

- **`BB2SoulLink-win-Setup.exe`** installs it, with a Start menu and desktop shortcut. It doesn't need administrator rights.
- **`BB2SoulLink-win-Portable.zip`** runs from any folder. Unzip it and open `BB2 Soul Link.exe`.

Windows may say "Windows protected your PC", because the app isn't signed with a paid certificate. Choose **More info**, then **Run anyway**.

The first time it opens, a setup screen downloads melonDS and the randomizer for you and asks for your ROM and start save. If you're already in a run, pick the melonDS and the ROM you're playing there, and the launcher carries on from your save.

**Updates** download by themselves and are put in place the next time you open the launcher, or when you press UPDATE. It never updates while melonDS is open.

**Your runs and settings** are kept apart from the program: in `%LOCALAPPDATA%\BB2 Soul Link Data` if you installed it, or in the `data` folder beside the portable version. Updating or uninstalling doesn't touch them.

## What you need

- Windows 10 or 11
- Your own **Boundless Black 2 v1.0.8** ROM (CRC32 `52C01A46`). No ROMs are included in this project or ever uploaded.
- A save made before you choose your starter. Every run starts from it.
- [melonDS](https://melonds.kuribo64.net/) 1.1 and [BB2 Randomizer](https://github.com/sidtharthj/boundless-black-randomiser/releases) v1.7.0. The setup screen can download both.

## Running from source

Tested with Python 3.13.

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\pythonw "BB2 Soul Link.pyw"
```

The tests run with `.venv\Scripts\python -m unittest discover -s tests -t .`

To make a shortcut with the app's icon, run `.venv\Scripts\python tools\install_shortcut.py`.

## Making a release

1. Raise `__version__` in `bb2soullink/__init__.py` and describe the changes in `packaging/notes/<version>.md`.
2. Commit, then push a tag with the same number, such as `v1.2.0`.
3. GitHub builds it, tries the installer and the portable zip on a clean Windows machine, and makes a draft release. Publishing the draft is what sends the update to everyone.

To build it on your own PC, see `packaging/build.py`.

## Credits

- [Boundless Black 2](https://magickappy.github.io/boundless-black-2/) by magickappy
- [BB2 Randomizer](https://github.com/sidtharthj/boundless-black-randomiser) by sidtharthj (GPL-3.0). `bb2soullink/savefile.py` comes from its tracker.
- [melonDS](https://melonds.kuribo64.net/) (GPL-3.0)
- Pokémon sprites are downloaded when needed from [PokeAPI/sprites](https://github.com/PokeAPI/sprites). Species names come from [PokeAPI](https://pokeapi.co/).
- The pixel font is [Pixelify Sans](https://github.com/eifetx/Pixelify-Sans) by The Pixelify Sans Project Authors, under the SIL Open Font License (see `bb2soullink/fonts/OFL.txt`).

## Licence

GPL-3.0. See [LICENSE](LICENSE).

This is a fan project. It is not affiliated with or endorsed by Nintendo, Game Freak, Creatures or The Pokémon Company. Pokémon is a trademark of Nintendo.
