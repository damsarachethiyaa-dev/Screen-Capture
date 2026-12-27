#!/usr/bin/env python3
"""Capture every monitor, ask an OpenAI model about it and print the answer.

    python screen_to_chatgpt.py ["your question"] [--model NAME] [--keep]

Uses the OPENAI_API_KEY environment variable, or the key saved in the app.
"""

import argparse
import os
import sys

from screentochatgpt import config, openai_client, screens

DEFAULT_PROMPT = ("Describe what's on my screens. Point out anything that looks "
                  "important, broken, or actionable.")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("prompt", nargs="?", default=DEFAULT_PROMPT)
    parser.add_argument("--model", default=config.DEFAULTS["api_model"])
    parser.add_argument("--keep", action="store_true", help="keep the screenshots afterwards")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    key = os.environ.get("OPENAI_API_KEY") or config.load_api_key()
    if not key:
        sys.exit('No OpenAI key found. In PowerShell: $env:OPENAI_API_KEY = "sk-..."')

    paths = screens.capture([s["id"] for s in screens.list_screens()])
    print(f"Captured {len(paths)} screen(s). Asking {args.model}...\n")
    try:
        message = openai_client.user_message(args.prompt, paths)
        for piece in openai_client.stream(key, args.model, [message]):
            print(piece, end="", flush=True)
        print()
    except openai_client.ApiError as exc:
        sys.exit(str(exc))
    finally:
        for path in paths:
            if args.keep:
                print(path)
            else:
                os.remove(path)


if __name__ == "__main__":
    main()
