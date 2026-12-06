"""IEA — International Energy Agency: emergency stock rules and collective actions.

Discovery: the news listing (iea.org/news), server-rendered, two pages. Each
card is an <article> holding a category label, a title link under /news/ and
a date ("17 November 2026"). robots.txt disallows only /search.

The IEA runs the emergency response system of its members: the 90-day
stockholding obligation and the collective actions that release stocks. It
announces those, and the ministerial and governing-board decisions on oil
security, in this listing, among a much larger flow of reports, podcasts and
events. The shared oil title filter keeps the first and drops the second;
market reports and outlooks are commentary, not rules, and are dropped too.
"""
from __future__ import annotations

import re
from datetime import datetime
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from core import (Candidate, QuietRun, UpstreamUnavailable, get_with_retry,
                  html_to_text, slugify, MAX_CONTENT_CHARS)
from sources.oil_common import REGION, title_in_scope  # noqa: F401

INSTITUTION = "IEA (International Energy Agency)"
DOCUMENT_TYPE = "REGULATOR"

BASE = "https://www.iea.org"
LISTING = f"{BASE}/news"
PAGES = 2

_DATE = re.compile(r"(\d{1,2} [A-Z][a-z]+ 20\d{2})\s*$")


def _date(text: str) -> str | None:
    m = _DATE.search(text)
    if not m:
        return None
    try:
        return datetime.strptime(m.group(1), "%d %B %Y").date().isoformat()
    except ValueError:
        return None


def discover(session):
    found: dict[str, Candidate] = {}
    seen = 0
    for page in range(1, PAGES + 1):
        r = get_with_retry(session, LISTING, timeout=45,
                           params={"page": page} if page > 1 else None)
        soup = BeautifulSoup(r.text, "html.parser")
        for a in soup.select('article a[href^="/news/"]'):
            # The card also carries a category label ("Oil", "Energy Security");
            # the title proper is the heading inside the link.
            heading = a.select_one('[class*="__title"]') or a.find(["h2", "h3", "h4", "h5"])
            if not heading:
                continue
            title = " ".join(heading.get_text(" ", strip=True).split())
            if len(title) < 12:
                continue
            seen += 1
            if not title_in_scope(title):
                continue
            card = a.find_parent("article")
            when = card.select_one('[class*="__date"]')
            href = a["href"].split("?")[0]
            sid = f"oil-iea-{slugify(href.rstrip('/').split('/')[-1])}"
            found.setdefault(sid, Candidate(
                sid, title,
                _date(" ".join((when or card).get_text(" ", strip=True).split())),
                urljoin(BASE, href)))
    if not seen:
        raise UpstreamUnavailable("IEA news listing carried no article cards (layout may have changed)")
    if not found:
        raise QuietRun("No oil-security item among the newest IEA news", seen=seen)
    return LISTING, list(found.values())


def is_out_of_scope(candidate: Candidate) -> bool:
    return not title_in_scope(candidate.title)


def fetch_content(session, candidate: Candidate) -> str:
    r = get_with_retry(session, candidate.url, timeout=45)
    soup = BeautifulSoup(r.text, "html.parser")
    if not candidate.publication_date:
        t = soup.find("time", datetime=True)
        if t and re.match(r"\d{4}-\d{2}-\d{2}", t["datetime"]):
            candidate.publication_date = t["datetime"][:10]
    main = soup.find("main") or soup.find("article") or soup
    return html_to_text(main)[:MAX_CONTENT_CHARS]
