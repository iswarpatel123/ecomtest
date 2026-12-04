#!/usr/bin/env python3
"""One-trigger finder: young scaling dropshippers via Meta Ad Library.

Usage:
    python scripts/find_young_stores.py --keyword "snoring solution"
    python scripts/find_young_stores.py --keyword "neck pain relief" --top-n 20 --out young_stores_neck

Does all steps in one run for ONE keyword:
  1. sweep active ads for the keyword
  2. rank pages by ad count (in-script)
  3. deep-pull full history (active+inactive) for top candidates
  4. filter 3-12mo old + 100+ ads -> final report (page_id + sample ad_id)

Outputs: <out>.json, <out>.csv, <out>.md

---
SCRIPT ARGUMENTS (detailed):
  --keyword <str>   : Single problem/product/pain keyword to sweep, e.g. "snoring solution".
                      Script takes ONE keyword per run to keep each run isolated, debuggable,
                      and cheap (one sweep x N ads). For a new niche, run again with a new
                      --keyword and --out name. Default: "snoring solution".
  --sweep-n <int>   : How many ACTIVE ads to pull for the keyword in step 1.
                      Higher = wider discovery but slower. Default: 80.
  --verify-n <int>  : How many ALL-status (active+inactive) ads to pull per candidate Page
                      in step 3. Must be >= min-ads to prove 100+ scale. Default: 250.
  --top-n <int>     : How many top Pages by sweep count to deep-pull. Default: 25.
  --min-hits <int>  : Min sweep hits for a Page to qualify for deep-pull. Filters one-off
                      advertisers. Default: 5.
  --min-ads <int>   : Min total ads (active+inactive) to count as scaling / PMF. Default: 100.
  --min-age-mo <int>: Min age in months of oldest delivery_start_time. Filters brand-new
                      tests. Default: 3.
  --max-age-mo <int>: Max age in months of oldest delivery_start_time. Filters big old brands,
                      keeps 3-12mo young stores. Default: 12.
  --out <str>       : Output basename (no extension). Writes <out>.json/.csv/.md. Default:
                      "young_stores".

REPORT COLUMNS:
  page_name, page_id, store_link, total_ads, oldest_ad, age_months, likes,
  sample_ad_id, check_url (https://www.facebook.com/ads/library/?id=<ad_id>).
  page_id + sample_ad_id are the primary keys. store_link is best-effort only.
---
FRAGILITY NOTE (store URL resolution) - TODO for owner to handle later:
  Store URL SHOULD come from the ad click-through destination (creatives[].link_url),
  never from profile/pic URLs. Current helper dest_domain() extracts the host via regex.
  This is FRAGILE and will not cover all future runs:
    - Redirect wrapping hides the true store: l.facebook.com/l.php?u=..., fb.me, bit.ly,
      tinyurl, crrnt.ts/links. Regex sees "facebook.com"/"bit.ly", not the Shopify store.
    - Link-in-bio (linktr.ee, beacons.ai, stan.store) has no store in ad data at all; true
      store is one click further and cannot be recovered without fetching.
    - Marketplace-only sellers (amazon.*/dp, etsy, ebay, tiktok shop) look like a domain
      but are not an independent store.
    - Rebrands / multi-domain Pages (e.g. Honex 2 Page IDs -> 1 domain) break
      most-common-domain logic.
  A static BLACKLIST cannot fix this long-term (infinite list, needs patch every run).
  Agreed interim behavior per discussion: if domain cannot be determined, put the raw
  link_url as-is in store_link and DO NOT filter the row out. page_id + ad_id remain
  the source of truth. Future options: (a) unwrap + HEAD-expand redirectors once for
  top candidates only, (b) external config.yaml for redirector/marketplace lists instead
  of hardcoded lists, (c) hybrid deterministic + tiny LLM pass ONLY on ambiguous
  NEEDS_REVIEW pages, never in the sweep loop.
"""

# NOTE: single-keyword only by design (see header). No multi-keyword loop.
DEFAULT_KEYWORD = "snoring solution"

BLACKLIST_SUBSTR = [
    "kesimpta", "vyndamax", "pocket fm", "health & science",
    "senior health insider", "life after back pain",
    "lapiplasty", "foot first podiatry", "ralph napolitano",
    "uproot", "stepprs", "happy head", "chirp",
]

import argparse
import csv
import json
import re
import subprocess
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

DEST_RE = re.compile(r"https?://([^\s'\"/]+)")


def dest_domain(ad):
    for c in ad.get("creatives") or []:
        url = c.get("link_url") or ""
        m = DEST_RE.search(url)
        if m:
            return m.group(1).lower()
    url = (ad.get("api_fields") or {}).get("link_url") or ""
    m = DEST_RE.search(url)
    if m:
        return m.group(1).lower()
    return ""


def dest_raw_link(ad):
    """Raw click-through URL as-is (fallback when domain parse fails)."""
    for c in ad.get("creatives") or []:
        url = c.get("link_url") or ""
        if url:
            return url
    return (ad.get("api_fields") or {}).get("link_url") or ""


def run(cmd, timeout):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


def main():
    ap = argparse.ArgumentParser(description="Find young scaling dropshippers (one keyword per run)")
    ap.add_argument("--keyword", type=str, default=DEFAULT_KEYWORD,
                    help="Single keyword to sweep, e.g. 'snoring solution'. One run = one keyword.")
    ap.add_argument("--sweep-n", type=int, default=80,
                    help="Active ads to pull in sweep step. Default 80.")
    ap.add_argument("--verify-n", type=int, default=250,
                    help="All-status ads to pull per candidate Page. Default 250.")
    ap.add_argument("--top-n", type=int, default=25,
                    help="Top Pages by sweep count to deep-pull. Default 25.")
    ap.add_argument("--min-hits", type=int, default=5,
                    help="Min sweep hits to qualify for deep-pull. Default 5.")
    ap.add_argument("--min-ads", type=int, default=100,
                    help="Min total ads to count as scaling. Default 100.")
    ap.add_argument("--min-age-mo", type=int, default=3,
                    help="Min age (months) of oldest ad. Default 3.")
    ap.add_argument("--max-age-mo", type=int, default=12,
                    help="Max age (months) of oldest ad. Default 12 (3-12mo window).")
    ap.add_argument("--out", default="young_stores",
                    help="Output basename. Writes <out>.json/.csv/.md.")
    args = ap.parse_args()

    now = datetime.now(timezone.utc)
    work = Path("finder_parts")
    work.mkdir(exist_ok=True)

    # 1. sweep (single keyword)
    kw = args.keyword
    out = work / (kw.replace(" ", "_") + ".json")
    p = run([sys.executable, "-m", "meta_ads_collector", "-q", kw,
             "-s", "active", "-n", str(args.sweep_n), "-o", str(out)], 300)
    try:
        data = json.loads(out.read_text(encoding="utf-8"))
        all_ads = data if isinstance(data, list) else data.get("ads", data)
        for a in all_ads:
            a["_kw"] = kw
        print(f"{kw}: {len(all_ads)} ads", flush=True)
    except Exception:
        print(f"{kw}: FAIL rc={p.returncode} {p.stderr[:150]}", flush=True)
        return
    print(f"sweep total={len(all_ads)}", flush=True)

    # 2. rank (in-script)
    counts, names = Counter(), {}
    for a in all_ads:
        pg = a.get("page") or {}
        pid, nm = pg.get("id"), pg.get("name") or ""
        if not pid:
            continue
        if any(b in nm.lower() for b in BLACKLIST_SUBSTR):
            continue
        counts[pid] += 1
        names[pid] = nm
    cands = [pid for pid, _ in counts.most_common(args.top_n)
             if counts[pid] >= args.min_hits]
    print(f"candidates={len(cands)}", flush=True)

    # 3+4. verify + filter (3-12mo, 100+ ads; store_link best-effort, never gates)
    rows = []
    for pid in cands:
        out = work / f"page_{pid}.json"
        p = run([sys.executable, "-m", "meta_ads_collector", "--page-ids", pid,
                 "-s", "all", "-n", str(args.verify_n), "-o", str(out)], 600)
        try:
            data = json.loads(out.read_text(encoding="utf-8"))
            items = data if isinstance(data, list) else data.get("ads", data)
        except Exception:
            print(f"{pid}: FAIL rc={p.returncode}", flush=True)
            continue
        if len(items) < args.min_ads:
            print(f"{names[pid]}: skip total={len(items)}", flush=True)
            continue
        starts = [x.get("delivery_start_time") for x in items
                  if x.get("delivery_start_time")]
        if not starts:
            continue
        oldest = min(starts)
        age_days = (now - datetime.fromisoformat(oldest)).days
        age_mo = age_days / 30.44
        if not (args.min_age_mo <= age_mo <= args.max_age_mo):
            print(f"{names[pid]}: skip age={age_mo:.1f}mo", flush=True)
            continue
        doms = Counter(d for a in items if (d := dest_domain(a)))
        if doms:
            store_link = doms.most_common(1)[0][0]
        else:
            # Fallback per agreement: raw link URL as-is, never drop the row.
            store_link = dest_raw_link(items[0]) if items else ""
        rows.append({
            "page_name": names[pid], "page_id": pid,
            "store_link": store_link, "total_ads": len(items),
            "oldest_ad": oldest, "age_months": round(age_mo, 1),
            "likes": (items[0].get("page") or {}).get("likes"),
            "sample_ad_id": items[0].get("id"),
            "check_url": f"https://www.facebook.com/ads/library/?id={items[0].get('id')}",
        })
        print(f"HIT {names[pid]} {store_link} total={len(items)} age={age_mo:.1f}mo",
              flush=True)

    rows.sort(key=lambda r: -r["total_ads"])
    Path(f"{args.out}.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
    with open(f"{args.out}.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()) if rows else [])
        if rows:
            w.writeheader()
            w.writerows(rows)
    md = ["# Young scaling dropshippers", ""]
    for r in rows:
        md.append(f"## {r['page_name']} ({r['store_link']})")
        md.append(f"- page_id: {r['page_id']}, ads: {r['total_ads']}, oldest: {r['oldest_ad']} "
                  f"({r['age_months']}mo), likes: {r['likes']}")
        md.append(f"- check: {r['check_url']}\n")
    Path(f"{args.out}.md").write_text("\n".join(md), encoding="utf-8")
    print(f"DONE hits={len(rows)} -> {args.out}.json/.csv/.md", flush=True)


if __name__ == "__main__":
    main()
