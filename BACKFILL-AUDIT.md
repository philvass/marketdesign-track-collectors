# 2026 backfill: archive audit (22 Dec 2026)

Read-only audit of how far back each source's listing reaches. Windows: power and
carbon Jan–Aug 2026 (monitors live since September), gas Jan–Nov 2026 (live since
December). `backfill.py` uses `discover_archive(session, start, end)` where a source
defines it. Effort: S = page param or date window, M = new endpoint/sitemap with a
fetch per item for the date, L = needs a browser.

## Power (top 20 by published entries)

| Source | Archive to Jan 2026 | Method | Effort | Est. Aug / Jan–Aug |
|---|---|---|---|---|
| Elexon | yes | WP API after/before (mods: modified_after/before), per_page=100 | S — done | 17 / 80 |
| ARERA | yes | `anno=2026&numelements=100&pagina=N` | S — done | 14 / 102 |
| SEM Committee | yes | `/publications?page=N` (20/page), pages 2–7 | S | 12 / 54 |
| Svenska kraftnät | yes | RSS GetAllNews is the full archive; drop MAX_ITEMS | S | 12 / 152 |
| BNetzA | yes | BK6/BK8 one page with history; press `start.html?gtp=859560_list%253DN` pages 1–10 | S | 11 / 58 |
| ACM | yes | `&page=N` (10/page), pages 6–16 | S | 12 / 105 |
| RAAEY | yes | WP API after/before, per_page=100 | S | 16 / 239 (filter hard) |
| Ei | yes | `nyheter?query=*&startAtHit=80..270` | S | 5 / 112 (loose filter) |
| ACER | yes | `individual-decisions?page=0..1` | S | 0 / 10 |
| NEMO Committee | yes | listing pages carry full history | S (live listing) | 1 / 45 |
| PJM IMM | yes | `/filings/2026.shtml`; pin the year after 1 Jan | S (live listing) | 3 / 60 |
| RTE (news) | yes | services-rte API, drop `[:40]` | S | 2 / 18 |
| JAO resource centre | yes (current versions only) | live listing + date filter | S | 5 / 21 |
| Energinet | probably | FacetedEnerListApi POST, `PageNumber` 2..3 (untested) | S/M | 1 / 15 |
| PSE | yes — done | Liferay `_101_INSTANCE_<id>_cur=N&delta=20`; liferay2 returns empty 200 → retry; Polish dates; slug ids differ from RSS ids | M | ~45 / ~390 (filter hard) |
| CRE | via sitemap | `/sitemap.xml` 6 pages; keep deliberations/consultations; fetch detail for label + date (listing paging is Cloudflare-blocked) | M | ~5 / ~140 |
| CREG | yes — done (unfiltered `?page=N`) | date facet `approbation_date` half-month windows (facet+page → 403) | M | 5 / 40–50 |
| CNMC | **no, by robots.txt** | robots.txt disallows `/*?`, which also covers the sitemap pages (`sitemap.xml?page=N`); no Sitemap directive allows them. Not backfilled (decided 22 Dec 2026) | — | 5 / 55–65 |
| NESO | via sitemap | sitemap index (article, press-release, document pages); lastmod is edit date | M | ~35–70 / ~500 |
| AIB | yes — done (news archive blurbs) | `/events/newsarchive` single page of dated blurbs | M | 1 / 12 |
| JAO news | no | RSS holds ~9 days; `/news` client-rendered | L | — |
| RTE concertation | no | concerte.fr RSS empty, listing 403 | L | — |

Live-monitor problems found: NESO `/rss.xml` now redirects to the homepage (RSS half of
the collector finds nothing); concerte.fr RSS empty.

## Gas (Jan–Nov)

| Module | Archive | Method | Effort | Est. docs |
|---|---|---|---|---|
| gas_unc | yes | `items_per_page=50&sort_by=field_modification_code&sort_order=DESC&page=0..2`; date is "Last updated" | S | 50–70 |
| gas_arera | yes | as power, `settore=2` | S | ~70 |
| gas_cre | via sitemap | as power, keep label `Gaz` | M | ~50 |
| gas_ofgem | yes | JSON API `page=0..4` or 2026 publication-date facet | S | 25–30 |
| gas_ure | yes | live news stops 30 Jun 2026: `?archiwum=1&page=0..3` for Jan–Jun; decyzje `?page=0..1` | S | 20–30 |
| gas_cnmc | **no, by robots.txt** | as power: not backfilled | — | 25–35 |
| gas_raaey | yes | WP API after/before | S | 74 |
| gas_bnetza | partial | BK9 page has Jan 2026 on; BK7 only 10 items (Oct 2025 on) | S | ~34 |
| gas_brugel | yes | `/rechercher/page/N`, `/actualites/page/N` | S | ~7 |
| gas_vreg | yes | API `page=0..N` (not strictly date-sorted) | S | 35–40 |
| gas_urso | yes | `/aktuality/?page=1..10` | S | ~15 |
| gas_entsog | yes | one page, all releases | S | ~5 |
| gas_the | yes | `/PgrID/2517/PageID/1..12` | S | ~5 |
| gas_us_doe | orders yes, news via sitemap | orders: yearly table; news: sitemap lastmod + URL match | S / M | 8 + 10–20 |
| gas_acer | yes | pager is `page=,N` (not `page=N`, which the module assumed) | S | ~14 |

## Carbon (Jan–Aug)

No module sets REGION=CARBON: the worker routes carbon by text (CARBON_HINT →
commodityGate), so power/metals adapters feed it.

| Module | Archive | Method | Effort | Est. docs |
|---|---|---|---|---|
| dgclima (news) | yes | `?page=N` (20/page), pages 2–8 | S | ~20 |
| dgclima (initiatives) | yes | Better Regulation API size=100; date by stage, not newest stage | S/M | ~13 |
| eex | yes | GET `tx_news_pi1[search][fromDate/toDate]` + `currentPage`; notices only — never prices, ECarbix corrections or volume reports | S/M | 10–15 |
| metals_dgtaxud | yes | `?page=N`, pages 3–9 | S | 8 |
| metals_ukcbam | partial | GOV.UK pages revised in place | S | 2–4 |
| eur_lex | yes | SPARQL since 2026-01-01 | S | 6 ETS acts |
| metals_eurlex | yes | widen window; CBAM sits under the environment directory code | S | 0–3 |

Totals: power ~2,100 documents, gas ~450–550, carbon ~60–70.

## Second round (22 Dec 2026): paging sources, gas and carbon readers

Added `discover_archive()` to the sources whose listings stop short of January,
the 14 audited gas sources and the carbon feeders. Live discovery was compared
old vs new for every refactored module: identical (one site was down for both).

Not backfilled, by robots.txt: CNMC, gas_cnmc, MITECO, EirGrid, Terna, SONI,
the US DOE newsroom. Not reachable: CERA announcements and past consultations,
Litgrid past consultations, Fingrid before 5 Feb 2026, BNetzA BK7 before Oct 2025.
Do not run: metals_eurlex (no CBAM act in Jan–Aug; metals monitor is hidden),
entsoe_consultations (same hub as entsoe). Untested: SPRK (site down), EPEX
archive route (firewall; stops on the first challenge page).
Live bugs found, not yet fixed: gas_ure dates a headline by its first date;
gas_acer live reads one page (pager is `page=,N`). Fixed: CERA decision dates
split over lines; OTE volume/record notices now dropped.
Exploration incidents: gov.ie bot check tripped for ~15 min (ie_gov now ~6
requests, 3 s apart); EPEX firewall blocked this machine for some hours.

## Third round (22 Dec 2026): 22 gas paging sources; ACM moved to the sitemap

`discover_archive()` added to the 22 gas sources whose listings stop short of
January; live discovery compared old vs new for every refactored module
(identical). Gaps: gas_us_rrc misses rulemakings adopted Mar–Nov 2026 (on
neither page); gas_econtrol press page holds only the running year; gas_snam
read from its sitemap (no listing pages).

ACM: robots.txt disallows `/nl/zoeken`, the search the live power and gas
collectors read (and the power archive reader used in the August pilot and the
July run). Both live collectors and both archive readers now read the sitemap:
publication pages edited in the last 7 days (live) or since the window's start
(archive). A live page whose own date is within 30 days of its edit is dated by
the edit; an older page that was only touched up keeps its own date.

## EPEX archive (22 Dec 2026)
The "Load more" endpoint is `/en/newsroom-filter/<type>/<theme>/<year>/<page>/0/en`, called as XMLHttpRequest; it answers JSON `{"html", "hasNextPage"}`. The first reader parsed the JSON as HTML and stopped after the newsroom's 18 items. All of 2026 is two pages (36 items, 21 after the noise filter), so the archive costs EPEX two requests, 20 s apart. Theme filters exist (51 Public & Regulatory, 48 Projects & Launches) but are tagged too sparsely to rely on.

## Duplicates and the monitor grouping (23 Dec 2026)

One job per source, four in parallel, sent the same story from several publishers (Nordic TSOs, Core TSOs and NEMOs, CRE twice) at the same moment; none was matched to the others and 140 duplicate entries were merged by hand (track-api/repairs/2026-12-22-us-duplicates, 2026-12-23-duplicates). The workflow now runs one job per TRACK monitor with all its sources in one date order (`grouping: monitor`, the default). Each job stops cleanly at 280 minutes and says from which date to resume; keep EU power windows to about a month (~19 s per processed document).
