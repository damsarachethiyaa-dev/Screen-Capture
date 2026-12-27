"""The desktop app: a web page in a native window, and the engine behind it."""

import ctypes
import json
import logging
import logging.handlers
import os
import shutil
import sys
import threading
import time
import winsound

import win32con
import win32gui

from . import __version__, area, config, keys, openai_client, screens, shell, target

log = logging.getLogger(__name__)

API_TARGET = "api"
HOTKEYS = {"capture": "hotkey", "area": "area_hotkey"}
# Settings the page may change directly.
OPEN_SETTINGS = {"active_prompt": str, "prompt_text": str, "skipped_screens": list,
                 "target": str, "new_chat": bool, "auto_send": bool, "keep_on_top": bool,
                 "close_to_tray": bool, "save_captures": bool, "api_model": str}


def resource(*parts):
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return os.path.join(base, *parts)


def plural(count):
    return "1 picture" if count == 1 else f"{count} pictures"


def pictures_folder():
    from win32com.shell import shell as winshell, shellcon
    root = winshell.SHGetKnownFolderPath(shellcon.FOLDERID_Pictures)
    path = os.path.join(root, config.APP_NAME)
    os.makedirs(path, exist_ok=True)
    return path


class Engine:
    """Everything the app does, independent of the window. emit() reaches the page."""

    def __init__(self, store, emit, own_hwnd=lambda: None):
        self.store, self.emit, self.own_hwnd = store, emit, own_hwnd
        self.busy = threading.Lock()
        self.stop_answer = threading.Event()
        self.chat = []
        self.installed = target.installed()
        if store.get("target") not in (*self.installed, API_TARGET):
            best = [t for t in ("classic", "chatgpt") if t in self.installed]
            store.update(target=best[0] if best else API_TARGET)

    # -- status line -------------------------------------------------------
    def status(self, kind, text, action=None):
        log.info("%s: %s", kind, text)
        self.emit({"type": "status", "kind": kind, "text": text, "action": action})

    # -- captures ----------------------------------------------------------
    def capture_screens(self):
        self._guarded(self._screens_job)

    def capture_area(self):
        self._guarded(self._area_job)

    def _guarded(self, job):
        if not self.busy.acquire(blocking=False):
            return
        self.emit({"type": "busy", "on": True})
        try:
            job()
        except (target.SendError, openai_client.ApiError) as exc:
            self.status("error", str(exc))
        except Exception as exc:
            log.exception("capture failed")
            self.status("error", f"Something went wrong: {exc}")
        finally:
            self.busy.release()
            self.emit({"type": "busy", "on": False})

    def _screens_job(self):
        skipped = set(self.store.get("skipped_screens"))
        wanted = [s["id"] for s in screens.list_screens() if s["id"] not in skipped]
        if not wanted:
            raise target.SendError("Every screen is skipped. Click a screen to include it.")
        self.emit({"type": "shutter", "ids": wanted})
        self.status("busy", "Capturing")
        self._deliver(screens.capture(wanted, self.own_hwnd()))

    def _area_job(self):
        self.status("busy", "Pick an area")
        keys.wait_for_release()
        image, left, top = screens.grab_desktop(self.own_hwnd())
        picked = area.pick(image, left, top)
        if picked is None:
            self.status("idle", "Area capture cancelled")
            return
        self._deliver([screens.save_area(picked)])

    def _deliver(self, paths):
        cfg = self.store.all()
        if cfg["save_captures"]:
            folder = pictures_folder()
            for path in paths:
                shutil.copy2(path, folder)
        prompt = cfg["prompt_text"].strip()
        if cfg["target"] == API_TARGET:
            self.chat = []
            self._ask(prompt or "What do you see on my screen?", paths)
            return
        app = target.APPS[cfg["target"]]
        result = target.send(
            app, paths, prompt, new_chat=cfg["new_chat"], auto_send=cfg["auto_send"],
            last_staged=cfg["last_staged"], progress=lambda t: self.status("busy", t))
        self.store.update(last_staged="" if result == "sent" else prompt)
        winsound.MessageBeep(winsound.MB_OK)
        self.status("ok", {
            "sent": f"Sent {plural(len(paths))} to {app.name}",
            "staged": f"{plural(len(paths))} ready in {app.name}. Press Enter there to send.",
            "staged-codex": f"{plural(len(paths))} ready in {app.name}. It is in Codex mode, "
                            "so check it and press Enter yourself.",
        }[result])

    # -- answers inside the app ---------------------------------------------
    def _ask(self, text, paths=()):
        key = config.load_api_key()
        if not key:
            self.emit({"type": "need_key"})
            raise openai_client.ApiError("Add your OpenAI key in Settings to get answers here.")
        model = self.store.get("api_model")
        self.stop_answer.clear()
        self.chat.append(openai_client.user_message(text, paths))
        self.emit({"type": "question", "text": text, "pictures": len(paths),
                   "first": len(self.chat) == 1})
        self.status("busy", f"Asking {model}")
        answer = ""
        try:
            for piece in openai_client.stream(key, model, self.chat, self.stop_answer.is_set):
                answer += piece
                self.emit({"type": "answer", "piece": piece})
        except openai_client.ApiError as exc:
            self.emit({"type": "answer_end", "error": str(exc)})
            if not answer:
                self.chat.pop()         # so asking again doesn't repeat the question
            raise
        finally:
            if answer:
                self.chat.append(openai_client.assistant_message(answer))
        stopped = self.stop_answer.is_set()
        self.emit({"type": "answer_end", "stopped": stopped})
        if not answer and self.chat:
            self.chat.pop()
        self.status("ok", "Stopped" if stopped else "Answer ready")

    def follow_up(self, text):
        text = text.strip()
        if text and self.chat:
            self._guarded(lambda: self._ask(text))


class Bridge:
    """What the page can call. Every public method is reachable from JavaScript."""

    def __init__(self, app):
        self._app = app

    def boot(self):
        app = self._app
        return {
            "version": __version__, "settings": self._public(app.store.all()),
            "screens": screens.list_screens(), "installed": sorted(app.engine.installed),
            "apps": [{"id": a.id, "name": a.name} for a in target.APPS.values()],
            "models": openai_client.SUGGESTED_MODELS, "has_key": bool(config.load_api_key()),
            "hotkeys": app.hotkeys_active, "notice": app.store.notice,
        }

    @staticmethod
    def _public(cfg):
        cfg.pop("last_staged", None)
        cfg.pop("window", None)
        return cfg

    def previews(self):
        return [{"screen": s, "url": url} for s, url in screens.previews()]

    def set(self, name, value):
        kind = OPEN_SETTINGS.get(name)
        if kind is None or not (isinstance(value, kind)
                                or (name == "active_prompt" and value is None)):
            raise ValueError(f"{name} can't be set to that")
        self._app.store.update(**{name: value})
        if name == "keep_on_top":
            self._app.apply_on_top()

    def save_prompt(self, prompt_id, name, text):
        store = self._app.store
        with store.lock:
            prompts = store.get("prompts")
            match = next((p for p in prompts if p["id"] == prompt_id), None)
            if match is None:
                match = config.new_prompt("", "")
                prompts.append(match)
            match["name"], match["text"] = name.strip()[:40] or "Untitled", text
            store.update(prompts=prompts, active_prompt=match["id"])
        return {"prompts": prompts, "active": match["id"]}

    def delete_prompt(self, prompt_id):
        store = self._app.store
        with store.lock:
            prompts = [p for p in store.get("prompts") if p["id"] != prompt_id]
            active = store.get("active_prompt")
            store.update(prompts=prompts,
                         active_prompt=None if active == prompt_id else active)
        return prompts

    def put_back_prompt(self, prompt, index):
        store = self._app.store
        with store.lock:
            prompts = store.get("prompts")
            prompts.insert(index, {k: str(prompt[k]) for k in ("id", "name", "text")})
            store.update(prompts=prompts)
        return prompts

    def capture(self):
        self._app.engine.capture_screens()

    def capture_area(self):
        self._app.engine.capture_area()

    def follow_up(self, text):
        self._app.engine.follow_up(text)

    def stop_answer(self):
        self._app.engine.stop_answer.set()

    def record_hotkey(self, on):
        """Free the shortcuts while a new one is being pressed."""
        if on:
            self._app.shell.set_hotkeys({})
        else:
            self._app.apply_hotkeys()

    def set_hotkey(self, which, text):
        app, setting = self._app, HOTKEYS[which]
        try:
            keys.parse_hotkey(text)
            others = [app.store.get(s) for n, s in HOTKEYS.items() if n != which]
            if text in others:
                raise ValueError("The other shortcut already uses that.")
        except ValueError as exc:
            app.apply_hotkeys()
            return {"ok": False, "error": str(exc)}
        previous = app.store.get(setting)
        app.store.update(**{setting: text})
        if app.apply_hotkeys()[which]:
            return {"ok": True}
        app.store.update(**{setting: previous})
        app.apply_hotkeys()
        return {"ok": False, "error": f"Another app already uses {text}. Try a different one."}

    def save_key(self, key):
        key = key.strip()
        if not key:
            return {"ok": False, "error": "Paste a key first."}
        try:
            models = openai_client.list_models(key)
        except openai_client.ApiError as exc:
            return {"ok": False, "error": str(exc)}
        config.save_api_key(key)
        if models and self._app.store.get("api_model") not in models:
            pick = next((m for m in openai_client.SUGGESTED_MODELS if m in models), models[0])
            self._app.store.update(api_model=pick)
        return {"ok": True, "models": models, "model": self._app.store.get("api_model")}

    def forget_key(self):
        config.save_api_key("")

    def models(self):
        key = config.load_api_key()
        try:
            return openai_client.list_models(key) if key else []
        except openai_client.ApiError:
            return []

    def open_pictures(self):
        os.startfile(pictures_folder())

    def copy_text(self, text):
        from . import clipboard
        clipboard.set_text(text)


class App:
    def __init__(self):
        self.store = config.Store()
        self.hwnd = None
        self.window = None
        self.quitting = False
        self.told_about_tray = False
        self.hotkeys_active = {}
        self.engine = Engine(self.store, self.emit, lambda: self.hwnd)
        self.shell = shell.Shell(resource("app.ico"), self.on_hotkey, self.on_menu, self.show)

    # -- page --------------------------------------------------------------
    def emit(self, event):
        kind = event["type"]
        if kind == "question":
            self.show()                 # the answer is in here, so bring it up
        if (kind == "status" and event["kind"] == "error" and self.hwnd
                and win32gui.GetForegroundWindow() != self.hwnd):
            self.shell.notify("Capture didn't finish", event["text"])
        if self.window and not self.quitting:
            try:
                self.window.evaluate_js(f"window.stc && stc.on({json.dumps(event)})")
            except Exception as exc:
                log.warning("page unreachable: %s", exc)

    # -- hotkeys and tray ----------------------------------------------------
    def apply_hotkeys(self):
        self.hotkeys_active = self.shell.set_hotkeys(
            {name: self.store.get(setting) for name, setting in HOTKEYS.items()})
        return self.hotkeys_active

    def on_hotkey(self, name):
        if name == "area":
            self.engine.capture_area()
        else:
            self.engine.capture_screens()

    def on_menu(self, name):
        if name == "open":
            self.show()
        elif name == "quit":
            self.quit()
        else:
            self.on_hotkey(name)

    # -- window --------------------------------------------------------------
    def show(self):
        if not self.hwnd:
            return
        win32gui.ShowWindow(self.hwnd, win32con.SW_RESTORE if win32gui.IsIconic(self.hwnd)
                            else win32con.SW_SHOW)
        target.bring_to_front(self.hwnd)

    def apply_on_top(self):
        after = win32con.HWND_TOPMOST if self.store.get("keep_on_top") else win32con.HWND_NOTOPMOST
        win32gui.SetWindowPos(self.hwnd, after, 0, 0, 0, 0,
                              win32con.SWP_NOMOVE | win32con.SWP_NOSIZE | win32con.SWP_NOACTIVATE)

    def on_before_show(self):
        self.hwnd = int(self.window.native.Handle.ToInt64())
        dwm = ctypes.windll.dwmapi.DwmSetWindowAttribute
        # Dark title bar, then black caption and a quiet border on Windows 11.
        for attribute, value in ((20, 1), (35, 0x000000), (34, 0x2B2B2B)):
            number = ctypes.c_int(value)
            dwm(self.hwnd, attribute, ctypes.byref(number), 4)

    def on_shown(self):
        saved = self.store.get("window")
        if saved:
            try:
                rect = tuple(saved["rect"])
                show = win32con.SW_SHOWMAXIMIZED if saved.get("max") else win32con.SW_SHOWNORMAL
                # Landing on a monitor with other scaling makes Windows resize the
                # window a moment later, so check that the saved size has stuck.
                calm = 0
                for _ in range(12):
                    if win32gui.GetWindowPlacement(self.hwnd)[4] == rect and calm:
                        calm += 1
                        if calm > 3:
                            break
                    else:
                        win32gui.SetWindowPlacement(
                            self.hwnd, (0, show, (-1, -1), (-1, -1), rect))
                        calm = 1
                    time.sleep(0.1)
            except Exception as exc:
                log.warning("window position not restored: %s", exc)
        self.apply_on_top()

    def remember_window(self):
        try:
            _, show, _, _, rect = win32gui.GetWindowPlacement(self.hwnd)
            self.store.update(window={"rect": list(rect),
                                      "max": show == win32con.SW_SHOWMAXIMIZED})
        except Exception as exc:
            log.warning("window position not saved: %s", exc)

    def on_closing(self):
        self.remember_window()
        if self.quitting or not self.store.get("close_to_tray"):
            self.quitting = True
            return True
        win32gui.ShowWindow(self.hwnd, win32con.SW_HIDE)
        if not self.told_about_tray:
            self.told_about_tray = True
            self.shell.notify("Still ready", f"{self.store.get('hotkey')} keeps working. "
                                             "Quit from the tray icon.")
        return False

    def quit(self):
        self.quitting = True
        self.window.destroy()

    def run(self):
        import webview
        self.shell.start()
        self.apply_hotkeys()
        screens.purge_old_captures()
        self.window = webview.create_window(
            config.APP_NAME, html=load_page(), js_api=Bridge(self),
            width=1000, height=700, min_size=(760, 560), background_color="#000000",
            text_select=False)
        self.window.events.before_show += self.on_before_show
        self.window.events.shown += self.on_shown
        self.window.events.closing += self.on_closing
        webview.start(icon=resource("app.ico"),
                      private_mode=True)
        self.shell.stop()


def load_page():
    def read(name):
        with open(resource("screentochatgpt", "ui", name), encoding="utf-8") as f:
            return f.read()
    return (read("index.html").replace("/*STYLE*/", read("style.css"))
            .replace("/*SCRIPT*/", read("app.js")))


def main():
    try:                                # real pixels on every monitor, whatever its scaling
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        pass
    if shell.wake_running_copy():
        return
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Legion.ScreenToChatGPT")
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[logging.handlers.RotatingFileHandler(
            os.path.join(config.data_dir(), "app.log"), maxBytes=300_000, backupCount=1,
            encoding="utf-8")])
    try:
        App().run()
    except Exception as exc:
        log.exception("could not start")
        ctypes.windll.user32.MessageBoxW(
            None, f"ScreenToChatGPT couldn't start.\n\n{exc}\n\nIt needs the Microsoft Edge "
            "WebView2 Runtime, which is free from Microsoft.", config.APP_NAME, 0x10)
        raise SystemExit(1)
