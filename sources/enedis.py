"""Enedis — French distribution system operator (about 95 % of French distribution).

Enedis is a DSO. The monitor has no DSO document type, so this adapter files
under "TSO", the closest type it has (a regulated network operator publishing
its own access rules); the institution name says which operator it is.

robots.txt (www.enedis.fr, read 25 December 2026): one group, `User-agent: *`,
`Crawl-delay: 30`, Drupal defaults, and wildcard bans on any address that
contains `recherche`, `term`, `field`, `sort`, `filter=`, `f[0]=`, `LCID=` or
`thematique[]=`, plus /collectivite/. No AI crawler is named. Two consequences
shape this adapter:

  * Every request waits 31 seconds after the previous one, listings and
    documents alike, and nothing is retried inside that time. A run therefore
    reads very little: three listing pages (five at most) and at most
    MAX_ITEMS documents.
  * The listings' own filters (document type, theme, sort order, keyword) are
    all built from `field_type_target_id`, `term_node_tid_depth` and `sort_by`
    parameters and are therefore forbidden. Only the unfiltered listings and
    their `?page=N` pager are read, and the narrowing is done here on the
    title. A press release whose address happens to contain one of the banned
    strings ("long-terme", "sortie" ...) is left out for the same reason.

Three routes, in this order.

1. Documentation de référence, https://www.enedis.fr/documents — the single
   listing of the Documentation Technique de Référence (DTR), the Référentiel
   clientèle, the Catalogue des prestations and the information documents,
   newest first, five per page. This is where a new or revised connection
   procedure, queue rule, connection-offer or access-contract model (CARD,
   CRAE, GRD-F), connection-charge scale, NEBEF / profiling / flow
   reconstruction rule or TURPE implementation note appears. Each entry
   carries a date, the note's reference and a summary, and links the PDF at
   /media/<id>/download. The date is an editorial date-only field, and on the
   note checked (Enedis-MOP-RES_068E, 11/12/2026) it equals the "date
   d'application" of the newest line of the version table inside the PDF: it
   is the date of the version, not a page-modified stamp. The media id is
   reused when a note is revised, so the source id is the media id plus that
   date: a new version is a new document, an unchanged note is not re-reported.
   Checked on four more notes on 26 December 2026: three equal the date
   d'application of the newest version line exactly, one is four days after it
   (listed 03/11/2026, applicable 30/10/2026). The PDFs print no separate
   publication date. So: the version's date as Enedis enters it by hand, equal
   to or a few days after the date d'application.
   One exception is corrected here. A superseded version that Enedis keeps
   online ("... - Version applicable du 11/03/2026 au 02/09/2026") is listed
   under the day it was superseded; it is dated by the first date in its
   title instead, the day that version began to apply.

2. Press room, https://www.enedis.fr/presse — five items per page with the
   time of publication. Kept only when the title announces a rule or a
   procedure (flexibility, connection, tariff / off-peak reform, storage,
   data centres, tenders); storms, fraud operations, partnerships, surveys,
   recruitment, governance and results are dropped.

3. Local flexibility page, https://www.enedis.fr/co-construction-flexibilite-locale
   — a hand-edited page, not a listing. Three things are taken from it:
   the two newest tender rows ("Appel d'offres 2026 S2 – RFQ-2602"), dated by
   the sentence "Enedis lance le 05 novembre 2026 ..." when the row has one,
   with the row's text and its Règlement de consultation (or Cahier des
   charges) as content; the results document of those rows; and any document
   labelled "Règles ..." (the experimental rules of the RTE–Enedis local
   flexibility portal). Results and rules documents carry NO publication date
   on the page (the "2026-09-01" in front of the rules label is the document's
   own date, not the day it was put online), so their date is None and the
   monitor's first-seen logic decides.

Freshness. Dated items older than MAX_AGE_DAYS are dropped in discover(), not
left to the runner: the runner re-reads every document it has fetched before
for as long as the listing shows it, and at 31 seconds a request that would
spend minutes per run on notes that can no longer be reported. A second page
of a listing is read only when every item of the first is still inside the
window (Enedis sometimes publishes a batch of notes on one day).

Left out, and why:
  * www.enedis.fr has no RSS feed and no JSON:API link on these pages; /search
    and the keyword search are forbidden by robots.txt. sitemap.xml lists the
    press pages but its lastmod is a modified stamp (two-thirds of the press
    pages show the same day in August 2026), so it is not used for dates.
  * Enedis runs no public consultation page of its own. Changes to the DTR and
    the Référentiel clientèle are discussed in the working groups held under
    CRE (GTE, and the CURDE, Comité des Utilisateurs du Réseau de Distribution
    d'Électricité); their platform, concertation.cre.fr, opens on a login
    form and is not read. RTE's concerte.fr is read by the `rte` adapter.
    The outcome of those discussions is the note published at route 1.
  * flexibilites-locales.enedis.fr (the tender platform) is a JavaScript
    application that answers every address, robots.txt included, with its
    shell; the common RTE–Enedis portal is hosted by EPEX SPOT
    (portailflexibilites-rte-enedis.epexspot.com). Neither is read: the tender
    documents and the portal rules are published on route 3.
  * data.enedis.fr (open data) holds measurement datasets, not rule documents.
  * S3REnR schemes are published by RTE and the prefectures, not listed here;
    an Enedis note about them would arrive through route 1.
  * Spreadsheets (lists of lots) and webinar slides on the flexibility page.
"""
from __future__ import annotations

import re
import time
from datetime import date, datetime
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  extract_pdf_text, html_to_text, looks_like_pdf, slugify, MAX_CONTENT_CHARS)

INSTITUTION = "Enedis"
DOCUMENT_TYPE = "TSO"            # no DSO type in the monitor; see the docstring
MAX_AGE_DAYS = 21

BASE = "https://www.enedis.fr"
DOCUMENTS = f"{BASE}/documents"
PRESS = f"{BASE}/presse"
FLEX = f"{BASE}/co-construction-flexibilite-locale"
CRAWL_DELAY = 31.0               # robots.txt: Crawl-delay 30
MAX_ITEMS = 6                    # documents fetched per run, each 31 s apart
MAX_PAGES = 2                    # per listing; the second only for a batch day
ARCHIVE_MAX_PAGES = 60           # per listing in discover_archive(): about 300 items
FLEX_ROWS = 2                    # newest tender rows read on the flexibility page

# robots.txt wildcard bans, applied to path and query of every address requested.
_ROBOTS_BAN = re.compile(
    r"recherche|term|field|sort|filter=|f\[0\]=|f%5B0%5D=|LCID=|thematique|"
    r"^/(core|profiles|admin|search|user|collectivite|node/add|comment/reply)/", re.I)

_MEDIA = re.compile(r"/media/(\d+)/download")
_REF = re.compile(r"Enedis-[A-Z]{2,4}-[A-Z]{2,4}_\d+[A-Z]?")

# Reference documents: what a market-design reader wants from the DTR and the
# Référentiel clientèle. Wide on purpose; the AI gate reads every document.
_DOC_KEEP = re.compile(
    r"raccordement|file d.attente|\bORA\b|offres? de raccordement|alternative|"
    r"flexibilit|stockage|batterie|injecter et de soutirer|data ?cent|centres? de données|"
    r"S3REnR|schémas? régiona|écrêtement|limitation|effacement|\bNEBEF\b|"
    r"reconstitution des flux|profilage|profils?\b|responsables? d.équilibre|périmètre|"
    r"ajustement|mécanisme de capacité|agrégat|contrat d.accès|\bCARD\b|\bCRAE\b|\bCART\b|"
    r"\bGRD-F\b|contrat unique|\bTURPE\b|tarif|barème|autoconsommation|indisponibilit|"
    r"réservation de capacité|capacités? d.accueil|consultation|concertation|"
    r"services? système|communautés? d.énergie|partage d.énergie|appels? d.offres", re.I)
_DOC_DROP = re.compile(
    r"SéQuélec|sequelec|matériels?\b|fiches? de collecte|formulaire|"
    r"état des publications|bilan électrique|charte|dysfonctionnement|"
    r"colonnes? montantes?|branchement provisoire|éclairage public|très haut débit|"
    r"données de mesure|accès aux données|rapport d.activité", re.I)

# Press: only what announces a rule or a procedure.
_PRESS_KEEP = re.compile(
    r"flexibilit|raccordement|file d.attente|appels? d.offres|\bTURPE\b|tarif|"
    r"heures creuses|S3REnR|stockage|batterie|data ?cent|centres? de données|effacement|"
    r"consultation|concertation|procédure|autoconsommation|capacités? d.accueil|"
    r"\brègles?\b|mécanisme|marché de l.électricité|agrégat", re.I)
_PRESS_DROP = re.compile(
    r"tempête|cyclone|intempérie|orage|inondation|neige|canicule|réaliment|renfort|"
    r"recrut|alternan|élèves|campus|formera|partenariat|mécénat|fraude|gouvernance|"
    r"devient direct|nomm|résultats (annuels|semestriels|financiers)|satisf|enquête|"
    r"baromètre|oiseaux|biodiversité|panorama|Tour de France|olympi|open data|"
    r"flottes?|km parcourus|bornes? de recharge|recharge électrique|rapport annuel", re.I)

# A superseded version kept online: "... - Version applicable du 11/03/2026 au 02/09/2026".
# The listing dates it by the day it was superseded; its own date is the first one.
_SUPERSEDED = re.compile(r"version applicable du (\d{2})/(\d{2})/(\d{4}) au", re.I)
_FLEX_DOC = re.compile(r"^(?:\d{4}-\d{2}-\d{2}\s+)?règles\b", re.I)
_FLEX_RESULTS = re.compile(r"^résultats\b", re.I)
_FLEX_SPEC = (re.compile(r"règlement de consultation", re.I),
              re.compile(r"cahier des charges", re.I))
_TENDER = re.compile(r"appel d.offres\s+(\d{4})\s*(S\d)?", re.I)
_LAUNCH = re.compile(
    r"lance le (\d{1,2})(?:er)?\s+(janvier|février|mars|avril|mai|juin|juillet|août|"
    r"septembre|octobre|novembre|décembre)\s+(\d{4})", re.I)
_MONTHS = {m: n for n, m in enumerate(
    "janvier février mars avril mai juin juillet août septembre octobre novembre décembre".split(), 1)}

_last_request = 0.0
_notes: dict[str, str] = {}      # source_id -> text the listing printed about the item
_pages: dict[str, str] = {}      # listing address -> HTML, so one process pages once


def _allowed(url: str) -> bool:
    p = urlparse(url)
    if p.netloc and p.netloc != "www.enedis.fr":
        return False
    return not _ROBOTS_BAN.search(p.path + (f"?{p.query}" if p.query else ""))


def _get(session, url: str, timeout: int = 60):
    """One request, never sooner than 31 s after the last, never retried."""
    global _last_request
    if not _allowed(url):
        raise CollectorError(f"Enedis robots.txt forbids {url}")
    wait = CRAWL_DELAY - (time.monotonic() - _last_request)
    if _last_request and wait > 0:
        time.sleep(wait)
    try:
        return get_with_retry(session, url, timeout=timeout, attempts=1)
    finally:
        _last_request = time.monotonic()


def _page(session, url: str) -> str:
    if url not in _pages:
        _pages[url] = _get(session, url).text
    return _pages[url]


def _clean(text: str) -> str:
    return " ".join(text.split())


def _fresh(iso: str | None) -> bool:
    if not iso:
        return True
    try:
        return (date.today() - datetime.strptime(iso, "%Y-%m-%d").date()).days <= MAX_AGE_DAYS
    except ValueError:
        return True


def _listing(session, base: str, kind: str, start: str | None = None):
    """Yield (href, title, iso_date, type, stamp_text, summary) for one listing.

    Live (start is None): page 0, and page 1 only when everything on page 0 is
    still fresh. Archive (start given): page after page, newest first, until a
    whole page is dated before `start`; a page that fails stops the run, since
    a silently shortened archive would look complete.
    """
    archive = start is not None
    for page in range(ARCHIVE_MAX_PAGES if archive else MAX_PAGES):
        url = base if not page else f"{base}?page={page}"
        try:
            html = _page(session, url)
        except CollectorError:
            if not page or archive:
                raise
            return
        soup = BeautifulSoup(html, "html.parser")
        items = soup.select("li.press-page__item")
        if not items:
            if not page:
                raise CollectorError(f"Enedis {kind} listing shows no items: markup changed")
            return               # past the last page
        all_fresh = True
        dates: list[str] = []
        for li in items:
            a = li.select_one(".press-page__field-document-link-title a[href]")
            when = li.select_one(".press-page__field-created time[datetime]")
            if not a:
                continue
            iso = (when["datetime"][:10] if when else None)
            if iso and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", iso):
                iso = None
            all_fresh = all_fresh and bool(iso) and _fresh(iso)
            if iso:
                dates.append(iso)
            node = li.select_one(".press-page__field-field-type")
            stamp = li.select_one(".press-page__field-created")
            chapo = li.select_one(".press-page__field-field-chapo")
            yield (a["href"], _clean(a.get_text(" ", strip=True)), iso,
                   _clean(node.get_text(" ", strip=True)) if node else "",
                   _clean(stamp.get_text(" ", strip=True)) if stamp else "",
                   chapo.get_text("\n", strip=True) if chapo else "")
        if archive:
            if dates and max(dates) < start:
                return
        elif not all_fresh:
            return
    if archive:
        raise CollectorError(
            f"Enedis {kind} listing did not reach {start} within {ARCHIVE_MAX_PAGES} pages")


def _documents(session, start: str | None = None):
    kept, seen = [], 0
    for href, title, iso, dtype, stamp, chapo in _listing(session, DOCUMENTS, "documents", start):
        m = _MEDIA.search(href)
        if not m or not title:
            continue
        seen += 1
        if _DOC_DROP.search(title) or not _DOC_KEEP.search(title):
            continue
        old = _SUPERSEDED.search(title)
        if old:
            iso = f"{old.group(3)}-{old.group(2)}-{old.group(1)}"
        ref = _REF.search(stamp)
        sid = f"enedis-doc-{m.group(1)}-{iso.replace('-', '') if iso else 'nodate'}"
        _notes[sid] = "\n".join(x for x in (dtype, stamp, chapo) if x)
        kept.append(Candidate(sid, f"{title} [{ref.group(0)}]" if ref else title, iso,
                              urljoin(BASE, href)))
    if not seen:
        raise CollectorError("Enedis documents listing links no /media/<id>/download: markup changed")
    return kept, seen


def _press(session, start: str | None = None):
    kept, seen = [], 0
    for href, title, iso, dtype, stamp, chapo in _listing(session, PRESS, "press", start):
        url = urljoin(BASE, href)
        if not href.startswith("/presse/") or not title:
            continue
        seen += 1
        if _PRESS_DROP.search(title) or not _PRESS_KEEP.search(title) or not _allowed(url):
            continue
        sid = f"enedis-presse-{slugify(href.rsplit('/', 1)[-1])}"
        _notes[sid] = "\n".join(x for x in (dtype, stamp, chapo) if x)
        kept.append(Candidate(sid, title, iso, url))
    return kept, seen


def _flex(session, rows_read: int | None = FLEX_ROWS):
    soup = BeautifulSoup(_page(session, FLEX), "html.parser")
    main = soup.select_one("main") or soup
    kept: list[Candidate] = []
    rows = [tr for tr in main.select("table tr") if _TENDER.search(tr.get_text(" ", strip=True)[:120])]
    if not rows:
        raise CollectorError("Enedis flexibility page shows no tender rows: markup changed")
    for tr in rows[:rows_read]:
        text = _clean(tr.get_text(" ", strip=True))
        head = tr.find("strong")
        label = _clean(head.get_text(" ", strip=True)) if head else text[:80]
        t = _TENDER.search(label) or _TENDER.search(text)
        tender = f"{t.group(1)}-{(t.group(2) or 'ao').lower()}"
        name = f"Appel d'offres {t.group(1)}{' ' + t.group(2).upper() if t.group(2) else ''}"
        links = [(a["href"], _clean(a.get_text(" ", strip=True))) for a in tr.select("a[href]")
                 if _MEDIA.search(a["href"])]
        launch = _LAUNCH.search(text)
        if launch:
            iso = f"{launch.group(3)}-{_MONTHS[launch.group(2).lower()]:02d}-{int(launch.group(1)):02d}"
            spec = next((h for rx in _FLEX_SPEC for h, lab in links if rx.search(lab)), None)
            sid = f"enedis-flex-ao-{tender}"
            _notes[sid] = text
            kept.append(Candidate(sid, f"Flexibilités locales : {name} – lancement de l'appel d'offres",
                                  iso, urljoin(BASE, spec) if spec else FLEX))
        for href, lab in links:
            if _FLEX_RESULTS.search(lab):
                sid = f"enedis-flex-resultats-{_MEDIA.search(href).group(1)}"
                _notes[sid] = text
                kept.append(Candidate(sid, f"Flexibilités locales : {lab}", None, urljoin(BASE, href)))
    for a in main.select("a[href]"):
        m = _MEDIA.search(a["href"])
        lab = _clean(a.get_text(" ", strip=True))
        if m and _FLEX_DOC.search(lab):
            sid = f"enedis-flex-regles-{m.group(1)}"
            _notes[sid] = lab
            kept.append(Candidate(sid, f"Flexibilités locales : {lab}", None, urljoin(BASE, a["href"])))
    return kept


def scan(session):
    """Everything the title filters keep, whatever its age: (candidates, items read)."""
    docs, seen = _documents(session)
    found = {c.source_id: c for c in docs}
    for route in (_press, _flex):
        try:
            got = route(session)
        except CollectorError:
            continue             # the documents listing answered; a side route did not
        if isinstance(got, tuple):
            seen += got[1]
            got = got[0]
        for c in got:
            found.setdefault(c.source_id, c)
    return list(found.values()), seen


def discover(session):
    found, seen = scan(session)
    fresh = [c for c in found if _fresh(c.publication_date)]
    # Dated items first, newest first; undated flexibility documents after.
    fresh.sort(key=lambda c: (c.publication_date or "0000-00-00", c.source_id), reverse=True)
    if not fresh:
        raise QuietRun(
            f"No Enedis rule document or announcement of the last {MAX_AGE_DAYS} days among "
            f"{seen} newest reference documents and press items ({len(found)} passed the title filter)",
            seen=seen)
    return DOCUMENTS, fresh[:MAX_ITEMS]


def discover_archive(session, start: str, end: str):
    """Backfill discovery for a closed window: same filters and source ids as
    discover(), no age cut, dated items only.

    Pages /documents and /presse (31 s apart) until a whole page is dated
    before `start`, and adds the tender-launch rows of the flexibility page
    whose launch date falls in the window. Two limits of the source: the
    documents listing shows only the current version of each note, so a version
    superseded later is no longer there; and the undated results and rules
    documents of the flexibility page cannot be placed in a window.
    """
    found: dict[str, Candidate] = {}
    docs, _ = _documents(session, start)
    press, _ = _press(session, start)
    tenders = [c for c in _flex(session, None) if c.source_id.startswith("enedis-flex-ao-")]
    for c in docs + press + tenders:
        if c.publication_date and start <= c.publication_date <= end:
            found.setdefault(c.source_id, c)
    return DOCUMENTS, sorted(found.values(), key=lambda c: (c.publication_date, c.source_id))


def fetch_content(session, candidate: Candidate) -> str:
    parts = [candidate.title]
    note = _notes.get(candidate.source_id)
    if note:
        parts.append(note)
    if candidate.url == FLEX:
        if not note:
            raise CollectorError(f"Enedis tender row has no text: {candidate.source_id}")
        return "\n\n".join(parts)[:MAX_CONTENT_CHARS]
    r = _get(session, candidate.url, timeout=120)
    if looks_like_pdf(r):
        text = extract_pdf_text(r.content).strip()
        if not text:
            raise CollectorError(f"Enedis PDF yielded no text: {candidate.url}")
        parts.append(text)
        return "\n\n".join(parts)[:MAX_CONTENT_CHARS]
    if _MEDIA.search(candidate.url):
        raise CollectorError(f"Enedis document is not a PDF: {candidate.url}")
    soup = BeautifulSoup(r.text, "html.parser")
    for tag in soup(["script", "style", "noscript", "form"]):
        tag.decompose()
    body = soup.select_one(".document-full__content") or soup.select_one("main")
    text = html_to_text(body).strip() if body else ""
    if len(text) < 200:
        raise CollectorError(f"Enedis press page yielded no text: {candidate.url}")
    return "\n\n".join([candidate.title, text])[:MAX_CONTENT_CHARS]
