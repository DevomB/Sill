"""Phase-5 authorized bounded live model sample: at most one request per r14 model.

Nothing runs by default. A live request happens only with an explicit ``--live`` flag
AND after the model owner reports ready and the user has given the go-ahead:

    PYTHONPATH=service python3 service/spike/live_sample.py --live --out report/phase-5/live-sample.json

Without ``--live`` the script checks the key file and exits without any network call.
The key is read at runtime from ``~/.config/cheaper-inference/key`` (or
``--key-path``) by ``sill.inference.load_key``; the path override is resolved before
``Inference`` is constructed so no default argument can bypass it. The key is never
printed, copied, committed or logged. If the key file is missing, not a regular file,
not owned by the user or has group/other permission bits, the script reports the
blocker and exits 1 without making any request.

Sequence with ``--live`` (fixed): ``beam-contributor`` (primary) then ``glyph-cluster``
(fallback), one tiny schema-validated completion each (``{"ok": true}``) through
``Inference.ping``. Recorded per request: role, model, outcome, latency_s,
input_bytes, reported_model, http_status and detail (a fixed message). Nothing else.

Exit status: 0 when the live run made both requests (or the key check passed in check
mode), 1 when the key is unavailable or the run was refused/missing, 2 on bad input.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

SERVICE = Path(__file__).resolve().parents[1]
if str(SERVICE) not in sys.path:
    sys.path.insert(0, str(SERVICE))

from sill import inference  # noqa: E402

ROLES = (("primary", "beam-contributor"), ("fallback", "glyph-cluster"))
DEFAULT_KEY_PATH = "~/.config/cheaper-inference/key"

def _key_brief(path: str) -> dict:
    """Describe the key file without revealing its contents."""
    location = Path(os.path.expanduser(path))
    try:
        info = os.stat(location)
    except OSError:
        return {"exists": False}
    mode = info.st_mode & 0o777
    return {
        "exists": True,
        "regular": location.is_file(),
        "mode": oct(mode),
        "owner_matches": info.st_uid == os.getuid(),
        "private": (mode & 0o077) == 0,
    }

def _key_usable(brief: dict) -> bool:
    return bool(brief.get("exists") and brief.get("regular")
                and brief.get("owner_matches") and brief.get("private"))

def _client(key_path: str | None, timeout: float):
    """Construct Inference with the resolved key path passed explicitly, never via defaults."""
    path = os.path.expanduser(key_path) if key_path else os.path.expanduser(DEFAULT_KEY_PATH)
    return inference.Inference(key_path=path, timeout=timeout)

def run(out: str | None, *, key_path: str | None = None, timeout: float = 30.0,
        live: bool = False) -> int:
    brief = _key_brief(key_path or DEFAULT_KEY_PATH)
    if not live:
        record = {"live": False, "requests": [], "key": brief,
                  "reason": "dry check only; pass --live to send the two requests"}
        return _write(record, out, 0)
    if not _key_usable(brief):
        record = {"live": True, "blocked": True, "reason": "key missing or not private regular owner file",
                  "key_state": inference.MISSING if not brief.get("exists") else inference.INVALID,
                  "key": brief, "requests": []}
        return _write(record, out, 1)
    client = _client(key_path, timeout)
    if client.key_state != inference.OK:
        record = {"live": True, "blocked": True, "reason": "key " + client.key_state,
                  "key_state": client.key_state, "key": brief, "requests": []}
        return _write(record, out, 1)
    requests = []
    started = time.monotonic()
    for role, model in ROLES:
        result = client.ping(model, timeout=timeout)
        requests.append({
            "role": role,
            "model": model,
            "outcome": result.outcome,
            "latency_s": round(result.seconds, 3),
            "input_bytes": result.input_bytes,
            "reported_model": result.reported_model,
            "http_status": result.http_status,
            "detail": result.detail,
        })
    record = {"live": True, "blocked": False, "key_state": client.key_state,
              "key": brief, "total_s": round(time.monotonic() - started, 3), "requests": requests}
    _write(record, out, 0)
    return 0

def _write(record: dict, out: str | None, code: int) -> int:
    text = json.dumps(record, indent=1, ensure_ascii=False)
    if out:
        path = Path(out)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text + "\n")
    print(text)
    return code

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", default=None, help="write the record JSON here (optional)")
    parser.add_argument("--key-path", default=None, help="override the key path (tests only)")
    parser.add_argument("--timeout", type=float, default=30.0, help="seconds per request")
    parser.add_argument("--live", action="store_true",
                        help="send the two authorized live requests (default: check only, no network)")
    args = parser.parse_args(argv)
    if args.timeout <= 0:
        return 2
    return run(args.out, key_path=args.key_path, timeout=args.timeout, live=args.live)

if __name__ == "__main__":
    raise SystemExit(main())
