"""Settings, saved prompts and the encrypted OpenAI key."""

import copy
import json
import logging
import os
import sys
import threading
import uuid

APP_NAME = "ScreenToChatGPT"
log = logging.getLogger(__name__)

BUILTIN_PROMPTS = [
    ("Describe screens",
     "Here are my screens. What do you see, and what looks important, "
     "broken or worth acting on?"),
    ("Order flow read",
     "Read the order flow on my charts: notable setups, absorption, "
     "exhaustion, delta divergences, and the key levels that matter right now."),
    ("Key levels",
     "Mark out the key support, resistance and high-volume levels visible on "
     "my charts, with rough prices for each."),
    ("Bias check",
     "Based on these charts, what is the current bias: long, short or flat? "
     "One tight paragraph of reasoning."),
    ("Position risk",
     "I'm in a position. What on these charts should worry me? Invalidation "
     "levels and warning signs, briefly."),
    ("Code review",
     "Look at the code and any error output on my screens. Explain what is "
     "going wrong and show the fix."),
]

DEFAULTS = {
    "prompts": [],
    "active_prompt": None,
    "prompt_text": "",
    "skipped_screens": [],
    "target": None,          # "classic", "chatgpt" or "api"; None = pick for me
    "new_chat": False,
    "auto_send": False,
    "hotkey": "Ctrl+Alt+G",
    "area_hotkey": "Ctrl+Alt+A",
    "keep_on_top": False,
    "close_to_tray": True,
    "save_captures": False,
    "api_model": "gpt-6.1-terra",
    "window": None,
    "last_staged": "",
}


def data_dir():
    base = os.environ.get("STC_DATA_DIR") or os.path.join(
        os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), APP_NAME)
    os.makedirs(base, exist_ok=True)
    return base


def captures_dir():
    path = os.path.join(data_dir(), "captures")
    os.makedirs(path, exist_ok=True)
    return path


def app_dir():
    """Folder the exe (or the source checkout) lives in."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def new_prompt(name, text):
    return {"id": uuid.uuid4().hex[:8], "name": name, "text": text}


def builtin_prompts():
    return [new_prompt(n, t) for n, t in BUILTIN_PROMPTS]


def legacy_config_paths():
    """Where version 1 kept its settings."""
    return [
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "ScreensToChatGPT", "config.json"),
        os.path.join(app_dir(), "screens_to_chatgpt_config.json"),
        os.path.join(app_dir(), "dist", "screens_to_chatgpt_config.json"),
    ]


def read_json(path):
    # utf-8-sig: some editors and PowerShell add a byte-order mark.
    with open(path, "r", encoding="utf-8-sig") as f:
        return json.load(f)


def import_legacy(cfg, paths):
    """Copy saved prompts and switches from version 1 into a fresh config."""
    names = {p["name"] for p in cfg["prompts"]}
    for path in paths:
        try:
            old = read_json(path)
        except FileNotFoundError:
            continue
        except Exception as exc:
            log.warning("could not import old settings: %s", exc)
            continue
        if not isinstance(old, dict):
            continue
        presets = old.get("custom_presets")
        for name, text in (presets.items() if isinstance(presets, dict) else ()):
            if name not in names and isinstance(text, str):
                cfg["prompts"].append(new_prompt(name, text))
                names.add(name)
        for key in ("auto_send", "new_chat"):
            if isinstance(old.get(key), bool):
                cfg[key] = old[key]
        if isinstance(old.get("last_prompt"), str) and old["last_prompt"].strip():
            cfg["prompt_text"] = old["last_prompt"]
    return cfg


class Store:
    """Thread-safe settings file. Every change is written straight away."""

    def __init__(self, path=None, legacy=None):
        self.path = path or os.path.join(data_dir(), "settings.json")
        self.lock = threading.RLock()
        self.notice = None
        self.data = copy.deepcopy(DEFAULTS)
        if os.path.exists(self.path):
            try:
                loaded = read_json(self.path)
                if not isinstance(loaded, dict):
                    raise ValueError("not a settings file")
                self._merge(loaded)
                return
            except Exception as exc:
                # Keep the unreadable file so prompts can be rescued by hand.
                backup = self.path + ".broken"
                try:
                    os.replace(self.path, backup)
                except OSError:
                    backup = self.path
                log.warning("settings unreadable: %s", exc)
                self.notice = (
                    "Your settings file could not be read, so defaults are in use. "
                    f"The old file was kept at {backup}")
        self.data["prompts"] = builtin_prompts()
        import_legacy(self.data, legacy_config_paths() if legacy is None else legacy)
        if not self.data["prompt_text"]:
            first = self.data["prompts"][0]
            self.data["prompt_text"] = first["text"]
            self.data["active_prompt"] = first["id"]
        self.save()

    def _merge(self, loaded):
        for key, default in DEFAULTS.items():
            if key not in loaded:
                continue
            value = loaded[key]
            if default is not None and value is not None and \
                    not isinstance(value, type(default)):
                continue
            if value is None and default is not None:
                continue
            self.data[key] = value
        self.data["prompts"] = [
            {"id": str(p.get("id") or uuid.uuid4().hex[:8]),
             "name": str(p["name"]), "text": str(p["text"])}
            for p in self.data["prompts"]
            if isinstance(p, dict) and "name" in p and "text" in p
        ]

    def get(self, key):
        with self.lock:
            return copy.deepcopy(self.data[key])

    def all(self):
        with self.lock:
            return copy.deepcopy(self.data)

    def update(self, **changes):
        unknown = set(changes) - set(DEFAULTS)
        if unknown:
            raise KeyError(", ".join(sorted(unknown)))
        with self.lock:
            self.data.update(copy.deepcopy(changes))
            self.save()

    def save(self):
        with self.lock:
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=2, ensure_ascii=False)
            os.replace(tmp, self.path)


# -- OpenAI key: encrypted with Windows DPAPI, readable by this user only ----

def _key_path():
    return os.path.join(data_dir(), "openai.key")


def save_api_key(key):
    import win32crypt
    if not key:
        try:
            os.remove(_key_path())
        except FileNotFoundError:
            pass
        return
    blob = win32crypt.CryptProtectData(key.encode("utf-8"), APP_NAME, None, None, None, 0)
    with open(_key_path(), "wb") as f:
        f.write(blob)


def load_api_key():
    import win32crypt
    try:
        with open(_key_path(), "rb") as f:
            blob = f.read()
        return win32crypt.CryptUnprotectData(blob, None, None, None, 0)[1].decode("utf-8")
    except FileNotFoundError:
        return ""
    except Exception as exc:
        log.warning("could not read the saved key: %s", exc)
        return ""
