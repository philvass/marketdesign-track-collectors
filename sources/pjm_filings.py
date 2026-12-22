"""PJM — its FERC filings and the FERC orders that answer them.

Why this source exists: PJM's market-rule changes are made by filing them at
FERC, and FERC's orders decide them. Inside Lines (`pjm`) carries PJM's own
news, but its feed and WordPress API sit behind a bot challenge that refuses
the CI runners on most runs, so in the 2026 backfill PJM delivered sixteen
documents for the whole year. The filings page on pjm.com is a different
site, not behind that challenge, and it is the primary record anyway.

Discovery: the two lists on pjm.com/library/filing-order, read the way the
page's own script reads them (POST to /AjaxService/Filings.asmx/Filter and
/AjaxService/Orders.asmx/Filter, JSON in and out, 50 per page, a date range).
Each item carries a date, a docket title, a one-paragraph description written
by PJM, and a link to the PDF. robots.txt closes only /sitecore and similar
admin paths; /AjaxService/ and /-/media/ are open.

Scope: most filings are housekeeping — DOE 202(c) daily compliance reports,
cost-responsibility assignments for transmission projects, formula rates filed
on a transmission owner's behalf, extensions of time, single-generator
waivers. The description says which is which, so the filter reads it before
anything is fetched, and keeps tariff changes, complaints, governance and
capacity-market matters, and the orders that accept or reject them. TRACK's US
significance gate then reads the document itself.

Content: PJM's description first (it is the plain summary of what was filed or
ordered), then the PDF text.
"""
from __future__ import annotations

import json
import re
import time
from datetime import date, datetime, timedelta, timezone

from core import (Candidate, UpstreamUnavailable, challenge_reason, extract_pdf_text,
                  get_with_retry, is_challenge_page, looks_like_pdf, slugify, MAX_CONTENT_CHARS)
from sources.us_common import REGION  # noqa: F401

INSTITUTION = "PJM"
DOCUMENT_TYPE = "ISO"

BASE = "https://www.pjm.com"
PAGE = f"{BASE}/library/filing-order"
FILINGS_API = f"{BASE}/AjaxService/Filings.asmx/Filter"
ORDERS_API = f"{BASE}/AjaxService/Orders.asmx/Filter"
PAGE_SIZE = 50
PAUSE = 3.0
LIVE_DAYS = 45

# FiledAt: 1 FERC, 2 other entities. FiledBy: 1 PJM, 2 transmission owner, 4 other.
ALL_FILED_AT = 3
ALL_FILED_BY = 7

# A description must name one of these to be kept...
SUBSTANCE = re.compile(
    r"tariff revisions?|revisions to (?:the )?(?:PJM )?(?:Tariff|Operating Agreement|RAA|Reliability Assurance)|"
    r"section 20[56]|complaint|show cause|compliance filing|rulemaking|NOPR|"
    r"capacity|Reliability Pricing Model|\bRPM\b|Base Residual Auction|accreditation|ELCC|"
    r"market|price|pric(?:e|ing)|offer cap|reserve|ancillary|demand response|"
    r"co-locat|colocat|large load|data cent|interconnection (?:process|reform|queue reform)|"
    r"governance|stakeholder|Members Committee|Board|"
    r"reliability backstop|resource adequacy|Reliability Resource Initiative|"
    r"request for information|RFI|comments on|white paper", re.I)

# ...and none of these, which mark routine filings whatever else they say.
ROUTINE = re.compile(
    r"Order No\. 202-2\d|202\(c\)|daily report|compliance report in accordance|"
    r"motion for (?:leave to answer|extension of time)|extension of time|"
    r"Schedule 12\s*[-–]\s*Appendix A|cost responsibility assignment|"
    r"on behalf of (?!PJM)|formula rate|annual update|transmission owner|"
    r"Consumer Advocates of PJM States|annual budget|"
    r"interconnection service agreement|\bISA\b|\bWMPA\b|construction service agreement|"
    r"engineering and procurement|notice of cancellation|cancellation of|"
    r"one-time (?:prospective )?waiver|limited,? one-time waiver|request for (?:a )?waiver|"
    r"motion to intervene|doc-less|errata|clerical|ministerial|"
    r"Bankruptcy|District Court|Section 204|PJM Settlement|"
    r"deficiency (?:letter|notice)|Form 715|withdrawal of|motion to withdraw|"
    r"shortened (?:comment|answer) period|extending deadlines|Electric Quarterly Report|"
    r"mutual agreement to terminate", re.I)

_LEAD = re.compile(r"^On [A-Z][a-z]+ \d{1,2},? \d{4},?\s*", re.I)
_DOCKET_NO = r"(?:[A-Z]{1,4}-?[A-Z]{0,4}\d[\w\-]*|-\d{3})"
_DOCKET_LEAD = re.compile(rf"^in (?:[A-Z][\w.&’' ()]+ )?(?:Docket|Case) Nos?\.\s*{_DOCKET_NO}"
                          rf"(?:(?:,|,? and|,? &)\s*{_DOCKET_NO})*(?:,?\s*et al\.)?,?\s*")

_META: dict[str, dict] = {}


def _ms_date(raw: str) -> str | None:
    m = re.search(r"/Date\((-?\d+)\)/", raw or "")
    if not m:
        return None
    # Eastern time, as the page shows it; UTC would put evening filings on the next day.
    return (datetime.fromtimestamp(int(m.group(1)) / 1000, tz=timezone.utc)
            - timedelta(hours=5)).date().isoformat()


def _title(kind: str, item: dict) -> str:
    desc = " ".join((item.get("Description") or "").split())
    lead = _DOCKET_LEAD.sub("", _LEAD.sub("", desc))
    lead = lead[:1].upper() + lead[1:]
    if len(lead) > 160:
        lead = lead[:157].rsplit(" ", 1)[0].rstrip(".,;") + "…"
    docket = " ".join((item.get("Title") or "").split())
    prefix = "FERC order" if kind == "order" else "PJM filing"
    return f"{prefix} ({docket}): {lead}" if lead else f"{prefix}: {docket}"


def keep(item: dict) -> bool:
    desc = " ".join((item.get("Description") or "").split())
    text = f"{item.get('Title') or ''} {desc}"
    return bool(SUBSTANCE.search(text)) and not ROUTINE.search(text)


def _query(session, api: str, criteria: dict) -> dict:
    r = session.post(api, timeout=60,
                     data="{searchCriteria:" + json.dumps(criteria) + "}",
                     headers={"Content-Type": "application/json; charset=utf-8",
                              "Accept": "application/json", "Referer": PAGE})
    if is_challenge_page(r):
        raise UpstreamUnavailable(f"PJM filings service {challenge_reason(r)}")
    if r.status_code == 403 or r.status_code >= 500:
        raise UpstreamUnavailable(f"PJM filings service answered HTTP {r.status_code}")
    r.raise_for_status()
    try:
        return r.json()["d"]
    except (ValueError, KeyError, TypeError):
        raise UpstreamUnavailable(f"PJM filings service did not return its JSON ({len(r.text)}B)")


def _collect(session, start: str, end: str) -> list[Candidate]:
    found: dict[str, Candidate] = {}
    first = True
    for kind, api in (("filing", FILINGS_API), ("order", ORDERS_API)):
        for page in range(0, 40):
            if not first:
                time.sleep(PAUSE)
            first = False
            criteria = {"FromDate": f"{start}T00:00:00", "ToDate": f"{end}T23:59:59",
                        "PageIndex": page, "PageSize": PAGE_SIZE}
            if kind == "filing":
                criteria.update(FiledAt=ALL_FILED_AT, FiledBy=ALL_FILED_BY,
                                FilingDivision="", FilingSearchTerm="")
            else:
                criteria.update(OrderSearchTerm="")
            data = _query(session, api, criteria)
            for item in data.get("Results") or []:
                link = (item.get("Link") or "").strip()
                if not link or not keep(item):
                    continue
                url = link if link.startswith("http") else BASE + link
                stem = slugify(url.rsplit("/", 1)[-1].rsplit(".", 1)[0])
                sid = f"pjm-{kind}-{stem}"
                _META[sid] = item
                found.setdefault(sid, Candidate(sid, _title(kind, item), _ms_date(item.get("Date")), url))
            if not data.get("HasMoreResults"):
                break
    return list(found.values())


def discover(session):
    end = date.today()
    start = end - timedelta(days=LIVE_DAYS)
    items = _collect(session, start.isoformat(), end.isoformat())
    items.sort(key=lambda c: c.publication_date or "", reverse=True)
    return PAGE, items


def discover_archive(session, start: str, end: str):
    return f"{FILINGS_API} + {ORDERS_API} ({start}..{end})", _collect(session, start, end)


def fetch_content(session, candidate: Candidate) -> str:
    item = _META.get(candidate.source_id) or {}
    desc = " ".join((item.get("Description") or "").split())
    head = f"{candidate.title}\n\n{desc}\n\n" if desc else f"{candidate.title}\n\n"
    r = get_with_retry(session, candidate.url, timeout=90)
    if looks_like_pdf(r):
        body = extract_pdf_text(r.content, max_chars=MAX_CONTENT_CHARS - len(head))
    else:
        body = ""
    return (head + body)[:MAX_CONTENT_CHARS]
