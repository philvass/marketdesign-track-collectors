"""European Commission DG AGRI — Common Agricultural Policy market measures.

Discovery: the news listing of agriculture.ec.europa.eu (Europa CMS, server
rendered; robots.txt restricts only CMS internals). DG AGRI announces here
market measures and intervention under the common market organisation,
exceptional support, decisions on sugar, dairy, cereals, wine and livestock,
fertiliser and food-security plans, and CAP reform steps.

The listing also carries rural development stories, promotion campaigns,
monthly trade statistics and commissioner visits, so the shared agriculture
title filter keeps the market items and drops those. Links out to Eurostat
and executive agencies are not read; items that link to the Commission press
corner are read through the press corner API.
"""
from __future__ import annotations

from core import Candidate, QuietRun
from sources.agri_common import REGION, title_in_scope  # noqa: F401
from sources.metals_agri_common import europa_news, europa_text

INSTITUTION = "European Commission (DG AGRI)"
DOCUMENT_TYPE = "REGULATOR"

NEWS = "https://agriculture.ec.europa.eu/media/news_en"
PAGES = 4


def discover(session):
    items = europa_news(session, NEWS, "agri-dgagri", pages=PAGES)
    kept = [c for c in items if title_in_scope(c.title)]
    if not kept:
        raise QuietRun("No market-measure item among the newest DG AGRI news", seen=len(items))
    return NEWS, kept


def is_out_of_scope(candidate: Candidate) -> bool:
    return not title_in_scope(candidate.title)


def fetch_content(session, candidate: Candidate) -> str:
    return europa_text(session, candidate)
