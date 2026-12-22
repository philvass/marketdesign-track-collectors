"""UK carbon border adjustment mechanism — HM Revenue and Customs and
HM Treasury.

Discovery: the GOV.UK content API record of HMRC's collection "Prepare for
the Carbon Border Adjustment Mechanism (CBAM)"
(gov.uk/api/content/government/collections/carbon-border-adjustment-mechanism).
The record lists every page in the collection with its last public update.
robots.txt leaves /api open. The search API is not used here: HMRC and the
Treasury publish some hundred pages a day between them, and the search
index matches "CBAM" in body text across the whole of GOV.UK.

The UK CBAM applies from 1 January 2027 to imports of iron and steel,
aluminium, cement, fertiliser and hydrogen. The collection carries the policy
summary, the draft and final legislation, the rates, the default emissions
values and the technical guidance on monitoring and verification: the rules
that set the charge on imported steel and aluminium. Pages that are not
about the mechanism (general HMRC support pages filed in the collection) and
sub-collections are dropped.

GOV.UK pages are revised in place; the date is the last public update, and
the change note is put at the top of the text.
"""
from __future__ import annotations

import re

from core import Candidate, CollectorError, QuietRun, UpstreamUnavailable, get_with_retry, slugify
from sources.metals_common import REGION  # noqa: F401
from sources.metals_common_eu import GOVUK, GOVUK_CONTENT, GOVUK_SKIP, govuk_text

INSTITUTION = "HM Revenue and Customs / HM Treasury (UK CBAM)"
DOCUMENT_TYPE = "GOVERNMENT"
MAX_AGE_DAYS = 7

COLLECTION = f"{GOVUK_CONTENT}/government/collections/carbon-border-adjustment-mechanism"
_CBAM = re.compile(r"\bcbam\b|carbon border", re.I)
_NOT_RULE = re.compile(r"send hmrc questions|email updates|webinars?|videos", re.I)


def _wanted(title: str) -> bool:
    return bool(_CBAM.search(title)) and not _NOT_RULE.search(title)


def discover(session, first_published=False):
    """`first_published` (backfill): date each page by its first publication,
    read from its own content record, instead of its last public update."""
    r = get_with_retry(session, COLLECTION, timeout=45)
    try:
        docs = (r.json().get("links") or {}).get("documents") or []
    except ValueError as exc:
        raise UpstreamUnavailable(f"GOV.UK content API returned no JSON for the CBAM collection: {exc}")
    if not docs:
        raise CollectorError("The GOV.UK CBAM collection lists no documents: record format changed")
    rows = []
    for doc in docs:
        title = " ".join((doc.get("title") or "").split())
        path = doc.get("base_path") or ""
        if not path.startswith("/") or doc.get("document_type") in GOVUK_SKIP or not _wanted(title):
            continue
        day = (doc.get("public_updated_at") or "")[:10]
        if first_published:
            try:
                record = get_with_retry(session, f"{GOVUK_CONTENT}{path}", timeout=45).json()
                day = (record.get("first_published_at") or "")[:10]
            except (CollectorError, ValueError):
                day = ""                     # undated: left out of the backfill
        sid = f"metals-ukcbam-{slugify(path.rstrip('/').split('/')[-1])}"
        rows.append((day, Candidate(sid, title, day if re.fullmatch(r"\d{4}-\d{2}-\d{2}", day) else None,
                                    f"{GOVUK}{path}")))
    if not rows:
        raise QuietRun("No CBAM rule page in the GOV.UK collection this run", seen=len(docs))
    rows.sort(key=lambda row: row[0], reverse=True)
    return COLLECTION, [c for _, c in rows]


def is_out_of_scope(candidate: Candidate) -> bool:
    return not _wanted(candidate.title)


def fetch_content(session, candidate: Candidate) -> str:
    return govuk_text(session, candidate)


def discover_archive(session, start: str, end: str):
    """Backfill: the same collection, each page dated by first publication, so
    only pages first published in the window are taken. GOV.UK revises pages
    in place: the text read is the current version, not the one first issued."""
    return discover(session, first_published=True)
