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


def discover_window(source, key: str, session, start: str, end: str, allow_live: bool):
    archive = getattr(source, "discover_archive", None)
    if archive:
        return archive(session, start, end)
    if allow_live or key in FULL_LISTING:
        return source.discover(session)
    raise core.CollectorError(f"{key} has no archive discovery: {ARCHIVE_SOURCES_NOTE}")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--source", required=True, nargs="+",
                   help="One or more source keys. Several are read together and their documents "
                        "processed in one date order, so the same story reported by several "
                        "publishers reaches TRACK one copy at a time and is matched, not duplicated.")
    p.add_argument("--from", dest="start", required=True, help="YYYY-MM-DD, inclusive")
    p.add_argument("--to", dest="end", required=True, help="YYYY-MM-DD, inclusive")
    p.add_argument("--submit", action="store_true", help="POST to TRACK (default: dry run)")
    p.add_argument("--limit", type=int, default=300, help="Most documents to process per source")
    p.add_argument("--allow-live-listing", action="store_true",
                   help="Use discover() filtered by date when the module has no discover_archive()")
    p.add_argument("--pause", type=float, default=2.0, help="Seconds between documents")
    p.add_argument("--deadline-minutes", type=float, default=0,
                   help="Stop cleanly after this many minutes (0 = no limit) and report where to resume")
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

    t0 = time.monotonic()
    session = core.make_session()
    per: dict[str, dict] = {}
    queue = []                                     # (date, key, candidate)
    for raw in args.source:
        key = raw.replace("-", "_")
        info = per[key] = {"source": key, "discovered": 0, "undated": 0, "in_window": 0,
                           "outside_window": 0, "out_of_scope": 0, "results": [], "dispositions": {}}
        try:
            source = core.load_source(key)
            info["institution"] = source.INSTITUTION
            info["region"] = getattr(source, "REGION", "EU")
            discovery_url, found = discover_window(source, key, session, args.start, args.end,
                                                   args.allow_live_listing)
        except Exception as exc:          # one unreachable publisher must not stop the others
            info["discovery_error"] = str(exc)[:300]
            print(f"{key}: discovery failed: {info['discovery_error']}", file=sys.stderr)
            continue
        info["discovery"] = discovery_url
        info["discovered"] = len(found)
        info["module"] = source
        refined = getattr(source, "DATE_REFINED_ON_FETCH", False)
        out_of_scope = getattr(source, "is_out_of_scope", lambda c: False)
        seen, chosen = set(), []
        for c in found:
            if c.source_id in seen:
                continue
            seen.add(c.source_id)
            # Scope before date: a source dated on fetch must not skip its filter.
            if out_of_scope(c):
                info["out_of_scope"] += 1
                continue
            if not c.publication_date:
                if refined:
                    chosen.append(c)       # dated on fetch, checked below
                else:
                    info["undated"] += 1
                continue
            if not in_window(c.publication_date, args.start, args.end):
                info["outside_window"] += 1
                continue
            chosen.append(c)
        chosen.sort(key=lambda c: (c.publication_date or "9999", c.source_id))
        info["in_window"] = len(chosen)
        queue += [(c.publication_date or "9999", key, c) for c in chosen[: max(1, args.limit)]]

    # One date order across every source: the earliest report of a story creates
    # its entry, and the later ones (another TSO, the regulator, the exchange)
    # are matched to it instead of racing it.
    queue.sort(key=lambda t: (t[0], t[1], t[2].source_id))

    failures, stopped_at, ai_fail = 0, None, False
    for day, key, c in queue:
        if args.deadline_minutes and (time.monotonic() - t0) / 60 > args.deadline_minutes:
            stopped_at = day
            break
        info, source = per[key], per[key]["module"]
        refined = getattr(source, "DATE_REFINED_ON_FETCH", False)
        item = {"candidate": asdict(c), "submitted": False}
        try:
            content = source.fetch_content(session, c)
            if refined and not in_window(c.publication_date, args.start, args.end):
                item["skipped"] = f"outside window after fetch ({c.publication_date})"
                info["results"].append(item)
                continue
            if len(content) < 200:
                raise core.CollectorError("too little text extracted")
            if core.looks_like_binary_text(content):
                raise core.CollectorError("binary payload extracted as text")
            if core.looks_like_challenge_text(content):
                raise core.CollectorError("a security-check page was served")
        except Exception as exc:  # one bad document must not stop the run
            item["skipped"] = f"fetch_error: {str(exc)[:200]}"
            info["results"].append(item)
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
                    info["results"].append(item)
                    if failures >= 2:
                        print("The worker's model calls are failing; stopping. "
                              "Documents marked ai_error can be promoted from the desk page of dropped documents.", file=sys.stderr)
                        ai_fail = True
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
                    info["results"].append(item)
                    print("Three submissions failed in a row; stopping.", file=sys.stderr)
                    ai_fail = True
                    break
            time.sleep(args.pause)
        else:
            time.sleep(min(args.pause, 1.0))
        info["results"].append(item)

    summaries = []
    for key, info in per.items():
        info.pop("module", None)
        disp: dict[str, int] = {}
        for r in info["results"]:
            k = r.get("disposition") or ("SKIPPED" if r.get("skipped") else
                                         ("SUBMIT_ERROR" if r.get("submit_error") else "DRY_RUN_OK"))
            disp[k] = disp.get(k, 0) + 1
        info.update(window=[args.start, args.end], mode="SUBMIT" if args.submit else "DRY_RUN",
                    processed=len(info["results"]), dispositions=disp)
        summaries.append(info)
        print(f"{key} | {info['mode']} | {args.start}..{args.end} | {info.get('discovery') or info.get('discovery_error')}")
        print(f"discovered {info['discovered']} | in window {info['in_window']} | outside {info['outside_window']} "
              f"| undated {info['undated']} | out of scope {info['out_of_scope']} | processed {info['processed']}")
        for r in info["results"]:
            c = r["candidate"]
            tail = r.get("skipped") or r.get("submit_error") or r.get("disposition") or f"{r.get('content_chars')} chars"
            print(f"  {c['publication_date']} | {c['title'][:90]} | {tail}")
        print("dispositions:", json.dumps(disp))
    if stopped_at:
        print(f"STOPPED at the {args.deadline_minutes:.0f}-minute deadline before documents dated {stopped_at}: "
              f"run again from {stopped_at} (done documents are skipped at no cost).")
    if args.json_out:
        out = summaries[0] if len(summaries) == 1 else {"sources": summaries}
        if stopped_at:
            out = dict(out, stopped_at=stopped_at)
        with open(args.json_out, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=2)
    if any(i.get("discovery_error") for i in summaries) and len(summaries) == 1:
        return 1
    return 2 if ai_fail else 0


if __name__ == "__main__":
    sys.exit(main())
