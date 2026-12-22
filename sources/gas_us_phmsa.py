"""PHMSA — US pipeline-safety rules for gas pipelines and LNG facilities.

The Pipeline and Hazardous Materials Safety Administration (Department of
Transportation) writes the federal safety code for gas transmission and
distribution pipelines, underground storage and LNG plants (49 CFR parts
191-193): integrity management, repair criteria, leak detection, class
location, LNG siting. Those rules set costs and operating limits for every
pipeline in the market.

Discovery: the Federal Register API (federalregister.gov/api/v1), plain
JSON, asked for the agency's newest rules, proposed rules and notices. Two
thirds of what the agency publishes is hazardous-materials transport
(packaging, rail, fireworks), which is dropped: a document is kept when its
title is in the "Pipeline Safety:" series or names gas or LNG, and it is not
an information collection, an advisory-committee meeting, one operator's
special permit or petition, the incorporation of a single technical standard,
or a rule for hazardous-liquid (oil) lines only.

sources/gas_fedreg.py reads the same API for FERC and DOE; the agencies
differ, so no document reaches both. The text is the API summary followed by
the full text from govinfo.gov (shared with the other Federal Register
adapters: the Federal Register's own full-text pages are for browsers only).
"""
from __future__ import annotations

import re

from core import QuietRun, Candidate, UpstreamUnavailable, get_with_retry
from sources.gas_us_common import REGION, is_us_noise, names_gas  # noqa: F401
from sources.oil_common import FR_API, fr_fetch

INSTITUTION = "PHMSA (US Pipeline and Hazardous Materials Safety Administration)"
DOCUMENT_TYPE = "REGULATOR"

AGENCY = "pipeline-and-hazardous-materials-safety-administration"
PREFIX = "gas-us-phmsa"
_KIND = {"Rule": "final rule", "Proposed Rule": "proposed rule", "Notice": "notice"}
_PIPELINE_SERIES = re.compile(r"^\s*pipeline safety\b", re.I)
_HAZMAT = re.compile(r"^\s*hazardous materials?\b", re.I)
# Oil-only lines: "hazardous liquid" with no mention of gas.
_LIQUID = re.compile(r"hazardous liquid|part 19[45]\b|liquid pipeline|response plans?", re.I)
_GAS_WORD = re.compile(r"\bgas\b|\blng\b|liquefied natural", re.I)
# One incorporated standard per document (the July 2026 batch was seventeen
# of them), and one vendor's petition for its model: not market rules.
_TECHNICAL = re.compile(r"standards update|'s petition for|alternative model", re.I)


def _in_scope(title: str) -> bool:
    if _HAZMAT.search(title) or _TECHNICAL.search(title) or is_us_noise(title):
        return False
    if _LIQUID.search(title) and not _GAS_WORD.search(title):
        return False
    return bool(_PIPELINE_SERIES.search(title)) or names_gas(title)


def discover(session, start=None, end=None, max_pages=1):
    """The agency's 100 newest documents; for a backfill, a publication-date
    window (start..end) read over up to `max_pages` pages."""
    params: list[tuple[str, str]] = [
        ("per_page", "100"), ("order", "newest"), ("conditions[agencies][]", AGENCY)]
    params += [("conditions[type][]", t) for t in ("RULE", "PRORULE", "NOTICE")]
    params += [("fields[]", f) for f in
               ("title", "type", "document_number", "html_url", "publication_date")]
    if start:
        params += [("conditions[publication_date][gte]", start),
                   ("conditions[publication_date][lte]", end)]
    rows: list[dict] = []
    for page in range(1, max_pages + 1):
        r = get_with_retry(session, f"{FR_API}.json", timeout=60,
                           params=params + ([("page", str(page))] if page > 1 else []))
        try:
            data = r.json()
        except ValueError as exc:
            raise UpstreamUnavailable(f"Federal Register API returned no JSON: {exc}")
        rows += data.get("results") or []
        if not data.get("next_page_url"):
            break
    if not rows:
        raise UpstreamUnavailable("Federal Register API listed no PHMSA documents")
    found: dict[str, Candidate] = {}
    for row in rows:
        number = row.get("document_number") or ""
        title = " ".join((row.get("title") or "").split())
        if not number or not title or not _in_scope(title):
            continue
        day = (row.get("publication_date") or "")[:10]
        kind = _KIND.get(row.get("type") or "", "notice")
        sid = f"{PREFIX}-{number.lower()}"
        found.setdefault(sid, Candidate(
            sid, f"PHMSA {kind}: {title}",
            day if re.fullmatch(r"\d{4}-\d{2}-\d{2}", day) else None,
            row.get("html_url") or f"https://www.federalregister.gov/d/{number}"))
    if not found:
        raise QuietRun("No gas pipeline-safety rule among the newest PHMSA documents",
                       seen=len(rows))
    return f"{FR_API}.json (agency: {AGENCY})", list(found.values())


def discover_archive(session, start: str, end: str):
    """Backfill: the same API query with a publication-date window, paged."""
    url, found = discover(session, start=start, end=end, max_pages=20)
    return f"{url} {start}..{end}", found


def fetch_content(session, candidate: Candidate) -> str:
    return fr_fetch(session, candidate)
