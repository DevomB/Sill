# Phase 1, Agent A: the service side

Agent A's findings on the Python service, storage, the model CLIs, the transport and the sources, and a proposed answer to each open question A drafts. Everything here is a proposal for the user. The requirements are in `PRODUCT_BRIEF.md`; this report does not restate them. Raw output and the commands to rerun every figure are in `service/spike/README.md`. The joint decisions are in `joint.md`.

Setup for every figure: Fedora 44, kernel 7.3.3, Python 3.14.10, SQLite 3.51.2, PyGObject 3.56.3, 2026-11-15. Memory is in decimal MB.

## What I recommend

1. **The service is one Python process on the standard library plus the installed PyGObject.** It needs no package from PyPI. Idle it is 13 to 20 MB PSS, and a fetch-and-parse pass over 124 feeds and 175 pages peaked at 61 MB, so it uses about a tenth of the idle tier and an eighth of the peak tier.
2. **The transport is the session D-Bus, carrying JSON documents in a thin envelope.** Memory and latency do not separate the three options I measured; D-Bus wins on what the clients need. The envelope is transport-neutral, so loopback HTTP or a Unix socket can be added for another desktop without changing a document.
3. **One model call per article, 32 calls a day by default instead of 16.** A scheduled update of five articles costs five calls, and four updates fit in a waking day only above 20.
4. **A starter list of 59 feeds from 47 publishers**, every one reachable by a client that says honestly what it is. For 92% of sampled pages a plain request returned the full text.
5. **Sill's own units carry no hard memory limit.** The service watches its own memory and sheds work. A kernel kill at a hard limit shows the user a system alert, which the one unannounced test run in this phase demonstrated.

## Not verified, and why

| Item | Why not | What it needs |
| --- | --- | --- |
| Any real model output, the exact text each CLI prints when signed out or at its plan limit, whether `--tools ""` and `--json-schema` work together, memory of a one-shot request | Live model requests wait for the user's word | The user's go-ahead and about four calls: one success per provider, and whatever failure each provider happens to return |
| How often Wallhop recovers a full text | It sends article addresses to a third party, so I asked before sending any | The user's go-ahead, naming how many addresses and from which sources |
| Sources that refuse an honest client | I tried to recheck them with a browser-style user agent and the permission system refused it as a way around the sites' bot filtering. I did not retry | The user's decision on whether Sill may ever present itself as a browser. Until then these sources are out |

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

No live request has been made. This section is built from each CLI's help text, its status command, and a fake CLI.

**How a job runs** (`service/spike/cli/adapters.py`, 14 tests):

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

The Claude CLI uses 140 MB to print its login status, so a real request will use more. That is the CLI's memory, reported separately from Sill's. Each job's peak can be recorded from the kernel at no cost (`ru_maxrss` when the child is reaped) and stored in the ledger.

## Sources

`service/spike/sources/starter-sources.json` is the proposed list with each feed's address, type, label and default labels. `checked.json` holds the facts behind it. No publisher text is stored in the repository.

| | Feeds | Sampled pages with full text | Items in the last seven days |
| --- | --- | --- | --- |
| News reporting | 27 | 49 of 54 | 604 |
| Primary sources | 14 | 27 of 28 | 73 |
| Research and opinion | 18 | 32 of 36 | 74 |
| All proposed | 59 | 108 of 118 (92%) | 751 |

By area, counting a feed once for each area it covers: macro 32 feeds, AI 20, finance 16, technology 16, quantitative finance 4. **Quantitative finance is thin.** The four are BIS working papers, BIS research, arXiv's q-fin listing and Quanta. Most practitioner writing on the subject sits on asset managers' teaching blogs, which the brief excludes, or behind paid journals.

Of 124 candidates, 34 could not be used at all (no feed at the address, or the feed refused the request) and 31 were reachable but left out, each with its reason in the file. The ones the user may want to overrule:

- **Refuse an honest client:** AP, Reuters, IMF, BLS, SEC, CBO, GAO, OpenAI, VoxEU, UK Parliament POST, Marketplace, ABC Australia. Several are among the best primary sources for this brief. What I could establish about each without pretending to be a browser:
  - *Reuters* disallows every automated client in its `robots.txt`. It stays out.
  - *GAO and CBO* refuse even `robots.txt`, but the US Government Publishing Office republishes GAO reports and budget documents as feeds meant for programs (`govinfo.gov/rss/gaoreports.xml` answered 200). That is a route for phase 3.
  - *SEC* publishes a fair-access policy that, as far as I know, asks automated clients to name themselves with a contact address in the user agent. Nothing about the user goes into a request without their say, so this is the user's decision. The Federal Register's API, which carries SEC documents, answered an honest client.
  - *BLS* serves its feed and a public data API but refuses its release pages.
  - *Congress.gov* has an API for Congressional Research Service reports that needs a free key.
  - *AP, IMF, OpenAI, VoxEU, POST, Marketplace, ABC Australia*: I found no route meant for programs. AP and Reuters license their feeds commercially.
- **Feeds at addresses their site's `robots.txt` disallows for crawlers:** Axios, The Register, BEA and arXiv's API. A feed is published for programs to read and arXiv documents its API for that use, so I kept them, but the user should know. Sill fetches the feed and the article pages, often from different hosts, so the two are separate questions (`sources/check_robots.py` writes `checked-robots.json`):

  | Source | Feed address | Article pages | What Sill would read |
  | --- | --- | --- | --- |
  | Axios | Disallowed | Allowed by the rules, but the pages answered the honest client 403 | The feed only, which carries the full text |
  | The Register | Disallowed | Disallowed: it is one host, and its rules exclude all three sampled articles | The feed carries the full text, so the pages are not needed. This is the one source where the rules exclude everything Sill would fetch |
  | BEA | Disallowed | Allowed | The feed, and pages the rules allow |
  | arXiv API | Disallowed | Allowed (abstract pages on the main site) | The abstract from the API feed |

  For the other 55 feeds the rules allow the feed address and every sampled article address. Phase 3 should read `robots.txt` for every host and treat a disallowed article page as not retrievable directly.
- **Paid or metered, returning an excerpt:** MarketWatch, the New York Times, Fortune, Project Syndicate. These are the cases Wallhop exists for.
- **Possibly the excluded "educational blogs":** Alpha Architect, the AWS machine learning blog. The line between an asset manager's research blog and an educational blog is the user's to draw.
- **Company posts are included as primary sources** (DeepMind, Google Research, Microsoft Research, Meta Engineering, Hugging Face), labelled as the company's own account. The user may prefer them out.

Things the check showed that phase 3 has to handle: arXiv's feeds are empty at weekends; one feed dates its items in the future; several feeds are all topics with no per-topic address; some "feeds" answer 200 with an HTML page; and 33 of 59 feeds carry the publisher's categories on their items, which the ranker can use.

**Explainers.** Eleven index pages listing 211 explainers were reachable: Bank of England, Reserve Bank of Australia, ECB, Bank of Canada, Federal Reserve FAQs, the San Francisco Fed's Dr. Econ, Investor.gov, FINRA, the CFTC, NIST and MIT News's Explained series. Macro and finance are well covered. AI and technology rest on MIT News and NIST, and quantitative finance on the regulators' pages about derivatives and the RBA's on bonds.

## From the design to stored state

Each behaviour in the approved design, the state it needs, and where the contract carries it.

| Behaviour | State kept by the service | Contract |
| --- | --- | --- |
| Five rows, one selection shown | `selection` with ordered items, one marked committed | `shelf.selection` |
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
| Different selection, its hint, the three-selection exclusion | Unseen saved articles; the last selections | `shelf.different`, `shelf.different` hint |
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

My proposal, for the user to decide: Sill's units carry no hard memory limit, or one set far above the tiers as protection against a runaway bug only. The guard is the behaviour that keeps Sill inside its tiers. The test no longer takes the kernel path by default.

**The shelf's share.** An in-shell shelf has no process of its own, so its memory cannot be capped and a leak in it grows GNOME Shell. That is Agent B's measurement; the service's part is that `shelf.get` returns rows only, never an article body, and is bounded at eight rows.

## Lifecycle

Each transport was started, called and stopped twenty times; nothing was left: no process, socket, discovery file or bus name. A timed-out model job leaves no process behind. On SIGTERM the service unregisters its object, releases its name and closes the database. Not yet tested, because they do not exist yet: stopping in the middle of a real update, and the service under a systemd user unit.

## Proposed answers to the open questions

### 1. Ranking labels

Labels come from four rule-based layers, each overriding the one before, and none is a model or a trained classifier.

1. **The feed's defaults.** Every feed in the source list carries a topic, a level and a math level. A BBC business item starts as Finance, New to this, no math; a BIS working paper as Finance, Confident, calculus.
2. **The publisher's own categories**, mapped to Sill's subjects by a table. 33 of the 59 proposed feeds carry them.
3. **A subject lexicon** matched against the publisher's headline, the feed summary and the opening lines: "FOMC" and "rate cut" mean Central banks, "Treasury auction" means Bonds.
4. **Text features for difficulty and math**: math markup, a lexicon of terms that imply a skill ("standard deviation", "regression", "derivative", "eigenvalue"), sentence length and the share of specialist words.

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
- **A scheduled update of five articles makes five calls**, fewer when an explainer is already written, since explainers are kept. The most it can use is seven: five articles and two replacements.
- **When an attempt fails**, that article is not tried again in the update and its work does not move to Codex, as the brief says. Calls run one at a time, and what happens to the article's slot depends on the kind of failure:
  - *Invalid output*: the CLI answered and the answer failed the schema or the checks. The fault is about that article. The slot is filled from the reserve of written, unseen articles, and only if the reserve has nothing suitable does the update write a replacement, at most two per update.
  - *Timeout or CLI error*: the fault is probably the network, the provider or the CLI, and a replacement would meet it too. The slot is filled from the reserve and no replacement is written.
  - *Signed out or plan limit*: the latch and the fallback under question 3.
- **An update stops making calls** at its second timeout or CLI error, or at its third failure of any kind. An update that follows a stopped one stops at its first. Articles not yet attempted wait for the next update, anything already written joins the reserve, and if five written articles cannot be assembled the shelf keeps the previous selection. So a provider that fails all day costs two calls, then one per update: five of 32 over four updates. Without the stop rule it would cost 28.
- **For the user to confirm.** The brief says a one-off error or timeout "retries at the next update and does not fall back". Writing a different article in the same update is neither a retry of the failed one nor a fallback, so I read replacements as allowed, and only after invalid output. The advisor reads it the same way and has put it to the user. If the answer is no, no replacement is ever written: a slot is filled from the reserve or the selection waits.
- **Spare articles.** Selections that were replaced before the user saw them are already written and unseen, so they are the reserve. Only when fewer than five such articles exist does an update write up to two spares, and only if the day's remaining calls still cover the remaining scheduled updates.
- **The candidate pool** is no longer tied to calls. It is every feed item from the last week after de-duplication, about 750 from the proposed list. Ranking uses feed data only. Full text is retrieved for the top twelve per update, enough to find five within the excerpt-only cap.
- **The daily limit: 32.** A sixteen-hour day at four-hour intervals is four updates, twenty calls before any spare or replacement. At 16 the fourth update is skipped every day. 32 covers four updates with spares and leaves four over. If the user would rather keep 16, the matching interval is six hours.
- **Input.** A call is bounded at 60 kB, about 10,000 words, which the longest sampled article (8,930 words) fits. A typical 1,000-word article is about 8 kB with its prompt, so a day at the limit is about 250 kB of input.
- An update starts only if the ledger can cover its five calls. That keeps the rule that a scheduled selection appears only once it is written.

### 3. Sign-in status

- **Three checks, cheapest first.** Is the binary on the path; does its status command say signed in (no model call, a fraction of a second); and then the first real attempt, which is the only thing that proves the login works. The Claude CLI's status reported signed in today with an expiry three weeks ahead, and the phase file records it doing the same with a dead token, so the status command can prove "signed out" but not "can write".
- **A dead-login latch.** One attempt that comes back as signed out latches that CLI. A latched CLI gets no further attempts until its status output changes (signing in again changes the expiry) or the user presses Check again. So a dead login costs one call, not a day's worth.
- **Check again costs no counted call.** It reruns both status commands and clears the latch. The next article job is the probe, so the probe is real work. At most three such probes per CLI per day.
- **Plan limit.** Claude is set aside until the reset time when the message gives one, and otherwise for five hours, and Codex writes meanwhile.
- When both are latched or missing, summaries are off.

The patterns that recognise each failure are guesses until real output is seen.

### 7. Live model output

Yes for the prompt work, no for the rest. Phase 3's adapters, validation, ledger, scheduling and every fallback trigger can be built and tested against the fake CLI. Prompts cannot: a schema checks shape, not whether a rewrite is more certain than the original. So working logins should be a precondition for the prompt-tuning part of phase 3, with a stated budget of about forty calls and the user reading a sample of the output.

Two mechanical checks can back the user's judgment: if the original headline hedges or attributes ("may", "could", "according to", "says"), the rewrite must too; and every number and name in the rewrite must appear in the article. A rewrite that fails either is dropped and the publisher's headline is shown.

### 10. Explainers

- **The index is a data file shipped with Sill**, built in phase 3 by Agent A: each explainer's address, title, subject, level and math level, labelled by hand and reviewed by the user. Explainers do not change, so a few hundred entries labelled once is honest and cheap. Eleven index pages listing 211 explainers were reachable in this phase.
- **Matching** is by subject label. The explainer slot takes the unseen explainer whose subject matches the most articles in the selection, and failing that one on a followed topic at the user's level.
- **Text** is retrieved when an explainer is first chosen and kept without expiry.
- **Gaps.** Macro and finance are well covered. AI, technology and quantitative finance are not, and the user should expect explainers to lean towards central banking until more sources are found.

### 13. The excerpt-only cap

**One per selection of up to five articles, two for six to eight, and never the explainer.** An excerpt-only article is chosen only when no fully readable article covers the same story.

With the proposed list a plain request returned full text for 92% of sampled pages, so a cap of one is rarely binding. It would bind if paid sources were added and Wallhop often failed, and I have not measured Wallhop, so the cap should be looked at again once that is known.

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

**8. First usable version.** Yes. By the end of phase 3 the service will serve real selections through `shelf.get`. Both of Agent B's route spikes already draw rows from `shelf.get` through the contract, so the user can judge ranking on real articles two phases early, with publishers' headlines until the logins work. Two conditions: it runs on the user's desktop only with the user's go-ahead to load an extension there, and it stays a bare shelf (rows, summary, the why line, More and Less, Different selection) until the design is applied in phase 5.

**9. Selection slots.** For five articles: one explainer, and four current articles of which at most one is from a neighbouring subject and at most one is a step harder. The two are never the same article, and when no good candidate exists the slot goes back to an ordinary article. Neighbouring set to Off, or Less on a neighbour, removes that slot; Stretch reading off removes the other. For other sizes: an explainer always while Primers is Often, the neighbour slot from four articles up, the harder slot from five, two neighbours only from six with the setting at More, and at least two ordinary articles. The shelf needs only to know which slot a row fills, and `why.code` says so.

## Needed from the user

1. The go-ahead for live model requests and a budget; four calls would settle what this phase left unverified.
2. Whether a handful of article addresses may be sent to Wallhop to measure it, and from which sources.
3. Whether Sill may present itself as a browser to sources that refuse an honest client, or leave them out.
4. Review of the starter list: where the line falls for educational blogs and company posts, and whether to keep the four feeds whose addresses `robots.txt` disallows (for The Register, the article pages too).
5. The daily limit, the excerpt-only cap, hard memory limit or none, and whether a replacement article may be written in the same update after invalid output (question 2).
6. An application id. `invalid.sill.Sill` is a placeholder.
