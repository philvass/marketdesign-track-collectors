"""European Commission DG TAXUD — the Carbon Border Adjustment Mechanism.

Discovery: the news listing of taxation-customs.ec.europa.eu (Europa CMS,
server rendered; robots.txt restricts only CMS internals). DG TAXUD runs CBAM,
which from 2026 prices the embedded emissions of imported steel, aluminium
and other basic materials, and announces here its implementing rules, default
values, certificate price, scope extensions and guidance.

The listing also carries VAT, customs IT and tax cooperation news, so the
shared metals title filter (which names CBAM and the metals themselves) keeps
the CBAM and metals-customs items only. Items that link to the Commission
press corner are read through the press corner API.
"""
from __future__ import annotations

from core import Candidate, QuietRun
from sources.metals_agri_common import europa_news, europa_text
from sources.metals_common import REGION, title_in_scope  # noqa: F401

INSTITUTION = "European Commission (DG TAXUD)"
DOCUMENT_TYPE = "REGULATOR"

NEWS = "https://taxation-customs.ec.europa.eu/news_en"
PAGES = 4


def discover(session):
    items = europa_news(session, NEWS, "metals-dgtaxud", pages=PAGES)
    kept = [c for c in items if title_in_scope(c.title)]
    if not kept:
        raise QuietRun("No CBAM or metals item among the newest DG TAXUD news", seen=len(items))
    return NEWS, kept


def is_out_of_scope(candidate: Candidate) -> bool:
    return not title_in_scope(candidate.title)


def fetch_content(session, candidate: Candidate) -> str:
    return europa_text(session, candidate)


def discover_archive(session, start: str, end: str):
    """Backfill: the news listing with ?page=N (newest first) until a page
    reaches before the window. Filtered by is_out_of_scope in the runner."""
    found: dict[str, Candidate] = {}
    for page in range(0, 30):
        items = europa_news(session, NEWS if page == 0 else f"{NEWS}?page={page}", "metals-dgtaxud", pages=1)
        for c in items:
            found.setdefault(c.source_id, c)
        dates = [c.publication_date for c in items if c.publication_date]
        if not dates or min(dates) < start:
            break
    return f"{NEWS}?page=N", list(found.values())
