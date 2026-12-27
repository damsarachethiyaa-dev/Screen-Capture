"""Clipboard writes that put the user's own clipboard back afterwards."""

import contextlib
import ctypes
import struct
import time
from ctypes import wintypes

import pywintypes
import win32clipboard as cb

_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_u32 = ctypes.WinDLL("user32", use_last_error=True)
_k32.GlobalLock.restype = ctypes.c_void_p
_k32.GlobalLock.argtypes = [wintypes.HGLOBAL]
_k32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
_k32.GlobalSize.restype = ctypes.c_size_t
_k32.GlobalSize.argtypes = [wintypes.HGLOBAL]
_k32.GlobalAlloc.restype = wintypes.HGLOBAL
_k32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
_k32.GlobalFree.argtypes = [wintypes.HGLOBAL]
_u32.GetClipboardData.restype = wintypes.HANDLE
_u32.GetClipboardData.argtypes = [wintypes.UINT]
_u32.SetClipboardData.restype = wintypes.HANDLE
_u32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]

# Handles rather than plain memory. Windows rebuilds the common ones itself.
_NOT_MEMORY = {cb.CF_BITMAP, cb.CF_METAFILEPICT, cb.CF_ENHMETAFILE, cb.CF_PALETTE,
               cb.CF_OWNERDISPLAY, 0x0082, 0x0083, 0x008E}
_MAX_SNAPSHOT = 256 * 1024 * 1024


@contextlib.contextmanager
def _open():
    for attempt in range(20):
        try:
            cb.OpenClipboard()
            break
        except pywintypes.error:
            if attempt == 19:
                raise RuntimeError("Another app is holding the clipboard. Try again.")
            time.sleep(0.05)
    try:
        yield
    finally:
        cb.CloseClipboard()


def snapshot():
    saved, total = [], 0
    with _open():
        fmt = 0
        while True:
            fmt = cb.EnumClipboardFormats(fmt)
            if not fmt:
                break
            if fmt in _NOT_MEMORY or 0x0300 <= fmt <= 0x03FF:
                continue
            handle = _u32.GetClipboardData(fmt)
            size = _k32.GlobalSize(handle) if handle else 0
            if not size or total + size > _MAX_SNAPSHOT:
                continue
            ptr = _k32.GlobalLock(handle)
            if ptr:
                saved.append((fmt, ctypes.string_at(ptr, size)))
                total += size
                _k32.GlobalUnlock(handle)
    return saved


def _put(fmt, data):
    handle = _k32.GlobalAlloc(0x0002, len(data))
    ptr = _k32.GlobalLock(handle)
    ctypes.memmove(ptr, data, len(data))
    _k32.GlobalUnlock(handle)
    if not _u32.SetClipboardData(fmt, handle):
        _k32.GlobalFree(handle)


def restore(saved):
    with _open():
        cb.EmptyClipboard()
        for fmt, data in saved:
            _put(fmt, data)


def set_text(text):
    with _open():
        cb.EmptyClipboard()
        cb.SetClipboardData(cb.CF_UNICODETEXT, text)


def set_files(paths):
    """Put files on the clipboard the way Explorer's Copy does."""
    header = struct.pack("<IiiII", 20, 0, 0, 0, 1)
    names = ("\0".join(paths) + "\0\0").encode("utf-16-le")
    with _open():
        cb.EmptyClipboard()
        _put(cb.CF_HDROP, header + names)
