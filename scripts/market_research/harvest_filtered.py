#!/usr/bin/env python3
"""
harvest_filtered.py — single-command query + filter (your "one script" request).

Streams Meta Ad Library results straight through the filter_ads.py pipeline:
  collector.search() -> incremental normalize/dedup -> LLM batch classify
  (IDs only) -> enrich ONLY keeps -> write output JSON + CSV.

Nothing huge ever lands in agent context: raw ads live in the collector's
pages and are discarded unless kept. Reuses filter_ads.stage0 helpers so the
two stages can't drift apart.

Needs .env: OPENAI_BASE_URL (or LLM_BASE_URL), OPENAI_API_KEY (or LLM_API_KEY),
OPENAI_MODEL (or LLM_MODEL) — same as filter_ads.py.

Usage:
  venv/Scripts/python.exe scripts/harvest_filtered.py --query "sleep earplugs" --niche "sleep earplugs" --country US --max-results 500  # 0 = unlimited
  venv/Scripts/python.exe scripts/harvest_filtered.py --query "earplugs" --niche earplugs --country US --max-results 50 --output earplugs_kw.json --no-enrich
"""

import argparse
import csv
import dataclasses
import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent))
from filter_ads import (  # noqa: E402
    CATALOG_FORMATS,
    classify_batches,
    group_key,
    llm_config,
    norm_text,
    to_record,
)


def ad_to_obj(ad):
    """Dataclass Ad -> plain dict for to_record()."""
    try:
        return dataclasses.asdict(ad)
    except Exception:
        return {"id": getattr(ad, "id", ""), "raw": str(ad)}


def main():
    ap = argparse.ArgumentParser(description="Query Meta Ad Library and filter in one pass.")
    ap.add_argument("--query", required=True)
    ap.add_argument("--niche", default="", help="Niche for relevance filter (default: query)")
    ap.add_argument("--country", default="US")
    ap.add_argument("--max-results", type=int, default=500,
                        help="Raw ads to scan (default 500; 0 = unlimited). Static-only "
                             "makes this cheap: dupes collapse to the same groups.")
    ap.add_argument("--output", default="")
    ap.add_argument("--batch", type=int, default=10, help="Unique groups per LLM call")
    ap.add_argument("--model", default="")
    ap.add_argument("--no-enrich", action="store_true", help="Skip enrich_ad on keeps (faster)")
    ap.add_argument("--llm", action="store_true", help="Opt-in: LLM relevance review (needs .env creds)")
    ap.add_argument("--dry-run", action="store_true", help="Deprecated: static-only is now the default")
    ap.add_argument("--csv", action="store_true", help="Also write a slim CSV sidecar of keeps (JSON is the default output)")
    args = ap.parse_args()
    use_llm = bool(args.llm and not args.dry_run)
    niche = args.niche or args.query

    from meta_ads_collector import MetaAdsCollector

    # Validate LLM creds early (only for --llm) so a long scrape can't fail late.
    if use_llm:
        base, key, model = llm_config(args.model or None)
        if not key or not (model or args.model):
            sys.exit("[!] Missing OPENAI_API_KEY / OPENAI_MODEL in .env — "
                     "drop --llm or add creds.")

    out = args.output or f"{re_slug(args.query)}_{args.country.lower()}_filtered.json"
    seen_ids, groups, auto_drops = set(), [], []
    id2raw = {}  # rep id -> raw dict, so enrich reuses the single scrape
    pending = []  # collected-but-unflushed group list preserves order
    keeps, drops = [], []
    raw_count = dup_count = 0

    def flush(reps_batch):
        """Classify one batch of group reps, extend keeps/drops."""
        if not use_llm:
            for g in reps_batch:
                keeps.append({**g["rep"], "variant_count": g["variant_count"],
                              "variant_ids": g["variant_ids"],
                              "code": "UNREVIEWED", "why": "static-only"})
            return
        k, d = classify_batches(reps_batch, niche, args.batch, verbose=False)
        keeps.extend(k)
        drops.extend(d)

    max_r = args.max_results or None  # 0 = unlimited
    print(f"[*] Searching '{args.query}' ({args.country}, max {max_r or 'unlimited'})...")
    with MetaAdsCollector() as collector:
        for ad in collector.search(query=args.query, country=args.country,
                                   max_results=max_r):
            raw_count += 1
            d = ad_to_obj(ad)
            rec = to_record(d)
            if rec:
                id2raw.setdefault(rec["id"], d)
            if not rec or rec["id"] in seen_ids:
                dup_count += 1
                continue
            seen_ids.add(rec["id"])
            body_len = len(norm_text(rec["body"]))
            if body_len + len(norm_text(rec["title"])) < 10:
                auto_drops.append((rec, "EMPTY")); continue
            if rec["display_format"] in CATALOG_FORMATS and body_len < 80:
                auto_drops.append((rec, "GENERIC_CATALOG")); continue
            key = group_key(rec) or f"__id__{rec['id']}"
            g = next((x for x in pending if x["key"] == key), None)
            if g:
                g["members"].append(rec)
                g["variant_ids"].append(rec["id"])
                g["variant_count"] += 1
                dup_count += 1
            else:
                pending.append({"key": key, "rep": rec,
                                "members": [rec],
                                "variant_ids": [rec["id"]], "variant_count": 1})
            if len(pending) >= args.batch:
                flush(pending); pending = []
                print(f"    ... {raw_count} scanned | {len(keeps)} kept | {len(drops)} dropped", flush=True)
        if pending:
            flush(pending); pending = []

    if not args.no_enrich and keeps and use_llm:
        # Backfill any empty creative.link_url from the single-pass stored raws.
        print(f"[*] Enriching {len(keeps)} keeps from stored raws (no re-scrape)...")
        for entry in keeps:
            entry.setdefault("creative", {})
            if not entry["creative"].get("link_url"):
                raw = id2raw.get(entry["variant_ids"][0])
                if raw:
                    entry["creative"]["link_url"] = (((raw.get("creatives") or [{}])[0]
                                      if isinstance(raw.get("creatives"), list) else {})
                                     .get("link_url") or "")

    for rec, code in auto_drops:
        drops.append({"id": rec["id"], "page_name": rec["page_name"], "title": rec["title"],
                      "body": rec["body"], "variant_count": 1, "variant_ids": [rec["id"]],
                      "code": code, "why": "deterministic pre-filter"})

    payload = {
        "query": args.query, "country": args.country, "niche": niche,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "stats": {"raw_scanned": raw_count, "duplicates_collapsed": dup_count,
                  "unique_groups": len(keeps) + len([d for d in drops if d.get("variant_count", 1) > 1 or d["code"] not in ("EMPTY", "GENERIC_CATALOG")]),
                  "kept": len(keeps), "dropped": len(drops)},
        "keeps": keeps, "drops": drops,
    }
    # default=str: live Ad dataclasses carry datetime objects inside raw
    Path(out).write_text(json.dumps(payload, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    msg = f"[+] Scanned {raw_count} | kept {len(keeps)} | dropped {len(drops)}. Wrote {out}"
    if args.csv:
        csv_out = out.removesuffix(".json") + ".csv"
        with open(csv_out, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=["id", "page_name", "title", "body",
                                              "display_format", "start", "link_url",
                                              "variant_count", "variant_ids", "code", "why"])
            w.writeheader()
            for x in keeps:
                row = {k: (json.dumps(v) if isinstance(v, list) else v or "") for k, v in
                       {**x, "link_url": (x.get("creative") or {}).get("link_url", "")}.items()
                       if k in ("id", "page_name", "title", "body", "display_format", "start",
                                "link_url", "variant_count", "variant_ids", "code", "why")}
                w.writerow(row)
        msg += f" + {csv_out}"
    print(msg)


def re_slug(s):
    import re as _re
    return _re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_") or "ads"


if __name__ == "__main__":
    main()
