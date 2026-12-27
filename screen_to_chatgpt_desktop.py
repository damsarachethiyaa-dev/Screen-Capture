#!/usr/bin/env python3
"""Capture every monitor and put the pictures in the ChatGPT desktop app.

    python screen_to_chatgpt_desktop.py ["your question"] [--send] [--new-chat] [--app NAME]

Without --send the message waits in ChatGPT so you can check it first.
"""

import argparse
import ctypes
import sys

from screentochatgpt import screens, target

DEFAULT_PROMPT = "Here are my screens. What do you see, and what is worth acting on?"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("prompt", nargs="?", default=DEFAULT_PROMPT)
    parser.add_argument("--send", action="store_true", help="send the message as well")
    parser.add_argument("--new-chat", action="store_true", help="start a new chat first")
    parser.add_argument("--app", choices=sorted(target.APPS), help="which ChatGPT app to use")
    args = parser.parse_args()

    ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    screens.purge_old_captures()
    choice = args.app or next(
        (a for a in ("classic", "chatgpt") if a in target.installed()), None)
    if not choice:
        sys.exit("Install the ChatGPT desktop app from the Microsoft Store first.")
    paths = screens.capture([s["id"] for s in screens.list_screens()])
    try:
        result = target.send(target.APPS[choice], paths, args.prompt, new_chat=args.new_chat,
                             auto_send=args.send, progress=print)
    except target.SendError as exc:
        sys.exit(str(exc))
    print("Sent." if result == "sent" else "Ready in ChatGPT. Press Enter there to send.")


if __name__ == "__main__":
    main()
