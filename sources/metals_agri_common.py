"""Shared readers for the metals and agriculture adapters.

Not a source. The metals_* and agri_* adapters read the same three kinds of
official publication, so the reading is written once here and each adapter
keeps only its own listing, vocabulary and identity:

  * europa_news / europa_text — a Commission department's news listing (the
    Europa CMS used by every DG site), and the text of one item. Items that
    link to the Commission press corner are read through the press corner's
    own JSON API, because the press corner page is a JavaScript shell.
  * fedreg_search / fedreg_text — the US Federal Register API
    (federalregister.gov/api/v1), stable JSON, no key.
  * cellar_acts / cellar_text — EU acts from the Publications Office SPARQL
    endpoint (CELLAR), the same machine interface sources/eur_lex.py uses.

The sector vocabularies live in metals_common.py and agri_common.py.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from core import (Candidate, CollectorError, UpstreamUnavailable, extract_pdf_text,
                  get_with_retry, html_to_text, looks_like_pdf, slugify, MAX_CONTENT_CHARS)

# --------------------------------------------------------------------------
# Commission department news (Europa CMS)
# --------------------------------------------------------------------------

PRESSCORNER_API = "https://ec.europa.eu/commission/presscorner/api/documents"
_PRESS_REF = re.compile(r"presscorner/detail/[a-z]{2}/([a-z]+)_(\d{2})_(\d+)", re.I)


def _iso(el) -> str | None:
    raw = (el.get("datetime") or "") if el else ""
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).date().isoformat()
    except ValueError:
        return None


def europa_news(session, listing: str, prefix: str, pages: int = 3) -> list[Candidate]:
    """Every item on the first `pages` pages of a DG news listing, unfiltered.

    Kept: items hosted on the department's own site and items that point to
    the press corner. Dropped: links out to Eurostat, executive agencies and
    other sites, which are not this department's decisions.
    """
    host = urlparse(listing).netloc
    found: dict[str, Candidate] = {}
    for page in range(pages):
        try:
            r = get_with_retry(session, listing, timeout=45, params={"page": page} if page else None)
        except CollectorError:
            if page == 0:
                raise
            break                       # later pages are a bonus, not the source
        soup = BeautifulSoup(r.text, "html.parser")
        articles = soup.select("article.ecl-content-item")
        if not articles:
            if page == 0:
                raise CollectorError(f"No news items on {listing}: listing markup changed")
            break
        for article in articles:
            link = article.select_one("a[data-ecl-title-link][href]") or article.find("a", href=True)
            if not link:
                continue
            title = " ".join(link.get_text(" ", strip=True).split())
            url = urljoin(r.url, link["href"])
            if not title:
                continue
            press = _PRESS_REF.search(url)
            if press:
                slug = "-".join(press.groups()).lower()
            elif urlparse(url).netloc == host:
                slug = url.split("?", 1)[0].strip("/").split("/")[-1].removesuffix("_en")
            else:
                continue
            sid = f"{prefix}-{slugify(slug)}"
            found.setdefault(sid, Candidate(sid, title, _iso(article.find("time")), url))
    return list(found.values())


def europa_text(session, candidate: Candidate) -> str:
    press = _PRESS_REF.search(candidate.url)
    if press:
        ref = f"{press.group(1).upper()}/{press.group(2)}/{press.group(3)}"
        r = get_with_retry(session, PRESSCORNER_API, timeout=45,
                           params={"reference": ref, "language": "en"})
        try:
            doc = (r.json() or {}).get("docuLanguageResource") or {}
        except ValueError as exc:
            raise CollectorError(f"Press corner API returned invalid JSON for {ref}: {exc}")
        body = html_to_text(BeautifulSoup(doc.get("htmlContent") or "", "html.parser"))
        parts = [doc.get("title") or candidate.title, doc.get("subtitle") or "", body]
        return "\n\n".join(p for p in parts if p)[:MAX_CONTENT_CHARS]
    r = get_with_retry(session, candidate.url, timeout=45)
    soup = BeautifulSoup(r.text, "html.parser")
    return html_to_text(soup.find("main") or soup)[:MAX_CONTENT_CHARS]


# --------------------------------------------------------------------------
# US Federal Register
# --------------------------------------------------------------------------

FEDREG = "https://www.federalregister.gov/api/v1/documents"
_FR_FIELDS = ["document_number", "title", "publication_date", "type", "agencies",
              "html_url", "abstract"]


def fedreg_search(session, **conditions) -> list[dict]:
    """Newest documents matching the conditions (agencies, type, term)."""
    params: dict = {"per_page": 100, "order": "newest", "fields[]": _FR_FIELDS}
    for key, value in conditions.items():
        params[f"conditions[{key}]" + ("[]" if isinstance(value, (list, tuple)) else "")] = value
    r = get_with_retry(session, f"{FEDREG}.json", timeout=60, params=params)
    try:
        return r.json().get("results") or []
    except ValueError as exc:
        raise UpstreamUnavailable(f"Federal Register API returned no JSON: {exc}")


def fedreg_candidate(prefix: str, item: dict) -> Candidate | None:
    num = item.get("document_number")
    title = " ".join((item.get("title") or "").split())
    if not num or not title:
        return None
    return Candidate(f"{prefix}-{slugify(str(num))}", title,
                     (item.get("publication_date") or "")[:10] or None,
                     item.get("html_url") or f"https://www.federalregister.gov/d/{num}")


def _fedreg_body(session, item: dict) -> str:
    """Full text from govinfo.gov, the Government Publishing Office.

    The API record's own full-text links (body_html_url, raw_text_url) answer
    an automated client with HTTP 200 and a "Request Access" page, so they are
    not used. The record also names the govinfo PDF, and govinfo serves the
    same document as plain HTML beside it; the PDF is the fallback.
    """
    pdf_url = item.get("pdf_url") or ""
    if "govinfo.gov" not in pdf_url:
        return ""
    html_url = pdf_url.replace("/pdf/", "/html/").removesuffix(".pdf") + ".htm"
    try:
        r = get_with_retry(session, html_url, timeout=90)
        if not looks_like_pdf(r):
            text = html_to_text(BeautifulSoup(r.text, "html.parser"))
            if len(text) > 500 and "Request Access" not in text[:300]:
                return text
    except CollectorError:
        pass
    try:
        r = get_with_retry(session, pdf_url, timeout=90)
        if looks_like_pdf(r):
            return extract_pdf_text(r.content)
    except CollectorError:
        pass
    return ""


def fedreg_text(session, candidate: Candidate) -> str:
    """Header, abstract and full text (see _fedreg_body for the route)."""
    m = re.search(r"/documents/\d{4}/\d{2}/\d{2}/([^/]+)/|/d/([^/?#]+)", candidate.url)
    if not m:
        raise CollectorError(f"No Federal Register document number in {candidate.url}")
    num = m.group(1) or m.group(2)
    r = get_with_retry(session, f"{FEDREG}/{num}.json", timeout=60)
    try:
        item = r.json()
    except ValueError as exc:
        raise CollectorError(f"Federal Register API returned invalid JSON for {num}: {exc}")
    agencies = "; ".join(a.get("name") or a.get("raw_name") or "" for a in item.get("agencies") or [])
    parts = [item.get("title") or candidate.title]
    for label, value in (("Agencies", agencies), ("Document type", item.get("type")),
                         ("Action", item.get("action")), ("Dates", item.get("dates")),
                         ("Effective", item.get("effective_on")),
                         ("Comments close", item.get("comments_close_on")),
                         ("Dockets", ", ".join(item.get("docket_ids") or [])),
                         ("Abstract", item.get("abstract"))):
        if value:
            parts.append(f"{label}: {value}")
    body = _fedreg_body(session, item)
    if body:
        parts.append(body)
    return "\n\n".join(parts)[:MAX_CONTENT_CHARS]


# --------------------------------------------------------------------------
# EU acts from CELLAR
# --------------------------------------------------------------------------

SPARQL = "http://publications.europa.eu/webapi/rdf/sparql"
EURLEX = "https://eur-lex.europa.eu"
CELLAR_DOC = "https://publications.europa.eu/resource/celex/{celex}"
_DIR = "http://publications.europa.eu/resource/authority/dir-eu-legal-act/"
_CELEX = re.compile(r"CELEX(?::|=|%3A)([0-9A-Z()]+)", re.I)

_HEAD = """PREFIX cdm: <http://publications.europa.eu/ontology/cdm#>
PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
SELECT DISTINCT ?celex ?date ?title WHERE {
  ?work cdm:resource_legal_id_celex ?celex ;
        cdm:work_date_document ?date %s.
  ?expr cdm:expression_belongs_to_work ?work ;
        cdm:expression_uses_language <http://publications.europa.eu/resource/authority/language/ENG> ;
        cdm:expression_title ?title .
  FILTER(STRSTARTS(STR(?celex), "3"))
  FILTER(?date >= "%s"^^xsd:date)
  FILTER(%s)
} ORDER BY DESC(?date) LIMIT %d"""


def _ask(session, query: str) -> list[dict]:
    r = get_with_retry(session, SPARQL, timeout=120, params={
        "query": query, "format": "application/sparql-results+json"})
    if not r.content.strip():
        raise UpstreamUnavailable("CELLAR SPARQL endpoint returned an empty response")
    try:
        return r.json()["results"]["bindings"]
    except (ValueError, KeyError) as exc:
        raise UpstreamUnavailable(f"CELLAR SPARQL returned no usable result set: {exc}")


def cellar_acts(session, prefix: str, directory_codes: tuple[str, ...],
                title_words: tuple[str, ...], window_days: int = 120,
                limit: int = 300) -> tuple[str, list[Candidate]]:
    """Secondary legislation (CELEX 3…) since `window_days` ago, unfiltered.

    Two passes, deduplicated on CELEX. The first selects by EUR-Lex directory
    code (a prefix such as "03" for agriculture or "116040" for trade
    protection). Directory codes are assigned some time after the record
    appears, so the second pass selects by words in the title; it is slower
    and is allowed to fail without losing the first.
    """
    since = (date.today() - timedelta(days=window_days)).isoformat()
    rows: list[dict] = []
    if directory_codes:
        clause = " || ".join(f'STRSTARTS(STR(?dir), "{_DIR}{code}")' for code in directory_codes)
        rows += _ask(session, _HEAD % (
            ";\n        cdm:resource_legal_is_about_concept_directory-code ?dir ",
            since, clause, limit))
    if title_words:
        clause = " || ".join(f'CONTAINS(LCASE(STR(?title)), "{w}")' for w in title_words)
        try:
            rows += _ask(session, _HEAD % ("", since, clause, limit))
        except CollectorError:
            if not rows:
                raise
    found: dict[str, Candidate] = {}
    for b in rows:
        celex = (b.get("celex") or {}).get("value") or ""
        title = " ".join(((b.get("title") or {}).get("value") or "").split())
        if not celex or not title:
            continue
        sid = f"{prefix}-{slugify(celex)}"
        found.setdefault(sid, Candidate(
            sid, title, ((b.get("date") or {}).get("value") or "")[:10] or None,
            f"{EURLEX}/legal-content/EN/TXT/?uri=CELEX:{celex}"))
    return f"{SPARQL} (since {since})", list(found.values())


def cellar_text(session, candidate: Candidate) -> str:
    """The act as XHTML from the Publications Office. eur-lex.europa.eu itself
    answers an automated request with an empty HTTP 202 (see sources/eur_lex.py)."""
    m = _CELEX.search(candidate.url)
    if not m:
        raise CollectorError(f"No CELEX number in {candidate.url}")
    url = CELLAR_DOC.format(celex=m.group(1))
    last = ""
    for accept in ("application/xhtml+xml", "text/html"):
        try:
            r = session.get(url, timeout=90, allow_redirects=True,
                            headers={"Accept": accept, "Accept-Language": "eng"})
        except Exception as exc:
            last = str(exc)[:120]
            continue
        if r.status_code != 200 or not r.content:
            last = f"HTTP {r.status_code}"
            continue
        soup = BeautifulSoup(r.content, "html.parser")
        text = html_to_text(soup)
        if len(text.strip()) >= 400:
            return text[:MAX_CONTENT_CHARS]
        last = "too little text"
    raise CollectorError(
        f"The Publications Office returned no text for CELEX {m.group(1)} ({last}): {candidate.url}")
