#!/usr/bin/env python3
"""Stage-2 ranker: relative "is it scaling" ranking. No absolute ad ceilings.

Everything here is rank-based inside the current pool, so it works the same for a
brand running 30 ads and a brand running 3,000. The point is not to decide what
to test - it is to push the likeliest scalers to the top and keep the rest.

Usage:
    python scripts/young_stores/rank_candidates.py --pool candidate_pool.json
    python scripts/young_stores/rank_candidates.py --dir verify_parts/*.json --out ranked_baseline
    python scripts/young_stores/rank_candidates.py --pool candidate_pool.json --config config/scoring.json
    python scripts/young_stores/rank_candidates.py --outcomes decisions.csv   # learn from real tests

Signals (all relative, percentiles within the pool):
  active      current ads live              - volume, neutral to business model
  launch      new ads in the last 30 days   - the actual scaling signal
  refresh     launches / active             - churn rate (AI-era brands run hot)
  durability  oldest still-active ad        - a proven winner that keeps paying
  collation   max collation_count           - one concept duplicated = real spend
  concepts    distinct creative bodies      - breadth of testing
  youth       age (soft, ordering only)     - preference, never a filter

Tiers: T1 top cut, T2 next, T3 the rest, PARKED = no launches + old active ads.
Nothing is deleted: rejected-at-discovery rows live in the pool's rejected list.
"""
import argparse
import csv
import glob
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

DEFAULT_CONFIG = {
    "weights": {"launch": 25, "active": 20, "durability": 15, "youth": 10,
                "refresh": 10, "collation": 10, "concepts": 10},
    # advertorials/listicles are EVIDENCE (proven cold-traffic funnel), never a penalty
    "penalties": {"supplement_claims": 5},
    "tier_cutoffs": {"T1": 0.80, "T2": 0.50},
    "profile_cutoffs": {"volume_churner": 60, "active_tester": 15,
                        "focused_collation": 15, "plateau_days": 45},
}
SUPPLEMENT_WORDS = ("supplement", "capsule", "gummy", "gummies", "tincture", "softgel", "probiotic")
FEATURES = ["active_ads", "launch_30d", "distinct_concepts", "max_collation",
            "max_active_age_days", "median_active_age_days"]
CONFIG_KEY = {"active_ads": "active", "launch_30d": "launch", "distinct_concepts": "concepts",
              "max_collation": "collation", "max_active_age_days": "durability",
              "median_active_age_days": "durability"}


def load_config(path):
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    p = Path(path) if path else None
    if p and p.exists():
        user = json.loads(p.read_text(encoding="utf-8"))
        for k, v in user.items():
            if isinstance(v, dict) and isinstance(cfg.get(k), dict):
                cfg[k].update(v)
            else:
                cfg[k] = v
    return cfg


def pct_rank(values):
    """Percentile rank in [0,1], ties averaged. None -> 0.5 (neutral)."""
    idx = [(v, i) for i, v in enumerate(values) if v is not None]
    out = [0.5] * len(values)
    if not idx:
        return out
    vals = sorted(v for v, _ in idx)
    for v, i in idx:
        lo = sum(1 for x in vals if x < v)
        hi = sum(1 for x in vals if x <= v)
        out[i] = (lo + hi) / 2 / len(vals)
    return out


def rows_from_pool(path):
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    rows = d.get("pool", d) if isinstance(d, dict) else d
    for r in rows:
        r.setdefault("launch_30d_source", "probe" if r.get("launch_30d") is not None else "unknown")
    return rows


def rows_from_dirs(dirs):
    """Fallback: build the same records straight from cached page pulls."""
    sys.path.insert(0, str(ROOT / "scripts" / "young_stores"))
    from find_young_stores import page_metrics

    now = datetime.now(timezone.utc)
    seen, rows, files = {}, [], []
    for spec in dirs:
        files += glob.glob(spec) if not Path(spec).is_dir() else glob.glob(f"{spec}/*.json")
    for f in sorted(set(files)):
        if f.endswith("_launch30.json"):
            continue
        try:
            d = json.loads(Path(f).read_text(encoding="utf-8"))
        except Exception:
            continue
        ads = d if isinstance(d, list) else d.get("ads", [])
        if not ads:
            continue
        pid = str((ads[0].get("page") or {}).get("id") or Path(f).stem)
        if pid in seen and len(ads) <= seen[pid]:
            continue
        seen[pid] = len(ads)
        starts = [datetime.fromisoformat(a["delivery_start_time"])
                  for a in ads if a.get("delivery_start_time")]
        launch_30d = sum(1 for s in starts if (now - s).days <= 30)
        m = page_metrics(ads, launch_30d, now)
        m["launch_30d_source"] = "sample"
        m.update(page_id=pid, page_name=(ads[0].get("page") or {}).get("name", ""),
                 keyword_hits=None, keywords="", launch_30d_capped=False)
        rows.append(m)
    return rows


def profile(r, cut):
    launch = r.get("launch_30d")
    if launch is None:
        # probe missing/failed: unknown velocity, NOT a plateau (never park on ignorance)
        return "steady"
    launch = launch or 0
    med = r.get("median_active_age_days") or 0
    if launch >= cut["volume_churner"]:
        return "volume_churner"
    if launch == 0 and med > cut["plateau_days"]:
        return "plateaued"
    if launch >= cut["active_tester"]:
        return "active_tester"
    if (r.get("max_collation") or 1) >= cut["focused_collation"]:
        return "focused_scaler"
    return "steady"


def calibrate(rows, outcomes_csv, cfg, config_path, apply):
    """Compare feature means for winners vs losers; optionally rewrite the config."""
    outs = {}
    for row in csv.DictReader(open(outcomes_csv, encoding="utf-8")):
        outs[row["match"].strip().lower()] = row["outcome"].strip().lower()

    def key(r):
        return (r.get("dest_host") or r.get("store_link") or "").replace("https://", "").lower()

    win = [r for r in rows if outs.get(key(r)) in ("win", "1", "profit", "yes")]
    loss = [r for r in rows if outs.get(key(r)) in ("loss", "0", "no")]
    print(f"\n[calibrate] wins={len(win)} losses={len(loss)} (from {outcomes_csv})")
    if not (win and loss):
        print("  need at least one win and one loss to calibrate; nothing changed")
        return
    delta = {}
    for f in FEATURES:
        mw = sum((r.get(f) or 0) for r in win) / len(win)
        ml = sum((r.get(f) or 0) for r in loss) / len(loss)
        print(f"  {f:24} win={mw:9.1f} loss={ml:9.1f} delta={mw - ml:+9.1f}")
        delta[CONFIG_KEY[f]] = max(delta.get(CONFIG_KEY[f], 0), abs(mw - ml))
    tot = sum(delta.values()) or 1
    sugg = {k: round(100 * v / tot) for k, v in delta.items()}
    print("  suggested weights:", sugg)
    if apply:
        cfg = load_config(config_path)
        cfg["weights"] = sugg
        p = Path(config_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
        print(f"  wrote {config_path}")


def main():
    ap = argparse.ArgumentParser(description="Relative scaling ranker (no ad ceiling)")
    ap.add_argument("--pool", default=str(ROOT / "scripts" / "young_stores" / "candidate_pool.json"), help="candidate_pool.json from find_young_stores.py")
    ap.add_argument("--dir", nargs="+",
                    default=[str(ROOT / "scripts" / "young_stores" / "finder_parts" / "pages" / "*.json")],
                    help="Fallback: cached page pulls to rank directly")
    ap.add_argument("--out", default=str(ROOT / "scripts" / "young_stores" / "ranked_candidates"), help="Output basename")
    ap.add_argument("--config", default=str(ROOT / "config" / "scoring.json"),
                    help="Weights/penalties config")
    ap.add_argument("--outcomes", help="decisions.csv with columns match,outcome to calibrate on")
    ap.add_argument("--apply", action="store_true", help="With --outcomes: write suggested config")
    args = ap.parse_args()

    cfg = load_config(args.config)
    rows = rows_from_pool(args.pool) if args.pool else rows_from_dirs(args.dir)
    if not rows:
        raise SystemExit("no rows to rank")
    w, pen, cut = cfg["weights"], cfg["penalties"], cfg["profile_cutoffs"]

    # capped pulls undercount; effective value is "at least this much"
    eff = [r["active_ads"] * (1.0 if not r.get("capped") else 1.15) for r in rows]
    p_active = pct_rank(eff)
    p_launch = pct_rank([r.get("launch_30d") for r in rows])
    p_refresh = pct_rank([(r.get("launch_30d") or 0) / max(r["active_ads"], 1) for r in rows])
    p_dur = pct_rank([r.get("max_active_age_days") for r in rows])
    p_coll = pct_rank([r.get("max_collation") for r in rows])
    p_conc = pct_rank([r.get("distinct_concepts") for r in rows])
    # soft youth preference: ordering only, nobody is excluded by age here
    p_youth = pct_rank([-(r.get("age_months") or 36) for r in rows])

    for i, r in enumerate(rows):
        s = (w.get("active", 0) * p_active[i] + w.get("launch", 0) * p_launch[i] +
             w.get("refresh", 0) * p_refresh[i] + w.get("durability", 0) * p_dur[i] +
             w.get("collation", 0) * p_coll[i] + w.get("concepts", 0) * p_conc[i] +
             w.get("youth", 0) * p_youth[i])
        notes = []
        if (r.get("dest_type") or "") in ("advertorial", "listicle", "lander"):
            notes.append(r["dest_type"])   # reported, not penalised
        if any(x in (r.get("sample_text") or "").lower() for x in SUPPLEMENT_WORDS):
            s -= pen.get("supplement_claims", 0)
            notes.append("supplement_claims")
        if r.get("capped"):
            notes.append("floor_values")
        if r["launch_30d_source"] == "unknown":
            notes.append("launch_unknown")
        if r["launch_30d_source"] == "sample":
            notes.append("launch_from_sample")
        r["profile"] = profile(r, cut)
        r["score"] = round(max(0.0, s), 1)
        r["pct_active"] = round(p_active[i], 2)
        r["pct_launch"] = round(p_launch[i], 2)
        r["pct_youth"] = round(p_youth[i], 2)
        r["refresh_ratio"] = round((r.get("launch_30d") or 0) / max(r["active_ads"], 1), 2)
        r["notes"] = "|".join(notes)

    ranked = [r for r in rows if r["profile"] != "plateaued"]
    ranked.sort(key=lambda r: -r["score"])
    scores = [r["score"] for r in ranked]
    if len(scores) > 1:
        lo, hi = min(scores), max(scores)
        for r in ranked:
            p = (r["score"] - lo) / (hi - lo) if hi > lo else 1.0
            r["tier"] = ("T1" if p >= cfg["tier_cutoffs"]["T1"]
                         else "T2" if p >= cfg["tier_cutoffs"]["T2"] else "T3")
    else:
        for r in ranked:
            r["tier"] = "T1"
    parked = [r for r in rows if r["profile"] == "plateaued"]

    if args.outcomes:
        calibrate(rows, args.outcomes, cfg, args.config, args.apply)

    cols = ["tier", "score", "profile", "page_name", "store_link", "active_ads",
            "launch_30d", "launch_30d_source", "refresh_ratio", "distinct_concepts",
            "max_collation", "median_active_age_days", "max_active_age_days",
            "age_months", "rows_fetched", "capped", "keyword_hits", "keywords",
            "hero_ad_id", "dest_type", "categories", "notes", "page_id", "sample_text"]

    def write_csv(name, data):
        with open(name, "w", newline="", encoding="utf-8") as f:
            wr = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
            wr.writeheader()
            wr.writerows(data)

    write_csv(f"{args.out}.csv", ranked + parked)
    Path(f"{args.out}.json").write_text(json.dumps(
        {"config": cfg, "ranked": ranked, "parked": parked}, indent=1), encoding="utf-8")

    t = Counter(r["tier"] for r in ranked)
    md = [f"# Ranked candidates ({t.get('T1', 0)} T1 / {t.get('T2', 0)} T2 / "
          f"{t.get('T3', 0)} T3 / {len(parked)} parked)", "",
          "| tier | score | page_id | profile | active | launch30 | refresh | concepts | maxColl | age mo | brand | store |",
          "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in (ranked + parked):
        md.append(f"| {r.get('tier', '-')} | {r['score']} | {r.get('page_id', '')} | {r['profile']} | {r['active_ads']} | "
                  f"{r.get('launch_30d')} | {r['refresh_ratio']} | {r['distinct_concepts']} | "
                  f"{r['max_collation']} | {r.get('age_months')} | {r['page_name'][:26]} | "
                  f"{(r.get('store_link') or '')[:38]} |")
    Path(f"{args.out}.md").write_text("\n".join(md), encoding="utf-8")

    print(f"ranked={len(ranked)} parked={len(parked)} T1={t.get('T1', 0)} "
          f"T2={t.get('T2', 0)} T3={t.get('T3', 0)}")
    print(f"{'tier':5}{'score':>6} {'profile':15} {'active':>6} {'l30':>5} {'ref':>5} "
          f"{'conc':>5} {'coll':>5} {'age':>5}  brand")
    for r in ranked[:15]:
        print(f"{r['tier']:5}{r['score']:6} {r['profile']:15} {r['active_ads']:6} "
              f"{str(r.get('launch_30d')):>5} {r['refresh_ratio']:5} {r['distinct_concepts']:5} "
              f"{r['max_collation']:5} {str(r.get('age_months')):>5}  {r['page_name'][:30]}")
    if parked:
        print("parked (no launches, old active ads): "
              f"{', '.join(r['page_name'][:18] for r in parked[:6])}")
    print(f"\nwrote {args.out}.csv / .json / .md")


if __name__ == "__main__":
    main()
