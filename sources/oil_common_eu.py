"""Vocabulary and helpers for the European national OIL adapters.

sources/oil_common.py holds the English vocabulary and the Federal Register
client. The national adapters added in December 2026 read ministries,
stockholding and fuel-mandate agencies and upstream regulators in their own
languages, so the oil test needs the words those bodies use: crude and
petroleum, the refined products, compulsory and strategic stocks, the
renewable-fuel and greenhouse-gas quota schemes, upstream licensing, and the
price or margin caps some governments set on motor fuels.

Three tests, all on the title and (where the listing gives one) the lead,
before anything is fetched:

- names_oil(text): the text names an oil-market subject in English or in one
  of the national languages;
- is_noise(text): visits, conferences, statistics, appointments, awards, in
  the same languages (the ceremonial list of sources/gov_common.py plus the
  statistics and corporate words);
- is_price_bulletin(title): the routine notice that tells motorists the
  regulated pump price for the coming day, week or fortnight (Poland daily,
  Slovenia weekly, Croatia fortnightly). The cap itself is a rule and a
  change to how it is set is kept; its periodic recalculation is a price
  bulletin and is dropped.

The module also holds the GOV.UK client shared by the UK adapters: the search
API lists a department's pages by last public update, the content API returns
the page body and its attachments. It is the same pair of documented
interfaces sources/oil_ofsi.py and sources/desnz.py use.
"""
from __future__ import annotations

import re

from bs4 import BeautifulSoup

from core import (Candidate, CollectorError, UpstreamUnavailable, extract_pdf_text,
                  get_with_retry, html_to_text, slugify, MAX_CONTENT_CHARS)
from sources.gov_common import _CEREMONIAL
from sources.oil_common import OIL_MARKET, OIL_NOISE

# ---------------------------------------------------------------------------
# Vocabulary
# ---------------------------------------------------------------------------

_TERMS = {
    "de": r"erd[öo]l|mineral[öo]l|roh[öo]l|kraftstoff|treibstoff|\bbenzin|\bdiesel|heiz[öo]l|kerosin|"
          r"raffinerie|[öo]lbevorratung|pflichtnotstandsreserve|notstandsreserve|thg-quote|"
          r"treibhausgasminderungsquote|biokraftstoff|spritpreis|tankstelle",
    "fr": r"p[ée]trol|carburant|biocarburant|raffin|gazole|fioul|k[ée]ros[èe]ne|"
          r"stocks? strat[ée]giques?|tiruert|\btirib\b|\biricc\b|hydrocarbures|produits p[ée]troliers",
    "nl": r"aardolie|olievoorra|\bolie\b|olie- en gas|brandstof|biobrandstof|\bbenzine|\bdiesel|kerosine|"
          r"raffinaderij|voorraadvorming|jaarverplichting|\bhbe'?s?\b|\bere'?s?\b|"
          r"hernieuwbare energie (?:voor|in) vervoer|energie voor vervoer|mijnbouw|gaswinning op zee",
    "es": r"petr[óo]le|petrol[ií]f|hidrocarburos|carburante|biocarburante|gasolina|gas[óo]leo|queroseno|"
          r"refiner|refino|existencias m[ií]nimas|reservas estrat[ée]gicas|\bcores\b|"
          r"combustibles renovables|productos petrol",
    "it": r"petroli|carburant|biocarburant|benzina|gasolio|cherosene|raffin|"
          r"scorte (?:petrolifere|di sicurezza|d.emergenza|strategiche|di prodotti)|\bocsit\b|"
          r"idrocarburi|accis[ae]|olio combustibile|oli minerali|biometano e altri biocarburanti",
    "sv": r"\bolj[ae]|drivmedel|\bbensin|\bdiesel|reduktionsplikt|beredskapslag|flygbr[äa]nsle|"
          r"fossila br[äa]nslen|raffinaderi|biodrivmedel|br[äa]nslebyte",
    "da": r"\bolie|\bbenzin|br[æa]ndstof|nords[øo]|beredskabslag|olieberedskab|"
          r"kulbrinte|iblandingskrav|co2-fortr[æa]ngningskrav",
    "pl": r"rop[ayęą] naftow|naftow|paliw|zapas\w* interwencyjn|zapas\w* obowiązkow|benzyn|"
          r"olej\w* napędow|biopaliw|biokomponent|\bNCW\b|rafineri|opłat\w* zapasow|opłat\w* paliwow",
    "hr": r"naft|goriv|derivat|\bbenzin|\bdizel|obvezn\w+ zalih|biogoriv|rafinerij|\bjanaf\b|marž",
    "sl": r"naft|goriv|\bbencin|\bdizl|kuriln\w+ olj|obvezn\w+ rezerv|blagovn\w+ rezerv|marž|"
          r"biogoriv|trošarin",
    "hu": r"kőolaj|üzemanyag|\bbenzin|gázolaj|árstop|árrés|finomító|készletez|\bmol\b|barátság",
    "pt": r"petr[óo]le|combust[ií]ve|gas[óo]leo|gasolina|reservas estrat[ée]gicas|biocombust|"
          r"refina[çr]|\bense\b",
}

_COMPILED = {lang: re.compile(pattern, re.I) for lang, pattern in _TERMS.items()}
OIL_EU = re.compile("|".join(_TERMS.values()), re.I)

# Statistics, corporate and event items, in the languages concerned. The
# ceremonial list of sources/gov_common.py (visits, meetings, conferences,
# memoranda, awards, studies) is applied alongside it.
EU_NOISE = re.compile(
    r"statisti|statystyk|estad[ií]stic|estat[ií]stic|bollettino|bolet[ií]n|kvartalsrapport|"
    r"jaarverslag|jahresbericht|rapport annuel|informe anual|relazione annuale|årsredovisning|"
    r"årsrapport|sprawozdani|"
    r"webinar|workshop|convegno|jornada|colloque|"
    r"vacature|stellenangebot|offre d.emploi|oferta de empleo|rekrutacj|lediga? (?:jobb|tjänst)|"
    r"nabór wniosków|javn\w+ poziv\w*|public call|"
    r"oil spill|olive|vegetable oil|olio d.oliva|aceite de oliva|huile d.olive", re.I)

_PRICE_BULLETIN = re.compile(
    r"maksymalna cena detaliczna paliw|"                              # Poland, daily
    r"^od (?:jutri|danes|torka)\b.*\bcene\b|"                         # Slovenia, weekly
    r"^(?:od \w+ )?(?:nove |niže |više |iste |nepromijenjene )+cijene (?:\w+ ){0,4}goriva$", re.I)  # Croatia


def names_oil(text: str, lang: str | None = None) -> bool:
    """True when the text names an oil-market subject, in English or nationally."""
    t = text or ""
    if lang:
        return bool(_COMPILED[lang].search(t) or OIL_MARKET.search(t))
    return bool(OIL_EU.search(t) or OIL_MARKET.search(t))


def is_noise(text: str) -> bool:
    t = text or ""
    return bool(EU_NOISE.search(t) or _CEREMONIAL.search(t) or OIL_NOISE.search(t))


def is_price_bulletin(title: str) -> bool:
    return bool(_PRICE_BULLETIN.search((title or "").strip()))


def clean(text: str | None) -> str:
    return " ".join((text or "").split())


def page_text(session, url: str, selectors: tuple[str, ...], label: str,
              timeout: int = 45, min_chars: int = 200) -> str:
    """The text of the first selector that matches, with page furniture removed."""
    r = get_with_retry(session, url, timeout=timeout)
    soup = BeautifulSoup(r.text, "html.parser")
    for tag in soup(["script", "style", "noscript", "nav", "header", "footer", "aside", "form"]):
        tag.decompose()
    node = next((n for n in (soup.select_one(s) for s in selectors) if n is not None), None)
    text = html_to_text(node if node is not None else soup).strip()
    if len(text) < min_chars:
        raise CollectorError(f"{label} page yielded too little text: {url}")
    return text


# ---------------------------------------------------------------------------
# GOV.UK (search API + content API)
# ---------------------------------------------------------------------------

GOVUK = "https://www.gov.uk"
GOVUK_SEARCH = f"{GOVUK}/api/search.json"
GOVUK_CONTENT = f"{GOVUK}/api/content"
# The document types in which policy is made (the list sources/desnz.py uses).
GOVUK_POLICY_TYPES = (
    "open_consultation", "closed_consultation", "consultation_outcome",
    "open_call_for_evidence", "closed_call_for_evidence", "call_for_evidence_outcome",
    "policy_paper", "statutory_guidance", "guidance", "notice", "regulation",
    "written_statement", "press_release", "news_story", "impact_assessment")


def govuk_rows(session, organisation: str, count: int = 200) -> tuple[str, list[dict]]:
    """A department's most recently updated policy pages, newest first."""
    params: list[tuple[str, str]] = [
        ("filter_organisations", organisation), ("order", "-public_timestamp"),
        ("count", str(count)),
        ("fields", "title,link,public_timestamp,description,content_store_document_type")]
    params += [("filter_content_store_document_type", t) for t in GOVUK_POLICY_TYPES]
    r = get_with_retry(session, GOVUK_SEARCH, timeout=45, params=params)
    try:
        rows = r.json().get("results") or []
    except ValueError as exc:
        raise UpstreamUnavailable(f"GOV.UK search API returned no JSON: {exc}")
    if not rows:
        raise UpstreamUnavailable(f"GOV.UK search API listed no pages for {organisation}")
    return f"{GOVUK_SEARCH}?filter_organisations={organisation}&order=-public_timestamp", rows


def govuk_candidate(prefix: str, row: dict) -> Candidate | None:
    title = clean(row.get("title"))
    link = row.get("link") or ""
    if not title or not link.startswith("/"):
        return None
    day = (row.get("public_timestamp") or "")[:10]
    return Candidate(f"{prefix}-{slugify(link.rstrip('/').split('/')[-1])}", title,
                     day if re.fullmatch(r"\d{4}-\d{2}-\d{2}", day) else None, f"{GOVUK}{link}")


def govuk_text(session, candidate: Candidate, description: str = "", max_pdfs: int = 1) -> str:
    """The page as GOV.UK holds it: summary, latest change note, body, the
    outcome of a consultation, the attachment list and the first PDF."""
    path = candidate.url[len(GOVUK):]
    r = get_with_retry(session, f"{GOVUK_CONTENT}{path}", timeout=45)
    try:
        page = r.json()
    except ValueError as exc:
        raise CollectorError(f"GOV.UK content API returned invalid JSON for {path}: {exc}")
    details = page.get("details") or {}
    parts = [candidate.title]
    kind = (page.get("document_type") or "").replace("_", " ")
    if kind:
        parts.append(f"Document type: {kind}")
    for label, key in (("Opened", "opening_date"), ("Closes", "closing_date")):
        if details.get(key):
            parts.append(f"{label}: {str(details[key])[:10]}")
    summary = clean(page.get("description") or description)
    if summary:
        parts.append(summary)
    history = sorted(details.get("change_history") or [],
                     key=lambda h: h.get("public_timestamp") or "", reverse=True)
    if history and history[0].get("note"):
        parts.append(f"Latest change ({(history[0].get('public_timestamp') or '')[:10]}): "
                     f"{clean(history[0]['note'])}")
    for key in ("final_outcome_detail", "public_feedback_detail", "body"):
        value = details.get(key)
        if isinstance(value, list):       # some formats carry several renderings
            value = next((b.get("content") for b in value
                          if isinstance(b, dict) and b.get("content_type") == "text/html"), "")
        if isinstance(value, str) and value.strip():
            parts.append(html_to_text(BeautifulSoup(value, "html.parser")))
    listed = [a for a in details.get("attachments") or [] if a.get("title")]
    if listed:
        parts.append("Documents on this page:\n" + "\n".join(f"- {clean(a['title'])}" for a in listed))
    read = 0
    for a in listed:
        url = a.get("url") or ""
        if read >= max_pdfs or a.get("content_type") != "application/pdf" \
                or not url.startswith("https://assets.publishing.service.gov.uk/"):
            continue
        try:
            pdf = extract_pdf_text(get_with_retry(session, url, timeout=90).content)
        except Exception:  # a scanned or broken PDF leaves the page text standing
            continue
        read += 1
        if len(pdf) >= 200:
            parts.append(f"--- {clean(a['title'])} ---\n{pdf}")
    text = "\n\n".join(p for p in parts if p)
    if len(text) < 200:
        raise CollectorError(f"GOV.UK content API yielded too little text: {candidate.url}")
    return text[:MAX_CONTENT_CHARS]
