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
subjects are dropped by _INDIVIDUAL, _OFF_SCOPE and _OTHER_TOPIC: nominations, delegations of signature, authorisations to operate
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
  - The live adapter never reads further back than LOOKBACK_DAYS.

Archive (backfill.py, discover_archive): the directory only keeps the daily
archives made since the last "Freemium" global dump (a 1.6 GB tar.gz of the
whole base, made on 8 November 2026 when this was written). Days from the
dump's day on are read from the small daily archives; earlier days from the
dump, streamed in one pass from the connection without touching the disk
(read_dump). The dump's name is read from the listing, never assumed.
"""
from __future__ import annotations

import io
import re
import tarfile
import time
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta

import requests
from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  html_to_text, MAX_CONTENT_CHARS)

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
_DUMP = re.compile(r'href="(Freemium_jorf_global_(\d{4})(\d{2})(\d{2})-\d{6}\.tar\.gz)"')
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
    r"équipements? électriques et électroniques|matériels? électriques|"
    r"installations électriques (?:des|visé|intérieures|ou dans)", re.I)
# Off the subject whatever else the title says (checked on the whole of
# January to November 2026): gas and fuel texts that share the vocabulary,
# island systems, single projects, tax and planning measures.
_OFF_SCOPE = re.compile(
    r"zones? non interconnectées|Saint-Pierre-et-Miquelon|Wallis|Mayotte|en Corse\b|"
    r"îles? de (?:Sein|Molène|Ouessant|Chausey)|"
    r"biogaz|biométhane|produits pétroliers|stockage souterrain|dans les transports|"
    r"communications? électroniques|crédit d.impôt|contribution tarifaire|"
    r"budgets? carbone|sommet |mise en compatibilité|dispensant |pour le projet |"
    r"autorisation d.exercer|agrément de la société|habilit(?:ant|ation) des agents|"
    r"regroupement des concessions|mutation de la concession|"
    r"cahier des charges de la concession|travaux d.électrification|"
    r"économies d.énergie|parcs? de stationnement|"
    # the regulated return on named plants in island and isolated systems
    # (27 Dec 2026: three solar plants in the interior of French Guiana)
    r"taux de rémunération du capital immobilisé", re.I)
_OUTRANKS = re.compile(
    r"conditions d.achat|complément de rémunération|obligation d.achat|appels? d.offres|"
    r"mécanisme de capacité|raccordement", re.I)

_cache: dict[str, str] = {}
last_archive_run: dict = {}       # figures of the last discover_archive(), for the operator


def _wanted(title: str, nor: str) -> bool:
    if _INDIVIDUAL.search(title) or _OFF_SCOPE.search(title):
        return False
    subject = _BODY_NAMES.sub(" ", title)
    if _OTHER_TOPIC.search(subject) and not _OUTRANKS.search(subject):
        return False
    if _STRONG.search(subject):
        return True
    return bool(_WEAK.search(subject)) and bool(
        _ENERGY_WORD.search(subject) or _ENERGY_NOR.match(nor or ""))


def _listing(session) -> tuple[list[tuple[str, date, float]], str]:
    """Daily archives as (name, day, size in KB), newest first, and the page itself."""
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
    return sorted(rows, reverse=True), r.text


def _archives(session) -> list[tuple[str, date]]:
    rows, _ = _listing(session)
    newest = max(day for _, day, _ in rows)
    keep = [(name, day) for name, day, kb in rows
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
    """Every text of one daily archive: metadata, front matter and ordered articles."""
    try:
        tar = tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz")
    except (tarfile.TarError, OSError, EOFError) as exc:
        raise CollectorError(f"DILA JORF archive is not a readable tar.gz: {exc}")
    with tar:
        return read_tar(tar)


def read_tar(tar, accept=None, quick=None, stats: dict | None = None) -> list[dict]:
    """Texts of an open archive, in one pass over its members.

    `accept(published, nature, title, nor)` decides, on each file as it comes,
    whether its text may be kept (title None: not known from this file); the
    article and section files repeat the text's date, nature, NOR and full
    title in CONTEXTE/TEXTE, so nothing has to wait for the text's own file and
    nothing else is held in memory. `quick` is a bytes pattern a file must
    contain to be parsed at all. Both are only used for the global dump.
    """
    texts: dict[str, dict] = {}
    articles: dict[str, tuple[str, str, str]] = {}      # article id -> (cid, num, body)
    by_text: dict[str, list[str]] = {}
    structs: dict[str, list[tuple[str, str, str]]] = {}  # text or section id -> children
    stats = stats if stats is not None else {}
    for key in ("members", "parsed", "texts_in_window"):
        stats.setdefault(key, 0)
    while True:
        member = tar.next()
        if member is None:
            break
        # tarfile remembers every member it has passed: 7.2 million entries and
        # 5 GB of memory on the global dump. Nothing here looks back.
        tar.members = []
        if not member.isfile() or not member.name.endswith(".xml"):
            continue
        stats["members"] += 1
        name = member.name
        kind = ("version" if "/texte/version/" in name else
                "struct" if "/texte/struct/" in name else
                "article" if "/article/" in name else
                "section" if "/section_ta/" in name else None)
        if not kind:
            continue
        data = tar.extractfile(member).read()
        if quick and not quick.search(data):
            continue
        try:
            root = ET.fromstring(data)
        except ET.ParseError:
            continue
        stats["parsed"] += 1
        ident = _first(root, "ID")
        if kind == "version":
            t = {
                "id": ident,
                "nature": _first(root, "NATURE"),
                "nor": _first(root, "NOR"),
                "published": _first(root, "DATE_PUBLI"),
                "signed": _first(root, "DATE_TEXTE"),
                "issue": _first(root, "ORIGINE_PUBLI"),
                "title": _first(root, "TITREFULL") or _first(root, "TITRE"),
                "ministry": _first(root, "MINISTERE"),
            }
            if accept:
                if accept(t["published"], t["nature"], None, None):
                    stats["texts_in_window"] += 1
                    if t["published"] > stats.get("newest_text", ""):
                        stats["newest_text"] = t["published"]
                if not accept(t["published"], t["nature"], t["title"], t["nor"]):
                    continue
            t["notice"] = _text(root.find("NOTICE/CONTENU"))
            t["visas"] = _text(root.find("VISAS/CONTENU"))
            t["signatories"] = _text(root.find("SIGNATAIRES/CONTENU"))
            texts[ident] = t
            continue
        if kind == "struct":
            if accept and not accept(_first(root, "DATE_PUBLI"), _first(root, "NATURE"),
                                     None, None):
                continue
        else:
            ctx = root.find("CONTEXTE/TEXTE")
            cid = ctx.get("cid", "") if ctx is not None else ""
            if accept:
                heading = ctx.find("TITRE_TXT") if ctx is not None else None
                full = " ".join("".join(heading.itertext()).split()) if heading is not None else ""
                if ctx is None or not accept(ctx.get("date_publi", ""), ctx.get("nature", ""),
                                             full, ctx.get("nor", "")):
                    continue
            if kind == "article":
                articles[ident] = (cid, _first(root, "NUM"),
                                   _text(root.find("BLOC_TEXTUEL/CONTENU")))
                by_text.setdefault(cid, []).append(ident)
                continue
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


def _dump(listing_html: str) -> tuple[str, date] | None:
    """Newest global dump in the directory: (file name, the day it was made)."""
    found = sorted(_DUMP.findall(listing_html), reverse=True)
    if not found:
        return None
    name, y, m, d = found[0]
    return name, date(int(y), int(m), int(d))


def read_dump(session, name: str, start: str, end: str, stats: dict | None = None) -> list[dict]:
    """Kept texts of the window from the global dump, streamed in one pass.

    The dump is one tar.gz of the whole base (1.6 GB, every text since 1990 and
    a selection before). It is read as a stream straight from the connection:
    never written to disk, never held whole; only the kept texts stay in
    memory. Files of other years are thrown away on a byte test before any
    XML is parsed.
    """
    years = sorted({start[:4], end[:4]} | {str(y) for y in range(int(start[:4]), int(end[:4]) + 1)})
    quick = re.compile(("(?:date_publi=\"|<DATE_PUBLI>)(?:" + "|".join(years) + ")-").encode())

    def accept(published, nature, title, nor):
        if not (start <= (published or "")[:10] <= end) or nature not in _NATURES:
            return False
        return title is None or _wanted(_title(title), nor or "")

    stats = stats if stats is not None else {}
    began = time.monotonic()
    try:
        r = session.get(LISTING + name, stream=True, timeout=(30, 180))
        r.raise_for_status()
    except requests.RequestException as exc:
        raise UpstreamUnavailable(f"DILA JORF global dump not reachable: {exc}")
    try:
        with r, tarfile.open(fileobj=r.raw, mode="r|gz") as tar:
            texts = read_tar(tar, accept=accept, quick=quick, stats=stats)
    except (requests.RequestException, OSError, EOFError, tarfile.TarError) as exc:
        # A broken stream cannot be resumed part-way through a gzip: start again.
        raise UpstreamUnavailable(
            f"DILA JORF global dump broke off after {stats.get('members', 0)} files: {exc}")
    stats["seconds"] = round(time.monotonic() - began, 1)
    return texts


def discover_archive(session, start: str, end: str):
    """Texts published from `start` to `end` (ISO dates, inclusive), for the backfill.

    The directory holds the daily archives made since the last global dump and
    the dump itself. Days from the dump's day on are read from the small daily
    archives, as the live adapter does but without its eight-day limit; days
    before it are read from the dump (read_dump). Same filter, same source_id.
    The dump's name is taken from the listing: DILA replaces it about twice a
    year and clears the daily archives when it does.
    """
    rows, html = _listing(session)
    dump = _dump(html)
    first_daily = min(day for _, day, _ in rows)
    split = dump[1] if dump else first_daily
    lo, hi = date.fromisoformat(start), date.fromisoformat(end)
    texts: list[dict] = []
    stats: dict = {}
    if lo < split:
        if not dump:
            raise CollectorError(
                f"DILA JORF directory starts on {first_daily} and lists no global dump: "
                f"nothing to read before that day")
        texts.extend(read_dump(session, dump[0], start, end, stats))
    seen = stats.get("texts_in_window", 0)
    if hi >= split:
        # An issue is in an archive made that day (or, when late, the next); the
        # dump's own day has no small archive, so its evening one is read too.
        wanted = [name for name, day, kb in rows
                  if max(lo, split) <= day <= hi + timedelta(days=1)
                  and (kb <= MAX_ARCHIVE_KB or day == split)]
        for name in sorted(wanted):
            time.sleep(PAUSE)
            try:
                r = get_with_retry(session, LISTING + name, timeout=120)
            except CollectorError:
                continue
            for t in read_archive(r.content):
                if (not start <= t["published"][:10] <= end or t["nature"] not in _NATURES
                        or not t["id"].startswith("JORFTEXT")):
                    continue
                seen += 1
                if _wanted(_title(t["title"]), t["nor"]):
                    texts.append(t)
    found: dict[str, Candidate] = {}
    for t in texts:
        sid = f"fr_jorf-{t['id']}"
        title = _title(t["title"])
        if sid in found or not title or not t["id"].startswith("JORFTEXT"):
            continue
        _cache[sid] = _compose(t)
        found[sid] = Candidate(sid, title, t["published"][:10], PUBLIC + t["id"])
    last_archive_run.clear()
    last_archive_run.update(stats, laws_decrees_arretes_in_window=seen, kept=len(found))
    return LISTING, sorted(found.values(), key=lambda c: (c.publication_date, c.source_id))


def fetch_content(session, candidate: Candidate) -> str:
    if candidate.source_id not in _cache:
        discover(session)            # the text lives in the archive, not at the public URL
    text = _cache.get(candidate.source_id, "")
    if len(text) < 200:
        raise CollectorError(f"JORF text has no body in the DILA archive: {candidate.url}")
    return text
