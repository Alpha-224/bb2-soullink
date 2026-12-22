"""Starting a run: the Reset Run / Restore pipeline, plus save summaries.

Order matters. The new ROM is built first into a temporary file, while nothing
else has been touched, so a randomizer failure leaves the current run exactly
as it was. Only then is melonDS closed and the old save moved to Past runs.
The old save is always moved, never deleted, so any run can be brought back.
"""
from __future__ import annotations

import json
import os
import shutil
from datetime import datetime
from functools import cache
from pathlib import Path

from . import config, melon, rando, savefile

STEPS = [
    ("randomize", "Build the new randomized ROM"),
    ("close", "Close melonDS"),
    ("archive", "Move the old save to Past runs"),
    ("save", "Put the starting save in place"),
    ("install", "Swap in the new ROM"),
    ("launch", "Start melonDS"),
]


@cache
def _table(name: str) -> dict:
    with open(Path(__file__).with_name(name), encoding="utf-8") as f:
        return json.load(f)


def national_dex(species: int) -> int | None:
    """National Dex number of a species number from a Boundless Black 2 save.

    They only agree up to Gen 5. The hack stores Gen 6-9 from 710 up in its own
    order (1025 is Dracozolt, not Pecharunt); species.json has the real order,
    read from the ROM by tools/build_species.py. None for 650-709, which are
    studio props and eggs."""
    if 1 <= species <= 649:
        return species
    return _table("species.json").get(str(species))


def species_name(dex: int | None) -> str:
    raw = _table("natdex.json").get(str(dex))
    if not raw:
        return "Unknown"
    special = {"nidoran-f": "Nidoran♀", "nidoran-m": "Nidoran♂", "mr-mime": "Mr. Mime",
               "mime-jr": "Mime Jr.", "mr-rime": "Mr. Rime", "type-null": "Type: Null",
               "farfetchd": "Farfetch'd", "sirfetchd": "Sirfetch'd", "flabebe": "Flabébé"}
    if raw in special:
        return special[raw]
    keep_hyphen = {"ho-oh", "porygon-z", "jangmo-o", "hakamo-o", "kommo-o", "wo-chien",
                   "chien-pao", "ting-lu", "chi-yu"}
    sep = "-" if raw in keep_hyphen else " "
    return sep.join(w.capitalize() for w in raw.split("-"))


def _mon_summary(m: dict) -> dict:
    dex = national_dex(m["species"])
    return {"species": m["species"], "dex": dex, "name": m["nickname"] or species_name(dex),
            "species_name": species_name(dex), "level": m.get("level"),
            "hp": m.get("hp"), "hp_max": m.get("hp_max"), "gender": m.get("gender")}


def save_summary(path) -> dict | None:
    """Trainer, playtime, badges and party of a .sav, or None if unreadable."""
    try:
        data = Path(path).read_bytes()
        s = savefile.parse_save(data)
    except Exception:   # unreadable, half-written or not a Black 2 save
        return None
    boxed = sum(len(b["mons"]) for b in s["boxes"])
    return {
        "trainer": s["trainer"], "playtime": s["playtime"], "badges": s["badges"],
        "party": [_mon_summary(m) for m in s["party"]],
        "boxed": boxed,
    }


def template_problem(path) -> str | None:
    """Why a file can't be the start-of-run save, or None if it's fine."""
    p = Path(path)
    if not p.exists():
        return "file not found"
    s = save_summary(p)
    if s is None:
        return "not a readable Black 2 save"
    if s["party"] or s["boxed"]:
        return f"it already has Pokémon ({len(s['party'])} in party), pick a save from before the starter"
    return None


class RunError(Exception):
    pass


def is_first(store) -> bool:
    """Nothing has been played with this launcher yet: no ROM, no save, no history."""
    st, rom = store.state, store.path("play_rom")
    return not (st["history"] or st.get("started") or st.get("code") or rom.exists()
                or melon.save_path(store.path("melonds_exe"), rom).exists())


def next_run(store) -> int:
    st = store.state
    if is_first(store):
        return st["run"]
    return max([h["run"] for h in st["history"]] + [st["run"]]) + 1


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _safe(fn):
    """Progress callbacks are UI niceties: an error in one must never stop a reset halfway."""
    def call(*a):
        try:
            fn(*a)
        except Exception:
            pass
    return call


def _discard_restored(folder: Path, runs_dir: Path, rom: Path, sav: Path) -> None:
    """A restored run's archive folder now only holds copies of what is live again.
    Remove it, but only if it really is one of our run folders and each archived
    file has a same-sized live copy."""
    try:
        if folder.parent.resolve() != runs_dir.resolve():
            return
        for f in folder.iterdir():
            live = {rom.name: rom, sav.name: sav}.get(f.name)
            if f.name != "run.json" and not (live and live.exists() and live.stat().st_size == f.stat().st_size):
                return
        shutil.rmtree(folder)
    except OSError:
        pass


def start_run(store, *, code: str, save_from, restoring: dict | None = None,
              step=lambda sid, status, detail="": None, log=lambda line: None) -> dict:
    """Make `code`'s game the current run, starting from the save `save_from`.

    restoring: a history entry being brought back (keeps its run number; if it
    archived its own ROM, that ROM is used instead of re-randomizing).
    Returns the new state's current-run fields.
    """
    cfg, st = store.config, store.state
    config.check_sandbox(cfg)
    step, log = _safe(step), _safe(log)
    base, rom = store.path("base_rom"), store.path("play_rom")
    rando_exe, melon_exe, runs_dir = store.path("randomizer_exe"), store.path("melonds_exe"), store.path("runs_dir")
    number = next_run(store)        # decided now: archiving the old run changes the answer
    save_from = Path(save_from)
    archived_rom = Path(restoring["folder"]) / rom.name if restoring and restoring.get("has_rom") else None

    for label, p in [("Randomizer", rando_exe), ("Base ROM", base), ("melonDS", melon_exe),
                     ("Starting save", save_from)]:
        if archived_rom and label in ("Randomizer", "Base ROM"):
            continue
        if not p.exists():
            raise RunError(f"{label} not found:\n{p}\nFix it in OPTIONS.")

    # 1. new ROM into a temp file next to the real one (same drive => instant swap)
    rom.parent.mkdir(parents=True, exist_ok=True)
    tmp = rom.with_name(rom.stem + ".new" + rom.suffix)
    step("randomize", "active")
    if archived_rom:
        if not archived_rom.exists():
            raise RunError(f"The archived ROM for this run is missing:\n{archived_rom}")
        shutil.copyfile(archived_rom, tmp)
        result = {"code": restoring.get("code"), "fingerprint": restoring.get("fingerprint")}
        step("randomize", "done", "using this run's archived ROM")
    else:
        try:
            result = rando.run(rando_exe, base, tmp, code, on_line=log)
        except rando.RandomizerError as e:
            tmp.unlink(missing_ok=True)
            step("randomize", "failed", str(e).splitlines()[-1])
            raise RunError(str(e)) from e
        step("randomize", "done", f"fingerprint {result['fingerprint']}")

    sav = melon.save_path(melon_exe, rom)
    try:
        # 2. close melonDS (it saves its settings and the game's save on the way out)
        step("close", "active")
        procs = melon.running(melon_exe)
        if procs:
            how = melon.close(procs)
            step("close", "done", "closed" if how == "closed" else "it didn't respond, so it was force-closed")
        else:
            step("close", "done", "wasn't running")

        # 3. archive the current run (save + savestates; the ROM too if it can't be rebuilt)
        step("archive", "active")
        states = melon.savestate_paths(melon_exe, rom)
        had_save = sav.exists()
        summary = save_summary(sav) if had_save else None
        template = store.path("template_save")
        untouched = (had_save and not states and template.exists()
                     and sav.read_bytes() == template.read_bytes())
        keep_rom = not st.get("code") and rom.exists()   # can't be rebuilt, so never overwrite it
        if untouched and not keep_rom:
            step("archive", "done", "the save is still the untouched starting save, nothing to keep")
        elif had_save or states or keep_rom:
            stamp = datetime.now().strftime("%Y-%m-%d %H%M")
            folder = runs_dir / f"Run {st['run']:02d} - {stamp}"
            n = 2
            while folder.exists():
                folder = runs_dir / f"Run {st['run']:02d} - {stamp} ({n})"
                n += 1
            folder.mkdir(parents=True)
            for f in ([sav] if had_save else []) + states:
                shutil.move(str(f), folder / f.name)
            if keep_rom:   # no share code => this ROM can't be rebuilt, so keep it
                shutil.move(str(rom), folder / rom.name)
            entry = {"run": st["run"], "code": st.get("code"), "fingerprint": st.get("fingerprint"),
                     "started": st.get("started"), "ended": _now(), "folder": str(folder),
                     "save": sav.name if had_save else None,
                     "has_rom": keep_rom, "summary": summary}
            (folder / "run.json").write_text(json.dumps(entry, indent=2), encoding="utf-8")
            st["history"].insert(0, entry)
            store.save()   # recorded the moment the files have moved
            what = summary and f"{summary['playtime']} played, {len(summary['party'])} in party"
            step("archive", "done", f"Run {st['run']} → {folder.name}" + (f" ({what})" if what else ""))
        else:
            step("archive", "done", "no save to keep")

        # 4. starting save
        step("save", "active")
        sav.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(save_from, sav)
        step("save", "done", "Bianca save" if not restoring else f"Run {restoring['run']}'s save")

        # 5. new ROM
        step("install", "active")
        os.replace(tmp, rom)
        step("install", "done", rom.name)
    finally:
        if tmp.exists():
            if rom.exists():
                tmp.unlink()
            else:   # failed after the old ROM was archived: never leave you without a game
                os.replace(tmp, rom)
        if rom.exists() and not sav.exists():   # ...or without a save to start from
            shutil.copyfile(save_from, sav)

    # new current run
    if restoring:
        st["history"] = [h for h in st["history"] if h.get("folder") != restoring.get("folder")]
        _discard_restored(Path(restoring["folder"]), runs_dir, rom, sav)
        st["run"], st["started"] = restoring["run"], restoring.get("started") or _now()
    else:
        st["run"] = number
        st["started"] = _now()
    st["code"], st["fingerprint"] = result.get("code"), result.get("fingerprint")
    stat = rom.stat()
    st["fingerprint_key"] = [stat.st_size, stat.st_mtime_ns] if st["fingerprint"] else None
    store.save()

    # 6. melonDS settings + launch
    changes = melon.apply_profile(melon_exe, cfg)
    if changes:
        log(f"melonDS settings updated: {len(changes)} value(s)")
    if cfg.get("launch_after_reset", True):
        step("launch", "active")
        pid = melon.launch(melon_exe, rom)
        ok = melon.wait_for_window(pid)
        step("launch", "done" if ok else "failed", "" if ok else "melonDS didn't open a window")
    else:
        step("launch", "skipped", "off in this reset")
    return {"run": st["run"], "code": st["code"], "fingerprint": st["fingerprint"]}
