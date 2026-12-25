# MarketDesign.ai TRACK — NRA/TSO multi-source collector

Discovers market-design publications from European NRAs and TSOs, normalises
them to the TRACK `/ingest/document` contract, deduplicates by source_id +
content hash, and submits new/changed documents for Claude analysis and human
editorial review.

## Sources

| Key | Institution | Discovery |
|---|---|---|
| `cre` | CRE (FR NRA) | cre.fr délibérations + consultations listings (server-rendered; first 25 each) |
| `bnetza` | BNetzA (DE NRA) | BK6/BK8 Beschlusskammer listings + electricity press releases |
| `ofgem` | Ofgem (GB NRA) | Drupal JSON listing API, Generation & Wholesale sector, decision/consultation/call-for-input/code-mod types |
| `rte` | RTE (FR TSO) | services-rte.com news JSON API (cookie-primed) + concerte.fr RSS |
| `neso` | NESO (GB SO) | rss.xml firehose (noise-filtered) + code-modification sitemap |
| `german-tsos` | 50Hertz/Amprion/TenneT/TransnetBW | netztransparenz.de + regelleistung.net LotesNewsXSP JSON APIs (anonymous bootstrap login) |
| `jao` | JAO | resource-center rules library + consultations + news RSS (noise-filtered) |
| `nemo` | NEMO Committee | news/publications/consultations listings (full history, single pages) |
| `aib` | AIB (EECS/GO) | news teasers + sitemap lastmod tracking of rules/residual-mix pages |
| `nbm` | Nordic TSOs (NBM) | WordPress REST API (news, publications, consultations, guides) |
| `dgclima` | EC DG CLIMA (EU ETS) | news listing (carbon-keyword filter) + Better Regulation API initiatives |
| `creg` | CREG (BE NRA) | Drupal faceted publications listing, electricity market themes |
| `acm` | ACM (NL NRA) | Drupal search (Energie + Elektriciteit filters; WAF needs Referer + retry) |
| `elexon` | Elexon (GB BSC) | BSC WordPress REST API: mod-proposals (by modified) + consultations + news |
| `arera` | ARERA (IT NRA) | atti-e-provvedimenti listing (Delibera+Consultazione, settore=4, /R/eel+/R/com) |
| `ceer` | CEER | WordPress REST API: electricity publications (excl. national monitoring) + consultations |
| `recs` | RECS International | WP REST `news` CPT (NOT `posts` — spam-compromised) + /documents inline JSON. **Upstream down since ~11 July 2026**: every path returns HTTP 200 with four spaces, archive shows nothing after that date, no successor domain (recsmarket.eu is the conference site). Reports unavailable and exits 0; nothing to fix here. |
| `energinet` | Energinet (DK TSO) | Umbraco FacetedEnerListApi JSON (news + ancillary-services nodes) |
| `tennet` | TenneT (NL/DE TSO) | /news __NEXT_DATA__ JSON via rendered fetch (teaser-only: article pages are WAF-blocked). Cloudflare's managed challenge flaps on CI IPs; a challenged run reports `upstream_unavailable` and exits 0, and any other missing payload fails with a description of the page it got |
| `nordpool` | Nord Pool | exchange-message-list RSS (full bodies inline; UMM/operational feeds never touched) |
| `omie` | OMIE | notas-de-prensa listing (PDFs; monthly price reports excluded) |
| `gme` | GME | electricity news archive (results-noise filtered) + DTF technical rules |
| `epex` | EPEX SPOT | newsroom listing (noise-filtered; 20s pacing + empty-202 WAF guard) |
| `ferc` | FERC (US) | news releases + headlines via rendered fetch (Cloudflare challenge) + Federal Register rules/NOPRs; US title filter |
| `caiso` | CAISO (US) | news-release cards, market topics only; US title filter |
| `nyiso` | NYISO (US) | /view-press asset publisher (press coverage dropped); date read on fetch; US title filter |
| `miso` | MISO (US) | sitemap.xml news-release entries with lastmod (listing pages 429 quickly); US title filter |
| `pjm` | PJM (US) | Inside Lines RSS with full article bodies inline; US title filter |
| `spp` | SPP (US) | press-release listing (dates in the row; articles under /news-list/); US title filter |
| `pjm-imm` | Monitoring Analytics — PJM IMM (US) | FERC-docket filings + State of the Market recommendations section (PDFs); monitor noise filter |
| `pjm-filings` | PJM (US) — FERC filings and orders | pjm.com Filings & Orders lists (the page's own JSON service), PJM's description + PDF; routine filings (DOE 202(c) reports, cost assignments, TO formula rates, waivers, extensions) dropped by description |
| `isone` | ISO New England (US) | ISO Newswire: RSS with full bodies live, WordPress API for the archive (robots `Crawl-delay: 10` honoured); own keep/noise title lists |
| `potomac` | Potomac Economics — MISO/NYISO/ISO-NE/ERCOT monitors (US) | document library per market, current and previous year (PDFs); monitor noise filter |
| `spp-mmu` | SPP Market Monitoring Unit (US) | the market-monitoring report collections on spp.org (`/spp-documents-filings/?id=`): annual + quarterly State of the Market, frequently-constrained-area studies, MMU reports and comments (PDFs, day-dated in the listing); monitor noise filter |
| `texas-register` | Public Utility Commission of Texas (US) | puc.texas.gov Proposed Rule Changes (plain-language summaries) + Recent Rule Changes (adopted rules with effective dates), 16 TAC ch. 25 only. US-only site: works on CI, 403 from Europe. The key is historical: the Texas Register itself has been behind an AWS WAF CAPTCHA since late Oct 2026 and is no longer read |
| `nerc` | NERC (US) | newsroom via rendered fetch (JS-built listing; not a challenge); reliability-standard ballots/approvals, FERC filings, large-load actions; US title filter |
| `entsoe-consultations` | ENTSO-E consultation hub (EU) | consultations.entsoe.eu Citizen Space: TSO methodology proposals, one page, no pagination |
| `swissgrid` | Swissgrid (CH TSO) | newsroom feed page, server-rendered cards (corporate items dropped by title) |
| `elcom` | ElCom (CH NRA) | Mitteilungen + Weisungen document lists on elcom.admin.ch (PDFs, first 12 each, German edition); the Verfügungen case list is deliberately not read |
| `bfe` | Swiss Federal Office of Energy and DETEC (CH) | federal news service feed for the energy office (German edition), electricity filter; teaser-only because admin.ch article pages refuse automated requests. Fetch it once per run: the service drops connections under repeated requests |
| `elia` | Elia (BE TSO) | plain crawl of consultations + press releases under a declared agent, as elia.be/robots.txt permits; the WAF currently answers 403, so runs report `upstream_unavailable` and exit 0 |

## Europe-wide extension (November 2026)

Regulators, system operators, exchanges and energy ministries added in one batch.
Each adapter's own docstring records the route it reads and what it leaves out.

| Key | Institution | Type | Summary |
|---|---|---|---|
| `admie` | ADMIE (IPTO) | TSO | ADMIE / IPTO — the Independent Power Transmission Operator, the Greek TSO. |
| `agen-rs` | Agencija za energijo (Slovenia) | REGULATOR | Agencija za energijo — the Slovenian energy regulator. |
| `anre` | ANRE (Romania) | REGULATOR | ANRE — Autoritatea Națională de Reglementare în Domeniul Energiei, the Romanian energy regulator. |
| `apg` | Austrian Power Grid (APG) | TSO | Austrian Power Grid (APG) — the Austrian transmission system operator. |
| `ast` | Augstsprieguma tīkls (AST) | TSO | AST — Augstsprieguma tīkls, the Latvian transmission system operator. |
| `at-gov` | Austrian Federal Ministry of Economy, Energy and Tourism (BMWET) | GOVERNMENT | Austrian Federal Ministry of Economy, Energy and Tourism (BMWET). |
| `bg-gov` | Ministry of Energy (Bulgaria) | GOVERNMENT | Bulgarian Ministry of Energy (Министерство на енергетиката). |
| `brugel` | Brugel | REGULATOR | Brugel — the Brussels-Capital regulator for electricity, gas and water. |
| `bsp` | BSP SouthPool | MARKET_OPERATOR | BSP SouthPool — the Slovenian power exchange (part of ADEX Group). |
| `creos` | Creos Luxembourg | TSO | Creos Luxembourg — the Luxembourg electricity (and gas) network operator, which owns and runs the transmission grid. |
| `cropex` | CROPEX | MARKET_OPERATOR | CROPEX — the Croatian power exchange. |
| `cru` | CRU (Commission for Regulation of Utilities) | REGULATOR | CRU — the Commission for Regulation of Utilities, Ireland's energy and water regulator. |
| `cwape` | CWaPE | REGULATOR | CWaPE — the Walloon energy regulator (Commission wallonne pour l'Energie). |
| `desnz` | Department for Energy Security and Net Zero (DESNZ) | GOVERNMENT | DESNZ — the UK Department for Energy Security and Net Zero. |
| `dk-gov` | Danish Ministry of Climate, Energy and Utilities / Danish Energy Agency | GOVERNMENT | Danish Ministry of Climate, Energy and Utilities (KEFM) and the Danish Energy Agency (Energistyrelsen). |
| `econtrol` | E-Control | REGULATOR | E-Control — the Austrian regulator for electricity, gas and hydrogen. |
| `ee-gov` | Estonian Ministry of Climate (Kliimaministeerium) | GOVERNMENT | Estonian Ministry of Climate (Kliimaministeerium) — the ministry responsible for energy. |
| `ei` | Energimarknadsinspektionen (Ei) | REGULATOR | Energimarknadsinspektionen (Ei) — the Swedish energy markets regulator. |
| `elering` | Elering | TSO | Elering — the Estonian electricity and gas transmission system operator. |
| `eles` | ELES | TSO | ELES — the Slovenian electricity transmission system operator. |
| `erse` | ERSE | REGULATOR | ERSE — Entidade Reguladora dos Serviços Energéticos, the Portuguese energy regulator. |
| `eru` | ERÚ (Energetický regulační úřad) | REGULATOR | ERÚ (Energetický regulační úřad) — the Czech energy regulator. |
| `eso` | ESO EAD (Bulgaria) | TSO | ESO EAD — Електроенергиен системен оператор, the Bulgarian electricity transmission system operator. |
| `fingrid` | Fingrid | TSO | Fingrid — the Finnish transmission system operator. |
| `forsyningstilsynet` | Forsyningstilsynet | REGULATOR | Forsyningstilsynet — the Danish Utility Regulator. |
| `fr-gov` | French Ministry for Energy (DGEC) | GOVERNMENT | French energy ministry (DGEC) — public consultations on draft regulations. |
| `amprion` | Amprion | TSO | Amprion's own site (the joint TSO platforms are `german-tsos`): the press page, title-filtered, and the "Stellungnahmen und Positionspapiere" table on /Politik/ (summary plus PDF). |
| `fiftyhertz` | 50Hertz | TSO | 50Hertz's own news module through the `/xspProxy/` address its robots.txt leaves open; attachments under `/cdn/` are disallowed and not read. Quiet on most runs. |
| `transnetbw` | TransnetBW | TSO | TransnetBW newsroom: the JSON file the newsroom page itself loads, title-filtered; text from the article page. |
| `de-law` | German federal legislation (Bundestag, Bundesrat, Bundesgesetzblatt) | GOVERNMENT | The Bundestag's DIP API with its published public key (valid to end of May 2027; set `DIP_API_KEY` when it changes): energy laws and ordinances, one document per dated main step, from bill to promulgation. |
| `fr-jorf` | Journal officiel de la République française | GOVERNMENT | Signed French laws, ordonnances, decrees and arrêtés on electricity, from DILA's open-data daily archives (Licence Ouverte); links to Légifrance, which is never fetched. |
| `enedis` | Enedis | TSO | Enedis (French DSO; there is no DSO type): the reference-documents listing (DTR, connection procedures, contract models), press on rules only, and the local-flexibility tender page. robots.txt Crawl-delay 30 is observed, so a run takes minutes. |
| `henex` | HEnEx (Hellenic Energy Exchange) | MARKET_OPERATOR | HEnEx — the Hellenic Energy Exchange (EnEx Group), operator of the Greek day-ahead, intraday and energy derivatives markets, with its clearing house EnExClear. |
| `hera` | HERA (Croatia) | REGULATOR | HERA — the Croatian Energy Regulatory Agency. |
| `hops` | HOPS | TSO | HOPS — the Croatian transmission system operator. |
| `hr-gov` | Ministry of Economy (Croatia) | GOVERNMENT | Croatian Ministry of Economy (Ministarstvo gospodarstva), which holds the energy portfolio through its energy directorate. |
| `hu-gov` | Hungarian Ministry of Economy and Energy | GOVERNMENT | Hungarian Ministry of Economy and Energy (Gazdasági és Energetikai Minisztérium), on the government portal kormany.hu. |
| `hupx` | HUPX | MARKET_OPERATOR | HUPX — the Hungarian power exchange and the country's nominated electricity market operator. |
| `ilr` | ILR (Institut Luxembourgeois de Régulation) | REGULATOR | ILR — Institut Luxembourgeois de Régulation, the Luxembourg regulator. |
| `kevr` | KEVR (Bulgaria) | REGULATOR | KEVR (EWRC) — the Bulgarian Energy and Water Regulatory Commission. |
| `konkurentsiamet` | Konkurentsiamet (Estonian Competition Authority) | REGULATOR | Konkurentsiamet — the Estonian Competition Authority, which is also the energy regulator. |
| `lccc` | Low Carbon Contracts Company (LCCC) | MARKET_OPERATOR | LCCC — Low Carbon Contracts Company, the UK government-owned counterparty to Contracts for Difference, and with its sister Electricity Settlements Company the settlement  |
| `lv-gov` | Latvian Ministry of Climate and Energy (KEM) | GOVERNMENT | Latvian Ministry of Climate and Energy (Klimata un enerģētikas ministrija, KEM). |
| `mase` | MASE (Italian Ministry of Environment and Energy Security) | GOVERNMENT | MASE — Ministero dell'Ambiente e della Sicurezza Energetica, the Italian ministry that holds the energy portfolio. |
| `mekh` | MEKH (Hungarian Energy and Public Utility Regulatory Authority) | REGULATOR | MEKH (Magyar Energetikai és Közmű-szabályozási Hivatal) — the Hungarian energy and public utility regulator. |
| `miteco` | MITECO (Spanish Ministry for the Ecological Transition) | GOVERNMENT | MITECO — the Spanish Ministry for the Ecological Transition, which holds the energy portfolio. |
| `nl-gov` | Dutch Ministry of Economic Affairs and Climate (EZK/KGG) | GOVERNMENT | Dutch government — the ministry responsible for energy (Economische Zaken en Klimaat, with the ministers for Klimaat en Groene Groei), on rijksoverheid.nl. |
| `okte` | OKTE (Slovak market operator) | MARKET_OPERATOR | OKTE — the Slovak short-term electricity market operator. |
| `omip` | OMIP | MARKET_OPERATOR | OMIP — the Portuguese pole of the Iberian electricity market operator: the derivatives exchange for MIBEL power (and PVB gas) futures, with its clearing house OMIClear. I |
| `opcom` | OPCOM | MARKET_OPERATOR | OPCOM — the Romanian electricity and gas market operator. |
| `ote` | OTE (Czech market operator) | MARKET_OPERATOR | OTE — the Czech electricity and gas market operator. |
| `pl-gov` | Polish Ministry of Energy | GOVERNMENT | Polish Ministry of Energy (Ministerstwo Energii), on the government portal gov.pl/web/energia. |
| `pt-gov` | DGEG (Portuguese Directorate-General for Energy and Geology) | GOVERNMENT | DGEG — Direção-Geral de Energia e Geologia, the Portuguese government's energy directorate under the ministry responsible for energy. |
| `raaey` | RAAEY (Greek Regulatory Authority for Energy) | REGULATOR | RAAEY (formerly RAE) — the Greek Regulatory Authority for Waste, Energy and Water. Its energy branch regulates electricity and gas. |
| `ree` | Red Eléctrica (REE) | TSO | Red Eléctrica (REE) — the Spanish transmission system operator. |
| `ren` | REN (Redes Energéticas Nacionais) | TSO | REN — Redes Energéticas Nacionais, the Portuguese transmission system operator for electricity (and gas). |
| `rme` | RME (Reguleringsmyndigheten for energi) | REGULATOR | RME — Reguleringsmyndigheten for energi, the Norwegian energy regulator at NVE. |
| `se-gov` | Swedish Government Offices (Energy) | GOVERNMENT | Swedish Government Offices — energy (regeringen.se). |
| `sem-committee` | SEM Committee | REGULATOR | SEM Committee — the decision-making body of the all-island Single Electricity Market, formed by CRU (Ireland), the Utility Regulator (Northern Ireland) and independent me |
| `semo` | SEMO / SEMOpx | MARKET_OPERATOR | SEMO and SEMOpx — the market operator of the all-island Single Electricity Market (balancing market and capacity market) and its day-ahead and intraday exchange. Both are |
| `seps` | SEPS (Slovenská elektrizačná prenosová sústava) | TSO | SEPS (Slovenská elektrizačná prenosová sústava) — the Slovak transmission system operator. |
| `si-gov` | Ministry of Infrastructure and Energy (Slovenia) | GOVERNMENT | Slovenian Ministry of Infrastructure and Energy (Ministrstvo za infrastrukturo in energetiko), on the government portal gov.si. |
| `soni` | SONI | TSO | SONI — the electricity transmission system operator for Northern Ireland and, with EirGrid, operator of the all-island market and system. |
| `sprk` | SPRK (Latvian Public Utilities Commission) | REGULATOR | SPRK — Sabiedrisko pakalpojumu regulēšanas komisija, the Latvian Public Utilities Commission and national energy regulator. |
| `statnett` | Statnett | TSO | Statnett — the Norwegian transmission system operator. |
| `svk` | Svenska kraftnät | TSO | Svenska kraftnät — the Swedish transmission system operator. |
| `tge` | TGE (Towarowa Giełda Energii) | MARKET_OPERATOR | TGE — Towarowa Giełda Energii, the Polish power exchange and the Polish NEMO for single day-ahead and intraday coupling. |
| `transelectrica` | Transelectrica | TSO | Transelectrica — the Romanian electricity transmission system operator. |
| `tsoc` | TSOC (Transmission System Operator Cyprus) | TSO | TSOC (ΔΣΜΚ) — the Transmission System Operator of Cyprus, which is also the island's electricity market operator. |
| `uregni` | Utility Regulator (Northern Ireland) | REGULATOR | Utility Regulator (UR) — the regulator of electricity, gas and water in Northern Ireland, and one of the two regulators behind the SEM Committee. |
| `urso` | ÚRSO (Úrad pre reguláciu sieťových odvetví) | REGULATOR | ÚRSO (Úrad pre reguláciu sieťových odvetví) — the Slovak regulator of network industries: electricity, gas, heat and water. |
| `vreg` | VREG / Vlaamse Nutsregulator | REGULATOR | VREG, since 2025 the Vlaamse Nutsregulator (VNR) — the Flemish regulator for electricity and gas distribution, now also heat, water and CO2 transport. |

The small-country ministries (`at-gov`, `hu-gov`, `si-gov`, `hr-gov`, `bg-gov`, `ee-gov`,
`lv-gov`, `pt-gov`, `dk-gov`, `se-gov`) pass a second, stricter title test in
`sources/gov_common.py`: a title must name a market-design instrument, concern the
power sector, and not be a diplomatic or ceremonial item. On the titles each let
through before, it keeps roughly one in three.

A source's first run records what exists and submits nothing (`first_run_baseline`
in the run summary); it reports from its second run on.

Not collected, and why:

- **Browser challenge or CAPTCHA on every request** (not worked around): Norwegian
  Ministry of Energy (regjeringen.no), Energiavirasto and the Finnish ministry,
  FPS Economy (BE), VERT and the Lithuanian ministry,
  the Romanian ministry, IBEX.
- **robots.txt disallows all agents**: ČEPS, MAVIR, the Czech ministry (mpo.gov.cz),
  internetconsultatie.nl.
- **German ministry (BMWE)**: its robots.txt names ClaudeBot and GPTBot with `Disallow: /`
  (read 25 Dec 2026), so it is not read. German law-making is followed from the
  cabinet bill onwards through `de-law`; ministry drafts (Referentenentwürfe) are not covered.
- **robots.txt names AI crawlers as unwelcome** (adapters written, deliberately not
  registered, since documents are passed to a language model): `cera` (CY),
  `litgrid` (LT), `ie_gov` (gov.ie). Register them only on a decision that this
  use is acceptable to the publisher.
- **Refused from the CI runners** (403 or 500 there, though readable from a European
  address; adapters written, not registered): `energy_community`, `gr_gov` (ypen.gov.gr),
  `sk_gov` (economy.gov.sk). Retest from CI before registering.
- **Nothing to collect**: REWS (MT).

Deferred: **ERCOT** (ercot.com) — Imperva/Incapsula returns 403 to plain
requests, to the rendered fetch, and to every subdomain tried (`sa.`, `data.`,
`apiexplorer.`, `api.`). Even `robots.txt` is refused, so ERCOT publishes no
machine-readable statement of what it permits. `developer.ercot.com` is open
but documents the market-participant transaction APIs, which need certificates
and carry no publications. Retested 9 Sept 2026; do not retry without a new
technique.

ERCOT's market design is covered by two open routes instead. `texas-register`
reads the Public Utility Commission of Texas, whose rulemakings are the
decisions that actually change ERCOT's market: its proposed-rule summaries and
its table of adopted rules. `puc.texas.gov` allows every agent in robots.txt
but answers only from inside the United States, so it must be tested on CI,
not from a European machine (which is why it was once recorded here as
refusing). The Texas Register, the route this key was named for, went behind
an AWS WAF CAPTCHA in late October 2026; a CAPTCHA is not worked around.
`potomac` collects ERCOT's independent market monitor and
returns more ERCOT documents than any other market.

**Elia** (elia.be) — an adapter now exists and runs, because elia.be/robots.txt
is served without challenge and grants `User-agent: * / Allow: /`. It crawls
the way that permission describes: plain HTTP, honestly declared agent, no
browser impersonation. The WAF still answers 403 to everything but robots.txt,
so each run reports `upstream_unavailable` and exits 0 at the cost of one
request. It starts working by itself if Elia's firewall stops refusing the
crawler its own policy allows.

Do not "fix" it with a rendered fetch. The same robots.txt contains
`User-agent: CloudflareBrowserRenderingCrawler / Disallow: /`, so rendering —
the one technique that could clear the challenge — is the technique the site
refuses by name. The permission to crawl and the refusal to render are both
theirs, and both are honoured.

History: Cloudflare's managed challenge. Retested 9 Sept
2026 with three techniques beyond the plain rendered fetch: a longer virtual
time budget, a warmed profile reused across two passes, and `eliagroup.eu`.
The challenge never settles, so `--dump-dom` hangs rather than returning a
page. `opendata.elia.be` is open but carries only grid time series.

Worth knowing before anyone escalates: Elia's own `robots.txt` is served
without challenge and says `User-agent: * / Allow: /`, with content signals
`search=yes, ai-train=no, use=reference`. Their published policy therefore
permits general crawling; the block is an over-broad WAF, not a stated refusal.
That makes asking Elia to allow our user agent a request to honour their own
robots.txt rather than an exception. Note the same file disallows named AI
crawlers (GPTBot, ClaudeBot, CCBot, Google-Extended) and forbids training use
— TRACK analyses and links rather than trains, which `use=reference` permits,
but the signal is there and should be respected.

Belgian decisions remain covered through `creg`, which approves Elia's
proposals, and the Central European methodology proposals Elia is party to are
consulted in the open at `entsoe-consultations`.

### US sources examined and deferred (19 Sept 2026)

Four US sources were probed as candidates and deferred, each for a concrete
discovery reason, not lack of relevance. Retest only with a new technique.

- **CAISO DMM** (Department of Market Monitoring) — its quarterly/annual reports
  live only inside `caiso.com/library`, a client-side data grid (415 `data-`
  attributes, no server-rendered rows, no sitemap slice); the dedicated DMM and
  report-library paths all 404. It would need a rendered fetch plus a parser for
  an undocumented grid component, for a modest increment over what `caiso`
  already collects (CAISO's market-design news is in scope there).
- **CPUC decisions** — the substance (resource-adequacy, procurement, market
  proceedings) is in the Oracle APEX application at `apps.cpuc.ca.gov/apex`,
  which is session/form-driven and not crawlable; `docs.cpuc.ca.gov` timed out;
  the newsroom is a thin consumer feed. California wholesale market design is
  covered through `caiso`. A future route would mirror `texas-register`: read
  CPUC rulemakings from the California Regulatory Notice Register.
- **RGGI** — no sitemap (404) and no news/newsroom/announcements listing at any
  probed path (all 404); auction notices and program-review papers are scattered
  PDFs with no discoverable index. Small program, no crawl surface.
- **California cap-and-trade (CARB)** — `rulemaking-activity-YYYY` and the
  cap-and-trade meetings/workshops paths 404; the only sitemap is a two-page,
  whole-agency firehose (vehicles and air quality dominate) with no per-program
  slice or lastmod filter. Low volume (major amendments are infrequent). The
  register route (California Regulatory Notice Register) is the tractable future
  path, as for CPUC.

The carbon vocabulary in `us_common.MARKET_DESIGN` (cap-and-trade, allowance
auction, emissions allowance/trading, carbon market, RGGI) is kept regardless,
so any collected US source that reports a carbon-market decision passes the
title gate. EU carbon is covered by `dgclima` (EU ETS).

## Local usage

```
pip install -r requirements.txt
python core.py --source cre --dry-run --limit 3
python core.py --source ofgem --submit --limit 5
```

Modes: `--dry-run` (default), `--bootstrap-state` (record baseline, submit
nothing), `--submit`. State: `./state/<source>.sqlite3`.

### Freshness gate

TRACK carries today's news. A document first seen more than `--max-age-days`
after publication is baselined rather than submitted, and that window is **1
day** in production (`MAX_AGE_DAYS` in the workflow, `MAX_DOC_AGE_DAYS` on the
worker): published today or yesterday, nothing older. No source overrides it —
the rule is the same for every site.

**One exception, EUR-Lex at 7 days.** CELLAR indexes the Official Journal days
after an act is published, so a one-day window would baseline nearly every act
instead of reporting it. A source declares its own window with a module-level
`MAX_AGE_DAYS`; `build_payload` puts it in the payload as `max_age_days` and
the worker honours it, capped at 30 days so a mistake in a collector widens the
window rather than removing it. Add this only where the publisher indexes late,
never to catch more.

The market monitors keep the standard window and so will rarely submit, because
their library dates reports by year alone. They stay collected and their state
keeps advancing; they will mostly report nothing new.

An **undated** document is now held rather than passed. Under a month-long
window a missing date was not evidence of age; under a one-day window almost
everything is too old, so "unknown" is far more likely to be stale than fresh.
Undated documents appear on the editorial desk's rejected page as
`STOP_UNDATED`, with the usual promote button. When discovery already knows the publication date, that decision is
made *before* the fetch: the document is recorded as `STALE_SKIPPED_NOT_FETCHED`
with an empty content hash and never requested. The skip is sticky, so it costs
one decision rather than one request per run, which matters on sources that
rate-limit (EPEX serves an empty HTTP 202 once an IP exceeds its budget).

Documents already fetched at least once keep being re-fetched, so change
detection on anything in TRACK is unaffected. An adapter whose `fetch_content`
may overwrite a publication date supplied by discovery must set
`DATE_REFINED_ON_FETCH = True` to opt out of the pre-fetch skip (currently only
`acm`).

### Content guards

Before submission, `core.py` drops any extraction shorter than 200 characters
or one that `looks_like_binary_text` flags — a PDF, ZIP or Office file served
from a URL that looks like a page and therefore parsed as HTML. Such documents
appear in the run report as `fetch_error: Binary payload extracted as text`.
Adapters should route on `looks_like_pdf(response)` rather than the URL suffix,
since several sources serve PDFs from plain content paths.

## Production behavior (GitHub Actions)

- Matrix job over all six sources every 6 hours (minute 37), max 2 in parallel.
- Scheduled runs only execute when repo variable `TRACK_AUTOMATION_ENABLED=true`.
- SQLite dedupe state persists via the Actions cache (`state-<source>-*`).
- Run reports are retained as artifacts for 14 days.
- `workflow_dispatch` accepts mode (dry-run/submit/bootstrap), a single source
  or `all`, and a per-source limit.

## Safe first activation

1. Dispatch mode=**submit**, limit=**2** — seeds TRACK with the 2 newest
   documents per source for immediate editorial review.
2. Dispatch mode=**bootstrap**, limit=**100** — records everything else
   currently discoverable as baseline; nothing submitted.
3. Dispatch mode=**submit**, limit=**25** — expected: all duplicates, 0 submitted.
4. Set `TRACK_AUTOMATION_ENABLED=true`. The 6-hour schedule is live.

Do not bootstrap after monitoring is live: bootstrap marks currently
discovered documents as already handled.

## Config

- Variable `TRACK_INGEST_URL` — TRACK ingest endpoint (default in core.py).
- Variable `TRACK_AUTOMATION_ENABLED` — must be exactly `true` for scheduled runs.
- Secret `TRACK_INGEST_TOKEN` — optional bearer token if ingestion is protected.

## Commodity monitors (December 2026)

Gas, oil, metals and agriculture each have their own monitor on the site. An
adapter declares the monitor in `REGION`. The cross-commodity adapters
(financial regulators and exchanges) declare `COMMODITIES`, and TRACK's
commodity gate files each document under the sector it is about. Source ids
carry the sector prefix so they cannot collide with the electricity adapters
that read the same institutions.

Not reachable by an automated reader when these were written, so not covered:
OPEC, the EU Council, the London Metal Exchange, CME Group (its rule filings
arrive through the CFTC filings adapter), IOSCO, Euronext, DCE and ZCE.

Federal Register adapters read the document text from govinfo.gov: the
Federal Register's own full-text links answer automated clients with an
access-check page.

| Key | Institution | Monitor | Summary |
|---|---|---|---|
| `gas-entsog` | ENTSOG | GAS | ENTSOG — the European Network of Transmission System Operators for Gas. |
| `gas-acer` | ACER | GAS | ACER, gas — the gas counterpart of sources/acer.py. |
| `gas-eur-lex` | EUR-Lex | GAS | EUR-Lex, gas — EU legislation on gas markets, counterpart of sources/eur_lex.py. |
| `gas-fedreg` | US Federal Register (FERC and DOE, natural gas) | GASUS | US Federal Register — FERC natural-gas rules and DOE LNG export notices. Moved to the US gas monitor, see "US gas" below. |
| `gas-bnetza` | BNetzA | GAS | BNetzA, gas — the gas ruling chambers, counterpart of sources/bnetza.py. |
| `gas-cre` | CRE | GAS | CRE, gas — French regulator, the gas counterpart of sources/cre.py. |
| `gas-unc` | Joint Office of Gas Transporters | GAS | Joint Office of Gas Transporters — Uniform Network Code modifications (GB). |
| `oil-ec-press` | European Commission | OIL | European Commission — press corner items on oil: sanctions packages, the |
| `oil-iea` | IEA (International Energy Agency) | OIL | **Not scheduled.** iea.org answers the CI runners with 403 (every run from 6 Dec 2026), so the adapter is kept but left out of the workflow; IEA collective actions are not covered directly (member-state releases still reach the oil monitor through ministry sources). |
| `oil-ofac` | US Treasury OFAC | OIL | US Treasury OFAC — sanctions rules that bear on oil. |
| `oil-doe` | US DOE | OIL | US DOE — Strategic Petroleum Reserve and petroleum rules. |
| `oil-epa-rfs` | US EPA (Federal Register) | OIL | US EPA — Renewable Fuel Standard and fuel rules, from the Federal Register. |
| `oil-ofsi` | UK OFSI (HM Treasury) | OIL | UK OFSI — Office of Financial Sanctions Implementation: oil price cap and |
| `oil-eur-lex` | EUR-Lex | OIL | EUR-Lex — EU acts on oil, as published in the Official Journal. |
| `cmdty-cftc` | CFTC (US Commodity Futures Trading Commission) | COMMODITIES | CFTC — press releases of the US Commodity Futures Trading Commission. |
| `cmdty-fedreg` | CFTC (Federal Register) | COMMODITIES | Federal Register — rules, proposed rules and orders of the CFTC. |
| `cmdty-cftc-filings` | CFTC industry filings (CME Group, ICE Futures U.S.) | COMMODITIES | CFTC industry filings — rule and product submissions of the US commodity |
| `cmdty-ice-europe` | ICE Futures Europe | COMMODITIES | ICE Futures Europe — exchange circulars (Brent, gasoil, cocoa, coffee, |
| `cmdty-ice-us` | ICE Futures U.S. | COMMODITIES | ICE Futures U.S. — exchange notices (sugar, coffee, cocoa, cotton, FCOJ, |
| `cmdty-esma` | ESMA (European Securities and Markets Authority) | COMMODITIES | ESMA — the EU securities regulator, for the MiFID II commodity derivatives |
| `cmdty-fca` | FCA (UK Financial Conduct Authority) | COMMODITIES | FCA — the UK Financial Conduct Authority, for the UK commodity derivatives |
| `cmdty-shfe` | SHFE / INE (Shanghai Futures Exchange) | COMMODITIES | SHFE and INE — the Shanghai Futures Exchange and its subsidiary, the |
| `metals-dgtaxud` | European Commission (DG TAXUD) | METALS | European Commission DG TAXUD — the Carbon Border Adjustment Mechanism. |
| `metals-dgtrade` | European Commission (DG TRADE) | METALS | European Commission DG TRADE — trade defence and trade policy on metals. |
| `metals-eurlex` | EUR-Lex (metals) | METALS | EUR-Lex — EU acts on metals as published in the Official Journal. |
| `metals-fedreg` | US Federal Register (metals: BIS, USTR, President, Commerce) | METALS | US Federal Register — tariffs, export controls and critical-minerals |
| `agri-dgagri` | European Commission (DG AGRI) | AGRI | European Commission DG AGRI — Common Agricultural Policy market measures. |
| `agri-fedreg` | US Federal Register (agriculture: USDA AMS, FSA, CCC, RMA, FAS) | AGRI | US Federal Register — USDA commodity, marketing and insurance rules, and |
| `agri-wto` | WTO (agriculture) | AGRI | WTO — agriculture: export restrictions, domestic support and market access |
| `agri-eurlex` | EUR-Lex (agriculture) | AGRI | EUR-Lex — EU acts on agricultural markets as published in the Official |

## Gas across Europe (December 2026)

Gas counterparts of the national regulators the fleet already reads for
electricity, plus gas transmission operators, market-area managers and gas
exchanges. Each reads the same site as its electricity sibling with a gas
filter, and prefixes its ids with `gas-<key>-`.

`gas-anre` is written but NOT in the workflow: anre.ro serves its certificate
without the intermediate, and the electricity `anre` adapter has failed on
every CI run for the same reason. Both need a CA bundle that carries the
certSIGN intermediate.

Not reachable by an automated reader: Energiavirasto (FI), VERT (LT), the
German energy ministry, National Gas Transmission (GB), GAZ-SYSTEM (PL).
No separable gas rule stream: CWaPE, the French and Italian ministries,
NaTran, Teréga, Enagás GTS, AGGM, Gas Connect Austria, PRISMA.

| Key | Institution | Type | Summary |
|---|---|---|---|
| `gas-acm` | ACM | REGULATOR | ACM, gas — Dutch regulator, the gas counterpart of sources/acm.py. |
| `gas-agen-rs` | Agencija za energijo (Slovenia) | REGULATOR | Agencija za energijo, gas — the Slovenian regulator, the gas counterpart of |
| `gas-anre` | ANRE (Romania) | REGULATOR | ANRE, gas — the Romanian regulator, the gas counterpart of sources/anre.py. |
| `gas-arera` | ARERA | REGULATOR | ARERA, gas — Italian regulator, the gas counterpart of sources/arera.py. |
| `gas-bfe` | Swiss Federal Office of Energy (BFE) | REGULATOR | Swiss Federal Office of Energy (BFE/SFOE), gas — the gas counterpart of |
| `gas-brugel` | Brugel | REGULATOR | Brugel, gas — Brussels-Capital regulator, the gas counterpart of |
| `gas-cnmc` | CNMC | REGULATOR | CNMC, gas — Spanish regulator, the gas counterpart of sources/cnmc.py. |
| `gas-creg` | CREG | REGULATOR | CREG, gas — Belgian federal regulator, the gas counterpart of sources/creg.py. |
| `gas-cru` | CRU (Commission for Regulation of Utilities) | REGULATOR | CRU, gas — Irish regulator, the gas counterpart of sources/cru.py. |
| `gas-desnz` | Department for Energy Security and Net Zero (DESNZ) | GOVERNMENT | DESNZ, gas — the UK Department for Energy Security and Net Zero, the gas |
| `gas-econtrol` | E-Control | REGULATOR | E-Control, gas — the Austrian regulator, the gas counterpart of |
| `gas-eex` | EEX (gas) | MARKET_OPERATOR | EEX, gas — the European Energy Exchange's natural gas, LNG and hydrogen |
| `gas-ei` | Energimarknadsinspektionen (Ei) | REGULATOR | Energimarknadsinspektionen (Ei), gas — the Swedish energy markets |
| `gas-energinet` | Energinet (gas) | TSO | Energinet, gas — the Danish gas transmission operator; the gas counterpart |
| `gas-energy-community` | Energy Community Secretariat | REGULATOR | **Not scheduled.** energy-community.org answers the CI runners with 403 (every run from 6 Dec 2026), so the adapter is kept but left out of the workflow; Secretariat news on gas is not covered. |
| `gas-erse` | ERSE | REGULATOR | ERSE, gas — Portuguese regulator, the gas counterpart of sources/erse.py. |
| `gas-eru` | ERÚ (Energetický regulační úřad) | REGULATOR | ERÚ, gas — the Czech regulator, the gas counterpart of sources/eru.py. |
| `gas-fluxys` | Fluxys | TSO | Fluxys — Belgian gas transmission, storage and LNG terminal operator, with |
| `gas-forsyningstilsynet` | Forsyningstilsynet | REGULATOR | Forsyningstilsynet, gas — the Danish Utility Regulator, the gas counterpart |
| `gas-gts` | Gasunie Transport Services (GTS) | TSO | Gasunie Transport Services (GTS) — the Dutch gas transmission operator. |
| `gas-gud` | Gasunie Deutschland | TSO | Gasunie Deutschland — a German gas transmission operator (north-west |
| `gas-hera` | HERA (Croatia) | REGULATOR | HERA, gas — the Croatian regulator, the gas counterpart of sources/hera.py. |
| `gas-ice-endex` | ICE Endex | MARKET_OPERATOR | ICE Endex — the exchange for the Dutch TTF, Belgian ZTP and other |
| `gas-ilr` | ILR (Institut Luxembourgeois de Régulation) | REGULATOR | ILR, gas — Luxembourg regulator, the gas counterpart of sources/ilr.py. |
| `gas-kevr` | KEVR (Bulgaria) | REGULATOR | KEVR (EWRC), gas — the Bulgarian regulator, the gas counterpart of |
| `gas-konkurentsiamet` | Konkurentsiamet (Estonian Competition Authority) | REGULATOR | Konkurentsiamet, gas — the Estonian Competition Authority, which is also |
| `gas-mekh` | MEKH (Hungarian Energy and Public Utility Regulatory Authority) | REGULATOR | MEKH, gas — the Hungarian regulator, the gas counterpart of sources/mekh.py. |
| `gas-mibgas` | MIBGAS | MARKET_OPERATOR | MIBGAS — the Iberian gas exchange (Mercado Ibérico del Gas), operator of |
| `gas-miteco` | MITECO (Spanish Ministry for the Ecological Transition) | GOVERNMENT | MITECO, gas — the Spanish Ministry for the Ecological Transition, the gas |
| `gas-nl-gov` | Dutch Ministry of Economic Affairs and Climate (EZK/KGG) | GOVERNMENT | Dutch government, gas — the ministry responsible for energy, on |
| `gas-ofgem` | Ofgem | REGULATOR | Ofgem, gas — GB regulator, the gas counterpart of sources/ofgem.py. |
| `gas-pl-gov` | Polish Ministry of Energy | GOVERNMENT | Polish Ministry of Energy, gas — the gas counterpart of sources/pl_gov.py. |
| `gas-raaey` | RAAEY (Greek Regulatory Authority for Energy) | REGULATOR | RAAEY, gas — Greek regulator, the gas counterpart of sources/raaey.py. |
| `gas-snam` | Snam | TSO | Snam — the Italian gas transmission operator (Snam Rete Gas), with its |
| `gas-sprk` | SPRK (Latvian Public Utilities Commission) | REGULATOR | SPRK, gas — Sabiedrisko pakalpojumu regulēšanas komisija, the Latvian |
| `gas-the` | Trading Hub Europe (THE) | TSO | Trading Hub Europe (THE) — the German gas market-area manager. |
| `gas-ure` | URE | REGULATOR | URE, gas — the Polish regulator, the gas counterpart of sources/ure.py. |
| `gas-uregni` | Utility Regulator (Northern Ireland) | REGULATOR | Utility Regulator, gas — Northern Ireland, the gas counterpart of |
| `gas-urso` | ÚRSO (Úrad pre reguláciu sieťových odvetví) | REGULATOR | ÚRSO, gas — the Slovak regulator, the gas counterpart of sources/urso.py. |
| `gas-vreg` | VREG / Vlaamse Nutsregulator | REGULATOR | VREG / Vlaamse Nutsregulator, gas — Flemish regulator, the gas counterpart |

## US gas (December 2026)

The US gas market has its own monitor, separate from the European one. Its
adapters declare `REGION = "GASUS"` (from `sources/gas_us_common.py`) and
prefix their ids with `gas-us-`. `gas-fedreg`, the first US gas source, moved
to it and keeps its ids.

The filter is the European gas vocabulary plus a US noise list, because a US
docket is mostly case work: one pipeline's certificate, one small utility's
rate filing, an information-collection renewal, a scoping notice, a change in
control, a blanket export authorisation. None of that is a rule, and it is
dropped on the title before anything is fetched.

Access rule, stricter than for the electricity fleet: only sources that
permit automated reading. A site that answers an honest client with a bot
challenge, a 403 or a login, or that disallows it in robots.txt, is not
worked around and is listed below. None of these adapters uses the rendered
browser.

| Key | Institution | Type | What it reads |
|---|---|---|---|
| `gas-fedreg` | US Federal Register (FERC and DOE, natural gas) | REGULATOR | Federal Register API: FERC final and proposed rules that name natural gas (NAESB standards, blanket certificates, LNG plants), FERC gas policy statements and notices of inquiry, DOE notices on gas exports. Text from govinfo.gov. |
| `gas-us-phmsa` | PHMSA | REGULATOR | Federal Register API by agency: gas pipeline and LNG safety rules, proposed rules and advisory bulletins. Hazardous-materials transport, information collections, committee meetings, special permits and single-standard updates dropped. |
| `gas-us-doe` | US DOE (gas import and export authorisations) | REGULATOR | energy.gov table of every DOE gas order issued in the year, with the order PDF: orders on exports to non-free-trade-agreement countries, rehearing orders, policy. Blanket and free-trade-agreement authorisations (granted without review) dropped. Plus newsroom releases that name gas or LNG. |
| `gas-us-naesb` | NAESB, Wholesale Gas Quadrant | MARKET_OPERATOR | naesb.org "What's Hot" and press releases: requests for formal comments on gas standards, ratifications, new versions, reports to FERC (PDF and Word). The standards themselves are behind the member login and are not requested. |
| `gas-us-cftc` | CFTC industry filings, natural gas | REGULATOR | The CFTC's public tables of exchange rule and product filings (NYMEX, ICE Futures U.S., Nodal), gas only: the mirror of `cmdty-cftc-filings`, which leaves gas out. Incentive programmes and natural-gas liquids dropped. Quiet most weeks. |
| `gas-us-rrc` | Railroad Commission of Texas | REGULATOR | The commission's Proposed Rules table: 16 TAC chapter 7 (gas utilities), chapter 8 (pipeline safety) and the gas-supply rules of chapter 3, one candidate at proposal and one at adoption, with the rule PDF. Short page, mostly quiet. |
| `gas-us-cpuc` | California PUC | REGULATOR | The Long-Term Gas Planning Rulemaking page (R.24-09-012): decisions, scoping memos and rulings as dated links to docs.cpuc.ca.gov. Plus news releases that name gas and are not a rate case. |
| `gas-us-cer` | Canada Energy Regulator | REGULATOR | "What's New" list, for the cross-border gas system: tolls and tariffs, gas and LNG export licences, regulations, the regulatory framework, consultations. Statistics, audits, enforcement against one company, electricity and oil pipelines dropped. |

Not covered, and why:

- **FERC news releases and orders on ferc.gov** — every page except
  robots.txt answers a plain client with a Cloudflare challenge (HTTP 403,
  "Just a moment..."). The electricity `ferc` adapter passes it with the
  rendered browser; this monitor does not. What FERC decides at rule level
  still arrives, through the Federal Register (`gas-fedreg`).
- **FERC eLibrary** (elibrary.ferc.gov) — its search answers a plain client,
  but it is the undocumented back end of a web application, and FERC states
  no policy for it (no robots.txt). It was sampled once and not used: over
  six weeks every one of 590 gas issuances was case-level (certificate,
  rate and pre-filing dockets), none in a rulemaking or policy docket. The
  rule-level issuances are the ones the Federal Register carries.
- **EIA** — statistics, not rules.
- **CFTC's own rules** — already read by `cmdty-fedreg` and `cmdty-cftc`
  for the commodities monitor; they are almost never specific to gas.
- **New York PSC** — the gas planning proceeding (case 20-G-0131) and the
  other gas cases live in the DMM case-management application
  (documents.dps.ny.gov), which is session-driven; dps.ny.gov's press
  releases had no rule-level gas item in six pages, only rate cases.
- **Pennsylvania PUC** — puc.pa.gov did not answer at all from a European
  address (connection timeout, like puc.texas.gov; untested from CI), and
  the Pennsylvania Bulletin, the register route, disallows every agent in
  robots.txt.
- **Texas Register** — behind a CAPTCHA since October 2026, as noted for
  `texas-register`; the Railroad Commission's own page is read instead.
- **CPUC docket cards** — the Oracle APEX application is session-driven
  (see "CPUC decisions" above); only the staff-curated rulemaking page is
  read, so a gas rulemaking other than R.24-09-012 needs adding by hand to
  `PROCEEDINGS` in `sources/gas_us_cpuc.py`.
- **CER REGDOCS** — a search application; decisions are picked up when the
  CER announces them.

## Oil, metals and agriculture across Europe (December 2026)

National and UK sources for the three other commodity monitors. Access rule
for all of them: a site that answers an automated reader with a challenge, a
403, or a robots.txt disallow is left alone and listed as not covered; none
of these adapters uses the rendered browser.

Expect quiet runs: outside gas, European commodity rules are mostly made at
EU level, which the first adapters already read. `oil-hr-gov`, `oil-fr-gov`
and `agri-dgenv` found nothing on the day they were written and were
confirmed only on older pages.

Not covered because they refuse automated readers: OPEC, the Council of the
EU, LME, Euronext, the Norwegian Offshore Directorate and ministry, the
Finnish government sites, the German economy and agriculture ministries,
the French economy ministry, Czech SSHR, S&P Global.

| Key | Institution | Type | Monitor | Summary |
|---|---|---|---|---|
| `agri-ble` | BLE (Bundesanstalt für Landwirtschaft und Ernährung) | REGULATOR | AGRI | BLE — Bundesanstalt für Landwirtschaft und Ernährung (Germany). |
| `agri-blw` | BLW (Swiss Federal Office for Agriculture) | REGULATOR | AGRI | BLW — Bundesamt für Landwirtschaft (Swiss Federal Office for Agriculture). |
| `agri-defra` | UK Defra | GOVERNMENT | AGRI | UK Defra — Department for Environment, Food and Rural Affairs: farm |
| `agri-dgenv` | European Commission (DG ENV) | REGULATOR | AGRI | European Commission DG ENV — the EU deforestation regulation (EUDR). |
| `agri-rpa` | UK Rural Payments Agency | REGULATOR | AGRI | UK Rural Payments Agency — tariff-rate quota notices and import licensing. |
| `agri-tra` | UK Trade Remedies Authority | REGULATOR | AGRI | UK Trade Remedies Authority — duties on biodiesel and farm commodities. |
| `metals-dbt` | UK Department for Business and Trade | GOVERNMENT | METALS | UK Department for Business and Trade — steel measures, trade remedies |
| `metals-dggrow` | European Commission (DG GROW) | REGULATOR | METALS | European Commission DG GROW — critical raw materials, steel and metals. |
| `metals-dmf` | Norwegian Directorate of Mining (DMF) | REGULATOR | METALS | Norwegian Directorate of Mining (Direktoratet for mineralforvaltning, DMF). |
| `metals-fastmarkets` | Fastmarkets (price-reporting agency) | MARKET_OPERATOR | METALS | Fastmarkets — pricing notices for metals and battery raw materials. |
| `metals-lbma` | LBMA (London Bullion Market Association) | MARKET_OPERATOR | METALS | LBMA — London Bullion Market Association: Good Delivery, responsible |
| `metals-lppm` | LPPM (London Platinum and Palladium Market) | MARKET_OPERATOR | METALS | LPPM — London Platinum and Palladium Market: Good Delivery, sponge |
| `metals-mimit` | MIMIT (Italian Ministry of Enterprises and Made in Italy) | GOVERNMENT | METALS | MIMIT — the Italian Ministry of Enterprises and Made in Italy: critical |
| `metals-tra` | UK Trade Remedies Authority | REGULATOR | METALS | UK Trade Remedies Authority — anti-dumping, countervailing and safeguard |
| `metals-ukcbam` | HM Revenue and Customs / HM Treasury (UK CBAM) | GOVERNMENT | METALS | UK carbon border adjustment mechanism — HM Revenue and Customs and |
| `oil-at-gov` | Austrian Federal Ministry of Economy, Energy and Tourism (BMWET), oil | GOVERNMENT | OIL | Austrian Federal Ministry of Economy, Energy and Tourism (BMWET), oil — |
| `oil-desnz` | Department for Energy Security and Net Zero (DESNZ), oil | GOVERNMENT | OIL | UK DESNZ, oil — compulsory oil stocking, downstream fuel resilience, road |
| `oil-dft` | UK Department for Transport (fuel mandates) | GOVERNMENT | OIL | UK Department for Transport — the fuel mandates: Renewable Transport Fuel |
| `oil-energimyndigheten` | Energimyndigheten (Swedish Energy Agency) | REGULATOR | OIL | Energimyndigheten — the Swedish Energy Agency: the reduction obligation |
| `oil-fr-gov` | French Ministry for Energy (DGEC), oil | GOVERNMENT | OIL | French energy ministry (DGEC), oil — public consultations on draft decrees |
| `oil-hr-gov` | Ministry of Economy (Croatia), oil | GOVERNMENT | OIL | Croatian Ministry of Economy, oil — the government's caps on motor-fuel |
| `oil-hu-gov` | Hungarian Ministry of Economy and Energy, oil | GOVERNMENT | OIL | Hungarian Ministry of Economy and Energy, oil — the strategic oil stocks, |
| `oil-nea` | NEa (Dutch Emissions Authority) | REGULATOR | OIL | NEa — the Dutch Emissions Authority: the renewable energy obligation for |
| `oil-nsta` | North Sea Transition Authority (NSTA) | REGULATOR | OIL | North Sea Transition Authority (NSTA) — the UK's upstream oil and gas |
| `oil-pl-gov` | Polish Ministry of Energy, oil | GOVERNMENT | OIL | Polish Ministry of Energy, oil — compulsory fuel stocks, the biofuel |
| `oil-se-gov` | Swedish Government Offices (Energy), oil | GOVERNMENT | OIL | Swedish Government Offices, oil — the reduction obligation on petrol and |
| `oil-si-gov` | Ministry of Infrastructure and Energy (Slovenia), oil | GOVERNMENT | OIL | Slovenian Ministry of Infrastructure and Energy, oil — the regulated |

## Oil, metals and agriculture in the United States (December 2026)

Twelve adapters beside the five that existed (`metals-fedreg`, `agri-fedreg`,
`oil-doe`, `oil-epa-rfs`, `oil-ofac`). Same access rule as above: robots.txt
was read for every host, and a host that answers a challenge or a 403 is
listed below and left alone. None uses the rendered browser.

No two adapters yield the same document. For the Federal Register this is
decided on the document number: each new adapter asks the API which of its
agencies' documents an older adapter already takes and drops them
(`sources/commodities_common_us.py` lists who reads what). Presidential
documents are read once, from the White House feed, days before the Federal
Register prints them; `metals-fedreg` therefore no longer yields them. The
White House and USTR listings are each read by more than one adapter, and
every item is filed under one monitor only (`sector_of`).

Agriculture is bulk commodities only (grains, oilseeds, sugar, dairy, cotton,
livestock, fertiliser, biofuel feedstocks): titles only about wine, spirits,
fruit, vegetables, fish or tobacco are dropped by the new adapters.

| Key | Institution | Type | Monitor | Summary |
|---|---|---|---|---|
| `oil-interior` | US Department of the Interior (BOEM, BLM, ONRR) | REGULATOR | OIL | Federal Register: offshore and onshore lease sales, leasing rules, royalties, rentals, valuation. |
| `oil-phmsa` | US PHMSA | REGULATOR | OIL | Federal Register: rules for hazardous-liquid (crude and products) pipelines. |
| `oil-whitehouse` | The White House | GOVERNMENT | OIL | Presidential actions on oil: sanctions, fuel taxes, reserves, production. |
| `metals-ita` | US International Trade Administration | REGULATOR | METALS | Federal Register: anti-dumping and countervailing duty orders, final determinations and new investigations on metals; casework dropped. |
| `metals-usitc` | US International Trade Commission | REGULATOR | METALS | **Not scheduled.** usitc.gov answers the CI runners with 403 (6 Dec 2026), so the adapter is kept but left out of the workflow; final injury determinations are not covered. |
| `metals-ustr` | US Trade Representative | GOVERNMENT | METALS | Press releases: Section 301 actions, tariff changes, critical-minerals agreements. |
| `metals-whitehouse` | The White House | GOVERNMENT | METALS | Presidential actions: Section 232 proclamations, critical-minerals orders. |
| `agri-fedreg-trade` | US Federal Register (USTR, ITA, USDA offices, Treasury) | REGULATOR | AGRI | Section 301 actions and trade remedies on farm commodities and fertiliser, biofuel feedstock rules, the 45Z clean fuel credit. |
| `agri-rma` | USDA Risk Management Agency | REGULATOR | AGRI | Manager's and Product Management Bulletins: crop-insurance policy changes. |
| `agri-fsa` | USDA Farm Service Agency | REGULATOR | AGRI | National news releases: payment rates, loan rates, new programmes. |
| `agri-ustr` | US Trade Representative | GOVERNMENT | AGRI | Press releases: trade actions and quotas on farm commodities. |
| `agri-whitehouse` | The White House | GOVERNMENT | AGRI | Presidential actions: duties and quotas on beef, dairy, sugar, fertiliser. |

Already covered by the older adapters, so nothing was added: BIS export
controls and Section 232 inclusions, USTR Federal Register notices, the USGS
and Energy critical-minerals lists (`metals-fedreg`); FSA, CCC, AMS, RMA and
FAS rules (`agri-fedreg`); Strategic Petroleum Reserve rules and
announcements (`oil-doe`); renewable fuel volumes (`oil-epa-rfs`).

Not covered, with the reason:

- **commerce.gov** (Commerce Department news): Cloudflare challenge, HTTP 403,
  on every path including robots.txt. Its rules reach us through the Federal
  Register.
- **usda.gov** (department press releases): HTTP 403 "Access Denied" to an
  automated reader. The agency sites (FSA, RMA) are open and are read.
- **bsee.gov** (offshore safety bureau news): HTTP 403.
- **State Department sanctions**: open, but not clean. Its Federal Register
  notices list single designated persons under a generic title, months after
  the action; the oil sanctions rules themselves come from OFAC and the
  White House.
- **USITC Federal Register notices**: no abstract, and titles that do not say
  whether a determination is preliminary, final or a sunset review. Its news
  releases are read instead.
- **EIA**: statistics, not rules.
- Open but left out as too thin for a monitor of rules: the AMS and FAS news
  pages (grants, speciality-crop standards, export sales figures; their rules
  are in the Federal Register), Interior, BLM and BOEM press releases (the
  lease sales they announce are called in the Federal Register), PHMSA's
  newsroom, the BIS and USGS news pages, USITC releases on farm products.
