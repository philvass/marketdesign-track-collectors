"""European Commission DG TRADE — trade defence and trade policy on metals.

Discovery: the news listing of policy.trade.ec.europa.eu (Europa CMS, server
rendered; robots.txt restricts only CMS internals). DG TRADE announces here
the steel safeguard and its successor regulation, anti-dumping and
anti-subsidy duties, safeguard investigations and raw-materials partnerships.

The listing covers every sector, so the shared metals title filter keeps the
steel, aluminium, copper and critical-minerals items and drops the rest
(vehicles, chemicals, trade agreements in general). Items that link to the
Commission press corner are read through the press corner API.

The acts themselves (the implementing regulations imposing the duties) are
collected separately by metals_eurlex; this adapter carries the announcement,
which is published the same day and explains the measure.
"""
from __future__ import annotations

from core import Candidate, QuietRun
from sources.metals_agri_common import europa_news, europa_text
from sources.metals_common import REGION, title_in_scope  # noqa: F401

INSTITUTION = "European Commission (DG TRADE)"
DOCUMENT_TYPE = "REGULATOR"

NEWS = "https://policy.trade.ec.europa.eu/news_en"
PAGES = 4                                    # ten items a page


def discover(session):
    items = europa_news(session, NEWS, "metals-dgtrade", pages=PAGES)
    kept = [c for c in items if title_in_scope(c.title)]
    if not kept:
        raise QuietRun("No metals item among the newest DG TRADE news", seen=len(items))
    return NEWS, kept


def is_out_of_scope(candidate: Candidate) -> bool:
    return not title_in_scope(candidate.title)


def fetch_content(session, candidate: Candidate) -> str:
    return europa_text(session, candidate)
