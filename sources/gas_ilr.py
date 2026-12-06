"""ILR, gas — Luxembourg regulator, the gas counterpart of sources/ilr.py.

Discovery: the same WordPress JSON API sources/ilr.py reads, asked for the
institute's "Gaz & Hydrogène" sector (term 10) in place of electricity
(term 49). Three lists, newest first:

1. Cadre légal: decisions and regulations (the Creos gas network tariffs and
   their methodology, the entry capacity tariff at Remich, the balancing
   tariffs of the integrated BeLux market area, the cost of capital), and the
   laws filed alongside.
2. Consultations: the institute's public consultations on gas.
3. Actualités: news that is not merely the announcement of a decision already
   listed under 1, such as the consultations Balansys and Creos run with the
   market.

Dropped on the title: the list of licensed suppliers, the supplier of last
resort (a retail designation), the institute's own administrative fees and
its annual report. The API gives title and date only, so the item's page is
read and the first PDF it links is appended.
"""
from __future__ import annotations

import html
import re

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  html_to_text, extract_pdf_text, MAX_CONTENT_CHARS)
from sources.gas_common import REGION, is_noise  # noqa: F401

INSTITUTION = "ILR (Institut Luxembourgeois de Régulation)"
DOCUMENT_TYPE = "REGULATOR"

BASE = "https://www.ilr.lu"
API = f"{BASE}/wp-json/wp/v2"
SECTOR_GAS = 10                              # term id of "Gaz & Hydrogène" in the secteur taxonomy
LISTS = (("cadre-legal", 10), ("consultation", 6), ("actualite", 12))
_FIELDS = "id,date,slug,link,title"
_ALREADY_LISTED = re.compile(r"^\s*((Décision|Règlement)\s+ILR/|Consultation publique)", re.I)
_DROP = re.compile(
    r"liste des fournisseurs|fournisseur du dernier recours|taxes administratives|"
    r"rapport \d{4} sur les activités|rapport annuel|notifications d.incidents|statistiques", re.I)
_PAGE_FURNITURE = re.compile(
    r"^(Imprimer|Partager|Partager cette page .*|Télécharger.*|Voir autres documents liés)$", re.I)


def _number(title: str) -> str | None:
    m = re.match(r"\s*((?:Décision|Règlement)\s+ILR/[A-Z]\d+/\d+)", title, re.I)
    return m.group(1).lower() if m else None


def discover(session):
    listed: list[tuple[str, dict, str]] = []
    full_titles: dict[str, str] = {}
    errors = []
    for base, limit in LISTS:
        try:
            r = get_with_retry(session, f"{API}/{base}", timeout=45, params={
                "secteur": SECTOR_GAS, "per_page": limit, "_fields": _FIELDS})
            posts = r.json()
        except (CollectorError, ValueError) as exc:
            errors.append(f"{base}: {exc}")
            continue
        if not isinstance(posts, list):
            errors.append(f"{base}: not a list")
            continue
        for post in posts:
            title = " ".join(html.unescape((post.get("title") or {}).get("rendered") or "").split())
            if not title or not post.get("link") or not post.get("id"):
                continue
            listed.append((base, post, title))
            # The news list repeats each decision with its subject in the title;
            # the cadre-légal entry carries the number alone.
            number = _number(title)
            if base == "actualite" and number and len(title) > len(number) + 25:
                full_titles[number] = title

    found: dict[str, Candidate] = {}
    for base, post, title in listed:
        if base == "actualite" and _ALREADY_LISTED.search(title):
            continue
        if base == "cadre-legal":
            title = full_titles.get(_number(title) or "", title)
        if _DROP.search(title) or is_noise(title):
            continue
        day = (post.get("date") or "")[:10]
        sid = f"gas-ilr-{base}-{post['id']}"
        found.setdefault(sid, Candidate(
            sid, title[:300], day if re.fullmatch(r"\d{4}-\d{2}-\d{2}", day) else None, post["link"]))
    if not listed:
        raise UpstreamUnavailable("ILR API listed no gas items. " + " | ".join(errors)[:300])
    if not found:
        raise QuietRun("No gas market-rule item among the newest ILR gas entries", seen=len(listed))
    return f"{API}/cadre-legal?secteur={SECTOR_GAS}", list(found.values())


def fetch_content(session, candidate: Candidate) -> str:
    r = get_with_retry(session, candidate.url, timeout=45)
    soup = BeautifulSoup(r.text, "html.parser")
    for tag in soup(["script", "style", "noscript", "nav", "header", "footer", "aside", "form"]):
        tag.decompose()
    body = soup.select_one("main") or soup
    pdf = None
    for a in body.select('a[href*="/wp-content/uploads/"]'):
        if a["href"].lower().split("?")[0].endswith(".pdf"):
            pdf = a["href"]
            break
    lines = [ln for ln in html_to_text(body).splitlines() if not _PAGE_FURNITURE.match(ln)]
    # Decisions are titled by number alone; the page's next line says what they are about.
    short = candidate.title.lower()
    for ln in lines[:6]:
        if ln.lower().startswith(short) and len(ln) > len(short) + 15 and not _DROP.search(ln):
            candidate.title = ln[:300]
            break
    parts = [candidate.title, "\n".join(lines)]
    if pdf and "/actualite/" not in candidate.url:
        try:
            doc = extract_pdf_text(get_with_retry(session, pdf, timeout=90).content).strip()
        except Exception:                             # a scanned or broken PDF must not lose the page text
            doc = ""
        if doc:
            parts.append(f"--- Document ({pdf}) ---\n{doc}")
    text = "\n\n".join(parts)
    if len(text) < 200:
        raise CollectorError(f"ILR page yielded too little text: {candidate.url}")
    return text[:MAX_CONTENT_CHARS]
