"""Hotkey text such as "Ctrl+Alt+G", and sending key presses."""

import ctypes
import time
from ctypes import wintypes

MODS = {"Ctrl": 0x0002, "Alt": 0x0001, "Shift": 0x0004, "Win": 0x0008}
VK_MODS = {"Ctrl": 0x11, "Alt": 0x12, "Shift": 0x10}
NAMED = {"Enter": 0x0D, "Delete": 0x2E, "End": 0x23, "Home": 0x24, "Insert": 0x2D,
         "PrintScreen": 0x2C, "Pause": 0x13, "Space": 0x20}
_EXTENDED = {0x2E, 0x23, 0x24, 0x2D}


def key_code(name):
    if name in NAMED:
        return NAMED[name]
    if len(name) == 1 and name.isascii() and name.isalnum():
        return ord(name.upper())
    if name[:1] == "F" and name[1:].isdigit() and 1 <= int(name[1:]) <= 24:
        return 0x6F + int(name[1:])
    raise ValueError(f"{name or 'That key'} can't be used in a shortcut.")


def parse_hotkey(text):
    """(modifier flags, virtual key). Raises ValueError with a readable reason."""
    parts = [p.strip() for p in text.split("+") if p.strip()]
    if not parts:
        raise ValueError("Press a key combination.")
    flags = 0
    for part in parts[:-1]:
        if part not in MODS:
            raise ValueError(f"{part} can't be used as a modifier.")
        flags |= MODS[part]
    vk = key_code(parts[-1])
    function_key = 0x70 <= vk <= 0x87 or parts[-1] in ("PrintScreen", "Pause")
    if not flags & (MODS["Ctrl"] | MODS["Alt"] | MODS["Win"]) and not function_key:
        raise ValueError("Add Ctrl, Alt or Win so the shortcut doesn't block normal typing.")
    return flags, vk


class _KeyInput(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD),
                ("dwExtraInfo", ctypes.c_size_t)]


class _MouseInput(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG),
                ("mouseData", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _Union(ctypes.Union):
    _fields_ = [("ki", _KeyInput), ("mi", _MouseInput)]


class _Input(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _Union)]


def _events(events):
    user32 = ctypes.windll.user32
    batch = (_Input * len(events))()
    for slot, (vk, up) in zip(batch, events):
        slot.type = 1
        slot.u.ki = _KeyInput(vk, user32.MapVirtualKeyW(vk, 0),
                              (2 if up else 0) | (1 if vk in _EXTENDED else 0), 0, 0)
    user32.SendInput(len(events), batch, ctypes.sizeof(_Input))


def press(*names):
    """press("Ctrl", "V")"""
    codes = [VK_MODS.get(n) or key_code(n) for n in names]
    _events([(c, False) for c in codes] + [(c, True) for c in reversed(codes)])


def tap_alt():
    """Windows only lets a background app take focus right after input."""
    _events([(0x12, False), (0x12, True)])


def wait_for_release(timeout=2.0):
    """Let go of the hotkey first, or Ctrl+Alt would mix into our key presses."""
    held = (0x10, 0x11, 0x12, 0x5B, 0x5C)
    state = ctypes.windll.user32.GetAsyncKeyState
    end = time.time() + timeout
    while time.time() < end:
        if not any(state(vk) & 0x8000 for vk in held):
            return True
        time.sleep(0.02)
    _events([(vk, True) for vk in held if state(vk) & 0x8000] or [(0x11, True)])
    return False
