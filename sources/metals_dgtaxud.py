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
