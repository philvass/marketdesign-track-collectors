"""ICE Endex — the exchange for the Dutch TTF, Belgian ZTP and other
continental gas futures, the Dutch gas spot market and gas storage auctions.

Discovery: the circulars table of ice.com/endex/circulars, read through the
request the page makes for its own rows. The Endex table is served by ICE's
circulars service, not the notices search that sources/cmdty_ice_europe.py
reads for ICE Futures Europe: a plain GET of
/api/circulars/public/summaries/filter?circularType=ENDEX Circular&year=YYYY
(with max=200; the default page is twenty rows) returns every circular of
the year, newest first, with number, title, topic, ISO date and
the PDF path under /publicdocs/endex/circulars/. ice.com's robots.txt does
not restrict /api/. Attachments are separate rows ("E26022 attach 1") and are
folded into their circular.

Kept: rule amendment notices (the Market Rules and the Gas Market Rules), new
and changed contracts and product specifications, changes to trading
arrangements for gas. Dropped: holiday schedules, platform unavailability,
clock changes, fee schedules, membership forms and position-reporting
calendars, and circulars that concern only the emission-allowance contracts
(the carbon monitor's subject, not this one).
"""
from __future__ import annotations

import re
from datetime import date

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  slugify, MAX_CONTENT_CHARS)
from sources.gas_common import REGION  # noqa: F401
from sources.gas_common_tso import is_tso_rule, parse_date, read_document

INSTITUTION = "ICE Endex"
DOCUMENT_TYPE = "MARKET_OPERATOR"

BASE = "https://www.ice.com"
LISTING = f"{BASE}/endex/circulars"
API = f"{BASE}/api/circulars/public/summaries/filter"
CIRCULAR_TYPE = "ENDEX Circular"

_ATTACH = re.compile(r"\s*attach.*$", re.I)
# Only about emission allowances: no gas, power or rulebook subject named.
_CARBON_ONLY = re.compile(r"\b(eua\b|euaa\b|ukas?\b|emission\w*|allowances?|carbon)\b", re.I)
_GAS_OR_RULES = re.compile(r"\b(gas|ttf|ztp|the\b|peg\b|psv\b|lng|storage|market rules|"
                           r"rule amendment|regulations)\b", re.I)

_ATTACHMENTS: dict[str, list[tuple[str, str]]] = {}


def _rows(session, year: int) -> list[dict]:
    r = get_with_retry(session, API, timeout=45,
                       params={"circularType": CIRCULAR_TYPE, "year": str(year), "max": "200"},
                       headers={"Accept": "application/json", "Referer": LISTING})
    try:
        data = r.json()
    except ValueError:
        raise UpstreamUnavailable("ICE Endex circulars service did not return JSON")
    if isinstance(data, dict):
        data = data.get("results") or data.get("circulars") or next(
            (v for v in data.values() if isinstance(v, list)), [])
    return [row for row in data or [] if isinstance(row, dict)]


def _in_scope(title: str) -> bool:
    # A rule amendment notice always carries the amended Market Rules or Gas
    # Market Rules, whatever the reason given in its title.
    if re.search(r"rule amendment", title, re.I):
        return True
    if not is_tso_rule(title):
        return False
    return not (_CARBON_ONLY.search(title) and not _GAS_OR_RULES.search(title))


def discover(session, years=None):
    today = date.today()
    rows: list[dict] = []
    if years is None:
        years = [today.year] + ([today.year - 1] if today.month == 1 else [])
    for year in years:
        rows += _rows(session, year)
    if not rows:
        raise UpstreamUnavailable("ICE Endex circulars service returned no rows")

    found: dict[str, Candidate] = {}
    for row in rows:
        number = " ".join(str(row.get("noticeNumber") or row.get("name") or "").split())
        path = row.get("filePath") or row.get("url") or ""
        title = " ".join(str(row.get("title") or "").split())
        if not number or not path or not title:
            continue
        url = path if path.startswith("http") else BASE + path
        base_number = _ATTACH.sub("", number).replace("/", "")
        sid = f"gas-ice-endex-{slugify(base_number)}"
        if _ATTACH.search(number):
            _ATTACHMENTS.setdefault(sid, []).append((title, url))
            continue
        if not _in_scope(title):
            continue
        found.setdefault(sid, Candidate(
            sid, f"Circular {base_number}: {title}",
            parse_date(str(row.get("pubDate") or "")), url))
    if not found:
        raise QuietRun(f"no rule or product circular among {len(rows)} ICE Endex rows",
                       seen=len(rows))
    return f"{LISTING} (circulars service, type {CIRCULAR_TYPE})", list(found.values())


def is_out_of_scope(candidate: Candidate) -> bool:
    return not _in_scope(candidate.title)


def fetch_content(session, candidate: Candidate) -> str:
    parts = [candidate.title, read_document(session, candidate.url)]
    for title, url in _ATTACHMENTS.get(candidate.source_id, [])[:4]:
        if sum(len(p) for p in parts) > MAX_CONTENT_CHARS - 2000:
            break
        try:
            text = read_document(session, url)
        except CollectorError:
            continue
        if text:
            parts.append(f"--- Attachment: {title} ---\n{text}")
    text = "\n\n".join(p for p in parts if p)
    if len(text) < 200:
        raise CollectorError(f"ICE Endex circular yielded too little text: {candidate.url}")
    return text[:MAX_CONTENT_CHARS]


def discover_archive(session, start: str, end: str):
    """Backfill: the circulars service returns a whole year in one request
    (max=200); read each year of the window, the runner filters by date."""
    _, found = discover(session, years=range(int(start[:4]), int(end[:4]) + 1))
    return f"{API}?circularType={CIRCULAR_TYPE}&year=YYYY", found
