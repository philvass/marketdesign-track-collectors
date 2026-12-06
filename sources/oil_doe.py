"""US DOE — Strategic Petroleum Reserve and petroleum rules.

Two listings, both read plainly:

1. The Federal Register API, Department of Energy documents whose full text
   names the Strategic Petroleum Reserve, crude oil or petroleum products.
   These are the rules themselves: procedures for acquiring, selling and
   exchanging SPR oil, and (because FERC files under the Department) the
   oil-pipeline rate index.
2. The DOE newsroom (energy.gov/newsroom), the server-rendered listing
   sources/doe.py also reads for the electricity monitor. SPR sales, purchases,
   exchanges and emergency drawdowns are announced there on the day, well
   before anything reaches the Federal Register.

Both are narrowed by the shared oil title filter. The source is sparse by
nature: weeks pass without an SPR action, and those runs are quiet.
"""
from __future__ import annotations

from datetime import datetime
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from core import (Candidate, CollectorError, QuietRun, UpstreamUnavailable, get_with_retry,
                  html_to_text, slugify, MAX_CONTENT_CHARS)
from sources.oil_common import REGION, fr_discover, fr_fetch, title_in_scope  # noqa: F401

INSTITUTION = "US DOE"
DOCUMENT_TYPE = "REGULATOR"

AGENCIES = ["energy-department"]
TERM = '"petroleum reserve" | "crude oil" | "petroleum products"'

BASE = "https://www.energy.gov"
NEWSROOM = f"{BASE}/newsroom"
FR_PREFIX = "oil-doe-fr"
NEWS_PREFIX = "oil-doe-news"


def _date(iso: str) -> str | None:
    try:
        return datetime.fromisoformat(iso.replace("Z", "+00:00")).date().isoformat()
    except (ValueError, AttributeError):
        return None


def _newsroom(session) -> tuple[list[Candidate], int]:
    """Article links of the newsroom, in either of its two card layouts.

    The page mixes Drupal `views-row` cards (date in a <time>) with
    `collection-item` cards (date as "December 1, 2026" in a sibling div).
    """
    r = get_with_retry(session, NEWSROOM, timeout=45)
    soup = BeautifulSoup(r.text, "html.parser")
    found: dict[str, Candidate] = {}
    seen: set[str] = set()
    for link in soup.find_all("a", href=True):
        href = link["href"].split("?")[0]
        title = " ".join(link.get_text(" ", strip=True).split())
        if "/articles/" not in href or len(title) < 12:
            continue                      # "Read more" links repeat the card
        sid = f"{NEWS_PREFIX}-{slugify(href.rstrip('/').split('/')[-1])}"
        seen.add(sid)
        if sid in found or not title_in_scope(title):
            continue
        day = None
        card = link.find_parent(class_="collection-item") or link.find_parent(class_="views-row")
        if card:
            time_el = card.find("time", datetime=True)
            text_el = card.select_one(".collection-item__date")
            if time_el:
                day = _date(time_el["datetime"])
            elif text_el:
                try:
                    day = datetime.strptime(" ".join(text_el.get_text(" ", strip=True).split()),
                                            "%B %d, %Y").date().isoformat()
                except ValueError:
                    day = None
        found[sid] = Candidate(sid, title, day, urljoin(BASE, href))
    return list(found.values()), len(seen)


def discover(session):
    listing, found, seen = fr_discover(session, FR_PREFIX, AGENCIES, TERM)
    try:
        news, news_seen = _newsroom(session)
    except CollectorError:
        # The Federal Register half still stands when energy.gov is down.
        news, news_seen = [], 0
    if not seen and not news_seen:
        raise UpstreamUnavailable("Neither the Federal Register nor the DOE newsroom listed anything")
    found += news
    if not found:
        raise QuietRun("No petroleum item among the newest DOE documents and releases",
                       seen=seen + news_seen)
    return f"{listing} + {NEWSROOM}", found


def is_out_of_scope(candidate: Candidate) -> bool:
    return not title_in_scope(candidate.title)


def fetch_content(session, candidate: Candidate) -> str:
    if candidate.source_id.startswith(FR_PREFIX):
        return fr_fetch(session, candidate)
    r = get_with_retry(session, candidate.url, timeout=45)
    soup = BeautifulSoup(r.text, "html.parser")
    main = soup.find("main") or soup.find("article") or soup
    return html_to_text(main)[:MAX_CONTENT_CHARS]
