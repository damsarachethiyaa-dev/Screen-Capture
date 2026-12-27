"""A local stand-in for the OpenAI API. Run it directly to try the app without a key.

    python tests/fake_openai.py        then start the app with
    STC_OPENAI_BASE=http://127.0.0.1:8765/v1 and use the key "good"
"""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ANSWER = """## What I see

A **test card** with the number `4271`.

1. The background is pale blue
2. Nothing looks broken

| Item | Value |
|---|---|
| Card | 4271 |

```
print("hello <world>")
```
"""


class Handler(BaseHTTPRequestHandler):
    delay = 0.0
    requests = []
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def _json(self, status, data):
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _allowed(self):
        key = self.headers.get("Authorization", "").removeprefix("Bearer ")
        if key == "good":
            return True
        if key == "broke":
            self._json(429, {"error": {"code": "insufficient_quota", "message": "x"}})
        else:
            self._json(401, {"error": {"code": "invalid_api_key", "message": "x"}})
        return False

    def do_GET(self):
        if self._allowed():
            self._json(200, {"data": [
                {"id": "gpt-6-luna", "created": 1}, {"id": "gpt-6.1-terra", "created": 3},
                {"id": "gpt-image-2", "created": 9}, {"id": "whisper-1", "created": 2}]})

    def do_POST(self):
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if not self._allowed():
            return
        type(self).requests.append(payload)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Connection", "close")
        self.end_headers()
        last = payload["input"][-1]["content"][0]["text"]
        try:
            self._event({"type": "response.created"})
            for i in range(0, len(ANSWER), 12):
                self._event({"type": "response.output_text.delta", "delta": ANSWER[i:i + 12]})
                time.sleep(self.delay)
            if last == "drop":
                return
            if last == "fail":
                self._event({"type": "response.failed",
                             "response": {"error": {"message": "The model gave up."}}})
                return
            self._event({"type": "response.completed"})
        except OSError:
            pass

    def _event(self, data):
        self.wfile.write(f"event: {data['type']}\ndata: {json.dumps(data)}\n\n".encode())
        self.wfile.flush()


def start(port=0, delay=0.0):
    Handler.delay, Handler.requests = delay, []
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


if __name__ == "__main__":
    start(8765, 0.05)
    print("Listening on http://127.0.0.1:8765/v1")
    threading.Event().wait()
