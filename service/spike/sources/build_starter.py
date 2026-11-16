"""Build the proposed starter source list from the checked facts.

A feed is proposed only if check_sources.py reached it with the honest user
agent, it parsed, and a plain GET returned full text for at least one sampled
page (or the feed itself carries the full text). Labels are the per-feed
defaults the rule-based ranker starts from: level 1 New to this, 2 Comfortable,
3 Confident; math is the hardest skill a typical item needs.
"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
# id: (label shown with the source, level, math, note)
PROPOSED = {
    # news reporting
    "bbc-business": ("News", 1, "none", ""), "bbc-technology": ("News", 1, "none", ""),
    "npr-economy": ("News", 1, "none", "Some items are short audio segments with little text."),
    "guardian-economics": ("News", 1, "none", "Feed mixes in opinion; items under /commentisfree/ need the Opinion label."),
    "guardian-business": ("News", 1, "none", "Same opinion caveat."), "guardian-technology": ("News", 1, "none", "Same opinion caveat."),
    "guardian-ai": ("News", 1, "none", "Same opinion caveat."),
    "cnbc-economy": ("News", 1, "none", ""), "cnbc-finance": ("News", 1, "none", ""), "cnbc-technology": ("News", 1, "none", ""),
    "pbs-economy": ("News", 1, "none", ""), "dw-business": ("News", 1, "none", ""), "cbc-business": ("News", 1, "none", ""),
    "euronews-business": ("News", 1, "none", ""), "france24-business": ("News", 1, "none", "One of two sampled pages was a short video item."),
    "axios": ("News", 1, "none", "Pages refuse the honest client, but the feed carries the full text."),
    "arstechnica": ("News", 2, "none", ""), "arstechnica-ai": ("News", 2, "none", ""),
    "techcrunch": ("News", 1, "none", ""), "techcrunch-ai": ("News", 1, "none", ""),
    "theregister": ("News", 2, "none", ""), "ieee-spectrum": ("News", 2, "algebra", ""), "ieee-spectrum-ai": ("News", 2, "algebra", ""),
    "mit-tech-review": ("News", 2, "none", "Metered site; the feed carries most of the text."),
    "wired": ("News", 1, "none", "Metered site; sampled pages were complete."),
    "quanta": ("News", 2, "algebra", "Science and mathematics, not finance. Long reads; fits the occasional longer slot."), "404media": ("News", 1, "none", ""),
    # primary sources
    "fed-press": ("Primary source", 2, "algebra", ""), "fed-speeches": ("Primary source", 3, "algebra", "Speeches run long."),
    "ecb-press": ("Primary source", 2, "algebra", "Feed has no summaries; items run long."),
    "boe-news": ("Primary source", 2, "algebra", ""), "boe-speeches": ("Primary source", 3, "algebra", ""),
    "bis-speeches": ("Primary source", 3, "algebra", ""), "bea-news": ("Primary source", 2, "statistics", "Low volume."),
    "boc-press": ("Primary source", 2, "algebra", "Low volume."), "nist-news": ("Primary source", 2, "none", "Low volume."),
    "deepmind-blog": ("Primary source", 2, "none", "A company's own account of its work."),
    "google-research": ("Primary source", 3, "linear_algebra", "A company's own account of its work."),
    "microsoft-research": ("Primary source", 3, "statistics", "A company's own account of its work."),
    "meta-engineering": ("Primary source", 3, "none", "A company's own account of its work."),
    "huggingface-blog": ("Primary source", 3, "linear_algebra", "Mixes company and community posts."),
    # research and opinion
    "fed-notes": ("Research", 3, "statistics", ""), "nyfed-liberty": ("Research", 2, "statistics", ""),
    "frbsf-all": ("Research", 2, "statistics", "Low volume."), "atlfed-macroblog": ("Research", 2, "statistics", "Low volume."),
    "bankunderground": ("Research", 3, "statistics", ""), "ecb-blog": ("Research", 2, "algebra", ""),
    "bis-research": ("Research", 3, "statistics", "Bulletins and papers, many on bank regulation. Repeats the working papers."), "bis-working-papers": ("Research", 3, "calculus", "Abstract pages; papers are PDFs."),
    "oecd-ecoscope": ("Research", 2, "statistics", ""), "rba-bulletin": ("Research", 2, "statistics", "Quarterly."),
    "nber-new": ("Research", 3, "calculus", "Abstracts only; papers are not free to everyone."),
    "arxiv-qfin-atom": ("Research", 3, "calculus", "Abstract in the feed; full text is HTML or PDF on arXiv. Each item carries arXiv's own category."),
    "arxiv-econ-atom": ("Research", 3, "calculus", "Economics broadly: theory, econometrics, game theory. Abstract in the feed. Each item carries arXiv's own category."),
    "apple-ml": ("Research", 3, "linear_algebra", ""), "bair-blog": ("Research", 3, "linear_algebra", "Low volume."),
    "mit-news-ai": ("Research", 2, "none", "A university's account of its own research."),
    "conversation-economy": ("Research and opinion", 1, "none", "Written by academics for general readers."),
    "conversation-tech": ("Research and opinion", 1, "none", "Written by academics for general readers."),
    "tax-foundation": ("Research and opinion", 2, "algebra", "A think tank with a stated viewpoint."),
}
# Reachable but left out, with the reason, so the user can overrule.
LEFT_OUT = {
    "npr-business": "sampled pages were short audio items", "npr-technology": "sampled pages were short audio items",
    "aljazeera-economy": "the only feed is all topics", "semafor-business": "the only feed is all topics",
    "marketwatch-top": "paid publication; pages returned an excerpt", "nyt-economy": "paid publication; pages returned an excerpt",
    "fortune": "metered; pages returned an excerpt", "project-syndicate": "metered; pages returned an excerpt",
    "theverge": "partly paid; one of two pages returned an excerpt", "piie": "pages returned an excerpt; feed dates lie in the future",
    "bis-press": "one item in the feed", "bls-latest": "article pages refuse the honest client (403)",
    "sec-press": "article pages refuse the honest client (403)", "cbo": "article pages refuse the honest client (403)",
    "gao-reports": "article pages refuse the honest client (403)", "gao-blog": "article pages refuse the honest client (403)",
    "openai-news": "article pages refuse the honest client (403)", "voxeu": "article pages refuse the honest client (403)",
    "abc-au-business": "article pages refuse the honest client (403)", "uk-post": "article pages refuse the honest client (403)",
    "epi": "feed is stale", "bruegel": "feed is stale", "boc-notes": "feed is stale", "rba-media": "one item; page returned an excerpt",
    "rba-speeches": "sampled page was missing", "cftc-press": "pages returned an excerpt", "eu-commission-press": "pages need JavaScript",
    "alphaarchitect": "an asset manager's teaching blog; may fall under the excluded educational blogs",
    "aws-ml-blog": "product tutorials; may fall under the excluded educational blogs", "nvidia-blog": "mostly product promotion",
    "arxiv-stat-ml-atom": "hundreds of papers a day with no rule that can rank them",
}

checked = json.loads((HERE / "checked.json").read_text())
facts = {f["id"]: f for f in checked["feeds"]}
out, problems = [], []
for fid, (label, level, math, note) in PROPOSED.items():
    f = facts.get(fid)
    if f is None or f["result"] != "ok":
        problems.append(f"{fid}: not reachable in this run")
        continue
    feed_text = f["median_feed_content_words"] >= 250 or f["median_summary_words"] >= 250
    if not feed_text and not any(p["access"] == "full" for p in f["pages"]) and fid not in ("nber-new", "arxiv-qfin-atom", "arxiv-econ-atom"):
        problems.append(f"{fid}: no full text in this run")
        continue
    out.append({"id": fid, "name": f["name"], "kind": f["kind"], "label": label, "areas": f["areas"], "feed": f["url"],
                "default_level": level, "default_math": math,
                "direct_access": f["direct_access"], "full_text_in_feed": feed_text,
                "items_last_7_days": f["items_last_7_days"], "note": note})
left = [{"id": i, "name": facts[i]["name"], "feed": facts[i]["url"], "reason": r} for i, r in LEFT_OUT.items() if i in facts]
unreachable = [{"id": f["id"], "name": f["name"], "feed": f["url"], "feed_status": f["feed_status"], "result": f["result"]}
               for f in checked["feeds"] if f["result"] != "ok"]
doc = {"checked_at": checked["summary"]["checked_at"], "user_agent": checked["summary"]["user_agent"],
       "proposed": out, "reachable_but_left_out": left, "unreachable": unreachable}
(HERE / "starter-sources.json").write_text(json.dumps(doc, indent=1) + "\n")
by_kind, by_area = {}, {}
for s in out:
    by_kind[s["kind"]] = by_kind.get(s["kind"], 0) + 1
    for a in s["areas"]:
        by_area[a] = by_area.get(a, 0) + 1
print(f"proposed {len(out)} feeds from {len({s['name'] for s in out})} publishers; by type {by_kind}; by area {by_area}")
print(f"items in the last 7 days across proposed feeds: {sum(s['items_last_7_days'] for s in out)}")
print(f"left out {len(left)}, unreachable {len(unreachable)}; problems: {problems or 'none'}")
unlisted = sorted(set(facts) - set(PROPOSED) - set(LEFT_OUT) - {u['id'] for u in unreachable})
print("reachable feeds with no decision:", unlisted or "none")
