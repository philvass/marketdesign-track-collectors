"""Federal Register — rules, proposed rules and orders of the CFTC.

Discovery: the Federal Register API (federalregister.gov/api/v1, documented,
stable JSON, no key), newest documents of the agency
commodity-futures-trading-commission of type Rule, Proposed Rule and Notice.
This is where a CFTC rule change becomes official: position limits, large
trader reporting, margin for uncleared swaps, clearing requirements,
exemptive orders for exchanges.

The CFTC's docket is mostly swaps, event contracts and crypto, so the shared
commodity filter is applied to the title and, because rule titles are terse,
to the abstract as well. Paperwork Reduction Act notices and the like are
dropped by the noise list.

Content: the API record (action, dates, abstract) followed by the full text.
The text is taken from govinfo.gov, the Government Publishing Office's copy,
because federalregister.gov gates its own full-text addresses behind an
access check for scripted clients; the API's body address is the fallback.
"""
from __future__ import annotations

import re

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  html_to_text, MAX_CONTENT_CHARS)
from sources.commodities_common import REGION, title_in_scope  # noqa: F401

INSTITUTION = "CFTC (Federal Register)"
DOCUMENT_TYPE = "REGULATOR"

API = "https://www.federalregister.gov/api/v1/documents"
AGENCY = "commodity-futures-trading-commission"
PER_PAGE = 100
_GATE = re.compile(r"Request Access|unblock\.federalregister", re.I)


def discover(session):
    params: list[tuple[str, str]] = [
        ("conditions[agencies][]", AGENCY), ("order", "newest"), ("per_page", str(PER_PAGE))]
    params += [("conditions[type][]", t) for t in ("RULE", "PRORULE", "NOTICE")]
    params += [("fields[]", f) for f in (
        "title", "type", "abstract", "document_number", "html_url", "publication_date")]
    r = get_with_retry(session, f"{API}.json", timeout=45, params=params)
    try:
        rows = r.json().get("results") or []
    except ValueError as exc:
        raise UpstreamUnavailable(f"Federal Register API returned no JSON: {exc}")
    if not rows:
        raise UpstreamUnavailable("Federal Register API listed no CFTC documents")

    found: dict[str, Candidate] = {}
    for row in rows:
        number = row.get("document_number") or ""
        title = " ".join((row.get("title") or "").split())
        if not number or not title:
            continue
        if not title_in_scope(title) and not (
                title_in_scope(f"{title}. {row.get('abstract') or ''}")):
            continue
        day = (row.get("publication_date") or "")[:10]
        sid = f"cmdty-fedreg-{number.lower()}"
        found.setdefault(sid, Candidate(
            sid, title, day if re.fullmatch(r"\d{4}-\d{2}-\d{2}", day) else None,
            row.get("html_url") or f"https://www.federalregister.gov/d/{number}"))
    if not found:
        raise QuietRun(
            f"no commodity-market document among the {len(rows)} newest CFTC entries",
            seen=len(rows))
    return f"{API}.json (agency {AGENCY})", list(found.values())


def _full_text(session, doc: dict) -> str:
    urls = []
    pdf = doc.get("pdf_url") or ""
    if "govinfo.gov" in pdf and "/pdf/" in pdf:
        urls.append(re.sub(r"\.pdf$", ".htm", pdf.replace("/pdf/", "/html/")))
    urls += [doc.get(k) for k in ("body_html_url", "raw_text_url") if doc.get(k)]
    for url in urls:
        try:
            t = get_with_retry(session, url, timeout=90)
        except CollectorError:
            continue
        if _GATE.search(t.url) or _GATE.search(t.text[:3000]):
            continue
        text = html_to_text(BeautifulSoup(t.text, "html.parser"))
        if len(text) >= 500:
            return text
    return ""


def fetch_content(session, candidate: Candidate) -> str:
    number = candidate.source_id[len("cmdty-fedreg-"):].upper()
    r = get_with_retry(session, f"{API}/{number}.json", timeout=45)
    try:
        doc = r.json()
    except ValueError as exc:
        raise CollectorError(f"Federal Register API returned invalid JSON for {number}: {exc}")
    parts = [candidate.title]
    for label, value in (("Document type", doc.get("type")), ("Action", doc.get("action")),
                         ("Dates", doc.get("dates")), ("Effective on", doc.get("effective_on")),
                         ("Comments close on", doc.get("comments_close_on")),
                         ("Citation", doc.get("citation")), ("Summary", doc.get("abstract"))):
        if value:
            parts.append(f"{label}: {' '.join(str(value).split())}")
    body = _full_text(session, doc)
    if body:
        parts.append(body)
    return "\n\n".join(parts)[:MAX_CONTENT_CHARS]
