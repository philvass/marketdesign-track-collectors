"""ICE Futures U.S. — exchange notices (sugar, coffee, cocoa, cotton, FCOJ,
canola; metals; North American oil).

Discovery: the "Exchange Notices" table of ice.com/futures-us/notices, read
through the request the page itself makes for its rows (see
commodities_common.ice_notices). Each notice is a PDF under /publicdocs/.

The notices announce margin changes, new and delisted contracts, position
limit and accountability changes, delivery-point and grading changes and rule
amendments. The exchange also lists equity-index, currency, credit and digital
asset contracts, which the shared exchange filter drops along with holiday
schedules and monthly reminders. Disciplinary notices are a separate table and
are not read. The formal rule filings behind these notices reach the monitor
through cmdty_cftc_filings.
"""
from __future__ import annotations

from datetime import date

from core import QuietRun, Candidate, UpstreamUnavailable, MAX_CONTENT_CHARS
from sources.commodities_common import (REGION, ice_date, ice_notices,  # noqa: F401
                                        notice_in_scope, read_document, slugify)

INSTITUTION = "ICE Futures U.S."
DOCUMENT_TYPE = "MARKET_OPERATOR"

LISTING = "https://www.ice.com/futures-us/notices"
COLLECTION = "futures_us_exchange_notice"


def discover(session):
    today = date.today()
    years = [today.year] + ([today.year - 1] if today.month == 1 else [])
    rows = ice_notices(session, COLLECTION, years)
    if not rows:
        raise UpstreamUnavailable("ICE Futures U.S. notices search returned no rows")

    found: dict[str, Candidate] = {}
    for row in rows:
        url = row.get("url") or ""
        title = " ".join((row.get("title") or "").split())
        if not url or not title or not notice_in_scope(title):
            continue
        stem = url.rsplit("/", 1)[-1].rsplit(".", 1)[0]
        sid = f"cmdty-ice-us-{slugify(stem)}"
        found.setdefault(sid, Candidate(sid, title, ice_date(row.get("pubDate") or ""), url))
    if not found:
        raise QuietRun(
            f"no commodity notice among {len(rows)} ICE Futures U.S. rows", seen=len(rows))
    return f"{LISTING} (search collection {COLLECTION})", list(found.values())


def fetch_content(session, candidate: Candidate) -> str:
    text = read_document(session, candidate.url)
    return f"{candidate.title}\n\n{text}"[:MAX_CONTENT_CHARS]
