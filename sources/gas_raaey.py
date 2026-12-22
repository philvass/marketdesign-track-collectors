"""RAAEY, gas — Greek regulator, the gas counterpart of sources/raaey.py.

Discovery: the same WordPress JSON API of the energy site sources/raaey.py
reads (decisions, consultations and announcements, licensing sub-categories
excluded), two pages of forty posts. sources/raaey.py drops the posts that
are only about gas; this adapter keeps the posts that name natural gas, the
national gas system (ΕΣΦΑ, ΕΣΜΦΑ), its operator ΔΕΣΦΑ, LNG (ΥΦΑ), the
distribution operators (enaon EDA, HENGAS) or biomethane, in the title or the
opening of the body.

That covers ΔΕΣΦΑ's tariff and required-revenue proposals and the yearly
planning and balancing parameters, amendments to the network code of the
national system and the distribution code, LNG terminal services, the
distribution tariffs and development programmes, and gas security of supply.

Dropped: licence applications and amendments of single companies, entries of
single companies in the registry of users of the national gas system,
hydrogen producer certificates, heat licences and arbitration notices.

Decisions are posted under their number alone with a one-line subject and the
signed PDF: the subject is added to the title, and when the post body is
short the first attached PDF is read for the text.
"""
from __future__ import annotations

import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  extract_pdf_text, MAX_CONTENT_CHARS)
from sources.gas_common import REGION  # noqa: F401
from sources.gas_common_west import names_gas_el, norm_el

INSTITUTION = "RAAEY (Greek Regulatory Authority for Energy)"
DOCUMENT_TYPE = "REGULATOR"

BASE = "https://www.raaey.gr"
API = (f"{BASE}/energeia/wp-json/wp/v2/posts?categories=28,109,20"
       "&categories_exclude=180,181,182&per_page=40&_fields=id,date,link,title,content")
LISTING = f"{BASE}/energeia/"
PAGES = 2
MAX_ITEMS = 25
SHORT_BODY = 600

# Matched against norm_el() text.
_SINGLE_COMPANY = re.compile(
    r"αιτησ\w+ (για )?(την )?(χορηγησ\w+|τροποποιησ\w+|αδειας)|"
    r"τροποποιησ\w+ της αδειας|αδεια\w* (προμηθειας|διανομης και προμηθειας)|"
    r"εγγραφ\w+ της εταιρ|μητρωο χρηστων|βεβαιωσ\w+ παραγωγ|"
    r"προκαταρκτικη (διερευνηση|εξεταση)|θερμικ\w+ ενεργει|διαιτητ|"
    r"η εταιρεια με την επωνυμια")
_BARE = re.compile(r"^(ανακοινωση( της)? ρ\.?α\.?α\.?ε\.?υ\.?|αποφαση .*αριθμ\.? [\w./-]+)\s*$")

_POSTS: dict[str, dict] = {}


def _wanted(text: str) -> bool:
    return names_gas_el(text) and not _SINGLE_COMPANY.search(norm_el(text))


def _parse_posts(posts, found: dict) -> int:
    """Add the kept gas posts to found; return the posts read."""
    seen = 0
    for post in posts:
        try:
            pid, link, day = int(post["id"]), post["link"], post["date"][:10]
            title = BeautifulSoup(post["title"]["rendered"], "html.parser").get_text(" ", strip=True)
            body = BeautifulSoup(post["content"]["rendered"], "html.parser")
        except (KeyError, TypeError, ValueError):
            continue
        seen += 1
        title = " ".join(title.split())
        text = "\n".join(l.strip() for l in body.get_text("\n").splitlines() if l.strip())
        lead = " ".join(text.split())[:300]
        if not title or not _wanted(f"{title} {lead}"):
            continue
        if _BARE.match(norm_el(title)) and lead:
            cut = lead[:160].rsplit(" ", 1)[0] if len(lead) > 160 else lead
            title = f"{title}: {cut}"
        sid = f"gas-raaey-{pid}"
        pdfs = [urljoin(BASE, a["href"]) for a in body.select("a[href]")
                if a["href"].lower().split("?")[0].endswith(".pdf")]
        _POSTS[sid] = {"text": text, "pdfs": pdfs}
        found.setdefault(sid, Candidate(
            sid, title[:300], day if re.match(r"\d{4}-\d{2}-\d{2}$", day) else None, link))
    return seen


def _decode(r):
    if not r.content.strip():
        raise UpstreamUnavailable("RAAEY API returned an empty response")
    try:
        posts = r.json()
    except ValueError:
        raise UpstreamUnavailable("RAAEY API returned invalid JSON")
    return posts if isinstance(posts, list) else []


def discover(session):
    found: dict[str, Candidate] = {}
    seen = 0
    for page in range(1, PAGES + 1):
        try:
            r = get_with_retry(session, f"{API}&page={page}", timeout=60)
        except CollectorError:
            if page == 1:
                raise
            break
        posts = _decode(r)
        if not posts:
            break
        seen += _parse_posts(posts, found)
        if len(found) >= MAX_ITEMS:
            break
    if not seen:
        raise CollectorError("RAAEY API returned no posts: categories or route changed")
    if not found:
        raise QuietRun("No gas item among the newest RAAEY posts this run", seen=seen)
    return f"{LISTING} (gas filter)", list(found.values())[:MAX_ITEMS]


def discover_archive(session, start: str, end: str):
    """Backfill: as sources/raaey.py, the same API with after/before, 100 posts a page."""
    found: dict[str, Candidate] = {}
    base = API.replace("&per_page=40", "&per_page=100")
    for page in range(1, 20):
        url = f"{base}&after={start}T00:00:00&before={end}T23:59:59&page={page}"
        try:
            r = get_with_retry(session, url, timeout=60)
        except CollectorError:
            break           # past the last page WordPress answers 400
        posts = _decode(r)
        _parse_posts(posts, found)
        if len(posts) < 100:
            break
    return f"{base} (after/before, paged)", list(found.values())


def fetch_content(session, candidate: Candidate) -> str:
    post = _POSTS.get(candidate.source_id)
    if post is None:
        raise CollectorError(f"RAAEY post body missing for {candidate.source_id}")
    parts = [candidate.title, post["text"]]
    if len(post["text"]) < SHORT_BODY and post["pdfs"]:
        try:
            r = get_with_retry(session, post["pdfs"][0], timeout=90)
            pdf_text = extract_pdf_text(r.content).strip()
            if pdf_text:
                parts.append(f"[Συνημμένο / attachment: {post['pdfs'][0]}]\n{pdf_text}")
        except CollectorError:
            pass
    text = "\n\n".join(p for p in parts if p)
    if len(text) < 200:
        raise CollectorError(f"RAAEY post yielded too little text: {candidate.url}")
    return text[:MAX_CONTENT_CHARS]
