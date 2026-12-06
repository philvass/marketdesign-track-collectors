"""ICE Futures Europe — exchange circulars (Brent, gasoil, cocoa, coffee,
sugar, wheat).

Discovery: the circulars table of ice.com/futures-europe/circulars, read
through the request the page itself makes for its rows (see
commodities_common.ice_notices). Each circular is a PDF under /publicdocs/;
attachments are separate rows and are folded into their circular.

ICE Futures Europe also lists gas, power, emissions, equity and interest-rate
contracts. Other adapters cover power, gas and carbon, and the financial
contracts are not commodities, so the shared exchange filter keeps a circular
that names an oil or soft-commodity product or that changes a rule without
naming a financial or utility product, and drops fee schedules, holiday
arrangements and membership notices.
"""
from __future__ import annotations

import re
from datetime import date

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable,
                  MAX_CONTENT_CHARS)
from sources.commodities_common import (REGION, ice_date, ice_notices,  # noqa: F401
                                        notice_in_scope, read_document, slugify)

INSTITUTION = "ICE Futures Europe"
DOCUMENT_TYPE = "MARKET_OPERATOR"

LISTING = "https://www.ice.com/futures-europe/circulars"
COLLECTION = "futures_europe_circulars"
_ATTACH = re.compile(r"\s*attach.*$", re.I)

_ATTACHMENTS: dict[str, list[str]] = {}


def discover(session):
    today = date.today()
    years = [today.year] + ([today.year - 1] if today.month == 1 else [])
    rows = ice_notices(session, COLLECTION, years)
    if not rows:
        raise UpstreamUnavailable("ICE Futures Europe circulars search returned no rows")

    found: dict[str, Candidate] = {}
    for row in rows:
        name = " ".join(str(row.get("name") or "").split())
        url = row.get("url") or ""
        title = " ".join((row.get("title") or "").split())
        if not name or not url or not title:
            continue
        number = _ATTACH.sub("", name)
        sid = f"cmdty-ice-eu-{slugify(number)}"
        if _ATTACH.search(name):
            _ATTACHMENTS.setdefault(sid, []).append(url)
            continue
        text = f"{title} {row.get('topic') or ''}"
        if not notice_in_scope(title) or re.search(r"membership|trading calendar", text, re.I):
            continue
        found.setdefault(sid, Candidate(
            sid, f"Circular {number}: {title}", ice_date(row.get("pubDate") or ""), url))
    if not found:
        raise QuietRun(
            f"no oil, metal or agricultural circular among {len(rows)} ICE Futures Europe rows",
            seen=len(rows))
    return f"{LISTING} (search collection {COLLECTION})", list(found.values())


def fetch_content(session, candidate: Candidate) -> str:
    parts = [candidate.title, read_document(session, candidate.url)]
    for url in _ATTACHMENTS.get(candidate.source_id, [])[:4]:
        if sum(len(p) for p in parts) > MAX_CONTENT_CHARS - 2000:
            break
        try:
            text = read_document(session, url)
        except CollectorError:
            continue
        if text:
            parts.append(f"--- Attachment ---\n{text}")
    return "\n\n".join(p for p in parts if p)[:MAX_CONTENT_CHARS]
