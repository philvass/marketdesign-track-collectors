#!/usr/bin/env python3
"""Archive backfill: send a source's documents from a past date window to TRACK.

The live collectors read each publisher's newest listing and the worker drops
anything older than a day or two. The 2026 backfill needs the opposite: a
closed window in the past, oldest first, each document flagged as archive.

    python3 backfill.py --source elexon --from 2026-08-01 --to 2026-08-31          # dry run
    TRACK_INGEST_TOKEN=... python3 backfill.py --source elexon --from ... --submit

How the worker treats an archive document ("backfill": true):
  - it is dated by its publication date, so the entry is filed under the month
    it happened and never reaches the 90-day list, digest, RSS or alerts;
  - it skips the live freshness window (a publication date is required);
  - matched to an entry that already holds a later source, it is linked as an
    earlier source and the entry is left alone (ARCHIVE_HISTORY).

Discovery: a source module may define discover_archive(session, start, end),
returning (url, candidates) for the window. Without one, the module's normal
discover() is used and filtered by date, which is right only for sources whose
listing already carries the window (checked per source in the December 2026
audit); --allow-live-listing is required to say so explicitly.

No local state: the worker skips a document it has already processed with the
same content, so a run can be repeated or resumed safely.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from dataclasses import asdict
from datetime import date

import core

ARCHIVE_SOURCES_NOTE = "define discover_archive() or pass --allow-live-listing"

# Sources whose normal listing already reaches back past 1 January 2026
# (automatic reach check, 22 Dec 2026): discover() filtered by date is their
# archive discovery.
FULL_LISTING = {
    "admie", "agen_rs", "apg", "brugel", "caiso", "ceer", "commission", "creos", "cru",
    "econtrol", "elcom", "elering", "eso", "eu_dso", "ferc", "german_tsos", "gme", "hera",
    "ilr", "konkurentsiamet", "lccc", "miso", "nbm", "nordpool", "ofgem", "omie", "opcom",
    "potomac", "recs", "semo", "seps", "spp_mmu", "statnett", "swissgrid", "tennet", "vreg",
    # Gas (same check, 22 Dec 2026)
    "gas_agen_rs", "gas_bfe", "gas_creg", "gas_cru", "gas_energinet", "gas_fedreg", "gas_gud",
    "gas_hera", "gas_ilr", "gas_konkurentsiamet", "gas_us_cer", "gas_us_cpuc", "gas_us_naesb",
}


def in_window(d: str | None, start: str, end: str) -> bool:
    return bool(d) and start <= d[:10] <= end


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--source", required=True)
    p.add_argument("--from", dest="start", required=True, help="YYYY-MM-DD, inclusive")
    p.add_argument("--to", dest="end", required=True, help="YYYY-MM-DD, inclusive")
    p.add_argument("--submit", action="store_true", help="POST to TRACK (default: dry run)")
    p.add_argument("--limit", type=int, default=300, help="Most documents to process")
    p.add_argument("--allow-live-listing", action="store_true",
                   help="Use discover() filtered by date when the module has no discover_archive()")
    p.add_argument("--pause", type=float, default=2.0, help="Seconds between documents")
    p.add_argument("--track-url", default=os.getenv("TRACK_INGEST_URL", core.DEFAULT_TRACK_URL))
    p.add_argument("--token", default=os.getenv("TRACK_INGEST_TOKEN"))
    p.add_argument("--json-out", help="Write the summary as JSON to this path")
    args = p.parse_args(argv)

    for d in (args.start, args.end):
        date.fromisoformat(d)
    if args.start > args.end:
        p.error("--from is after --to")
    if args.submit and not args.token:
        p.error("--submit needs TRACK_INGEST_TOKEN")

    key = args.source.replace("-", "_")
    source = core.load_source(key)
    session = core.make_session()

    archive = getattr(source, "discover_archive", None)
    if archive:
        discovery_url, found = archive(session, args.start, args.end)
    elif args.allow_live_listing or key in FULL_LISTING:
        discovery_url, found = source.discover(session)
    else:
        p.error(f"{key} has no archive discovery: {ARCHIVE_SOURCES_NOTE}")

    refined = getattr(source, "DATE_REFINED_ON_FETCH", False)
    out_of_scope = getattr(source, "is_out_of_scope", lambda c: False)
    seen, chosen, undated, outside, scoped = set(), [], 0, 0, 0
    for c in found:
        if c.source_id in seen:
            continue
        seen.add(c.source_id)
        # Scope before date: a source dated on fetch must not skip its filter.
        if out_of_scope(c):
            scoped += 1
            continue
        if not c.publication_date:
            if refined:
                chosen.append(c)       # dated on fetch, checked below
            else:
                undated += 1
            continue
        if not in_window(c.publication_date, args.start, args.end):
            outside += 1
            continue
        chosen.append(c)
    chosen.sort(key=lambda c: (c.publication_date or "9999", c.source_id))  # oldest first
    in_window_total = len(chosen)
    chosen = chosen[: max(1, args.limit)]

    results, failures = [], 0
    for c in chosen:
        item = {"candidate": asdict(c), "submitted": False}
        try:
            content = source.fetch_content(session, c)
            if refined and not in_window(c.publication_date, args.start, args.end):
                item["skipped"] = f"outside window after fetch ({c.publication_date})"
                results.append(item)
                continue
            if len(content) < 200:
                raise core.CollectorError("too little text extracted")
            if core.looks_like_binary_text(content):
                raise core.CollectorError("binary payload extracted as text")
            if core.looks_like_challenge_text(content):
                raise core.CollectorError("a security-check page was served")
        except Exception as exc:  # one bad document must not stop the run
            item["skipped"] = f"fetch_error: {str(exc)[:200]}"
            results.append(item)
            continue

        payload = core.build_payload(source, c, content)
        payload.pop("max_age_days", None)
        payload["backfill"] = True
        payload["publication_date"] = c.publication_date
        item["content_chars"] = len(content)
        if args.submit:
            try:
                resp = core.submit(session, args.track_url, payload, args.token)
                item["submitted"] = True
                item["disposition"] = resp.get("disposition")
                # A failed model call is recorded by the worker as NOT_RELEVANT
                # and would not be retried; stop before a whole run is lost
                # (an exhausted API balance fails every call the same way).
                ai_error = (resp.get("relevance") or {}).get("ai_error")
                if ai_error:
                    item["ai_error"] = str(ai_error)[:200]
                    failures += 1
                    results.append(item)
                    if failures >= 2:
                        print("The worker's model calls are failing; stopping. "
                              "Documents marked ai_error can be promoted from the desk page of dropped documents.", file=sys.stderr)
                        break
                    continue
                ev = resp.get("event") or {}
                if ev.get("event_key"):
                    item["event_key"] = ev["event_key"]
                failures = 0
            except core.CollectorError as exc:
                item["submit_error"] = str(exc)[:300]
                failures += 1
                if failures >= 3:
                    results.append(item)
                    print("Three submissions failed in a row; stopping.", file=sys.stderr)
                    break
            time.sleep(args.pause)
        else:
            time.sleep(min(args.pause, 1.0))
        results.append(item)

    dispositions: dict[str, int] = {}
    for r in results:
        k = r.get("disposition") or ("SKIPPED" if r.get("skipped") else
                                     ("SUBMIT_ERROR" if r.get("submit_error") else "DRY_RUN_OK"))
        dispositions[k] = dispositions.get(k, 0) + 1

    summary = {
        "source": key, "institution": source.INSTITUTION, "region": getattr(source, "REGION", "EU"),
        "window": [args.start, args.end], "mode": "SUBMIT" if args.submit else "DRY_RUN",
        "discovery": discovery_url, "discovered": len(found), "undated": undated,
        "in_window": in_window_total, "outside_window": outside, "out_of_scope": scoped, "processed": len(results),
        "dispositions": dispositions, "results": results,
    }
    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as f:
            json.dump(summary, f, ensure_ascii=False, indent=2)

    print(f"{key} | {summary['mode']} | {args.start}..{args.end} | {discovery_url}")
    print(f"discovered {len(found)} | in window {in_window_total} (processing {len(chosen)}) | outside {outside} | undated {undated} | out of scope {scoped}")
    for r in results:
        c = r["candidate"]
        tail = r.get("skipped") or r.get("submit_error") or r.get("disposition") or f"{r.get('content_chars')} chars"
        print(f"  {c['publication_date']} | {c['title'][:90]} | {tail}")
    print("dispositions:", json.dumps(dispositions))
    return 0


if __name__ == "__main__":
    sys.exit(main())
