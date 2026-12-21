"""(Re)creates "BB2 Soul Link.lnk" in the project folder: windowless Python, the app
icon, and the launcher's App User Model ID, so a pinned copy and the running window
share one taskbar button. usage: .venv\\Scripts\\python.exe tools\\install_shortcut.py"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from bb2soullink import winshell  # noqa: E402

lnk = ROOT / "BB2 Soul Link.lnk"
ps = f"""
$s = (New-Object -ComObject WScript.Shell).CreateShortcut('{lnk}')
$s.TargetPath = '{ROOT / ".venv" / "Scripts" / "pythonw.exe"}'
$s.Arguments = '"{ROOT / "BB2 Soul Link.pyw"}"'
$s.WorkingDirectory = '{ROOT}'
$s.IconLocation = '{ROOT / "bb2soullink" / "app.ico"},0'
$s.Description = 'Boundless Black 2 Soul Link launcher'
$s.Save()
"""
subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True)
winshell.set_shortcut_app_id(str(lnk))
print("shortcut:", lnk)
print("app id  :", winshell.shortcut_app_id(str(lnk)))
