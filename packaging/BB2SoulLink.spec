# PyInstaller recipe (run by packaging/build.py): the launcher and the friendship walker
# as two programs sharing one folder of libraries.
import re
from pathlib import Path

ROOT = Path(SPECPATH).parent
PKG = ROOT / "bb2soullink"
VERSION = re.search(r'__version__ = "(.+?)"', (PKG / "__init__.py").read_text(encoding="utf-8")).group(1)

datas = [(str(PKG / n), "bb2soullink") for n in ("app.ico", "icon.png", "natdex.json", "species.json", "names.json")]
datas += [(str(f), "bb2soullink/fonts") for f in (PKG / "fonts").iterdir()]
datas += [(str(ROOT / "LICENSE"), ".")]
# Qt pieces this app never uses: the software OpenGL fallback, translations, other image formats
DROP = re.compile(r"opengl32sw\.dll|[\\/]translations[\\/]|imageformats[\\/](?!qico)|Qt6(Pdf|Svg|Qml|Quick|VirtualKeyboard)"
                  r"|platforminputcontexts", re.I)


def version_info(name, about):
    from PyInstaller.utils.win32.versioninfo import (FixedFileInfo, StringFileInfo, StringStruct, StringTable,
                                                     VarFileInfo, VarStruct, VSVersionInfo)
    nums = tuple(int(n) for n in VERSION.split("-")[0].split(".")) + (0,)
    return VSVersionInfo(ffi=FixedFileInfo(filevers=nums, prodvers=nums), kids=[
        StringFileInfo([StringTable("040904B0", [
            StringStruct("FileDescription", about), StringStruct("FileVersion", VERSION),
            StringStruct("ProductName", "BB2 Soul Link"), StringStruct("ProductVersion", VERSION),
            StringStruct("OriginalFilename", name + ".exe"),
            StringStruct("LegalCopyright", "GPL-3.0, github.com/Alpha-224/bb2-soullink")])]),
        VarFileInfo([VarStruct("Translation", [1033, 1200])])])


def program(script, name, about, console, datas=()):
    a = Analysis([str(script)], pathex=[str(ROOT)], datas=list(datas),
                 excludes=["tkinter", "unittest", "pydoc", "PIL", "numpy"])
    a.binaries = [b for b in a.binaries if not DROP.search(b[0])]
    a.datas = [d for d in a.datas if not DROP.search(d[0])]
    exe = EXE(PYZ(a.pure), a.scripts, exclude_binaries=True, name=name, console=console, upx=False,
              icon=str(PKG / "app.ico"), version=version_info(name, about))
    return exe, a.binaries, a.datas


main = program(ROOT / "BB2 Soul Link.pyw", "BB2 Soul Link", "BB2 Soul Link", False, datas)
walker = program(ROOT / "tools" / "friendship.py", "Friendship Walker", "BB2 Soul Link friendship walker", True)
COLLECT(*main, *walker, name="BB2 Soul Link", upx=False)
