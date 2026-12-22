"""E-Control, gas — the Austrian regulator, the gas counterpart of
sources/econtrol.py.

Discovery: the same two server-rendered pages sources/econtrol.py reads, with
the opposite filter.

1. Begutachtungsentwürfe, one long page on which every draft ordinance and
   consultation is a section of its own. The gas sections are the ones the
   electricity adapter leaves out: amendments of the Gas-Marktmodell-Verordnung
   (GMMO-VO: market area rules, balancing, capacity), the Gas-Systemnutzungs-
   entgelte-Verordnung (network charges), the consultation of the reference
   price methodology under Article 26 TAR NC. Each section is a Liferay
   web-content article with its own numeric id, which is the source id. The
   record carries the section text and the text of its first PDF, the draft
   itself. A section has no publication date; the upload stamp of its first
   document is used where the link carries one, otherwise the Last-Modified
   time the server gives for that document. Sections whose comment period
   the text says has ended are closed files and are not collected.
2. Aktuelle Pressemeldungen, the press releases of the running year, kept
   when the headline names gas and is not about households (supplier
   switching, labelling, supply interruptions, the fairness catalogue). The
   date is completed from the article.

German only: the English site carries a fraction of this. Not read: the
Verordnungen and Marktregeln Gas pages, which hold the texts in force rather
than changes to them.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  extract_pdf_text, html_to_text, MAX_CONTENT_CHARS)
from sources.gas_common import REGION, is_noise  # noqa: F401

INSTITUTION = "E-Control"
DOCUMENT_TYPE = "REGULATOR"
# Press dates are completed from the article, so the freshness gate runs after the fetch.
DATE_REFINED_ON_FETCH = True

BASE = "https://www.e-control.at"
DRAFTS = f"{BASE}/bereich-recht/aktuelle-begutachtungsentwuerfe"
PRESS = f"{BASE}/presse/pressemeldungen"
MAX_DRAFTS = 12
MAX_PRESS = 10

_MONTHS = {"jänner": 1, "januar": 1, "februar": 2, "märz": 3, "april": 4, "mai": 5, "juni": 6,
           "juli": 7, "august": 8, "september": 9, "oktober": 10, "november": 11, "dezember": 12}
_WORD_DATE = re.compile(r"(\d{1,2})\s*\.\s*(" + "|".join(_MONTHS) + r")\s+(20\d{2})", re.I)
_NUM_DATE = re.compile(r"\b(\d{1,2})\.(\d{1,2})\.(20\d{2})\b")
_DEADLINE = re.compile(r"\bbis\s+(?:spätestens\s+)?(?:zum\s+)?(.{0,40})", re.I)
_EXPIRED = re.compile(r"frist\s+ist\s+(?:am\s+.{0,25}\s+)?(?:bereits\s+)?abgelaufen", re.I)
_GAS = re.compile(
    r"\bGas\b|\bGas-|Gas[a-zäöü]|Erdgas|\bGMMO|Referenzpreismethode|TAR NC|Fernleitung|"
    r"Marktgebiet|\bKNEP\b|Speicherunternehmen|\bLNG\b|Biomethan|erneuerbare[sn]? Gas", re.I)
_RETAIL = re.compile(
    r"Lieferantenwechsel|Wechsel des|Gaslieferant|Kennzeichnung|Ausfälle|Störungen|"
    r"Fairnesskatalog|Schlichtung|Spritpreis|Treibstoff|Vorstandsduo|Tarifkalkulator|"
    r"Preismonitor|Haushalt", re.I)
_PRESS_HREF = re.compile(r"/asset_publisher/(\w+)/content/([^?]+)\?p_r_p_assetEntryId=(\d+)")

_SECTIONS: dict[str, dict] = {}


def _first_date(text: str) -> str | None:
    """The earliest-placed date in the text, written in words or in figures."""
    best = None
    m = _WORD_DATE.search(text)
    if m:
        best = (m.start(), int(m.group(3)), _MONTHS[m.group(2).lower()], int(m.group(1)))
    n = _NUM_DATE.search(text)
    if n and (best is None or n.start() < best[0]):
        best = (n.start(), int(n.group(3)), int(n.group(2)), int(n.group(1)))
    if not best:
        return None
    try:
        return date(best[1], best[2], best[3]).isoformat()
    except ValueError:
        return None


def _closed(text: str) -> bool:
    if _EXPIRED.search(text):
        return True
    for m in _DEADLINE.finditer(text):
        day = _first_date(m.group(1))
        if day:
            return day < date.today().isoformat()
    return False


def _wanted(title: str) -> bool:
    return bool(_GAS.search(title)) and not _RETAIL.search(title) and not is_noise(title)


def _drafts(session, cap=MAX_DRAFTS, open_only=True) -> tuple[list[Candidate], int]:
    r = get_with_retry(session, DRAFTS, timeout=60)
    soup = BeautifulSoup(r.text, "html.parser")
    sections = soup.select("div.journal-content-article[data-analytics-asset-id]")
    if not sections:
        raise CollectorError("E-Control Begutachtungsentwürfe: no content sections, markup changed")
    out = []
    for sec in sections:
        title = " ".join((sec.get("data-analytics-asset-title") or "").split())
        text = html_to_text(sec)
        pdfs = [a["href"] for a in sec.find_all("a", href=True)
                if re.search(r"\.pdf(/|\?|$)|-pdf$", a["href"], re.I)]
        if not title or not pdfs or not _wanted(title) or (open_only and _closed(" ".join(text.split()))):
            continue
        sid = f"gas-econtrol-entwurf-{sec['data-analytics-asset-id']}"
        stamp = re.search(r"[?&]t=(\d{13})\b", pdfs[0])
        day = (datetime.fromtimestamp(int(stamp.group(1)) / 1000, tz=timezone.utc).date().isoformat()
               if stamp else None)
        _SECTIONS[sid] = {"text": text, "pdf": urljoin(BASE, pdfs[0])}
        out.append(Candidate(sid, title, day, f"{DRAFTS}#{sec['data-analytics-asset-id']}"))
        if len(out) >= cap:
            break
    return out, len(sections)


def _press(session, cap=MAX_PRESS) -> tuple[list[Candidate], int]:
    r = get_with_retry(session, PRESS, timeout=60)
    soup = BeautifulSoup(r.text, "html.parser")
    links = soup.find_all("a", href=_PRESS_HREF)
    if not links:
        raise CollectorError("E-Control Pressemeldungen: no release links, markup changed")
    found: dict[str, Candidate] = {}
    for a in links:
        m = _PRESS_HREF.search(a["href"])
        sid = f"gas-econtrol-presse-{m.group(3)}"
        row = a.find_parent("tr")
        head = row.find("h2") if row else None
        title = " ".join((head.get_text(" ", strip=True) if head else a.get("aria-label", "")).split())
        if sid in found or not title or not _wanted(title):
            continue
        lead = " ".join(row.get_text(" ", strip=True).split()) if row else ""
        stated = re.search(r"\(([^()]{0,30}20\d{2})\)\s*$", lead)
        url = (f"{BASE}/aktuelle-pressemeldungen/-/asset_publisher/{m.group(1)}/content/"
               f"{m.group(2)}?p_r_p_assetEntryId={m.group(3)}")
        found[sid] = Candidate(sid, title, _first_date(stated.group(1)) if stated else None, url)
        if len(found) >= cap:
            break
    return list(found.values()), len(links)


def discover(session):
    found, errors, seen = [], [], 0
    for name, route in (("Begutachtungsentwürfe", _drafts), ("Pressemeldungen", _press)):
        try:
            items, n = route(session)
            seen += n
            found.extend(items)
        except CollectorError as exc:
            errors.append(f"{name}: {exc}")
    if not seen:
        raise UpstreamUnavailable("E-Control yielded nothing. " + " | ".join(errors)[:300])
    if not found:
        raise QuietRun("No open gas draft and no gas press release at E-Control", seen=seen)
    return f"{DRAFTS} + {PRESS}", found


def fetch_content(session, candidate: Candidate) -> str:
    section = _SECTIONS.get(candidate.source_id)
    if section:
        parts = [candidate.title, section["text"]]
        try:
            r = get_with_retry(session, section["pdf"], timeout=90)
            if not candidate.publication_date:
                # No stamp in the link: the document's upload time is the best date there is.
                try:
                    candidate.publication_date = parsedate_to_datetime(
                        r.headers.get("Last-Modified", "")).date().isoformat()
                except (TypeError, ValueError):
                    pass
            parts.append(f"--- Entwurf ({section['pdf']}) ---\n" + extract_pdf_text(r.content).strip())
        except Exception as exc:  # the section text alone still describes the consultation
            parts.append(f"(Entwurfsdokument nicht lesbar: {exc})")
        return "\n\n".join(parts)[:MAX_CONTENT_CHARS]

    r = get_with_retry(session, candidate.url, timeout=60)
    soup = BeautifulSoup(r.text, "html.parser")
    articles = soup.select("div.journal-content-article") or [soup.select_one("#main-content") or soup]
    text = html_to_text(max(articles, key=lambda d: len(d.get_text())))
    if not candidate.publication_date:
        m = re.search(r"\(\s*Wien,([^()]{0,30})\)", text)
        candidate.publication_date = _first_date(m.group(1)) if m else _first_date(text[:1500])
    if len(text) < 300:
        raise CollectorError(f"E-Control release yielded too little text: {candidate.url}")
    return text[:MAX_CONTENT_CHARS]


def discover_archive(session, start: str, end: str):
    """Backfill: the same two pages without the caps, closed drafts included.
    The press page holds every release of the running year and the drafts
    page every section still online, so nothing further back is listed (a
    window in an earlier year finds only what is still on these pages). Both
    are undated on the listing and dated on fetch (DATE_REFINED_ON_FETCH)."""
    found, errors = [], []
    for name, route in (("Begutachtungsentwürfe", lambda s: _drafts(s, cap=10**6, open_only=False)),
                        ("Pressemeldungen", lambda s: _press(s, cap=10**6))):
        try:
            items, _ = route(session)
            found.extend(items)
        except CollectorError as exc:
            errors.append(f"{name}: {exc}")
    if errors and not found:
        raise UpstreamUnavailable("E-Control yielded nothing. " + " | ".join(errors)[:300])
    return f"{DRAFTS} + {PRESS} (all sections, whole year)", found
