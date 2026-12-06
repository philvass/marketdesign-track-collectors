"""UK OFSI — Office of Financial Sanctions Implementation: oil price cap and
maritime services ban.

Discovery: the GOV.UK search API (gov.uk/api/search.json), filtered to OFSI
and ordered by last public update. It is the documented JSON interface to
GOV.UK; robots.txt restricts only the human /search/all pages. Text comes from
the GOV.UK content API (gov.uk/api/content/<path>), which returns the page
body and the list of its attachments.

OFSI implements the UK side of the oil price cap: the industry guidance, the
general licences (price cap, exempt projects, named export routes), advisories
and alerts. Its other output (asset-freeze licences, penalties, annual
reviews) is not oil. Titles are often only a licence number, so the filter
reads the title and the one-line description together.

GOV.UK pages are revised in place. The date used is the last public update,
so a revised general licence or a new edition of the guidance is seen as a
change to a known page; the change note is put at the top of the text.
"""
from __future__ import annotations

import re

from bs4 import BeautifulSoup

from core import (Candidate, CollectorError, QuietRun, UpstreamUnavailable, extract_pdf_text,
                  get_with_retry, html_to_text, slugify, MAX_CONTENT_CHARS)
from sources.oil_common import REGION, OIL_NOISE  # noqa: F401

INSTITUTION = "UK OFSI (HM Treasury)"
DOCUMENT_TYPE = "REGULATOR"

SITE = "https://www.gov.uk"
SEARCH = f"{SITE}/api/search.json"
CONTENT = f"{SITE}/api/content"
ORG = "office-of-financial-sanctions-implementation"
FETCH = 100
MAX_PDFS = 2

_OIL = re.compile(
    r"\b(oil|crude|petroleum|price cap|maritime services ban|shadow fleet|tankers?|"
    r"refined products?|diesel|lng)\b", re.I)
_SKIP_FORMATS = {"about", "organisation", "corporate_information", "statistics",
                 "official_statistics", "transparency"}

_DESCRIPTIONS: dict[str, str] = {}


def discover(session):
    r = get_with_retry(session, SEARCH, timeout=45, params={
        "filter_organisations": ORG, "order": "-public_timestamp", "count": FETCH,
        "fields": "title,link,public_timestamp,format,description"})
    try:
        rows = r.json().get("results") or []
    except ValueError as exc:
        raise UpstreamUnavailable(f"GOV.UK search API returned no JSON: {exc}")
    if not rows:
        raise UpstreamUnavailable("GOV.UK search API listed no OFSI pages")
    found: dict[str, Candidate] = {}
    for row in rows:
        title = " ".join((row.get("title") or "").split())
        link = row.get("link") or ""
        description = " ".join((row.get("description") or "").split())
        if not title or not link.startswith("/") or row.get("format") in _SKIP_FORMATS:
            continue
        if not _OIL.search(f"{title} {description}") or OIL_NOISE.search(title):
            continue
        day = (row.get("public_timestamp") or "")[:10]
        sid = f"oil-ofsi-{slugify(link.rstrip('/').split('/')[-1])}"
        _DESCRIPTIONS[sid] = description
        found.setdefault(sid, Candidate(
            sid, title, day if re.fullmatch(r"\d{4}-\d{2}-\d{2}", day) else None,
            f"{SITE}{link}"))
    if not found:
        raise QuietRun("No oil item among the most recently updated OFSI pages", seen=len(rows))
    return f"{SEARCH}?filter_organisations={ORG}", list(found.values())


def fetch_content(session, candidate: Candidate) -> str:
    path = candidate.url[len(SITE):]
    r = get_with_retry(session, f"{CONTENT}{path}", timeout=45)
    try:
        page = r.json()
    except ValueError as exc:
        raise CollectorError(f"GOV.UK content API returned invalid JSON for {path}: {exc}")
    details = page.get("details") or {}
    parts = [candidate.title]
    description = " ".join((page.get("description") or _DESCRIPTIONS.get(candidate.source_id) or "").split())
    if description:
        parts.append(description)
    history = sorted(details.get("change_history") or [],
                     key=lambda h: h.get("public_timestamp") or "", reverse=True)
    if history and history[0].get("note"):
        parts.append(f"Latest change ({(history[0].get('public_timestamp') or '')[:10]}): "
                     f"{' '.join(history[0]['note'].split())}")
    body = details.get("body")
    if isinstance(body, list):          # some formats carry several renderings
        body = next((b.get("content") for b in body
                     if isinstance(b, dict) and b.get("content_type") == "text/html"), "")
    if body:
        parts.append(html_to_text(BeautifulSoup(body, "html.parser")))
    listed = [a for a in details.get("attachments") or [] if a.get("title")]
    if listed:
        parts.append("Documents on this page:\n" + "\n".join(
            f"- {' '.join(a['title'].split())}" for a in listed))
    # A general-licence page is two lines and a PDF: the licence is the PDF.
    # Read the first ones so the text carries the terms and not only the notice.
    read = 0
    for a in listed:
        url = a.get("url") or ""
        if read >= MAX_PDFS or a.get("content_type") != "application/pdf" \
                or not url.startswith("https://assets.publishing.service.gov.uk/"):
            continue
        try:
            pdf = extract_pdf_text(get_with_retry(session, url, timeout=60).content)
        except Exception:  # a scanned or broken PDF leaves the page text standing
            continue
        read += 1
        if len(pdf) >= 200:
            parts.append(f"{' '.join(a['title'].split())}\n{pdf}")
    text = "\n\n".join(p for p in parts if p)
    if len(text) < 200:
        raise CollectorError(f"GOV.UK content API yielded too little text: {candidate.url}")
    return text[:MAX_CONTENT_CHARS]
