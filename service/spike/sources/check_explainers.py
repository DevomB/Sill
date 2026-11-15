"""Check candidate explainer indexes: does a plain GET list explainers, and is their text retrievable?

Explainers are evergreen pages that feeds do not carry, so each source is an
index page plus the path its explainer links share. Facts only are written.
"""
from __future__ import annotations

import html.parser
import json
import sys
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

import check_sources as cs

INDEXES = [
    {"id": "boe-explainers", "name": "Bank of England, Explainers", "kind": "primary", "areas": ["macro", "finance"],
     "url": "https://www.bankofengland.co.uk/explainers", "link_contains": "/explainers/"},
    {"id": "rba-explainers", "name": "Reserve Bank of Australia, Explainers", "kind": "primary", "areas": ["macro", "finance"],
     "url": "https://www.rba.gov.au/education/resources/explainers/", "link_contains": "/education/resources/explainers/"},
    {"id": "ecb-explainers", "name": "European Central Bank, Explainers", "kind": "primary", "areas": ["macro", "finance"],
     "url": "https://www.ecb.europa.eu/ecb-and-you/explainers/html/index.en.html", "link_contains": "/explainers/tell-me"},
    {"id": "boc-explainers", "name": "Bank of Canada, Explainers", "kind": "primary", "areas": ["macro", "finance"],
     "url": "https://www.bankofcanada.ca/publications/the-economy-plain-and-simple/", "link_contains": "bankofcanada.ca/20"},
    {"id": "imf-back-to-basics", "name": "IMF Finance & Development, Back to Basics", "kind": "primary", "areas": ["macro", "finance"],
     "url": "https://www.imf.org/en/Publications/fandd/Series/Back-to-Basics", "link_contains": "/fandd/issues/"},
    {"id": "fed-faqs", "name": "Federal Reserve Board, FAQs", "kind": "primary", "areas": ["macro", "finance"],
     "url": "https://www.federalreserve.gov/faqs.htm", "link_contains": "/faqs/"},
    {"id": "stlouisfed-page-one", "name": "St. Louis Fed, Page One Economics", "kind": "primary", "areas": ["macro", "finance"],
     "url": "https://www.stlouisfed.org/publications/page-one-economics", "link_contains": "/page-one-economics/"},
    {"id": "investor-gov", "name": "US SEC, Investor.gov", "kind": "primary", "areas": ["finance"],
     "url": "https://www.investor.gov/introduction-investing", "link_contains": "/introduction-investing/"},
    {"id": "bls-beyond-numbers", "name": "US BLS, Beyond the Numbers", "kind": "primary", "areas": ["macro"],
     "url": "https://www.bls.gov/opub/btn/", "link_contains": "/opub/btn/volume"},
    {"id": "gao-spotlights", "name": "US GAO, Science & Tech Spotlights", "kind": "primary", "areas": ["tech", "ai"],
     "url": "https://www.gao.gov/science-technology", "link_contains": "/products/gao-"},
    {"id": "crs-in-focus", "name": "US Congressional Research Service", "kind": "research", "areas": ["macro", "finance", "tech", "ai"],
     "url": "https://www.congress.gov/crs-products", "link_contains": "/crs-product/"},
    {"id": "uk-post-notes", "name": "UK Parliament POST, POSTnotes", "kind": "research", "areas": ["tech", "ai"],
     "url": "https://post.parliament.uk/type/postnote/", "link_contains": "post.parliament.uk/research-briefings/"},
    {"id": "nist-ai", "name": "NIST, AI topics", "kind": "primary", "areas": ["ai"],
     "url": "https://www.nist.gov/artificial-intelligence", "link_contains": "/artificial-intelligence/"},
    {"id": "royal-society-ml", "name": "The Royal Society, Machine learning", "kind": "research", "areas": ["ai"],
     "url": "https://royalsociety.org/news-resources/projects/machine-learning/", "link_contains": "/machine-learning/"},
    {"id": "mit-explained", "name": "MIT News, Explained", "kind": "research", "areas": ["ai", "tech", "quant"],
     "url": "https://news.mit.edu/topic/explained", "link_contains": "news.mit.edu/20"},
    {"id": "finra-insights", "name": "FINRA, Investor Insights", "kind": "primary", "areas": ["finance", "quant"],
     "url": "https://www.finra.org/investors/insights", "link_contains": "/investors/insights/"},
    {"id": "cftc-learn", "name": "US CFTC, Learn and Protect", "kind": "primary", "areas": ["finance", "quant"],
     "url": "https://www.cftc.gov/LearnAndProtect/AdvisoriesAndArticles/index.htm", "link_contains": "/LearnAndProtect/AdvisoriesAndArticles/"},
    {"id": "frbsf-doctor-econ", "name": "San Francisco Fed, Dr. Econ", "kind": "primary", "areas": ["macro", "finance"],
     "url": "https://www.frbsf.org/research-and-insights/publications/doctor-econ/", "link_contains": "/doctor-econ/20"},
    {"id": "nyfed-fedpoints", "name": "New York Fed, explainers", "kind": "primary", "areas": ["macro", "finance"],
     "url": "https://www.newyorkfed.org/aboutthefed/fedpoints.html", "link_contains": "/aboutthefed/fedpoint/"},
    {"id": "cbo-explainers", "name": "Congressional Budget Office, budget primers", "kind": "primary", "areas": ["macro"],
     "url": "https://www.cbo.gov/topics/budget", "link_contains": "/publication/"},
]


class _Links(html.parser.HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.hrefs: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            href = dict(attrs).get("href")
            if href:
                self.hrefs.append(href)


def main() -> None:
    out = []
    print(f"{'id':22s} {'idx':>4s} {'links':>5s}  sample pages (words/access)")
    for idx in INDEXES:
        status, raw, final = cs.fetch(idx["url"], cs.PAGE_MAX)
        fact = {k: idx[k] for k in ("id", "name", "kind", "areas", "url")} | {"index_status": status}
        links: list[str] = []
        if status == 200:
            p = _Links()
            try:
                p.feed(raw.decode("utf-8", "replace"))
            except Exception:
                pass
            seen = set()
            for h in p.hrefs:
                full = urllib.parse.urljoin(final, h).split("#")[0]
                if idx["link_contains"] in full and full.rstrip("/") != final.rstrip("/") and full not in seen:
                    seen.add(full)
                    links.append(full)
        fact["explainer_links"] = len(links)
        fact["pages"] = []
        for link in links[:2]:
            st, body, fin = cs.fetch(link, cs.PAGE_MAX)
            pf = cs.page_facts(body) if st == 200 else {"words": 0, "paragraphs": 0, "declared_free": None}
            pf["status"] = st
            pf["is_pdf"] = body[:5] == b"%PDF-"
            pf["access"] = cs.classify(pf["words"], pf["declared_free"], 0)
            fact["pages"].append(pf)
        out.append(fact)
        pages = " ".join(f"{p['words']}/{p['access']}" + ("/pdf" if p["is_pdf"] else "")
                         + ("" if p["status"] == 200 else f"[{p['status']}]") for p in fact["pages"])
        print(f"{idx['id']:22s} {status:>4d} {len(links):>5d}  {pages}")
    dest = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_name("checked-explainers.json")
    dest.write_text(json.dumps({"checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                "user_agent": cs.USER_AGENT, "indexes": out}, indent=1) + "\n")


if __name__ == "__main__":
    main()
