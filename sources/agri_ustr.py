"""US Trade Representative — trade actions on farm commodities.

Discovery: the press-release listing on ustr.gov (a server-rendered list of
dated links; robots.txt restricts only admin and search paths). USTR
announces here, on the day, what the Federal Register prints later as a
notice: Section 301 determinations and proposed actions, tariff
modifications, tariff-rate quota allocations for sugar, and the market-access
terms for beef, dairy, grains and ethanol in the agreements it negotiates,
which are never published in the Federal Register at all.

Titles often name a country and a statute but no product, so a recent
release that announces an action is opened and filed by what its text is
about (commodities_common_us.sector_of); metals_ustr reads the same listing
and each release goes to one of the two at most. Travel notices, readouts of
calls, labour-rights cases and collected praise are dropped.
"""
from __future__ import annotations

from core import Candidate, QuietRun
from sources.commodities_common_us import USTR_LISTING, ustr_releases, ustr_text
from sources.agri_common import REGION  # noqa: F401

INSTITUTION = "US Trade Representative (press releases, agriculture)"
DOCUMENT_TYPE = "GOVERNMENT"


def discover(session):
    found, seen = ustr_releases(session, REGION, "agri-ustr")
    if not found:
        raise QuietRun("No farm-commodity action among the newest USTR press releases", seen=seen)
    return USTR_LISTING, found


def fetch_content(session, candidate: Candidate) -> str:
    return ustr_text(session, candidate)
