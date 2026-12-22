"""Builds the installer, the portable zip and the update package.

usage: python packaging/build.py [--out FOLDER] [--version X.Y.Z] [--previous]

Needs `pip install -r requirements.txt -r packaging/requirements.txt` and Velopack's vpk
tool, the same version as the velopack package:
    dotnet tool install -g vpk --version 1.2.161
Set VPK to another way of running it (e.g. "dotnet C:/tools/vpk.dll") if it isn't on PATH.

--version   builds under another version number (for testing updates)
--previous  fetches the last GitHub release first, so updating from it is a small download
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPO = "https://github.com/Alpha-224/bb2-soullink"
INIT = ROOT / "bb2soullink" / "__init__.py"


def run(*args, **kw):
    print(">", *args, flush=True)
    subprocess.run([str(a) for a in args], check=True, **kw)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=ROOT / "Releases")
    ap.add_argument("--version")
    ap.add_argument("--previous", action="store_true")
    a = ap.parse_args()
    out = a.out.resolve()
    work = out.with_name(out.name + "-work")
    shutil.rmtree(work, ignore_errors=True)

    source = INIT.read_bytes()
    version = a.version or re.search(rb'__version__ = "(.+?)"', source).group(1).decode()
    vpk = os.environ.get("VPK", "vpk").split()
    try:
        if a.version:       # only while building
            INIT.write_bytes(re.sub(rb'__version__ = ".+?"', f'__version__ = "{version}"'.encode(), source))
        run(sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--log-level", "WARN",
            "--workpath", work / "build", "--distpath", work / "dist", ROOT / "packaging" / "BB2SoulLink.spec")
    finally:
        INIT.write_bytes(source)

    out.mkdir(parents=True, exist_ok=True)
    if a.previous:
        subprocess.run([*vpk, "download", "github", "--repoUrl", REPO, "-o", str(out)])    # none yet is fine
    notes = ROOT / "packaging" / "notes" / f"{version}.md"
    run(*vpk, "pack", "--packId", "BB2SoulLink", "--packVersion", version, "--packDir", work / "dist" / "BB2 Soul Link",
        "--mainExe", "BB2 Soul Link.exe", "--runtime", "win-x64", "--packTitle", "BB2 Soul Link", "--packAuthors", "Alpha-224",
        "--aumid", "BB2SoulLink.Launcher", "--icon", ROOT / "bb2soullink" / "app.ico", "--outputDir", out,
        *(["--releaseNotes", notes] if notes.exists() else []))
    print("\nBuilt", version)
    for f in sorted(out.iterdir()):
        print(f"  {f.stat().st_size / 1e6:7.1f} MB  {f.name}")


if __name__ == "__main__":
    main()
