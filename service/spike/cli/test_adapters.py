"""Adapter and ledger rules checked against the fake CLI. No live model request is made.

Run: python3 -m unittest -v test_adapters   (from service/spike/cli)
"""
from __future__ import annotations

import json
import os
import stat
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import adapters as A
from ledger import Ledger

HERE = Path(__file__).resolve().parent
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["headline", "summary", "context"],
          "properties": {"headline": {"type": "string", "maxLength": 200},
                         "summary": {"type": "string", "maxLength": 1200},
                         "context": {"type": "array", "maxItems": 2, "items": {"type": "string"}}}}


def process_alive(pid: int) -> bool:
    try:
        with open(f"/proc/{pid}/stat") as fh:
            return fh.read().split(")")[-1].split()[0] != "Z"
    except OSError:
        return False


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.bin = self.dir / "bin"
        self.bin.mkdir()
        for name in ("claude", "codex"):
            link = self.bin / name
            link.write_text(f"#!/bin/sh\nexec python3 {HERE / 'fake_cli.py'} \"$@\"\n")
            link.chmod(link.stat().st_mode | stat.S_IEXEC)
        self.log = self.dir / "calls.jsonl"
        self.claude = A.ClaudeAdapter(str(self.bin / "claude"))
        self.codex = A.CodexAdapter(str(self.bin / "codex"))

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def run_mode(self, adapter: A.Adapter, mode: str, **kw) -> A.Result:
        return A.run_job(adapter, "Fixture prompt.", SCHEMA,
                         env_extra={"FAKE_MODE": mode, "FAKE_LOG": str(self.log), **kw.pop("env", {})}, **kw)

    def ledger(self, *args, **kw) -> Ledger:
        led = Ledger(*args, **kw)
        self.addCleanup(led.close)
        return led

    def calls(self) -> list[dict]:
        return [json.loads(l) for l in self.log.read_text().splitlines()] if self.log.exists() else []


class Outcomes(Base):
    def test_each_outcome_for_both_adapters(self) -> None:
        expected = {"ok": A.OK, "signed_out": A.SIGNED_OUT, "plan_limit": A.PLAN_LIMIT, "error": A.ERROR,
                    "garbage": A.INVALID, "wrong_shape": A.INVALID, "too_long": A.INVALID}
        for adapter in (self.claude, self.codex):
            for mode, want in expected.items():
                with self.subTest(provider=adapter.provider, mode=mode):
                    r = self.run_mode(adapter, mode)
                    self.assertEqual(r.outcome, want)
                    self.assertEqual(r.data is not None, want == A.OK)

    def test_signed_out_text_the_real_clis_printed(self) -> None:
        claude = '{"type":"result","subtype":"success","is_error":true,"terminal_reason":"api_error",' \
                 '"result":"Not logged in · Please run /login"}'
        codex = "ERROR: unexpected status 401 Unauthorized: Missing bearer or basic authentication in header"
        for text in (claude, codex):
            self.assertEqual(A.classify(1, text, None), A.SIGNED_OUT)

    def test_missing_binary(self) -> None:
        r = A.run_job(A.ClaudeAdapter(str(self.bin / "absent")), "x", SCHEMA)
        self.assertEqual(r.outcome, A.MISSING)

    def test_only_three_outcomes_trigger_fallback(self) -> None:
        self.assertEqual(A.FALLBACK_TRIGGERS, {A.MISSING, A.SIGNED_OUT, A.PLAN_LIMIT})
        self.assertNotIn(self.run_mode(self.claude, "error").outcome, A.FALLBACK_TRIGGERS)

    def test_oversized_input_is_refused_before_launch(self) -> None:
        r = A.run_job(self.claude, "x" * (A.MAX_INPUT_BYTES + 1), SCHEMA,
                      env_extra={"FAKE_LOG": str(self.log)})
        self.assertEqual(r.outcome, A.ERROR)
        self.assertEqual(self.calls(), [])

    def test_status_command_costs_no_job(self) -> None:
        out = {"FAKE_MODE": "status_signed_out", "FAKE_LOG": str(self.log)}
        self.assertEqual(self.claude.signed_in(out), A.SIGNED_OUT)
        self.assertEqual(self.codex.signed_in(out), A.SIGNED_OUT)
        self.assertEqual(self.claude.signed_in({"FAKE_LOG": str(self.log)}), A.OK)
        self.assertEqual(A.ClaudeAdapter(str(self.bin / "absent")).signed_in(), A.MISSING)
        self.assertEqual(self.calls(), [])           # a status check never reaches the job path


class Isolation(Base):
    def test_claude_job_has_no_tools_hooks_or_mcp(self) -> None:
        self.run_mode(self.claude, "ok")
        argv = self.calls()[0]["argv"]
        self.assertEqual(argv[argv.index("--tools") + 1], "")
        self.assertIn("--strict-mcp-config", argv)
        self.assertEqual(json.loads(argv[argv.index("--mcp-config") + 1]), {"mcpServers": {}})
        self.assertIn("--safe-mode", argv)
        self.assertIn("--no-session-persistence", argv)
        self.assertEqual(argv[argv.index("--permission-prompts") + 1], "none")
        self.assertEqual(argv[argv.index("--model") + 1], "sonnet")
        for banned in ("--dangerously-skip-permissions", "--allow-dangerously-skip-permissions", "--add-dir"):
            self.assertNotIn(banned, argv)

    def test_codex_job_is_read_only_ephemeral_and_ignores_user_config(self) -> None:
        self.run_mode(self.codex, "ok")
        argv = self.calls()[0]["argv"]
        self.assertEqual(argv[argv.index("--sandbox") + 1], "read-only")
        self.assertEqual(argv[argv.index("--model") + 1], "gpt-6.1-terra")
        for flag in ("--ephemeral", "--ignore-user-config", "--ignore-rules", "--output-schema"):
            self.assertIn(flag, argv)
        disabled = {argv[i + 1] for i, a in enumerate(argv) if a == "--disable"}
        self.assertLessEqual({"hooks", "plugins", "shell_tool", "unified_exec"}, disabled)
        for banned in ("--search", "--dangerously-bypass-approvals-and-sandbox", "--trust", "--add-dir"):
            self.assertNotIn(banned, argv)

    def test_child_environment_drops_keys_and_parent_session(self) -> None:
        leak = {"ANTHROPIC_API_KEY": "k", "OPENAI_API_KEY": "k", "CLAUDE_CODE_SESSION_ID": "s", "CLAUDECODE": "1"}
        os.environ.update(leak)
        try:
            self.run_mode(self.claude, "ok")
        finally:
            for k in leak:
                os.environ.pop(k, None)
        env = self.calls()[0]["env"]
        for k in leak:
            self.assertNotIn(k, env)
        self.assertIn("HOME", env)

    def test_job_runs_in_an_empty_directory_that_is_removed(self) -> None:
        self.run_mode(self.codex, "ok")
        argv = self.calls()[0]["argv"]
        workdir = Path(argv[argv.index("--cd") + 1])
        self.assertFalse(workdir.exists())
        self.assertNotIn(str(Path.home()), str(workdir))


class Bounds(Base):
    def test_timeout_stops_the_whole_process_tree(self) -> None:
        pidfile = self.dir / "pids"
        t0 = time.monotonic()
        r = self.run_mode(self.claude, "hang", timeout=1.5, env={"FAKE_PIDFILE": str(pidfile)})
        self.assertEqual(r.outcome, A.TIMEOUT)
        self.assertLess(time.monotonic() - t0, 8)
        time.sleep(0.2)
        for pid in map(int, pidfile.read_text().split()):
            self.assertFalse(process_alive(pid), f"process {pid} outlived the job")


class LedgerRules(Base):
    def test_attempts_are_counted_before_launch_and_failures_stay_counted(self) -> None:
        led = self.ledger(self.dir / "ledger.sqlite3", limit=16)
        for mode in ("ok", "error", "garbage"):
            call = led.reserve("claude", "article", 100)
            self.assertIsNotNone(call)
            self.assertEqual(led.used()["total"], len(self.calls()) + 1)   # counted, not yet launched
            r = self.run_mode(self.claude, mode)
            led.finish(call, r.outcome, r.seconds)
        self.assertEqual(led.used(), {"claude": 3, "total": 3})

    def test_limit_spans_both_providers_and_blocks_the_launch(self) -> None:
        led = self.ledger(self.dir / "ledger.sqlite3", limit=3)
        self.assertIsNotNone(led.reserve("claude", "article", 1))
        self.assertIsNotNone(led.reserve("codex", "article", 1))
        self.assertIsNotNone(led.reserve("claude", "article", 1))
        self.assertIsNone(led.reserve("codex", "article", 1))
        self.assertEqual(led.used(), {"claude": 2, "codex": 1, "total": 3})

    def test_count_resets_on_the_local_day_and_survives_reopen(self) -> None:
        now = [datetime(2026, 11, 15, 23, 59, tzinfo=timezone(timedelta(hours=-8)))]
        path = self.dir / "ledger.sqlite3"
        led = Ledger(path, limit=1, clock=lambda: now[0])
        self.assertIsNotNone(led.reserve("claude", "article", 1))
        self.assertIsNone(led.reserve("claude", "article", 1))
        led.close()
        led = self.ledger(path, limit=1, clock=lambda: now[0])
        self.assertIsNone(led.reserve("claude", "article", 1))       # same day after a restart
        now[0] += timedelta(minutes=2)                               # local midnight has passed
        self.assertIsNotNone(led.reserve("claude", "article", 1))

    def test_concurrent_reservations_never_exceed_the_limit(self) -> None:
        path = self.dir / "ledger.sqlite3"
        Ledger(path, limit=16).close()
        granted: list[int] = []

        def worker() -> None:
            led = Ledger(path, limit=16)
            for _ in range(10):
                if led.reserve("claude", "article", 1) is not None:
                    granted.append(1)
            led.close()

        threads = [threading.Thread(target=worker) for _ in range(8)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(len(granted), 16)
        self.assertEqual(self.ledger(path, limit=16).used()["total"], 16)


if __name__ == "__main__":
    unittest.main()
