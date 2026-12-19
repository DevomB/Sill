"""Phase-5 authorized bounded live model sample: at most one request per model in the chain.

Run only after the model owner reports ready and the user has given the go-ahead:

    PYTHONPATH=service python3 service/spike/live_sample.py --out report/phase-5/live-sample.json

Sequence (fixed): `beam-contributor` (primary) then `glyph-cluster` (fallback), one
`Inference.ping` call each, which is a tiny schema-validated completion
(`{"ok": true}`). The bearer key is read at runtime from
``~/.config/cheaper-inference/key`` by `sill.inference.load_key` (mode 600, owned by
the user, never copied, printed or logged). If the key file is missing or not usable
the script reports the blocker and exits without making any request.

Recorded per request: model, outcome, latency (seconds), input bytes, reported_model,
http status and detail (a fixed message, never source text or the key). Nothing else.
Exit status: 0 when both requests returned an outcome, 1 when the key is missing or a
request could not run, 2 on a bad invocation.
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
KEY_PATH = "~/.config/cheaper-inference/key"

def _key_brief(path: str) -> dict:
    """Describe the key file without revealing its contents."""
    location = Path(os.path.expanduser(path))
    try:
        info = os.stat(location)
    except OSError:
        return {"exists": False}
    return {
        "exists": True,
        "regular": location.is_file(),
        "mode": oct(info.st_mode & 0o777),
        "owner_matches": info.st_uid == os.getuid(),
    }

def run(out: str | None, timeout: float = 30.0, dry: bool = False) -> int:
    client = inference.Inference()
    brief = {"key": _key_brief(KEY_PATH), "key_state": client.key_state}
    if client.key_state != inference.OK:
        record = {"blocked": True, "reason": "key " + client.key_state,
                  "key_state": client.key_state, "key": brief["key"], "requests": []}
        return _write(record, out, 1)
    if dry:
        record = {"blocked": True, "reason": "dry run; no request sent",
                  "key_state": client.key_state, "requests": []}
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
    record = {"blocked": False, "key_state": client.key_state,
              "total_s": round(time.monotonic() - started, 3), "requests": requests}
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
    parser.add_argument("--timeout", type=float, default=30.0, help="seconds per request")
    parser.add_argument("--dry", action="store_true", help="check the key and stop; no request")
    args = parser.parse_args(argv)
    if args.timeout <= 0:
        return 2
    return run(args.out, timeout=args.timeout, dry=args.dry)

if __name__ == "__main__":
    raise SystemExit(main())
