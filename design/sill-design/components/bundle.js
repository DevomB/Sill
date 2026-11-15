/* Sill prototype runtime. Plain DOM, no libraries. Assigns window.Sill.
   Every story, source and figure below is invented sample content. */
(function () {
  "use strict";

  function ic(d) {
    return '<svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + d + "</svg>";
  }
  var IC = {
    chev: ic('<path d="M4 6l4 4 4-4"/>'),
    prev: ic('<path d="M10 4L6 8l4 4"/>'),
    next: ic('<path d="M6 4l4 4-4 4"/>'),
    close: ic('<path d="M4 4l8 8M12 4l-8 8"/>'),
    ext: ic('<path d="M6 3H3v10h10v-3M9 3h4v4M13 3L7 9"/>'),
    swap: ic('<path d="M13 8a5 5 0 1 1-1.5-3.5M13 3v3h-3"/>'),
    set: ic('<path d="M2 5h6M12 5h2M2 11h2M8 11h6"/><circle cx="10" cy="5" r="1.6"/><circle cx="6" cy="11" r="1.6"/>'),
    plus: ic('<path d="M8 3v10M3 8h10"/>'),
    minus: ic('<path d="M3 8h10"/>'),
    notes: ic('<path d="M2.5 3h11v10h-11zM10 3v10"/>'),
    lib: ic('<path d="M3.5 3v10M7 3v10M10 4.5l2.6 8"/>'),
    keep: ic('<path class="bm" d="M4.5 2.5h7v11L8 10.6l-3.5 2.9z"/>')
  };

  /* ---------- sample content (invented) ---------- */
  var A = [
    { id: "a1", topic: "Macro", sub: "Central banks", source: "Harbor Ledger", age: "3h", date: "13 Nov 2026", mins: 6, isNew: true,
      head: "Central bank holds its rate; two of nine members voted for a cut",
      orig: "Rate shock? Bank's surprise split rattles markets",
      sum: "The committee left its policy rate unchanged for a third meeting. Two members dissented in favor of a quarter-point cut, the first split vote this year. The statement gave no timing for future cuts, and the market reaction was small.",
      why: "You asked for more on central banks." },
    { id: "a2", topic: "AI", sub: "Model evaluation", source: "Gradient Notes", age: "5h", date: "13 Nov 2026", mins: 8, isNew: true,
      head: "A lab says its small model matches a larger one on coding tests; nobody outside has checked yet",
      orig: "Tiny model CRUSHES the giants",
      sum: "The lab reports that a model about a tenth the size scored within one point of its larger model on three coding benchmarks. The results are self-reported and the test sets have not been released, so the claim is unconfirmed.",
      why: "Matches your interest in AI." },
    { id: "a3", kind: "primer", topic: "Quant", sub: "Risk and return", source: "Open Quant Primer", age: "Evergreen", date: "Evergreen", mins: 10,
      head: "What the Sharpe ratio measures, and where it misleads",
      orig: "The Sharpe Ratio, Explained",
      sum: "The Sharpe ratio divides a strategy's average excess return by the standard deviation of its returns: a mean over a standard deviation. It misleads when returns are far from normal, for example strategies with rare, large losses.",
      why: "A primer. It builds on the statistics you already know." },
    { id: "a4", topic: "Finance", sub: "Bonds", source: "The Tally", age: "6h", date: "13 Nov 2026", mins: 5, access: "partial",
      head: "Government bond yields rose after a debt auction drew weak demand",
      orig: "Bond market sends a warning",
      sum: "Based on the public excerpt only: yields on ten-year government bonds rose after an auction attracted fewer bids than recent sales. The excerpt does not say whether the move lasted.",
      why: "Connects to today's rate decision." },
    { id: "a5", topic: "Technology", sub: "Semiconductors", source: "Northfield Review", age: "9h", date: "13 Nov 2026", mins: 7,
      head: "Chipmaker delays a new plant by a year, citing equipment shortages",
      orig: "Chip dreams on hold",
      sum: "The company moved the opening of its new fabrication plant back by about twelve months and blamed late equipment deliveries. It says its demand forecast is unchanged. Analysts quoted in the article disagree on whether demand also played a part.",
      why: "You read two semiconductor articles this week." }
  ];
  var B = [
    { id: "b1", topic: "Macro", sub: "Growth", source: "Harbor Ledger", age: "1d", date: "12 Nov 2026", mins: 4,
      head: "Statistics office revises last quarter's growth down slightly",
      orig: "Economy weaker than we were told",
      sum: "The revision lowers quarterly growth by a tenth of a percentage point, mostly because of weaker inventory data. Revisions of this size are routine.",
      why: "Matches your interest in macroeconomics." },
    { id: "b2", kind: "primer", topic: "Quant", sub: "Backtesting", source: "Open Quant Primer", age: "Evergreen", date: "Evergreen", mins: 12,
      head: "Why backtests look better than live trading: overfitting in plain terms",
      orig: "The Backtest Trap",
      sum: "Testing many strategies on the same history guarantees that some look good by chance, the same way running many significance tests produces false positives.",
      why: "A primer. Uses the multiple-testing idea from statistics." },
    { id: "b3", topic: "AI", sub: "Model evaluation", source: "Gradient Notes", age: "1d", date: "12 Nov 2026", mins: 9,
      head: "Researchers propose a cheaper way to test whether a model memorized its exam",
      orig: "Is your benchmark lying to you?",
      sum: "The method rewrites test questions and compares scores before and after. A large drop suggests memorization. It has been tried on four benchmarks so far.",
      why: "Follows the unverified benchmark claim in your last selection." },
    { id: "b4", topic: "Policy", sub: "Market regulation", source: "The Tally", age: "2d", date: "11 Nov 2026", mins: 6,
      head: "Index funds hold a larger share of the stock market, a regulator's report finds",
      orig: "Passive investing is eating the market",
      sum: "The report estimates that index-tracking funds hold a growing share of listed shares. It does not conclude that this harms price discovery and calls for more study.",
      why: "Next to Finance, which you follow." },
    { id: "b5", topic: "Technology", sub: "Open source", source: "Northfield Review", age: "2d", date: "11 Nov 2026", mins: 5,
      head: "Open-source database project changes its license; some contributors object",
      orig: "Open source betrayal?",
      sum: "The project moved to a license that restricts hosted resale. Maintainers cite funding; several outside contributors say they will fork the last open version.",
      why: "You marked Technology as a regular interest." }
  ];
  /* opening lines of each article: the source's own words (invented) */
  var LEDE = {
    a1: "The central bank kept its policy rate at 4.50 percent on Thursday, the third meeting in a row without a change. The decision was not unanimous.",
    a2: "A research lab said on Tuesday that its newest compact model performs nearly as well as its flagship system on programming tasks, a claim that outside researchers have yet to test.",
    a3: "Investors need a way to compare returns that come with different amounts of risk. The Sharpe ratio is the most common answer, and also one of the most misused.",
    a4: "Yields on ten-year government bonds climbed on Wednesday after a sale of new debt met the weakest demand in several months.",
    a5: "The chipmaker said its new fabrication plant will open a year later than planned, blaming delays in the delivery of manufacturing equipment.",
    b1: "The economy grew slightly less in the last quarter than first estimated, revised figures showed on Thursday.",
    b2: "A strategy that would have made money over the past twenty years is easy to find. One that keeps making money is not.",
    b3: "A team of researchers has proposed a low-cost check for a growing problem in machine learning: models that have seen their test questions before.",
    b4: "Funds that track an index now hold a larger share of listed companies than at any point on record, according to a report from the markets regulator.",
    b5: "The maintainers of a widely used open-source database changed its license this week, drawing objections from some of the project's outside contributors.",
    l1: "Most of the time, lending money for ten years pays more than lending it for two. When that reverses, the yield curve is said to invert.",
    l2: "The regional grid operator said on Monday that electricity reserves could run thinner this winter than last.",
    l3: "The lab published the weights of its mid-sized model on Thursday, with terms that bar commercial use.",
    l4: "Minutes of the central bank's October meeting, published on Wednesday, show that members discussed the pace of its bond sales."
  };
  /* older articles that exist only in the library */
  var L = [
    { id: "l2", topic: "Energy", sub: "Electricity", source: "Northfield Review", age: "6d", date: "9 Nov 2026", mins: 6,
      head: "Grid operator warns of tight winter supply; outside forecasts differ", orig: "Blackout winter?",
      sum: "The operator's seasonal outlook shows thinner reserve margins than last year. Two independent forecasts cited in the article expect adequate supply.",
      why: "Next to Macro, which you follow." },
    { id: "l3", topic: "AI", sub: "Licensing", source: "Gradient Notes", age: "9d", date: "6 Nov 2026", mins: 4,
      head: "A lab releases model weights under a research-only license", orig: "Open at last? Not quite",
      sum: "The weights can be downloaded and studied but not used commercially. The lab says a commercial license may follow.",
      why: "Matches your interest in AI." },
    { id: "l4", topic: "Macro", sub: "Central banks", source: "The Tally", age: "11d", date: "4 Nov 2026", mins: 7, access: "partial",
      head: "Meeting minutes show the committee discussed slowing its bond sales", orig: "Inside the bank's secret debate",
      sum: "Based on the public excerpt only: the minutes record a discussion about slowing the pace of bond sales. The excerpt does not report a decision.",
      why: "You asked for more on central banks." },
    { id: "l1", kind: "primer", topic: "Quant", sub: "Fixed income", source: "Open Quant Primer", age: "Evergreen", date: "Evergreen", mins: 11,
      head: "How a yield curve inverts, step by step", orig: "Yield Curve Inversion, Explained",
      sum: "A yield curve inverts when short-term bonds pay more than long-term ones. The primer walks through one numeric example and explains why investors read it as a warning.",
      why: "A primer. It uses arithmetic only." }
  ];
  /* which model wrote each article's AI text; everything else is Claude Sonnet */
  var BY = { a5: "GPT-6.1 Terra via Codex", b3: "GPT-6.1 Terra via Codex" };
  var WAIT = ["a3", "a4", "a5"];
  function esc(x) { return String(x).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;"); }
  function plain(h) { return h.replace(/<[^>]+>/g, ""); }
  function T(k, label) { return '<button class="rd-term" data-act="term" data-k="t-' + k + '" data-v="' + k + '">' + label + "</button>"; }
  var BODY = {
    a1: {
      before: [
        "Why a hold is news: the rate has not moved since the summer, so the open question is when cuts begin.",
        "What to watch: the vote count. A split means some members think policy is already too tight."
      ],
      paras: [
        { h: "The central bank kept its " + T("policy", "policy rate") + " at 4.50 percent on Thursday, the third meeting in a row without a change. The decision was not unanimous.",
          n: [["policy", "Policy rate", "The interest rate a central bank sets for overnight lending between banks. Mortgage and business loan rates tend to follow it."]] },
        { h: "Two of the nine committee members voted to lower the rate by 25 " + T("bp", "basis points") + ". It was the first dissent of the year, and both dissenters pointed to slower hiring.",
          n: [["bp", "Basis point", "One hundredth of a percentage point. A 25 basis point cut would take 4.50% to 4.25%."]] },
        { h: "The statement dropped a sentence that had described inflation as elevated, but it offered no " + T("fg", "forward guidance") + " on when cuts might begin. The chair said the committee would wait for more data.",
          n: [["fg", "Forward guidance", "What a central bank says about its likely future decisions. Markets react because expectations change before any rate moves."]] },
        { h: "Markets moved little. Yields on two-year government bonds, which are sensitive to rate expectations, fell by about three basis points.", n: [] },
        { h: "Economists surveyed before the meeting had expected a hold, though few predicted a split vote.", n: [] }
      ],
      deeper: [
        ["Primer", "How central banks set interest rates", "Open Quant Primer · evergreen · 12 min"],
        ["One step harder", "Reading a yield curve", "Uses arithmetic only · 15 min"]
      ]
    },
    a4: {
      partial: true,
      paras: [
        { h: "Yields on ten-year government bonds climbed on Wednesday after a sale of new debt met the weakest demand in several months.", n: [] },
        { h: "Investors submitted bids worth 2.2 times the amount on offer, below the recent average, according to figures published after the auction.", n: [] }
      ],
      alts: [
        ["Harbor Ledger", "Weak auction pushes government bond yields higher", "Full text available · 4 min"],
        ["Open Quant Primer", "How a government bond auction works", "Evergreen primer · 8 min"]
      ]
    }
  };
  var GENERIC = [
    { h: "Sample article body. In the app, the full text of the source article appears here, set in the serif so it is never confused with text Sill wrote.", n: [] },
    { h: "The prototype carries a complete sample article for the first story and a partial one for the bond story. Open those to see margin notes and the excerpt-only state.", n: [] }
  ];
  function all() { return A.concat(B, L); }
  function item(id) { return all().filter(function (x) { return x.id === id; })[0] || A[0]; }

  var STATUS = {
    ok: { top: "Updated 2:10 pm", msg: "Next update around 6:10 pm." },
    updating: { top: "Updating", pulse: true, msg: "Preparing a new selection. This one stays until it is ready." },
    ready: { top: "Updated 2:10 pm", msg: "<b>A new selection is ready.</b>", act: ["show-new", "Show it"] },
    nonew: { top: "Checked 6:10 pm", msg: "<b>Nothing new since 2:10 pm.</b> Still showing the earlier selection." },
    offline: { top: "Offline", msg: "<b>Offline.</b> Saved articles still open. Updates resume when you reconnect." },
    limit: { top: "Updated 2:10 pm", msg: "<b>Today's update limit is reached</b> (16 of 16). Saved articles still open. Updates resume tomorrow.", act: ["settings-adv", "Change limit"] },
    preparing: { top: "Preparing 3 of 5", pulse: true, msg: "<b>Three summaries are still being prepared.</b> All five articles open now." },
    off: { top: "Updated 2:10 pm", msg: "<b>Claude and Codex are signed out.</b> Summaries are off. Original articles still open.", act: ["settings-adv", "Sign-in help"] },
    first: { top: "First update", pulse: true, first: true, msg: "Preparing your first selection. Nothing else is needed from you." },
    firstoffline: { top: "Not updated yet", first: true, msg: "<b>No connection yet.</b> Sill needs one for its first selection and will start when you connect.", act: ["retry", "Try now"] },
    failed: { top: "Updated 2:10 pm", msg: "<b>The 6:10 pm update did not finish.</b> Sill will try again around 10:10 pm.", act: ["retry", "Try now"] }
  };
  var STATUS_NAMES = { ok: "Up to date", updating: "Updating", ready: "New selection ready", nonew: "No new articles", offline: "Offline, cached", limit: "Processing limit reached", failed: "Update did not finish", preparing: "Some articles not yet prepared", off: "Summaries off", first: "First launch, updating", firstoffline: "First launch, no connection" };

  /* ---------- shelf ---------- */
  function prepOf(it, s) {
    if (s.status === "off") return "none";
    if (s.status === "preparing" && WAIT.indexOf(it.id) > -1) return "waiting";
    return "ready";
  }
  function isKept(it, s) { return !!(s.kept && s.kept[it.id]); }
  function keepBtn(it, s, k) {
    var on = isKept(it, s);
    return '<button class="sl-b sl-btn is-quiet" data-act="keep" data-k="' + k + it.id + '" aria-pressed="' + on + '">' + IC.keep + (on ? "Kept" : "Keep") + "</button>";
  }
  function tags(it, s, prep, noKept) {
    return (prep === "waiting" ? ' <span class="sl-tag">Preparing</span>' : "") + (it.kind === "primer" ? ' <span class="sl-tag">Primer</span>' : "") +
      (it.access === "partial" ? ' <span class="sl-tag">Excerpt only</span>' : "") + (!noKept && isKept(it, s) ? ' <span class="sl-tag">Kept</span>' : "");
  }
  function row(it, s) {
    s = s || {};
    if (s.dismissed && s.dismissed[it.id]) {
      return '<li class="sl-row sl-gone" data-row="' + it.id + '">Hidden. It will not come back in later selections. <button class="sl-b sl-link" data-act="undo-dismiss" data-k="u-' + it.id + '">Undo</button></li>';
    }
    var open = s.open === it.id, prep = prepOf(it, s), bare = prep !== "ready";
    var meta = (it.isNew ? '<span class="sl-dot" role="img" aria-label="New"></span>' : "") + it.topic.toUpperCase() + " · " + it.source + (it.kind === "primer" ? "" : " · " + it.age) + tags(it, s, prep);
    var h = '<li class="sl-row" data-row="' + it.id + '"><div class="sl-row-top">' +
      '<button class="sl-b sl-head" data-act="read" data-k="h-' + it.id + '"><span class="sl-meta">' + meta + "</span>" +
      (bare ? '<span class="sl-title is-source">' + it.orig : '<span class="sl-title">' + it.head) + "</span></button>" +
      '<button class="sl-b sl-icon sl-disc" data-act="toggle" data-k="d-' + it.id + '" aria-expanded="' + open + '" aria-controls="sum-' + it.id + '" aria-label="' + (bare ? "Opening lines" : "Quick summary") + '">' + IC.chev + "</button></div>";
    if (open) {
      h += '<div class="sl-sum' + (s._fresh ? " is-fresh" : "") + '" id="sum-' + it.id + '">' +
        (bare ? '<p class="sl-meta">Opening lines</p><p class="sl-lede">' + LEDE[it.id] + "</p>" + (prep === "waiting" ? '<p class="sl-why">The summary is still being prepared.</p>' : "")
          : '<div class="sl-ai"><span class="sl-ai-tag">AI summary</span><p>' + it.sum + "</p></div>") +
        '<p class="sl-why">Why this: ' + it.why + "</p>" +
        (bare ? "" : '<p class="sl-orig">Original headline: <i>' + it.orig + "</i></p>") +
        '<div class="sl-actions"><button class="sl-b sl-btn is-primary" data-act="read" data-k="r-' + it.id + '">Read</button>' +
        '<button class="sl-b sl-btn is-quiet" data-act="fb-more" data-k="m-' + it.id + '">' + IC.plus + "More</button>" +
        '<button class="sl-b sl-btn is-quiet" data-act="fb-less" data-k="l-' + it.id + '">' + IC.minus + "Less</button>" +
        keepBtn(it, s, "kp-") +
        '<button class="sl-b sl-btn is-quiet" data-act="dismiss" data-k="x-' + it.id + '">Hide</button></div>';
      if (s.fb && s.fb.id === it.id) {
        var more = s.fb.dir === "more";
        var opts = more ? [it.topic, it.sub, it.source, "This difficulty"] : [it.topic, it.sub, it.source, "Too basic", "Too advanced"];
        h += '<div class="sl-fb" role="group" aria-label="' + (more ? "More of what" : "Less of what") + '"><span>' + (more ? "More of what?" : "Less of what?") + "</span>" +
          opts.map(function (o, i) { return '<button class="sl-b sl-chip" data-act="fb-pick" data-v="' + o + '" data-k="c-' + it.id + "-" + i + '">' + o + "</button>"; }).join("") + "</div>";
      }
      if (s.fbDone && s.fbDone.id === it.id) {
        h += '<div class="sl-fb" role="status"><span>Noted: ' + s.fbDone.text + ". Applies from the next update.</span>" +
          '<button class="sl-b sl-link" data-act="fb-undo" data-k="fu-' + it.id + '">Undo</button></div>';
      }
      h += "</div>";
    }
    return h + "</li>";
  }
  function firstBody(s) {
    var v = s.vals || {};
    return '<div class="sl-first"><p class="sl-first-lead">Sill keeps a few articles here, behind your windows.</p>' +
      '<p class="sl-why">The first selection draws on Macroeconomics, Finance, AI, Technology and Quantitative finance. <button class="sl-b sl-link" data-act="settings" data-k="fi">Change interests</button></p>' +
      '<label class="sl-first-opt">Start Sill when I log in<input class="st-sw" type="checkbox" role="switch" data-name="login" data-k="sw-first-login"' + (v.login ? " checked" : "") + "></label></div>";
  }
  function shelf(s) {
    s = s || {};
    var st = STATUS[s.status || "ok"];
    var list = s.set === "B" ? B : A;
    if (s.rows) list = list.slice(0, s.rows);
    var blocked = s.set === "B" && (s.status === "offline" || s.status === "limit" || s.status === "preparing");
    var busy = s.status === "updating";
    var hint = blocked ? (s.status === "preparing" ? "Available once these are prepared." : "No saved unread articles left.") : busy ? "" : s.set === "B" ? "Prepares new articles." : "5 saved, unread.";
    return '<section class="sl-shelf" aria-label="Sill: articles for you">' +
      '<header class="sl-top"><span class="sl-mark">Sill</span><span class="sl-meta">' + (st.pulse ? '<span class="sl-pulse"></span>' : "") + st.top + "</span>" +
      '<button class="sl-b sl-icon" data-act="library" data-k="lib" aria-label="Library">' + IC.lib + "</button>" +
      '<button class="sl-b sl-icon" data-act="settings" data-k="set" aria-label="Settings">' + IC.set + "</button></header>" +
      (st.first ? firstBody(s) : '<ul class="sl-list">' + list.map(function (it) { return row(it, s); }).join("") + "</ul>") +
      '<footer class="sl-foot"><p class="sl-status" role="status">' + (s.note || st.msg) + "</p>" +
      (st.first && !st.act ? "" : '<div class="sl-actions">' +
        (st.act ? '<button class="sl-b sl-btn" data-act="' + st.act[0] + '" data-k="sa">' + st.act[1] + "</button>" : "") +
        (st.first ? "" : '<button class="sl-b sl-btn" data-act="swap" data-k="swap"' + (blocked || busy ? " disabled" : "") + ">" + IC.swap + "Different selection</button>" +
          '<span class="sl-hint">' + hint + "</span>") + "</div>") + "</footer></section>";
  }

  /* ---------- reader ---------- */
  function reader(it, s, isStatic) {
    s = s || {};
    var b = BODY[it.id] || { paras: GENERIC };
    var bare = prepOf(it, s) !== "ready";
    var notes = s.notes !== false && !bare;
    var cells = "";
    function cell(m, n) { cells += '<div class="rd-m">' + m + '</div><div class="rd-n">' + (n || "") + "</div>"; }
    cell('<p class="sl-meta">' + it.topic.toUpperCase() + " · " + it.source + " · " + it.date + " · " + it.mins + " min read" + tags(it, s, prepOf(it, s)) + "</p>" +
      (bare ? '<h1 class="rd-title is-source">' + it.orig + '</h1><div class="rd-before"></div>'
        : '<h1 class="rd-title">' + it.head + "</h1>" +
          '<p class="sl-orig">Original headline: <i>' + it.orig + '</i> <span class="sl-meta">· headline rewritten by AI</span></p>' +
          (b.before ? '<div class="sl-ai rd-before"><span class="sl-ai-tag">AI context · before you read</span><ul>' + b.before.map(function (x) { return "<li>" + x + "</li>"; }).join("") + "</ul></div>" : '<div class="rd-before"></div>')));
    b.paras.forEach(function (p) {
      var h = bare ? plain(p.h) : p.h;
      if (s.term) h = h.replace('data-v="' + s.term + '"', 'data-v="' + s.term + '" aria-pressed="true"');
      cell('<p class="rd-text">' + h + "</p>", bare ? "" : p.n.map(function (n) {
        return '<p class="rd-note' + (s.term === n[0] ? " is-on" : "") + '"><b>' + n[1] + " · AI note</b>" + n[2] + "</p>";
      }).join(""));
    });
    if (b.partial) {
      cell('<div class="rd-break"><h2>The retrieved text ends here</h2><p>Sill could load only the public excerpt of this article. Nothing below this line is from The Tally.</p>' +
        '<div class="sl-actions"><button class="sl-b sl-btn" data-act="noop" data-k="po">Open the original in a browser ' + IC.ext + "</button>" +
        '<button class="sl-b sl-btn is-quiet" data-act="noop" data-k="pf">Show fewer excerpt-only articles</button></div>' +
        '<h2 style="margin-top:24px">Readable coverage of the same story</h2>' +
        b.alts.map(function (a, i) { return '<button class="sl-b rd-alt" data-act="noop" data-k="alt' + i + '"><span class="sl-meta">' + a[0] + " · " + a[2] + "</span><strong>" + a[1] + "</strong></button>"; }).join("") + "</div>");
    }
    if (b.deeper) {
      cell('<div class="rd-deeper"><h2>Go deeper</h2><p>Optional. One primer and one step up.</p>' +
        b.deeper.map(function (a, i) { return '<button class="sl-b rd-alt" data-act="noop" data-k="dp' + i + '"><span class="sl-meta">' + a[0] + " · " + a[2] + "</span><strong>" + a[1] + "</strong></button>"; }).join("") + "</div>");
    }
    cell('<p class="sl-meta rd-sample">' + (bare ? "" : "Headline, summary and notes written by " + (BY[it.id] || "Claude Sonnet") + " · 13 Nov 2026, 2:09 pm<br>") +
      "Sample content. This story, its source and its figures are invented for illustration.</p>");
    return '<div class="rd' + (isStatic ? " is-static" : "") + (notes ? "" : " no-notes") + '" data-theme="' + (s.rtheme || "paper") + '" role="dialog" aria-label="Reading: ' + (bare ? it.orig : it.head) + '">' +
      '<div class="rd-bar">' + (s.from === "library" ? '<button class="sl-b sl-btn is-quiet" data-act="lib-back" data-k="rlb">' + IC.prev + "Library</button>" : "") +
      '<button class="sl-b sl-icon" data-act="prev" data-k="rp" aria-label="Previous article">' + IC.prev + "</button>" +
      '<button class="sl-b sl-icon" data-act="next" data-k="rn" aria-label="Next article">' + IC.next + "</button>" +
      '<span class="rd-bar-title">' + it.source + "</span>" +
      (bare ? "" : '<button class="sl-b sl-btn is-quiet" data-act="notes" data-k="rno" aria-pressed="' + notes + '">' + IC.notes + (notes ? "Notes on" : "Notes off") + "</button>") +
      keepBtn(it, s, "rk-") +
      '<button class="sl-b sl-btn is-quiet" data-act="rtheme" data-k="rth">' + (s.rtheme === "ink" ? "Ink" : "Paper") + "</button>" +
      '<button class="sl-b sl-btn is-quiet" data-act="noop" data-k="ro">Original ' + IC.ext + "</button>" +
      '<button class="sl-b sl-icon" data-act="close-reader" data-k="rc" aria-label="Close">' + IC.close + "</button></div>" +
      '<div class="rd-scroll" tabindex="0" data-k="rd"><div class="rd-grid">' + cells + "</div></div></div>";
  }

  /* ---------- library: kept and saved articles, with search ---------- */
  function mark(text, q, cut) {
    var i = text.toLowerCase().indexOf(q.toLowerCase());
    if (i < 0) return null;
    var a = 0, z = text.length;
    if (cut) {
      a = Math.max(0, i - 48); z = Math.min(text.length, i + q.length + 72);
      if (a > 0) { var sp = text.indexOf(" ", a); if (sp > -1 && sp < i) a = sp + 1; }
      if (z < text.length) { var ep = text.lastIndexOf(" ", z); if (ep > i + q.length) z = ep; }
    }
    return (a > 0 ? "… " : "") + esc(text.slice(a, i)) + '<mark class="lb-hit">' + esc(text.slice(i, i + q.length)) + "</mark>" + esc(text.slice(i + q.length, z)) + (z < text.length ? " …" : "");
  }
  function bodyText(it) {
    var b = BODY[it.id];
    return b ? b.paras.map(function (p) { return plain(p.h); }).join(" ") : LEDE[it.id] || "";
  }
  function found(it, q) {
    var low = q.toLowerCase();
    function has(x) { return x.toLowerCase().indexOf(low) > -1; }
    if (has(it.head)) return { head: mark(it.head, q) };
    if (has(it.orig) || has(it.topic) || has(it.sub) || has(it.source)) return {};
    if (has(it.sum)) return { snip: '<span class="lb-snip"><span class="sl-meta">AI summary · </span>' + mark(it.sum, q, true) + "</span>" };
    var t = bodyText(it);
    if (has(t)) return { snip: '<span class="lb-snip is-source">' + mark(t, q, true) + "</span>" };
    return null;
  }
  function libList(s) {
    var q = (s.q || "").trim();
    var pool = all();
    pool = pool.filter(function (it) { return it.kind !== "primer"; }).concat(pool.filter(function (it) { return it.kind === "primer"; }));
    return pool.filter(function (it) {
      if (s.dismissed && s.dismissed[it.id]) return false;
      if (s.scope !== "all" && !isKept(it, s) && s.removed !== it.id) return false;
      return !q || !!found(it, q);
    });
  }
  function libBody(s) {
    var q = (s.q || "").trim(), list = libList(s), kept = s.scope !== "all";
    if (!list.length) {
      if (!q) return '<p class="lb-msg">' + (kept ? "<b>Nothing kept yet.</b> Press B on an article, or use Keep, and it stays here until you remove it." : "<b>No saved articles yet.</b> They appear here after the first update.") + "</p>";
      return '<p class="lb-msg" role="status"><b>No ' + (kept ? "kept" : "saved") + " articles match “" + esc(q) + "”.</b> Search covers articles on this computer, not the web.</p>" +
        '<p class="lb-msg">' + (kept ? '<button class="sl-b sl-btn" data-act="scope" data-v="all" data-k="lb-wide">Search all saved</button>' : '<button class="sl-b sl-btn" data-act="clear-q" data-k="lb-clear">Clear search</button>') + "</p>";
    }
    return '<p class="sl-meta lb-count" role="status">' + list.length + (kept ? " kept" : " saved on this computer") + (q ? " · matching “" + esc(q) + "”" : "") + '</p><ul class="lb-list">' +
      list.map(function (it) {
        if (s.removed === it.id && !isKept(it, s)) {
          return '<li class="sl-row sl-gone" data-row="' + it.id + '">Removed from Kept. <button class="sl-b sl-link" data-act="keep" data-k="lk-' + it.id + '">Undo</button></li>';
        }
        var f = q ? found(it, q) : {};
        return '<li class="lb-row" data-row="' + it.id + '"><button class="sl-b lb-item" data-act="read-lib" data-k="li-' + it.id + '"><span class="sl-meta">' +
          it.topic.toUpperCase() + " · " + it.source + " · " + it.date + tags(it, s, "ready", kept) + '</span><span class="sl-title">' + (f.head || it.head) + "</span>" + (f.snip || "") + "</button>" +
          keepBtn(it, s, "lk-") + "</li>";
      }).join("") + "</ul>";
  }
  function library(s, isStatic) {
    function sc(v, label) { return '<button class="sl-b" data-act="scope" data-v="' + v + '" data-k="lb-s-' + v + '" aria-pressed="' + ((s.scope === "all" ? "all" : "kept") === v) + '">' + label + "</button>"; }
    return '<div class="rd lb' + (isStatic ? " is-static" : "") + '" role="dialog" aria-label="Sill library">' +
      '<div class="rd-bar"><span class="rd-bar-title">Library</span>' + (isStatic ? "" : '<button class="sl-b sl-icon" data-act="close-library" data-k="lbc" aria-label="Close">' + IC.close + "</button>") + "</div>" +
      '<div class="rd-scroll"><div class="lb-tools"><input class="lb-q" type="search" data-ctl="q" data-k="lb-q" aria-label="Search saved articles" placeholder="Search saved articles" value="' + esc(s.q || "") + '">' +
      '<span class="seg" role="group" aria-label="Show">' + sc("kept", "Kept") + sc("all", "All saved") + '</span></div><div class="lb-body">' + libBody(s) + "</div></div></div>";
  }

  /* ---------- settings ---------- */
  var DEF = { t_macro: "Normal", t_fin: "Normal", t_ai: "More", t_tech: "Normal", t_quant: "More", primers: "Sometimes", nearby: "Some", why: true,
    l_quant: "New to this", l_macro: "Comfortable", l_ai: "Confident", m_alg: true, m_stat: true, m_calc: false, m_lin: false, stretch: true, explain: "Key terms",
    every: "4 h", count: 5, wake: true, replace: "When I am away", pause: false, edge: "Right", login: false, ceiling: 16, wallhop: true, free: true };
  function settings(s) {
    var v = s.vals || {};
    function val(k) { return k in v ? v[k] : DEF[k]; }
    function seg(k, opts) {
      return '<span class="seg" role="group">' + opts.map(function (o) {
        return '<button class="sl-b" data-act="seg" data-name="' + k + '" data-v="' + o + '" data-k="sg-' + k + "-" + o + '" aria-pressed="' + (val(k) === o) + '">' + o + "</button>";
      }).join("") + "</span>";
    }
    function sw(k, label) { return '<input class="st-sw" type="checkbox" role="switch" data-name="' + k + '" data-k="sw-' + k + '" aria-label="' + label + '"' + (val(k) ? " checked" : "") + ">"; }
    function chk(k, label) { return '<label class="st-check"><input type="checkbox" data-name="' + k + '" data-k="ck-' + k + '"' + (val(k) ? " checked" : "") + ">" + label + "</label>"; }
    function num(k, label, min, max) { return '<input class="st-num" type="number" min="' + min + '" max="' + max + '" data-name="' + k + '" data-k="nm-' + k + '" aria-label="' + label + '" value="' + val(k) + '">'; }
    function r(label, help, ctl) { return '<div class="st-row"><div><div class="st-lab">' + label + "</div>" + (help ? '<p class="st-help">' + help + "</p>" : "") + '</div><div class="st-ctl">' + ctl + "</div></div>"; }
    var lmh = ["Less", "Normal", "More"], lv = ["New to this", "Comfortable", "Confident"];
    var tabs = [["interests", "Interests"], ["level", "Reading level"], ["updates", "Updates"], ["general", "General"], ["advanced", "Advanced"]];
    var tab = s.tab || "interests", body = "", off = s.status === "off";
    if (tab === "interests") {
      body = r("Macroeconomics", "", seg("t_macro", lmh)) + r("Finance and markets", "", seg("t_fin", lmh)) + r("AI", "", seg("t_ai", lmh)) +
        r("Technology", "", seg("t_tech", lmh)) + r("Quantitative finance", "", seg("t_quant", lmh)) +
        r("Add a topic", "Plain words work: semiconductors, game theory, energy markets.", '<input class="st-txt" type="text" data-k="addt" aria-label="New topic" placeholder="Topic"><button class="sl-b sl-btn" data-act="noop" data-k="addb">Add</button>') +
        r("Neighbouring subjects", "Some: about one article per selection from a subject next to yours. The why-line names the neighbour.", seg("nearby", ["Off", "Some", "More"])) +
        r("Evergreen primers", "At most one per selection, tied to a current story when possible.", seg("primers", ["Off", "Sometimes", "Often"])) +
        r("Show why an article was picked", "One line under each quick summary.", sw("why", "Show why an article was picked"));
    } else if (tab === "level") {
      body = r("Quantitative finance", "", seg("l_quant", lv)) + r("Macroeconomics and finance", "", seg("l_macro", lv)) + r("AI and technology", "", seg("l_ai", lv)) +
        r("Math I can follow", "Notes and primers stay inside what is ticked.", chk("m_alg", "Algebra") + chk("m_stat", "Statistics") + chk("m_calc", "Calculus") + chk("m_lin", "Linear algebra")) +
        r("Stretch reading", "Include one article a step above my level, with extra notes.", sw("stretch", "Stretch reading")) +
        r("Notes in the reader", "Notes can also be switched off per article with N.", seg("explain", ["Off", "Key terms", "Detailed"]));
    } else if (tab === "updates") {
      body = r("Update every", "While the computer is awake.", seg("every", ["2 h", "4 h", "6 h", "8 h"])) +
        r("Articles per update", "", num("count", "Articles per update", 3, 8)) +
        r("Catch up after sleep", "If an update was missed while asleep, run one after waking.", sw("wake", "Catch up after sleep")) +
        r("Swap in a new selection", "Sill never replaces articles while the pointer or keyboard focus is on it.", seg("replace", ["When I am away", "Only when I ask"])) +
        r("Pause updates", "Saved articles stay readable.", sw("pause", "Pause updates"));
    } else if (tab === "general") {
      body = r("Shelf edge", "Which side of the primary monitor the shelf sits on.", seg("edge", ["Left", "Right"])) +
        r("Start Sill when I log in", "Off until you turn it on. Sill then starts with the desktop and shows nothing but the shelf.", sw("login", "Start Sill when I log in")) +
        r("Shortcut to focus Sill", "Shows the desktop and moves keyboard focus to the shelf.", '<span class="sl-meta">Super + Shift + R</span><button class="sl-b sl-btn" data-act="noop" data-k="shc">Change</button>');
    } else {
      body = r("Daily processing ceiling", "Model calls Sill may make per day, across Claude and Codex. Recent updates used about 3 each. Different selection uses saved articles first.", num("ceiling", "Daily processing ceiling", 2, 64)) +
        r("Used today by Sill", "Sill's own count across both. It cannot see the overall usage of either plan.", '<span class="st-stack"><span class="sl-meta">6 of ' + val("ceiling") + '</span><span class="sl-meta">Claude 5 · Codex 1</span></span><span class="st-meter" role="img" aria-label="6 of ' + val("ceiling") + ' used"><i style="width:' + Math.min(100, 600 / val("ceiling")) + '%"></i></span>') +
        r("Models", off ? "Summaries are off until one of these is signed in. Sign in from a terminal with either CLI, then check again." : "Sill writes with Claude first and uses Codex when Claude is unavailable. Each article records which one wrote its summary.",
          '<span class="st-stack"><span class="sl-meta">Claude Sonnet · ' + (off ? "signed out" : "signed in · used first") + '</span><span class="sl-meta">GPT-6.1 Terra via Codex · ' + (off ? "signed out" : "signed in · fallback") + "</span></span>" +
          (off ? '<button class="sl-b sl-btn" data-act="noop" data-k="chk">Check again</button>' : "")) +
        r("Full-text retrieval", "Sends the article's address to Wallhop to fetch the full text. Not every article can be retrieved. When it fails, Sill shows the excerpt and looks for readable coverage of the same story.", sw("wallhop", "Full-text retrieval")) +
        r("Prefer freely readable sources", "", sw("free", "Prefer freely readable sources")) +
        r("Saved articles", "142 MB on this computer. Clear removes saved articles. Kept ones stay.", '<button class="sl-b sl-btn" data-act="noop" data-k="clr">Clear</button>');
    }
    return '<div class="st" role="dialog" aria-label="Sill settings"><div class="st-tabs" role="tablist">' + tabs.map(function (t) {
      return '<button class="sl-b st-tab" role="tab" data-act="tab" data-v="' + t[0] + '" data-k="tab-' + t[0] + '" aria-selected="' + (tab === t[0]) + '">' + t[1] + "</button>";
    }).join("") + (s.view === "settings" ? "" : '<button class="sl-b sl-icon" data-act="close-settings" data-k="stc" aria-label="Close">' + IC.close + "</button>") +
      '</div><div class="st-body" role="tabpanel">' + body + "</div></div>";
  }

  /* ---------- desktop mock and the two rejected directions ---------- */
  function desktop(wall, inner) {
    return '<div class="dk dk-' + (wall || "simple") + '"><div class="dk-bar"><span>Activities</span><span>Fri 13 Nov  2:14 PM</span><span>Fedora</span></div>' + inner +
      '<p class="dk-cap">Sample content: stories and sources are invented. Layer order: wallpaper, Sill, your windows.</p></div>';
  }
  function win() {
    return '<div class="dk-win"><div class="dk-win-bar">Text Editor</div><p>An ordinary window. It covers Sill the same way it covers the wallpaper. Sill never raises itself.</p></div>';
  }
  function broadsheet() {
    var l = A[0];
    return '<section class="bs" aria-label="Direction B: Broadsheet"><header class="bs-mast"><span class="bs-name">Sill</span><span class="sl-meta">Friday 13 November · Updated 2:10 pm</span></header>' +
      '<div class="bs-lead"><span class="sl-meta">' + l.topic.toUpperCase() + " · " + l.source + " · " + l.age + '</span><h2 class="bs-h1">' + l.head + '</h2><p class="bs-sum">' + l.sum + "</p></div>" +
      '<div class="bs-grid">' + A.slice(1).map(function (it) { return '<div><span class="sl-meta">' + it.topic.toUpperCase() + " · " + it.age + '</span><span class="sl-title">' + it.head + "</span></div>"; }).join("") + "</div></section>";
  }
  function ledge() {
    var l = A[0];
    return '<section class="lg" aria-label="Direction C: Ledge"><span class="sl-mark">Sill</span><span class="sl-meta">1 of 5 · ' + l.topic.toUpperCase() + " · " + l.source + '</span><span class="lg-title">' + l.head + "</span>" +
      '<span class="sl-icon">' + IC.prev + '</span><span class="sl-icon">' + IC.next + '</span><span class="sl-icon">' + IC.chev + "</span></section>";
  }
  var DIRS = {
    a: "A · Shelf. A 380px column on one edge. Five headlines, summaries open in place. Recommended.",
    b: "B · Broadsheet. A front page across the middle of the desktop, lead summary always visible.",
    c: "C · Ledge. One line along the bottom edge, one story at a time."
  };

  /* ---------- interactive mount ---------- */
  function mount(root, opt) {
    var s = { view: "desktop", wall: "simple", status: "ok", set: "A", open: null, fb: null, fbDone: null, dismissed: {}, reader: null, notes: true, term: null,
      rtheme: "paper", settings: false, tab: "interests", win: false, dir: "a", controls: null, vals: {},
      kept: { l1: true, l3: true, l4: true }, library: false, q: "", scope: "kept", from: null, removed: null };
    for (var k in opt) s[k] = opt[k];
    var timer = null;

    function pressed(act, v, cur, label) { return '<button class="sl-b" data-act="' + act + '" data-v="' + v + '" data-k="px-' + act + "-" + v + '" aria-pressed="' + (cur === v) + '">' + label + "</button>"; }
    function controls() {
      if (!s.controls) return "";
      var h = "";
      if (s.controls.indexOf("dir") > -1) h += '<span class="px-g">Direction <span class="seg">' + pressed("dir", "a", s.dir, "A · Shelf") + pressed("dir", "b", s.dir, "B · Broadsheet") + pressed("dir", "c", s.dir, "C · Ledge") + "</span></span>";
      if (s.controls.indexOf("wall") > -1) h += '<span class="px-g">Wallpaper <span class="seg">' + pressed("wall", "simple", s.wall, "Simple") + pressed("wall", "busy", s.wall, "Busy") + "</span></span>";
      if (s.controls.indexOf("status") > -1) h += '<label>State <select data-ctl="status" data-k="px-status">' + Object.keys(STATUS).map(function (x) { return '<option value="' + x + '"' + (s.status === x ? " selected" : "") + ">" + STATUS_NAMES[x] + "</option>"; }).join("") + "</select></label>";
      if (s.controls.indexOf("win") > -1) h += '<span class="px-g"><span class="seg">' + pressed("win", "on", s.win ? "on" : "off", "Window on top") + "</span></span>";
      if (s.controls.indexOf("dir") > -1) h += "<span>" + DIRS[s.dir] + "</span>";
      if (s.controls.indexOf("keys") > -1) h += "<span>Keys in the shelf: ↑ ↓ move · → summary · Enter read · + − feedback · B keep · X hide · R different selection · L library · / search</span>";
      return '<div class="px-ctl">' + h + "</div>";
    }
    function view() {
      if (s.view === "shelf") return controls() + '<div class="px-pad">' + shelf(s) + "</div>";
      if (s.view === "reader") return reader(item(s.reader), s, true);
      if (s.view === "library") return s.reader ? reader(item(s.reader), s, true) : library(s, true);
      if (s.view === "settings") return '<div class="px-pad">' + settings(s) + "</div>";
      var inner = s.view === "directions" && s.dir === "b" ? broadsheet() : s.view === "directions" && s.dir === "c" ? ledge() : '<div class="dk-shelf' + (s.vals.edge === "Left" ? " is-left" : "") + '">' + shelf(s) + "</div>";
      if (s.win) inner += win();
      if (s.library && !s.reader) inner += library(s);
      if (s.reader) inner += reader(item(s.reader), s);
      if (s.settings) inner += '<div class="dk-modal">' + settings(s) + "</div>";
      return controls() + desktop(s.wall, inner);
    }
    function render() {
      var a = document.activeElement, k = a && root.contains(a) ? a.getAttribute("data-k") : null;
      if (s._focus) { k = s._focus; s._focus = null; }
      if (!k && s.reader && s._up && a && (a === document.body || root.contains(a))) k = "rd";
      s._up = true;
      var sc = root.querySelector(".rd-scroll"), top = sc ? sc.scrollTop : 0;
      root.innerHTML = view();
      s._fresh = false;
      sc = root.querySelector(".rd-scroll");
      if (sc && !s._top) sc.scrollTop = top;
      s._top = false;
      if (k) {
        var el = k === "lb-first" ? root.querySelector(".lb-item") || root.querySelector('[data-k="lb-q"]')
          : root.querySelector('[data-k="' + k + '"]') || (s.reader ? root.querySelector('[data-k="rd"]') : null);
        if (el) el.focus({ preventScroll: true });
      }
    }
    function later(status) {
      clearTimeout(timer);
      timer = setTimeout(function () { if (s.status === "updating") { s.status = status; render(); } }, 1800);
    }
    function ids(list) { return list.map(function (x) { return x.id; }); }
    function run(act, id, v) {
      var list = s.from === "library" ? libList(s) : s.set === "B" ? B : A, i;
      var canLib = s.view === "desktop" || s.view === "library";
      switch (act) {
        case "toggle": s.open = s.open === id ? null : id; s._fresh = !!s.open; s.fb = null; s.fbDone = null; break;
        case "read": if (s.view !== "desktop") { s.open = id; break; } s.reader = id; s.from = null; s.term = null; s._focus = "rd"; s._top = true; break;
        case "read-lib": s.reader = id; s.from = "library"; s.term = null; s._focus = "rd"; s._top = true; break;
        case "fb-more": case "fb-less": s.fb = { id: id, dir: act === "fb-more" ? "more" : "less" }; s.fbDone = null; s._focus = "c-" + id + "-0"; break;
        case "fb-pick": s.fbDone = { id: id, text: /^Too/.test(v) ? v.toLowerCase() + " for me" : (s.fb.dir === "more" ? "more " : "less ") + (/^This/.test(v) ? "at this difficulty" : v) }; s.fb = null; s._focus = "fu-" + id; break;
        case "fb-undo": s.fbDone = null; s._focus = "m-" + id; break;
        case "dismiss": s.dismissed[id] = true; if (s.open === id) s.open = null; s._focus = "u-" + id; break;
        case "undo-dismiss": delete s.dismissed[id]; s._focus = "h-" + id; break;
        case "keep":
          id = id || s.reader; if (!id) return;
          s.kept[id] = !s.kept[id];
          i = !s.reader && (s.library || s.view === "library");
          s.removed = i && !s.kept[id] && s.scope !== "all" ? id : null;
          if (i) s._focus = "lk-" + id;
          break;
        case "library": if (!canLib) return; s.library = true; s.reader = null; s._focus = "lb-first"; break;
        case "search": if (!canLib) return; s.library = true; s.reader = null; s.from = null; s.scope = "all"; s._focus = "lb-q"; break;
        case "close-library": s.library = false; s.q = ""; s.removed = null; s._focus = "lib"; break;
        case "scope": s.scope = v; s.removed = null; s._focus = "lb-s-" + v; break;
        case "clear-q": s.q = ""; s._focus = "lb-q"; break;
        case "swap":
          if (s.set === "A") { s.set = "B"; s.open = null; s.note = "Showing 5 saved articles you had not seen."; }
          else { s.note = null; s.status = "updating"; later("ready"); }
          break;
        case "show-new": s.set = "A"; s.status = "ok"; s.note = null; s.open = null; s.dismissed = {}; break;
        case "retry": if (s.status === "firstoffline") { s.status = "first"; break; } s.status = "updating"; later("ready"); break;
        case "settings": s.settings = true; s._focus = "tab-" + s.tab; break;
        case "settings-adv": s.settings = true; s.tab = "advanced"; s._focus = "tab-advanced"; break;
        case "close-settings": s.settings = false; s._focus = "set"; break;
        case "close-reader": case "lib-back":
          if (s.from === "library") { s._focus = "li-" + s.reader; s.reader = null; s.from = null; }
          else if (s.view === "desktop") { s._focus = "h-" + s.reader; s.reader = null; }
          break;
        case "notes": s.notes = !s.notes; break;
        case "term": s.term = s.term === v ? null : v; break;
        case "tab": s.tab = v; break;
        case "prev": case "next":
          i = ids(list).indexOf(s.reader);
          if (i < 0) { list = all(); i = ids(list).indexOf(s.reader); }
          s.reader = list[(i + (act === "next" ? 1 : list.length - 1)) % list.length].id; s.term = null; s._top = true; break;
        case "rtheme": s.rtheme = s.rtheme === "ink" ? "paper" : "ink"; break;
        case "wall": s.wall = v; break;
        case "dir": s.dir = v; break;
        case "win": s.win = !s.win; break;
        case "seg": s.vals[id] = v; break;
        default: return;
      }
      render();
    }
    root.addEventListener("click", function (e) {
      var b = e.target.closest("[data-act]");
      if (!b || b.disabled || !root.contains(b)) return;
      var r = b.closest("[data-row]");
      run(b.getAttribute("data-act"), b.getAttribute("data-name") || (r ? r.getAttribute("data-row") : null), b.getAttribute("data-v"));
    });
    root.addEventListener("change", function (e) {
      var t = e.target;
      if (t.getAttribute("data-ctl") === "status") { clearTimeout(timer); s.status = t.value; s.note = null; s.open = null; render(); return; }
      var n = t.getAttribute("data-name");
      if (n) { s.vals[n] = t.type === "checkbox" ? t.checked : t.type === "number" ? Number(t.value) || DEF[n] : t.value; if (t.type === "number") render(); }
    });
    root.addEventListener("input", function (e) {
      if (e.target.getAttribute("data-ctl") !== "q") return;
      s.q = e.target.value; s.removed = null;
      var b = root.querySelector(".lb-body");
      if (b) b.innerHTML = libBody(s);
    });
    root.addEventListener("keydown", function (e) {
      var t = e.target, key = e.key, r, id;
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      if (t.getAttribute("data-ctl") === "q") {
        if (key === "Escape") { e.preventDefault(); if (s.q) run("clear-q"); else if (s.view === "desktop") run("close-library"); }
        else if (key === "Enter" || key === "ArrowDown") { var f = root.querySelector(".lb-item"); if (f) { e.preventDefault(); f.focus(); } }
        return;
      }
      if (/^(INPUT|SELECT|TEXTAREA)$/.test(t.tagName)) return;
      if (key === "Escape") { if (s.settings) run("close-settings"); else if (s.reader) run("close-reader"); else if (s.library && s.view === "desktop") run("close-library"); return; }
      if (key === "/") { e.preventDefault(); run("search"); return; }
      if (t.closest(".lb")) {
        r = t.closest("[data-row]");
        var its = [].slice.call(root.querySelectorAll(".lb-item")), li = r ? its.indexOf(r.querySelector(".lb-item")) : -1;
        if (key === "ArrowDown" || key === "j") { e.preventDefault(); (its[li + 1] || its[li] || its[0]).focus(); }
        else if (key === "ArrowUp" || key === "k") { e.preventDefault(); if (li <= 0) root.querySelector('[data-k="lb-q"]').focus(); else its[li - 1].focus(); }
        else if ((key === "b" || key === "B") && r) run("keep", r.getAttribute("data-row"));
        return;
      }
      if (t.closest(".rd")) {
        if (key === "n" || key === "N") run("notes");
        else if (key === "j" || key === "J") run("next");
        else if (key === "k" || key === "K") run("prev");
        else if (key === "b" || key === "B") run("keep");
        return;
      }
      var sh = t.closest(".sl-shelf");
      r = t.closest(".sl-row");
      if (!sh) return;
      if (key === "l" || key === "L") { run("library"); return; }
      if (key === "r" || key === "R") { var sb = sh.querySelector('[data-act="swap"]'); if (sb && !sb.disabled) { s._focus = "swap"; run("swap"); } return; }
      if (!r || !r.getAttribute("data-row") || r.classList.contains("sl-gone")) return;
      id = r.getAttribute("data-row");
      var heads = [].slice.call(sh.querySelectorAll(".sl-head")), i = heads.indexOf(r.querySelector(".sl-head"));
      if (key === "ArrowDown" || key === "j") { e.preventDefault(); (heads[i + 1] || heads[i]).focus(); }
      else if (key === "ArrowUp" || key === "k") { e.preventDefault(); (heads[i - 1] || heads[i]).focus(); }
      else if (key === "ArrowRight") { e.preventDefault(); if (s.open !== id) run("toggle", id); }
      else if (key === "ArrowLeft") { e.preventDefault(); if (s.open === id) { s._focus = "h-" + id; run("toggle", id); } }
      else if (key === "+" || key === "=") { s.open = id; run("fb-more", id); }
      else if (key === "-") { s.open = id; run("fb-less", id); }
      else if (key === "b" || key === "B") run("keep", id);
      else if (key === "x" || key === "X") run("dismiss", id);
    });
    render();
    return s;
  }

  window.Sill = { mount: mount, shelf: shelf, row: row, reader: reader, library: library, settings: settings, desktop: desktop, items: A, spare: B, statuses: STATUS_NAMES };
})();
