"""Estonian Ministry of Climate (Kliimaministeerium) — the ministry responsible
for energy.

Discovery: the ministry's RSS news feed, in Estonian because the English
edition carries only a selection. robots.txt allows the feed and the news
pages (it closes only the search and admin paths).

Estonian electricity law and policy is announced here: amendments to the
Electricity Market Act, renewable auctions, the capacity mechanism, network
charges, the energy-sector development plan and desynchronisation follow-up.
The ministry also covers environment, transport, construction and the sea, so
a title-and-lead filter keeps only electricity items before anything is
fetched.

Not read: the draft-legislation register (eelnoud.valitsus.ee), which is a
separate government system, and the search pages, which robots.txt closes.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  html_to_text, slugify, MAX_CONTENT_CHARS)

INSTITUTION = "Estonian Ministry of Climate (Kliimaministeerium)"
DOCUMENT_TYPE = "GOVERNMENT"
# Ministries announce consultations days after the texts are dated.
MAX_AGE_DAYS = 7

BASE = "https://kliimaministeerium.ee"
FEED = f"{BASE}/rss-feeds/rss.xml"
MAX_ITEMS = 25

# Title words that mark an electricity item on their own.
_ELECTRICITY = re.compile(
    r"elektri(?!auto|kaubik|buss|rong|tõuke|sõiduk|liikur)|elektrit\b|võrgutasu|põhivõr|jaotusvõr|Elering|"
    r"Elektrilevi|energiatur|energiamajandus|energiahin|energiavarustus|energiajulge|varustuskind|"
    r"taastuvenerg|taastuvelek|vähempakkum|tuulepar|tuuleenerg|tuulehoo|meretuul|päikeseenerg|"
    r"päritolutunnistus|salvest|võimsusmehhanism|juhitav\w* võimsus|tuumaenerg|tuumajaam|"
    r"sünkroni|Estlink|energiaminist|energeetikanõukogu", re.I)
# The lead mentions energy in passing far more often, so there the test is narrower.
_LEAD = re.compile(
    r"elektritur|elektrivõr|elektrisüsteem|võrgutasu|taastuvelek|võimsusmehhanism|Elering|"
    r"elektrihin|vähempakkum", re.I)


def _date(raw: str | None) -> str | None:
    try:
        return parsedate_to_datetime((raw or "").strip()).date().isoformat()
    except (TypeError, ValueError):
        return None


def discover(session):
    r = get_with_retry(session, FEED, timeout=45)
    if not r.content.strip():
        raise UpstreamUnavailable("Kliimaministeerium feed returned an empty response")
    try:
        root = ET.fromstring(r.content)
    except ET.ParseError as exc:
        raise CollectorError(f"Kliimaministeerium feed did not parse: {exc}")
    items = root.findall(".//item")
    if not items:
        raise CollectorError("Kliimaministeerium feed carried no items: format changed")

    found: dict[str, Candidate] = {}
    for item in items:
        title = " ".join((item.findtext("title") or "").split())
        link = (item.findtext("link") or "").strip()
        lead = " ".join(BeautifulSoup(item.findtext("description") or "", "html.parser")
                        .get_text(" ", strip=True).split())
        if not title or not link:
            continue
        if not (_ELECTRICITY.search(title) or _LEAD.search(lead)):
            continue
        sid = f"ee-gov-{slugify(link.rstrip('/').split('/')[-1])}"
        found.setdefault(sid, Candidate(sid, title, _date(item.findtext("pubDate")), link))
        if len(found) >= MAX_ITEMS:
            break
    # Most of the feed is environment and transport; a stretch with no
    # electricity item in it is a quiet spell, not a fault.
    if not found:
        raise QuietRun("No electricity item in the Kliimaministeerium feed this run")
    return FEED, list(found.values())


def fetch_content(session, candidate: Candidate) -> str:
    r = get_with_retry(session, candidate.url, timeout=45)
    soup = BeautifulSoup(r.text, "html.parser")
    for tag in soup(["script", "style", "noscript", "nav", "header", "footer", "aside", "form"]):
        tag.decompose()
    for modal in soup.select(".modal"):
        modal.decompose()
    body = soup.select_one("article") or soup.select_one("main") or soup
    text = html_to_text(body)
    if len(text.strip()) < 200:
        raise CollectorError(f"Kliimaministeerium page yielded too little text: {candidate.url}")
    return f"{candidate.title}\n\n{text}"[:MAX_CONTENT_CHARS]


# Small administration, one press channel: keep only titles that name a
# market-design instrument. See sources/gov_common.py for the test and why.
from sources.gov_common import market_design_only  # noqa: E402

discover = market_design_only(discover, INSTITUTION)


# Backfill. The feed holds the last hundred items and the news list is the
# site search (client-rendered, the /search path robots.txt closes), so the
# Simple XML Sitemap (sitemap.xml?page=N, allowed) gives the news addresses.
# Its lastmod is the last edit, never earlier than publication: news edited
# on or after the window start are kept, pre-filtered by electricity words in
# the address, and each page is read for its title and date (p.vp-date).
from sources.gov_common import is_market_design  # noqa: E402

SITEMAP = f"{BASE}/sitemap.xml"
_SLUG = re.compile(
    r"elektri|vorgutasu|pohivor|jaotusvor|elering|elektrilevi|energiatur|energiamajandus|"
    r"energiahin|energiavarustus|energiajulge|varustuskind|taastuv|vahempakkum|tuule|meretuul|"
    r"paikeseenerg|paritolutunnistus|salvest|voimsus|tuuma|sunkroni|estlink|energeetika")
_VP_DATE = re.compile(r"(\d{1,2})\.(\d{1,2})\.(20\d{2})")


def discover_archive(session, start: str, end: str):
    """Backfill: sitemap news addresses, then the page for title and date."""
    urls: list[str] = []
    for page in range(1, 10):
        r = get_with_retry(session, f"{SITEMAP}?page={page}", timeout=90)
        try:
            root = ET.fromstring(r.content)
        except ET.ParseError:
            break
        ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        rows = root.findall("s:url", ns)
        if not rows:
            break
        for row in rows:
            loc = (row.findtext("s:loc", "", ns) or "").strip()
            mod = (row.findtext("s:lastmod", "", ns) or "")[:10]
            if "/uudised/" in loc and mod >= start and _SLUG.search(loc.rsplit("/", 1)[-1]):
                urls.append(loc)
    found: dict[str, Candidate] = {}
    for url in dict.fromkeys(urls):
        try:
            soup = BeautifulSoup(get_with_retry(session, url, timeout=45).text, "html.parser")
        except CollectorError:
            continue
        head, stamp = soup.select_one("h1.card-title"), soup.select_one(".vp-date")
        m = _VP_DATE.search(stamp.get_text(" ", strip=True)) if stamp else None
        if head is None or m is None:
            continue
        day = f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}"
        title = " ".join(head.get_text(" ", strip=True).split())
        if not (start <= day <= end) or not _ELECTRICITY.search(title) or not is_market_design(title):
            continue
        sid = f"ee-gov-{slugify(url.rstrip('/').split('/')[-1])}"
        found.setdefault(sid, Candidate(sid, title, day, url))
    return f"{SITEMAP}?page=N (news, lastmod >= {start})", list(found.values())
