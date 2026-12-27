"""Pick part of the screen: a frozen, dimmed desktop to drag a box on."""

import ctypes

import win32api
import win32con
import win32gui

from . import keys

_CLASS = "ScreenToChatGPT.Area"
MIN_SIZE = 8


def normalise(a, b, size):
    """Corner points in any order -> (left, top, right, bottom) inside size."""
    x1, x2 = sorted((a[0], b[0]))
    y1, y2 = sorted((a[1], b[1]))
    return max(0, x1), max(0, y1), min(size[0], x2), min(size[1], y2)


class _BitmapInfo(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("width", ctypes.c_int32),
                ("height", ctypes.c_int32), ("planes", ctypes.c_uint16),
                ("bits", ctypes.c_uint16), ("rest", ctypes.c_uint32 * 6)]


def _memory_dc(screen_dc, size, image=None):
    dc = win32gui.CreateCompatibleDC(screen_dc)
    bmp = win32gui.CreateCompatibleBitmap(screen_dc, *size)
    win32gui.SelectObject(dc, bmp)
    if image is not None:
        raw = image.convert("RGB").tobytes("raw", "BGRX")
        info = _BitmapInfo(40, size[0], -size[1], 1, 32)
        ctypes.windll.gdi32.SetDIBitsToDevice(
            ctypes.c_void_p(int(dc)), 0, 0, size[0], size[1], 0, 0, 0, size[1],
            raw, ctypes.byref(info), 0)
    return dc, bmp


def pick(image, left, top):
    """Let the person drag a box. Returns the cropped image, or None."""
    size = image.size
    state = {"start": None, "now": None, "result": None}
    screen = win32gui.GetDC(0)
    bright, bright_bmp = _memory_dc(screen, size, image)
    dim, dim_bmp = _memory_dc(screen, size, image.point(lambda p: p * 2 // 5))
    back, back_bmp = _memory_dc(screen, size)
    win32gui.ReleaseDC(0, screen)

    font_spec = win32gui.LOGFONT()
    font_spec.lfHeight, font_spec.lfFaceName, font_spec.lfWeight = -20, "Segoe UI", 600
    font = win32gui.CreateFontIndirect(font_spec)
    white = win32gui.CreateSolidBrush(0xFFFFFF)
    black = win32gui.CreateSolidBrush(0x000000)
    win32gui.SelectObject(back, font)
    win32gui.SetBkMode(back, win32con.TRANSPARENT)
    win32gui.SetTextColor(back, 0xFFFFFF)

    def label(text, x, y):
        width, height = win32gui.GetTextExtentPoint32(back, text)
        x = max(4, min(x, size[0] - width - 24))
        y = max(4, min(y, size[1] - height - 14))
        win32gui.FillRect(back, (x, y, x + width + 20, y + height + 10), black)
        win32gui.DrawText(back, text, -1, (x + 10, y + 5, x + width + 10, y + height + 5),
                          win32con.DT_SINGLELINE | win32con.DT_NOPREFIX)

    def paint(hwnd):
        dc, ps = win32gui.BeginPaint(hwnd)
        win32gui.BitBlt(back, 0, 0, *size, dim, 0, 0, win32con.SRCCOPY)
        if state["start"]:
            l, t, r, b = normalise(state["start"], state["now"], size)
            win32gui.BitBlt(back, l, t, r - l, b - t, bright, l, t, win32con.SRCCOPY)
            for grow in (1, 2):
                win32gui.FrameRect(back, (l - grow, t - grow, r + grow, b + grow), white)
            label(f"{r - l} × {b - t}", l, b + 10)
        else:
            mx, my, mr, _ = win32api.GetMonitorInfo(
                win32api.MonitorFromPoint(win32api.GetCursorPos(), 2))["Monitor"]
            label("Drag over the part you want. Esc cancels.",
                  (mx + mr) // 2 - left - 190, my - top + 40)
        win32gui.BitBlt(dc, 0, 0, *size, back, 0, 0, win32con.SRCCOPY)
        win32gui.EndPaint(hwnd, ps)

    def point(lparam):
        return (ctypes.c_short(lparam & 0xFFFF).value,
                ctypes.c_short((lparam >> 16) & 0xFFFF).value)

    def proc(hwnd, msg, wparam, lparam):
        if msg == win32con.WM_PAINT:
            paint(hwnd)
            return 0
        if msg == win32con.WM_ERASEBKGND:
            return 1
        if msg == win32con.WM_LBUTTONDOWN:
            state["start"] = state["now"] = point(lparam)
            win32gui.SetCapture(hwnd)
            win32gui.InvalidateRect(hwnd, None, False)
            return 0
        if msg == win32con.WM_MOUSEMOVE:
            if state["start"]:
                state["now"] = point(lparam)
            win32gui.InvalidateRect(hwnd, None, False)
            return 0
        if msg == win32con.WM_LBUTTONUP and state["start"]:
            win32gui.ReleaseCapture()
            box = normalise(state["start"], point(lparam), size)
            if box[2] - box[0] >= MIN_SIZE and box[3] - box[1] >= MIN_SIZE:
                state["result"] = box
                win32gui.DestroyWindow(hwnd)
            else:                       # a stray click: let them try again
                state["start"] = None
                win32gui.InvalidateRect(hwnd, None, False)
            return 0
        if msg == win32con.WM_RBUTTONUP or (
                msg == win32con.WM_KEYDOWN and wparam == win32con.VK_ESCAPE):
            win32gui.DestroyWindow(hwnd)
            return 0
        if msg == win32con.WM_DESTROY:
            win32gui.PostQuitMessage(0)
            return 0
        return win32gui.DefWindowProc(hwnd, msg, wparam, lparam)

    wc = win32gui.WNDCLASS()
    wc.lpszClassName, wc.lpfnWndProc = _CLASS, proc
    wc.hInstance = win32api.GetModuleHandle(None)
    wc.hCursor = win32gui.LoadCursor(0, win32con.IDC_CROSS)
    win32gui.RegisterClass(wc)
    try:
        hwnd = win32gui.CreateWindowEx(
            win32con.WS_EX_TOPMOST | win32con.WS_EX_TOOLWINDOW, _CLASS, "Select an area",
            win32con.WS_POPUP, left, top, size[0], size[1], 0, 0, wc.hInstance, None)
        win32gui.ShowWindow(hwnd, win32con.SW_SHOW)
        keys.tap_alt()
        try:
            win32gui.SetForegroundWindow(hwnd)
        except win32gui.error:
            pass
        win32gui.PumpMessages()
    finally:
        win32gui.UnregisterClass(_CLASS, wc.hInstance)
        for dc, bmp in ((bright, bright_bmp), (dim, dim_bmp), (back, back_bmp)):
            win32gui.DeleteDC(dc)
            win32gui.DeleteObject(bmp)
        for obj in (font, white, black):
            win32gui.DeleteObject(obj)
    return image.crop(state["result"]) if state["result"] else None
