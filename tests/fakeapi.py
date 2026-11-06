"""A fake OpenAI-compatible server on 127.0.0.1 (random port) that records every request and answers from a script."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class FakeAPI:
    def __init__(
        self,
        models=None,
        chat_replies=None,
        tokenize=False,
        require_key=None,
        embed_dim=3,
        rerank=True,
        strict_tool_args=False,
    ):
        self.strict_tool_args = strict_tool_args  # like llama.cpp: HTTP 500 if a past tool call is not JSON
        self.models = models if models is not None else [{"id": "fake-model", "context_length": 32768}]
        self.replies = list(chat_replies or [])
        self.tokenize, self.require_key, self.embed_dim, self.rerank = tokenize, require_key, embed_dim, rerank
        self.requests: list[dict] = []
        fake = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, obj):
                b = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def _handle(self, method):
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n)) if n else None
                fake.requests.append({"method": method, "path": self.path, "headers": dict(self.headers), "body": body})
                if fake.require_key and self.headers.get("Authorization") != f"Bearer {fake.require_key}":
                    return self._send(401, {"error": {"message": "bad key"}})
                return self._send(*fake.answer(method, self.path, body))

            def do_GET(self):
                self._handle("GET")

            def do_POST(self):
                self._handle("POST")

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def answer(self, method: str, path: str, body) -> tuple[int, dict]:
        if (method, path) == ("GET", "/v1/models"):
            return 200, {"data": self.models}
        if (method, path) == ("POST", "/v1/chat/completions"):
            if self.strict_tool_args and not all(_json_ok(a) for a in _tool_args(body["messages"])):
                return 500, {"error": {"code": 500, "message": "Failed to parse tool call arguments as JSON"}}
            return self.chat_answer()
        if (method, path) == ("POST", "/v1/embeddings"):
            return 200, {
                "data": [
                    {"index": i, "embedding": [1.0 / (1 + len(t) % 7)] * self.embed_dim}
                    for i, t in enumerate(body["input"])
                ]
            }
        if (method, path) == ("POST", "/v1/rerank") and self.rerank:
            return 200, {"results": [{"index": i, "relevance_score": 0.5} for i in range(len(body["documents"]))]}
        if (method, path) == ("POST", "/tokenize") and self.tokenize:
            return 200, {"tokens": list(range(max(1, len(body["content"]) // 4)))}
        return 404, {"error": "not found"}

    def chat_answer(self) -> tuple[int, dict]:
        """The next scripted reply: a message dict (optional "finish_reason" and "usage" keys go to the envelope),
        or {"status": code} for an HTTP error."""
        r = dict(self.replies.pop(0)) if self.replies else {"role": "assistant", "content": "ok"}
        if "status" in r:
            return r["status"], {"error": {"message": "scripted"}}
        finish, usage = r.pop("finish_reason", "stop"), r.pop("usage", {"total_tokens": 1})
        return 200, {"choices": [{"index": 0, "message": r, "finish_reason": finish}], "usage": usage}

    @property
    def base(self) -> str:
        return f"http://127.0.0.1:{self.port}/v1"

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()

    def paths(self, path):
        return [r for r in self.requests if r["path"] == path]


def _tool_args(messages):
    return [tc["function"].get("arguments") or "{}" for m in messages for tc in m.get("tool_calls") or []]


def _json_ok(text):
    try:
        json.loads(text)
    except ValueError:
        return False
    return True
