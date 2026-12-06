"""US Trade Representative — trade actions on metals and critical minerals.

Discovery: the press-release listing on ustr.gov (a server-rendered list of
dated links; robots.txt restricts only admin and search paths). USTR
announces here, on the day, what the Federal Register prints later as a
notice: Section 301 determinations and proposed actions, tariff
modifications and exclusions, and the critical-minerals and steel and
aluminium arrangements it negotiates, which are never published in the
Federal Register at all.

Titles often name a country and a statute but no product, so a recent
release that announces an action is opened and filed by what its text is
about (commodities_common_us.sector_of); agri_ustr reads the same listing
and each release goes to one of the two at most. Travel notices, readouts of
calls, labour-rights cases and collected praise are dropped.
"""
from __future__ import annotations

from core import Candidate, QuietRun
from sources.commodities_common_us import USTR_LISTING, ustr_releases, ustr_text
from sources.metals_common import REGION  # noqa: F401

INSTITUTION = "US Trade Representative (press releases, metals)"
DOCUMENT_TYPE = "GOVERNMENT"


def discover(session):
    found, seen = ustr_releases(session, REGION, "metals-ustr")
    if not found:
        raise QuietRun("No metals action among the newest USTR press releases", seen=seen)
    return USTR_LISTING, found


def fetch_content(session, candidate: Candidate) -> str:
    return ustr_text(session, candidate)
