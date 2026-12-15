# Young scaling brands on Meta — implementation state

Handoff doc. `docs/ecom-testing-1.txt` is the business playbook; this file is what
the code actually does today, what we learned, and what is next.

Two stages, deliberately:

```
scripts/young_stores/find_young_stores.py   discovery   wide net, many keywords, 4 mechanical drops
        ↓ candidate_pool.json
scripts/young_stores/rank_candidates.py     ranking     relative "is it scaling", tiers T1-T3
        ↓ ranked_candidates.csv
stage 3 (not built)                         evidence    store/AOV/market/compliance/economics
```

Philosophy: **false positives are cheap, false negatives are invisible.** Stages 1
and 2 must never throw away a brand that might be scaling; the narrowing belongs to
stage 3, where a human can see the store, the price and the market.

Repo layout (scripts grouped by source):

```
scripts/young_stores/   this pipeline (finder + ranker)
scripts/market_research/ dropship agent research: competitor_pipeline, filter_ads, harvest_filtered, analyze_winners
scripts/amazon/         amazon_reviews, amazon_scrape, mrlong scraper
scripts/reddit/         reddit_scrape
scripts/ads/            ad creative templates + renderer
scripts/*.py            generic research helpers: google-ai-search,
                        google-research, exa-search
config/scoring.json     ranking weights and cutoffs
```

---

## 1. Discovery — `scripts/young_stores/find_young_stores.py`

```
venv/bin/python scripts/young_stores/find_young_stores.py --keywords "snoring solution" "neck pain relief"
venv/bin/python scripts/young_stores/find_young_stores.py --keywords-file niches.txt --top-n 40
venv/bin/python scripts/young_stores/find_young_stores.py --keywords-file niches.txt --refresh
```

| flag | default | note |
|---|---|---|
| `--keywords` / `--keywords-file` | built-in 14 pain keywords | looped and merged; hits summed per page |
| `--sweep-n` | 100 | active ads pulled per keyword |
| `--min-hits` | 2 | wide on purpose |
| `--top-n` | 40 | max pages to deep-pull (the cost knob) |
| `--verify-n` | 300 | all-status ads per page; capped pulls are labelled |
| `--country` | US | pass-through to the collector |
| `--min-active` | 1 | only pages with *zero* live ads are dropped |
| `--min-age-days` / `--max-age-mo` | 21 / 36 | the only age rules, both parameters |
| `--cache-days` / `--refresh` | 7 / off | sweeps and page pulls are reused |
| `--no-launch-probe` | off | skips the extra launch-velocity call |
| `--out` | `candidate_pool` | writes `.json`, `.csv`, `.md`, `_rejected.csv` |

### The only four drops

| reason | what it drops | why it is safe |
|---|---|---|
| `no_destination` | ads with no click-through URL | nothing to inspect |
| `marketplace_or_app` | app stores, Amazon (incl. `amzn.to`), eBay/Etsy/TikTok/Walmart, link-in-bio, social | not an independent store |
| `no_active_ads` | zero live ads | not running ads |
| `too_new` / `too_old` | outside 21 days – 36 months | the job is *young* brands |

Everything else is kept. Ad volume, category, brand name, advertorial shape and
supplements are **columns on the row**, never drops.

### Measured signals (per page, written to the pool)

- `active_ads`, `rows_fetched`, `capped` (true = every count is a floor)
- `oldest_observed_ad`, `age_months` — oldest ad in the *returned* sample
- `launch_30d` — ads started in the last 30 days, from a **dedicated probe**
  (`--start-date <30d>`, n=300), not inferred from an impressions-sorted pull
  (`launch_30d_capped` when the probe itself hits 300)
- `median_active_age_days`, `max_active_age_days` — freshness and durability
- `distinct_concepts` (unique creative bodies), `max_collation`, `sum_collation`
- `dest_type`, `shop_like`, `dest_host`, `store_link`, `categories`, `likes`,
  `hero_ad_id`, `sample_text`, `keyword_hits`, `keywords`

### `dest_type` — evidence, never a filter

Computed over **all** click-through URLs (not just the modal host), because link
wrappers hide the real destination (`walmart.com/ip/…` behind `ampd.to`):

| type | recognised by | real example |
|---|---|---|
| `own_store` | ≥30% PDP/collection paths | `sorviq.com/products/…` |
| `advertorial` | "advertorial"/"sponsored" in the URL | `lunaandskin.com/pages/advertorial-page-oct-22-…` |
| `listicle` | editorial path on the brand domain | `mybestselfs.com/5-best-shampoos-for-women-with-hair-loss/` |
| `lander` | ≥30% links on an `lp.` subdomain | `lp.naildecaygone.com` |
| `marketplace` / `app_store` / `social` / `link_in_bio` | ≥30% share of links to that platform | `walmart.com/ip/…` |
| `none` / `unknown` | no links / unrecognised custom path | `naildecay.com/ne/nail-exodus` |

`BLOCKED_DOMAINS` is derived from the same platform sets (`APP | MARKET | BIO |
SOCIAL`), so the drop rule and the classifier cannot drift apart.

Advertorials, listicles and landers are **kept and never penalised**: a listicle
funnel with 200 ads is evidence of a working cold-traffic offer and shows the angle
being bought. The type is recorded so stage 3 can resolve the true PDP (one click
further) instead of copying the shell.

### Caching and layout

```
finder_parts/sweeps/<keyword>_<date>.json     one per keyword per day
finder_parts/pages/<page_id>.json             all-status pull
finder_parts/pages/<page_id>_launch30.json    launch probe
candidate_pool.{json,csv,md}                  the pool
candidate_pool_rejected.csv                   drops + reason (audit false negatives)
```

Repeat runs and new keywords accumulate into the same pool for `--cache-days`.
Every collector call deletes the target file first and checks the return code, so a
stale JSON can never be read as fresh data.

---

## 2. Ranking — `scripts/young_stores/rank_candidates.py`

```
venv/bin/python scripts/young_stores/rank_candidates.py --pool candidate_pool.json
venv/bin/python scripts/young_stores/rank_candidates.py --outcomes decisions.csv --apply
venv/bin/python scripts/young_stores/rank_candidates.py --dir "finder_parts/pages/*.json"   # offline (verify_parts removed)
```

All signals are **percentiles inside the current pool**, so a 30-ad brand and a
3,000-ad brand are measured on the same scale and no absolute ceiling exists.

| weight | signal (`config/scoring.json`) | meaning |
|---|---|---|
| 25 | `launch` ads in last 30d | the actual scaling signal |
| 20 | `active` live ads | volume; capped pulls boosted 15% |
| 15 | `durability` oldest still-active ad | a winner that keeps paying |
| 10 | `youth` | soft preference only — old brands are ranked, not removed |
| 10 | `refresh` launches / active | churn rate; AI-era brands run hot |
| 10 | `collation` max collation_count | one concept duplicated widely = real spend |
| 10 | `concepts` distinct bodies | breadth of testing |

Penalties are soft and configurable; today only `supplement_claims` (5). Advertorial
and listicle destinations are not penalised.

**Profiles** describe *how* a brand scales instead of forcing one shape:
`volume_churner` (≥60 launches/30d) · `active_tester` (≥15) · `focused_scaler`
(few launches, high collation) · `steady` · `plateaued` (no launches + only old
active ads — parked, never deleted). A **missing** launch probe reads `steady`:
unknown velocity must never park a brand.

**Tiers**: T1 top 20% by composite, T2 next 30%, T3 the rest. Cutoffs and weights
live in `config/scoring.json`; nothing is hardcoded in the ranking logic.

**Calibration** is the point of `--outcomes decisions.csv` (columns `match,outcome`;
`match` = store domain or page id). It compares feature means for winners vs losers
and, with `--apply`, rewrites the weights. The filter is meant to be retuned from
real test results, not trusted as fixed.

---

## 3. What was removed and why (do not reintroduce)

| removed | why |
|---|---|
| `total_ads >= 100` and the 150–400 active band | measured the wrong quantity and capped the net; a 250-row cap also made 250 and 5,000 indistinguishable |
| upper ad-count limit | brands churn hundreds of ads a week; volume is not disqualifying |
| `page_categories` consensus filter | ad-level self-declaration, noisy (CALLIXE "Medical Service" 40%, PurePath "Pet Supplies" 89%); dropped **Bright Legs**, a real 159-active-ad brand |
| brand-name blacklist | stale by design; its cases are covered by the destination rules |
| advertorial / listicle penalty | they are evidence of a working funnel, not noise |
| `shop_like` as a gate (`/shop` regex) | crude, modal-host only, mis-scored landers and listicles — now `dest_type`, recorded only |
| `myshopify.com` block | `registrable("brand.myshopify.com")` = `myshopify.com`, so it dropped every brand on a default Shopify subdomain — common in the first months we hunt |
| stale-output reads in the collector wrapper | a failed call could parse last run's JSON as fresh results |
| `sweep_wide.py`, `verify_pages.py` | superseded by the finder's per-page cache; `verify_pages` had already drifted back to v1 filters |

---

## 4. Learnings (measured, not assumed)

- **Discovery yield is the bottleneck, not the filter.** 8 keywords, 761 swept ads →
  308 pages → only **18 pages had ≥2 keyword hits** → 18 deep pulls → 17 kept, 1
  rejected. The sweep is impressions-sorted, so a page only re-appears if it dominates
  impressions. Filtering harder would not have helped; sweeping differently will.
- **The strict gate agreed with manual review, then we widened anyway.** On the 25
  saved pulls a fixed-gate version produced 2 PASS (PurePath, CALLIXE) and correctly
  rejected Honex, Pocket FM, Happy Head — but it also hid every high-volume churner
  and it dropped Bright Legs. Both signals are useful; only one belongs in stage 2.
- **Old ≠ bad.** The top of the ranking is topped by a 31.7-month brand (Botanique
  Paris) and an 18-month one (Luna&Skin) because both launch 150+ ads/30d. Age is a
  soft weight (10/100) on purpose; if old brands keep dominating, raise the weight in
  config rather than adding a date gate.
- **Launch probe censoring distorts the top.** With the probe at n=150, nine brands
  tied at exactly 150. The ceiling is now 300; cached rows keep the old value — re-run
  with `--refresh` to de-censor.
- **Marketplace noise is real and cheap to see.** Doctor Butler's looked like
  `ampd.to` (a link wrapper) while its traffic goes to Walmart. Share-of-links over
  all URLs fixes it; modal-host logic does not.
- **Niches differ wildly in fit.** `bladder leaks` returned only medical-device
  advertisers (Boston Scientific, Medtronic, Always Discreet) — 0 passable candidates.
  `tooth whitening` returned a volume churner with 8 distinct concepts across 219
  active ads (DCO spam, not 8 tested angles). Cheap to learn, so sweep broadly.
- **Niches already swept** (don't repeat blindly): back pain, bunion, carpal tunnel,
  double chin, eye bags, hair loss, jaw pain, knee pain, magnesium spray, neck pain,
  pet hair, plantar fasciitis, posture, sciatica, sleep earplugs, snoring, stretch
  marks, tooth whitening, bladder leaks, toenail fungus, skin tag remover, led face
  mask, red light therapy, varicose veins, hemorrhoid treatment, foot massager,
  thinning hair women.

---

## 5. Known limitations

- `active_ads`, `rows_fetched`, `distinct_concepts` and `age_months` are **floors**
  on capped pulls (`capped=true`).
- `oldest_observed_ad` is the oldest ad in the returned sample, not the brand's first
  ad ever — an old brand can look younger than it is.
- `launch_30d` counts ads started in a 30-day window; a brand that paused and restarted
  looks identical to one that has been launching steadily.
- One snapshot cannot separate "scaling" from "surviving". Biggest blind spot, and the
  reason for the snapshot ledger below.
- `dest_type` is majority-share over sampled ads; a brand splitting traffic between its
  store and an advertorial reads as whichever dominates, and custom lander paths stay
  `unknown`.
- Timing/cost: ~2–2.5 min per deep-pulled candidate (all-status pull + launch probe).
  `--top-n 40` ≈ 80 calls ≈ 1.5–2 hours.

---

## 6. Future work, in priority order

1. **Relevancy-sorted second pass (next).** The collector supports
   `--sort-by {relevancy,impressions}`; the finder currently uses the default
   impressions order only. Run each keyword twice and merge: the relevancy order
   surfaces different pages for the same budget. Expected effect: the ≥2-hit page
   count rises well above 18/308, so the same `--top-n` budget yields a bigger pool.
   Implementation: add `--sort-by both|impressions|relevancy` to the finder, key the
   sweep cache by sort order, dedupe ads by id when merging. Cheaper fallback:
   `--min-hits 1` with an explicit `--max-pages` budget.
2. **De-censor the launch probe** on already-cached rows (`--refresh`), then check
   whether the T1 order changes.
3. **Snapshot ledger.** Weekly pull of the shortlist into `snapshots/<date>/pages/`,
   then rank on deltas: active growth, launches vs kills, survival of previously
   observed winners. The only way to know a brand is *scaling*, not just alive.
4. **Product × country unit of analysis.** Resolve the hero PDP from the PDP share,
   then sweep `-c GB/CA/AU/NL` for the same keyword to measure whether the launch
   market is already served. A page can be a good lead while every product on it is a
   bad test.
5. **Stage-3 evidence gates** (the ones that actually decide spend):
   Shopify `/products.json` for AOV, bundles and product age · Wayback CDX / RDAP for
   domain age · Google Ads Transparency by canonical domain for cross-channel proof
   and target-market competitors · Amazon same-product price ceiling · claims and
   compliance screen · supplier availability and landed cost vs target CPA.
6. **Outcome calibration loop.** Log `match,outcome` for every brand actually tested
   and run `--outcomes … --apply`; track T1 precision, not candidate count.
7. **Resolve `dest_type: unknown`** by following one redirect level for top-N only,
   and resolve advertorial → real store domain the same way.

---

## 7. Other scripts

| path | status |
|---|---|
| `scripts/amazon/*` | stage-3 evidence: reviews, pricing, persona language. Not wired into the pipeline yet. |
| `scripts/reddit/reddit_scrape.py` | stage-3 evidence: customer language / persona mining. |
| `scripts/market_research/competitor_pipeline.py` | stage-3 brand discovery via a third-party API. **Has a hardcoded session cookie — move it to `.env` before use.** |
| `scripts/google-ai-search.py`, `scripts/exa-search.py`, `scripts/google-research.py` | generic grounded research helpers. |
| `scripts/market_research/filter_ads.py`, `scripts/market_research/harvest_filtered.py` | dedupe/denoise for raw keyword harvests (see `MARKET_RESEARCH_AGENT.md`). |
| `scripts/ads/*` | creative rendering; unrelated to discovery. |

`sweep_wide.json` and the other raw pulls are **not tracked** any
more (see `.gitignore`); they remain on disk as offline fixtures for the ranker's
`--dir` mode. Note that `verify_parts/` was removed as it was only a default
fallback folder; any directory with compatible JSON files can be used with
`--dir` instead.

---

## 8. Quick start for a fresh thread

```
# 1. discovery (add keywords; cache makes repeats cheap)
venv/bin/python scripts/young_stores/find_young_stores.py \
    --keywords-file niches.txt --top-n 40 --out candidate_pool

# 2. ranking
venv/bin/python scripts/young_stores/rank_candidates.py \
    --pool candidate_pool.json --out ranked_candidates

# 3. what did it drop, and why
cat candidate_pool_rejected.csv

# 4. learn from tests already run
venv/bin/python scripts/young_stores/rank_candidates.py \
    --pool candidate_pool.json --outcomes decisions.csv --apply
```

Before changing weights or rules, read section 4 and check whether the change fixes a
measured problem rather than an imagined one.
