#!/usr/bin/env python3
"""Wide-net discovery: young brands spending on Meta, any ad volume.

Stage 1 of the pipeline. Its only job is to REMOVE pages that categorically are
not a young brand running ads: no click-through destination, destination is an
app store / marketplace / link-in-bio, zero live ads, or outside the age window.
Everything else goes into the pool with raw metrics and stays there; judgement
calls are reported as row flags, never as drops.

Usage:
    python scripts/young_stores/find_young_stores.py --keywords "snoring solution" "neck pain relief"
    python scripts/young_stores/find_young_stores.py --keywords-file niches.txt --top-n 40
    python scripts/young_stores/find_young_stores.py --keywords-file niches.txt --refresh --country US

Design rules:
  - Many keywords, looped and merged. Hits are summed per page across keywords.
  - min-hits defaults to 2 (wide net). Ad volume is NOT a filter here; it only
    feeds the relative "is it scaling" ranking downstream (rank_candidates.py).
  - Launch velocity is probed directly (--start-date probe) instead of inferred
    from an impressions-sorted sample, so a brand churning 300 ads/week is
    measured correctly even when its newest ads have few impressions.
  - Cached page pulls are reused for --cache-days so repeat runs are cheap and
    the pool accumulates instead of being rebuilt.
  - Output fields are floors when capped: capped=true means ">= this value".

Outputs: <out>.json / .csv / .md (the pool) plus <out>_rejected.csv, plus
finder_parts/ caches.
"""
import argparse
import csv
import json
import re
import subprocess
import sys
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_KEYWORDS = [
    "snoring solution", "neck pain relief", "posture corrector", "plantar fasciitis",
    "knee pain relief", "eye bags", "double chin", "pet hair remover", "carpal tunnel",
    "hair loss solution", "jaw pain", "sciatica relief", "stretch marks", "bunion",
]

# --- Filter policy: stage 1 removes ONLY things that are categorically not a
# young brand running ads. Every rule here is mechanical (no heuristics about
# what the brand *says* it is). Anything judgemental is reported as a flag on
# the row and left for the ranking / stage-3 stages to weigh.
#   1. no_destination      - no click-through URL at all
#   2. marketplace_or_app  - destination is an app store / marketplace / link-in-bio
#   3. no_active_ads       - zero ads currently live
#   4. too_new / too_old   - outside the age window (a parameter, not a guess)
# Removed on purpose: page_categories consensus filter, brand name blacklist,
# advertorial/listicle penalties, and the myshopify.com block (it killed every
# brand on a default Shopify subdomain).
APP_HOSTS = {"apple.com", "google.com"}          # apps.apple.com, play.google.com
MARKET_HOSTS = {"amazon.com", "amazon.co.uk", "amazon.ca", "amazon.com.au", "amzn.com",
                "amzn.to", "a.co", "ebay.com", "ebay.co.uk", "etsy.com", "walmart.com",
                "target.com", "aliexpress.com", "temu.com", "shein.com", "wish.com",
                "tiktok.com"}
BIO_HOSTS = {"linktr.ee", "beacons.ai", "stan.store", "bit.ly", "tinyurl.com",
             "kck.st", "kickstarter.com"}
SOCIAL_HOSTS = {"instagram.com", "facebook.com", "youtube.com", "pinterest.com", "threads.net"}
# one source of truth: the drop rule and the classifier can no longer drift apart
BLOCKED_DOMAINS = APP_HOSTS | MARKET_HOSTS | BIO_HOSTS | SOCIAL_HOSTS | {"shopify.com"}
URL_RE = re.compile(r"https?://([^\s'\"/]+)")


def registrable(host):
    h = (host or "").lower().strip(".")
    if h.startswith("www."):
        h = h[4:]
    p = h.split(".")
    if len(p) >= 3 and p[-2] in {"co", "com", "net", "org", "gov", "ac", "or", "ne"}:
        return ".".join(p[-3:])
    return ".".join(p[-2:])


def run_cmd(args, timeout, out_path):
    """Run the collector; never read a stale file."""
    time.sleep(3)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if out_path.exists():
        out_path.unlink()
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return None, "timeout"
    if p.returncode != 0 or not out_path.exists():
        return None, (p.stderr or f"rc={p.returncode}").strip()[-160:]
    try:
        d = json.loads(out_path.read_text(encoding="utf-8"))
    except Exception as e:
        return None, f"bad json: {e}"
    ads = d if isinstance(d, list) else (d.get("ads") or d.get("results") or [])
    return ads or [], None


# Destination classification is EVIDENCE, not a filter. Advertorials, listicles and
# content funnels are kept: they are how many young brands profitably buy cold
# traffic, and they show the winning angle. The classifier exists so the real store
# can be resolved later (an advertorial's true store is one click further).
# subdomain hints only - a "shop." host is usually the real storefront, so it is
# classified by its URL paths, not by its name
ADVERTORIAL_HOSTS = ("article.", "blog.", "info.", "offers.", "review.", "reviews.", "news.")

PDP_RE = re.compile(r"/(products?|collections?|product-category|shop|store|p|dp|item|buy)(/|$)", re.I)
EDITORIAL_RE = re.compile(r"/(pages?|blog|article|articles|news|reviews?|learn|guide|advice"
                          r"|resources|lp)(/|$)"
                          r"|(^|[-/])(best|top-?\d+|\d+-best|why-|vs-|how-to|reasons)([-/]|$)", re.I)
ADVERTORIAL_HINT = re.compile(r"advertorial|listicle|sponsored", re.I)


def url_host(u):
    m = URL_RE.search(u or "")
    return m.group(1).lower() if m else ""


def dest_hosts(ads):
    c = Counter()
    for a in ads:
        for cr in a.get("creatives") or []:
            h = url_host(cr.get("link_url") or "")
            if h:
                c[h] += 1
    return c


def classify_destination(ads):
    """Return (dest_type, shop_like). Descriptive evidence - never a filter.

    own_store     - click-throughs land on PDP/collection paths
    advertorial   - lander with "advertorial"/"sponsored" in the URL
    listicle      - editorial URL on the brand domain (e.g. /5-best-...)
    lander        - dedicated lp.<domain> / single lander page
    marketplace | app_store | social | link_in_bio | none | unknown
    """
    urls = [c.get("link_url") or "" for a in ads for c in (a.get("creatives") or [])]
    urls = [u for u in urls if u and url_host(u)]
    if not urls:
        return "none", False
    regs = Counter(registrable(url_host(u)) for u in urls)
    total = len(urls)

    # platform destinations win by share, not by whichever host happens to be modal
    for label, hosts in (("app_store", APP_HOSTS), ("marketplace", MARKET_HOSTS),
                         ("link_in_bio", BIO_HOSTS), ("social", SOCIAL_HOSTS)):
        share = sum(c for r, c in regs.items() if r in hosts) / total
        if share >= 0.30:
            return label, False

    if sum(1 for u in urls if url_host(u).startswith("lp.")) / total >= 0.30:
        return "lander", False

    pdp = sum(1 for u in urls if PDP_RE.search(u)) / total
    editor = sum(1 for u in urls if EDITORIAL_RE.search(u)) / total
    if any(ADVERTORIAL_HINT.search(u) for u in urls[:50]):
        return "advertorial", pdp >= 0.3
    if pdp >= 0.30:
        return "own_store", True
    if editor >= 0.30:
        return "listicle", False
    return "unknown", pdp >= 0.30


def consensus_cats(ads, thresh=0.5):
    """Category a page carries on most of its ads (informational column only)."""
    votes = Counter()
    for a in ads:
        for c in a.get("page_categories") or []:
            votes[(c.get("name") if isinstance(c, dict) else str(c)).strip().lower()] += 1
    n = len(ads) or 1
    return {k for k, v in votes.items() if v / n >= thresh}


def page_metrics(ads, launch_30d, now):
    n = len(ads)
    starts = [datetime.fromisoformat(a["delivery_start_time"]) for a in ads
              if a.get("delivery_start_time")]
    oldest = min(starts) if starts else None
    active_ads = [a for a in ads if a.get("is_active")]
    active_starts = [datetime.fromisoformat(a["delivery_start_time"])
                     for a in active_ads if a.get("delivery_start_time")]
    days_since = sorted((now - s).days for s in active_starts)
    median_active_age = days_since[len(days_since) // 2] if days_since else None
    concepts = len({(re.sub(r"[^a-z0-9 ]+", " ", (c.get("body") or "").lower())[:70]).strip()
                    for a in ads for c in (a.get("creatives") or [])} - {""})
    colls = [a.get("collation_count") or 1 for a in ads]
    hosts = dest_hosts(ads)
    cats = consensus_cats(ads)
    dest_type, is_shop = classify_destination(ads)
    likes = next(((a.get("page") or {}).get("likes") for a in ads
                  if (a.get("page") or {}).get("likes")), None)
    hero = min(active_ads, key=lambda a: a["delivery_start_time"]) if active_starts else None
    return dict(
        dest_type=dest_type,
        shop_like=is_shop,
        rows_fetched=n,
        active_ads=len(active_ads),
        capped=n >= 240,
        oldest_observed_ad=oldest.date().isoformat() if oldest else "",
        age_months=round((now - oldest).days / 30.44, 1) if oldest else "",
        launch_30d=launch_30d,
        median_active_age_days=median_active_age,
        max_active_age_days=max(days_since) if days_since else None,
        distinct_concepts=concepts,
        max_collation=max(colls) if colls else 1,
        sum_collation=sum(colls),
        likes=likes,
        categories=",".join(sorted(cats))[:80],
        dest_host=hosts.most_common(1)[0][0] if hosts else "",
        store_link=f"https://{hosts.most_common(1)[0][0]}" if hosts else "",
        hero_ad_id=(hero or {}).get("id", ""),
        sample_text=(((hero or {}).get("creatives") or [{}])[0].get("body") or "")[:200].replace("\n", " "),
    )


def not_us_reason(m, ads, min_age_mo, max_age_mo, min_active):
    """"Categorically not a young brand running ads." Empty string = keep it.

    Only mechanical rules. No category/name guessing - those come back as
    row flags for ranking and stage 3 to judge.
    """
    if not m["dest_host"]:
        return "no_destination"
    if registrable(m["dest_host"]) in BLOCKED_DOMAINS:
        return "marketplace_or_app"
    if m["active_ads"] < max(min_active, 1):
        return "no_active_ads"
    if m["age_months"] == "":
        return "no_start_date"
    if m["age_months"] * 30.44 < min_age_days:
        return "too_new"
    if m["age_months"] > max_age_mo:
        return "too_old"
    return ""


def main():
    ap = argparse.ArgumentParser(description="Wide-net young-store discovery (many keywords, no ad cap)")
    ap.add_argument("--keywords", nargs="+", help="Keywords to sweep")
    ap.add_argument("--keywords-file", help="File with one keyword per line (# comments ok)")
    ap.add_argument("--sweep-n", type=int, default=100, help="Active ads pulled per keyword (default 100)")
    ap.add_argument("--top-n", type=int, default=40, help="Max pages to deep-pull (default 40)")
    ap.add_argument("--min-hits", type=int, default=2, help="Min keyword hits for a page (default 2 = wide)")
    ap.add_argument("--verify-n", type=int, default=300, help="All-status ads per page (default 300)")
    ap.add_argument("--country", default="US", help="Two-letter country (default US)")
    ap.add_argument("--min-active", type=int, default=1,
                    help="Drop only below this many active ads (default 1 = only fully dead pages)")
    ap.add_argument("--min-age-mo", type=float, default=3.0, help="Reject brands younger than this in months (default 3)")
    ap.add_argument("--max-age-mo", type=float, default=24.0, help="Reject brands older than this in months (default 24)")
    ap.add_argument("--cache-days", type=int, default=7, help="Reuse cached pulls younger than this (default 7)")
    ap.add_argument("--refresh", action="store_true", help="Ignore cache, re-pull everything")
    ap.add_argument("--no-launch-probe", action="store_true", help="Skip the extra 30d launch-velocity call")
    ap.add_argument("--out", default=str(ROOT / "scripts" / "young_stores" / "candidate_pool"), help="Output basename")
    args = ap.parse_args()

    kws = args.keywords or []
    if args.keywords_file:
        p = Path(args.keywords_file)
        kws += [ln.strip() for ln in p.read_text(encoding="utf-8").splitlines()
                if ln.strip() and not ln.strip().startswith("#")]
    kws = kws or DEFAULT_KEYWORDS

    now = datetime.now(timezone.utc)
    root = ROOT / "scripts" / "young_stores" / "finder_parts"
    sweeps, pages = root / "sweeps", root / "pages"
    sweeps.mkdir(parents=True, exist_ok=True)
    pages.mkdir(parents=True, exist_ok=True)
    today = now.date().isoformat()

    def fresh(p):
        return (not args.refresh and p.exists()
                and (now - datetime.fromtimestamp(p.stat().st_mtime, timezone.utc)).days < args.cache_days)

    # --- 1. sweep every keyword -------------------------------------------
    all_ads, hits, names = [], Counter(), {}
    for kw in kws:
        slug = re.sub(r"[^a-z0-9]+", "_", kw.lower()).strip("_")
        out = sweeps / f"{slug}_{today}.json"
        if fresh(out):
            ads = json.loads(out.read_text(encoding="utf-8"))
            ads = ads if isinstance(ads, list) else ads.get("ads", [])
            print(f"[sweep] {kw}: {len(ads)} ads (cache)", flush=True)
        else:
            ads, err = run_cmd([sys.executable, "-m", "meta_ads_collector", "-q", kw,
                                "-c", args.country, "-s", "active", "-n", str(args.sweep_n),
                                "-o", str(out)], 420, out)
            if ads is None:
                print(f"[sweep] {kw}: FAIL {err}", flush=True)
                continue
            print(f"[sweep] {kw}: {len(ads)} ads", flush=True)
        for a in ads:
            a["_kw"] = kw
        all_ads += ads
        for a in ads:
            pg = a.get("page") or {}
            if pg.get("id"):
                hits[str(pg["id"])] += 1
                names[str(pg["id"])] = pg.get("name") or ""
    print(f"[sweep] total {len(all_ads)} ads, {len(hits)} pages, {len(kws)} keywords", flush=True)

    # --- 2. candidate pages (volume is not a filter) -----------------------
    cands = [(pid, c) for pid, c in hits.most_common(args.top_n) if c >= args.min_hits]
    print(f"[cand] {len(cands)} pages with >={args.min_hits} hits -> deep pull", flush=True)

    # --- 3. deep pull + launch probe, discovery rejects only ---------------
    pool, rejected = [], []
    for pid, hit_count in cands:
        out = pages / f"{pid}.json"
        if fresh(out):
            ads = json.loads(out.read_text(encoding="utf-8"))
            ads = ads if isinstance(ads, list) else ads.get("ads", [])
        else:
            ads, err = run_cmd([sys.executable, "-m", "meta_ads_collector", "--page-ids", pid,
                                "-c", args.country, "-s", "all", "-n", str(args.verify_n),
                                "-o", str(out)], 600, out)
            if ads is None:
                print(f"[page] {names.get(pid, pid)}: FAIL {err}", flush=True)
                continue
        if not ads:
            rejected.append({"page_id": pid, "page_name": names.get(pid, ""), "reason": "empty"})
            continue

        launch_30d = None
        if not args.no_launch_probe:
            since = (now - timedelta(days=30)).date().isoformat()
            probe = pages / f"{pid}_launch30.json"
            if fresh(probe):
                p_ads = json.loads(probe.read_text(encoding="utf-8"))
                p_ads = p_ads if isinstance(p_ads, list) else p_ads.get("ads", [])
            else:
                p_ads, _ = run_cmd([sys.executable, "-m", "meta_ads_collector", "--page-ids", pid,
                                    "-c", args.country, "-s", "all", "--start-date", since,
                                    "-n", "300", "-o", str(probe)], 420, probe)
            launch_30d = len(p_ads) if p_ads is not None else None

        m = page_metrics(ads, launch_30d, now)
        m["launch_30d_capped"] = bool(launch_30d is not None and launch_30d >= 300)
        m.update(page_id=pid, page_name=names.get(pid, ""), keyword_hits=hit_count,
                 keywords=",".join(sorted({a.get("_kw", "") for a in ads if a.get("_kw")}))[:60])
        reason = not_us_reason(m, ads, args.min_age_mo, args.max_age_mo, args.min_active)
        if reason:
            rejected.append({**{k: m.get(k) for k in ("page_id", "page_name", "store_link",
                                                      "active_ads", "age_months", "launch_30d")},
                             "reason": reason})
            print(f"[skip] {m['page_name'][:28]:28} {reason} "
                  f"(active={m['active_ads']}, {m['age_months']}mo)", flush=True)
            continue
        pool.append(m)
        print(f"[keep] {m['page_name'][:28]:28} active={m['active_ads']:4} "
              f"launch30={launch_30d} age={m['age_months']}mo {m['store_link'][:38]}", flush=True)

    # --- 4. write pool -----------------------------------------------------
    pool.sort(key=lambda r: (r["active_ads"], r["launch_30d"] or 0), reverse=True)
    Path(f"{args.out}.json").write_text(json.dumps(
        {"generated": now.isoformat(), "country": args.country, "keywords": kws,
         "pool": pool, "rejected": rejected}, indent=1), encoding="utf-8")
    if pool:
        with open(f"{args.out}.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(pool[0].keys()))
            w.writeheader()
            w.writerows(pool)
    md = [f"# Candidate pool ({args.country})", "",
          f"{len(kws)} keywords | {len(all_ads)} swept ads | {len(pool)} kept | "
          f"{len(rejected)} rejected as definitely-not-us", "",
          "| page_id | active | launch/30d | age | concepts | maxColl | dest_type | brand | store |",
          "|---|---|---|---|---|---|---|---|"]
    for r in pool:
        md.append(f"| {r['page_id']} | {r['active_ads']} | {r['launch_30d']} | {r['age_months']} | "
                  f"{r['distinct_concepts']} | {r['max_collation']} | {r.get('dest_type','')} | "
                  f"{r['page_name'][:26]} | {r['store_link']} |")
    Path(f"{args.out}.md").write_text("\n".join(md), encoding="utf-8")
    if rejected:
        with open(f"{args.out}_rejected.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rejected[0].keys()))
            w.writeheader()
            w.writerows(rejected)

    print(f"\nDONE pool={len(pool)} rejected={len(rejected)} -> "
          f"{args.out}.json/.csv/.md (+_rejected.csv)", flush=True)
    print("next: python scripts/young_stores/rank_candidates.py --pool " + f"{args.out}.json", flush=True)


if __name__ == "__main__":
    main()
