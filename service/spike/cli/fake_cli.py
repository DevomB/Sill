#!/usr/bin/env python3
"""Stand-in for the claude and codex binaries in tests. Behaviour comes from FAKE_MODE.

It reads the prompt from stdin like the real CLIs and writes what the adapter
expects from each one. It never contacts anything.
"""
import json
import os
import subprocess
import sys
import time

mode = os.environ.get("FAKE_MODE", "ok")
argv = sys.argv[1:]
is_codex = bool(argv) and argv[0] == "exec"
if argv[:2] in (["auth", "status"], ["login", "status"]):
    sys.exit(1 if mode in ("signed_out", "status_signed_out") else 0)
prompt = sys.stdin.read()
log = os.environ.get("FAKE_LOG")
if log:
    with open(log, "a") as fh:
        fh.write(json.dumps({"codex": is_codex, "argv": argv, "prompt_bytes": len(prompt.encode()),
                             "env": sorted(os.environ)}) + "\n")
good = {"headline": "Fixture rewritten headline", "summary": "Fixture summary.", "context": ["One.", "Two."]}


def emit(doc):
    if is_codex:
        out = argv[argv.index("--output-last-message") + 1]
        with open(out, "w") as fh:
            json.dump(doc, fh)
        print(json.dumps({"type": "turn.completed"}))
    else:
        print(json.dumps({"type": "result", "subtype": "success", "is_error": False,
                          "result": json.dumps(doc), "structured_output": doc}))


if mode == "ok":
    emit(good)
elif mode == "signed_out":
    if is_codex:
        print("Not logged in. Run `codex login`.", file=sys.stderr)
    else:
        print(json.dumps({"type": "result", "is_error": True, "result": "OAuth token has expired. Please run /login"}))
    sys.exit(1)
elif mode == "plan_limit":
    if is_codex:
        print("You've hit your usage limit. Try again later.", file=sys.stderr)
    else:
        print(json.dumps({"type": "result", "is_error": True, "result": "You've hit your limit"}))
    sys.exit(1)
elif mode == "error":
    print("upstream connection reset", file=sys.stderr)
    sys.exit(1)
elif mode == "garbage":
    print("this is not JSON")
elif mode == "wrong_shape":
    emit({"headline": 7, "extra": "x"})
elif mode == "too_long":
    emit(dict(good, headline="x" * 5000))
elif mode == "hang":
    # Leave a grandchild behind as a real CLI might, then never answer.
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"])
    pidfile = os.environ.get("FAKE_PIDFILE")
    if pidfile:
        with open(pidfile, "w") as fh:
            fh.write(f"{os.getpid()} {child.pid}")
    time.sleep(600)
