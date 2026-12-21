# Double-click to open the BB2 Soul Link launcher (runs with this folder's .venv; see the shortcut).
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from bb2soullink.app import main

main()
