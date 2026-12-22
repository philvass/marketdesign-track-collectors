"""ACM (acm.nl) — Dutch NRA (energy department).

Discovery: server-rendered Drupal search filtered to energy publications with
the electricity keyword, newest first. The WAF intermittently 302s to a 403
page — a Referer header plus one retry handles it.
"""
from __future__ import annotations

import re
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from core import QuietRun, Candidate, CollectorError, get_with_retry, extract_pdf_text, html_to_text, slugify, MAX_CONTENT_CHARS

INSTITUTION = "ACM"
# fetch_content replaces the listing date with the page's <time> value, so the
# discovery-time date is not authoritative enough for the pre-fetch age skip.
DATE_REFINED_ON_FETCH = True
DOCUMENT_TYPE = "REGULATOR"

BASE = "https://www.acm.nl"
SEARCH = f"{BASE}/nl/zoeken"


def _get(session, url, **kwargs):
    kwargs.setdefault("headers", {})["Referer"] = SEARCH
    r = get_with_retry(session, url, **kwargs)
    if "/system/403" in r.url:
        r = get_with_retry(session, url, **kwargs)
        if "/system/403" in r.url:
            raise CollectorError(f"ACM WAF blocked {url}")
    return r


# robots.txt disallows /nl/zoeken, the search this collector used to read
# (found 22 Dec 2026). Discovery now reads the sitemap: publication pages
# edited since a date, kept by electricity words in their address.
SITEMAP = f"{BASE}/sitemap.xml"
LIVE_DAYS = 7
_ARCHIVE_KEEP = re.compile(
    r"elektriciteit|stroom|netbeheer|netcode|tarieven?|codebesluit|transport|aansluit|congestie|"
    r"capaciteit|tennet|systeembeheer|balanc|flexib|opslag|batterij|energiewet|energie", re.I)
_ARCHIVE_DROP = re.compile(r"concentratie|overneem|overnemen|energiemonitor|prijzen|consumenten|boete", re.I)
# Live candidates carry their sitemap edit date until the page is read.
_LASTMOD: dict[str, str] = {}


def _sitemap(session, since: str, live: bool):
    index = _get(session, SITEMAP, timeout=60).text
    pages = re.findall(r"<loc>(https://www\.acm\.nl/sitemap\.xml\?page=\d+)</loc>", index) or [SITEMAP]
    found: dict[str, Candidate] = {}
    for n, page in enumerate(pages[:30]):
        if n:
            time.sleep(2)                      # large files on a WAF-guarded host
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
            if not _ARCHIVE_KEEP.search(words) or _ARCHIVE_DROP.search(words) or re.search(r"\bgas\b", words):
                continue
            sid = f"acm-{slugify(slug)}"
            if live:
                _LASTMOD[sid] = mod.group(1)
            found.setdefault(sid, Candidate(sid, words[:1].upper() + words[1:],
                                            mod.group(1) if live else None, loc.group(1)))
    return list(found.values())


def discover(session):
    since = (datetime.now(timezone.utc).date() - timedelta(days=LIVE_DAYS)).isoformat()
    found = _sitemap(session, since, live=True)
    if not found:
        raise QuietRun(f"No electricity publication edited on acm.nl in the last {LIVE_DAYS} days")
    return f"{SITEMAP} (publication pages, electricity slugs, last {LIVE_DAYS} days)", found


def fetch_content(session, candidate: Candidate) -> str:
    r = _get(session, candidate.url, timeout=45)
    soup = BeautifulSoup(r.text, "html.parser")

    h1 = soup.find("h1")
    if h1:
        title = " ".join(h1.get_text(" ", strip=True).split())
        if len(title) > 8:
            candidate.title = title
    time_el = soup.find("time", attrs={"datetime": True})
    if time_el:
        try:
            candidate.publication_date = datetime.fromisoformat(
                time_el["datetime"].replace("Z", "+00:00")).date().isoformat()
        except ValueError:
            pass

    if not time_el:
        # Pages without <time> carry the date in their JSON-LD: "ma, 01/02/2021 - 10:00".
        m = re.search(r'"datePublished":\s*"\w+, (\d{2})/(\d{2})/(20\d{2})', r.text)
        if m:
            candidate.publication_date = f"{m.group(3)}-{m.group(2)}-{m.group(1)}"
    # Live: a page whose own date is within 30 days of its sitemap edit is new,
    # and is dated by the edit (close to ACM's publication day); an older page
    # that was only touched up keeps its own date, so it is not taken for news.
    edited = _LASTMOD.get(candidate.source_id)
    if edited and candidate.publication_date and candidate.publication_date >= (
            datetime.fromisoformat(edited) - timedelta(days=30)).date().isoformat():
        candidate.publication_date = edited
    main = soup.find("main") or soup
    text = html_to_text(main)

    pdf_link = main.select_one('a[href^="/system/files/documents/"]')
    if pdf_link:
        try:
            pr = _get(session, urljoin(BASE, pdf_link["href"]), timeout=90)
            if "pdf" in (pr.headers.get("content-type") or "").lower() or pdf_link["href"].lower().endswith(".pdf"):
                pdf_text = extract_pdf_text(pr.content)
                if pdf_text:
                    text = (text + "\n\n" + pdf_text)[:MAX_CONTENT_CHARS]
        except CollectorError:
            pass
    return text


def is_out_of_scope(candidate: Candidate) -> bool:
    t = candidate.title.lower()
    return any(x in t for x in ("gasnet", "waterstof", "warmte", "drinkwater", "telecom", "post"))


def discover_archive(session, start: str, end: str):
    """Backfill: the same sitemap, pages edited since `start`, dated on fetch."""
    return f"{SITEMAP} (publication pages, electricity slugs)", _sitemap(session, start, live=False)
