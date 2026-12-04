# Find young scaling dropshippers via Meta Ad Library

Goal: find 3–10 month old dropshipping stores with 100+ ads (PMF signal), Meta only.

## One command

```
python scripts/find_young_stores.py
python scripts/find_young_stores.py --keywords "snoring solution" "neck pain relief" --top-n 20
```
Outputs `young_stores.json/.csv/.md`. Everything below runs inside that script — no human or agent step in between.

## What the script does

1. **Sweep (active ads, problem keywords, no brand terms)**
   - 12–15 keywords, e.g. `snoring solution`, `neck pain relief`, `posture corrector`, `plantar fasciitis`, `bunion`, `eye bags`, `double chin`, `pet hair remover`, `carpal tunnel`.
   - Per keyword: `python -m meta_ads_collector -q "<kw>" -s active -n 80 -o sweep_parts/<kw>.json`
   - Merge in memory, tag each ad with its keyword. (~14 calls.)

2. **Rank pages by ad count (in-script, `Counter` over `page.id`)**
   - Expected: ~1,100 ads → ~450 pages.
   - Script drops obvious non-stores by name before spending verify calls (pharma, apps, clinics, no-store advertorial shells, known big brands — see `BLACKLIST_SUBSTR`).
   - Keeps top `--top-n` (default 25) pages with ≥ `--min-hits` (default 5) sweep hits.

3. **Verify top candidates (full history, in-script)**
   - Per page: `--page-ids <PID> -s all -n 250`.
   - Record: `total_ads` (= len, 250 = capped so treat as 250+), `oldest_ad` (= min `delivery_start_time` across active+inactive), `likes`, first `id` as sample ad.
   - Checkable URL: `https://www.facebook.com/ads/library/?id=<ad_id>`.

4. **Filter (all must hold)**
   - `total_ads >= 100`
   - `oldest_ad` between 3 and 10 months ago (today 2026-12-04 → first ad in 2026-02 to 2026-09)
   - Real store: take the modal-most `creatives[].link_url` host (the ad's click-through destination, not profile/pic URLs), must be a product store, not pharma/app/clinic.
   - Prefer: low page likes (<25k), 2nd page for same store, recent creative dates.

## Cost / quality notes

- No LLM needed anywhere — ranking, age math, and domain extraction are deterministic. Adding one would cost tokens with zero quality gain, so skipped.
- Do not lower `-n 80` (sweep) or `-n 250` (verify): smaller pulls undercount totals and miss the true oldest ad, which directly degrades the 100+ / age filter. These are the only two call volumes that matter.
- Only real saving without quality loss: blacklist-filter in step 2 before step 3 (saves ~5 wasted page pulls per run), and skip re-pulling pages verified in a prior run.
