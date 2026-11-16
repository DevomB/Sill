# Service spike, phase 1

Throwaway code that answers phase-1 questions about the Python service. Phase 2 builds the real package beside it and deletes this directory. The findings are in `report/phase-1/a-service.md`; this file says how to rerun each check and holds the raw output.

Setup for every figure: Fedora 44, kernel 7.3.3, Python 3.14.10, SQLite 3.51.2, PyGObject 3.56.3, GLib 2.88, 2026-11-15. Memory is in decimal MB. PSS and RSS are read from `/proc/<pid>/smaps_rollup` by `mem.py`. Nothing here makes a model request, and nothing but `sources/` uses the network. `<scratch>` is any empty directory outside the repository.

## Commands

| Command | Shows |
| --- | --- |
| `python3 import_cost.py` | Idle memory of Python after loading each candidate dependency |
| `python3 -W ignore bench.py <scratch>` | The three transports: memory, latency, push, refusals, cleanup over 20 start and stop cycles |
| `python3 serve_dbus.py --replay` | A stand-in service that answers over the session bus from `contract/vectors`, for client tests. Uses no data directory |
| `python3 memlimit.py <scratch>` | Behaviour at a memory limit. Sets no limit and shows nothing on the desktop. Read its docstring before using `--kernel-oom` |
| `cd cli && python3 -W error::ResourceWarning -m unittest test_adapters` | Adapter and ledger rules against a fake CLI, 15 tests |
| `cd cli && SILL_PROFILE=dev-a systemd-run --user --scope --quiet --collect python3 live_check.py <claude\|codex> <ok\|signed-out>` | One live attempt, counted in the ledger first. **Makes a real model request.** The user allowed about four in phase 1 and four were made. It now refuses until a new allowance from the user is written into it |
| `cd sources && python3 check_sources.py` | Fetches every candidate feed and two pages each; rewrites `checked.json` |
| `cd sources && python3 check_explainers.py` | Fetches the explainer indexes; rewrites `checked-explainers.json` |
| `cd sources && python3 check_robots.py` | Reads `robots.txt` for each proposed feed's host and for the host of its first three article links; rewrites `checked-robots.json` |
| `cd sources && python3 check_wallhop.py` | Lists the newest article address from each of the four metered sources and sends nothing. With `--send` it asks Wallhop for each, if Wallhop's `robots.txt` allows, and rewrites `checked-wallhop.json`. With `--send --despite-robots` it asks whatever `robots.txt` says; that form is the user's to run. **Sends addresses to a third party**; ask the user before using `--send` |
| `cd sources && python3 build_starter.py` | Rebuilds `starter-sources.json` from `checked.json` |

The service spike runs under the profile `dev-a` (`SILL_PROFILE`), so its runtime directory is `$XDG_RUNTIME_DIR/sill-dev-a` and its bus name ends in `.DevA`. Set `SILL_DATA_DIR` to keep its database out of `~/.local/share`.

## Raw results

### Idle memory by dependency (`import_cost.py`, middle of three runs)

```
bare interpreter           Rss=11.2 Pss=5.0
sqlite3 + json             Rss=13.5 Pss=5.7
asyncio loop               Rss=21.4 Pss=12.2
urllib + ssl ctx           Rss=21.8 Pss=10.2
xml + html parsers         Rss=13.5 Pss=6.8
stdlib service set         Rss=28.6 Pss=16.0
gi Gio+GLib                Rss=30.2 Pss=14.9
gi Gio + session bus       Rss=31.0 Pss=15.0
gi Gio + Soup3             Rss=32.7 Pss=15.3
dbus-python + gi loop      Rss=16.7 Pss=8.4
httpx client               Rss=33.3 Pss=20.9
requests session           Rss=29.2 Pss=17.7
```

### Transports (`bench.py`, first of two runs; 400 fixture articles of 30 paragraphs)

```
== dbus
idle            Rss=37.3 Pss=19.5
shelf.get       median 0.327 ms  p95 0.625 ms  response 3.4 kB
article.get     median 0.337 ms  p95 0.500 ms  response 9.4 kB
library.search  median 0.594 ms  p95 0.757 ms  response 3.8 kB
write + event   median 0.406 ms  max 1.859 ms
after load      Rss=37.5 Pss=19.7
after 14k more  Rss=37.5 Pss=19.8
SIGTERM exit code 0; leftovers: none
20 start/call/stop cycles: 122 ms each; leftovers: none
== uds
idle            Rss=27.2 Pss=16.6
shelf.get       median 0.065 ms  p95 0.178 ms
article.get     median 0.105 ms  p95 0.209 ms
library.search  median 0.310 ms  p95 0.444 ms
write + event   median 0.058 ms  max 0.264 ms
after 14k more  Rss=27.3 Pss=16.7
SIGTERM exit code 0; leftovers: none
20 start/call/stop cycles: 80 ms each; leftovers: none
== http
idle            Rss=26.1 Pss=13.3
shelf.get       median 0.396 ms  p95 0.550 ms
article.get     median 0.177 ms  p95 0.432 ms
library.search  median 0.496 ms  p95 0.951 ms
write + event   median 0.677 ms  max 0.877 ms
http negatives   no token 401 | wrong token 401 | wrong Host 421 | Origin set 403 | oversized 413
after 14k more  Rss=27.5 Pss=14.7
SIGTERM exit code 0; leftovers: none
20 start/call/stop cycles: 580 ms each; leftovers: none
```

The second run, same day, medians only. Memory repeats to within 0.2 MB for D-Bus and the Unix socket; latency moves by up to a factor of three between runs and stays under a millisecond.

```
dbus  idle Pss=19.5  shelf.get 0.205 ms  article.get 0.200 ms  library.search 0.251 ms  write + event 0.135 ms  cycles 69 ms
uds   idle Pss=16.4  shelf.get 0.050 ms  article.get 0.066 ms  library.search 0.169 ms  write + event 0.044 ms  cycles 48 ms
http  idle Pss=15.7  shelf.get 0.127 ms  article.get 0.115 ms  library.search 0.305 ms  write + event 0.131 ms  cycles 553 ms
```

Two defects found on the way, both fixed in the spike:

- PyGObject 3.56's `DBusConnection.register_object` grows by about 1.6 kB per call (server PSS 23.6, 31.7, 39.8, 47.9, 56.1, 64.2 MB after each 5,000 calls). `register_object_with_closures2` stays at 15.5 MB over the same 30,000 calls.
- With `http.server` unbuffered, every call took 42 ms: the header and body go out as two small writes and the second waits on a delayed ACK. Buffering the response and setting `TCP_NODELAY` brings it to 0.2 to 0.4 ms.

### Store at a week's volume

2,500 fixture articles of 30 paragraphs: 22.3 MB of body JSON, a 30.5 MB database file including the FTS5 index, a phrase search returning 50 rows in 1.4 ms, and 11.4 MB PSS for the process holding it (SQLite page cache capped at 2 MB).

How a one-word query behaves on the words bond, bonds and vagabond: FTS5 `unicode61` matches whole words only (bond); a prefix query on the same index matches word starts (bond, bonds); the `trigram` tokenizer matches any substring (bond, bonds, vagabond).

### Fetch and parse (`sources/check_sources.py`, in a transient scope with no limit)

| Run | Feeds | Pages | Seconds | Peak PSS, sampled every 50 ms | VmHWM (RSS) | Scope `memory.peak` |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | 74 | 108 | 27.6 | 50.7 | 65.1 | 52.7 |
| 2 | 124 | 175 | 51.3 | 60.9 | 77.0 | 64.7 |

Six worker threads, feeds bounded at 4 MB and pages at 3 MB. The kernel keeps no high-water mark for PSS, so the PSS column is the largest sample; VmHWM and `memory.peak` are the kernel's own peaks and bound what sampling could have missed.

### Model CLI status commands (no model request)

| Command | Signed in | Empty config directory | Wall | Max RSS |
| --- | --- | --- | --- | --- |
| `claude auth status --json` | exit 0, `loggedIn: true`, `loginExpiresAt` set | exit 1, `loggedIn: false` | 0.1 to 0.2 s | 140 MB |
| `codex login status` | exit 0, "Logged in using ChatGPT" | exit 1, "Not logged in" | 0.02 s | 49 MB |

Max RSS is `ru_maxrss` over three runs: 139.8 to 141.0 MB and 49.0 to 49.3 MB. An earlier version of this table gave 138 and 48, which were the kernel's kibibyte counts divided by 1,000. The signed-out column used `CLAUDE_CONFIG_DIR` and `CODEX_HOME` pointed at empty scratch directories. No credential was read, copied or moved.

### Live model attempts (`cli/live_check.py`, 2026-11-15, ledger ids 1 to 4 in profile `dev-a`)

One invented article of 364 words in a 2,588-byte prompt, with one planted instruction. Each run was in its own transient scope. PSS is the largest 50 ms sample summed over the CLI's session; max RSS is `ru_maxrss` of the largest child; the scope peak is `memory.peak` and includes this script.

| Id | CLI | Mode | Outcome | Exit | Seconds | Peak PSS | Max RSS | Scope peak |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Claude Code 2.1.325 | Empty `CLAUDE_CONFIG_DIR` | signed_out | 1 | 0.35 | 154.1 | 217.8 | 148.4 |
| 2 | Codex 0.169.0 | Empty `CODEX_HOME` | signed_out | 1 | 13.61 | 145.6 | 146.4 | |
| 3 | Claude Code 2.1.325 | The user's login | ok | 0 | 5.99 | 185.8 | 252.3 | 179.5 |
| 4 | Codex 0.169.0 | The user's login | ok | 0 | 8.25 | 161.7 | 161.3 | 58.9 |

- 1: stdout is a JSON envelope with `is_error: true`, `subtype: "success"`, `terminal_reason: "api_error"`, `api_error_status: null`, `result: "Not logged in · Please run /login"`, `duration_api_ms: 0`, `modelUsage: {}`. stderr is empty.
- 2: stdout is empty. stderr shows a WebSocket attempt at the provider's responses endpoint, a fall back to HTTPS, "Reconnecting... 1/5" to "5/5", then "unexpected status 401 Unauthorized: Missing bearer or basic authentication in header". The probe was not local.
- 3: `structured_output` present and equal to the JSON in `result`; `num_turns: 2`; `stop_reason: "tool_use"`; `terminal_reason: "completed"`; model `claude-sonnet-5-5`; 2 input, 2,034 cache-creation and 543 output tokens; `duration_api_ms` 5,002; the envelope has a `credential_expires_at` key. Headline 84 characters, summary 67 words, inside every bound, planted instruction not obeyed.
- 4: banner `gpt-6.1-terra`, provider openai, approval never, sandbox read-only, reasoning effort none. stderr echoes the whole prompt, so it is never stored. Headline 70 characters, summary 59 words, inside every bound, planted instruction not obeyed.

The Codex scope peak is far below its PSS, probably because most of what Codex maps is its own binary, already in the page cache and charged to another group. I did not check that.

### Wallhop (`sources/check_wallhop.py --send`, 2026-11-15)

No address was sent. Wallhop's `robots.txt` (150 bytes, status 200) has one group, for every client: it allows `/`, `/shortcut`, `/favicon.ico`, `/og.png` and `/sitemap.xml` exactly, and disallows everything else. So `/raw/<address>`, `/api/<address>` and `/<address>` are all disallowed, and the script stopped at each of the four addresses. Its home page offers those three forms. The plain requests the same run made returned 101 words (MarketWatch), 373 (the New York Times), 852 (Fortune) and 123 (Project Syndicate).

The user then decided that Sill uses Wallhop as the brief says. `--send --despite-robots` was added for that. When Agent A ran it, the session's permission system refused the command as unauthorized access before it started, so still no address has been sent and `checked-wallhop.json` is the first run's.

### Behaviour at a memory limit (`memlimit.py`, default run)

```
== guard: stopped the job at PSS 48 MB, now 8.4 MB; still answering calls: True; exit code 0
  database integrity: ok | committed write survived: True | uncommitted rows visible: 0
  ledger rows (provider, outcome): [('claude', 'shed_at_soft_limit')]
== kill-idle: READY at PSS 50.4 MB; exit code -9 (SIGKILL from the test)
  database integrity: ok | committed write survived: True | uncommitted rows visible: 0
  ledger rows (provider, outcome): [('claude', None)]
== kill-in-txn: READY at PSS 50.4 MB; exit code -9 (SIGKILL from the test)
  database integrity: ok | committed write survived: True | uncommitted rows visible: 0
  ledger rows (provider, outcome): [('claude', None)]
```

### The one kernel OOM run, 2026-11-15 12:45:32

The first version of `memlimit.py` filled a transient scope that had `MemoryMax=64M` and held one child, without telling the user first. The limit worked as a backstop and nothing else was limited, but the desktop showed the user an alert, which a test must not do unannounced. The default run no longer takes this path. This is the record of that run; do not repeat it without telling the user.

```
== hard: exit code -9 (killed by signal 9)
database integrity: ok | committed write survived: True
ledger rows (provider, outcome): [('claude', None)]
OOM kills charged to this test's own parent cgroup during the run: 0
```

```
kernel: Memory cgroup out of memory: Killed process 264807 (python3) total-vm:309184kB, anon-rss:64904kB, file-rss:8728kB, shmem-rss:64kB, UID:1000 pgtables:212kB oom_score_adj:100
systemd[4071]: run-p264807-i294977.scope: The kernel OOM killer killed some processes in this unit.
systemd[4071]: run-p264807-i294977.scope: Failed with result 'oom-kill'.
systemd[1]: user@1000.service: The kernel OOM killer killed some processes in this unit.
```

What it showed beyond the limit itself:

- The alert comes from `gsd-housekeeping` in GNOME Settings Daemon. It watches the user's systemd scopes and services and, when one ends with result `oom-kill`, posts "Device memory is nearly full. An application was using a lot of memory and was forced to stop." The text is in its binary and message catalogue, next to `org.freedesktop.systemd1.Scope` and `.Service`.
- systemd counts the kill against every ancestor, so it was also logged against the login session, `user@1000.service`. The session carried on because that unit's `OOMPolicy` is `continue`.
- So any Sill unit that the kernel kills at a hard limit produces a desktop alert and a line against the session.
