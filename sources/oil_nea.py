"""NEa — the Dutch Emissions Authority: the renewable energy obligation for
transport fuels (formerly "Energie voor Vervoer", now the emission-reduction
units scheme, ERE's).

Discovery: the site's own sitemap, which robots.txt leaves open. The news
archive at /actueel/nieuws is drawn by scripts and the news sitemap only
holds the last two days, but /sitemap/1.xml lists the hundred most recently
changed pages of the site, newest first, with their last-modified time. Two
kinds of page are taken from it:

- news items (/actueel/nieuws/<year>/<month>/<day>/<slug>), dated by the day
  in their address;
- the rule pages of the transport-fuel scheme under /regelgeving/, dated by
  their last modification, so a changed rule page is reported as a change.

The NEa registers the fuel suppliers with an annual obligation, runs the
register in which renewable fuel deliveries are booked, and publishes the
rules on what may be booked, the year-end closing and the compliance
results. It is also the Dutch ETS authority; emissions-trading items are not
oil and are dropped by the words in their address.

The sitemap gives no titles. The address stands in until the page is read,
when the title is replaced by the page heading (as sources/dk_gov.py does).
"""
from __future__ import annotations

import re

from bs4 import BeautifulSoup

from core import (Candidate, CollectorError, QuietRun, get_with_retry, html_to_text, slugify,
                  MAX_CONTENT_CHARS)
from sources.oil_common import REGION  # noqa: F401

INSTITUTION = "NEa (Dutch Emissions Authority)"
DOCUMENT_TYPE = "REGULATOR"

BASE = "https://www.emissieautoriteit.nl"
SITEMAP = f"{BASE}/sitemap/1.xml"
MAX_ITEMS = 20

_URL = re.compile(r"<url>\s*<loc>([^<]+)</loc>\s*<lastmod>(\d{4}-\d{2}-\d{2})", re.S)
_NEWS = re.compile(r"/actueel/nieuws/(20\d{2})/(\d{2})/(\d{2})/([^/?#]+)$")
_RULES = re.compile(r"/regelgeving/(hernieuwbare-energie-voor-vervoer[^?#]*|energie-voor-vervoer[^?#]*)$")
_FUEL = re.compile(
    r"brandstof|vervoer|\beres?\b|\bhbes?\b|inboek|jaarverplichting|jaarafsluiting|\brev\b|"
    r"red-?iii|red-?ii\b|reductieverplichting|grondstof|biogas|waterstof-in-vervoer|"
    r"leveranciers?-tot-eindverbruik|thuisladen|laadpalen|zeevaart|luchtvaart", re.I)
_DROP = re.compile(r"emissiehandel|\bets\b|co2?-heffing|co-heffing|delegatie|bezoek|afscheid|"
                   r"vacature|jaarverslag|directeur|rapportage-energie-voor-vervoer-in-nederland", re.I)


def discover(session):
    r = get_with_retry(session, SITEMAP, timeout=45)
    rows = _URL.findall(r.text)
    if not rows:
        raise CollectorError("NEa sitemap listed no pages: format changed")
    found: dict[str, Candidate] = {}
    for loc, modified in rows:
        loc = loc.strip()
        news = _NEWS.search(loc)
        rules = _RULES.search(loc)
        if news:
            slug, day = news.group(4), "-".join(news.group(1, 2, 3))
            sid = f"oil-nea-{news.group(1)}{news.group(2)}{news.group(3)}-{slugify(slug)}"
        elif rules:
            slug, day = rules.group(1).rstrip("/").split("/")[-1], modified
            sid = f"oil-nea-regel-{slugify(rules.group(1).strip('/').replace('/', '-'), 120)}"
        else:
            continue
        words = slug.replace("-", " ")
        if _DROP.search(slug) or not (rules or _FUEL.search(slug)):
            continue
        found.setdefault(sid, Candidate(sid, f"NEa: {words}", day, loc))
        if len(found) >= MAX_ITEMS:
            break
    if not found:
        raise QuietRun("No transport-fuel page among the 100 most recently changed NEa pages",
                       seen=len(rows))
    return SITEMAP, list(found.values())


def fetch_content(session, candidate: Candidate) -> str:
    r = get_with_retry(session, candidate.url, timeout=45)
    soup = BeautifulSoup(r.text, "html.parser")
    head = soup.find("h1")
    if head and head.get_text(strip=True):
        candidate.title = f"NEa: {' '.join(head.get_text(' ', strip=True).split())}"
    for tag in soup(["script", "style", "noscript", "nav", "header", "footer", "aside", "form"]):
        tag.decompose()
    text = html_to_text(soup.select_one("main") or soup).strip()
    if len(text) < 200:
        raise CollectorError(f"NEa page yielded too little text: {candidate.url}")
    return f"{candidate.title}\n\n{text}"[:MAX_CONTENT_CHARS]
