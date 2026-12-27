"""Driving the ChatGPT desktop apps.

The message box and buttons are found through Windows UI Automation, the same
interface screen readers use, so nothing depends on where things sit on screen
and every step can be checked before the next one runs.
"""

import ctypes
import gc
import logging
import os
import subprocess
import sys
import threading
import time
import winreg
from ctypes import wintypes
from dataclasses import dataclass

import win32con
import win32gui
import win32process

from . import clipboard, keys

log = logging.getLogger(__name__)

UIA_NAME, UIA_TYPE = 30005, 30003
TYPE_BUTTON, TYPE_EDIT = 50000, 50004
PATTERN_INVOKE, PATTERN_TEXT = 10000, 10014
SCOPE_DESCENDANTS = 4


class SendError(Exception):
    """A problem the person can act on. The message is shown as it is."""


@dataclass(frozen=True)
class DesktopApp:
    id: str
    name: str
    exe: str
    package: str
    app_id: str
    new_chat_keys: tuple


APPS = {
    "classic": DesktopApp(
        "classic", "ChatGPT Classic", "chatgpt classic.exe",
        "OpenAI.ChatGPT-Desktop", "OpenAI.ChatGPT-Desktop_2p2nqsd0c76g0!ChatGPT",
        ("Ctrl", "Shift", "O")),
    "chatgpt": DesktopApp(
        "chatgpt", "ChatGPT", "chatgpt.exe",
        "OpenAI.Codex", "OpenAI.Codex_2p2nqsd0c76g0!App",
        ("Ctrl", "N")),
}

_PACKAGES = (r"Software\Classes\Local Settings\Software\Microsoft\Windows"
             r"\CurrentVersion\AppModel\Repository\Packages")


def installed():
    """Ids of the ChatGPT apps on this PC."""
    found = set()
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _PACKAGES) as root:
            for i in range(winreg.QueryInfoKey(root)[0]):
                name = winreg.EnumKey(root, i)
                for app in APPS.values():
                    if name.startswith(app.package + "_"):
                        found.add(app.id)
    except OSError as exc:
        log.warning("package list unavailable: %s", exc)
    for app in APPS.values():
        if app.id not in found and find_window(app):
            found.add(app.id)
    return found


def _exe_name(hwnd):
    kernel32 = ctypes.windll.kernel32
    pid = win32process.GetWindowThreadProcessId(hwnd)[1]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    handle = kernel32.OpenProcess(0x1000, False, pid)
    if not handle:
        return ""
    try:
        buf, size = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
        ok = kernel32.QueryFullProcessImageNameW(
            wintypes.HANDLE(handle), 0, buf, ctypes.byref(size))
        return os.path.basename(buf.value).lower() if ok else ""
    finally:
        kernel32.CloseHandle(wintypes.HANDLE(handle))


def find_window(app):
    """The app's main window, matched by program and not by title.

    Browser tabs and this tool also have "ChatGPT" in their titles.
    """
    matches = []

    def visit(hwnd, _):
        if (win32gui.IsWindowVisible(hwnd) and win32gui.GetWindowText(hwnd)
                and win32gui.GetClassName(hwnd).startswith("Chrome_WidgetWin")
                and not win32gui.GetWindowLong(hwnd, win32con.GWL_EXSTYLE)
                & win32con.WS_EX_TOOLWINDOW
                and _exe_name(hwnd) == app.exe):
            matches.append(hwnd)
        return True

    win32gui.EnumWindows(visit, None)
    return matches[0] if matches else None


def launch(app, timeout=40):
    subprocess.Popen(["explorer.exe", "shell:AppsFolder\\" + app.app_id])
    end = time.time() + timeout
    while time.time() < end:
        hwnd = find_window(app)
        if hwnd:
            return hwnd
        time.sleep(0.4)
    raise SendError(f"{app.name} didn't open. Start it yourself, then capture again.")


def bring_to_front(hwnd):
    if win32gui.IsIconic(hwnd):
        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
    for _ in range(4):
        if win32gui.GetForegroundWindow() == hwnd:
            return True
        keys.tap_alt()
        try:
            win32gui.SetForegroundWindow(hwnd)
        except win32gui.error:
            pass
        for _ in range(10):
            time.sleep(0.05)
            if win32gui.GetForegroundWindow() == hwnd:
                return True
    return False


def _automation():
    import comtypes.client
    try:
        from comtypes.gen import UIAutomationClient as uia
    except ImportError:
        comtypes.client.GetModule("UIAutomationCore.dll")
        from comtypes.gen import UIAutomationClient as uia
    return uia, comtypes.client.CreateObject(uia.CUIAutomation, interface=uia.IUIAutomation)


class Composer:
    """The message box of one ChatGPT window.

    ChatGPT rebuilds its page while it loads, so anything found a moment ago
    may be gone. Lookups treat that as "not there yet" and callers try again.
    """

    def __init__(self, hwnd):
        self.hwnd = hwnd
        self.uia, self.auto = _automation()
        self.root = self.auto.ElementFromHandle(hwnd)

    def _all(self, prop, value):
        try:
            found = self.root.FindAll(
                SCOPE_DESCENDANTS, self.auto.CreatePropertyCondition(prop, value))
            return [found.GetElement(i) for i in range(found.Length)]
        except Exception:
            return []

    def box(self):
        for el in self._all(UIA_TYPE, TYPE_EDIT):
            try:
                if "ProseMirror" in (el.CurrentClassName or ""):
                    return el
            except Exception:
                pass
        return None

    def wait_box(self, timeout):
        end = time.time() + timeout
        while time.time() < end:
            box = self.box()
            if box:
                return box
            time.sleep(0.3)
        return None

    def button_names(self):
        names = []
        for el in self._all(UIA_TYPE, TYPE_BUTTON):
            try:
                names.append(el.CurrentName or "")
            except Exception:
                pass
        return names

    def invoke(self, wanted):
        """Press the first button whose name passes wanted()."""
        for el in self._all(UIA_TYPE, TYPE_BUTTON):
            try:
                if wanted(el.CurrentName or ""):
                    el.GetCurrentPattern(PATTERN_INVOKE).QueryInterface(
                        self.uia.IUIAutomationInvokePattern).Invoke()
                    return True
            except Exception:
                continue
        return False

    def text(self):
        box = self.box()
        if not box:
            return ""
        try:
            pattern = box.GetCurrentPattern(PATTERN_TEXT).QueryInterface(
                self.uia.IUIAutomationTextPattern)
            return pattern.DocumentRange.GetText(-1).replace("\r\n", "\n").strip()
        except Exception:
            return ""

    def focus(self):
        for _ in range(20):
            try:
                box = self.box()
                if box:
                    box.SetFocus()
                    time.sleep(0.1)
                    if box.CurrentHasKeyboardFocus:
                        return True
            except Exception:
                pass
            time.sleep(0.15)
        return False

    def ready_to_type(self):
        """Never send a key press unless it lands in ChatGPT's message box."""
        if win32gui.GetForegroundWindow() != self.hwnd and not bring_to_front(self.hwnd):
            raise SendError("Another window took over. Leave ChatGPT in front and capture again.")
        if not self.focus():
            raise SendError("ChatGPT's message box isn't responding. Click into it once, "
                            "then capture again.")


def stems(paths):
    return [os.path.splitext(os.path.basename(p))[0] for p in paths]


def attached(names, wanted):
    """How many of our files show up in the message box."""
    return sum(any(stem in n for n in names) for stem in wanted)


def uploaded(names, wanted):
    """A finished upload has two buttons: open the picture, and remove it."""
    return all(sum(stem in n for n in names) >= 2 for stem in wanted)


def may_auto_send(app, names):
    """Codex can act on this PC, so a person has to press Send there."""
    if app.id != "chatgpt":
        return True
    mode = [n for n in names if "mode:" in n.lower()]
    return bool(mode) and not any("codex" in n.lower() for n in mode)


def _wait(check, timeout, step=0.25):
    end = time.time() + timeout
    while time.time() < end:
        if check():
            return True
        time.sleep(step)
    return False


def squash(text):
    return "".join(text.split())


def send(*args, **kwargs):
    """Attach the pictures, add the prompt and optionally send.

    Returns "sent", "staged" or "staged-codex". See _send for the arguments.
    Runs on a thread of its own because UI Automation needs a COM mode that the
    calling thread may already have set differently.
    """
    outcome = {}

    def work():
        sys.coinit_flags = 0            # read by comtypes when it is first imported
        import comtypes
        comtypes.CoInitializeEx(0)
        try:
            outcome["result"] = _send(*args, **kwargs)
        except Exception as exc:
            outcome["error"] = exc
        finally:
            gc.collect()                # drop UI objects before COM goes away
            comtypes.CoUninitialize()

    thread = threading.Thread(target=work, name="chatgpt")
    thread.start()
    thread.join()
    if "error" in outcome:
        raise outcome["error"]
    return outcome["result"]


def _send(app, paths, prompt, new_chat=False, auto_send=False, last_staged="",
          progress=lambda text: None):
    hwnd = find_window(app)
    fresh = hwnd is None
    if fresh:
        progress(f"Opening {app.name}")
        hwnd = launch(app)
    progress(f"Switching to {app.name}")
    keys.wait_for_release()
    if not bring_to_front(hwnd):
        raise SendError(f"Windows wouldn't bring {app.name} to the front. "
                        "Click its window once, then capture again.")

    ui = Composer(hwnd)
    if not ui.wait_box(30 if fresh else 12):
        raise SendError(f"{app.name} has no message box open. Sign in or open a chat, "
                        "then capture again.")
    if fresh:
        time.sleep(1.0)                 # the box appears before it accepts files

    if new_chat:
        if not ui.invoke(lambda n: n == "New chat"):
            ui.ready_to_type()
            keys.press(*app.new_chat_keys)
        time.sleep(0.8)
        if not ui.wait_box(8):
            raise SendError(f"{app.name} didn't open a new chat. Open one, then capture again.")

    ui.ready_to_type()
    draft = ui.text()
    if draft and last_staged and squash(draft) == squash(last_staged):
        # Our own unsent capture from last time, so it is safe to replace.
        keys.press("Ctrl", "A")
        keys.press("Delete")
        for _ in range(12):
            if not ui.invoke(lambda n: n.startswith("Remove ")
                             and ("screen" in n or "area-" in n)):
                break
            time.sleep(0.25)
        draft = ""
        ui.ready_to_type()

    wanted = stems(paths)
    saved = clipboard.snapshot()
    try:
        progress("Attaching 1 picture" if len(paths) == 1 else f"Attaching {len(paths)} pictures")
        clipboard.set_files(paths)
        for _ in range(4):
            # Just after ChatGPT starts, its box is visible but ignores files.
            # Only paste again if nothing at all arrived.
            ui.ready_to_type()
            keys.press("Ctrl", "V")
            if _wait(lambda: attached(ui.button_names(), wanted), 4):
                break
        if not _wait(lambda: attached(ui.button_names(), wanted) == len(wanted), 10):
            count = attached(ui.button_names(), wanted)
            raise SendError(
                f"{app.name} accepted {count} of {len(wanted)} pictures. You may have reached "
                "its upload limit.")
        if prompt:
            clipboard.set_text(("\n\n" if draft else "") + prompt)
            ui.ready_to_type()
            keys.press("Ctrl", "End")
            keys.press("Ctrl", "V")
            if not _wait(lambda: squash(prompt)[:60] in squash(ui.text()), 4):
                raise SendError("The pictures are attached but the prompt didn't paste. "
                                "Type it in ChatGPT.")
    finally:
        time.sleep(0.2)
        try:
            clipboard.restore(saved)
        except Exception as exc:
            log.warning("clipboard not restored: %s", exc)

    if not auto_send:
        return "staged"
    if not may_auto_send(app, ui.button_names()):
        return "staged-codex"
    progress("Waiting for the upload to finish")
    if not _wait(lambda: uploaded(ui.button_names(), wanted), 90, 0.4):
        raise SendError("The upload is taking too long. Everything is in ChatGPT, "
                        "press Enter there when it finishes.")
    ui.ready_to_type()
    keys.press("Enter")
    if not _wait(lambda: not attached(ui.button_names(), [f"Remove {s}" for s in wanted]), 10):
        raise SendError("ChatGPT didn't send the message. Press Enter there yourself.")
    return "sent"
