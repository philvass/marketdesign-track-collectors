"""WTO — agriculture: export restrictions, domestic support and market access
as discussed and decided by members.

Discovery: the WTO news feed (wto.org/library/rss/latest_news_e.xml; the
site's robots.txt allows everything but its search and a few archives). Each
item carries the WTO's own subject categories, so an item is kept when it is
filed under agriculture or food security, or when its title names a commodity
or instrument from the shared agriculture vocabulary. That covers Committee
on Agriculture meetings (where export restrictions and members' farm
policies are questioned), agriculture negotiations, and disputes over farm
products. Donor contributions, training and events are dropped by the shared
noise list.

The feed holds only the ten newest items of all subjects, about a week of
news, so it has to be read at least every few days; the fleet's six-hour
schedule is ample. Text is read from the news page itself; if that fails the
body carried in the feed is used.
"""
from __future__ import annotations

import re
from email.utils import parsedate_to_datetime

from bs4 import BeautifulSoup

from core import (Candidate, CollectorError, QuietRun, UpstreamUnavailable, get_with_retry,
                  html_to_text, slugify, MAX_CONTENT_CHARS)
from sources.agri_common import AGRI, NOISE, REGION  # noqa: F401

INSTITUTION = "WTO (agriculture)"
DOCUMENT_TYPE = "REGULATOR"

FEED = "https://www.wto.org/library/rss/latest_news_e.xml"
_ITEM = re.compile(r"<item>(.*?)</item>", re.S)
_AGRI_DOMAINS = {"AGRI", "FSEC", "AGNG", "COTT"}
_BODIES: dict[str, str] = {}


def _tag(block: str, name: str) -> str:
    m = re.search(rf"<{name}[^>]*>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</{name}>", block, re.S)
    return " ".join(m.group(1).split()) if m else ""


def _date(raw: str) -> str | None:
    try:
        return parsedate_to_datetime(raw).date().isoformat()
    except (TypeError, ValueError):
        return None


def discover(session):
    r = get_with_retry(session, FEED, timeout=45)
    # Served as text/xml with no charset, which requests reads as Latin-1.
    xml = r.content.decode("utf-8", errors="replace")
    blocks = _ITEM.findall(xml)
    if not blocks:
        raise UpstreamUnavailable(f"WTO news feed carried no items (HTTP {r.status_code}, {len(xml)}B)")
    found: dict[str, Candidate] = {}
    for block in blocks:
        title, link = _tag(block, "title"), _tag(block, "link")
        if not title or not link:
            continue
        domains = set(re.findall(r'<category domain="([A-Z0-9]+)"', block))
        if NOISE.search(title) or not (domains & _AGRI_DOMAINS or AGRI.search(title)):
            continue
        slug = link.rstrip("/").rsplit("/", 1)[-1].removesuffix(".htm").removesuffix("_e")
        sid = f"agri-wto-{slugify(slug)}"
        _BODIES[sid] = "\n\n".join(p for p in (
            title, _tag(block, "description"),
            html_to_text(BeautifulSoup(_tag(block, "content"), "html.parser"))) if p)
        found.setdefault(sid, Candidate(sid, title, _date(_tag(block, "pubDate")), link))
    if not found:
        raise QuietRun("No agriculture item among the newest WTO news", seen=len(blocks))
    return FEED, list(found.values())


def is_out_of_scope(candidate: Candidate) -> bool:
    return bool(NOISE.search(candidate.title))


def fetch_content(session, candidate: Candidate) -> str:
    try:
        r = get_with_retry(session, candidate.url, timeout=45)
        soup = BeautifulSoup(r.content.decode("utf-8", errors="replace"), "html.parser")
        main = soup.select_one("#mainContent") or soup.select_one("div.centerCol")
        text = html_to_text(main) if main else ""
    except CollectorError:
        text = ""
    if len(text) < 400:
        text = _BODIES.get(candidate.source_id, "")
    if len(text) < 200:
        raise CollectorError(f"WTO news page yielded too little text: {candidate.url}")
    return text[:MAX_CONTENT_CHARS]
