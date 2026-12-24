"""Elexon (elexon.co.uk) — GB Balancing and Settlement Code administrator.

Discovery: the BSC subsite's open WordPress REST API for modification
proposals (ordered by last modified, so lifecycle progress resubmits via the
content hash) and consultations, plus main-site news posts. Detail pages are
server-rendered; mod pages carry the lifecycle phase.
"""
from __future__ import annotations

import re
from datetime import datetime

from bs4 import BeautifulSoup

from core import Candidate, CollectorError, get_with_retry, html_to_text, slugify, MAX_CONTENT_CHARS

INSTITUTION = "Elexon"
DOCUMENT_TYPE = "MARKET_OPERATOR"

BSC_API = "https://www.elexon.co.uk/bsc/wp-json/wp/v2"
MAIN_API = "https://www.elexon.co.uk/wp-json/wp/v2"


def _date(raw: str | None) -> str | None:
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw).date().isoformat()
    except ValueError:
        return None


def _wp_items(session, url, params, prefix, title_prefix="", published=False):
    out = []
    try:
        r = get_with_retry(session, url, params=params, timeout=45)
        posts = r.json()
    except (CollectorError, ValueError):
        return out
    for post in posts if isinstance(posts, list) else []:
        slug = post.get("slug") or ""
        link = post.get("link") or ""
        title = " ".join(BeautifulSoup(
            (post.get("title") or {}).get("rendered") or "", "html.parser"
        ).get_text(" ", strip=True).split())
        if not slug or not link or not title:
            continue
        date = _date(post.get("date_gmt") if published else (post.get("modified_gmt") or post.get("date_gmt")))
        out.append(Candidate(f"{prefix}-{slugify(slug)}", f"{title_prefix}{title}", date, link))
    return out


def discover(session):
    found: dict[str, Candidate] = {}

    for c in _wp_items(session, f"{BSC_API}/mod-proposal",
                       {"per_page": 25, "orderby": "modified", "order": "desc"},
                       "elexon-mod", "BSC Modification "):
        found.setdefault(c.source_id, c)
    for c in _wp_items(session, f"{BSC_API}/consultation",
                       {"per_page": 15, "orderby": "modified", "order": "desc"},
                       "elexon-consultation", "BSC Consultation: "):
        found.setdefault(c.source_id, c)
    for c in _wp_items(session, f"{MAIN_API}/posts",
                       {"per_page": 15}, "elexon-news"):
        found.setdefault(c.source_id, c)

    if not found:
        raise CollectorError("Elexon discovery returned no candidates")
    return f"{BSC_API} (mods + consultations) + news", list(found.values())


# fetch_content may move a modification page's date (see _refine_mod_date),
# so the backfill and the live run re-check the window after fetching.
DATE_REFINED_ON_FETCH = True

# A modification page is dated by WordPress's "modified" time, which moves on
# any edit, including ones that change nothing a reader would call news (a
# template change, a corrected link). The 2026 backfill took four such pages in
# as 2026 developments although their last real step was in 2020-2024 (audit of
# 24 Dec 2026). The page text lists its own milestones with dates, so the
# latest date in the text is the witness: when it is more than
# STALE_MOD_DAYS before the modified time, the page is dated by it instead.
STALE_MOD_DAYS = 45
_MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
_TEXT_DATE = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(" + "|".join(_MONTHS) + r")[a-z]*\.?,?\s+(20\d\d)\b", re.I)
_NUM_DATE = re.compile(r"\b(\d{1,2})/(\d{1,2})/(20\d\d)\b")


def _latest_text_date(text: str, not_after: str) -> str | None:
    found = []
    for m in _TEXT_DATE.finditer(text):
        try:
            found.append(datetime(int(m.group(3)), _MONTHS.index(m.group(2)[:3].lower()) + 1, int(m.group(1))).date().isoformat())
        except ValueError:
            pass
    for m in _NUM_DATE.finditer(text):
        try:
            found.append(datetime(int(m.group(3)), int(m.group(2)), int(m.group(1))).date().isoformat())
        except ValueError:
            pass
    past = [d for d in found if d <= not_after]     # planned future dates say nothing about staleness
    return max(past) if past else None


def _refine_mod_date(candidate: Candidate, text: str) -> None:
    if not candidate.source_id.startswith("elexon-mod") or not candidate.publication_date:
        return
    latest = _latest_text_date(text, candidate.publication_date)
    if not latest:
        return
    gap = (datetime.fromisoformat(candidate.publication_date) - datetime.fromisoformat(latest)).days
    if gap > STALE_MOD_DAYS:
        candidate.publication_date = latest


def fetch_content(session, candidate: Candidate) -> str:
    r = get_with_retry(session, candidate.url, timeout=45)
    soup = BeautifulSoup(r.text, "html.parser")

    # Current lifecycle phase on modification pages.
    phase = soup.select_one("div.current-status .list-item.current .list-item-label")
    phase_text = f"Current phase: {phase.get_text(' ', strip=True)}\n\n" if phase else ""

    body = soup.find("article") or soup.find("main") or soup
    text = html_to_text(body)
    _refine_mod_date(candidate, text)
    return (phase_text + text)[:MAX_CONTENT_CHARS]


def is_out_of_scope(candidate: Candidate) -> bool:
    t = candidate.title.lower()
    return any(x in t for x in ("vacanc", "careers", "webinar recording", "annual report and accounts"))


def _wp_all(session, url, params, prefix, title_prefix="", published=False):
    """Every page of a WordPress listing (backfill)."""
    out, page = [], 1
    while page <= 20:
        batch = _wp_items(session, url, {**params, "per_page": 100, "page": page}, prefix, title_prefix, published)
        out += batch
        if len(batch) < 100:
            break
        page += 1
    return out


def discover_archive(session, start: str, end: str):
    """Backfill window. Modification pages are living pages: one last modified
    inside the window still shows its state of that time; one modified since is
    outside the window and belongs to the live monitor."""
    after, before = f"{start}T00:00:00", f"{end}T23:59:59"
    found: dict[str, Candidate] = {}
    for c in _wp_all(session, f"{BSC_API}/mod-proposal",
                     {"modified_after": after, "modified_before": before, "orderby": "modified", "order": "asc"},
                     "elexon-mod", "BSC Modification "):
        found.setdefault(c.source_id, c)
    for c in _wp_all(session, f"{BSC_API}/consultation",
                     {"after": after, "before": before, "order": "asc"},
                     "elexon-consultation", "BSC Consultation: ", published=True):
        found.setdefault(c.source_id, c)
    for c in _wp_all(session, f"{MAIN_API}/posts",
                     {"after": after, "before": before, "order": "asc"}, "elexon-news", published=True):
        found.setdefault(c.source_id, c)
    return f"{BSC_API} + news, {start}..{end}", list(found.values())
