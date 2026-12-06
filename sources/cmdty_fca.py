"""FCA — the UK Financial Conduct Authority, for the UK commodity derivatives
regime: position limits (set by trading venues under FCA rules since the 2025
reform), position reporting, the ancillary activities exemption, and the FCA's
supervision of the London metal, oil and soft-commodity venues.

Discovery: the FCA's two RSS feeds, publications (consultation papers, policy
statements, discussion papers) and news (press releases, statements). Both
carry a summary, so the shared commodity filter is applied to the title and
the opening of the summary. fca.org.uk's robots.txt disallows addresses with
a query string, which rules out its publication search; the feeds have none.

The FCA regulates all of UK finance, so nearly everything in the feeds is
about consumer credit, pensions and firms in administration. Commodity items
are a handful a year and most runs are quiet.

Content: the publication page, followed by the paper itself when the page
links one PDF under /publication/.
"""
from __future__ import annotations

from urllib.parse import urljoin

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable, extract_pdf_text,
                  get_with_retry, html_to_text, looks_like_pdf, MAX_CONTENT_CHARS)
from sources.commodities_common import REGION, rss_items, slugify, title_in_scope  # noqa: F401

INSTITUTION = "FCA (UK Financial Conduct Authority)"
DOCUMENT_TYPE = "REGULATOR"

BASE = "https://www.fca.org.uk"
FEEDS = (f"{BASE}/publications/rss.xml", f"{BASE}/news/rss.xml")
SUMMARY_CHARS = 400


def in_scope(title: str, summary: str = "") -> bool:
    return title_in_scope(title) or title_in_scope(f"{title}. {summary[:SUMMARY_CHARS]}")


def discover(session):
    seen = 0
    errors: list[str] = []
    found: dict[str, Candidate] = {}
    for feed in FEEDS:
        try:
            r = get_with_retry(session, feed, timeout=45)
        except CollectorError as exc:
            errors.append(str(exc))
            continue
        for item in rss_items(r.text):
            if not item["title"] or not item["link"].startswith(BASE):
                continue
            seen += 1
            if not in_scope(item["title"], item["description"]):
                continue
            path = item["link"][len(BASE):].strip("/")
            sid = f"cmdty-fca-{slugify(path.replace('/', '-'), 80)}"
            found.setdefault(sid, Candidate(sid, item["title"], item["date"], item["link"]))
    if not seen:
        raise UpstreamUnavailable(
            f"FCA feeds unreadable ({'; '.join(errors)[:300] or 'no items'})")
    if not found:
        raise QuietRun(f"no commodity-derivatives item among {seen} FCA feed entries", seen=seen)
    return " + ".join(FEEDS), list(found.values())


def fetch_content(session, candidate: Candidate) -> str:
    r = get_with_retry(session, candidate.url, timeout=45)
    soup = BeautifulSoup(r.text, "html.parser")
    node = soup.select_one(".region-content") or soup.find("main") or soup
    pdfs = [urljoin(BASE, a["href"]) for a in node.find_all("a", href=True)
            if "/publication/" in a["href"] and a["href"].lower().split("?")[0].endswith(".pdf")]
    parts = [html_to_text(node)]
    budget = MAX_CONTENT_CHARS - len(parts[0])
    if pdfs and budget > 2000:
        try:
            d = get_with_retry(session, pdfs[0], timeout=90)
            if looks_like_pdf(d):
                parts.append(extract_pdf_text(d.content, max_chars=budget))
        except CollectorError:
            pass
    return "\n\n".join(p for p in parts if p)[:MAX_CONTENT_CHARS]
