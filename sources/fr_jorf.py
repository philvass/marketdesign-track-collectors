"""Journal officiel de la République française (JORF) — French energy law as published.

What this adds: the signed texts. The `cre` adapter reads the regulator, `rte`
the system operator and `fr_gov` the ministry's consultations on DRAFTS; none of
them sees the decree, arrêté, ordonnance or law once it is in the Journal
officiel: the capacity mechanism decrees, the post-ARENH nuclear arrangements
(versement nucléaire universel, the tax on the use of nuclear fuel), the PPE
decree, tender specifications and support schemes for renewables, grid
connection rules for large consumers, TURPE, storage, demand response,
guarantees of origin.

Route read: DILA's open data, https://echanges.dila.gouv.fr/OPENDATA/JORF/
(Licence Ouverte; the host has no robots.txt: it answers 404, so nothing is
forbidden and no crawl delay is asked; two seconds are left between requests
anyway). The directory is a plain Apache index of tar.gz archives named
JORF_<yyyymmdd>-<hhmmss>.tar.gz, at most a few per day:

  - a small archive (60-400 KB) made in the early hours, or in the morning when
    the issue is late: that day's issue of the Journal officiel, complete;
  - a large one (1-8 MB) each evening: the same issue again, enriched, together
    with re-issued older texts whose links or metadata changed. Compared on
    23 December 2026, every text of the day in the evening archive was already
    in the morning one, so the evening archives are not read;
  - now and then a tiny one (under 30 KB) correcting a single old text.

The archives with a listed size of at most MAX_ARCHIVE_KB made in the last
LOOKBACK_DAYS days are downloaded (about six files, 1-2 MB in all). Each holds
one XML file per text (texte/version/...: NATURE, NOR, DATE_PUBLI, TITREFULL,
MINISTERE, notice, visas, signatories), one per article (article/...: the body,
tied to its text by CONTEXTE/TEXTE/@cid), and the table of contents
(texte/struct and section_ta), which gives the order of the articles.

Publication date is DATE_PUBLI from the text's own XML, the date of the issue
it appeared in. The archive's file name and the server's "last modified" are
never used as a date, and a text whose DATE_PUBLI is not a real date within the
window is dropped: that is what keeps a re-issued text of 2015 out.

Kept: laws, ordonnances, decrees and arrêtés whose TITLE concerns the rules of
the electricity market (see _STRONG and _WEAK). The ministry in charge of
energy has changed name and NOR code with each government, so NOR is only used
as a supporting signal: a weak word (stockage, raccordement, appel d'offres,
tarifs ...) counts when the title also speaks of energy or when the text comes
from the energy directorate (NOR ending in R under an ecology, energy or
economy ministry code, _ENERGY_NOR). Individual measures and neighbouring
subjects are dropped by _INDIVIDUAL and _OTHER_TOPIC: nominations, delegations of signature, authorisations to operate
one plant, designations of tender winners, energy-savings certificates,
building and vehicle rules, the safety of individual nuclear installations,
the electricity and gas industries' labour statute, the energy voucher.

Each candidate links to its public page on Légifrance,
https://www.legifrance.gouv.fr/jorf/id/JORFTEXT..., which is only linked to,
never fetched. The text sent is built from the XML: title, nature, NOR,
ministry, dates, the notice (for a decree: who is concerned, object, entry
into force), the visas, then the articles in order with their section
headings, annexes included.

Left out, and why:
  - Légifrance itself (legifrance.gouv.fr): its pages sit behind bot protection
    and are not fetched. Its PISTE API needs an account and OAuth credentials;
    none is created.
  - Deliberations and decisions of CRE published in the JORF (nature
    DELIBERATION, DECISION) and notices (AVIS): the `cre` adapter reads CRE at
    the source; reading them here would file them twice.
  - Reports to the President accompanying an ordonnance (RAPPORT): the
    ordonnance itself is kept.
  - Tables and formulas printed as images in the JORF are not in the XML text.
  - The directory only goes back to the last "Freemium" global dump (a 1.6 GB
    archive, 8 November 2026 when this was written), which is far too large
    for a collector run. Older daily archives are not kept on the server.
"""
from __future__ import annotations

import io
import re
import tarfile
import time
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, get_with_retry, html_to_text,
                  MAX_CONTENT_CHARS)

INSTITUTION = "Journal officiel de la République française"
DOCUMENT_TYPE = "GOVERNMENT"
MAX_AGE_DAYS = 7

LISTING = "https://echanges.dila.gouv.fr/OPENDATA/JORF/"
PUBLIC = "https://www.legifrance.gouv.fr/jorf/id/"
LOOKBACK_DAYS = 8                # archive days read, counted back from the newest archive
MAX_ARCHIVE_KB = 1024            # daily issue: 60-400 KB; evening re-issue: 1-8 MB
MAX_ARCHIVES = 12
PAUSE = 2.0

_ARCHIVE = re.compile(
    r'href="(JORF_(\d{4})(\d{2})(\d{2})-\d{6}\.tar\.gz)">[^<]*</a>\s+\S+\s+\S+\s+([\d.]+)([KMG]?)')
_NATURES = {"LOI", "LOI_ORGANIQUE", "ORDONNANCE", "DECRET", "ARRETE"}

# Titles that are about the electricity market whoever signs them.
_STRONG = re.compile(
    r"électricité|système électrique|réseaux? électriques?|"
    r"mécanisme de capacité|garanties? de capacité|obligation de capacité|"
    r"stockage d.(?:électricité|énergie)|stockage stationnaire|batteries stationnaires|"
    r"\bTURPE\b|tarifs? d.utilisation des réseaux|"
    r"nucléaire historique|versement nucléaire universel|\bARENH\b|"
    r"combustible nucléaire|"
    r"programmation pluriannuelle de l.énergie|programmation (?:nationale )?.{0,40}énergie|"
    r"secteur (?:\w+ )?de l.énergie|énergie et (?:au|du|le) climat|"
    r"souveraineté énergétique|politique énergétique|"
    r"complément de rémunération|obligation d.achat|conditions d.achat|"
    r"garanties? d.origine|"
    r"code de l.énergie|marchés? (?:intérieur )?de l.énergie|"
    r"photovolta|éolien|hydroélectri|agrivolta|"
    r"centres? de données|autoconsommation|sécurité d.approvisionnement", re.I)
# Words that only count next to energy: in the title, or by the signing directorate.
_WEAK = re.compile(
    r"stockage|raccordement|interconnexion|appels? d.offres|cahiers? des charges|"
    r"mise en concurrence|flexibilité|effacement|tarifs? réglementés?|fournisseurs?|"
    r"fourniture|nucléaire|renouvelables?|bas.carbone|décarbon|hydrogène|"
    r"capacités? de production|consommateurs?|électro.intensi|"
    r"réseaux? (?:publics? )?de (?:transport|distribution)|gestionnaires? de réseaux?|"
    r"accise|soutien|marché", re.I)
_ENERGY_WORD = re.compile(r"énergie|énergétique|électri", re.I)
# Names of ministries and bodies quoted in titles say nothing about the subject.
_BODY_NAMES = re.compile(
    r"Conseil général de l.économie[^()]{0,60}technologies|"
    r"Commission de régulation de l.énergie|Conseil supérieur de l.énergie|"
    r"direction générale de l.énergie et du climat|médiateur national de l.énergie|"
    r"Agence de l.environnement et de la maîtrise de l.énergie|"
    r"Agence de la transition écologique|Agence internationale de l.énergie(?: atomique)?|"
    r"Commissariat à l.énergie atomique(?: et aux énergies alternatives)?|"
    r"IFP Energies nouvelles|"
    r"minist(?:ère|re)s? (?:chargée?s? )?(?:de |du |des |d.)(?:l.|la |le |les )?[\w'’-]+"
    r"(?:(?:, | et | )(?:de |du |des |d.)(?:l.|la |le |les )?[\w'’-]+){0,12}", re.I)
# Energy directorate (DGEC): fourth letter R under the ministry codes that have
# held energy. In November and December 2026 it signs as ECOR (economy
# ministry); before that TRER, ENER, DEVR, TECR, ATDR. Supporting signal only.
_ENERGY_NOR = re.compile(r"^(?:DEV|TRE|ENE|ECO|TEC|ATD|IND|EIN)R")
# Individual measures and staff matters: never kept.
_INDIVIDUAL = re.compile(
    r"nomination|portant désignation|désignation des? (?:membres|représentants|lauréats)|"
    r"désignant les? lauréats?|lauréats|délégation de signature|"
    r"portant (?:admission|promotion|affectation|détachement|intégration|cessation)|"
    r"autorisa(?:nt|tion) (?:la société |l.exploit|d.exploiter)|"
    r"autorisant .{0,80} à (?:exploiter|exercer)|autorisant l.exercice|"
    r"accordant (?:un|une|le|la) |permis exclusif|titres? miniers?|concession de mines|"
    r"déclara(?:nt|tion) d.utilité publique|servitudes?|"
    r"concession (?:hydroélectrique |de la chute |d.énergie hydraulique )|"
    r"composition (?:du|de la|des) |comité social|commission (?:administrative|consultative) paritaire|"
    r"ouverture d.un concours|concours (?:externe|interne|professionnel)|examen professionnel|"
    r"régisseurs?|bonification indiciaire|corps des |emplois de direction|"
    r"indemnité|\bprimes? |emplois ouvrant droit|recrutements?|personnels? (?:du|de la|des) |"
    r"industries électriques et gazières|"
    r"travaux sous tension|portant agrément|habilitation électrique|"
    r"transférant l.autorisation|zone nucléaire à accès réglementé|"
    r"reconnaissance de l.état de catastrophe", re.I)
# Neighbouring subjects. A support-scheme or capacity title outranks them: the
# rooftop solar tariff arrêté is titled "... installations implantées sur bâtiment".
_OTHER_TOPIC = re.compile(
    r"certificats? d.économies? d.énergie|opérations? standardisées?|"
    r"obligations? (?:annuelles? )?d.économies d.énergie|charges nucléaires|"
    r"installations? nucléaires? de base|sûreté nucléaire|radioprotection|"
    r"démantèlement|déchets|matières radioactives|dioxyde de carbone|"
    r"hydrocarbures|géotherm|"
    r"véhicules?|voitures?|bornes? de recharge|infrastructures? de recharge|"
    r"bâtiments?|logements?|performance énergétique|audit énergétique|rénovation|"
    r"construction et de l.habitation|chèque énergie|précarité énergétique|"
    r"zones? non interconnectées|Saint-Pierre-et-Miquelon|Wallis|Mayotte|"
    r"îles? de (?:Sein|Molène|Ouessant|Chausey)|"
    r"équipements? électriques et électroniques|matériels? électriques|"
    r"installations électriques (?:des|visé|intérieures|ou dans)", re.I)
_OUTRANKS = re.compile(
    r"conditions d.achat|complément de rémunération|obligation d.achat|appels? d.offres|"
    r"mécanisme de capacité|raccordement", re.I)

_cache: dict[str, str] = {}


def _wanted(title: str, nor: str) -> bool:
    if _INDIVIDUAL.search(title):
        return False
    subject = _BODY_NAMES.sub(" ", title)
    if _OTHER_TOPIC.search(subject) and not _OUTRANKS.search(subject):
        return False
    if _STRONG.search(subject):
        return True
    return bool(_WEAK.search(subject)) and bool(
        _ENERGY_WORD.search(subject) or _ENERGY_NOR.match(nor or ""))


def _archives(session) -> list[tuple[str, date]]:
    r = get_with_retry(session, LISTING, timeout=45)
    rows = []
    for name, y, m, d, size, unit in _ARCHIVE.findall(r.text):
        try:
            day = date(int(y), int(m), int(d))
        except ValueError:
            continue
        kb = float(size) * {"": 1 / 1024, "K": 1, "M": 1024, "G": 1024 * 1024}[unit]
        rows.append((name, day, kb))
    if not rows:
        raise CollectorError("DILA JORF directory lists no daily archive: listing changed")
    newest = max(day for _, day, _ in rows)
    keep = [(name, day) for name, day, kb in sorted(rows, reverse=True)
            if (newest - day).days < LOOKBACK_DAYS and kb <= MAX_ARCHIVE_KB]
    return keep[:MAX_ARCHIVES]


def _text(node) -> str:
    """Plain text of a CONTENU element (inline HTML: p, br, table, div)."""
    if node is None:
        return ""
    soup = BeautifulSoup(ET.tostring(node, encoding="unicode"), "html.parser")
    for cell in soup.find_all(["td", "th"]):
        cell.append(" | ")
    return html_to_text(soup).strip()


def _first(root, tag: str) -> str:
    node = root.find(f".//{tag}")
    return " ".join((node.text or "").split()) if node is not None else ""


def read_archive(raw: bytes) -> list[dict]:
    """Every text of one archive: metadata, front matter and ordered articles."""
    texts: dict[str, dict] = {}
    articles: dict[str, tuple[str, str, str]] = {}      # article id -> (cid, num, body)
    by_text: dict[str, list[str]] = {}
    structs: dict[str, list[tuple[str, str, str]]] = {}  # text or section id -> children
    try:
        tar = tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz")
    except (tarfile.TarError, OSError, EOFError) as exc:
        raise CollectorError(f"DILA JORF archive is not a readable tar.gz: {exc}")
    with tar:
        for member in tar:
            if not member.isfile() or not member.name.endswith(".xml"):
                continue
            name = member.name
            kind = ("version" if "/texte/version/" in name else
                    "struct" if "/texte/struct/" in name else
                    "article" if "/article/" in name else
                    "section" if "/section_ta/" in name else None)
            if not kind:
                continue
            try:
                root = ET.fromstring(tar.extractfile(member).read())
            except ET.ParseError:
                continue
            ident = _first(root, "ID")
            if kind == "version":
                texts[ident] = {
                    "id": ident,
                    "nature": _first(root, "NATURE"),
                    "nor": _first(root, "NOR"),
                    "published": _first(root, "DATE_PUBLI"),
                    "signed": _first(root, "DATE_TEXTE"),
                    "issue": _first(root, "ORIGINE_PUBLI"),
                    "title": _first(root, "TITREFULL") or _first(root, "TITRE"),
                    "ministry": _first(root, "MINISTERE"),
                    "notice": _text(root.find("NOTICE/CONTENU")),
                    "visas": _text(root.find("VISAS/CONTENU")),
                    "signatories": _text(root.find("SIGNATAIRES/CONTENU")),
                }
            elif kind == "article":
                ctx = root.find("CONTEXTE/TEXTE")
                cid = ctx.get("cid", "") if ctx is not None else ""
                articles[ident] = (cid, _first(root, "NUM"),
                                   _text(root.find("BLOC_TEXTUEL/CONTENU")))
                by_text.setdefault(cid, []).append(ident)
            else:
                holder = root.find("STRUCT" if kind == "struct" else "STRUCTURE_TA")
                structs[ident] = [
                    ("art" if child.tag == "LIEN_ART" else "sec", child.get("id", ""),
                     " ".join((child.text or "").split()))
                    for child in (holder if holder is not None else [])
                    if child.tag in ("LIEN_ART", "LIEN_SECTION_TA")]

    def body(ident: str, out: list[str], used: set[str], depth: int = 0) -> None:
        for what, child, heading in structs.get(ident, []):
            if what == "sec":
                if heading:
                    out.append(heading)
                if depth < 12:
                    body(child, out, used, depth + 1)
            elif child in articles and child not in used:
                used.add(child)
                _, num, text = articles[child]
                label = (num if re.match(r"annexe", num, re.I) else f"Article {num}") if num else ""
                out.append("\n".join(x for x in (label, text) if x))

    for ident, t in texts.items():
        out: list[str] = []
        used: set[str] = set()
        body(ident, out, used)
        for art in sorted(by_text.get(ident, [])):       # anything the contents missed
            if art not in used:
                _, num, text = articles[art]
                out.append("\n".join(x for x in ((f"Article {num}" if num else ""), text) if x))
        t["articles"] = out
    return list(texts.values())


def _title(raw: str) -> str:
    return re.sub(r"\s*\(\d+\)\s*$", "", raw).strip()


def _compose(t: dict) -> str:
    head = [_title(t["title"]),
            " — ".join(x for x in (
                t["issue"] or f"JORF du {t['published']}",
                f"NOR : {t['nor']}" if t["nor"] else "",
                t["ministry"]) if x)]
    parts = ["\n".join(head)]
    if t["notice"]:
        parts.append("Notice :\n" + t["notice"])
    if t["visas"]:
        parts.append(t["visas"])
    parts.extend(t["articles"])
    if t["signatories"]:
        parts.append(t["signatories"])
    return "\n\n".join(parts)[:MAX_CONTENT_CHARS]


def _valid_day(value: str) -> date | None:
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def discover(session):
    archives = _archives(session)
    if not archives:
        raise QuietRun("No daily issue of the Journal officiel in the DILA directory "
                       f"for the last {LOOKBACK_DAYS} days", seen=0)
    newest = max(day for _, day in archives)
    oldest = newest - timedelta(days=LOOKBACK_DAYS)
    found: dict[str, Candidate] = {}
    seen = read = 0
    for n, (name, _) in enumerate(archives):
        time.sleep(PAUSE)
        try:
            r = get_with_retry(session, LISTING + name, timeout=120)
        except CollectorError:
            if not read and n + 1 == len(archives):
                raise
            continue
        read += 1
        for t in read_archive(r.content):
            day = _valid_day(t["published"])
            # A re-issued old text carries its own, old, date: not news.
            if (not day or not oldest <= day <= newest + timedelta(days=1)
                    or t["nature"] not in _NATURES or not t["id"].startswith("JORFTEXT")):
                continue
            seen += 1
            title = _title(t["title"])
            if not title or not _wanted(title, t["nor"]):
                continue
            sid = f"fr_jorf-{t['id']}"
            if sid in found:
                continue
            _cache[sid] = _compose(t)
            found[sid] = Candidate(sid, title, t["published"], PUBLIC + t["id"])
    if not seen:
        raise CollectorError(
            f"DILA JORF archives ({read} read) held no law, decree or arrêté: format changed")
    if not found:
        raise QuietRun(f"No electricity text among the {seen} laws, decrees and arrêtés "
                       f"of the last {LOOKBACK_DAYS} days", seen=seen)
    ordered = sorted(found.values(), key=lambda c: (c.publication_date, c.source_id),
                     reverse=True)
    return LISTING, ordered


def fetch_content(session, candidate: Candidate) -> str:
    if candidate.source_id not in _cache:
        discover(session)            # the text lives in the archive, not at the public URL
    text = _cache.get(candidate.source_id, "")
    if len(text) < 200:
        raise CollectorError(f"JORF text has no body in the DILA archive: {candidate.url}")
    return text
