"""US International Trade Commission — injury determinations on metals.

Discovery: the news-release listing on usitc.gov (server-rendered, each row
dated; robots.txt restricts only search and asks for ten seconds between
requests, which fetch_content observes).

An anti-dumping or countervailing duty on steel, aluminium or another metal
takes effect only if the Commission finds that imports injure the US
industry, and a global safeguard (Section 201) starts and ends with it. Its
votes are announced here on the day; the Commerce Department's order follows
about a week later (metals_ita). The Commission's own Federal Register
notices are not read: they carry no abstract and a title that does not say
which phase they close.

Kept: final determinations ("... Injures U.S. Industry, Says USITC") and
safeguard decisions whose title names a metal. Dropped: votes to continue an investigation (the preliminary phase,
affirmative almost without exception), five-year sunset reviews, Section 337
patent cases, reports and requests for input.
"""
from __future__ import annotations

import re
import time
from datetime import datetime, timezone
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from core import (Candidate, QuietRun, UpstreamUnavailable, get_with_retry, html_to_text,
                  slugify, MAX_CONTENT_CHARS)
from sources.metals_common import REGION, title_in_scope  # noqa: F401

INSTITUTION = "US International Trade Commission"
DOCUMENT_TYPE = "REGULATOR"

BASE = "https://www.usitc.gov"
LISTING = f"{BASE}/news_releases"
CRAWL_DELAY = 10                       # robots.txt: Crawl-delay: 10
_HREF = re.compile(r"/press_room/news_release/(20\d\d)/([\w-]+)\.htm$")
_DECISION = re.compile(
    r"\b(determin\w+|injur\w+|safeguard|votes?|finds?|section 201|section 332)\b", re.I)
_ROUTINE = re.compile(
    r"\b(continue investigations?|five-year|sunset|section 337|releases?|report|seeks|"
    r"institutes?|to investigate|hearing|year in trade|appoint\w+|sworn)\b", re.I)


def _wanted(title: str) -> bool:
    return title_in_scope(title) and bool(_DECISION.search(title)) and not _ROUTINE.search(title)


def discover(session):
    r = get_with_retry(session, LISTING, timeout=45)
    soup = BeautifulSoup(r.text, "html.parser")
    found: dict[str, Candidate] = {}
    seen = 0
    for a in soup.find_all("a", href=_HREF):
        title = " ".join(a.get_text(" ", strip=True).split())
        row = a.find_parent(class_="usa-collection__body")
        stamp = row.find("time", datetime=True) if row else None
        if not stamp or len(title) < 12:
            continue                   # the "Read More" link repeats the row
        seen += 1
        try:
            day = datetime.fromtimestamp(int(stamp["datetime"]), tz=timezone.utc).date().isoformat()
        except (ValueError, OverflowError):
            day = None
        m = _HREF.search(a["href"])
        sid = f"metals-usitc-{slugify(m.group(1) + '-' + m.group(2))}"
        if _wanted(title):
            found.setdefault(sid, Candidate(sid, title, day, urljoin(BASE, a["href"])))
    if not seen:
        raise UpstreamUnavailable("USITC news releases carried no dated rows (layout may have changed)")
    if not found:
        raise QuietRun("No final determination on a metal among the newest USITC news releases",
                       seen=seen)
    return LISTING, list(found.values())


def is_out_of_scope(candidate: Candidate) -> bool:
    return not _wanted(candidate.title)


def fetch_content(session, candidate: Candidate) -> str:
    time.sleep(CRAWL_DELAY)
    r = get_with_retry(session, candidate.url, timeout=45)
    soup = BeautifulSoup(r.text, "html.parser")
    text = html_to_text(soup.find("main") or soup)
    cut = text.find("CONTACT US")       # the site footer sits inside <main>
    return (text[:cut] if cut > 200 else text)[:MAX_CONTENT_CHARS]
