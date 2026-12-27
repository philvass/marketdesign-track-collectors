#!/usr/bin/env python3
"""MarketDesign.ai TRACK V21 — multi-source NRA/TSO collector core.

Shared machinery for discovering, normalising, deduplicating and submitting
primary-source documents to the TRACK /ingest/document contract. Each source
(institution) lives in sources/<key>.py and provides:

  INSTITUTION: str            — institution name sent to TRACK
  DOCUMENT_TYPE: str          — TRACK document_type (e.g. "REGULATOR", "TSO")
  discover(session) -> (discovery_url, list[Candidate])
  fetch_content(session, candidate) -> str
  is_out_of_scope(candidate) -> bool     (optional)
  DATE_REFINED_ON_FETCH: bool            (optional; set when fetch_content may
                                          replace a publication_date that
                                          discovery already supplied, which
                                          disables the pre-fetch freshness skip)
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import hashlib
import importlib
import io
import json
import os
import re
import sqlite3
import sys
import time
import unicodedata
from dataclasses import dataclass, asdict
from datetime import date, datetime
from pathlib import Path
from typing import Iterable

import requests
from pypdf import PdfReader

VERSION = "v21.2-nra-tso-automation-1"
DEFAULT_TRACK_URL = "https://marketdesign.ai/ingest/document"
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/151 Safari/537.36 "
    "MarketDesign.ai-TRACK/21.0"
)
MAX_CONTENT_CHARS = 60000


@dataclass
class Candidate:
    source_id: str
    title: str
    publication_date: str | None
    url: str


class CollectorError(RuntimeError):
    pass


class UpstreamUnavailable(CollectorError):
    """The source site is down or returning nothing usable.

    Distinct from CollectorError because it is not our defect and not
    actionable: an empty body, invalid JSON where JSON is always served, or a
    5xx from the publisher means there is nothing to collect this run. Raising
    it exits 0 with a note rather than failing the workflow, so one publisher's
    outage does not mark the whole monitor red and train the operator to ignore
    it.

    The flag is what the entry point tests: running ``core.py`` as a script
    makes it ``__main__`` while ``sources/*`` import it as ``core``, so the
    class object is not shared and ``except UpstreamUnavailable`` would miss.
    """

    upstream_unavailable = True


class QuietRun(UpstreamUnavailable):
    """The source was read and its own filter kept nothing: an ordinary day.

    Most sources here are broad (a ministry, a regulator that also covers gas
    and water, an exchange newsroom) and are narrowed by a title filter, so on
    many runs nothing passes. That is neither an outage nor a broken adapter,
    and reporting it as "unavailable" filled the source-health page with
    sources that were working exactly as intended. A quiet run exits 0 and is
    reported as healthy, with a note that starts "Quiet:" so the page can label
    it. `seen` is how many items were read before the filter, when known.
    """

    quiet = True

    def __init__(self, message: str, seen: int | None = None):
        super().__init__(message)
        self.quiet_seen = seen


def make_session() -> requests.Session:
    s = requests.Session()
    s.headers.update({
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/pdf;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-GB,en;q=0.9,fr;q=0.8,de;q=0.8",
        "Cache-Control": "no-cache",
    })
    return s


# Bot-protection interstitials are served as HTTP 200 with a short holding
# page instead of the content. They usually clear within seconds, so a
# request that lands on one is retried like a 5xx rather than parsed.
CHALLENGE_TITLES = re.compile(
    r"<title>\s*(one moment, please|just a moment|attention required|"
    r"checking your browser|access denied|please wait)", re.I)


# A second shape of the same thing. SiteGround answers a rate-limited client
# with HTTP 202 and a 175-byte page whose only content is a meta refresh to a
# CAPTCHA path — no title, so the title patterns above never match it. PJM and
# EPEX both sit behind it.
CHALLENGE_REDIRECT = re.compile(
    r"(sgcaptcha|/\.well-known/captcha|__cf_chl|challenge-platform)", re.I)


def is_challenge_page(response: requests.Response) -> bool:
    ctype = (response.headers.get("content-type") or "").lower()
    if "html" not in ctype and ctype:
        return False
    head = response.text[:4000]
    if CHALLENGE_TITLES.search(head):
        return True
    # 202 with a tiny body is the rate-limit signature; a real page is bigger.
    return bool(CHALLENGE_REDIRECT.search(head)) or (
        response.status_code == 202 and len(response.text) < 500)


# The same thing seen from the other end. A rendered fetch (Chrome) returns
# whatever the browser was shown, and when that is a security check the
# adapter extracts its few lines of text like any article. FERC's news pages
# were read this way for a week in November 2026: the "documents" submitted
# were Cloudflare's verification page, and the source looked healthy. A short
# text carrying one of these phrases is a challenge, whatever fetched it.
CHALLENGE_TEXT = re.compile(
    r"(performing security verification|security verification|verify you are human|"
    r"verifying you are human|checking your browser|just a moment\.\.\.|"
    r"enable javascript and cookies to continue|needs to review the security of your connection|"
    r"attention required! \| cloudflare|ray id:)", re.I)


def looks_like_challenge_text(content: str) -> bool:
    return len(content) < 4000 and bool(CHALLENGE_TEXT.search(content))


def fetch_health(results: list[dict]) -> tuple[bool, str | None]:
    """Whether a run that reached its sources could actually read them.

    Discovery succeeding says the listing answered. It says nothing about the
    documents, and a source whose every article fails to fetch is as blind as
    one that is down. Half or more of the attempted fetches failing makes the
    run a failure; fewer are reported in the note and retried next run."""
    errors = [r for r in results if str(r.get("skip_reason") or "").startswith("fetch_error")]
    if not errors:
        return True, None
    fetched = sum(1 for r in results if r.get("content_hash"))
    first = str(errors[0]["skip_reason"])[len("fetch_error: "):][:220]
    note = f"{len(errors)} of {len(errors) + fetched} document(s) could not be read: {first}"
    return len(errors) < fetched, note


def challenge_reason(response: requests.Response) -> str:
    """A one-line account of a challenge, for the source-health note."""
    if CHALLENGE_REDIRECT.search(response.text[:4000]):
        return (f"rate-limited behind a CAPTCHA challenge (HTTP {response.status_code}, "
                f"{len(response.text)}B). The publisher is throttling this IP, which on "
                f"shared CI runners is often not about us. Not bypassable, and not "
                f"something to bypass; the collector backs off and tries later.")
    return (f"served a bot-challenge page instead of content "
            f"(HTTP {response.status_code}, {len(response.text)}B)")


_CHAIN_BUNDLES: dict[str, str] = {}


def completed_ca_bundle(host: str, session: requests.Session | None = None) -> str:
    """A CA bundle that lets `host` verify when its server sends only its own
    certificate and leaves out the intermediate one.

    Browsers and curl fetch the missing intermediate from the address the
    certificate itself names (Authority Information Access); Python does not,
    and fails with "unable to get local issuer certificate". This does that one
    fetch and returns the path of a bundle made of the usual trusted roots plus
    that intermediate, to pass as `verify=`.

    Verification is not weakened: the intermediate is only an extra link, and
    the chain must still end at a root already trusted. A forged intermediate
    chains to nothing and the request fails as before. Never replace this with
    `verify=False`.
    """
    if host in _CHAIN_BUNDLES:
        return _CHAIN_BUNDLES[host]
    import ssl
    import tempfile
    import certifi
    from cryptography import x509
    from cryptography.x509.oid import AuthorityInformationAccessOID, ExtensionOID
    try:
        leaf = x509.load_pem_x509_certificate(
            ssl.get_server_certificate((host, 443), timeout=30).encode())
        aia = leaf.extensions.get_extension_for_oid(
            ExtensionOID.AUTHORITY_INFORMATION_ACCESS).value
        urls = [d.access_location.value for d in aia
                if d.access_method == AuthorityInformationAccessOID.CA_ISSUERS]
        if not urls:
            raise ValueError("the certificate names no issuer address")
        raw = (session or requests).get(urls[0], timeout=30).content
        inter = (x509.load_der_x509_certificate(raw) if raw[:1] == b"\x30"
                 else x509.load_pem_x509_certificate(raw))
        if inter.subject != leaf.issuer:
            raise ValueError("the certificate fetched is not the issuer of the site's certificate")
        from cryptography.hazmat.primitives.serialization import Encoding
        pem = inter.public_bytes(Encoding.PEM).decode()
    except Exception as exc:                      # any failure: the source is unreachable, not broken
        raise UpstreamUnavailable(f"could not complete the certificate chain of {host}: {exc}")
    with open(certifi.where(), encoding="utf-8") as f:
        roots = f.read()
    out = tempfile.NamedTemporaryFile("w", suffix=f"-{host}.pem", delete=False, encoding="utf-8")
    out.write(roots + "\n" + pem)
    out.close()
    _CHAIN_BUNDLES[host] = out.name
    return out.name


def get_with_retry(session: requests.Session, url: str, timeout: int = 30,
                   attempts: int = 3, **kwargs) -> requests.Response:
    last: Exception | None = None
    for n in range(attempts):
        try:
            r = session.get(url, timeout=timeout, allow_redirects=True, **kwargs)
            if r.status_code >= 500 and n + 1 < attempts:
                time.sleep(1.5 * (n + 1))
                continue
            r.raise_for_status()
            if is_challenge_page(r):
                if n + 1 < attempts:
                    time.sleep(4.0 * (n + 1))
                    continue
                # A challenge on every attempt is the publisher throttling the
                # shared CI runner's IP: the same pages answer normally from an
                # ordinary connection. Not ours to fix or bypass, so the source
                # is reported unavailable (and shows on the source-health
                # page) rather than marking the whole run red.
                raise UpstreamUnavailable(
                    f"GET failed for {url}: bot challenge page on all {attempts} attempts")
            return r
        except requests.RequestException as exc:
            last = exc
            if n + 1 < attempts:
                time.sleep(1.5 * (n + 1))
    # A site that times out, drops the connection or answers 5xx on every
    # attempt is down, not broken: report it as unavailable so one slow
    # publisher does not mark the whole run red.
    #
    # A 403 is treated the same way. In December 2026 USDA FSA, SPP, PJM and
    # NEMO refused the CI runner on some runs and served it on others, and all
    # answered 200 from an ordinary connection at the same time: IP reputation
    # on shared runners, not a decision by the publisher. A source that refuses
    # us for good still shows as UNAVAILABLE on every run on the source-health
    # page, which is where it gets its decision. A 404 or other 4xx stays a
    # failure: that is a changed URL, and the adapter needs fixing.
    status = (last.response.status_code
              if isinstance(last, requests.HTTPError) and last.response is not None
              else None)
    down = isinstance(last, (requests.Timeout, requests.ConnectionError)) or (
        status is not None and (status >= 500 or status == 403))
    if down:
        raise UpstreamUnavailable(f"GET failed for {url}: {last}")
    raise CollectorError(f"GET failed for {url}: {last}")


def looks_like_pdf(response: requests.Response) -> bool:
    """True when a response carries a PDF, whatever its URL or declared type.

    Several sites serve PDFs from plain content paths with no .pdf suffix and
    an HTML content-type, so routing on the URL shape alone sends binary into
    the HTML parser.
    """
    ctype = (response.headers.get("content-type") or "").split(";")[0].strip().lower()
    return ctype == "application/pdf" or response.content[:5] == b"%PDF-"


def looks_like_binary_text(text: str) -> bool:
    """True when extracted 'text' is really a binary payload parsed as HTML.

    An adapter that reaches for BeautifulSoup on a URL that turns out to serve
    a PDF, ZIP or Office document yields object streams and decoding noise
    instead of prose. That content is worthless to TRACK and burns a
    relevance-gate call, so it is caught before submission.

    Decoded binary runs 10-65% control and replacement characters, while real
    prose from these sources measures 0.0% on both, so the 2% threshold sits
    in a wide empty band rather than near either population.
    """
    head = text.lstrip()[:4000]
    if not head:
        return False
    if head.startswith("%PDF-") or head.startswith("PK\x03\x04"):
        return True
    noise = sum(
        1 for ch in head
        if ch == "\ufffd"
        or (unicodedata.category(ch) in ("Cc", "Cf", "Co", "Cs") and ch not in "\n\r\t")
    )
    return noise / len(head) > 0.02


def slugify(text: str, max_len: int = 80) -> str:
    """A slug of at most max_len characters that is unique to `text`.

    Slugs become document ids. Cutting a long one used to make two documents
    whose addresses differ only at the end share an id, and the newer then
    overwrote the older in the monitor (RTE, November 2026: a published entry
    was left pointing at an unrelated article). A slug that has to be cut now
    ends in a short hash of the whole text. Slugs that fit are unchanged, so
    existing ids are stable."""
    slug = re.sub(r"-{2,}", "-", re.sub(r"[^a-z0-9-]+", "-", text.lower()).strip("-"))
    if len(slug) <= max_len:
        return slug
    digest = hashlib.sha1(text.encode("utf-8")).hexdigest()[:8]
    return f"{slug[:max(1, max_len - 9)].strip('-')}-{digest}"


def extract_pdf_text(pdf_bytes: bytes, max_chars: int = MAX_CONTENT_CHARS) -> str:
    try:
        reader = PdfReader(io.BytesIO(pdf_bytes))
        if reader.is_encrypted:
            reader.decrypt("")
    except Exception as exc:
        raise CollectorError(f"PDF could not be parsed: {exc}")
    parts: list[str] = []
    size = 0
    for page in reader.pages:
        try:
            text = page.extract_text() or ""
        except Exception:
            continue
        text = re.sub(r"[ \t]+", " ", text)
        text = re.sub(r"\n{3,}", "\n\n", text).strip()
        if not text:
            continue
        remaining = max_chars - size
        if remaining <= 0:
            break
        parts.append(text[:remaining])
        size += len(parts[-1])
    return "\n\n".join(parts).strip()


CHROME_CANDIDATES = (
    os.getenv("CHROME_BIN"),
    "google-chrome", "google-chrome-stable", "chromium", "chromium-browser",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
)


def _chrome_binary() -> str:
    for candidate in CHROME_CANDIDATES:
        if not candidate:
            continue
        resolved = shutil.which(candidate) or (candidate if Path(candidate).exists() else None)
        if resolved:
            return resolved
    raise UpstreamUnavailable(
        "no Chrome or Chromium binary found for rendered fetch (set CHROME_BIN)")


def render_html(url: str, timeout: int = 60, virtual_time_ms: int = 9000) -> str:
    """Fetch a page the way a browser sees it.

    Several publishers — Terna, EEX, Red Eléctrica among them — render their
    listings and article bodies client-side, so a plain request returns a shell
    with no content, and Elia sits behind a challenge that only a real browser
    clears. Chrome in headless mode with --dump-dom returns the DOM after the
    scripts have run, which is the only way those sources can be read at all.

    Chrome is used rather than a driver library because the runners already
    have it and it adds no dependency to install or pin.
    """
    cmd = [
        _chrome_binary(), "--headless=new", "--disable-gpu", "--no-sandbox",
        "--disable-dev-shm-usage", "--hide-scrollbars", "--mute-audio",
        f"--user-agent={USER_AGENT}",
        f"--virtual-time-budget={virtual_time_ms}", "--dump-dom", url,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise UpstreamUnavailable(f"rendered fetch timed out after {timeout}s: {url}")
    except OSError as exc:
        raise UpstreamUnavailable(f"rendered fetch could not start Chrome: {exc}")

    html = proc.stdout.decode("utf-8", "replace")
    if len(html.strip()) < 500:
        raise UpstreamUnavailable(f"rendered fetch returned an empty document: {url}")
    return html


def html_to_text(soup) -> str:
    for tag in soup(["script", "style", "nav", "footer", "header", "noscript"]):
        tag.decompose()
    return "\n".join(
        line.strip() for line in soup.get_text("\n").splitlines() if line.strip()
    )[:MAX_CONTENT_CHARS]


def build_payload(source, candidate: Candidate, content: str) -> dict:
    return {
        "institution": source.INSTITUTION,
        "document_type": source.DOCUMENT_TYPE,
        # Which monitor the document feeds. Everything is European unless the
        # adapter says otherwise; the US adapters set REGION = "US" and TRACK
        # routes them to the US page and its stricter significance gate.
        "region": getattr(source, "REGION", "EU"),
        # A source whose publisher indexes late declares its own freshness
        # window, and the worker honours it up to a cap. Only EUR-Lex does:
        # CELLAR lags the Official Journal by days, so the site-wide one-day
        # rule would baseline every act. Absent here means the default applies.
        **({"max_age_days": source.MAX_AGE_DAYS}
           if isinstance(getattr(source, "MAX_AGE_DAYS", None), int) else {}),
        "url": candidate.url,
        "publication_date": candidate.publication_date,
        "title": candidate.title,
        "content": content,
        "source_id": candidate.source_id,
    }


def content_hash(payload: dict) -> str:
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def init_db(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS acquired_documents (
          source_id TEXT PRIMARY KEY,
          content_hash TEXT NOT NULL,
          source_url TEXT NOT NULL,
          publication_date TEXT,
          title TEXT NOT NULL,
          track_disposition TEXT,
          track_response_json TEXT,
          first_seen_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
          last_seen_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
          submitted_at TEXT
        )
        """
    )
    db.commit()
    return db


def was_submitted(db: sqlite3.Connection, source_id: str) -> bool:
    row = db.execute(
        "SELECT submitted_at FROM acquired_documents WHERE source_id=?", (source_id,)
    ).fetchone()
    return bool(row and row[0])


def is_unchanged(db: sqlite3.Connection, source_id: str, digest: str) -> bool:
    row = db.execute(
        "SELECT content_hash, submitted_at FROM acquired_documents WHERE source_id=?",
        (source_id,),
    ).fetchone()
    return bool(row and row[0] == digest and row[1])


def record_seen(db: sqlite3.Connection, candidate: Candidate, digest: str) -> None:
    db.execute(
        """
        INSERT INTO acquired_documents(source_id,content_hash,source_url,publication_date,title)
        VALUES(?,?,?,?,?)
        ON CONFLICT(source_id) DO UPDATE SET
          content_hash=excluded.content_hash,
          source_url=excluded.source_url,
          publication_date=excluded.publication_date,
          title=excluded.title,
          last_seen_at=CURRENT_TIMESTAMP,
          submitted_at=CASE
            WHEN acquired_documents.content_hash=excluded.content_hash THEN acquired_documents.submitted_at
            ELSE NULL
          END
        """,
        (candidate.source_id, digest, candidate.url, candidate.publication_date, candidate.title),
    )
    db.commit()


def report_run(track_url: str, token: str | None, **fields) -> None:
    """Tell TRACK this collector ran, whatever the outcome.

    Without this a source that has silently stopped working is
    indistinguishable from one whose publisher had a quiet day: both submit
    nothing and both exit 0. NYISO sat in the first state for days while every
    job stayed green. Best effort by design — a monitoring call must never be
    the reason a collection run fails.
    """
    url = track_url.replace("/ingest/document", "/ingest/collector-run")
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        requests.post(url, json=fields, headers=headers, timeout=20)
    except requests.RequestException:
        pass


def submit(session: requests.Session, track_url: str, payload: dict,
           token: str | None = None, attempts: int = 3) -> dict:
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    last = None
    for i in range(attempts):
        try:
            r = session.post(track_url, json=payload, headers=headers, timeout=300)
        except requests.RequestException as exc:
            # A dropped connection or timeout is transient: back off and retry.
            last = CollectorError(f"TRACK request failed: {exc}")
            time.sleep(2 * (i + 1))
            continue
        try:
            data = r.json()
        except ValueError:
            data = {"raw": r.text[:2000]}
        if r.ok:
            return data
        msg = f"TRACK returned HTTP {r.status_code}: {json.dumps(data, ensure_ascii=False)}"
        # Only 5xx is worth retrying — the ingest pipeline runs three model calls
        # on the heaviest documents and can transiently 500 (an overloaded model,
        # a Worker timeout). A 4xx is deterministic (auth, validation) and must
        # surface at once rather than be hammered.
        if r.status_code >= 500 and i < attempts - 1:
            last = CollectorError(msg)
            time.sleep(2 * (i + 1))
            continue
        raise CollectorError(msg)
    raise last or CollectorError("TRACK submit failed after retries")


def mark_submitted(db: sqlite3.Connection, source_id: str, response: dict) -> None:
    disposition = response.get("disposition") if isinstance(response, dict) else None
    db.execute(
        """
        UPDATE acquired_documents
        SET track_disposition=?, track_response_json=?, submitted_at=CURRENT_TIMESTAMP, last_seen_at=CURRENT_TIMESTAMP
        WHERE source_id=?
        """,
        (disposition, json.dumps(response, ensure_ascii=False), source_id),
    )
    db.commit()


STALE_SKIP_DISPOSITION = "STALE_SKIPPED_NOT_FETCHED"


def over_age(publication_date: str | None, max_age_days: int) -> bool:
    """True when a known publication date is already past the freshness limit.

    An unknown or unparseable date is never over-age: the caller must fetch and
    let the post-fetch gate decide.
    """
    if not publication_date:
        return False
    try:
        age = (date.today() - datetime.strptime(publication_date, "%Y-%m-%d").date()).days
    except ValueError:
        return False
    return age > max_age_days


def never_fetched(db: sqlite3.Connection, source_id: str) -> bool:
    """True when a document has no content on record — unseen, or only ever
    skipped as over-age. Anything fetched before keeps being re-checked, so
    change detection on documents already in TRACK is unaffected."""
    row = db.execute(
        "SELECT track_disposition FROM acquired_documents WHERE source_id=?", (source_id,)
    ).fetchone()
    return row is None or row[0] == STALE_SKIP_DISPOSITION


def mark_stale_skipped(db: sqlite3.Connection, candidate: Candidate, baseline: bool) -> None:
    """Record an over-age document without fetching it.

    content_hash stays empty so the row can never be mistaken for collected
    content, and the disposition keeps the pre-fetch skip sticky across runs.
    """
    db.execute(
        """
        INSERT INTO acquired_documents(source_id,content_hash,source_url,publication_date,
                                       title,track_disposition,submitted_at)
        VALUES(?,'',?,?,?,?,CASE WHEN ?=1 THEN CURRENT_TIMESTAMP ELSE NULL END)
        ON CONFLICT(source_id) DO UPDATE SET
          source_url=excluded.source_url,
          publication_date=excluded.publication_date,
          title=excluded.title,
          track_disposition=excluded.track_disposition,
          last_seen_at=CURRENT_TIMESTAMP,
          submitted_at=COALESCE(acquired_documents.submitted_at, excluded.submitted_at)
        """,
        (candidate.source_id, candidate.url, candidate.publication_date, candidate.title,
         STALE_SKIP_DISPOSITION, 1 if baseline else 0),
    )
    db.commit()


def mark_bootstrapped(db: sqlite3.Connection, source_id: str) -> None:
    db.execute(
        """
        UPDATE acquired_documents
        SET track_disposition='BOOTSTRAPPED', submitted_at=CURRENT_TIMESTAMP, last_seen_at=CURRENT_TIMESTAMP
        WHERE source_id=?
        """,
        (source_id,),
    )
    db.commit()


def choose(candidates: Iterable[Candidate], match: str | None, limit: int) -> list[Candidate]:
    items = list(candidates)
    if match:
        needle = match.lower()
        items = [c for c in items if needle in c.title.lower() or needle in c.source_id.lower()]
    items.sort(key=lambda c: (c.publication_date or "0000-00-00", c.source_id), reverse=True)
    return items[:limit]


# Regulators date a decision by the day it was adopted, which is routinely days
# to weeks before the document appears online. The site-wide one-day freshness
# gate then baselines almost every one of them unseen — CRE and CREG délibéra-
# tions stopped reaching the desk entirely this way. Give every REGULATOR source
# a wider first-time window unless it declares its own (EUR-Lex sets 7). This one
# attribute feeds both the collector's own over-age gate and the max_age_days it
# sends TRACK, and the worker honours it up to its 30-day cap.
REGULATOR_MAX_AGE_DAYS = 14


def load_source(key: str):
    try:
        mod = importlib.import_module(f"sources.{key}")
    except ModuleNotFoundError as exc:
        raise CollectorError(f"Unknown source {key!r}: {exc}")
    if (getattr(mod, "DOCUMENT_TYPE", "") == "REGULATOR"
            and not isinstance(getattr(mod, "MAX_AGE_DAYS", None), int)):
        mod.MAX_AGE_DAYS = REGULATOR_MAX_AGE_DAYS
    return mod


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="MarketDesign.ai TRACK multi-source NRA/TSO collector")
    p.add_argument("--source", required=True, help="Source key, e.g. cre, bnetza, ofgem, rte, neso, german-tsos")
    p.add_argument("--submit", action="store_true", help="POST new/changed documents into TRACK")
    p.add_argument("--dry-run", action="store_true", help="Discover + fetch + normalise, but never submit")
    p.add_argument("--bootstrap-state", action="store_true", help="Record current documents as baseline without submitting")
    p.add_argument("--limit", type=int, default=1, help="Maximum documents to process (default: 1)")
    p.add_argument("--max-age-days", type=int, default=int(os.getenv("MAX_AGE_DAYS", "30")),
                   help="Freshness gate: never submit a first-time document older than this (default 30); it is baselined instead. Updates to previously submitted documents are exempt.")
    p.add_argument("--match", help="Only process candidates whose title/source_id contains this text")
    p.add_argument("--track-url", default=os.getenv("TRACK_INGEST_URL", DEFAULT_TRACK_URL))
    p.add_argument("--token", default=os.getenv("TRACK_INGEST_TOKEN"))
    p.add_argument("--state", default=None, help="SQLite state path (default ./state/<source>.sqlite3)")
    p.add_argument("--json", action="store_true", help="Emit machine-readable summary JSON")
    args = p.parse_args(argv)

    selected_modes = sum(bool(x) for x in (args.submit, args.dry_run, args.bootstrap_state))
    if selected_modes > 1:
        p.error("choose only one of --submit, --dry-run, or --bootstrap-state")
    if selected_modes == 0:
        args.dry_run = True

    source_key = args.source.replace("-", "_")
    source = load_source(source_key)
    state_path = Path(args.state or os.getenv("COLLECTOR_STATE") or f"./state/{args.source}.sqlite3")

    session = make_session()
    # A source whose state file does not exist yet is on its first run.
    # Submitting then would push everything it published in its freshness
    # window through the pipeline at once, which for a batch of new sources is
    # weeks of backlog on the editor's desk in one morning. The first run
    # therefore only records what exists; the source reports from its second
    # run on. The same rule covers a lost state cache, at the cost of one run's
    # news for that source.
    #
    # The test is the FILE, not the row count. Sources behind a strict title
    # filter (the US ISOs, the small ministries) can run for weeks without
    # recording a single document, so an empty table is their normal state: a
    # row-count test put them back in baseline mode on every run, which would
    # have swallowed the first document they ever let through.
    first_run = bool(args.submit and not state_path.exists())
    db = init_db(state_path)
    if first_run:
        args.submit, args.bootstrap_state = False, True
    discovery_url, discovered = source.discover(session)
    selected = choose(discovered, args.match, max(1, args.limit))
    if not selected:
        raise CollectorError(f"No {source.INSTITUTION} candidate matched {args.match!r}")

    out_of_scope = getattr(source, "is_out_of_scope", lambda c: False)
    # A source may widen its own freshness window. EUR-Lex is the case that
    # forces this: CELLAR indexes the Official Journal weeks after publication,
    # so a 30-day gate would baseline nearly every act instead of reporting it.
    max_age_days = getattr(source, "MAX_AGE_DAYS", args.max_age_days)

    results = []
    submit_failures = 0
    for candidate in selected:
        try:
            if out_of_scope(candidate):
                results.append({
                    "candidate": asdict(candidate),
                    "skipped": True,
                    "skip_reason": "out_of_scope",
                    "submitted": False,
                    "track_response": None,
                })
                continue

            if (not getattr(source, "DATE_REFINED_ON_FETCH", False)
                    and over_age(candidate.publication_date, max_age_days)
                    and never_fetched(db, candidate.source_id)):
                # Freshness gate, applied before the request: a first-time
                # document already past the age limit can only ever be
                # baselined, so fetching it spends a request (and, on
                # rate-limited sources, part of a scarce budget) on content
                # that is discarded.
                mark_stale_skipped(db, candidate,
                                   baseline=bool(args.submit or args.bootstrap_state))
                results.append({
                    "candidate": asdict(candidate),
                    "skipped": True,
                    "skip_reason": (f"over_age (published {candidate.publication_date}, "
                                    f"limit {max_age_days}d)"),
                    "stale": True,
                    "submitted": False,
                    "track_response": None,
                })
                continue

            content = source.fetch_content(session, candidate)
            if len(content) < 200:
                raise CollectorError(f"Too little source text extracted from {candidate.url}")
            if looks_like_binary_text(content):
                raise CollectorError(f"Binary payload extracted as text from {candidate.url}")
            if looks_like_challenge_text(content):
                raise CollectorError(f"a security-check page was served instead of the document at {candidate.url}")
        except Exception as exc:
            results.append({
                "candidate": asdict(candidate),
                "skipped": True,
                "skip_reason": f"fetch_error: {exc}",
                "submitted": False,
                "track_response": None,
            })
            continue

        payload = build_payload(source, candidate, content)
        digest = content_hash(payload)
        duplicate = is_unchanged(db, candidate.source_id, digest)
        previously_submitted = was_submitted(db, candidate.source_id)
        stale = (not previously_submitted
                 and over_age(candidate.publication_date, max_age_days))
        record_seen(db, candidate, digest)
        item = {
            "candidate": asdict(candidate),
            "content_chars": len(content),
            "content_hash": digest,
            "duplicate": duplicate,
            "submitted": False,
            "track_response": None,
        }
        item["stale"] = stale
        if args.bootstrap_state:
            if not duplicate:
                mark_bootstrapped(db, candidate.source_id)
            item["bootstrapped"] = not duplicate
        elif args.submit and stale and not duplicate:
            # Freshness gate: TRACK is a monitor, not an archive. First-time
            # documents older than the age limit are baselined silently — this
            # also makes a lost state cache flood-proof.
            mark_bootstrapped(db, candidate.source_id)
            item["stale_baselined"] = True
        elif args.submit and not duplicate:
            try:
                response = submit(session, args.track_url, payload, args.token)
                mark_submitted(db, candidate.source_id, response)
                item["submitted"] = True
                item["track_response"] = response
                submit_failures = 0
            except CollectorError as exc:
                # One document's failure must not abort the run and skip every
                # document after it — the crash that stalled the CRE backfill
                # mid-batch. submitted_at is left NULL (is_unchanged requires it),
                # so the next run retries this document. But a run-wide failure
                # (revoked token, worker down) fails identically on every
                # document; after three in a row, stop and surface it rather than
                # log the same error 25 times.
                item["submit_error"] = str(exc)[:300]
                submit_failures += 1
                if submit_failures >= 3:
                    results.append(item)
                    raise
            time.sleep(2.0)
        results.append(item)

    submit_errors = [r for r in results if r.get("submit_error")]
    fetch_ok, fetch_note = fetch_health(results)
    report_run(args.track_url, args.token, source=args.source,
               institution=getattr(source, "INSTITUTION", ""),
               region=getattr(source, "REGION", "EU"),
               mode=("BOOTSTRAP" if args.bootstrap_state else ("SUBMIT" if args.submit else "DRY_RUN")),
               ok=fetch_ok, discovered=len(discovered), processed=len(results),
               submitted=sum(1 for r in results if r.get("submitted")),
               note=(f"{len(submit_errors)} document(s) failed to submit, left for the next run: "
                     f"{submit_errors[0]['submit_error']}" if submit_errors else fetch_note),
               collector_version=VERSION)

    summary = {
        "ok": True,
        "collector_version": VERSION,
        "source": args.source,
        "institution": source.INSTITUTION,
        "mode": "BOOTSTRAP" if args.bootstrap_state else ("SUBMIT" if args.submit else "DRY_RUN"),
        "discovery_source": discovery_url,
        "first_run_baseline": first_run,
        "discovered_count": len(discovered),
        "processed_count": len(results),
        "results": results,
    }
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        print(f"{VERSION} | {args.source} | {summary['mode']}")
        print(f"Discovery: {discovery_url}")
        print(f"Discovered: {len(discovered)} | Processed: {len(results)}")
        for r in results:
            c = r["candidate"]
            print(f"- {c['source_id']} | {c['publication_date']} | {c['title']}")
            print(f"  source: {c['url']}")
            if r.get("skipped"):
                print(f"  SKIPPED: {r['skip_reason']}")
                continue
            print(f"  chars: {r['content_chars']} | hash: {r['content_hash'][:16]}… | duplicate: {r['duplicate']}")
            if r["submitted"]:
                print(f"  TRACK: {json.dumps(r['track_response'], ensure_ascii=False)[:400]}")
        if args.bootstrap_state:
            print("BOOTSTRAP: baseline recorded locally; nothing was submitted to TRACK.")
        elif args.dry_run:
            print("DRY RUN: nothing was submitted to TRACK.")
    return 0


def _argv_value(flag: str, default: str | None = None) -> str | None:
    """Read one flag straight from argv, for the error paths that run before
    or instead of argument parsing."""
    for i, a in enumerate(sys.argv):
        if a == flag and i + 1 < len(sys.argv):
            return sys.argv[i + 1]
        if a.startswith(flag + "="):
            return a.split("=", 1)[1]
    return default


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except RuntimeError as exc:
        track_url = _argv_value("--track-url", os.getenv("TRACK_INGEST_URL", DEFAULT_TRACK_URL))
        token = _argv_value("--token", os.getenv("TRACK_INGEST_TOKEN"))
        source_name = _argv_value("--source", "unknown")
        unavailable = getattr(exc, "upstream_unavailable", False)
        # A quiet run is not an outage: see QuietRun. The flag is tested, not
        # the class, for the same __main__/core reason as upstream_unavailable.
        if getattr(exc, "quiet", False):
            seen = getattr(exc, "quiet_seen", None)
            report_run(track_url, token, source=source_name, ok=True,
                       discovered=int(seen or 0), processed=0, submitted=0,
                       note=("Quiet: " + str(exc))[:400], collector_version=VERSION)
            print(json.dumps({"ok": True, "collector_version": VERSION,
                              "skipped": "quiet_run", "detail": str(exc)}, ensure_ascii=False))
            raise SystemExit(0)
        report_run(track_url, token, source=source_name, ok=False,
                   discovered=0, processed=0, submitted=0,
                   note=str(exc)[:400], collector_version=VERSION)
        if unavailable:
            print(json.dumps({"ok": True, "collector_version": VERSION,
                              "skipped": "upstream_unavailable", "detail": str(exc)},
                             ensure_ascii=False))
            raise SystemExit(0)
        print(json.dumps({"ok": False, "collector_version": VERSION, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        raise SystemExit(2)
