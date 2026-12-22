# Double-click to open the BB2 Soul Link launcher (runs with this folder's .venv; see the shortcut).
# Also the starting point of the packaged .exe (packaging/BB2SoulLink.spec).
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from bb2soullink import updates

updates.startup()       # answers the installer and updater, before anything else loads

from bb2soullink.app import main  # noqa: E402

main()
