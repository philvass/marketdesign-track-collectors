"""ACM, gas — Dutch regulator, the gas counterpart of sources/acm.py.

Discovery: the same server-rendered Drupal search sources/acm.py reads,
energy publications newest first, with the keyword "Gas" in place of
"Elektriciteit". The WAF intermittently 302s to a 403 page; a Referer header
plus one retry handles it, as in sources/acm.py.

The keyword is ACM's own tag and is broad, so titles are filtered:

- kept: method decisions and revenue calculations for GTS and the regional
  gas networks, code change proposals and decisions (Transportcode gas,
  Allocatiecode gas, Tarievencode gas), GTS tariff decisions, gas storage
  and LNG rulings, items covering gas and electricity together;
- dropped: supply licences granted, transferred or withdrawn for one company,
  consumer and retail items, freedom-of-information (Woo) decisions, items
  whose title names electricity only, and the yearly tariff decision,
  tariff proposal and revenue decision of each single regional network
  operator (six near-identical documents a round; the sector-wide
  calculation they follow from is kept).
"""
from __future__ import annotations

import re
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  extract_pdf_text, html_to_text, slugify, MAX_CONTENT_CHARS)
from sources.gas_common import REGION, is_noise  # noqa: F401
from sources.gas_common_west import names_gas_west, is_retail, is_single_licence

INSTITUTION = "ACM"
DOCUMENT_TYPE = "REGULATOR"

BASE = "https://www.acm.nl"
SEARCH = f"{BASE}/nl/zoeken"

_ELECTRICITY_ONLY = re.compile(
    r"elektriciteit|tennet|grid forming|hvdc|netcode|congestie|opslageenheden|wind op zee|zonne", re.I)
_PER_OPERATOR = re.compile(
    r"^(tarievenbesluit|tarievenvoorstel|inkomstenbesluit)\b.*\b"
    r"(coteq|enexis|liander|rendo|westland|stedin)\b", re.I)
_OTHER = re.compile(r"^woo-|\bwoo-besluit|kwaliteitsmonitor|mag elektriciteit en gas leveren|"
                    r"voldoet weer aan|bindende aanwijzing|boete|last onder dwangsom", re.I)


def _get(session, url, **kwargs):
    kwargs.setdefault("headers", {})["Referer"] = SEARCH
    r = get_with_retry(session, url, **kwargs)
    if "/system/403" in r.url:
        r = get_with_retry(session, url, **kwargs)
        if "/system/403" in r.url:
            raise CollectorError(f"ACM WAF blocked {url}")
    return r


def _wanted(title: str) -> bool:
    if is_noise(title) or is_single_licence(title) or is_retail(title):
        return False
    if _PER_OPERATOR.search(title) or _OTHER.search(title):
        return False
    return names_gas_west(title) or not _ELECTRICITY_ONLY.search(title)


# robots.txt disallows /nl/zoeken, the search this collector used to read
# (found 22 Dec 2026). Live discovery now reads the sitemap: publication pages
# edited in the last LIVE_DAYS, kept by gas words in their address.
LIVE_DAYS = 7
_LASTMOD: dict[str, str] = {}


def discover(session):
    since = (datetime.now(timezone.utc).date() - timedelta(days=LIVE_DAYS)).isoformat()
    found = _sitemap(session, since, live=True)
    if not found:
        raise QuietRun(f"No gas market-rule publication edited on acm.nl in the last {LIVE_DAYS} days")
    return f"{SITEMAP} (publication pages, gas slugs, last {LIVE_DAYS} days)", found


def fetch_content(session, candidate: Candidate) -> str:
    r = _get(session, candidate.url, timeout=45)
    soup = BeautifulSoup(r.text, "html.parser")
    h1 = soup.find("h1")
    if h1:
        title = " ".join(h1.get_text(" ", strip=True).split())
        if len(title) > 8:
            candidate.title = title
    # The page's own date (<time>, or JSON-LD on pages without one) is the date
    # of the document, often two weeks before ACM publishes it. A live candidate
    # carries its sitemap edit date: if the page's own date is within 30 days
    # of it, the page is new and keeps the edit date (close to publication);
    # if older, it was only touched up and takes its own date, so it is not
    # taken for news. Archive candidates are undated and take the page's date.
    page_date = None
    time_el = soup.find("time", attrs={"datetime": True})
    if time_el:
        try:
            page_date = datetime.fromisoformat(time_el["datetime"].replace("Z", "+00:00")).date().isoformat()
        except ValueError:
            pass
    if not page_date:
        m = re.search(r'"datePublished":\s*"\w+, (\d{2})/(\d{2})/(20\d{2})', r.text)
        if m:
            page_date = f"{m.group(3)}-{m.group(2)}-{m.group(1)}"
    edited = _LASTMOD.get(candidate.source_id)
    if edited:
        if page_date and page_date < (datetime.fromisoformat(edited) - timedelta(days=30)).date().isoformat():
            candidate.publication_date = page_date
    elif page_date and not candidate.publication_date:
        candidate.publication_date = page_date
    main = soup.find("main") or soup
    text = html_to_text(main)
    pdf_link = main.select_one('a[href^="/system/files/documents/"]')
    if pdf_link:
        try:
            pr = _get(session, urljoin(BASE, pdf_link["href"]), timeout=90)
            if "pdf" in (pr.headers.get("content-type") or "").lower() or pdf_link["href"].lower().endswith(".pdf"):
                pdf_text = extract_pdf_text(pr.content)
                if pdf_text:
                    text = text + "\n\n" + pdf_text
        except CollectorError:
            pass
    return text[:MAX_CONTENT_CHARS]


# Backfill. robots.txt closes /nl/zoeken (the search discover() reads), so the
# archive comes from the sitemap robots.txt names instead: /sitemap.xml is an
# index of pages of 2000 addresses, each with its lastmod. A publication page
# is kept when its lastmod falls on or after the window start (a page edited
# later is still found; one never edited since its release is dated by it)
# and its slug names gas and passes the title filter. The slug is no "Gas"
# tag, so this is narrower than the live search. The sitemap carries no
# publication date: fetch_content fills it from the page's <time>, and the
# runner checks the window after the fetch.
SITEMAP = f"{BASE}/sitemap.xml"
DATE_REFINED_ON_FETCH = False      # set by discover_archive only; live runs keep the freshness skip
# The sitemap is not limited to energy: merger control (concentrations, also of
# firms whose name contains "gas") and the price monitor are dropped by slug.
_ARCHIVE_DROP = re.compile(r"concentratie|eindmededeling|overnemen|energiemonitor|gastenhuis", re.I)


def _sitemap(session, since: str, live: bool):
    index = _get(session, SITEMAP, timeout=60).text
    pages = re.findall(r"<loc>(https://www\.acm\.nl/sitemap\.xml\?page=\d+)</loc>", index) or [SITEMAP]
    found: dict[str, Candidate] = {}
    for n, page in enumerate(pages[:30]):
        if n:
            time.sleep(2)                      # large files on a WAF-guarded host: go gently
        xml = _get(session, page, timeout=90).text
        for block in re.findall(r"<url>(.*?)</url>", xml, re.S):
            loc = re.search(r"<loc>([^<]+)</loc>", block)
            mod = re.search(r"<lastmod>(\d{4}-\d{2}-\d{2})", block)
            if not loc or not mod or mod.group(1) < since:
                continue
            path = urlparse(loc.group(1)).path
            if not path.startswith("/nl/publicaties/"):
                continue
            slug = path.strip("/").split("/")[-1]
            words = slug.replace("-", " ")
            if not names_gas_west(words) or not _wanted(words) or _ARCHIVE_DROP.search(words):
                continue
            sid = f"gas-acm-{slugify(slug, 70)}"
            if live:
                _LASTMOD[sid] = mod.group(1)
            found.setdefault(sid, Candidate(sid, words[:1].upper() + words[1:],
                                            mod.group(1) if live else None, loc.group(1)))
    return list(found.values())


def discover_archive(session, start: str, end: str):
    """Backfill: the same sitemap, pages edited since `start`, dated on fetch."""
    global DATE_REFINED_ON_FETCH
    DATE_REFINED_ON_FETCH = True
    return f"{SITEMAP} (publication pages, gas slugs)", _sitemap(session, start, live=False)
