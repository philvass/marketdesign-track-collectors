"""ISO New England — through ISO Newswire, its official news site.

iso-ne.com is a JavaScript application whose press-release list is filled in
by a script; ISO Newswire (isonewswire.com) is where ISO-NE actually publishes
its news, filings announcements, market-monitor reports and project-plan
updates. It is WordPress: an RSS feed with full bodies for the live run, and
the WordPress API with after/before for the archive. robots.txt allows every
agent with `Crawl-delay: 10`, which the archive pacing honours.

Scope: the newswire mixes design news with training notices, settlement
forums, staff speaking roundups and "ISO Minute" profiles. ISO-NE's own
vocabulary differs from PJM's, so the shared US title list both missed real
items ("ISO-NE proposes market adjustments to improve cost-effectiveness",
the market monitor's reports) and kept training notices. This adapter keeps
its own pair of lists; TRACK's US significance gate reads what passes.
"""
from __future__ import annotations

import html as htmllib
import re
import time
from email.utils import parsedate_to_datetime

from bs4 import BeautifulSoup

from core import (Candidate, UpstreamUnavailable, challenge_reason, get_with_retry,
                  html_to_text, is_challenge_page, slugify, MAX_CONTENT_CHARS)
from sources.us_common import REGION  # noqa: F401

INSTITUTION = "ISO New England"
DOCUMENT_TYPE = "ISO"

BASE = "https://isonewswire.com"
FEED = f"{BASE}/feed/"
WP_API = f"{BASE}/wp-json/wp/v2/posts"
CRAWL_DELAY = 10.0

KEEP = re.compile(
    r"\bFERC\b|files? (?:a )?proposal|proposes|proposal|tariff|"
    r"market|capacity auction|capacity accreditation|accreditation|resource adequacy|"
    r"price formation|ancillary|reserve|day-ahead|real-time|"
    r"large loads?|co-located|data cent|"
    r"distributed energy resource aggregation|storage|demand response|"
    r"resource deactivation|retirement|offer floor|"
    r"board (?:meeting|approves|of directors)|strategic plan|annual work plan|"
    r"compliance|order|rule", re.I)

NOISE = re.compile(
    r"\btraining|self-paced|webinar|video|registration|register|forum|"
    r"ISO\s+Minute|\binterns?\b|internship|\belects\b|daylight saving|explainer|user guide|interactive|"
    r"monthly wholesale electricity prices|hot weather|heat|eclipse|wildfire|smoke|"
    r"staff (?:share|discuss)|speaker|roundup|conferences|events\b|"
    r"transmission investment|longer-term transmission|"
    r"Consumer Liaison Group|podcast|survey|milestone|recap|celebrat|"
    r"settlements|Generator Information System|ISO 101|"
    r"sufficient electricity supplies|prepared for summer|prepared for winter", re.I)


def title_in_scope(title: str) -> bool:
    return bool(KEEP.search(title)) and not NOISE.search(title)


_ITEM = re.compile(r"<item>(.*?)</item>", re.S)
_BODIES: dict[str, str] = {}


def _tag(block: str, name: str) -> str:
    m = re.search(rf"<{name}>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</{name}>", block, re.S)
    return htmllib.unescape(" ".join(m.group(1).split())) if m else ""


def _body(block: str) -> str:
    m = re.search(r"<content:encoded>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</content:encoded>", block, re.S)
    return m.group(1) if m else ""


def _sid(link: str) -> str:
    return f"isone-{slugify(link.rstrip('/').split('/')[-1])}"


def discover(session):
    r = get_with_retry(session, FEED, timeout=45)
    if is_challenge_page(r):
        raise UpstreamUnavailable(f"ISO Newswire feed {challenge_reason(r)}")
    found: dict[str, Candidate] = {}
    for block in _ITEM.findall(r.text):
        title, link = _tag(block, "title"), _tag(block, "link")
        if not title or not link:
            continue
        try:
            day = parsedate_to_datetime(_tag(block, "pubDate")).date().isoformat()
        except (TypeError, ValueError):
            day = None
        sid = _sid(link)
        _BODIES[sid] = _body(block)
        found.setdefault(sid, Candidate(sid, title, day, link))
    if not found:
        raise UpstreamUnavailable("ISO Newswire feed carried no items")
    return FEED, list(found.values())


def discover_archive(session, start: str, end: str):
    found: dict[str, Candidate] = {}
    base = (f"{WP_API}?after={start}T00:00:00&before={end}T23:59:59"
            "&per_page=100&orderby=date&order=desc&_fields=id,date,link,title,content")
    for page in range(1, 20):
        if page > 1:
            time.sleep(CRAWL_DELAY)
        r = get_with_retry(session, f"{base}&page={page}", timeout=60)
        if is_challenge_page(r):
            raise UpstreamUnavailable(f"ISO Newswire API {challenge_reason(r)}")
        try:
            posts = r.json()
        except ValueError:
            raise UpstreamUnavailable(f"ISO Newswire API did not return JSON ({len(r.text)}B)")
        if not isinstance(posts, list):
            break
        for post in posts:
            try:
                link, day = post["link"], post["date"][:10]
                title = BeautifulSoup(post["title"]["rendered"], "html.parser").get_text(" ", strip=True)
            except (KeyError, TypeError):
                continue
            title = " ".join(title.split())
            if not title or not link:
                continue
            sid = _sid(link)
            _BODIES[sid] = (post.get("content") or {}).get("rendered") or ""
            found.setdefault(sid, Candidate(sid, title, day, link))
        if len(posts) < 100:
            break
    return f"{base} (paged)", list(found.values())


def is_out_of_scope(candidate: Candidate) -> bool:
    return not title_in_scope(candidate.title)


def fetch_content(session, candidate: Candidate) -> str:
    html = _BODIES.get(candidate.source_id)
    if html:
        text = html_to_text(BeautifulSoup(html, "html.parser"))
        if len(text) >= 200:
            return text[:MAX_CONTENT_CHARS]
    time.sleep(CRAWL_DELAY)
    r = get_with_retry(session, candidate.url, timeout=45)
    soup = BeautifulSoup(r.text, "html.parser")
    main = soup.select_one(".entry-content") or soup.find("article") or soup.find("main") or soup
    return html_to_text(main)[:MAX_CONTENT_CHARS]
