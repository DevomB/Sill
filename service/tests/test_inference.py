"""Tests for the Cheaper Inference adapter against a local OpenAI-compatible server."""

from __future__ import annotations

import json
import os
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from sill import inference


SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["ok", "answer"],
    "properties": {
        "ok": {"type": "boolean"},
        "answer": {"type": "string", "maxLength": 20},
    },
}


class _Server:
    """A loopback HTTP server that records requests and replies from a callback."""

    def __init__(self, reply):
        self.requests: list[tuple[str, str, dict, bytes]] = []
        self.reply = reply
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _handle(self, method: str) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                body = self.rfile.read(length) if length else b""
                outer.requests.append((method, self.path, dict(self.headers), body))
                answer = outer.reply(method, self.path, body)
                status, payload = answer[0], answer[1]
                raw = payload if isinstance(payload, bytes) else json.dumps(payload).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                try:
                    self.wfile.write(raw)
                except BrokenPipeError:
                    pass

            def do_GET(self):
                self._handle("GET")

            def do_POST(self):
                self._handle("POST")

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(
            target=self.httpd.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
        )
        self.thread.start()

    @property
    def base_url(self) -> str:
        host, port = self.httpd.server_address[:2]
        return f"http://{host}:{port}/v1"

    def close(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=2)


def _ok_reply(content: str, reported: str = "reported-model"):
    response = {
        "id": "chatcmpl-1",
        "model": reported,
        "choices": [{"index": 0, "message": {"role": "assistant", "content": content}}],
    }
    return lambda method, path, body: (200, response)


class InferenceTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)
        self.key_path = self.dir / "key"
        self.key = "sk-test-secret-0123456789"
        self._write_key(self.key, 0o600)
        self.servers: list[_Server] = []

    def _write_key(self, text: str, mode: int) -> None:
        self.key_path.write_text(text, encoding="utf-8")
        os.chmod(self.key_path, mode)

    def _serve(self, reply) -> _Server:
        server = _Server(reply)
        self.addCleanup(server.close)
        self.servers.append(server)
        return server

    def _client(self, server: _Server | None = None, **kwargs) -> inference.Inference:
        base = server.base_url if server is not None else "http://127.0.0.1:9/v1"
        kwargs.setdefault("key_path", self.key_path)
        kwargs.setdefault("timeout", 5.0)
        return inference.Inference(base, **kwargs)

    # --- chain and key handling -------------------------------------------------

    def test_chain_and_fallback_triggers(self):
        roles = dict(inference.MODELS)
        self.assertEqual(roles["primary"], "ci/deepseek-v4.1-flash-1214")
        self.assertEqual(roles["fallback"], "ci/gemini-3.8-flash")
        self.assertEqual(set(roles), {"primary", "fallback"})
        self.assertFalse(hasattr(inference.Result("ok"), "provider"))
        self.assertEqual(inference.FALLBACK_TRIGGERS, {"missing", "signed_out", "plan_limit"})
        for outcome in (inference.ERROR, inference.TIMEOUT, inference.INVALID):
            self.assertNotIn(outcome, inference.FALLBACK_TRIGGERS)

    def test_missing_key_file_makes_no_request(self):
        server = self._serve(_ok_reply('{"ok":true,"answer":"yes"}'))
        client = inference.Inference(server.base_url, key_path=self.dir / "absent")
        result = client.complete("ci/deepseek-v4.1-flash-1214", "sys", "user", SCHEMA)
        self.assertEqual(result.outcome, inference.MISSING)
        self.assertEqual(server.requests, [])
        self.assertEqual(client.check(), (inference.MISSING, result.detail))

    def test_wrong_key_permissions_are_refused(self):
        self._write_key(self.key, 0o644)
        server = self._serve(_ok_reply('{"ok":true,"answer":"yes"}'))
        client = inference.Inference(server.base_url, key_path=self.key_path)
        result = client.complete("ci/deepseek-v4.1-flash-1214", "sys", "user", SCHEMA)
        self.assertEqual(result.outcome, inference.MISSING)
        self.assertEqual(server.requests, [])

    def test_empty_or_whitespace_key_is_missing(self):
        self._write_key(" \n\t", 0o600)
        client = inference.Inference("http://127.0.0.1:9/v1", key_path=self.key_path)
        result = client.complete("ci/deepseek-v4.1-flash-1214", "sys", "user", SCHEMA)
        self.assertEqual(result.outcome, inference.MISSING)

    def test_key_is_read_once_and_never_shown(self):
        server = self._serve(_ok_reply('{"ok":true,"answer":"yes"}'))
        client = inference.Inference(server.base_url, key_path=self.key_path)
        self._write_key("sk-replaced-after-startup", 0o600)
        result = client.complete("ci/deepseek-v4.1-flash-1214", "sys", "user", SCHEMA)
        self.assertEqual(result.outcome, inference.OK)
        self.assertEqual(server.requests[0][2]["Authorization"], "Bearer " + self.key)
        self.assertNotIn(self.key, repr(client))
        self.assertNotIn(self.key, repr(result))
        self.assertNotIn(self.key, result.detail)

    # --- chat-completions wire and validation --------------------------------

    def test_successful_completion_and_schema_request(self):
        server = self._serve(_ok_reply('{"ok":true,"answer":"done"}', reported="deepseek-reported"))
        client = self._client(server)
        result = client.complete("ci/deepseek-v4.1-flash-1214", "system prompt", "source text", SCHEMA)
        self.assertEqual(result.outcome, inference.OK)
        self.assertEqual(result.data, {"ok": True, "answer": "done"})
        self.assertEqual(result.reported_model, "deepseek-reported")
        self.assertEqual(result.http_status, 200)
        self.assertGreater(result.input_bytes, 0)
        self.assertGreaterEqual(result.seconds, 0)
        method, path, headers, body = server.requests[0]
        self.assertEqual(method, "POST")
        self.assertEqual(path, "/v1/chat/completions")
        self.assertEqual(headers["Authorization"], "Bearer " + self.key)
        self.assertIn("application/json", headers["Content-Type"])
        sent = json.loads(body)
        self.assertEqual(sent["model"], "ci/deepseek-v4.1-flash-1214")
        self.assertEqual(sent["response_format"], {"type": "json_object"})
        self.assertFalse(sent["stream"])
        self.assertEqual(sent["messages"][0]["role"], "system")
        self.assertIn("Return only one JSON value", sent["messages"][0]["content"])
        self.assertEqual(sent["messages"][1], {"role": "user", "content": "source text"})

    def test_reported_model_falls_back_to_asked_model(self):
        response = {
            "choices": [{"message": {"role": "assistant", "content": '{"ok":true,"answer":"x"}'}}],
        }
        server = self._serve(lambda method, path, body: (200, response))
        result = self._client(server).complete("ci/gemini-3.8-flash", "s", "u", SCHEMA)
        self.assertEqual(result.outcome, inference.OK)
        self.assertEqual(result.reported_model, "ci/gemini-3.8-flash")

    def test_fenced_json_is_accepted(self):
        content = "```json\n{\"ok\":true,\"answer\":\"x\"}\n```"
        server = self._serve(_ok_reply(content))
        result = self._client(server).complete("ci/deepseek-v4.1-flash-1214", "s", "u", SCHEMA)
        self.assertEqual(result.outcome, inference.OK)

    def test_schema_violation_is_invalid_output_not_fallback(self):
        server = self._serve(_ok_reply('{"ok":true,"answer":"way too long for the schema","extra":1}'))
        result = self._client(server).complete("ci/deepseek-v4.1-flash-1214", "s", "u", SCHEMA)
        self.assertEqual(result.outcome, inference.INVALID)
        self.assertIsNone(result.data)

    def test_non_json_content_is_invalid_output(self):
        server = self._serve(_ok_reply("not json at all"))
        result = self._client(server).complete("ci/deepseek-v4.1-flash-1214", "s", "u", SCHEMA)
        self.assertEqual(result.outcome, inference.INVALID)

    def test_missing_message_content_is_invalid_output(self):
        server = self._serve(lambda method, path, body: (200, {"choices": []}))
        result = self._client(server).complete("ci/deepseek-v4.1-flash-1214", "s", "u", SCHEMA)
        self.assertEqual(result.outcome, inference.INVALID)

    # --- failure classification and bounds -----------------------------------

    def test_http_failures_classify_as_specified(self):
        cases = [
            (401, {"error": "unauthorized"}, inference.SIGNED_OUT),
            (403, {"error": "forbidden"}, inference.SIGNED_OUT),
            (402, {"error": "payment required"}, inference.PLAN_LIMIT),
            (429, {"error": {"code": "insufficient_quota"}}, inference.PLAN_LIMIT),
            (429, {"error": {"code": "usage limit reached"}}, inference.PLAN_LIMIT),
            (429, {"error": {"code": "rate_limit_exceeded"}}, inference.ERROR),
            (500, {"error": "server fault"}, inference.ERROR),
        ]
        for status, payload, expected in cases:
            with self.subTest(status=status, payload=payload):
                server = self._serve(lambda method, path, body, s=status, p=payload: (s, p))
                result = self._client(server).complete("ci/deepseek-v4.1-flash-1214", "s", "u", SCHEMA)
                self.assertEqual(result.outcome, expected)
                self.assertEqual(result.http_status, status)
                self.assertIsNone(result.data)

    def test_timeout_is_timeout_not_fallback(self):
        def slow(method, path, body):
            time.sleep(0.5)
            return 200, {}

        server = self._serve(slow)
        client = self._client(server, timeout=0.05)
        result = client.complete("ci/deepseek-v4.1-flash-1214", "s", "u", SCHEMA)
        self.assertEqual(result.outcome, inference.TIMEOUT)
        self.assertNotIn(result.outcome, inference.FALLBACK_TRIGGERS)

    def test_oversize_input_is_refused_before_launch(self):
        server = self._serve(_ok_reply('{"ok":true,"answer":"x"}'))
        client = self._client(server, max_input_bytes=50)
        result = client.complete("ci/deepseek-v4.1-flash-1214", "s", "u" * 200, SCHEMA)
        self.assertEqual(result.outcome, inference.ERROR)
        self.assertEqual(server.requests, [])

    def test_oversize_response_is_refused(self):
        huge = ("{" + "\"x\":\"" + "a" * 5000 + "\"}").encode("utf-8")
        server = self._serve(lambda method, path, body: (200, huge))
        client = self._client(server, max_output_bytes=1000)
        result = client.complete("ci/deepseek-v4.1-flash-1214", "s", "u", SCHEMA)
        self.assertEqual(result.outcome, inference.ERROR)

    def test_unreachable_endpoint_is_error(self):
        client = inference.Inference("http://127.0.0.1:9/v1", key_path=self.key_path, timeout=0.2)
        result = client.complete("ci/deepseek-v4.1-flash-1214", "s", "u", SCHEMA)
        self.assertIn(result.outcome, (inference.ERROR, inference.TIMEOUT))

    # --- check and URL safety ------------------------------------------------

    def test_check_uses_get_models_without_model_call(self):
        server = self._serve(lambda method, path, body: (200, {"data": []}))
        client = self._client(server)
        self.assertEqual(client.check(), (inference.OK, ""))
        method, path, headers, _ = server.requests[0]
        self.assertEqual((method, path), ("GET", "/v1/models"))
        self.assertEqual(headers["Authorization"], "Bearer " + self.key)

    def test_check_classifies_endpoint_failures(self):
        for status, expected in ((401, inference.SIGNED_OUT), (402, inference.PLAN_LIMIT), (500, inference.ERROR)):
            with self.subTest(status=status):
                server = self._serve(lambda method, path, body, s=status: (s, {}))
                outcome, _ = self._client(server).check()
                self.assertEqual(outcome, expected)

    def test_check_timeout_is_timeout(self):
        def slow(method, path, body):
            time.sleep(0.5)
            return 200, {}

        server = self._serve(slow)
        client = self._client(server, timeout=0.05)
        self.assertEqual(client.check(timeout=0.05)[0], inference.TIMEOUT)

    def test_base_url_must_not_leak_bearer_over_plaintext(self):
        with self.assertRaises(ValueError):
            inference.Inference("http://example.com/v1", key_path=self.key_path)
        with self.assertRaises(ValueError):
            inference.Inference("https://user:pass@example.com/v1", key_path=self.key_path)
        with self.assertRaises(ValueError):
            inference.Inference("ftp://example.com/v1", key_path=self.key_path)

    def test_trailing_slash_base_url(self):
        server = self._serve(lambda method, path, body: (200, {"choices": [{"message": {"content": '{"ok":true,"answer":"x"}'}}]}))
        client = inference.Inference(server.base_url + "/", key_path=self.key_path)
        result = client.complete("ci/deepseek-v4.1-flash-1214", "s", "u", SCHEMA)
        self.assertEqual(result.outcome, inference.OK)
        self.assertEqual(server.requests[0][1], "/v1/chat/completions")

    # --- schema validator ----------------------------------------------------

    def test_validate_reports_paths_not_values(self):
        schema = {
            "$defs": {"answer": {"type": "string", "maxLength": 3}},
            "type": "object",
            "additionalProperties": False,
            "required": ["a"],
            "properties": {
                "a": {"$ref": "#/$defs/answer"},
                "b": {"anyOf": [{"type": "integer"}, {"type": "null"}]},
            },
        }
        self.assertEqual(inference.validate({"a": "abc", "b": None}, schema), [])
        errors = inference.validate({"a": "abcd", "b": "x", "c": 1}, schema)
        self.assertIn("$.a", errors)
        self.assertIn("$.b", errors)
        self.assertIn("$.c", errors)
        self.assertFalse(any("abcd" in error for error in errors))

    def test_validate_const_and_enum_compare_type_and_value(self):
        schema = {
            "type": "object",
            "properties": {
                "one": {"const": 1},
                "choice": {"enum": ["yes", 2]},
                "flag": {"const": True},
            },
        }
        self.assertEqual(inference.validate({"one": 1, "choice": "yes", "flag": True}, schema), [])
        errors = inference.validate({"one": True, "choice": False, "flag": 1}, schema)
        self.assertEqual(errors, ["$.one", "$.choice", "$.flag"])

    def test_ping_is_one_small_completion(self):
        server = self._serve(_ok_reply('{"ok":true}'))
        result = self._client(server).ping()
        self.assertEqual(result.outcome, inference.OK)
        self.assertEqual(result.data, {"ok": True})
        self.assertEqual(result.model, "ci/deepseek-v4.1-flash-1214")


if __name__ == "__main__":
    unittest.main()
