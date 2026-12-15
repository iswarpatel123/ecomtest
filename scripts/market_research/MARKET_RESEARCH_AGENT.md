# Agentic Market / Competitor Research Workflow (dropship)

Goal: given a niche (e.g. `earplugs`), produce a report that lists ad angles
(persona x problem/desire), competition + confidence scores, and a swipe file
of winning ads to copy. Generic — not tied to any product.

## Tool map (use in this order, don't skip)

| Purpose | Command |
|---|---|
| 1. Big-brand discovery | `python3 scripts/competitor_pipeline.py --niche "<niche>" --output <niche>_discovery.json` (loops ALL brands; flags low-trust Page ID matches) |
| 2. Full picture: small brands + dropshippers | `python -m meta_ads_collector --query "<niche>" --country US --max-results 100 --enrich --output <niche>_keyword_ads.json` — keyword search, NOT `--page-ids`. Page IDs miss creator/regional/agency pages. |
| 3. Per-brand deep dive | `python -m meta_ads_collector --search-pages "<Brand>"` to list candidates, then `--query "<Brand> <niche>"` to harvest. Only use `--page-ids` as a supplement, never the sole source. |
| 4. General knowledge | `python3 scripts/google-ai-search.py "<question>" --output notes.json` (grounded Gemini) |
| 5. Fallback (Google fails: FB Page IDs, obscure brands) | `python3 scripts/exa-search.py "<question>" --output notes.json` (needs `EXA_API_KEY` in `.env`) |
| 6. Landing pages / SERP URLs | fetch URL tool |

Do NOT invert 1 and 2: `competitor_pipeline` finds big brands only. Meta
keyword search is what finds the long tail and gets the full picture.

## Phase 0 — Confirm demand (10 min)

- Google Trends (5y) + Amazon bestseller rank + TikTok search volume for `<niche>`.
- Abort or flag if declining / single-brand monopoly.

## Phase 1 — Harvest (artifacts: JSON, not prose)

1. Run discovery → `<niche>_discovery.json`.
2. Run keyword harvest → `<niche>_keyword_ads.json` (US + one more GEO, e.g. UK).
3. Optional: per-brand queries for top 5 brands → `<brand>_ads.json`.
4. Merge + dedupe by ad id → `all_ads.json`.
- Stop when: >= 5 brands AND >= 100 unique ads, or 2nd keyword variant adds < 10% new ids.

Known trap: Page ID match may be a reseller/regional page
(e.g. Loop → "Loop Earplugs Philippines"). The pipeline now flags
`low_trust_match`. When flagged, trust the keyword harvest, not the page.

## Phase 1.5 — Dedupe + relevance filter (never feed raw harvests to the agent)

Raw keyword harvests are mostly duplicates + junk (e.g. 50 rows → 11 unique
creatives, 40 rows one product, rest keyword coincidences like gearbox /
SHEIN / DPA filler). Two entry points, same pipeline:

- Existing file: `venv/Scripts/python.exe scripts/filter_ads.py --input <harvest>.csv --niche "<niche>"`
- Single command (query + filter, streams so the raw CSV never hits context):
  `venv/Scripts/python.exe scripts/harvest_filtered.py --query "<niche>" --niche "<niche>" --country US --max-results 500` (default 500, `0` = unlimited — static-only makes this cheap since dupes collapse to the same groups)

Default is static-only (no LLM, no creds needed): drops EMPTY bodies +
DPA/DCO filler, groups duplicates by normalized creative text (keeps
`variant_ids` / `variant_count`). This alone cuts ~95% of tokens
(measured: 159k → 3.3k on noise, 202k → 13k on tinnitus) — the downstream
agent judges relevance itself from the clean reps. Opt-in `--llm` adds an LLM
relevance review (one rep per group per `--batch`, IDs only, never rewritten
copy → KEEP / IRRELEVANT / BRAND_GENERIC / DUPLICATE); needs `.env`:
`OPENAI_BASE_URL` + `OPENAI_API_KEY` + `OPENAI_MODEL`. Use `--llm` only for
giant harvests or weak workflow models.

Only the `keeps` output (`*.filtered.json`) flows into Phase 2.

Agent context rule — CSV is the working view, JSON is the detail store:
work off the slim sidecar CSV (`*.filtered.csv`: id, page, title, body,
format, variants). NEVER read a whole `*.filtered.json` into context.
When you need full detail on one ad (copy, CTA, landing page, image/video
ref), extract just that ad by id with a targeted read, e.g.:

  venv/Scripts/python.exe -c "import json; d=json.load(open('<file>.filtered.json', encoding='utf-8')); k=[x for x in d['keeps'] if x['id']=='<AD_ID>' or '<AD_ID>' in x.get('variant_ids',[])]; print(json.dumps(k[0] if k else {}, indent=2))"

For a compact index first (one line per keep, no bodies):

  venv/Scripts/python.exe -c "import json; d=json.load(open('<file>.filtered.json', encoding='utf-8')); [print(f\"{i}. [{k['id']}] {k['page_name']} | {k.get('display_format','')} | x{k.get('variant_count',1)} | {(k.get('title') or '')[:60]}\") for i,k in enumerate(d['keeps'],1)]"

One extraction per ad you actually brief — list/index first, then pull
only the 2–3 winners you need.

Note: the collector returns ads sorted by total impressions (same as manual
Ad Library search), so the tail of a wide scan is lower-impression ads and —
once relevant inventory runs out — looser keyword matches. Still worth
scanning wide: a 500-scan on noise found ~15 brands the 50-sample missed.

## Phase 2 — Winning filter → `winning_ads.json`

Keep ads matching ALL:

- `isActive == true`
- `days_active >= 30` (from `startDateIso` to `lastSeenActiveAtIso` / today)
- `collationCount > 1` OR same hook re-run across >= 2 ad ids
- landing `linkUrl` still HTTP 200 with ATC button

Sort by `days_active` desc. This is the only input to Phase 3.
EU `--enrich` impressions/spend used as tiebreak when present.

## Phase 3 — Teardown + angle clustering

For each winning ad, extract: hook (first 3s / first line), persona,
pain, desire, format (UGC/studio/unbox), CTA, landing offer/price/guarantee.

Cluster into angles. Angle = one buyer persona + problem/desire that needs
its own hooks/creative to convert (e.g. "side sleepers with snoring partner"
≠ "concert-goers protecting hearing" even for the same earplug).

Output table (one row per angle):

| Angle | Persona | Pain | Desire | Hook pattern | Example ad IDs (fbAdLibraryUrl) | n_ads | Competition 1-5 | Confidence 1-5 + why |
|---|---|---|---|---|---|---|---|---|

Rules: every angle MUST link >= 1 winning ad id. `Competition` = how many
distinct advertisers run this angle. `Confidence` = would this angle be
profitable for a new dropshipper, and why (evidence, not vibes).
Cross-check whitespace angles against Reddit / Amazon reviews / TikTok
comments before scoring high confidence.

## Phase 4 — Report → `report.md`

Required sections:

1. TL;DR verdict: GO / NO-GO + best 2 angles in one paragraph.
2. Angle table (above).
3. Swipe file: ad_id + fbAdLibraryUrl + 1 line on why it works.
4. Landing-page patterns: common price anchors, bundles, guarantees.
5. Risks: saturation, brand moats, compliance.

## Failure handling

- `discover_niche` returns `[]` → fall back to google-ai-search
  "list top DTC brands for <niche>" → exa-search → manual `--brand` runs.
- Keyword harvest < 50 ads → try synonyms (`<niche> + "review" / "buy" / "TikTok"`),
  `--status all`, and per-brand queries.
- Landing URL dead → mark angle `confidence -1`, note in Risks.
