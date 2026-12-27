"""A small client for OpenAI's Responses API: pictures in, streamed text out."""

import base64
import http.client
import json
import os
import re
import ssl
import urllib.parse

BASE_URL = "https://api.openai.com/v1"
SUGGESTED_MODELS = ["gpt-6.1-terra", "gpt-6-luna", "gpt-6.2-sol", "gpt-6.3-astra"]
_CHAT_MODEL = re.compile(r"^(gpt-\d|o\d)")
_NOT_CHAT = re.compile(
    r"audio|realtime|image|tts|transcribe|search|embed|codex|instruct|cyber|live|moderation")


class ApiError(Exception):
    """Message is ready to show."""


def _explain(status, body):
    try:
        error = json.loads(body).get("error") or {}
    except (ValueError, AttributeError):
        error = {}
    code, message = error.get("code") or "", error.get("message") or ""
    if status == 401:
        return "OpenAI didn't accept the API key. Check it in Settings."
    if code == "insufficient_quota":
        return "Your OpenAI account has no credit left. Add credit on platform.openai.com."
    if status == 429:
        return "OpenAI is rate limiting this key. Wait a moment, then try again."
    if status == 404 or code == "model_not_found":
        return "This key can't use the chosen model. Pick another one in Settings."
    if status >= 500:
        return "OpenAI had a server problem. Try again in a moment."
    return message or f"OpenAI returned error {status}."


def _connect(key, method, path, payload=None, timeout=120):
    url = urllib.parse.urlsplit(os.environ.get("STC_OPENAI_BASE", BASE_URL))
    if url.scheme == "https":
        conn = http.client.HTTPSConnection(url.netloc, timeout=timeout,
                                           context=ssl.create_default_context())
    else:
        conn = http.client.HTTPConnection(url.netloc, timeout=timeout)
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    body = json.dumps(payload).encode("utf-8") if payload is not None else None
    try:
        conn.request(method, url.path + path, body, headers)
        res = conn.getresponse()
    except (OSError, http.client.HTTPException, ValueError) as exc:
        conn.close()
        raise ApiError("Couldn't reach OpenAI. Check your internet connection.") from exc
    if res.status != 200:
        text = res.read().decode("utf-8", "replace")
        conn.close()
        raise ApiError(_explain(res.status, text))
    return conn, res


def list_models(key):
    """Chat models this key can use, newest first. Also proves the key works."""
    conn, res = _connect(key, "GET", "/models", timeout=20)
    try:
        items = json.loads(res.read()).get("data", [])
    finally:
        conn.close()
    items = [m for m in items if _CHAT_MODEL.match(m["id"]) and not _NOT_CHAT.search(m["id"])]
    items.sort(key=lambda m: m.get("created", 0), reverse=True)
    return [m["id"] for m in items]


def user_message(text, paths=()):
    content = [{"type": "input_text", "text": text}] if text else []
    for path in paths:
        with open(path, "rb") as f:
            data = base64.b64encode(f.read()).decode("ascii")
        content.append({"type": "input_image", "detail": "auto",
                        "image_url": f"data:image/png;base64,{data}"})
    return {"role": "user", "content": content}


def assistant_message(text):
    return {"role": "assistant", "content": [{"type": "output_text", "text": text}]}


def _events(res):
    data = []
    for raw in res:
        line = raw.decode("utf-8").rstrip("\r\n")
        if line.startswith("data:"):
            data.append(line[5:].lstrip())
        elif not line and data:
            joined, data = "\n".join(data), []
            if joined != "[DONE]":
                yield json.loads(joined)


def stream(key, model, messages, cancelled=lambda: False):
    """Yield pieces of the answer as they arrive."""
    conn, res = _connect(key, "POST", "/responses", {
        "model": model, "input": messages, "stream": True, "store": False})
    try:
        for event in _events(res):
            if cancelled():
                return
            kind = event.get("type")
            if kind in ("response.output_text.delta", "response.refusal.delta"):
                yield event["delta"]
            elif kind == "response.completed":
                return
            elif kind == "response.incomplete":
                raise ApiError("OpenAI stopped before the answer was finished.")
            elif kind in ("response.failed", "error"):
                error = (event.get("response") or {}).get("error") or event.get("error") or event
                raise ApiError(error.get("message") or "OpenAI couldn't finish the answer.")
        raise ApiError("The connection to OpenAI closed before the answer was finished.")
    except (OSError, http.client.HTTPException) as exc:
        raise ApiError("The connection to OpenAI dropped. Try again.") from exc
    finally:
        conn.close()
