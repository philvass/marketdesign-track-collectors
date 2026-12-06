"""Shared vocabulary and helpers for the OIL adapters (crude and refined products).

Same idea as sources/us_common.py. The oil monitor carries rules and
decisions that shape the oil market: production decisions and quota
frameworks, emergency stock rules and collective actions, strategic reserve
sales and purchases, sanctions and price caps on oil, stockholding and
fuel-quality or renewable-fuel mandates, export restrictions. It does not
carry the news flow, the statistics or the market commentary of the bodies it
reads. Two filters enforce that. This module is the first, applied to titles
before anything is fetched; the second is TRACK's own significance gate,
which reads the document.

The module also holds the Federal Register client used by the US adapters
(DOE, EPA): federalregister.gov/api/v1 is a stable, documented JSON API that
needs no key. It lists the documents; their full text is read from
govinfo.gov, the Government Publishing Office's copy.
"""
from __future__ import annotations

import re

from bs4 import BeautifulSoup

from core import (Candidate, CollectorError, UpstreamUnavailable, extract_pdf_text,
                  get_with_retry, html_to_text, MAX_CONTENT_CHARS)

REGION = "OIL"

# A title must name an oil-market subject to be considered at all.
OIL_MARKET = re.compile(
    r"\b(oil|crude|petroleum|refined products?|oil products?|refiner(?:y|ies|s)?|refining|"
    r"diesel|gasoline|petrol|gasoil|gas oil|jet fuel|kerosene|aviation fuel|"
    r"fuel oil|bunker fuel|marine fuel|naphtha|motor fuels?|transport fuels?|road fuels?|"
    r"price cap|maritime services ban|shadow fleet|tankers?|"
    r"production adjustments?|production cuts?|production levels?|production target|"
    r"voluntary (?:cuts?|adjustments?)|quotas?|compensation plan|"
    r"declaration of cooperation|opec\+?|"
    r"strategic (?:petroleum )?reserves?|strategic stocks?|emergency stocks?|"
    r"emergency reserves?|stock ?holding|stock release|stock draw|collective action|"
    r"oil security|emergency response|"
    r"renewable fuel standard|\brfs\b|renewable volume obligation|\brvo\b|"
    r"small refinery exemptions?|\brins?\b|renewable fuels?|biofuels?|"
    r"sustainable aviation fuel|fuel quality|fuel standards?|fuels regulat|"
    r"reid vapor pressure|\be15\b|sulphur content|sulfur content|"
    r"export (?:ban|restriction|licen[cs])\w*)\b", re.I)

# Items that are never a rule or a decision, whatever else the title says.
OIL_NOISE = re.compile(
    r"\b(appoint\w*|reappoint\w*|elects?|elected|names |named |welcomes|retire\w*|"
    r"vacanc\w*|careers?|recruit\w*|internship|"
    r"annual report|annual statistical|statistical bulletin|statistics|statistical|"
    r"monthly oil market report|oil market report|market report|outlook|"
    r"report finds|report highlights|new report|key takeaways|data release|critical minerals?|"
    r"webinar|podcast|video|workshop|seminar|conference|forum|summit|symposium|"
    r"training|registration|mark your calendars|"
    r"meets with|meeting with|visits?|visited|courtesy call|receives|"
    r"condolences|congratulat\w*|celebrat\w*|anniversary|award\w*|scholarship|"
    r"information collection|privacy act|system of records|advisory board|"
    r"advisory committee|sunshine act|"
    r"olive oil|palm oil|vegetable oils?|cooking oil|essential oils?|edible oils?|"
    r"oilseeds?|oil spill|oil and gas leas\w*|travel advice)\b", re.I)


def title_in_scope(title: str) -> bool:
    return bool(OIL_MARKET.search(title)) and not OIL_NOISE.search(title)


def text_mentions_oil(text: str) -> bool:
    """For sources whose titles are generic and whose body names the subject."""
    return bool(OIL_MARKET.search(text))


# ---------------------------------------------------------------------------
# Federal Register (federalregister.gov/api/v1)
# ---------------------------------------------------------------------------

FR_API = "https://www.federalregister.gov/api/v1/documents"
FR_TYPES = ("RULE", "PRORULE", "NOTICE", "PRESDOCU")


def fr_discover(session, prefix: str, agencies: list[str], term: str,
                per_page: int = 40) -> tuple[str, list[Candidate], int]:
    """Newest Federal Register documents of the agencies whose full text matches term.

    Returns the listing address, the candidates whose title passes the oil
    filter, and how many documents were read before that filter.
    """
    params: list[tuple[str, str]] = [
        ("per_page", str(per_page)), ("order", "newest"), ("conditions[term]", term)]
    params += [("conditions[agencies][]", a) for a in agencies]
    params += [("conditions[type][]", t) for t in FR_TYPES]
    for field in ("title", "type", "document_number", "html_url", "publication_date"):
        params.append(("fields[]", field))
    r = get_with_retry(session, f"{FR_API}.json", timeout=45, params=params)
    try:
        rows = r.json().get("results") or []
    except ValueError as exc:
        raise UpstreamUnavailable(f"Federal Register API returned no JSON: {exc}")
    found: dict[str, Candidate] = {}
    for row in rows:
        number = row.get("document_number") or ""
        title = " ".join((row.get("title") or "").split())
        if not number or not title or not title_in_scope(title):
            continue
        day = (row.get("publication_date") or "")[:10]
        sid = f"{prefix}-{number.lower()}"
        found.setdefault(sid, Candidate(
            sid, title, day if re.fullmatch(r"\d{4}-\d{2}-\d{2}", day) else None,
            row.get("html_url") or f"https://www.federalregister.gov/d/{number}"))
    return r.url, list(found.values()), len(rows)


def fr_fetch(session, candidate: Candidate) -> str:
    """The document as published: summary lines from the API, then the full text."""
    m = re.search(r"/documents/\d{4}/\d{2}/\d{2}/([^/]+)", candidate.url) \
        or re.search(r"/d/([^/]+)", candidate.url)
    if not m:
        raise CollectorError(f"No Federal Register document number in {candidate.url}")
    number = m.group(1)
    r = get_with_retry(session, f"{FR_API}/{number}.json", timeout=45)
    try:
        doc = r.json()
    except ValueError as exc:
        raise CollectorError(f"Federal Register API returned invalid JSON for {number}: {exc}")
    parts = [candidate.title]
    agencies = ", ".join(a.get("name") or "" for a in doc.get("agencies") or [] if a.get("name"))
    for label, value in (("Agency", agencies), ("Document type", doc.get("type")),
                         ("Action", doc.get("action")), ("Dates", doc.get("dates")),
                         ("Effective on", doc.get("effective_on")),
                         ("Comments close on", doc.get("comments_close_on")),
                         ("Citation", doc.get("citation")),
                         ("Summary", doc.get("abstract"))):
        if value:
            parts.append(f"{label}: {' '.join(str(value).split())}")
    # The text is read from govinfo.gov, the Government Publishing Office's
    # own copy of the same document. federalregister.gov serves its full-text
    # pages to browsers only (automated requests are sent to a "Request
    # Access" page), and that is respected: only its API is used.
    body = ""
    pdf_url = doc.get("pdf_url") or ""
    m = re.match(r"(https://www\.govinfo\.gov/content/pkg/FR-[\d-]+)/pdf/([^/]+)\.pdf$", pdf_url)
    if m:
        try:
            t = get_with_retry(session, f"{m.group(1)}/html/{m.group(2)}.htm", timeout=60)
            body = html_to_text(BeautifulSoup(t.text, "html.parser"))
        except CollectorError:
            body = ""
        if len(body) < 400:
            try:
                body = extract_pdf_text(get_with_retry(session, pdf_url, timeout=90).content)
            except Exception:  # an unreadable PDF leaves the API summary standing
                body = ""
    if body:
        parts.append(body)
    return "\n\n".join(parts)[:MAX_CONTENT_CHARS]
