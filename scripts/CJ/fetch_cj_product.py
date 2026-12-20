"""CJ Product search tool in Python.

Usage:
  python3 scripts/CJ/fetch_cj_product.py "loop earplugs"
  python3 scripts/CJ/fetch_cj_product.py "earplugs" "noise reduction earplugs" --limit 20
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
import requests

from cj_client import init_cj_client, cjRequest, redact

def strip_html(s=""):
    if not s:
        return ""
    s = re.sub(r"<[^>]*>", " ", s)
    return re.sub(r"\s+", " ", s).strip()

def extract_products(data):
    if not data:
        return []
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        if isinstance(data.get("list"), list):
            return data["list"]
        if isinstance(data.get("content"), list):
            lst = []
            for item in data["content"]:
                if isinstance(item, dict):
                    if isinstance(item.get("productList"), list):
                        lst.extend(item["productList"])
                    elif item.get("id") or item.get("productId") or item.get("nameEn") or item.get("sku"):
                        lst.append(item)
            return lst
        if isinstance(data.get("productList"), list):
            return data["productList"]
    return []

def parse_price(raw):
    if raw is None:
        return None
    if isinstance(raw, (int, float)):
        return float(raw)
    str_val = str(raw).strip()
    if not str_val:
        return None
    match = re.search(r"([0-9]+(?:\.[0-9]+)?)", str_val)
    if match:
        try:
            return float(match.group(1))
        except ValueError:
            return None
    return None

def main():
    parser = argparse.ArgumentParser(description="Search CJ Dropshipping catalog by keyword(s)")
    parser.add_argument("keywords", nargs="*", help="Search keywords")
    parser.add_argument("--limit", type=int, default=20, help="Results limit per keyword")
    parser.add_argument("--slug", help="Slug for output directory")
    parser.add_argument("--no-images", action="store_true", help="Skip downloading product images")
    args = parser.parse_args()

    init_cj_client()

    search_keywords = args.keywords if args.keywords else ["loop earplugs"]
    query = " ".join(search_keywords)
    slug_raw = args.slug if args.slug else query
    slug = re.sub(r"[^a-z0-9]+", "_", slug_raw.lower()).strip("_")
    limit = min(max(1, args.limit), 100)

    print(f'Searching CJ Dropshipping for: "{query}" (limit: {limit}, slug: "{slug}")')

    by_id = {}
    for kw in search_keywords:
        try:
            print(f'Fetching CJ products for keyword: "{kw}"...')
            res = cjRequest("/product/listV2", params={"keyWord": kw, "page": 1, "size": limit})
            list_res = extract_products(res.get("data"))
            for p in list_res:
                pid = str(p.get("id") or p.get("productId") or p.get("pid") or "")
                if pid and pid not in by_id:
                    p_copy = dict(p)
                    p_copy["keyword"] = kw
                    by_id[pid] = p_copy
            print(f'  {len(list_res)} results for "{kw}"')
        except Exception as err:
            print(f'  Error searching "{kw}": {redact(str(err))}', file=sys.stderr)

    raw_list = list(by_id.values())

    candidates = []
    for p in raw_list:
        catalog_id = str(p.get("id") or p.get("productId") or "")
        title = strip_html(p.get("nameEn") or p.get("productNameEn") or p.get("productName") or p.get("title") or "")
        cost = parse_price(p.get("nowPrice")) or parse_price(p.get("sellPrice")) or parse_price(p.get("price"))
        image_url = p.get("bigImage") or p.get("productImage") or p.get("image") or ""

        candidates.append({
            "provider": "cj",
            "catalogId": catalog_id,
            "title": title,
            "cost": cost,
            "imageUrl": image_url,
            "localImagePath": None,
            "raw": {
                "sku": p.get("sku") or p.get("productSku") or None,
                "inventory": p.get("warehouseInventoryNum") if p.get("warehouseInventoryNum") is not None else p.get("inventory"),
                "myProduct": bool(p.get("myProduct")),
                "sellPrice": p.get("sellPrice"),
                "nowPrice": p.get("nowPrice"),
                "keyword": p.get("keyword"),
                **p
            }
        })

    out_dir = Path("scripts/CJ/sourcing_output") / slug
    img_dir = out_dir / "images"
    img_dir.mkdir(parents=True, exist_ok=True)

    downloaded = 0
    if not args.no_images:
        for c in candidates:
            img_url = c["imageUrl"]
            if not img_url or not img_url.startswith("http"):
                continue
            try:
                parsed_url = requests.utils.urlparse(img_url)
                ext = Path(parsed_url.path).suffix.lower() or ".jpg"
                file_name = f"cj-{c['catalogId']}{ext}"
                dest = img_dir / file_name

                res = requests.get(img_url, timeout=15)
                if res.status_code == 200:
                    dest.write_bytes(res.content)
                    c["localImagePath"] = f"images/{file_name}"
                    downloaded += 1
            except Exception:
                pass

        if downloaded > 0:
            try:
                import subprocess
                subprocess.run(["python3", "scripts/to_webp.py", str(img_dir)], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                for c in candidates:
                    if c["localImagePath"]:
                        webp_rel = re.sub(r"\.(jpg|jpeg|png)$", ".webp", c["localImagePath"], flags=re.IGNORECASE)
                        webp_abs = out_dir / webp_rel
                        if webp_abs.exists():
                            c["localImagePath"] = webp_rel
            except Exception:
                pass

    search_path = out_dir / "cj-search.json"
    search_path.write_text(json.dumps({"code": 200, "message": "Success", "data": {"list": raw_list}}, indent=2), "utf-8")

    candidates_path = out_dir / "cj-candidates.json"
    candidates_path.write_text(json.dumps(candidates, indent=2), "utf-8")

    md_rows = []
    for i, c in enumerate(candidates):
        if c["localImagePath"]:
            img_md = f"![{c['catalogId']}](images/{Path(c['localImagePath']).name})"
        elif c["imageUrl"]:
            img_md = f"[remote]({c['imageUrl']})"
        else:
            img_md = "(no image)"
        cost_str = f"${c['cost']:.2f}" if c["cost"] is not None else "—"
        md_rows.append(f"| {i + 1} | {c['catalogId']} | {cost_str} | {c['title']} | {img_md} |")

    md = f'# CJ candidates — "{query}"\n\n| # | catalogId | cost | title | image |\n|---|-----------|------|-------|-------|\n' + "\n".join(md_rows) + '\n\nOpen `images/` files to visually compare against the reference product.\n'
    (out_dir / "cj-candidates.md").write_text(md, "utf-8")

    print(f"\nSaved to {out_dir}")
    print(f"  cj-search.json (raw, {len(candidates)} products)")
    print(f"  cj-candidates.json / cj-candidates.md")
    print(f"  images/ ({downloaded}/{len(candidates)} downloaded)")
    print("\nTop candidates:")
    for c in candidates[:10]:
        cost_str = f"${c['cost']:.2f}" if c["cost"] is not None else "—"
        local_str = f" — {c['localImagePath']}" if c["localImagePath"] else ""
        print(f"  [{c['catalogId']}] {cost_str} — {c['title']}{local_str}")

if __name__ == "__main__":
    main()
