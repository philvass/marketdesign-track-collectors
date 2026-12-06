"""Vocabulary and readers shared by the European metals adapters.

Not a source. metals_common.py holds the English vocabulary and the monitor's
REGION and is left as it is; this module adds what the adapters for market
bodies, the United Kingdom and the national mining authorities need on top:

  * METALS_EU — the metals and mining vocabulary in German, French, Italian,
    Spanish, Portuguese, Swedish, Norwegian, Finnish, Dutch and Polish.
  * RULE_EU — words that name an instrument (a law, decree, regulation,
    consultation, strategy, guidance, fee or duty). National sources publish
    mostly project and corporate news; a title has to name an instrument as
    well as a metals subject to be kept.
  * NOISE_EU — the recurring items that are never a rule, in those languages.
  * govuk_search / govuk_candidate / govuk_text — the GOV.UK search and
    content APIs, read the way sources/oil_ofsi.py reads them.
  * page_text — the text of one server-rendered page.

The tests are on word stems and deliberately approximate. They err towards
dropping: a missed item costs less here than a stream of project news.
"""
from __future__ import annotations

import re

from bs4 import BeautifulSoup

from core import (Candidate, CollectorError, UpstreamUnavailable, extract_pdf_text,
                  get_with_retry, html_to_text, slugify, MAX_CONTENT_CHARS)
from sources.metals_common import METALS, NOISE

METALS_EU = re.compile(
    # German
    r"\bstahl|edelstahl|kupfer|\bzink\b|\bzinn\b|edelmetall|metalle?\b|rohstoff|bergbau|bergrecht|"
    r"seltene[nr]? erden|schrott|"
    # French
    r"\bacier|sid[ée]rurg|\bcuivre|[ée]tain\b|m[ée]taux|m[ée]tal\b|mati[èe]res? premi[èe]res?|"
    r"minerai|\bminier|\bmini[èe]re|\bmines?\b|terres rares|ferraille|"
    # Italian
    r"acciai|allumini|\brame\b|nichel|\bzinco\b|metalli\b|materie prime|minerar|miniere|"
    r"terre rare|rottam|ex[- ]ilva|"
    # Spanish and Portuguese
    r"\bacero|\ba[çc]o\b|alum[ií]nio|\bcobre\b|n[ií]quel|esta[ñn]o|metales|metais|"
    r"materias primas|mat[ée]rias[- ]primas|miner[ií]a|\bminer[oa]s?\b|\bminas\b|\blitio\b|\bl[ií]tio\b|"
    r"tierras raras|terras raras|chatarra|sucata|dep[óo]sitos minerais|recursos geol[óo]gicos|"
    r"industrias extractivas|ind[úu]stria extrativa|"
    # Swedish and Norwegian
    r"\bstål|koppar|kobber|\btenn\b|metall|råvar|råstoff|gruv|bergverk|mineral|"
    r"jordartsmetall|jordarter|skrot\b|bearbetningskoncession|undersökningstillstånd|"
    # Finnish
    r"teräs|kupari|nikkeli|sinkki|kaivos|kaivannais|malminetsin|raaka-ain|"
    # Dutch and Polish
    r"\bstaal|grondstoffen|\bmetalen\b|mijnbouw|\bstali?\b|miedzi?\b|surowc|górnic|kopalin|hutnic",
    re.I)

RULE_EU = re.compile(
    # English
    r"\b(?:act|bill|law|legislation|regulations?|order|decree|rules?|rulebook|guidance|guidelines|"
    r"consultations?|call for evidence|strategy|action plan|policy|measures?|duty|duties|tariffs?|"
    r"quotas?|safeguards?|anti-dumping|countervailing|sanctions?|licen[cs]e|standards?|"
    r"methodolog\w+|specifications?|amend\w*|decision|determination|notice|"
    r"royalt\w+|tax|fees?|levy)\b|"
    # German
    r"gesetz|verordnung|novelle|richtlinie|strategie|konsultation|anhörung|eckpunkte|zoll\b|zölle|"
    # French
    r"\bloi\b|d[ée]cret|arr[êe]t[ée]|ordonnance|code minier|r[èe]glement|consultation|strat[ée]gie|"
    r"\bplan\b|redevance|"
    # Italian
    r"decreto|\blegge\b|\bdl\b|\bddl\b|regolament|circolare|consultazione|strategia|piano|"
    r"\bdazi\b|salvaguardia|linee guida|norme|"
    # Spanish and Portuguese
    r"real decreto|\bley\b|\blei\b|decreto|\borden\b|reglament|regulament|resoluci[óo]n|portaria|"
    r"despacho|consulta p[úu]blica|audiencia|estrategia|estrat[ée]gia|hoja de ruta|"
    # Swedish and Norwegian
    r"\blag\b|lagen\b|\blov\b|loven\b|minerallag|minerallov|förordning|forskrift|föreskrift|"
    r"remiss|høring|proposition|lagrådsremiss|regeringsuppdrag|utredning|strategi|"
    r"vederlag|avgift|unntak|regelverk|veileder|vägledning|"
    # Finnish
    r"\blaki\b|kaivoslaki|asetus|lausunto|kaivosvero|strategia|"
    # Dutch and Polish
    r"\bwet\b|wetsvoorstel|besluit|regeling|ustaw|rozporządzeni|konsultacj|polityk",
    re.I)

NOISE_EU = re.compile(
    # events, people, visits
    r"konferenz|tagung|veranstaltung|besuch\b|conf[ée]rence|colloque|s[ée]minaire|\bvisite\b|"
    r"convegno|\bevento\b|incontr[ao]|\bvisita\b|jornada|congreso|"
    r"konferens|seminarium|\bbesök|konferanse|seminar|sommerjobb|sommarjobb|åpningstider|öppettider|"
    r"stilling ledig|lediga? (?:jobb|tjänst)|"
    # statistics, prices, reports
    r"statisti[kc]|preismonitor|estad[ií]stica|estat[ií]stica|statistich|världspris|metallpris|"
    r"priserna på|rapport d.activit[ée]|årsredovisning|årsrapport|"
    # funding and tenders
    r"förderaufruf|förderprogramm|appel à projets|appel à manifestation|bando\b|incentiv|"
    r"agevolazion|convocatoria|ayudas|subvenci|utlysning|tilskudd|"
    # single sites and company tables
    r"tavolo\b|vertenza|stabilimento|permis exclusif|concession de |carri[èe]res?\b",
    re.I)


def metals_title(title: str) -> bool:
    """A metals subject in any of the languages read, and not a non-rule item."""
    t = title or ""
    return bool(METALS.search(t) or METALS_EU.search(t)) and not (NOISE.search(t) or NOISE_EU.search(t))


def rule_title(title: str) -> bool:
    """A metals subject AND an instrument. For sources that also carry project news."""
    return metals_title(title) and bool(RULE_EU.search(title or ""))


# --------------------------------------------------------------------------
# GOV.UK (search API + content API), as in sources/oil_ofsi.py
# --------------------------------------------------------------------------

GOVUK = "https://www.gov.uk"
GOVUK_SEARCH = f"{GOVUK}/api/search.json"
GOVUK_CONTENT = f"{GOVUK}/api/content"
# Never a rule: the organisation's own pages, registers, statistics, speeches.
GOVUK_SKIP = {"about", "organisation", "corporate_information", "corporate_report", "statistics",
              "official_statistics", "national_statistics", "transparency", "transparency_data",
              "speech", "foi_release", "document_collection", "research", "promotional",
              "form", "map", "world_news_story", "authored_article", "case_study"}
_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
GOVUK_DESCRIPTIONS: dict[str, str] = {}


def govuk_search(session, organisations: tuple[str, ...], count: int = 150) -> list[dict]:
    """The most recently updated pages of the organisations, unfiltered."""
    r = get_with_retry(session, GOVUK_SEARCH, timeout=45, params={
        "filter_organisations": list(organisations), "order": "-public_timestamp", "count": count,
        "fields": "title,link,public_timestamp,format,description,content_store_document_type"})
    try:
        rows = r.json().get("results") or []
    except ValueError as exc:
        raise UpstreamUnavailable(f"GOV.UK search API returned no JSON: {exc}")
    if not rows:
        raise UpstreamUnavailable(f"GOV.UK search API listed no pages for {', '.join(organisations)}")
    return rows


def govuk_kind(row: dict) -> str:
    return row.get("content_store_document_type") or row.get("format") or ""


def govuk_candidate(prefix: str, row: dict) -> Candidate | None:
    title = " ".join((row.get("title") or "").split())
    link = row.get("link") or ""
    if not title or not link.startswith("/") or govuk_kind(row) in GOVUK_SKIP \
            or row.get("format") in GOVUK_SKIP:
        return None
    day = (row.get("public_timestamp") or "")[:10]
    sid = f"{prefix}-{slugify(link.rstrip('/').split('/')[-1])}"
    GOVUK_DESCRIPTIONS[sid] = " ".join((row.get("description") or "").split())
    return Candidate(sid, title, day if _DAY.fullmatch(day) else None, f"{GOVUK}{link}")


def govuk_blurb(row: dict) -> str:
    return " ".join(f"{row.get('title') or ''} {row.get('description') or ''}".split())


def govuk_text(session, candidate: Candidate, max_pdfs: int = 2) -> str:
    """Summary, latest change note, body, attachment list and the first PDFs."""
    path = candidate.url[len(GOVUK):]
    r = get_with_retry(session, f"{GOVUK_CONTENT}{path}", timeout=45)
    try:
        page = r.json()
    except ValueError as exc:
        raise CollectorError(f"GOV.UK content API returned invalid JSON for {path}: {exc}")
    details = page.get("details") or {}
    parts = [candidate.title]
    description = " ".join((page.get("description")
                            or GOVUK_DESCRIPTIONS.get(candidate.source_id) or "").split())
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
    for key in ("final_outcome_detail", "public_feedback_detail"):   # consultation outcomes
        if details.get(key):
            parts.append(html_to_text(BeautifulSoup(details[key], "html.parser")))
    listed = [a for a in details.get("attachments") or [] if a.get("title")]
    if listed:
        parts.append("Documents on this page:\n" + "\n".join(
            f"- {' '.join(a['title'].split())}" for a in listed))
    read = 0
    for a in listed:
        url = a.get("url") or ""
        if read >= max_pdfs or a.get("content_type") != "application/pdf" \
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


# --------------------------------------------------------------------------
# One server-rendered page
# --------------------------------------------------------------------------

def soup_of(response) -> BeautifulSoup:
    """Parse from bytes so the page's own charset declaration is honoured."""
    return BeautifulSoup(response.content, "html.parser")


def page_text(session, candidate: Candidate, selectors: tuple[str, ...] = ("main",),
              minimum: int = 200, cut: tuple[str, ...] = ()) -> str:
    """Text of the first matching container, with the title on top.

    `cut` lists markers after which the page is boilerplate (share links,
    related items) and is dropped.
    """
    r = get_with_retry(session, candidate.url, timeout=45)
    soup = soup_of(r)
    for tag in soup(["script", "style", "noscript", "nav", "header", "footer", "aside", "form"]):
        tag.decompose()
    node = next((n for n in (soup.select_one(s) for s in selectors) if n), None) or soup
    text = html_to_text(node).strip()
    for marker in cut:
        text = text.split(marker)[0].strip()
    if len(text) < minimum:
        raise CollectorError(f"Page yielded too little text ({len(text)} chars): {candidate.url}")
    if candidate.title[:40] not in text[:400]:
        text = f"{candidate.title}\n\n{text}"
    return text[:MAX_CONTENT_CHARS]
