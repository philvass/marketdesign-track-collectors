"""VREG / Vlaamse Nutsregulator, gas — Flemish regulator, the gas counterpart
of sources/vreg.py.

Discovery: the same two JSON endpoints sources/vreg.py reads (publications of
the electricity-and-gas domain, and news), with the title filter turned
round: sources/vreg.py drops what is only about gas, this adapter keeps what
names gas. That is the gas side of the distribution tariff methodology, the
approval of the yearly gas distribution tariffs, the method for allocating
and reconciling gas volumes on the distribution networks, advice on the
phase-out plans for gas networks, and guarantees of origin for green gas.

The regulator publishes its tariff rounds as one numbered decision per
network operator and per tariff type (eight Fluvius operators, three
decisions each: allowed income, periodic tariffs, non-periodic tariffs).
Those per-operator decisions are dropped; the round is carried by the press
release and news item that announce it and by the methodology decisions.
Price comparisons (V-test), price reports and supplier portfolio transfers
are retail and are dropped.
"""
from __future__ import annotations

import re
from datetime import date
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  html_to_text, extract_pdf_text, slugify, MAX_CONTENT_CHARS)
from sources.gas_common import REGION  # noqa: F401

INSTITUTION = "VREG / Vlaamse Nutsregulator"
DOCUMENT_TYPE = "REGULATOR"

BASE = "https://www.vlaamsenutsregulator.be"
DOCUMENTS = f"{BASE}/api/search/document?page=0&items_per_page=50&facets[]=domain%3A158"
NEWS = f"{BASE}/api/search/news?page=0&items_per_page=30"
PER_LIST = (("pub", DOCUMENTS, "/publicaties/"), ("news", NEWS, "/nieuws-en-persoverzicht/"))

_MONTHS = {"januari": 1, "februari": 2, "maart": 3, "april": 4, "mei": 5, "juni": 6, "juli": 7,
           "augustus": 8, "september": 9, "oktober": 10, "november": 11, "december": 12}
_DATE = re.compile(r"\b(\d{1,2}) (" + "|".join(_MONTHS) + r") (20\d{2})\b", re.I)
_REF = re.compile(r"^[A-Z]{3,5}-20\d{2}-\d+$")
_GAS = re.compile(r"aardgas\w*|\bgas\b|gasvolumes|gasdistributie\w*|gasnet\w*|groen gas|biomethaan", re.I)
_PER_OPERATOR = re.compile(r"(tariefvoorstel|toegelaten inkomen) van\b", re.I)
_SKIP = re.compile(r"V-check|V-test|kandidaatstelling|vacature|dashboard|maandelijkse cijfers|"
                   r"hoe denkt de vlaming|overdracht van de energiecontracten|prijzenrapport|"
                   r"vergelijking van de elektriciteits- en aardgasprijzen|vergelijkende studie|"
                   r"marktrapport|marktmonitor", re.I)


def _date(text: str) -> str | None:
    m = _DATE.search(text)
    if not m:
        return None
    try:
        return date(int(m.group(3)), _MONTHS[m.group(2).lower()], int(m.group(1))).isoformat()
    except ValueError:
        return None


def discover(session, pages=(0,), stop_before=None):
    """The newest page of each list; for a backfill, `pages` walks further
    and a list stops once a whole page is dated before `stop_before` (the API
    is not strictly date-sorted, so one old card does not end the walk)."""
    found: dict[str, Candidate] = {}
    cards_seen = 0
    errors = []
    for kind, url, prefix in PER_LIST:
        for page in pages:
            try:
                results = get_with_retry(session, url.replace("page=0", f"page={page}"),
                                         timeout=45).json().get("results") or []
            except (CollectorError, ValueError) as exc:
                errors.append(f"{kind}: {exc}")
                break
            page_dates = []
            for row in results:
                soup = BeautifulSoup("".join(row.get("teaser") or []), "html.parser")
                for svg in soup("svg"):
                    svg.decompose()
                a = soup.find("a", href=lambda h: h and h.startswith(prefix))
                lines = [" ".join(s.split()) for s in soup.get_text("\n", strip=True).split("\n")]
                lines = [s for s in lines if s and s not in ("Nieuw", "Nieuwsartikel", "Persbericht", "persbericht")]
                if not a or not lines:
                    continue
                cards_seen += 1
                flat = " ".join(lines).replace("​", "")
                head = soup.find(["h2", "h3"])
                title = " ".join(head.get_text(" ", strip=True).split()) if head else lines[0]
                if _REF.match(lines[0]) and len(lines) > 1:
                    # A card headed by its reference: the lines under it, up to the date, say what it is.
                    body = " ".join(l for l in lines[1:] if not _DATE.fullmatch(l)
                                    and l not in ("Meer info", "Lees meer") and not re.fullmatch(r"\d+ documents?", l))
                    title = f"{lines[0]}: {body}"
                title = title.replace("​", "").strip()
                day = _date(flat)
                if day:
                    page_dates.append(day)
                if not _GAS.search(flat) or _SKIP.search(flat) or _PER_OPERATOR.search(flat):
                    continue
                sid = f"gas-vreg-{kind}-{slugify(a['href'].rstrip('/').split('/')[-1], 70)}"
                found.setdefault(sid, Candidate(sid, title[:300], day, urljoin(BASE, a["href"])))
            if not results or (stop_before and page_dates and max(page_dates) < stop_before):
                break
    if not cards_seen:
        raise UpstreamUnavailable("Vlaamse Nutsregulator search endpoints returned no cards. "
                                  + " | ".join(errors)[:300])
    if not found:
        raise QuietRun("No gas rule item among the newest Vlaamse Nutsregulator publications", seen=cards_seen)
    paged = " (pages %d-%d)" % (pages[0], pages[-1]) if len(pages) > 1 else ""
    return f"{DOCUMENTS} + {NEWS} (gas filter){paged}", list(found.values())


def fetch_content(session, candidate: Candidate) -> str:
    r = get_with_retry(session, candidate.url, timeout=45)
    soup = BeautifulSoup(r.text, "html.parser")
    for tag in soup(["script", "style", "noscript", "nav", "header", "footer", "aside", "svg", "form"]):
        tag.decompose()
    body = soup.select_one("main") or soup
    pdf = next((a["href"] for a in body.find_all("a", href=True)
                if a["href"].startswith("https://assets.vlaamsenutsregulator.be/")
                and ".pdf" in a["href"].lower()), None)
    text = html_to_text(body).strip()
    if not candidate.publication_date:
        candidate.publication_date = _date(text[:1500])
    parts = [candidate.title, text]
    if pdf and "-pub-" in candidate.source_id:
        try:
            doc = extract_pdf_text(get_with_retry(session, pdf, timeout=90).content).strip()
        except Exception:        # the page still names the decision if the PDF does not open
            doc = ""
        if doc:
            parts.append(f"--- Document ---\n{doc}")
    text = "\n\n".join(parts)
    if len(text) < 200:
        raise CollectorError(f"Vlaamse Nutsregulator page yielded too little text: {candidate.url}")
    return text[:MAX_CONTENT_CHARS]


def discover_archive(session, start: str, end: str):
    """Backfill: both search APIs with page=0..N."""
    return discover(session, pages=tuple(range(0, 15)), stop_before=start)
