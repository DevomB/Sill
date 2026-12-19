"""Cheaper Inference: the OpenAI-compatible chat-completions provider Sill uses.

The bearer key lives in ``~/.config/cheaper-inference/key`` (mode 600). It is read once
when this module's client is constructed and is never included in a result, detail
string, repr or log line. The module makes no subprocess calls and never invokes a CLI.
"""

from __future__ import annotations

import dataclasses
import http.client
import json
import os
import re
import socket
import ssl
import stat
import time
from pathlib import Path
from urllib.parse import urlsplit

BASE_URL = "https://api.cheaperinference.com/v1"
KEY_PATH = "~/.config/cheaper-inference/key"
PROVIDER = "cheaper"

# The model chain for phase 3: a cheap capable primary, then a distinct family as
# fallback when the primary is unavailable, signed out, or at its plan limit.
MODELS = (
    ("primary", "beam-contributor"),
    ("fallback", "glyph-cluster"),
)

# Outcomes. Only MISSING, SIGNED_OUT and PLAN_LIMIT move work to the next model.
OK = "ok"
MISSING = "missing"
SIGNED_OUT = "signed_out"
PLAN_LIMIT = "plan_limit"
ERROR = "error"
TIMEOUT = "timeout"
INVALID = "invalid_output"
FALLBACK_TRIGGERS = frozenset((MISSING, SIGNED_OUT, PLAN_LIMIT))

MAX_KEY_BYTES = 4096
MAX_INPUT_BYTES = 60_000
MAX_OUTPUT_BYTES = 500_000
DEFAULT_TIMEOUT = 120.0
STATUS_TIMEOUT = 15.0

_LOOPBACK = frozenset(("127.0.0.1", "localhost", "::1"))
_QUOTA = re.compile(
    r"insufficient[_ ]quota|quota|usage limit|plan limit|billing|out of (?:extra )?usage|credit",
    re.IGNORECASE,
)
_MISSING_KEY = "the key file is missing"
_BAD_KEY = "the key file is not usable"


@dataclasses.dataclass
class Result:
    """One model attempt. `detail` never carries source text or credentials."""

    outcome: str
    model: str = ""
    data: object = None
    detail: str = ""
    seconds: float = 0.0
    input_bytes: int = 0
    reported_model: str = ""
    http_status: int | None = None


def load_key(path: str | os.PathLike[str] = KEY_PATH) -> tuple[str | None, str, str]:
    """Read the bearer key once. Returns (key, outcome, detail)."""
    location = Path(os.path.expanduser(str(path)))
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(location, flags)
    except FileNotFoundError:
        return None, MISSING, _MISSING_KEY
    except OSError:
        return None, MISSING, _BAD_KEY
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            return None, MISSING, _BAD_KEY
        if info.st_uid != os.getuid():
            return None, MISSING, _BAD_KEY
        if stat.S_IMODE(info.st_mode) != 0o600:
            return None, MISSING, _BAD_KEY
        if info.st_size > MAX_KEY_BYTES:
            return None, MISSING, _BAD_KEY
        raw = os.read(fd, MAX_KEY_BYTES + 1)
    except OSError:
        return None, MISSING, _BAD_KEY
    finally:
        os.close(fd)
    try:
        key = raw.decode("utf-8").strip()
    except UnicodeDecodeError:
        return None, MISSING, _BAD_KEY
    if not key or len(key) > MAX_KEY_BYTES or any(c.isspace() or ord(c) < 0x20 or ord(c) == 0x7F for c in key):
        return None, MISSING, _BAD_KEY
    return key, OK, ""


def _endpoint(base_url: str, suffix: str) -> tuple[str, str, int | None, str]:
    parts = urlsplit(base_url)
    if parts.scheme not in ("https", "http") or not parts.hostname or parts.username or parts.password:
        raise ValueError("base URL must be http(s) without credentials")
    if parts.scheme == "http" and parts.hostname not in _LOOPBACK:
        raise ValueError("the bearer key is only sent over https or loopback http")
    if parts.query or parts.fragment:
        raise ValueError("base URL must not carry a query or fragment")
    path = parts.path.rstrip("/") + suffix
    return parts.scheme, parts.hostname, parts.port, path


def _same_value(value: object, expected: object) -> bool:
    """JSON Schema equality: boolean is not a number and numbers compare by value."""
    if type(value) is bool or type(expected) is bool:
        return type(value) is type(expected) and value == expected
    if type(value) in (int, float) and type(expected) in (int, float):
        return value == expected
    return type(value) is type(expected) and value == expected

def _is_type(value: object, name: str) -> bool:
    if name == "object":
        return isinstance(value, dict)
    if name == "array":
        return isinstance(value, list)
    if name == "string":
        return isinstance(value, str)
    if name == "integer":
        return type(value) is int
    if name == "number":
        return type(value) in (int, float)
    if name == "boolean":
        return type(value) is bool
    if name == "null":
        return value is None
    return False


def _resolve(root: object, ref: str):
    if not ref.startswith("#/"):
        return None
    node = root
    for piece in ref[2:].split("/"):
        piece = piece.replace("~1", "/").replace("~0", "~")
        if not isinstance(node, dict) or piece not in node:
            return None
        node = node[piece]
    return node


def _check(value: object, schema: object, path: str, root: object, errors: list[str]) -> None:
    if isinstance(schema, bool):
        if not schema:
            errors.append(path)
        return
    if not isinstance(schema, dict):
        errors.append(path)
        return
    ref = schema.get("$ref")
    if isinstance(ref, str):
        target = _resolve(root, ref)
        if target is None:
            errors.append(path)
        else:
            _check(value, target, path, root, errors)
        return
    for branch in schema.get("allOf", []):
        _check(value, branch, path, root, errors)
    if "anyOf" in schema:
        if not any(not _errors(value, branch, root) for branch in schema["anyOf"]):
            errors.append(path)
    if "oneOf" in schema:
        if sum(1 for branch in schema["oneOf"] if not _errors(value, branch, root)) != 1:
            errors.append(path)
    kind = schema.get("type")
    if kind is not None:
        kinds = kind if isinstance(kind, list) else [kind]
        if not any(_is_type(value, item) for item in kinds):
            errors.append(path)
            return
    if "const" in schema and not _same_value(value, schema["const"]):
        errors.append(path)
    if "enum" in schema and not any(_same_value(value, option) for option in schema["enum"]):
        errors.append(path)
    if isinstance(value, dict):
        properties = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
        for name in schema.get("required", []):
            if name not in value:
                errors.append(f"{path}.{name}")
        for name, item in value.items():
            if name in properties:
                _check(item, properties[name], f"{path}.{name}", root, errors)
            elif schema.get("additionalProperties") is False:
                errors.append(f"{path}.{name}")
            elif isinstance(schema.get("additionalProperties"), dict):
                _check(item, schema["additionalProperties"], f"{path}.{name}", root, errors)
    if isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            errors.append(path)
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            errors.append(path)
        item_schema = schema.get("items")
        if isinstance(item_schema, dict):
            for index, item in enumerate(value):
                _check(item, item_schema, f"{path}[{index}]", root, errors)
    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            errors.append(path)
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            errors.append(path)
        pattern = schema.get("pattern")
        if isinstance(pattern, str):
            try:
                if re.search(pattern, value) is None:
                    errors.append(path)
            except re.error:
                errors.append(path)
    if type(value) in (int, float):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append(path)
        if "maximum" in schema and value > schema["maximum"]:
            errors.append(path)


def _errors(value: object, schema: object, root: object) -> list[str]:
    found: list[str] = []
    _check(value, schema, "$", root, found)
    return found


_REPORTED = re.compile(r"^[A-Za-z0-9._:/-]{1,80}$")

def _reported_model(reported: str, asked: str) -> str:
    """Only a contract-shaped model identifier may be recorded as the writer."""
    return reported if _REPORTED.fullmatch(reported) else asked

def validate(value: object, schema: object) -> list[str]:
    """Schema paths (never values) where `value` does not match `schema`."""
    return _errors(value, schema, schema)


def _schema_instruction(schema: object) -> str:
    text = json.dumps(schema, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    return (
        "Return only one JSON value matching this JSON Schema, with no prose and no code fence:\n"
        + text
    )


def _content_of(response: object) -> str | None:
    if not isinstance(response, dict):
        return None
    choices = response.get("choices")
    if not isinstance(choices, list) or not choices:
        return None
    first = choices[0]
    if not isinstance(first, dict):
        return None
    message = first.get("message")
    if not isinstance(message, dict):
        return None
    content = message.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for part in content:
            if isinstance(part, dict) and part.get("type") in (None, "text", "output_text"):
                text = part.get("text")
                if isinstance(text, str):
                    parts.append(text)
        return "".join(parts)
    return None


def _parse_json_content(content: str):
    text = content.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if len(lines) >= 2 and lines[-1].strip() == "```":
            text = "\n".join(lines[1:-1]).strip()
    return json.loads(text, parse_constant=lambda name: (_ for _ in ()).throw(ValueError(name)))

def request_body(model: str, system: str, user: str, schema: object) -> bytes | None:
    """The exact bounded chat-completions body for one request, or None if unencodable."""
    if not isinstance(model, str) or not model:
        return None
    system_text = system.rstrip() + "\n\n" + _schema_instruction(schema)
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_text},
            {"role": "user", "content": user},
        ],
        "response_format": {"type": "json_object"},
        "stream": False,
    }
    try:
        return json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
    except (TypeError, ValueError):
        return None

def request_size(model: str, system: str, user: str, schema: object) -> int | None:
    body = request_body(model, system, user, schema)
    return None if body is None else len(body)


class Inference:
    """A bounded client for the Cheaper Inference chat-completions endpoint."""

    def __init__(
        self,
        base_url: str = BASE_URL,
        key_path: str | os.PathLike[str] = KEY_PATH,
        timeout: float = DEFAULT_TIMEOUT,
        max_input_bytes: int = MAX_INPUT_BYTES,
        max_output_bytes: int = MAX_OUTPUT_BYTES,
    ) -> None:
        _endpoint(base_url, "")
        self.base_url = base_url.rstrip("/")
        self.timeout = float(timeout)
        self.max_input_bytes = int(max_input_bytes)
        self.max_output_bytes = int(max_output_bytes)
        key, state, detail = load_key(key_path)
        self._key = key
        self._key_state = state
        self._key_detail = detail

    def __repr__(self) -> str:
        return f"Inference(base_url={self.base_url!r}, key_state={self.key_state!r})"


    @property
    def key_state(self) -> str:
        return self._key_state

    def _connection(self, scheme: str, host: str, port: int | None, timeout: float):
        if scheme == "https":
            return http.client.HTTPSConnection(
                host, port, timeout=timeout, context=ssl.create_default_context()
            )
        return http.client.HTTPConnection(host, port, timeout=timeout)

    def _request(
        self,
        method: str,
        suffix: str,
        payload: bytes | None,
        timeout: float,
    ) -> tuple[int, bytes]:
        scheme, host, port, path = _endpoint(self.base_url, suffix)
        connection = self._connection(scheme, host, port, timeout)
        headers = {
            "Authorization": "Bearer " + (self._key or ""),
            "Accept": "application/json",
            "User-Agent": "sill/1",
        }
        if payload is not None:
            headers["Content-Type"] = "application/json"
        try:
            connection.request(method, path, body=payload, headers=headers)
            response = connection.getresponse()
            body = response.read(self.max_output_bytes + 1)
            if len(body) > self.max_output_bytes:
                raise ValueError("response is over its bound")
            return response.status, body
        finally:
            connection.close()

    def check(self, timeout: float | None = None) -> tuple[str, str]:
        """Check the key and endpoint without making a model call (GET /models)."""
        if self._key is None:
            return self._key_state, self._key_detail
        try:
            status, body = self._request("GET", "/models", None, timeout or STATUS_TIMEOUT)
        except (socket.timeout, TimeoutError):
            return TIMEOUT, "the endpoint did not answer in time"
        except (OSError, http.client.HTTPException, ssl.SSLError, ValueError):
            return ERROR, "the endpoint could not be reached"
        if status == 200:
            return OK, ""
        return self._classify_failure(status, body)

    @staticmethod
    def _classify_failure(status: int, body: bytes) -> tuple[str, str]:
        if status in (401, 403):
            return SIGNED_OUT, f"the endpoint refused the key (HTTP {status})"
        text = body.decode("utf-8", "replace")
        if status == 402:
            return PLAN_LIMIT, "the endpoint reports the plan limit (HTTP 402)"
        if status == 429 and _QUOTA.search(text):
            return PLAN_LIMIT, "the endpoint reports the plan limit (HTTP 429)"
        return ERROR, f"the endpoint answered HTTP {status}"

    def complete(
        self,
        model: str,
        system: str,
        user: str,
        schema: object,
        timeout: float | None = None,
    ) -> Result:
        """Make one bounded chat-completions attempt and validate its JSON output."""
        started = time.monotonic()
        if not isinstance(model, str) or not model:
            return Result(ERROR, model="", detail="no model was named")
        body = request_body(model, system, user, schema)
        if body is None:
            return Result(ERROR, model=model, detail="the request could not be encoded")
        input_bytes = len(body)
        if input_bytes > self.max_input_bytes:
            return Result(
                ERROR, model=model, detail="the request is over its input bound",
                seconds=time.monotonic() - started, input_bytes=input_bytes,
            )
        if self._key is None:
            return Result(
                self._key_state, model=model, detail=self._key_detail,
                seconds=time.monotonic() - started, input_bytes=input_bytes,
            )
        try:
            status, raw = self._request("POST", "/chat/completions", body, timeout or self.timeout)
        except (socket.timeout, TimeoutError):
            return Result(
                TIMEOUT, model=model, detail="the endpoint did not answer in time",
                seconds=time.monotonic() - started, input_bytes=input_bytes,
            )
        except (OSError, http.client.HTTPException, ssl.SSLError, ValueError):
            return Result(
                ERROR, model=model, detail="the endpoint could not be reached",
                seconds=time.monotonic() - started, input_bytes=input_bytes,
            )
        seconds = time.monotonic() - started
        if status != 200:
            outcome, detail = self._classify_failure(status, raw)
            return Result(
                outcome, model=model, detail=detail, seconds=seconds,
                input_bytes=input_bytes, http_status=status,
            )
        try:
            response = json.loads(
                raw.decode("utf-8"),
                parse_constant=lambda name: (_ for _ in ()).throw(ValueError(name)),
            )
        except (UnicodeDecodeError, ValueError):
            return Result(
                INVALID, model=model, detail="the endpoint returned invalid JSON",
                seconds=seconds, input_bytes=input_bytes, http_status=status,
            )
        content = _content_of(response)
        if content is None:
            return Result(
                INVALID, model=model, detail="the answer had no message content",
                seconds=seconds, input_bytes=input_bytes, http_status=status,
            )
        try:
            data = _parse_json_content(content)
        except (ValueError, RecursionError):
            return Result(
                INVALID, model=model, detail="the message content was not JSON",
                seconds=seconds, input_bytes=input_bytes, http_status=status,
            )
        if validate(data, schema):
            return Result(
                INVALID, model=model, detail="the output did not match the schema",
                seconds=seconds, input_bytes=input_bytes, http_status=status,
            )
        reported = response.get("model") if isinstance(response, dict) else None
        if not isinstance(reported, str) or not reported:
            reported = model
        reported = _reported_model(reported, model)
        return Result(
            OK, model=model, data=data, seconds=seconds, input_bytes=input_bytes,
            reported_model=reported, http_status=status,
        )

    def ping(self, model: str | None = None, timeout: float = 30.0) -> Result:
        """One tiny schema-validated completion, for the approved live endpoint test."""
        chosen = model or MODELS[0][1]
        schema = {
            "type": "object",
            "additionalProperties": False,
            "required": ["ok"],
            "properties": {"ok": {"type": "boolean"}},
        }
        return self.complete(
            chosen,
            "Reply only with the JSON object {\"ok\":true}.",
            "ping",
            schema,
            timeout=timeout,
        )
