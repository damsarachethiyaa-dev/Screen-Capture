"""Global hotkeys, the tray icon and the single-instance check.

All three need a window with a message loop, so they share one hidden window
on its own thread.
"""

import logging
import queue
import threading

import win32api
import win32con
import win32gui

from . import keys

log = logging.getLogger(__name__)

CLASS_NAME = "ScreenToChatGPT.Shell"
WM_TRAY = win32con.WM_APP + 1
WM_CALL = win32con.WM_APP + 2
WM_WAKE = win32con.WM_APP + 3
WM_HOTKEY = 0x0312
MOD_NOREPEAT = 0x4000


def wake_running_copy():
    """True if the app is already open; it is asked to show its window."""
    hwnd = win32gui.FindWindow(CLASS_NAME, None)
    if not hwnd:
        return False
    keys.tap_alt()                      # pass on the right to take focus
    win32gui.PostMessage(hwnd, WM_WAKE, 0, 0)
    return True


class Shell:
    def __init__(self, icon_path, on_hotkey, on_menu, on_open):
        self.icon_path = icon_path
        self.on_hotkey, self.on_menu, self.on_open = on_hotkey, on_menu, on_open
        self.names = {}                 # hotkey number -> name
        self.calls = queue.Queue()
        self.ready = threading.Event()
        self.hwnd = None
        self.thread = threading.Thread(target=self._run, name="shell", daemon=True)

    def start(self):
        self.thread.start()
        self.ready.wait(5)

    def _run(self):
        wc = win32gui.WNDCLASS()
        wc.lpszClassName = CLASS_NAME
        wc.hInstance = win32api.GetModuleHandle(None)
        wc.lpfnWndProc = self._proc
        win32gui.RegisterClass(wc)
        self.taskbar_created = win32gui.RegisterWindowMessage("TaskbarCreated")
        self.hwnd = win32gui.CreateWindow(CLASS_NAME, "ScreenToChatGPT", 0, 0, 0, 0, 0,
                                          0, 0, wc.hInstance, None)
        try:
            self.icon = win32gui.LoadImage(0, self.icon_path, win32con.IMAGE_ICON, 0, 0,
                                           win32con.LR_LOADFROMFILE | win32con.LR_DEFAULTSIZE)
        except win32gui.error:
            self.icon = win32gui.LoadIcon(0, win32con.IDI_APPLICATION)
        self._add_icon()
        self.ready.set()
        win32gui.PumpMessages()

    def _add_icon(self):
        try:
            win32gui.Shell_NotifyIcon(win32gui.NIM_ADD, (
                self.hwnd, 0, win32gui.NIF_ICON | win32gui.NIF_MESSAGE | win32gui.NIF_TIP,
                WM_TRAY, self.icon, "ScreenToChatGPT"))
        except win32gui.error as exc:
            log.warning("no tray icon: %s", exc)

    def _proc(self, hwnd, msg, wparam, lparam):
        if msg == WM_HOTKEY:
            name = self.names.get(wparam)
            if name:
                self._background(self.on_hotkey, name)
        elif msg == WM_CALL:
            func, box, done = self.calls.get_nowait()
            try:
                box.append(func())
            except Exception as exc:
                box.append(exc)
            done.set()
        elif msg == WM_WAKE or (msg == WM_TRAY and lparam in (
                win32con.WM_LBUTTONUP, 0x0405)):    # 0x0405: a notification was clicked
            self._background(self.on_open)
        elif msg == WM_TRAY and lparam == win32con.WM_RBUTTONUP:
            self._menu()
        elif msg == self.taskbar_created:           # Explorer restarted
            self._add_icon()
        elif msg == win32con.WM_DESTROY:
            win32gui.PostQuitMessage(0)
        else:
            return win32gui.DefWindowProc(hwnd, msg, wparam, lparam)
        return 0

    @staticmethod
    def _background(func, *args):
        threading.Thread(target=func, args=args, daemon=True).start()

    def _menu(self):
        items = [("open", "Open"), ("capture", "Capture now"),
                 ("area", "Capture an area"), (None, None), ("quit", "Quit")]
        menu = win32gui.CreatePopupMenu()
        for i, (name, text) in enumerate(items, start=1):
            if name:
                win32gui.AppendMenu(menu, win32con.MF_STRING, i, text)
            else:
                win32gui.AppendMenu(menu, win32con.MF_SEPARATOR, 0, "")
        try:
            win32gui.SetForegroundWindow(self.hwnd)     # so a click elsewhere closes it
        except win32gui.error:          # refused: ask again as if a key was pressed
            keys.tap_alt()
            try:
                win32gui.SetForegroundWindow(self.hwnd)
            except win32gui.error:
                pass
        x, y = win32api.GetCursorPos()
        picked = win32gui.TrackPopupMenu(
            menu, win32con.TPM_RETURNCMD | win32con.TPM_NONOTIFY | win32con.TPM_RIGHTBUTTON,
            x, y, 0, self.hwnd, None)
        win32gui.PostMessage(self.hwnd, win32con.WM_NULL, 0, 0)
        win32gui.DestroyMenu(menu)
        if picked:
            self._background(self.on_menu, items[picked - 1][0])

    def _call(self, func):
        """Run func on the shell thread: hotkeys belong to the thread that made them."""
        box, done = [], threading.Event()
        self.calls.put((func, box, done))
        win32gui.PostMessage(self.hwnd, WM_CALL, 0, 0)
        if not done.wait(5):
            raise RuntimeError("The hotkey service isn't responding.")
        if isinstance(box[0], Exception):
            raise box[0]
        return box[0]

    def set_hotkeys(self, wanted):
        """wanted: {name: "Ctrl+Alt+G"}. Returns {name: True if it is active}."""
        def apply():
            for number in self.names:
                try:
                    win32gui.UnregisterHotKey(self.hwnd, number)
                except win32gui.error:
                    pass
            self.names, result = {}, {}
            for number, (name, text) in enumerate(wanted.items(), start=1):
                try:
                    flags, vk = keys.parse_hotkey(text)
                    win32gui.RegisterHotKey(self.hwnd, number, flags | MOD_NOREPEAT, vk)
                    self.names[number] = name
                    result[name] = True
                except (ValueError, win32gui.error):
                    result[name] = False
            return result
        return self._call(apply)

    def notify(self, title, text):
        try:
            win32gui.Shell_NotifyIcon(win32gui.NIM_MODIFY, (
                self.hwnd, 0, win32gui.NIF_INFO, WM_TRAY, self.icon, "ScreenToChatGPT",
                text[:250], 5000, title[:60]))
        except win32gui.error as exc:
            log.warning("notification failed: %s", exc)

    def stop(self):
        try:
            win32gui.Shell_NotifyIcon(win32gui.NIM_DELETE, (self.hwnd, 0))
        except win32gui.error:
            pass
        win32gui.PostMessage(self.hwnd, win32con.WM_CLOSE, 0, 0)
