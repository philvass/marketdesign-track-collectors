"""US Treasury OFAC — sanctions rules that bear on oil.

Discovery: the Recent Actions listing (ofac.treasury.gov/recent-actions), a
server-rendered Drupal view; robots.txt leaves it open. Each row is a dated
link to /recent-actions/<yyyymmdd>, and each such page lists what OFAC issued
that day: general licences, determinations, guidance, advisories, FAQs and
designations. Price-cap determinations and guidance, and the general licences
for Russian, Venezuelan and Iranian oil, are published here first; the
Federal Register reprints them weeks later.

Titles here do not say what a licence is about ("Issuance of Amended
Russia-related General License"), so the title can only establish that the
action is a rule and not a bare designation. Whether it concerns oil is read
from the page itself: discovery opens the rule-like actions of the last three
weeks (a handful of requests at most) and keeps those whose text names oil,
the price cap or one of the sanctioned oil companies. Older actions are kept
only when the title names oil outright; they are past the freshness window
anyway.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from core import (Candidate, CollectorError, QuietRun, UpstreamUnavailable, get_with_retry,
                  html_to_text, MAX_CONTENT_CHARS)
from sources.oil_common import REGION, OIL_MARKET, title_in_scope  # noqa: F401

INSTITUTION = "US Treasury OFAC"
DOCUMENT_TYPE = "REGULATOR"

BASE = "https://ofac.treasury.gov"
LISTING = f"{BASE}/recent-actions"
BODY_CHECK_DAYS = 21
BODY_CHECK_MAX = 8

# The action is a rule, a licence or guidance, not only a list update.
_RULE = re.compile(
    r"general licen[cs]e|determination|guidance|advisory|alert|frequently asked|"
    r"directive|regulations|executive order|price cap|statement of licensing", re.I)
_OIL_NAMES = re.compile(
    r"\b(lukoil|rosneft|gazprom neft|surgutneftegas|pdvsa|petr[oó]leos de venezuela|"
    r"national iranian oil|sakhalin|caspian pipeline)\b", re.I)
_ROW = re.compile(r"^/recent-actions/(20\d{6})(?:[a-z0-9_-]*)$")

_PAGES: dict[str, str] = {}


def _page_text(session, url: str) -> str:
    r = get_with_retry(session, url, timeout=45)
    soup = BeautifulSoup(r.text, "html.parser")
    main = soup.find("main") or soup
    text = html_to_text(main)
    # The site menu is repeated inside <main>; the action starts at its release date.
    cut = text.find("Release Date")
    return text[cut:] if cut > 0 else text


def _about_oil(text: str) -> bool:
    return bool(OIL_MARKET.search(text) or _OIL_NAMES.search(text))


def discover(session):
    r = get_with_retry(session, LISTING, timeout=45)
    soup = BeautifulSoup(r.text, "html.parser")
    recent_cutoff = (date.today() - timedelta(days=BODY_CHECK_DAYS)).isoformat()
    found: dict[str, Candidate] = {}
    seen = checked = 0
    for a in soup.select('a[href^="/recent-actions/2"]'):
        href = a["href"]
        m = _ROW.match(href)
        title = " ".join(a.get_text(" ", strip=True).split())
        if not m or not title:
            continue
        seen += 1
        try:
            day = datetime.strptime(m.group(1), "%Y%m%d").date().isoformat()
        except ValueError:
            continue
        if not _RULE.search(title):
            continue
        url = urljoin(BASE, href)
        sid = f"oil-ofac-{href.rstrip('/').split('/')[-1]}"
        if sid in found:
            continue
        if title_in_scope(title) or _OIL_NAMES.search(title):
            found[sid] = Candidate(sid, title, day, url)
        elif day >= recent_cutoff and checked < BODY_CHECK_MAX:
            checked += 1
            try:
                text = _page_text(session, url)
            except CollectorError:
                continue
            if _about_oil(text):
                _PAGES[sid] = text
                found[sid] = Candidate(sid, title, day, url)
    if not seen:
        raise UpstreamUnavailable("OFAC Recent Actions carried no dated rows (layout may have changed)")
    if not found:
        raise QuietRun("No oil-related licence, determination or guidance among recent OFAC actions",
                       seen=seen)
    return LISTING, list(found.values())


def fetch_content(session, candidate: Candidate) -> str:
    text = _PAGES.get(candidate.source_id) or _page_text(session, candidate.url)
    return f"{candidate.title}\n\n{text}"[:MAX_CONTENT_CHARS]
