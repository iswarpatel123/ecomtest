#!/usr/bin/env python3
"""Wide problem-keyword sweep of Meta ad library (active ads)."""
import json
import subprocess
import sys
from pathlib import Path

KEYS = [
    "snoring solution", "neck pain relief", "back pain relief",
    "posture corrector", "plantar fasciitis", "bunion", "jaw pain",
    "sciatica relief", "hair loss solution", "eye bags", "double chin",
    "stretch marks", "pet hair remover", "carpal tunnel",
]

OUT_DIR = Path("sweep_parts")
OUT_DIR.mkdir(exist_ok=True)
all_ads = []
for k in KEYS:
    out = OUT_DIR / (k.replace(" ", "_") + ".json")
    p = subprocess.run(
        [sys.executable, "-m", "meta_ads_collector", "-q", k,
         "-s", "active", "-n", "80", "-o", str(out)],
        capture_output=True, text=True, timeout=300,
    )
    try:
        ads = json.loads(out.read_text(encoding="utf-8"))
        ads = ads if isinstance(ads, list) else ads.get("ads", ads)
        print(f"{k}: {len(ads)} ads", flush=True)
        for a in ads:
            a["_kw"] = k
        all_ads += ads
    except Exception:
        print(f"{k}: FAIL rc={p.returncode} err={p.stderr[:200]}", flush=True)

Path("sweep_wide.json").write_text(
    json.dumps(all_ads, indent=1), encoding="utf-8")
print(f"WROTE sweep_wide.json total={len(all_ads)}", flush=True)
