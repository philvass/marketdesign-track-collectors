"""USDA Farm Service Agency — national programme announcements.

Discovery: the FSA news listing (fsa.usda.gov/news-events/news), a
server-rendered Drupal view filtered to news releases; robots.txt restricts
only the site search. Each row is labelled with a state or "National", a type
and a date.

FSA runs the commodity title of the farm bill: Agriculture Risk Coverage and
Price Loss Coverage, marketing assistance loans and loan rates, Dairy Margin
Coverage, the sugar programme, and the ad hoc assistance programmes. The
rules are in the Federal Register (agri_fedreg); payment rates, enrolment
terms and new programmes are announced here first.

Kept: rows labelled National whose title names a programme decision (payment
rates, loan rates, a new or changed programme, an enrolment opening).
Dropped: the state offices' copies of every release, disaster designations
for single counties, deadline reminders, farm-loan interest rates, county
committee elections and success stories.
"""
from __future__ import annotations

import re
from datetime import datetime
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from core import (Candidate, CollectorError, QuietRun, UpstreamUnavailable, get_with_retry,
                  html_to_text, slugify, MAX_CONTENT_CHARS)
from sources.agri_common import REGION  # noqa: F401

INSTITUTION = "USDA Farm Service Agency"
DOCUMENT_TYPE = "REGULATOR"

BASE = "https://www.fsa.usda.gov"
LISTING = f"{BASE}/news-events/news"
NEWS_RELEASE = 17                     # the listing's own id for "News Release"
PAGES = 3
_HREF = re.compile(r"^/news-events/news/(\d\d-\d\d-\d{4})/([^/?#]+)$")

_DECISION = re.compile(
    r"\b(payment rates?|loan rates?|reference prices?|marketing assistance|price loss coverage|"
    r"agriculture risk coverage|\barc\b|\bplc\b|dairy margin coverage|margin coverage|"
    r"sugar|commodity (?:loans?|programs?|credit)|safety[- ]net|"
    r"(?:announces|launches|opens|expands|updates|issues|releases)\b.*\b"
    r"(?:programs?|assistance|payments?|enrollment|signup|sign-up|relief))\b", re.I)
_ROUTINE = re.compile(
    r"\b(reminds?|reminded|reminder|deadlines?|until (?:january|february|march|april|may|june|"
    r"july|august|september|october|november|december)|designat\w+|lending rates|interest rates|"
    r"county committee|elections?|nominations?|success|environmental assessment|encourages|"
    r"physical loss loans|appoint\w+|names |webinar|hiring)\b", re.I)


def _wanted(title: str) -> bool:
    return bool(_DECISION.search(title)) and not _ROUTINE.search(title)


def discover(session):
    found: dict[str, Candidate] = {}
    seen = 0
    for page in range(PAGES):
        try:
            r = get_with_retry(session, LISTING, timeout=45, params={
                "field_news_type_target_id": NEWS_RELEASE, "items_per_page": 25, "page": page})
        except CollectorError:
            if page == 0:
                raise
            break                      # later pages are a bonus
        for a in BeautifulSoup(r.text, "html.parser").find_all("a", href=_HREF):
            title = " ".join(a.get_text(" ", strip=True).split())
            row = a.find_parent("div", class_="views-field")
            label = row.find_next_sibling("div") if row else None
            if not title or not label:
                continue
            seen += 1
            if not label.get_text(" ", strip=True).startswith("National") or not _wanted(title):
                continue
            m = _HREF.match(a["href"])
            try:
                day = datetime.strptime(m.group(1), "%m-%d-%Y").date().isoformat()
            except ValueError:
                day = None
            sid = f"agri-fsa-{slugify(m.group(1) + '-' + m.group(2))}"
            found.setdefault(sid, Candidate(sid, title, day, urljoin(BASE, a["href"])))
    if not seen:
        raise UpstreamUnavailable("FSA news listing carried no labelled rows (layout may have changed)")
    if not found:
        raise QuietRun("No national programme announcement among the newest FSA news releases",
                       seen=seen)
    return LISTING, list(found.values())


def is_out_of_scope(candidate: Candidate) -> bool:
    return not _wanted(candidate.title)


def fetch_content(session, candidate: Candidate) -> str:
    r = get_with_retry(session, candidate.url, timeout=45)
    soup = BeautifulSoup(r.text, "html.parser")
    main = soup.find("main") or soup
    body = html_to_text(main.find("article") or main)
    return f"{candidate.title}\n\n{body}"[:MAX_CONTENT_CHARS]
