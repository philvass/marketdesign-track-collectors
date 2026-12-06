"""European Commission — press corner items on oil: sanctions packages, the
price cap, oil stocks and security of supply, fuel mandates.

Discovery: the press corner's own JSON API (ec.europa.eu/commission/
presscorner/api/search), which the press corner pages are built from; the
site's robots.txt does not restrict it. Its `text` parameter is a full-text
search, so the query itself establishes that a release talks about crude oil
or petroleum products. Only press releases, questions-and-answers and
statements are kept: speeches and the Daily News digest repeat them.

A full-text hit can still be incidental (a trade agreement that mentions
petroleum once), so the title must also name oil, sanctions, energy security
or fuels. Text comes from the API record of the same release.

The Council's own press releases would be the first-hand source for adopted
sanctions packages, but consilium.europa.eu refuses automated requests
(HTTP 403); the Commission publishes a release and a Q&A for each package,
and the legal acts arrive through sources/oil_eur_lex.py.
"""
from __future__ import annotations

import re

from bs4 import BeautifulSoup

from core import (Candidate, CollectorError, QuietRun, UpstreamUnavailable, get_with_retry,
                  html_to_text, MAX_CONTENT_CHARS)
from sources.oil_common import REGION, OIL_MARKET, OIL_NOISE  # noqa: F401

INSTITUTION = "European Commission"
DOCUMENT_TYPE = "REGULATOR"

API = "https://ec.europa.eu/commission/presscorner/api"
PAGE = "https://ec.europa.eu/commission/presscorner/detail/en/{slug}"
QUERIES = ("crude oil", "petroleum")
PAGE_SIZE = 30
KEEP_TYPES = {"IP", "QANDA", "STATEMENT"}

_SUBJECT = re.compile(
    r"sanctions|restrictive measures|energy security|security of supply|energy system|"
    r"energy imports|russian energy|repowereu|fuels?\b|refiner", re.I)


def discover(session):
    found: dict[str, Candidate] = {}
    seen = 0
    for query in QUERIES:
        r = get_with_retry(session, f"{API}/search", timeout=45, params={
            "language": "en", "pagesize": PAGE_SIZE, "text": query})
        try:
            rows = r.json().get("docuLanguageListResources") or []
        except ValueError as exc:
            raise UpstreamUnavailable(f"Commission press corner API returned no JSON: {exc}")
        for row in rows:
            ref = row.get("refCode") or ""
            title = " ".join((row.get("title") or "").split())
            kind = ((row.get("docutype") or {}).get("code") or ref.split("/")[0]).upper()
            if not ref or not title:
                continue
            seen += 1
            if kind not in KEEP_TYPES or OIL_NOISE.search(title):
                continue
            if not (OIL_MARKET.search(title) or _SUBJECT.search(title)):
                continue
            slug = ref.lower().replace("/", "_")
            day = (row.get("eventDate") or "")[:10]
            sid = f"oil-ecpress-{slug.replace('_', '-')}"
            found.setdefault(sid, Candidate(
                sid, title, day if re.fullmatch(r"\d{4}-\d{2}-\d{2}", day) else None,
                PAGE.format(slug=slug)))
    if not seen:
        raise UpstreamUnavailable("Commission press corner API listed nothing for the oil queries")
    if not found:
        raise QuietRun("No oil release among the newest Commission press corner items", seen=seen)
    return f"{API}/search?text=crude oil | petroleum", list(found.values())


def fetch_content(session, candidate: Candidate) -> str:
    ref = candidate.url.rstrip("/").rsplit("/", 1)[-1].upper().replace("_", "/")
    r = get_with_retry(session, f"{API}/documents", timeout=45,
                       params={"reference": ref, "language": "en"})
    try:
        doc = (r.json().get("docuLanguageResource") or {})
    except ValueError as exc:
        raise CollectorError(f"Commission press corner API returned invalid JSON for {ref}: {exc}")
    parts = [candidate.title]
    if doc.get("subtitle"):
        parts.append(" ".join(str(doc["subtitle"]).split()))
    if doc.get("htmlContent"):
        parts.append(html_to_text(BeautifulSoup(doc["htmlContent"], "html.parser")))
    text = "\n\n".join(parts)
    if len(text) < 200:
        raise CollectorError(f"Commission press corner returned too little text for {ref}")
    return text[:MAX_CONTENT_CHARS]
