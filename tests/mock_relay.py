"""A tiny in-process OpenAI-compatible mock relay for backend tests."""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def _sse_events(model: str) -> list[dict]:
    return [
        {"type": "response.created", "response": {"id": "resp_test", "object": "response", "status": "in_progress", "model": model}},
        {"type": "response.output_item.added", "output_index": 0, "item": {"id": "msg_test", "type": "message", "role": "assistant", "status": "in_progress", "content": []}},
        {"type": "response.content_part.added", "item_id": "msg_test", "output_index": 0, "content_index": 0, "part": {"type": "output_text", "text": ""}},
        {"type": "response.output_text.delta", "item_id": "msg_test", "output_index": 0, "content_index": 0, "delta": "OK"},
        {"type": "response.output_text.done", "item_id": "msg_test", "output_index": 0, "content_index": 0, "text": "OK"},
        {"type": "response.content_part.done", "item_id": "msg_test", "output_index": 0, "content_index": 0, "part": {"type": "output_text", "text": "OK"}},
        {"type": "response.output_item.done", "output_index": 0, "item": {"id": "msg_test", "type": "message", "role": "assistant", "status": "completed", "content": [{"type": "output_text", "text": "OK"}]}},
        {"type": "response.completed", "response": {"id": "resp_test", "object": "response", "status": "completed", "model": model, "output": [{"id": "msg_test", "type": "message", "role": "assistant", "status": "completed", "content": [{"type": "output_text", "text": "OK"}]}]}},
    ]


class MockRelay:
    def __init__(self):
        self.requests: list[dict] = []
        self.models = ["gpt-5.2-codex", "claude-sonnet-4-5", "deepseek-v3.1"]
        self.models_status = 200
        self.models_body: object | None = None
        self.response_mode = "sse_success"  # sse_success | sse_error | http_error | json_success
        self.model_failures: dict[str, str] = {}
        self.require_auth = True
        self.expected_key = "sk-test-key"
        self.missing_base_path = False
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), self._handler_class())
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    @property
    def root(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    @property
    def base_url(self) -> str:
        return self.root + "/v1"

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)

    def _handler_class(self):
        relay = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, fmt, *args):  # keep test output quiet
                pass

            def _send_json(self, status: int, payload: object):
                data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def _auth_ok(self) -> bool:
                if not relay.require_auth:
                    return True
                return self.headers.get("Authorization", "") == "Bearer " + relay.expected_key

            def do_GET(self):
                relay.requests.append({"method": "GET", "path": self.path, "auth": self.headers.get("Authorization", "")})
                if self.path == "/v1/models" and not relay.missing_base_path:
                    if relay.models_status != 200:
                        self._send_json(relay.models_status, {"error": {"message": "Invalid API key"}})
                        return
                    if not self._auth_ok():
                        self._send_json(401, {"error": {"message": "Invalid API key"}})
                        return
                    payload = relay.models_body
                    if payload is None:
                        payload = {"object": "list", "data": [{"id": m, "object": "model"} for m in relay.models]}
                    self._send_json(200, payload)
                    return
                if self.path == "/v1/v1/models":
                    self._send_json(404, {"error": {"message": "not found"}})
                    return
                self._send_json(404, {"error": {"message": "not found"}})

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0") or 0)
                raw = self.rfile.read(length) if length else b"{}"
                try:
                    body = json.loads(raw.decode("utf-8"))
                except ValueError:
                    body = {}
                relay.requests.append({"method": "POST", "path": self.path, "auth": self.headers.get("Authorization", ""), "body": body})
                if self.path != "/v1/responses":
                    self._send_json(404, {"error": {"message": "not found"}})
                    return
                if not self._auth_ok():
                    self._send_json(401, {"error": {"message": "Invalid API key"}})
                    return
                mode = relay.response_mode
                if mode == "http_error":
                    self._send_json(400, {"error": {"message": "model does not support Responses API"}})
                    return
                if mode == "json_success":
                    self._send_json(200, {"id": "resp_json", "object": "response", "status": "completed", "output_text": "OK"})
                    return
                if mode == "sse_error":
                    events = [{"type": "error", "error": {"message": "model not available"}, "message": "model not available"}]
                else:
                    failure = relay.model_failures.get(str(body.get("model", "")))
                    if failure == "not_found":
                        self._send_json(404, {"error": {"message": "model_not_found", "type": "invalid_request_error", "code": "model_not_found"}})
                        return
                    if failure == "sse_error":
                        events = [{"type": "error", "error": {"message": "model_not_available"}, "message": "model_not_available"}]
                    else:
                        events = _sse_events(str(body.get("model", "test-model")))
                payload = b"".join(("event: " + e["type"] + "\n" + "data: " + json.dumps(e, ensure_ascii=False) + "\n\n").encode("utf-8") for e in events)
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
                self.wfile.flush()

        return Handler
