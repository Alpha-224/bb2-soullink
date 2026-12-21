"""Windows taskbar identity: one App User Model ID shared by the shortcut and the window.

The launcher runs as pythonw.exe, so without this Windows would group its window
under Python (Python's icon, and a second button next to the pinned shortcut).
Giving the shortcut and the window the same ID, plus "relaunch" details on the
window, makes the pinned icon and the running app one taskbar button.
"""
from __future__ import annotations

import ctypes
import uuid
from ctypes import POINTER, Structure, Union, byref, c_ubyte, c_ulong, c_ushort, c_void_p, c_wchar_p, wintypes

APP_ID = "BB2SoulLink.Launcher"

_FMTID_AUMID = "9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3"
PID_RELAUNCH_COMMAND, PID_RELAUNCH_ICON, PID_RELAUNCH_NAME, PID_APP_ID = 2, 3, 4, 5
_IID_IPropertyStore = "886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"
_VT_LPWSTR, _GPS_READWRITE = 31, 2


class _GUID(Structure):
    _fields_ = [("Data1", c_ulong), ("Data2", c_ushort), ("Data3", c_ushort), ("Data4", c_ubyte * 8)]

    @classmethod
    def of(cls, text):
        u = uuid.UUID(text)
        g = cls(u.time_low, u.time_mid, u.time_hi_version)
        g.Data4[:] = list(u.bytes[8:])
        return g


class _PROPERTYKEY(Structure):
    _fields_ = [("fmtid", _GUID), ("pid", wintypes.DWORD)]


class _PVUnion(Union):
    _fields_ = [("pwszVal", c_wchar_p), ("pad", c_void_p * 2)]


class _PROPVARIANT(Structure):
    _fields_ = [("vt", c_ushort), ("r1", c_ushort), ("r2", c_ushort), ("r3", c_ushort), ("u", _PVUnion)]


def _key(pid):
    return _PROPERTYKEY(_GUID.of(_FMTID_AUMID), pid)


def _method(obj, index, *argtypes):
    """Bind vtable slot `index` of COM object `obj` (an HRESULT-returning method)."""
    vtbl = ctypes.cast(obj, POINTER(POINTER(c_void_p))).contents
    proto = ctypes.WINFUNCTYPE(ctypes.HRESULT, c_void_p, *argtypes)
    fn = proto(vtbl[index])
    return lambda *a: fn(obj, *a)


class _Store:
    """Minimal IPropertyStore: GetValue(5), SetValue(6), Commit(7), Release(2)."""

    def __init__(self, ptr):
        self.ptr = ptr

    def get(self, pid) -> str | None:
        pv = _PROPVARIANT()
        _method(self.ptr, 5, POINTER(_PROPERTYKEY), POINTER(_PROPVARIANT))(byref(_key(pid)), byref(pv))
        out = pv.u.pwszVal if pv.vt == _VT_LPWSTR else None
        ctypes.windll.ole32.PropVariantClear(byref(pv))
        return out

    def set(self, pid, text: str) -> None:
        buf = ctypes.create_unicode_buffer(text)
        pv = _PROPVARIANT()
        pv.vt = _VT_LPWSTR
        pv.u.pwszVal = ctypes.cast(buf, c_wchar_p)
        _method(self.ptr, 6, POINTER(_PROPERTYKEY), POINTER(_PROPVARIANT))(byref(_key(pid)), byref(pv))

    def commit(self):
        _method(self.ptr, 7)()

    def release(self):
        vtbl = ctypes.cast(self.ptr, POINTER(POINTER(c_void_p))).contents
        ctypes.WINFUNCTYPE(c_ulong, c_void_p)(vtbl[2])(self.ptr)


def _window_store(hwnd) -> _Store:
    ptr = c_void_p()
    fn = ctypes.windll.shell32.SHGetPropertyStoreForWindow
    fn.argtypes = [wintypes.HWND, POINTER(_GUID), POINTER(c_void_p)]
    fn.restype = ctypes.HRESULT
    fn(hwnd, byref(_GUID.of(_IID_IPropertyStore)), byref(ptr))
    return _Store(ptr)


def _file_store(path: str) -> _Store:
    ctypes.windll.ole32.CoInitialize(None)
    ptr = c_void_p()
    fn = ctypes.windll.shell32.SHGetPropertyStoreFromParsingName
    fn.argtypes = [wintypes.LPCWSTR, c_void_p, ctypes.c_int, POINTER(_GUID), POINTER(c_void_p)]
    fn.restype = ctypes.HRESULT
    fn(path, None, _GPS_READWRITE, byref(_GUID.of(_IID_IPropertyStore)), byref(ptr))
    return _Store(ptr)


def set_process_app_id(app_id: str = APP_ID) -> None:
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)


def set_window_identity(hwnd: int, relaunch_command: str, display_name: str, icon: str,
                        app_id: str = APP_ID) -> None:
    """Give a window the app's ID and say how to relaunch it if it's pinned.
    The relaunch details go first and the ID last (the taskbar re-reads on ID change)."""
    st = _window_store(hwnd)
    try:
        st.set(PID_RELAUNCH_COMMAND, relaunch_command)
        st.set(PID_RELAUNCH_NAME, display_name)
        st.set(PID_RELAUNCH_ICON, icon)
        st.set(PID_APP_ID, app_id)
    finally:
        st.release()


def window_app_id(hwnd: int) -> str | None:
    st = _window_store(hwnd)
    try:
        return st.get(PID_APP_ID)
    finally:
        st.release()


def set_shortcut_app_id(lnk_path: str, app_id: str = APP_ID) -> None:
    st = _file_store(lnk_path)
    try:
        st.set(PID_APP_ID, app_id)
        st.commit()
    finally:
        st.release()


def shortcut_app_id(lnk_path: str) -> str | None:
    st = _file_store(lnk_path)
    try:
        return st.get(PID_APP_ID)
    finally:
        st.release()
