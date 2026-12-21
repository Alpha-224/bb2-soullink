# BB2 Soul Link

A Windows launcher for **Pokémon Boundless Black 2** randomizer Soul Link runs, played in [melonDS](https://melonds.kuribo64.net/).

Resetting a Soul Link run normally means deleting your save, copying in a fresh one, re-randomizing the ROM with your partner's seed and starting the emulator again. This does all of that with one button, and keeps every old run so you can go back to it.

## Features

- **Reset run.** Builds a freshly randomized ROM with the [BB2 Randomizer](https://github.com/sidtharthj/boundless-black-randomiser), using a new seed or your partner's share code. It then moves your current save to Past runs, puts your start-of-run save in place and starts melonDS.
- **Past runs.** Nothing is ever deleted. Each reset archives the old save, plus the ROM if its share code isn't known, so any run can be restored.
- **Share codes.** Copy yours for your partner. A partner's code is checked against your base ROM before anything is built.
- **Current run at a glance:** your party with sprites, play time and badges.
- **Speed and HD graphics profiles** with a turbo limit of 4×, 6×, 8×, 10× or Max. These are written to melonDS's settings while it's closed. Speed mode uses the software renderer and JIT, which measured about 1.5× faster than OpenGL in fast-forward.
- **Friendship walker** (`Friendship Walker.cmd`). Walks your character up and down in melonDS while it's in the background, holding fast-forward. Your other windows never receive the keys.

## Status

An installer with automatic updates is on the way. Until then, run it from source as shown below.

## What you need

- Windows 10 or 11
- Your own **Boundless Black 2 v1.0.8** ROM (CRC32 `52C01A46`). No ROMs are included in this project or ever uploaded.
- [BB2 Randomizer](https://github.com/sidtharthj/boundless-black-randomiser/releases) v1.7.0
- [melonDS](https://melonds.kuribo64.net/) 1.1
- A save made before you choose your starter. Every run starts from it.

## Running from source

Tested with Python 3.13.

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\pythonw "BB2 Soul Link.pyw"
```

Then open **OPTIONS** and point the launcher at your ROM, start save, randomizer and melonDS. To make a shortcut with the app's icon, run `.venv\Scripts\python tools\install_shortcut.py`.

## Credits

- [Boundless Black 2](https://magickappy.github.io/boundless-black-2/) by magickappy
- [BB2 Randomizer](https://github.com/sidtharthj/boundless-black-randomiser) by sidtharthj (GPL-3.0). `bb2soullink/savefile.py` comes from its tracker.
- [melonDS](https://melonds.kuribo64.net/) (GPL-3.0)
- Pokémon sprites are downloaded when needed from [PokeAPI/sprites](https://github.com/PokeAPI/sprites). Species names come from [PokeAPI](https://pokeapi.co/).
- The pixel font is [Pixelify Sans](https://github.com/eifetx/Pixelify-Sans) by The Pixelify Sans Project Authors, under the SIL Open Font License (see `bb2soullink/fonts/OFL.txt`).

## Licence

GPL-3.0. See [LICENSE](LICENSE).

This is a fan project. It is not affiliated with or endorsed by Nintendo, Game Freak, Creatures or The Pokémon Company. Pokémon is a trademark of Nintendo.
