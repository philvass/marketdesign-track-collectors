"""US EPA — Renewable Fuel Standard and fuel rules, from the Federal Register.

Discovery: the Federal Register API, EPA documents whose full text names the
Renewable Fuel Standard, renewable fuel volumes or gasoline and diesel fuel
regulation, narrowed by the shared oil title filter. That keeps the annual
volume rules ("Standards for 2026 and 2027"), small-refinery-exemption
decisions and their reallocation, compliance-deadline rules and fuel-quality
rules (volatility, E15, sulfur), and drops information-collection notices.

The Federal Register is the publication of record, so these are the rules
themselves and not announcements of them. The API lists them; the text is
read from govinfo.gov (see sources/oil_common.py).
"""
from __future__ import annotations

from core import Candidate, QuietRun, UpstreamUnavailable  # noqa: F401
from sources.oil_common import REGION, fr_discover, fr_fetch, title_in_scope  # noqa: F401

INSTITUTION = "US EPA (Federal Register)"
DOCUMENT_TYPE = "REGULATOR"

AGENCIES = ["environmental-protection-agency"]
TERM = ('"renewable fuel standard" | "renewable volume obligation" | '
        '"small refinery exemption" | "fuels regulatory" | "gasoline volatility"')


def discover(session):
    listing, found, seen = fr_discover(session, "oil-epa", AGENCIES, TERM)
    if not seen:
        raise UpstreamUnavailable("Federal Register API listed no EPA fuel documents")
    if not found:
        raise QuietRun("No fuel rule among the newest EPA Federal Register documents", seen=seen)
    return listing, found


def is_out_of_scope(candidate: Candidate) -> bool:
    return not title_in_scope(candidate.title)


def fetch_content(session, candidate: Candidate) -> str:
    return fr_fetch(session, candidate)
