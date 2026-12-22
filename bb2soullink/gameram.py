"""Reading the DS's memory out of a running melonDS.

Read-only: melonDS is opened with query and read rights, so nothing here can change the
game or its save. The DS has 4 MB of main memory at 0x02000000, and melonDS keeps it in
one block. The game leaves a copy of the cartridge header near the end of it, which is
what we look for.
"""
from __future__ import annotations

import ctypes
import struct
from ctypes import wintypes

DS_BASE, DS_SIZE = 0x02000000, 0x400000
HEADER = b"POKEMON B2\x00\x00IMWE"      # title and game code
HEADER_AT = 0x3FFE00
CHUNK = 1 << 24

_QUERY, _READ = 0x0400, 0x0010
_COMMIT, _WRITABLE, _GUARD = 0x1000, 0x66, 0x100


class _Region(ctypes.Structure):
    _fields_ = [("base", ctypes.c_ulonglong), ("alloc_base", ctypes.c_ulonglong), ("alloc_protect", wintypes.DWORD),
                ("_a", wintypes.DWORD), ("size", ctypes.c_ulonglong), ("state", wintypes.DWORD),
                ("protect", wintypes.DWORD), ("type", wintypes.DWORD), ("_b", wintypes.DWORD)]


_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
_k32.OpenProcess.restype = wintypes.HANDLE
_k32.CloseHandle.argtypes = [wintypes.HANDLE]
_k32.VirtualQueryEx.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.POINTER(_Region), ctypes.c_size_t]
_k32.VirtualQueryEx.restype = ctypes.c_size_t
_k32.ReadProcessMemory.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t,
                                   ctypes.POINTER(ctypes.c_size_t)]


class RamError(Exception):
    """melonDS closed, or the game isn't loaded in it."""


class GameRam:
    """The DS memory inside one melonDS process. Takes about a second to find."""

    def __init__(self, pid: int):
        self.pid = pid
        self._handle = _k32.OpenProcess(_QUERY | _READ, False, pid)
        if not self._handle:
            raise RamError(f"Windows wouldn't open melonDS (error {ctypes.get_last_error()}).")
        try:
            self._base = self._find()
        except BaseException:
            self.close()
            raise

    def close(self) -> None:
        if self._handle:
            _k32.CloseHandle(self._handle)
            self._handle = None

    def _raw(self, addr: int, n: int) -> bytes:
        buf, got = ctypes.create_string_buffer(n), ctypes.c_size_t()
        if not self._handle or not _k32.ReadProcessMemory(self._handle, addr, buf, n, ctypes.byref(got)):
            return b""
        return buf.raw[:got.value]

    def _find(self) -> int:
        addr, region = 0, _Region()
        while _k32.VirtualQueryEx(self._handle, addr, ctypes.byref(region), ctypes.sizeof(region)):
            if (region.state == _COMMIT and region.protect & _WRITABLE and not region.protect & _GUARD
                    and region.size >= DS_SIZE):
                for off in range(0, region.size, CHUNK):
                    # overlap the chunks so a header across the edge isn't missed
                    data = self._raw(region.base + off, min(CHUNK + len(HEADER), region.size - off))
                    hit = data.find(HEADER)
                    while hit >= 0:
                        base = region.base + off + hit - HEADER_AT
                        # the loaded ROM file has a header too: only the DS's memory has this byte
                        if base >= region.alloc_base and self._raw(base + 0x27, 1) == b"\x02":
                            return base
                        hit = data.find(HEADER, hit + 1)
            addr = region.base + region.size
        raise RamError("Boundless Black 2 isn't loaded in melonDS.")

    def ok(self) -> bool:
        """False once melonDS has closed, or has loaded another game."""
        return self._raw(self._base + HEADER_AT, len(HEADER)) == HEADER

    def read(self, addr: int, n: int) -> bytes:
        """n bytes at a DS address."""
        if not DS_BASE <= addr <= DS_BASE + DS_SIZE - n:
            raise ValueError(f"{addr:#x} isn't in the DS's memory")
        data = self._raw(self._base + addr - DS_BASE, n)
        if len(data) != n:
            raise RamError("melonDS has closed.")
        return data

    def u32(self, addr: int) -> int:
        return struct.unpack("<I", self.read(addr, 4))[0]
