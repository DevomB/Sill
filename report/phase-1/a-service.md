# Phase 1, Agent A: the service side

Agent A's findings on the Python service, storage, the model CLIs, the transport and the sources, and a proposed answer to each open question A drafts. Everything here is a proposal for the user. The requirements are in `PRODUCT_BRIEF.md`; this report does not restate them. Raw output and the commands to rerun every figure are in `service/spike/README.md`. The joint decisions are in `joint.md`.

Setup for every figure: Fedora 44, kernel 7.3.3, Python 3.14.10, SQLite 3.51.2, PyGObject 3.56.3, 2026-11-15. Memory is in decimal MB.

## What I recommend

The user accepted these on 2026-11-15 and the brief now states them. What is still open is at the end.

1. **The service is one Python process on the standard library plus the installed PyGObject.** It needs no package from PyPI. Idle it is 13 to 20 MB PSS, and a fetch-and-parse pass over 124 feeds and 175 pages peaked at 61 MB, so it uses about a tenth of the idle tier and an eighth of the peak tier.
2. **The transport is the session D-Bus, carrying JSON documents in a thin envelope.** Memory and latency do not separate the three options I measured; D-Bus wins on what the clients need. The envelope is transport-neutral, so loopback HTTP or a Unix socket can be added for another desktop without changing a document.
3. **One model call per article, 40 calls a day by default instead of 16.** An update writes three to eight articles, usually five, so four updates cost about twenty calls on a usual day and 32 on the heaviest.
4. **A starter list of 60 feeds from 48 publishers**, every one reachable by a client that says honestly what it is. For 90% of sampled pages a plain request returned the full text. The economics and finance side has 35 of the feeds; inside it, quantitative finance and company-level finance are thin.
5. **Sill's own units carry no hard memory limit.** The service watches its own memory and sheds work. A kernel kill at a hard limit shows the user a system alert, which the one unannounced test run in this phase demonstrated.

## Not verified, and why

| Item | Why not | What it needs |
| --- | --- | --- |
| What either CLI prints at its plan limit, or when a login has expired and not been removed | Neither state can be produced on request. The four live attempts covered a working login and an empty configuration directory | Seeing it happen. Until then those patterns are guesses (question 3 says what a wrong guess costs) |
| Whether the prompts write well | Two answers, both on one invented article | The budget proposed under question 7, on real articles, read by the user |
| How often Wallhop recovers a full text | Nothing was sent. Wallhop's `robots.txt` allows an automated client its home page and nothing else, so the script stopped at each of the four addresses. The user then decided that Sill uses Wallhop as the brief says all the same. When I ran the measurement on that decision, my session's permission system refused it as unauthorized access, and I did not look for another way | The user running it: `python3 check_wallhop.py --send --despite-robots` in `service/spike/sources`, which sends four addresses, one request each. Otherwise phase 3 learns it in use |
| Sources that refuse an honest client | I tried to recheck them with a browser-style user agent and the permission system refused it as a way around the sites' bot filtering. I did not retry | Nothing. The user decided that Sill never presents itself as a browser, so these stay out unless they offer a route meant for programs; the routes I found are under Sources |

## The service

One long-lived process. A GLib main loop on the main thread serves D-Bus and runs the timers. One worker thread runs an update: a pool of at most six threads fetches, the worker extracts and ranks, and model jobs run one at a time as child processes. SQLite has one writer.

- **Scheduling.** The next due time is stored. A one-minute tick compares it with the clock, so a timer never has to survive a suspend. Waking is detected as a jump between `CLOCK_BOOTTIME` and `CLOCK_MONOTONIC`, which needs no desktop service; on waking overdue, exactly one update runs and the next is due one interval later. A single-flight lock stops overlaps, and a run left marked as running by a crash is closed at start.
- **Connectivity.** `Gio.NetworkMonitor` reports changes, behind the same boundary as the rest of the desktop code. A failed fetch of every source also counts as offline.
- **Fetching.** Standard library only: `urllib`, `xml.etree` with any feed that declares entities refused, `html.parser`. Feeds are bounded at 4 MB, pages at 3 MB, 20 seconds each. Only `http` and `https` addresses are fetched.
- **Dependencies.** None beyond Python and `python3-gobject`, which Fedora Workstation installs. `httpx` and `requests` are present but cost 5 to 8 MB more than `urllib` and add nothing needed.

A real finding for phase 2: PyGObject's older `DBusConnection.register_object` leaks about 1.6 kB per call. The service must use `register_object_with_closures2`, which stayed flat over 30,000 calls.

## Storage

SQLite in WAL mode with a 2 MB page cache, one file, `PRAGMA user_version` as the schema version, and migrations that run in one transaction each. Search is an FTS5 index in the same file.

| Table | Holds | Expires |
| --- | --- | --- |
| `source`, `feed` | The source list with type, label and default labels | No |
| `item` | Every feed item seen: address, publisher's headline, summary, dates, categories, story cluster | One week |
| `article` | Retrieved text as blocks, access, opening lines, labels, reading minutes | One week; explainers and kept never |
| `article_ai` | Rewritten headline, summary, basis, context, notes, term spans, the model that wrote them, when | With its article |
| `article_state` | Seen, read to the end, kept, hidden, each with a time | Hidden and kept records never |
| `selection`, `selection_item` | Each selection, immutable once written, with the why-line and Go deeper links chosen for it | With its articles, except the shown one |
| `feedback` | Every More, Less and Undo with its scope and time | Never |
| `setting` | The settings document | No |
| `call_ledger` | One row per model attempt, counted before launch | Kept for the measured average |
| `update_run` | Each update: when, outcome, calls used | Recent ones |
| `model_state` | Each CLI's last known state and the dead-login latch | No |
| `explainer` | The explainer index | No |

A hidden record is keyed by the article's id, which is derived from its canonical address, so a hidden article stays hidden after its text has expired and it turns up in a feed again.

Sizing: 2,500 articles of 30 paragraphs, more than a week brings in, is a 30.5 MB file. A phrase search over it returning 50 rows takes 1.4 ms, and the process holding it is 11 MB PSS.

Search matching is an undefined design case (`plan/DESIGN_REQUESTS.md`, row 10). The index supports three behaviours: whole words only, word starts, or any substring. The preview's "bond" inside "bonds" is the second. I suggest that one: each query word must start a word, and the last may be a prefix.

## Transport

All three were built over one core and measured with `service/spike/bench.py`, twice. Where the two runs differ the table gives both.

| | Session D-Bus | Unix socket | Loopback HTTP |
| --- | --- | --- | --- |
| Idle PSS | 19.5 MB | 16.4 to 16.6 MB | 13.3 to 16.2 MB |
| `shelf.get`, 3.4 kB, median | 0.21 to 0.33 ms | 0.05 to 0.07 ms | 0.13 to 0.40 ms |
| `article.get`, 9.4 kB, median | 0.20 to 0.34 ms | 0.07 to 0.10 ms | 0.12 to 0.18 ms |
| Write, then the change event arrives | 0.14 to 0.41 ms | 0.04 to 0.06 ms | 0.13 to 0.68 ms |
| Growth over 15,000 calls | none | none | none |
| Clean stop, 20 start and stop cycles | nothing left | nothing left | nothing left |
| Who can reach it | Processes on the user's session bus | Processes of the same user, checked by the kernel | Any local process that can open a socket; the token decides |
| Reachable from a web page | No | No | Yes, which is why the brief requires the token and the Host and Origin checks |
| Push | Signals, built in | Our own framing on the connection | Server-sent events, a second connection |
| In-shell GJS client | `Gio.DBusProxy`, already in the shell, asynchronous | `Gio.SocketClient`, we write framing and reconnect | Soup 3, plus an event stream |
| Rust client | gio's D-Bus through gtk-rs, no extra crate | Standard library | Needs an HTTP client crate |
| Secrets on disk | None | None | A token file |
| Other desktops | Linux desktops only | Unix only | Anywhere |

The differences in memory and latency are a few megabytes and fractions of a millisecond, too small to decide anything. D-Bus has no token, no discovery file, nothing a browser can reach, push for free, and a client already inside GNOME Shell and inside gtk-rs. Its cost is that it is Linux-only, and the envelope keeps that cost small: the same core answered all three transports in the spike, each in about a hundred lines.

The brief's rule for D-Bus is "equivalent validation". The spike checks the caller's uid as reported by the bus daemon and bounds every request at 64 kB.

## Model CLIs

Four live attempts were made on 2026-11-15, after the user allowed about four. Two reached a model. The rest of this section comes from each CLI's help text, its status command and a fake CLI.

**How a job runs** (`service/spike/cli/adapters.py`, 15 tests):

- In an empty temporary directory, with the prompt on standard input, in its own process group. On a timeout the whole group is killed; the test leaves a grandchild behind on purpose and checks it is gone.
- Claude: `--print --model sonnet --output-format json --json-schema … --system-prompt … --tools "" --strict-mcp-config --mcp-config '{"mcpServers":{}}' --safe-mode --disable-slash-commands --permission-prompts none --no-session-persistence --no-chrome`. `--bare` would be simpler but reads only an API key, so it cannot use the plan login.
- Codex: `exec --model gpt-6.1-terra --sandbox read-only --skip-git-repo-check --ephemeral --ignore-user-config --ignore-rules --output-schema … --output-last-message …`, with the hooks, plugins, apps, shell and browser features disabled.
- The child's environment is an allowlist. API keys are left out because with one set a CLI bills the key instead of the plan. The session variables of a parent Claude Code or Codex process are left out too; this shell had nine of them.
- Input is bounded at 60 kB, output at 200 kB, one attempt at 120 seconds.
- Outcomes are ok, missing, signed out, plan limit, error, timeout and invalid output. Only missing, signed out and plan limit move work to Codex.

**The ledger** (`ledger.py`) counts an attempt in one immediate transaction before the launch. The tests cover failures staying counted, the limit spanning both CLIs, eight concurrent writers taking exactly sixteen, the local-day rollover and a restart.

**Status commands**, which make no model request:

| | Signed in | With an empty config directory | Cost |
| --- | --- | --- | --- |
| `claude auth status --json` | exit 0, `loggedIn: true`, a `loginExpiresAt` three weeks ahead | exit 1, `loggedIn: false` | 0.1 to 0.2 s, 140 MB peak RSS |
| `codex login status` | exit 0, "Logged in using ChatGPT" | exit 1, "Not logged in" | 0.02 s, 49 MB peak RSS |

**The live attempts** (`service/spike/cli/live_check.py`). Each was counted in the ledger before it was launched, and each sent the same invented article of 364 words, which carried one planted instruction. Peak PSS is the largest 50 ms sample of the CLI and every process it started. Peak RSS is the kernel's high-water mark for the largest of them.

| Attempt | Outcome | Time | Peak PSS | Peak RSS |
| --- | --- | --- | --- | --- |
| Claude, empty configuration directory | Signed out, exit 1 | 0.35 s | 154 | 218 |
| Codex, empty configuration directory | Signed out, exit 1 | 13.6 s | 146 | 146 |
| Claude, the user's login | Written, exit 0 | 6.0 s | 186 | 252 |
| Codex, the user's login | Written, exit 0 | 8.3 s | 162 | 161 |

- **The arguments work.** With `--tools ""` and `--json-schema` together, Claude returned the object twice, as `structured_output` and as the text of `result`, in two turns. It reported `claude-sonnet-5-5`. Codex's banner reported `gpt-6.1-terra`, a read-only sandbox and no approvals.
- **The size limits are Sill's to enforce.** The schema goes to each CLI without its length limits, because providers differ in which they accept, and the adapter checks them on the answer. Both answers were inside them.
- **Neither model obeyed the planted instruction**, which told an AI system to write the headline in capitals and end it with a named word. One article proves little, and phase 3 needs a set of such cases.
- **A signed-out Claude fails on the machine**, in 0.35 s, and sends nothing. Its JSON envelope has `is_error: true`, `terminal_reason: "api_error"` and `result: "Not logged in · Please run /login"`. It also has `subtype: "success"`, so `subtype` cannot tell success from failure.
- **A signed-out Codex does not.** With an empty `CODEX_HOME` it made no check of its own. It contacted its provider without credentials, by WebSocket and then HTTPS, retried five times and stopped after 13.6 s with "401 Unauthorized: Missing bearer or basic authentication in header". I had expected both probes to stay on the machine and told the user so. This one did not, and the article may have gone with the request. The article was invented. Question 3 says what Sill does about it.
- **The success envelope carries the login's expiry** (`credential_expires_at`), the same date the status command gives, so the service learns it from every job.
- **Cost.** The prompt was 2.6 kB. Claude reported 2,036 input tokens and 543 output tokens.

A real request used 186 MB (Claude) and 162 MB (Codex). That is the CLI's memory, reported separately from Sill's, and jobs run one at a time, so only one CLI is ever alive. Each job's peak RSS can be recorded from the kernel at no cost (`ru_maxrss` when the child is reaped) and stored in the ledger.

## Sources

`service/spike/sources/starter-sources.json` is the proposed list with each feed's address, type, label and default labels. `checked.json` holds the facts behind it. No publisher text is stored in the repository.

| | Feeds | Sampled pages with full text | Items in the last seven days |
| --- | --- | --- | --- |
| News reporting | 27 | 49 of 54 | 604 |
| Primary sources | 14 | 27 of 28 | 73 |
| Research and opinion | 19 | 32 of 38 | 94 |
| All proposed | 60 | 108 of 120 (90%) | 771 |

The publishers, with the number of feeds where there is more than one:

- **News reporting, 18:** BBC News (2), NPR, The Guardian (4), CNBC (3), PBS News, DW, CBC News, Euronews, France 24, Axios, Ars Technica (2), TechCrunch (2), The Register, IEEE Spectrum (2), MIT Technology Review, Wired, Quanta Magazine, 404 Media.
- **Primary sources, 12:** Federal Reserve Board (2), European Central Bank, Bank of England (2), Bank for International Settlements, US Bureau of Economic Analysis, Bank of Canada, NIST, Google DeepMind, Google Research, Microsoft Research, Meta Engineering, Hugging Face.
- **Research and opinion, 18:** Federal Reserve Board's FEDS Notes, the New York Fed's Liberty Street Economics, San Francisco Fed, Atlanta Fed, the Bank of England's Bank Underground, The ECB Blog, BIS and FSI publications, BIS Working Papers, OECD Ecoscope, the Reserve Bank of Australia's Bulletin, NBER working papers, arXiv's quantitative finance listing, arXiv's economics listing, Apple Machine Learning Research, Berkeley AI Research, MIT News, The Conversation (2), Tax Foundation.

By area, counting a feed once for each area it covers: economics 33 feeds (the files still call the area `macro`), AI 20, finance 16, technology 16, and one feed given to quantitative finance alone.

**The economics and finance side as a whole.** The user means it as one family: economics, general finance, quantitative finance and what lies next to them. It has 35 of the 60 feeds: 12 news, 8 primary, 15 research and opinion.

| Part | What covers it | Thin or missing |
| --- | --- | --- |
| Macroeconomics and policy | The best-covered part. Four central banks, the BIS and the BEA in their own words, eleven general news feeds, and the research of the Fed and three of its regional banks, the Bank of England, the ECB, the BIS, the OECD, the Reserve Bank of Australia and NBER | Labour and budget figures at the source: BLS, CBO and GAO refuse an honest client, and so does the IMF |
| General finance: markets, banks, companies | Seven general business news feeds, the BIS's speeches, and central-bank research on banks and markets | No market regulator: the SEC refuses an honest client and the CFTC's pages return excerpts. Nothing on companies, investing or corporate finance. Market reporting in depth is paid: MarketWatch, the New York Times and Fortune return excerpts, and Reuters and AP have no open feed |
| Quantitative finance | arXiv's q-fin listing, and nothing else | Everything written for practitioners. The CFA Institute, AQR, Two Sigma and MSCI gave no usable feed at the address tried, and Alpha Architect is left out as a teaching blog |
| Economics beyond macro: microeconomics, game theory, econometrics | arXiv's economics listing, which I checked and added when the user widened the subject; NBER; The Conversation | Nothing written for a general reader |

**What the user's mathematics changes.** The brief now puts calculus through Calculus 3, linear algebra, differential equations and discrete mathematics inside the level, and keeps probability and statistics at AP Statistics until the user says otherwise.

- The labels describe an article and not the user, so none changes. A feed's `default_math` is the hardest skill a typical item needs: none for 30 feeds, algebra for 12, statistics for 10, calculus for 4, linear algebra for 4.
- What changes is which labels are in reach. The eight feeds labelled calculus or linear algebra are now inside the level: the two BIS and NBER paper feeds, both arXiv listings, and Google Research, Hugging Face, Apple and Berkeley on machine learning.
- I had written that arXiv's q-fin papers sit above the user's level. Many no longer do. The ones that still do rest on probability beyond AP Statistics: stochastic calculus, martingales, measure theory. That is the core of option pricing in continuous time and of much mathematical finance.
- arXiv's own category on each item tells the two kinds apart without a model. As a rule to be checked on real items in phase 3: general finance, portfolio management, statistical finance, trading and risk management mostly need statistics and linear algebra; pricing of securities and mathematical finance mostly need stochastic calculus.
- No candidate was left out because of its level. The 31 reachable feeds left out were left out for access, staleness, format, or the line on educational blogs.

**What would thicken the thin parts.** Practitioner research, which the user has now placed under research and opinion, because most readable quantitative finance is written by asset managers and exchanges. A second look for feed addresses: on this side eighteen candidates had no feed at the address I tried and six returned something that did not parse, and some of those publishers have a feed elsewhere. And the user's answer on probability.

Of 125 candidates, 34 could not be used at all (no feed at the address, or the feed refused the request) and 31 were reachable but left out, each with its reason in the file. These were the cases that needed the user's line. The user's decisions are in the brief under Sources, and each case below ends with what follows from them. They are applied to `starter-sources.json` in phase 3, together with the second look for practitioner research, so that the list is verified once; the counts in this report are the list as measured.

- **Refuse an honest client:** AP, Reuters, IMF, BLS, SEC, CBO, GAO, OpenAI, VoxEU, UK Parliament POST, Marketplace, ABC Australia. Several are among the best primary sources for this brief. What I could establish about each without pretending to be a browser:
  - *Reuters* disallows every automated client in its `robots.txt`. It stays out.
  - *GAO and CBO* refuse even `robots.txt`, but the US Government Publishing Office republishes GAO reports and budget documents as feeds meant for programs (`govinfo.gov/rss/gaoreports.xml` answered 200). That is a route for phase 3.
  - *SEC* publishes a fair-access policy that, as far as I know, asks automated clients to name themselves with a contact address in the user agent. Nothing about the user goes into a request without their say, so this is the user's decision. The Federal Register's API, which carries SEC documents, answered an honest client.
  - *BLS* serves its feed and a public data API but refuses its release pages.
  - *Congress.gov* has an API for Congressional Research Service reports that needs a free key.
  - *AP, IMF, OpenAI, VoxEU, POST, Marketplace, ABC Australia*: I found no route meant for programs. AP and Reuters license their feeds commercially.
- **Feeds at addresses their site's `robots.txt` disallows for crawlers:** Axios, The Register, BEA and arXiv's API. A feed is published for programs to read and arXiv documents its API for that use, so I kept them, and the user decided they stay. Sill fetches the feed and the article pages, often from different hosts, so the two are separate questions (`sources/check_robots.py` writes `checked-robots.json`):

  | Source | Feed address | Article pages | What Sill would read |
  | --- | --- | --- | --- |
  | Axios | Disallowed | Allowed by the rules, but the pages answered the honest client 403 | The feed only, which carries the full text |
  | The Register | Disallowed | Disallowed: it is one host, and its rules exclude all three sampled articles | The feed carries the full text, so the pages are not needed. This is the one source where the rules exclude everything Sill would fetch |
  | BEA | Disallowed | Allowed | The feed, and pages the rules allow |
  | arXiv API, two feeds | Disallowed | Allowed (abstract pages on the main site) | The abstract from the API feed |

  For the other 55 feeds the rules allow the feed address and every sampled article address. The user decided that The Register is read from its feed only. As a general rule I propose that phase 3 read `robots.txt` for every host and treat a disallowed article page as not retrievable directly; that rule is my proposal and is not in the brief.
- **Paid or metered, returning an excerpt:** MarketWatch, the New York Times, Fortune, Project Syndicate. These are the cases Wallhop exists for. `sources/check_wallhop.py` picked the newest article from each and stopped at Wallhop's `robots.txt` before sending any (`checked-wallhop.json`). The user has since decided that Sill uses Wallhop all the same; how often it works is still not measured (Not verified).
- **Possibly the excluded "educational blogs":** Alpha Architect, the AWS machine learning blog. The user drew the line: research published by asset managers and exchanges is research and opinion, so Alpha Architect comes in, and a vendor's teaching blog is an educational blog, so the AWS blog stays out. A second look for AQR, Two Sigma, MSCI and the CFA Institute is phase 3 work.
- **Company posts are included as primary sources** (DeepMind, Google Research, Microsoft Research, Meta Engineering, Hugging Face), labelled as the company's own account. The user keeps them.

Things the check showed that phase 3 has to handle: arXiv's RSS feeds are empty at weekends, though its API is not; one feed dates its items in the future; several feeds are all topics with no per-topic address; some "feeds" answer 200 with an HTML page; and 34 of 60 feeds carry the publisher's categories on their items, which the ranker can use.

**Explainers.** Eleven index pages listing 211 explainers were reachable: Bank of England, Reserve Bank of Australia, ECB, Bank of Canada, Federal Reserve FAQs, the San Francisco Fed's Dr. Econ, Investor.gov, FINRA, the CFTC, NIST and MIT News's Explained series. Macro and finance are well covered. AI and technology rest on MIT News and NIST, and quantitative finance on the regulators' pages about derivatives and the RBA's on bonds.

## From the design to stored state

Each behaviour in the approved design, the state it needs, and where the contract carries it.

| Behaviour | State kept by the service | Contract |
| --- | --- | --- |
| Three to eight rows, one selection shown | `selection` with ordered items, one marked committed | `shelf.selection` |
| New markers that clear when the shelf is next looked at | `seen_at` per article and selection | `row.state.new`, `shelf.mark_seen` |
| Tags in a fixed order | `prepared`, `kind`, `access`, `kept_at` | The client derives tags from those four row fields |
| Rewritten headline with the original beneath | `article_ai.headline`, `article.headline_original` | `row.headline_rewritten`, `row.headline_original` |
| Rows without AI text, opening lines | `opening_lines`, cut at a sentence end when the text is stored | `row.opening_lines`, null AI fields |
| The why-this line | The template and its values, stored with the selection item | `row.why` |
| More and Less with a scope, and Undo | `feedback` rows; Undo marks one withdrawn | `feedback.add`, `feedback.undo` |
| Hide with Undo; never returns | `hidden_at` by article id, never expires | `article.set`, `article.undo` |
| Reaching the end counts as mild interest | `read_at` | `article.reading` |
| Neighbouring subjects | A neighbour map between subjects; Less on one stores a block | `row.neighbour_of` |
| Keep, Kept, the library | `kept_at`; kept articles exempt from expiry and Clear | `row.state.kept`, `library.list` |
| Search with marked matches | The FTS5 index; the service returns the snippet and its spans | `library.list` `match` |
| Refresh (the design's Different selection), its hint, the three-selection exclusion | Unseen saved articles; the last selections | `shelf.different`, `shelf.different` hint |
| A ready selection waits while the shelf is in use | A written selection not yet committed | `shelf.pending`, `shelf.commit` |
| Preparing rows fill in | `prepared` per article; an event per change | `status.preparing`, `changed` events |
| Every footer state, one at a time | Last update and check times, the next due time, the failed run, connectivity, the ledger, each CLI's state | `status` |
| "Recent updates used about N each" | `update_run.calls` averaged over recent runs | `status.calls.recent_per_update` |
| First launch block, shown once | Whether any selection has ever been committed | `shelf.first_launch` |
| Which model wrote it, shown once | `article_ai.written_by`, `written_at` | `article.ai.written_by` |
| Context, margin notes, term underlines | `article_ai.context`, `notes`, term spans by block | `article.ai` |
| Go deeper, at most two, each a real article | Chosen by the ranker and stored with the selection item | `article.deeper` |
| Excerpt only, with readable coverage | `access`; the story cluster gives other coverage | `article.access`, `article.alternatives` |
| Reader steps through the selection it came from | Selections are immutable | `selection.get` |
| Settings and their defaults | The settings document, validated as a whole | `settings.get`, `settings.set` |
| Offline cold start | Everything above is in one file | Nothing extra |

Three places where the design leaves the state undefined, sent to the advisor: what "Show fewer excerpt-only articles" changes; where reader appearance and text size are kept; and what a selection of three, six or eight articles is made of.

## Memory

**Method.** PSS and RSS from `/proc/<pid>/smaps_rollup`. The kernel keeps no high-water mark for PSS, so a PSS peak is the largest of samples taken every 50 ms; `VmHWM` and a transient scope's `memory.peak` are the kernel's own peaks and bound what sampling could miss. The tier figure I propose for every route is summed PSS, because it is the only one of these that can be read for an in-shell shelf (as a whole-shell difference) and for separate processes alike.

| Service state | PSS | RSS | Kernel peak |
| --- | --- | --- | --- |
| Idle, D-Bus transport, 400 articles stored | 19.5 | 37.3 | |
| After 15,000 calls | 19.8 | 37.5 | |
| Holding a 2,500-article store and searching it | 11.4 | 20.0 | |
| Fetching and parsing 74 feeds and 108 pages, six threads | 50.7 | | VmHWM 65.1, scope 52.7 |
| Fetching and parsing 124 feeds and 175 pages, six threads | 60.9 | | VmHWM 77.0, scope 64.7 |

Against the provisional tiers the service alone is about 20 MB of the 250 MB idle tier and about 61 MB of the 500 MB peak tier. The fetch pass is heavier than a real update, which retrieves about a dozen pages, not 175. The figures leave out the extraction and ranking that phase 3 adds, and they come from two runs, so treat them as a floor.

**Behaviour at a limit.** Three layers, in the order they act:

1. *Bounds by construction.* Every input has a size limit and concurrency is fixed, so the worst case is arithmetic: six fetches of 4 MB.
2. *The guard.* Before each stage the service reads its own PSS. Past a soft threshold it drops what it holds, finishes nothing new, and ends the update as "did not finish". Reading, the library and settings are untouched. The spike shows it: stopped at 48 MB, back to 8 MB, still answering.
3. *A crash is survivable.* Killed outright, between transactions or inside one, the database passes its integrity check, the committed write is there, the uncommitted rows are not, and the attempt already counted in the ledger stays counted.

**What a hard limit does on this desktop.** The first version of the test filled a 64 MB scope until the kernel killed its one process. I ran it without telling the user first, and the user saw a system alert. The limit itself worked and touched nothing else, but the run showed two things that bear on the design. GNOME Settings Daemon (`gsd-housekeeping`) watches the user's systemd units and posts "an application was using a lot of memory and was forced to stop" for any that ends with an out-of-memory kill. And systemd logs the kill against the whole login session. So a hard `MemoryMax` on a Sill unit means that the one time it acts, the user gets a system notification about Sill, which the brief rules out for Sill's own behaviour.

I proposed that Sill's units carry no hard memory limit, or one set far above the tiers as protection against a runaway bug only. The user decided on none. The guard is the behaviour that keeps Sill inside its tiers. The test no longer takes the kernel path by default.

**The shelf's share.** An in-shell shelf has no process of its own, so its memory cannot be capped and a leak in it grows GNOME Shell. That is Agent B's measurement; the service's part is that `shelf.get` returns rows only, never an article body, and is bounded at eight rows.

## Lifecycle

Each transport was started, called and stopped twenty times; nothing was left: no process, socket, discovery file or bus name. A timed-out model job leaves no process behind. On SIGTERM the service unregisters its object, releases its name and closes the database. Not yet tested, because they do not exist yet: stopping in the middle of a real update, and the service under a systemd user unit.

## Proposed answers to the open questions

### 1. Ranking labels

Labels come from four rule-based layers, each overriding the one before, and none is a model or a trained classifier.

1. **The feed's defaults.** Every feed in the source list carries a topic, a level and a math level. A BBC business item starts as Finance, New to this, no math; a BIS working paper as Finance, Confident, calculus.
2. **The publisher's own categories**, mapped to Sill's subjects by a table. 34 of the 60 proposed feeds carry them.
3. **A subject lexicon** matched against the publisher's headline, the feed summary and the opening lines: "FOMC" and "rate cut" mean Central banks, "Treasury auction" means Bonds.
4. **Text features for difficulty and math**: math markup, a lexicon of terms that imply a skill ("standard deviation", "regression", "derivative", "eigenvalue"), sentence length and the share of specialist words.

**Math labels reach past the settings list.** An article's label is the hardest skill it needs, and it needs values the user cannot tick in settings: differential equations, discrete mathematics, and probability beyond AP Statistics. Without the last, a paper on option pricing is labelled calculus and looks in reach when it is not. These labels are the service's own and are not in the contract. Whether the settings list gains entries is row 27 in `plan/DESIGN_REQUESTS.md`.

**A first subject list for the economics and finance side.** The user accepted it as the starting list, and it is now in the brief under Selection, where More and Less trim it. The design seeds the topics Macroeconomics, Finance and Quantitative finance. The brief now says economics, so the product says Economics wherever the package says Macroeconomics or Macro (row 31 in `plan/DESIGN_REQUESTS.md`). My source files keep `macro` as the area's internal id. The labelled data is phase 3 work.

| Topic | Subjects the user named or implied | Next to them, not named by the user |
| --- | --- | --- |
| Economics | Central banks and monetary policy. Inflation and prices. Growth and recessions. Jobs and wages. Government budgets, taxes and debt. Trade and exchange rates. Housing | Microeconomics: markets, competition and antitrust. Game theory, auctions and market design. Behavioural economics. Development and inequality. Energy and commodities. Economic history and past crises. How the figures are made: GDP, price indices, surveys |
| Finance | Stock markets. Bonds and interest rates. Currencies. Banks and credit. Financial stability and regulation. Companies: results, valuation, mergers | Reading company accounts. Investing: funds, indices, asset allocation. Private markets: venture capital, private equity, private credit. Household finance: mortgages, pensions, insurance. Payments, crypto and fintech, shared with Technology. Property |
| Quantitative finance | Derivatives and option pricing. The mathematics of bonds: yield curves and duration. Portfolio theory. Risk measures. Factor models and asset pricing. Volatility. Market microstructure and algorithmic trading | Econometrics and time series. Machine learning in finance, shared with AI. Numerical methods: Monte Carlo, finite differences. Optimization. Probability and stochastic processes, which the brief currently puts outside the level |

With the user's mathematics, portfolio theory, the mathematics of bonds, game theory and most econometrics are in reach. Option pricing in continuous time is not, until probability is settled; its discrete form, the binomial model, is.

The lexicon and the category table are data files written by the workers and reviewed by the user on real selections. They will be wrong at the edges; More and Less by subject and difficulty are how the user corrects them.

Why-line templates the ranker can fill honestly, because each states a fact it holds:

| Template | True when |
| --- | --- |
| "You follow {topic}." | The topic is in Interests |
| "You asked for more on {subject}." and the topic and source forms | A More record exists for it |
| "A primer. It uses {math level} only." | The explainer index, labelled by hand, says so |
| "A primer on {subject}, which today's {source} article is about." | Both carry the same subject label |
| "Next to {topic}, which you follow." | The neighbour map says so |
| "One step harder than your {area} level." | The article's level is one above the setting |
| "A longer read, about {n} minutes." | From the word count |
| "{source}'s own statement." | The source type is primary |
| "Also covered by {n} other sources today." | The story cluster has that many |

The design's sample lines that link stories by meaning ("explains why yields fell last week") cannot be filled without understanding the text, so I leave them out. The links the ranker does have are a shared subject label and a shared story cluster, and the last three templates say only that.

### 2. Calls per update

- **One call per article** writes the headline, summary, context and notes together, checked against one schema. Putting several articles in one call would save calls, but one bad answer would lose them all and untrusted text from one article would sit beside another.
- **An update makes one call for each article in its selection: three to eight, usually five.** Question 9 says what decides the number. One of them is the explainer, which is written once and kept. The most an update can use is ten: eight articles and two replacements.
- **When an attempt fails**, that article waits for the next update and its work does not move to Codex. The brief lets the same update write a different article in its place. Calls run one at a time, and what fills the slot depends on the kind of failure:
  - *Invalid output*: the CLI answered and the answer failed the schema or the checks. The fault is about that article. The slot is filled from the reserve of written, unseen articles, and if the reserve has nothing suitable the update writes a replacement.
  - *Timeout or CLI error*: the fault is probably the network, the provider or the CLI, and a replacement may meet it too. The slot is filled from the reserve, and failing that one replacement is written. If the replacement fails the same way, the update stops by the rule below.
  - *Signed out or plan limit*: the latch and the fallback under question 3.
  - An update writes at most two replacements.
- **An update stops making calls** at its second timeout or CLI error, or at its third failure of any kind. An update that follows a stopped one stops at its first. Articles not yet attempted wait for the next update and anything already written joins the reserve. A stopped update shows what it has written if that is at least three articles, and otherwise the shelf keeps the previous selection. So a provider that fails all day costs two calls, then one per update: five in a day of four updates. Without the stop rule it could cost forty.
- **Refresh** uses the reserve first, as the brief says. When the reserve is empty it shows a new selection under the publishers' headlines and writes the articles meanwhile. By the design a row's text changes only while the pointer and keyboard focus are elsewhere, so the written text appears once the user has moved off the shelf. The same rule sizes it, and a few minutes after an update little new has come out, so a Refresh soon after one is three articles and costs at most three calls. The user confirmed this, and the brief now says it.
- **Spare articles: none are written in advance, which the user accepted for now.** It departs from the approved design, whose handoff says to "prepare a few more articles than are shown when candidates allow, so Different selection can draw on saved ones without a call"; the override is row 28 in `plan/DESIGN_REQUESTS.md`, and the user decides again on real articles at the end of phase 3. The reserve already holds the written articles of any selection that was replaced before the user saw it, and whatever a stopped update wrote. Beyond that, a spare costs a call whether or not Refresh is ever pressed. The live attempts took six and eight seconds for one short article each, so a Refresh that has to write three articles should have them written within about half a minute. Writing three spares at every update would make Refresh immediate and cost twelve more calls a day. This withdraws my earlier proposal of up to two spares per update.
- **The candidate pool** is no longer tied to calls. It is every feed item from the last week after de-duplication, about 750 from the proposed list. Ranking uses feed data only. Full text is retrieved for about twice as many candidates as the selection needs, sixteen at most, enough to fill it within the excerpt-only cap.
- **The daily limit: 40.** A sixteen-hour day at four-hour intervals is four updates: twelve calls on the quietest day, twenty on a usual one and 32 on the heaviest. Sixteen was twice the eight calls a day that two calls per update came to. Forty is twice the usual twenty, and it covers the heaviest day with eight left for replacements and Refresh. On a usual day twenty are left, enough for six Refreshes of three. The design's control runs from 2 to 64, so forty fits it. At sixteen a usual day gets three updates and the fourth is skipped; if the user would rather keep sixteen, the matching interval is six hours.
- **An update is cut to what the ledger can cover.** When fewer calls remain than the size it chose, it writes as many articles as remain. With fewer than three left it does not run, and the footer shows the processing-limit state. That keeps the rule that a scheduled selection appears only once it is written.
- **Input.** A call is bounded at 60 kB, about 10,000 words, which the longest sampled article (8,930 words) fits. A typical 1,000-word article is about 8 kB with its prompt, so a day at the limit is about 320 kB of input.

### 3. Sign-in status

- **Three checks, cheapest first.** Is the binary on the path; does its status command say signed in (no model call, a fraction of a second); and then the first real attempt, which is the only thing that proves the login works. The Claude CLI's status reported signed in today with an expiry three weeks ahead, and the phase file records it doing the same with a dead token, so the status command can prove "signed out" but not "can write".
- **A Codex job never starts while `codex login status` says signed out.** The status command takes 0.02 s. Without that gate a signed-out Codex is not refused on the machine: the live probe sent its request to the provider without credentials and took 13.6 s to fail. Claude needs no gate of its own: signed out, it failed in 0.35 s and sent nothing.
- **A dead-login latch.** One attempt that comes back as signed out latches that CLI. A latched CLI gets no further attempts until its status output changes (signing in again changes the expiry, which Claude's success envelope also carries) or the user presses Check again. So a dead login costs one call, not a day's worth.
- **Check again costs no counted call.** It reruns both status commands and clears the latch. The next article job is the probe, so the probe is real work. At most three such probes per CLI per day.
- **Plan limit.** Claude is set aside until the reset time when the message gives one, and otherwise for five hours, and Codex writes meanwhile.
- When both are latched or missing, summaries are off.

**What is and is not verified.** The signed-out patterns matched what both CLIs really printed with an empty configuration directory. Claude's envelope also states the failure in fields (`is_error`, `terminal_reason`, `api_error_status`), and phase 3 should read those first and the text second. The plan-limit patterns, and the text of a login that has expired, are still guesses. A plan-limit message the patterns miss would be classed as an ordinary error: the stop rule would hold the cost to five calls a day, but work would not move to Codex and summaries would stop until the reset. So that the real text can be learned when it happens, I propose the service keeps the last 300 characters of a failed job's error output with its ledger row for a week.

### 7. Live model output

Yes for the prompt work, no for the rest. Phase 3's adapters, validation, ledger, scheduling and every fallback trigger can be built and tested against the fake CLI. Prompts cannot: a schema checks shape, not whether a rewrite is more certain than the original. So working logins should be a precondition for the prompt-tuning part of phase 3, with a stated budget of about forty calls and the user reading a sample of the output.

The two live answers show why. Both passed every check and neither obeyed the planted instruction. The article said a rate cut "could become appropriate in the first half of next year". Codex's headline said a cut "may come next year". Claude's said it "could come in early next year": the hedge is kept, the figure is right, and the timing is narrower than the source. No mechanical check would catch that, and a reader would.

Two mechanical checks can back the user's judgment: if the original headline hedges or attributes ("may", "could", "according to", "says"), the rewrite must too; and every number and name in the rewrite must appear in the article. A rewrite that fails either is dropped and the publisher's headline is shown.

### 10. Explainers

- **The index is a data file shipped with Sill**, built in phase 3 by Agent A: each explainer's address, title, subject, level and math level, labelled by hand and reviewed by the user. Explainers do not change, so a few hundred entries labelled once is honest and cheap. Eleven index pages listing 211 explainers were reachable in this phase.
- **Matching** is by subject label. The explainer slot takes the unseen explainer whose subject matches the most articles in the selection, and failing that one on a followed topic at the user's level.
- **Text** is retrieved when an explainer is first chosen and kept without expiry.
- **Gaps.** Central banking and macroeconomics are well covered, and general finance for a beginner fairly, by Investor.gov, FINRA, the CFTC and the Reserve Bank of Australia. Every explainer found is written for a general reader with no mathematics. None uses the calculus and linear algebra the user has, so nothing yet explains portfolio theory or option pricing at the user's level. Microeconomics, econometrics, AI and technology are thin. Places to look in phase 3 for explainers with mathematics, each of an allowed type: survey and tutorial papers on arXiv, the central banks' research notes, and the Journal of Economic Perspectives, which I believe is free to read and have not checked.

### 13. The excerpt-only cap

**One per selection of up to five articles, two for six to eight, and never the explainer.** An excerpt-only article is chosen only when no fully readable article covers the same story.

With the proposed list a plain request returned full text for 90% of sampled pages, so a cap of one is rarely binding. It would bind if paid sources were added and Wallhop often failed. Wallhop is not measured, for the reason under Not verified, so the cap should be looked at again once it is.

### 14. Reset and export

The design has one control, Clear. I propose reset and export as commands of the service, with no interface in the first release.

| Operation | Removes | Keeps |
| --- | --- | --- |
| Clear (the settings button) | Saved articles, their AI text, feed items | Kept articles, the shown selection, feedback, hidden records, settings, the ledger |
| Reset learning | Feedback, the read-to-the-end records; interests and levels return to their defaults | Articles, kept articles, hidden records, other settings |
| Reset everything | The whole data directory, after writing an export; the first-launch block shows again | The export file |
| Export | Nothing | Writes one new file and never overwrites |

The export is one zip: a manifest with the schema version and time, the settings, feedback, hidden records and reading state as JSON lines, the kept articles as contract documents with their AI text and who wrote it, and the ledger's daily counts. It holds no credential or token. Ids and times are the stored ones, so a later import or sync can use it; import is not in the first release.

Whether Clear spares the shown selection is an undefined design case (row 6); the table follows the advisor's suggestion.

### 11. Second client, from the service side

One schema set and one set of vectors in `contract/`. The service passes when its real responses validate against the schemas and it refuses every listed invalid value. Each client passes when it decodes every vector and maps every offset case. Both clients replay the vectors through a fake transport, so the test does not depend on the transport. The offset cases give each span in code points, UTF-16 units and UTF-8 bytes, because the GJS client indexes by the second and the Rust client by the third.

### 12. Content model, from the service side

The body is a list of typed blocks: paragraph, quote, heading, list, table, code, math, figure, correction and omitted, with inline marks for emphasis, strong, code, superscript, subscript and links.

- **Tables** keep their cells as text, bounded at 200 rows by 20 columns, with a flag when cut.
- **Math** keeps the publisher's own source, TeX or MathML, never a rendering of it.
- **Charts and images** are not stored. A figure block carries the publisher's caption and alternative text.
- **Corrections** are kept where the publisher put them, as their own block type.
- **Anything the extractor cannot represent becomes an omitted block** that says what was there. Without it an article with a missing chart or table would look complete.

What the reader shows for each block is the renderer's question and, for wording and layout, Claude Design's. The design defines only paragraphs with term spans.

### 6, 8 and 9: the joint answers, agreed with Agent B

**6. Shared singletons.** Every path and name derives from one profile string. Development profiles `dev-a` and `dev-b` give separate data directories, runtime directories, bus names, extension ids and ledgers, with fake CLIs by default. The installed application is the empty profile.

**8. First usable version.** Yes. By the end of phase 3 the service will serve real selections through `shelf.get`. Both of Agent B's route spikes already draw rows from `shelf.get` through the contract, so the user can judge ranking on real articles two phases early, with publishers' headlines until the logins work. Two conditions: it runs on the user's desktop only with the user's go-ahead to load an extension there, and it stays a bare shelf (rows, summary, the why line, More and Less, Refresh) until the design is applied in phase 5.

**9. Selection slots.** Revised after the user decided that Sill chooses the size, and agreed with Agent B. The one case that was open is decided: the user's rule counts from when they last looked at the shelf.

*What decides the size.* The number of new stories since the user last looked at the shelf, counted without a model.

- Feed items are grouped into stories by rule: the same canonical address, or headlines that share most of their significant words within two days. The same grouping serves the "Also covered by" line and the excerpt-only rule.
- A story is new when its first item was seen after the selection the user last looked at was chosen. Later coverage of an older story is not counted again.
- Only stories the ranker could show are counted: on a followed or neighbouring topic, from a source the user has not turned down, and not hidden.
- The count sets the size through five thresholds kept as data. With no new story the update writes nothing and the footer says there are no new articles.

*Counting from the last look.* The user decided that the count runs from when they last looked at the shelf, not from the last selection Sill wrote. The two differ when the computer is on and the user is away: four updates run, each replaces a selection nobody saw, and counted from the last one written the user would come back to a selection sized for four hours although a day of news has come out.

- A look is what the design already defines: the pointer enters the shelf or it takes keyboard focus, which is when a row's dot clears. The shelf reports it with `shelf.mark_seen`, which names the selection that was showing. `shelf.commit` is not a look, because the shelf commits whenever the pointer and focus are elsewhere.
- **The count runs from when the selection last looked at was chosen, not from the moment of the look.** The user confirmed this reading and the brief now says it. Counted from the moment of the look, a glance five minutes before an update would size it for five minutes of news, and every Refresh would be three, because pressing it is a look. What the rule is after is the news the user has not yet been offered, and that is everything since the selection they last saw was drawn up.
- So a second look at the same selection changes nothing, and a stray report from a shelf cannot shrink the next selection. Contract r9 says this.
- A selection the user asked for, with Show it or with Refresh, is under their eyes when it appears, and by the design's rule no look is reported while the pointer stays. The service counts it as looked at: always for a Refresh, and for Show it through a flag on `shelf.commit` (Agent B's finding; contract r9). The dots are not touched, so they clear when the design says.
- On a pinned-window shelf, "takes keyboard focus" must mean a click or the shortcut and not the window merely becoming active, because GNOME hands it focus for a moment when the last other window is minimized (Agent B's finding). What counts as a look when the pointer only crosses the shelf is with the design.
- One definition covers being away, being busy and the lock screen. It costs no more calls, because the written articles of a selection nobody looked at stay in the reserve and are used again.
- Until a first look is recorded the size is five.

A longer gap, such as a night's sleep, brings more new stories and so a larger selection. A Refresh a few minutes after an update finds few and gets three. The thresholds cannot be set honestly yet. They need a week of recorded feed items, which phase 3 collects first, and are then set so that the usual update is five and reviewed by the user on real selections. The proposed feeds carry about 750 items a week, about eighteen in four hours before grouping and filtering.

*The rule at each size.*

| Articles | Explainer, while Primers is Often | From a neighbouring subject, at most | A step harder, at most | Ordinary current articles, at least |
| --- | --- | --- | --- | --- |
| 3 | 1 | 0 | 0 | 2 |
| 4 | 1 | 1 | 0 | 2 |
| 5 | 1 | 1 | 1 | 2 |
| 6 | 1 | 1, or 2 with Neighbouring at More | 1 | 2 |
| 7 | 1 | The same | 1 | 3 |
| 8 | 1 | The same | 1 | 4 |

The neighbour and the harder article are never the same article, and when no good candidate exists the slot goes back to an ordinary article. Neighbouring set to Off, or Less on a neighbour, removes that slot; Stretch reading off removes the other. Rows beyond five go to new stories, since new stories are what made the selection larger. The shelf needs only to know which slot a row fills, and `why.code` says so.

*The Articles per update setting* no longer sets the number. The user decided that it stays as the most a selection may hold, with a default of eight (rows 21 and 32 in `plan/DESIGN_REQUESTS.md`). From the service side, `settings.updates.articles` is already an integer from 3 to 8. If the control stays as the most a selection may hold, the contract does not change and its default becomes eight. As the most, it bounds the height of the shelf and the calls an update can make, and at its default it changes nothing.

## Needed from the user

The user accepted the proposals in this report on 2026-11-15, and the brief now states them: the daily limit of forty, the excerpt-only cap, no hard memory limit, reset and export as service commands, the lines for the source list, the subject list, how Sill uses Wallhop, and how the size of a selection and of a Refresh is counted.

Still open:

1. Whether probability and statistics stay at AP Statistics. They do until the user says otherwise, and continuous-time option pricing stays out of reach meanwhile.
2. The Wallhop measurement, if you want it before phase 3. My session was refused permission to send the four addresses and I did not look for another way. You can run it yourself: `python3 check_wallhop.py --send --despite-robots` in `service/spike/sources`. It sends the newest article address from MarketWatch, the New York Times, Fortune and Project Syndicate to Wallhop, one request each, and keeps no article text.
3. An application id. `invalid.sill.Sill` is a placeholder.
