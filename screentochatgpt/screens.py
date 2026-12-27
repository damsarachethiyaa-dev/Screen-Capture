"""Finding monitors, live previews and full-size captures."""

import base64
import contextlib
import ctypes
import datetime
import io
import os
import time

import mss
from PIL import Image

from . import config

WDA_NONE = 0
WDA_EXCLUDEFROMCAPTURE = 0x11
KEEP_CAPTURES_SECONDS = 24 * 3600


def _describe(index, mon):
    return {
        "id": mon.get("unique_id") or f"{index}:{mon['width']}x{mon['height']}",
        "number": index,
        "left": mon["left"], "top": mon["top"],
        "width": mon["width"], "height": mon["height"],
        "primary": bool(mon.get("is_primary")),
    }


def list_screens():
    with mss.MSS() as sct:
        return [_describe(i, m) for i, m in enumerate(sct.monitors[1:], start=1)]


def _to_image(shot):
    return Image.frombytes("RGB", shot.size, bytes(shot.raw), "raw", "BGRX")


def previews(longest=900):
    """[(screen, jpeg data URL)] for every monitor."""
    out = []
    with mss.MSS() as sct:
        for i, mon in enumerate(sct.monitors[1:], start=1):
            img = _to_image(sct.grab(mon))
            factor = max(1, max(img.size) // longest)
            if factor > 1:
                img = img.reduce(factor)
            buf = io.BytesIO()
            img.save(buf, "JPEG", quality=78)
            url = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
            out.append((_describe(i, mon), url))
    return out


@contextlib.contextmanager
def hidden_from_capture(hwnd):
    """Keep our own window out of the picture without minimising it."""
    user32 = ctypes.windll.user32
    hidden = False
    if hwnd and user32.IsWindowVisible(hwnd):
        hidden = bool(user32.SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE))
        if hidden:
            for _ in range(3):      # wait until the desktop is redrawn without us
                ctypes.windll.dwmapi.DwmFlush()
            time.sleep(0.03)
    try:
        yield hidden
    finally:
        if hidden:
            user32.SetWindowDisplayAffinity(hwnd, WDA_NONE)


def _stamp():
    return datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")[:-3]


def capture(ids, own_hwnd=None):
    """Full-size PNG of each wanted monitor. Returns file paths."""
    stamp, images = _stamp(), []
    with hidden_from_capture(own_hwnd), mss.MSS() as sct:
        for i, mon in enumerate(sct.monitors[1:], start=1):
            if _describe(i, mon)["id"] in ids:
                images.append((i, _to_image(sct.grab(mon))))
    paths = []
    for i, img in images:
        path = os.path.join(config.captures_dir(), f"screen{i}-{stamp}.png")
        img.save(path, "PNG", compress_level=3)
        paths.append(path)
    return paths


def grab_desktop(own_hwnd=None):
    """(image, left, top) of the whole virtual desktop."""
    with hidden_from_capture(own_hwnd), mss.MSS() as sct:
        box = sct.monitors[0]
        return _to_image(sct.grab(box)), box["left"], box["top"]


def save_area(img):
    path = os.path.join(config.captures_dir(), f"area-{_stamp()}.png")
    img.save(path, "PNG", compress_level=3)
    return path


def purge_old_captures(now=None):
    """Remove temporary captures after a day.

    They can't go right away: ChatGPT keeps reading the file while it uploads.
    """
    now = now or time.time()
    folder = config.captures_dir()
    for name in os.listdir(folder):
        path = os.path.join(folder, name)
        if not name.endswith(".png"):
            continue
        try:
            if now - os.path.getmtime(path) > KEEP_CAPTURES_SECONDS:
                os.remove(path)
        except OSError:
            pass
