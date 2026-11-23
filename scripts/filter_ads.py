#!/usr/bin/env python3
"""
filter_ads.py — Phase 1.5: dedupe + relevance filter for Meta Ad Library harvests.

Problem it solves: raw keyword harvests are full of (a) duplicate creatives run
as dozens of ad ids and (b) irrelevant / brand-generic filler ("shop our
collections", DPA catalog cards, keyword coincidences). Feeding those raw CSVs
to an agent overflows context and pollutes angle clustering.

Pipeline (LLM only sees 1 representative per duplicate group, and returns
IDs only — never rewritten ad copy):
  Stage 0 (code, 0 tokens):  drop EMPTY bodies, GENERIC_CATALOG filler (DPA/DCO
                             with <80 char body), group exact/near duplicates
                             by normalized creative text. Keeps variant ids.
  Stage 1 (LLM, cheap):      classify each group representative as KEEP / DROP
                             with a short code. Batches of --batch (default 10).

LLM config: OpenAI-compatible endpoint via .env (user is setting this up):
  OPENAI_BASE_URL (or LLM_BASE_URL), OPENAI_API_KEY (or LLM_API_KEY / OPENAI_TOKEN),
  OPENAI_MODEL (or LLM_MODEL). Override model with --model.

Usage:
  venv/Scripts/python.exe scripts/filter_ads.py --input noise_reduction_ads.csv --niche "sleep earplugs"
  venv/Scripts/python.exe scripts/filter_ads.py --input ads.json --niche earplugs --batch 10 --output filtered.json
  venv/Scripts/python.exe scripts/filter_ads.py --input ads.csv --niche earplugs --llm   # opt-in LLM review
  venv/Scripts/python.exe scripts/filter_ads.py --input ads.csv --niche earplugs --llm --limit 2   # test: only 2 LLM batches

Input:  CSV (collector export) or JSON (list of ad dicts, or {"ads": [...]}).
Output: JSON {niche, keeps, drops, stats} + a filtered CSV with only KEEP rows
        (same columns as input, for drop-in use downstream).
"""

import argparse
import csv
import json
import os
import re
import sys
from collections import OrderedDict
from datetime import datetime
from pathlib import Path

# ---------------------------------------------------------------- .env loader

def load_dotenv(path=None):
    """Minimal .env loader (stdlib only) so we don't depend on dotenv flavors."""
    p = Path(path or Path(__file__).resolve().parents[1] / ".env")
    if not p.exists():
        return
    for line in p.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip().strip('"').strip("'")
        os.environ.setdefault(k, v)


def llm_config(model_override=None):
    load_dotenv()
    base = os.environ.get("OPENAI_BASE_URL") or os.environ.get("LLM_BASE_URL") or ""
    key = (
        os.environ.get("OPENAI_API_KEY")
        or os.environ.get("LLM_API_KEY")
        or os.environ.get("OPENAI_TOKEN")
        or ""
    )
    model = (
        model_override
        or os.environ.get("OPENAI_MODEL")
        or os.environ.get("LLM_MODEL")
        or ""
    )
    return base.rstrip("/"), key, model


# ---------------------------------------------------------------- normalization

URL_RE = re.compile(r"https?://\S+|www\.\S+", re.I)
WS_RE = re.compile(r"\s+")


def norm_text(s):
    s = (s or "").lower()
    s = URL_RE.sub(" ", s)
    s = WS_RE.sub(" ", s).strip()
    return s


def group_key(rec):
    """Fingerprint for duplicate detection: normalized title+body, first 300 chars."""
    return norm_text(f"{rec.get('title','')} {rec.get('body','')}")[:300]


def slim_creative(obj, creative):
    """Curated creative payload for ad creation; drops scraper junk.

    Keeps (one copy each): copy fields, CTA, link, ONE image URL, ONE video
    URL, thumbnail — PLUS every other non-empty creative_*/cta_* field
    passed through verbatim (fail-open: never drop data we don't recognize).
    Drops: triplicated raw_data/snapshot copies, dead all-None fields
    (spend/reach/targeting/transparency/*), duplicated CDN URL variants
    (original+resized+watermarked), profile-pic URLs, bookkeeping
    (collected_at, collation_id, menu_items, ...).
    """
    c = creative if isinstance(creative, dict) else {}
    img = c.get("resized_image_url") or c.get("image_url") or c.get("original_image_url") or ""
    vid = c.get("video_hd_url") or c.get("video_sd_url") or c.get("video_url") or ""
    out = {
        "caption": c.get("caption") or "",
        "description": c.get("description") or "",
        "link_url": c.get("link_url") or "",
        "cta_text": c.get("cta_text") or "",
        "cta_type": c.get("cta_type") or "",
        "image_url": img,
        "video_url": vid,
        "thumbnail_url": c.get("thumbnail_url") or c.get("video_preview_image_url") or "",
    }
    for k, v in c.items():
        if k not in out and v not in (None, ""):
            out[k] = v
    return out


def to_record(obj):
    """Accept flat CSV-style dicts AND nested collector dicts (asdict output)."""
    if not isinstance(obj, dict):
        return None
    page = obj.get("page") or {}
    creative = {}
    cr = obj.get("creatives") or obj.get("creative") or []
    if isinstance(cr, list) and cr:
        creative = cr[0] if isinstance(cr[0], dict) else {}
    elif isinstance(cr, dict):
        creative = cr
    # Flat CSV rows carry creative_*/cta_* fields at top level (collector's
    # to_csv format) with no nested creatives list — merge them in (stripped
    # prefix) without clobbering nested values with empties. title/body live
    # at keep top level, so skip their flat copies here.
    for k, v in obj.items():
        if not isinstance(k, str) or v in (None, ""):
            continue
        if k.startswith("creative_") and k not in ("creative_title", "creative_body"):
            creative.setdefault(k[len("creative_"):], v)
        elif k.startswith("cta_"):
            creative.setdefault(k, v)
    rec = {
        "id": str(obj.get("id") or obj.get("ad_id") or obj.get("ad_archive_id") or ""),
        "page_name": (page.get("name") if isinstance(page, dict) else obj.get("page_name")) or obj.get("page_name") or "",
        "page_likes": (page.get("likes") if isinstance(page, dict) else None) or "",
        "title": creative.get("title") or obj.get("creative_title") or obj.get("title") or "",
        "body": creative.get("body") or obj.get("creative_body") or obj.get("body") or "",
        "display_format": obj.get("display_format") or "",
        "start": obj.get("delivery_start_time") or obj.get("start") or "",
        "stop": obj.get("delivery_stop_time") or obj.get("stop") or "",
        "platforms": obj.get("publisher_platforms") or obj.get("platforms") or [],
        "creative": slim_creative(obj, creative),
    }
    return rec if rec["id"] else None


# ---------------------------------------------------------------- Stage 0

CATALOG_FORMATS = {"DPA", "DCO"}

def stage0(records):
    """Returns (groups, auto_drops). groups: list of {key, rep, members}."""
    groups = OrderedDict()
    auto_drops = []
    for rec in records:
        body_len = len(norm_text(rec["body"]))
        title_len = len(norm_text(rec["title"]))
        if body_len + title_len < 10:
            auto_drops.append({"id": rec["id"], "code": "EMPTY", "why": "no creative text", "rec": rec})
            continue
        if rec["display_format"] in CATALOG_FORMATS and body_len < 80:
            auto_drops.append({"id": rec["id"], "code": "GENERIC_CATALOG", "why": f"{rec['display_format']} filler, no hook", "rec": rec})
            continue
        key = group_key(rec)
        if not key:  # degenerate, keep individually
            key = f"__id__{rec['id']}"
        groups.setdefault(key, []).append(rec)
    # representative = earliest start (longest runner = most likely winner)
    grouped = []
    for key, members in groups.items():
        members.sort(key=lambda r: r["start"] or "9")
        rep = members[0]
        grouped.append({
            "key": key,
            "rep": rep,
            "variant_ids": [m["id"] for m in members],
            "variant_count": len(members),
        })
    return grouped, auto_drops


# ---------------------------------------------------------------- Stage 1 (LLM)

SYSTEM_PROMPT = (
    "You filter Meta Ad Library results for dropshipping niche research. "
    "Reply with JSON only, no prose."
)

def batch_prompt(niche, reps):
    lines = [
        f'Niche: "{niche}"',
        "For each ad, decide KEEP or DROP.",
        "KEEP only if the ad sells a product in (or directly adjacent to) the niche with a real creative hook (persona, pain/desire, demo, offer).",
        "Judge the hook, not the seller type: service/local-business ads with a real hook "
        "KEEP exactly like product ads; only hookless ones drop. Story/UGC ads with a clear "
        "pain hook KEEP — the hook is the data. "
        "DROP codes: IRRELEVANT (wrong category, keyword coincidence), "
        "BRAND_GENERIC (catalog filler like 'shop our collections / sale now on', no hook or angle), "
        "DUPLICATE (same offer and same angle — reworded copy still counts, keep the best one; "
        "but a different persona, angle, or product variant is NOT a duplicate, even from the same brand).",
        "Ads:",
    ]
    for r in reps:
        lines.append(
            f'- id={r["id"]} page="{r["page_name"][:60]}" '
            f'title="{(r["title"] or "")[:150]}" body="{(r["body"] or "")[:600]}"'
        )
    lines.append(
        'Return: {"results": [{"id": "<id>", "decision": "KEEP"|"DROP", '
        '"code": "KEEP|IRRELEVANT|BRAND_GENERIC|DUPLICATE", "why": "<=8 words>"}]}'
    )
    return "\n".join(lines)


def classify_batches(groups, niche, batch_size=10, limit=None, verbose=True):
    """LLM-classify group representatives. Returns (keeps, drops). IDs only."""
    from openai import OpenAI

    base, key, model = llm_config()
    if not key or not model:
        missing = [n for n, v in
                   [("OPENAI_API_KEY", key), ("OPENAI_MODEL", model)] if not v]
        raise SystemExit(
            f"[!] Missing {', '.join(missing)} — add to .env "
            f"(OPENAI_BASE_URL/OPENAI_API_KEY/OPENAI_MODEL). Got base_url='{base or '(default)'}'."
        )
    client_kwargs = {"api_key": key}
    if base:
        client_kwargs["base_url"] = base
    client = OpenAI(**client_kwargs)

    keeps, drops = [], []
    batches = [groups[i:i + batch_size] for i in range(0, len(groups), batch_size)]
    if limit:
        batches = batches[:limit]
    for bi, batch in enumerate(batches, 1):
        if verbose:
            print(f"[*] Classifying batch {bi}/{len(batches)} ({len(batch)} groups)...")
        try:
            resp = client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": batch_prompt(niche, [g["rep"] for g in batch])},
                ],
                response_format={"type": "json_object"},
                temperature=0,
            )
            data = json.loads(resp.choices[0].message.content or "{}")
            verdicts = {str(v.get("id")): v for v in data.get("results", []) if v.get("id")}
        except Exception as e:
            print(f"[!] Batch {bi} LLM error ({e}) — keeping batch (fail-open).")
            verdicts = {}
        for g in batch:
            v = verdicts.get(g["rep"]["id"])
            rep = g["rep"]
            entry = {
                "id": rep["id"],
                "page_name": rep["page_name"],
                "page_likes": rep.get("page_likes", ""),
                "title": rep["title"],
                "body": rep["body"],
                "display_format": rep.get("display_format", ""),
                "start": rep.get("start", ""),
                "stop": rep.get("stop", ""),
                "platforms": rep.get("platforms", []),
                "creative": rep.get("creative", {}),
                "variant_count": g["variant_count"],
                "variant_ids": g["variant_ids"],
                "code": (v or {}).get("code", "KEEP"),
                "why": (v or {}).get("why", "llm error, kept"),
            }
            if not v or (v.get("decision") == "KEEP"):
                keeps.append(entry)
            else:
                drops.append(entry)
    return keeps, drops


# ---------------------------------------------------------------- IO + main

def load_input(path):
    text = Path(path).read_text(encoding="utf-8", errors="ignore")
    if path.lower().endswith(".json"):
        data = json.loads(text)
        if isinstance(data, dict):
            for k in ("ads", "results", "data"):
                if isinstance(data.get(k), list):
                    data = data[k]
                    break
        return [r for r in (to_record(o) for o in data) if r]
    rows = list(csv.DictReader(text.splitlines()))
    return [r for r in (to_record(r_) for r_ in rows) if r]


def main():
    ap = argparse.ArgumentParser(description="Static dedupe for ad harvests (LLM review only with --llm).")
    ap.add_argument("--input", required=True, help="CSV or JSON harvest file")
    ap.add_argument("--niche", required=True, help="Niche, e.g. 'sleep earplugs'")
    ap.add_argument("--output", default="", help="Filtered JSON path (default: <input>.filtered.json)")
    ap.add_argument("--batch", type=int, default=10, help="Ads per LLM call")
    ap.add_argument("--model", default="", help="Override OPENAI_MODEL")
    ap.add_argument("--llm", action="store_true", help="Opt-in: LLM relevance review of group reps (needs .env creds)")
    ap.add_argument("--dry-run", action="store_true", help="Deprecated: static-only is now the default")
    ap.add_argument("--limit", type=int, default=0, help="Max LLM batches (testing)")
    ap.add_argument("--csv", action="store_true", help="Also write a slim CSV sidecar of keeps (JSON is the default output)")
    args = ap.parse_args()

    records = load_input(args.input)
    print(f"[*] Loaded {len(records)} ads from {args.input}")
    groups, auto_drops = stage0(records)
    dupes = sum(g["variant_count"] - 1 for g in groups)
    print(f"[*] Stage 0: {len(groups)} unique groups, {dupes} duplicates collapsed, "
          f"{len(auto_drops)} auto-dropped (EMPTY/CATALOG).")

    if not args.llm:
        keeps = [{**g["rep"], "variant_count": g["variant_count"],
                  "variant_ids": g["variant_ids"], "code": "UNREVIEWED", "why": "static-only"} for g in groups]
        drops = [{"id": d["id"], "page_name": d["rec"]["page_name"], "title": d["rec"]["title"],
                  "body": d["rec"]["body"], "variant_count": 1, "variant_ids": [d["id"]],
                  "code": d["code"], "why": d["why"]} for d in auto_drops]
    else:
        k, d = classify_batches(groups, args.niche, args.batch,
                                limit=args.limit or None)
        drops = d + [{"id": x["id"], "page_name": x["rec"]["page_name"], "title": x["rec"]["title"],
                      "body": x["rec"]["body"], "variant_count": 1, "variant_ids": [x["id"]],
                      "code": x["code"], "why": x["why"]} for x in auto_drops]
        keeps = k

    out = args.output or re.sub(r"\.(csv|json)$", "", args.input, flags=re.I) + ".filtered.json"
    payload = {
        "niche": args.niche,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "stats": {
            "raw": len(records),
            "unique_groups": len(groups),
            "duplicates_collapsed": dupes,
            "kept": len(keeps),
            "dropped": len(drops),
            "total_variant_ads_kept": sum(x.get("variant_count", 1) for x in keeps),
        },
        "keeps": keeps,
        "drops": drops,
    }
    Path(out).write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    # Optional slim CSV sidecar of keeps (JSON is the pipeline output)
    msg = f"[+] Kept {len(keeps)} / dropped {len(drops)} (raw {len(records)}). Wrote {out}"
    if args.csv:
        csv_out = re.sub(r"\.json$", "", out) + ".csv"
        with open(csv_out, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=["id", "page_name", "title", "body",
                                              "display_format", "start", "link_url",
                                              "variant_count", "variant_ids", "code", "why"])
            w.writeheader()
            for x in keeps:
                w.writerow({k: (json.dumps(v) if isinstance(v, list) else v)
                            for k, v in {**x, "link_url": (x.get("creative") or {}).get("link_url", "")}.items() if k in
                            ("id", "page_name", "title", "body", "display_format", "start", "link_url",
                             "variant_count", "variant_ids", "code", "why")})
        msg += f" + {csv_out}"
    print(msg)


if __name__ == "__main__":
    main()
