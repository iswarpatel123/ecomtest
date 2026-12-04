#!/usr/bin/env python3
"""Deep-pull candidate pages: true ad totals + oldest ad date + likes."""
import json
import subprocess
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

BLACKLIST = {
    "KESIMPTA", "VYNDAMAX", "Pocket FM", "Health & Science",
    "Senior Health Insider", "Cholesterol Relief", "Life After Back Pain",
    "Lapiplasty", "Foot First Podiatry", "Dr. Ralph Napolitano",
}

ads = json.loads(Path("sweep_wide.json").read_text(encoding="utf-8"))
counts, names = Counter(), {}
for a in ads:
    pg = a.get("page") or {}
    pid = pg.get("id")
    if pid and (pg.get("name") or "") not in BLACKLIST:
        counts[pid] += 1
        names[pid] = pg.get("name")

cands = [pid for pid, _ in counts.most_common(30) if counts[pid] >= 5][:25]
print(f"verifying {len(cands)} pages", flush=True)

OUT = Path("verify_parts")
OUT.mkdir(exist_ok=True)
rows = []
for pid in cands:
    out = OUT / f"{pid}.json"
    p = subprocess.run(
        [sys.executable, "-m", "meta_ads_collector", "--page-ids", pid,
         "-s", "all", "-n", "250", "-o", str(out)],
        capture_output=True, text=True, timeout=600,
    )
    try:
        data = json.loads(out.read_text(encoding="utf-8"))
        items = data if isinstance(data, list) else data.get("ads", data)
        starts = [x.get("delivery_start_time") for x in items
                  if x.get("delivery_start_time")]
        oldest = min(starts) if starts else None
        likes = (items[0].get("page") or {}).get("likes") if items else None
        sample = items[0].get("id") if items else None
        rows.append({"page_id": pid, "page_name": names[pid],
                     "total_ads": len(items), "oldest_ad": oldest,
                     "likes": likes, "sample_ad_id": sample})
        print(f"{names[pid]}: total={len(items)} oldest={oldest} likes={likes}",
              flush=True)
    except Exception:
        print(f"{pid}: FAIL rc={p.returncode} err={p.stderr[:200]}", flush=True)

Path("verify_results.json").write_text(
    json.dumps(rows, indent=1), encoding="utf-8")
print("WROTE verify_results.json", flush=True)
