# Earplugs — Agentic Market Research Report

Data: `earplugs_full.json` (8 big brands, 216 pipeline ads) + `earplugs_keyword_us.json` (100 ads)
+ `earplugs_sleep_kw.json` (50 ads) → **328 unique ads, 229 winning (active + 30d+)** → `winning_ads.json`.
No Amazon/Reddit scrapers available — angles below are Meta-ads-evidence only.
Gemini enrichment call failed (500), so offer details come from ad copy + link URLs.

## TL;DR verdict: GO, but avoid the concert angle head-on

The concert/festival high-fidelity angle is the most crowded (5+ distinct advertisers,
heaviest creative volume). The open lanes for a new dropshipper: **tactical electronic
shooting earbuds** (Ravine + whitelisted creator pages dominate, but it's one advertiser
archetype — beat them on price/creative), **sensory-sensitivity (Flare Calmer-style)**,
and **moto wind-noise**. Sleep is big but Loop owns the mindshare.

## Angle table

| Angle | Persona | Pain | Desire | Hook pattern | Example ad IDs | n_ads | Competition /5 | Confidence /5 + why |
|---|---|---|---|---|---|---|---|---|
| Concert/festival high-fidelity | 18-35 gig-goers, ravers | ringing ears, muffled foam plugs | hear music clearly, protect hearing | "minus the ringing", "mute the noise not the music", social proof counts | 1851263102564269 (Eargasm), 4639843856295938 (Hears, Buy2Get1), 953241185724333 (EarPeace x NPR) | ~80 | 5 — Eargasm(18), Hears(25), EarPeace(30), Loop(29), Alpine | 2 — proven demand but you compete with Loop/Hears creative budgets and 4.9-star social proof. Only enter with a distinct sub-persona (e.g. DJs: 2285295125535694 "The mix stays. The damage doesn't"). |
| DJ/pro | working DJs | plugs ruin the mix | flat attenuation, hear booth accurately | job-pain, damage stacking nightly | 2285295125535694 (Hears) | ~3 | 2 — only Hears seen | 4 — narrow but underserved; same product, new hooks. Cheap to test. |
| Sleep/snoring | light sleepers, partners of snorers | snoring, neighbors, side-sleeper discomfort | deep sleep, comfort all night | partner-pain ("Love your partner, not the snoring"), side-sleeper fit | Loop Dream pipeline ads; 1176546208285739 (Raycon Sleep Earbuds) | ~25 | 4 — Loop dominates mindshare, Raycon (sleep earbuds), Snorno ring adjacent | 3 — huge demand, but Loop Dream owns the angle; win via price or sleep-earbud form factor (Raycon validates electronics-in-bed). |
| Shooting/tactical electronic | US shooters, hunters | earmuffs bulky, foam blocks awareness | amplify surroundings, auto-block gunshot (31dB), BT | "best shooters use ears as much as eyes", 4X amplification, whitelisted creator reviews | 1566700985196013, 3730107143807580 (TryRavine, 36 ads) + Tracker Dan (16), Bridget/Ryan Mitchell, NRA Instructor Mike whitelisted pages | ~60 | 3 — Ravine is the only DTC brand but runs ~60 creatives incl. creator whitelist | 4 — biggest whitelisted-creator operation in the niche; validates angle hard. Compete on price or out-creative them; many winning hooks to swipe. |
| Moto wind-noise | motorcycle riders | wind roar, fatigue, ringing after rides | cut wind, hear comms/music | "nobody thinks about protection until ringing starts" | 1991818688818735 (EarPeace MOTO PRO); arteviveearplugs.com BT moto earbuds | ~5 | 2 — EarPeace + 1 dropshipper (ArteVive) | 4 — clear persona, distinct creative (bike footage), low competition. |
| Sensory sensitivity / neurodivergent + kids | misophonia/ADHD/autism adults, parents | everyday noise = stress, kids overwhelmed | calmer nervous system, still hear voices | "reduces sensitivities WITHOUT reducing volume" (not earplugs — reframed) | 1618901006405528, 1110812098098206 (Flare Calmer/Kids, ~25 ads 38d+) | ~25 | 2 — Flare owns it | 4 — best reframing in the niche (not protection: regulation). Kids sub-angle nearly empty. |
| Work/focus + custom-moldable | students, office, industrial | one-size doesn't fit, foam waste | perfect fit, reusable | "mold it yourself at home", custom fit | 1065794364904649 (Decibullz, 772d!) | ~5 | 2 | 3 — 772-day runtime = evergreen, but smaller volume; good bundle angle. |

## Swipe file (why each works)

- `1851263102564269` Eargasm — "Turn Down the Volume, Not the Music…case you'll actually want to pull out at the show." Reframe: accessory, not PPE.
- `4639843856295938` Hears — "Buy 2 Get 1 FREE…200,000 ravers already switched…100 days risk-free." Offer + proof stack.
- `2285295125535694` Hears DJ — only creative speaking to working DJs' objection (muffled mix). Swipe the sub-persona strategy.
- `3730107143807580` Ravine — spec-stacking (4X amp, 31dB, 40h battery) + "Designed in Wisconsin" anti-China framing. Note whitelisted delivery via creator pages.
- `1991818688818735` EarPeace Moto — consequence hook ("until the ringing starts") + pack framing (MOTO PRO Pack).
- Flare `1618901006405528` — single-sentence mechanism doing all work ("without reducing volume"). Best copy efficiency in dataset.
- `1065794364904649` Decibullz — 772 days active; custom-mold demo is the creative.

## Landing-page patterns

- PDP-first: tryravine.com/pages/pdp-eb-v1, snorno.com/products/ring, earpeace.com/products/earpeace-x-npr — ad → product page, not homepage.
- Offer stack seen in copy: fixed price ($47 Snorno), bundle (Buy2Get1 Hears), 60–100-day guarantees, collab editions (EarPeace x NPR/Tiny Desk = trust borrowing).
- Whitelisting: Ravine runs identical PDP links through creator-named pages (Tracker Dan, Randy's Gear Reviews) — take this as standard practice, not anomaly.
- GEO: Alpine runs Dutch-language custom-fit funnel ("fitting-specialisten komen naar je toe") — services angle absent in US.

## Amazon price-ladder (new: `scripts/amazon_scrape.py` + amzpy)

- `amz_sleep_earplugs.json` (48 products): median **$17.99** (range $3.57–$279). Loop owns the top: Loop Dream $49.95, Loop Switch 2 $59.95 (most-reviewed, 59 ratings), 9/48 titles mention Loop.
- `amz_concert_earplugs.json` (48 products): median **$19.99**. Same Loop ceiling ($44.95–59.95), but a clear dropshipper floor at **$9.99–15.99** (Hearprotek, Reure, 2-pair bundles) undercutting Eargasm ($43.95) and Vibes ($36.95).
- Takeaway: the price umbrella is wide — premium Loop/Eargasm listings at $35–60 with a validated $10–16 fighter tier underneath. A new entrant can price at $19.99–24.99 (between floor and Loop) with bundle framing.
- Tool note: amzpy search works via `scripts/amazon_scrape.py` (retry-on-empty wrapper); detail route verified live — Loop Experience 2 (B0D4DFQTMJ, 4.4★) and Eargasm (B019M576XW, $43.95, 4.4★). Review *text* confirmed unfetchable with all free options: Amazon serves a sign-in wall (HTTP 200 titled "Sign in", 0 review divs) on review URLs even with curl_cffi TLS impersonation; mrlong's Woot AJAX endpoint is dead (`Not Found` on all ASINs); `scrape-amazon` has unbounded `while True` retry loops that hang on the wall (new `scripts/amazon_reviews.py` is a bounded page-1-only rewrite that fails cleanly with BLOCKED instead of hanging). Only an authenticated session or paid API (2scraper with login, Sorftime MCP) can get review text.

## Reddit VOC (new: `scripts/reddit_scrape.py`, blocked on creds)

- PRAW 8.0.3 installed; script searches r/sleep, r/tinnitus, r/misophonia, r/autism, r/ADHD, r/concerts, r/motorcycles, r/Hunting + keyword filter, saves threads + top comments to JSON.
- **Needs your Reddit app creds**: `REDDIT_CLIENT_ID` + `REDDIT_CLIENT_SECRET` in `.env` (script-type app at reddit.com/prefs/apps). Fails cleanly with instructions until set.

## Risks / gaps

- Concert angle is red-ocean; entering without sub-persona or price edge will bleed.
- 30d+ proxy ≠ profit proof: no spend/impression data (no `--enrich` run — EU transparency fields empty on US pulls). Treat Confidence as directional.
- No Amazon review-mining or Reddit voice-of-customer (no scrapers) — angle language is advertiser-side only; validate hooks against TikTok comments before producing.
- Stale tail: oldest winners (Flare page-like ads 1110d, EarPeace NPR 1327d) are evergreen/brand ads, not necessarily scalable DR creatives — weighted analysis toward 30–90d winners instead.
- Compliance: shooting-earbud amplification claims (4X, 31dB instant) and snoring/apnea claims (Snorno) attract FTC/FDA attention — mirror carefully.
