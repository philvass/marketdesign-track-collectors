"""CFTC — press releases of the US Commodity Futures Trading Commission.

Discovery: the press-release RSS feed (cftc.gov/RSS/RSSGP/rssgp.xml), which
carries the ten newest releases, topped up from the first two pages of the
press room's own table so that a busy week does not push a release out of the
feed between two runs. cftc.gov's robots.txt allows both to a general client.

Most of what the CFTC announces is enforcement, prediction markets and crypto.
The shared commodity filter keeps the releases that name a physical commodity
or a commodity-market rule (position limits, large trader reporting, delivery)
and drops charges, penalties, speeches and roundtables. The rule texts
themselves are read by cmdty_fedreg; exchange rule filings by
cmdty_cftc_filings.
"""
from __future__ import annotations

import re
from datetime import datetime
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, UpstreamUnavailable, get_with_retry,
                  html_to_text, MAX_CONTENT_CHARS)
from sources.commodities_common import REGION, rss_items, title_in_scope  # noqa: F401

INSTITUTION = "CFTC (US Commodity Futures Trading Commission)"
DOCUMENT_TYPE = "REGULATOR"

BASE = "https://www.cftc.gov"
FEED = f"{BASE}/RSS/RSSGP/rssgp.xml"
LISTING = f"{BASE}/PressRoom/PressReleases"
PAGES = 2            # about 75 releases, two to three months
_RELEASE = re.compile(r"/PressRoom/PressReleases/(\d{3,6}-\d{2})\b")


def _sid(url: str) -> str | None:
    m = _RELEASE.search(url)
    return f"cmdty-cftc-pr-{m.group(1)}" if m else None


def discover(session):
    seen = 0
    found: dict[str, Candidate] = {}

    def keep(title: str, day: str | None, url: str) -> None:
        nonlocal seen
        sid = _sid(url)
        # The table prints the release number after the title.
        title = re.sub(r"\s*,?\s*\d{3,6}-\d{2}\s*$", "", " ".join(title.split()))
        if not sid or not title:
            return
        seen += 1
        if title_in_scope(title):
            found.setdefault(sid, Candidate(sid, title, day, url))

    feed_ok = True
    try:
        r = get_with_retry(session, FEED, timeout=45)
        for item in rss_items(r.text):
            keep(item["title"], item["date"], item["link"])
    except Exception:
        feed_ok = False

    for page in range(PAGES):
        try:
            r = get_with_retry(session, LISTING, timeout=45, params={"page": str(page)})
        except Exception as exc:
            if not feed_ok and page == 0:
                raise UpstreamUnavailable(
                    f"CFTC press feed and press room both unreadable: {exc}")
            break
        soup = BeautifulSoup(r.text, "html.parser")
        for tr in soup.select("table tbody tr"):
            a = tr.find("a", href=_RELEASE)
            cells = tr.find_all("td")
            if not a or not cells:
                continue
            try:
                day = datetime.strptime(cells[0].get_text(strip=True), "%m/%d/%Y").date().isoformat()
            except ValueError:
                day = None
            keep(a.get_text(" ", strip=True), day, urljoin(BASE, a["href"]))

    if not seen:
        raise UpstreamUnavailable("CFTC press feed and press room listed no releases")
    if not found:
        raise QuietRun(f"no commodity-market release among {seen} CFTC press items", seen=seen)
    return f"{FEED} + {LISTING}", list(found.values())


def is_out_of_scope(candidate: Candidate) -> bool:
    return not title_in_scope(candidate.title)


def fetch_content(session, candidate: Candidate) -> str:
    r = get_with_retry(session, candidate.url, timeout=45)
    soup = BeautifulSoup(r.text, "html.parser")
    node = soup.select_one(".press-release") or soup.find("article") or soup.find("main") or soup
    return html_to_text(node)[:MAX_CONTENT_CHARS]
