"""Walks up and down in melonDS while it's in the background (friendship farming),
holding Space (melonDS's fast-forward key) the whole time.

Posts the keys straight to melonDS's window, so it needs no focus and your
other windows never see the keys. Ctrl+C (or closing the console) stops it.

usage: python tools/friendship.py [seconds to hold each direction, default 0.6]
"""
import ctypes
import sys
import time
from ctypes import wintypes
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bb2soullink import config, melon  # noqa: E402

WM_KEYDOWN, WM_KEYUP = 0x0100, 0x0101
# (virtual key, scan code, extended flag: the real arrows, not the numpad ones)
UP, DOWN, SPACE = (0x26, 0x48, 1), (0x28, 0x50, 1), (0x20, 0x39, 0)

user32 = ctypes.windll.user32
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]


def send(hwnd, key, down: bool) -> bool:
    vk, scan, extended = key
    lparam = 1 | (scan << 16) | (extended << 24) | (0 if down else 0b11 << 30)
    if lparam >= 1 << 31:
        lparam -= 1 << 32
    return bool(user32.PostMessageW(hwnd, WM_KEYDOWN if down else WM_KEYUP, vk, lparam))


def find_window():
    for p in melon.running(config.Store().path("melonds_exe")):
        wins = [h for h in melon._windows(p.pid, titled=True)]
        if wins:
            return wins[0]
    return None


def main():
    hold = float(sys.argv[1]) if len(sys.argv) > 1 else 0.6
    hwnd = find_window()
    if not hwnd:
        sys.exit("melonDS isn't running. Start it, load your game, then run this again.")

    def release(*_):
        for key in (UP, DOWN, SPACE):
            send(hwnd, key, False)
        return False
    # also let go of the keys if the console window is simply closed
    handler = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.DWORD)(release)
    ctypes.windll.kernel32.SetConsoleCtrlHandler(handler, True)

    print(f"Walking up/down in melonDS with Space held, {hold:g}s each way. Press Ctrl+C here to stop.")
    start, laps = time.time(), 0
    try:
        while True:
            for key in (UP, DOWN):
                send(hwnd, SPACE, True)   # every step, in case melonDS let go of it
                if not send(hwnd, key, True):
                    sys.exit("\nmelonDS was closed, stopping.")
                time.sleep(hold)
                send(hwnd, key, False)
                time.sleep(0.03)
            laps += 1
            print(f"\r{laps} laps, {int(time.time() - start) // 60} min ", end="", flush=True)
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        release()


if __name__ == "__main__":
    try:
        main()
    except (SystemExit, config.ConfigError) as e:
        if not getattr(sys, "frozen", False):
            raise
        input(f"{e}\nPress Enter to close.")      # packaged: its own window would vanish with the message
