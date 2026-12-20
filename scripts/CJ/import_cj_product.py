"""CJ Product import tool in Python."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
import requests

from cj_client import init_cj_client, cjRequest, redact

def parse_args():
    parser = argparse.ArgumentParser(description="Import CJ Dropshipping product")
    parser.add_argument("ids", nargs="*", help="Catalog product IDs")
    parser.add_argument("--verify", action="store_true", help="Verify product in My Products")
    parser.add_argument("--ids-flag", help="Comma-separated IDs")
    args = parser.parse_args()
    ids = list(args.ids)
    if args.ids_flag:
        ids.extend([i.strip() for i in args.ids_flag.split(",") if i.strip()])
    return list(dict.fromkeys(ids)), args.verify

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
                    elif item and isinstance(item, dict):
                        lst.append(item)
            return lst
        if isinstance(data.get("productList"), list):
            return data["productList"]
    return []

def normalize_image(raw):
    if not raw:
        return ""
    if isinstance(raw, list):
        return raw[0] if raw else ""
    if isinstance(raw, str):
        trimmed = raw.strip()
        if trimmed.startswith("[") and trimmed.endswith("]"):
            try:
                parsed = json.loads(trimmed)
                if isinstance(parsed, list) and parsed:
                    return parsed[0]
            except Exception:
                pass
        return trimmed
    return ""

def download_and_convert_images(bundle_dir, hero_url, gallery_urls, variant_list):
    img_dir = bundle_dir / "images"
    img_dir.mkdir(parents=True, exist_ok=True)

    url_to_local = {}
    count = 0

    def fetch_img(url, preferred_base):
        nonlocal count
        if not url or not isinstance(url, str) or not url.startswith("http"):
            return None
        if url in url_to_local:
            return url_to_local[url]
        try:
            parsed = requests.utils.urlparse(url)
            ext = Path(parsed.path).suffix.lower() or ".jpg"
            filename = f"{preferred_base}{ext}"
            dest = img_dir / filename

            res = requests.get(url, timeout=15)
            if res.status_code != 200:
                return None

            dest.write_bytes(res.content)
            rel_path = f"images/{filename}"
            url_to_local[url] = rel_path
            count += 1
            return rel_path
        except Exception:
            return None

    hero_local = fetch_img(hero_url, "hero") if hero_url else None
    gallery_locals = []
    for i, g_url in enumerate(gallery_urls or []):
        g_local = fetch_img(g_url, f"gallery-{i}")
        if g_local:
            gallery_locals.append(g_local)

    variant_locals = []
    for i, v in enumerate(variant_list or []):
        v_sku = re.sub(r"[^a-z0-9_-]", "_", str(v.get("sku") or f"var-{i}"))
        v_local = fetch_img(v.get("image"), f"variant-{v_sku}") if v.get("image") else None
        variant_locals.append(v_local)

    if count > 0:
        try:
            import subprocess
            subprocess.run(["python3", "scripts/to_webp.py", str(img_dir)], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            to_webp = lambda p: re.sub(r"\.(jpg|jpeg|png)$", ".webp", p, flags=re.IGNORECASE) if p else None
            return {
                "heroLocal": to_webp(hero_local),
                "galleryLocals": [to_webp(p) for p in gallery_locals],
                "variantLocals": [to_webp(p) for p in variant_locals],
                "downloaded": count,
            }
        except Exception:
            pass

    return {
        "heroLocal": hero_local,
        "galleryLocals": gallery_locals,
        "variantLocals": variant_locals,
        "downloaded": count,
    }

def main():
    init_cj_client()
    ids, verify = parse_args()

    if not ids:
        print("Usage: python3 scripts/CJ/import_cj_product.py <catalogId> [--verify]", file=sys.stderr)
        sys.exit(1)

    out_dir = Path("scripts/CJ/sourcing_output")
    out_dir.mkdir(parents=True, exist_ok=True)

    for catalog_id in ids:
        print(f"\nImporting CJ product: {catalog_id}{' (with account verification)' if verify else ''}...")

        try:
            add_res = cjRequest("/product/addToMyProduct", method="POST", body={"productId": catalog_id})
            print(f"  ✓ addToMyProduct succeeded")
        except Exception as err:
            if "1600000" in str(err) or "added to My Products" in str(err):
                print("  ✓ Product already in My Products (idempotent)")
            else:
                print(f"  ✗ addToMyProduct failed: {redact(str(err))}", file=sys.stderr)
                raise err

        print("  Fetching product details and variants...")
        details = None
        try:
            q_res = cjRequest("/product/query", params={"pid": catalog_id})
            details = q_res.get("data")
        except Exception as err:
            print(f"  Warning: product/query with pid failed: {redact(str(err))}")

        sku = details.get("productSku") or details.get("sku") if details else None
        if not details and sku:
            try:
                print(f"  Retrying product/query with productSku={sku}...")
                q_res = cjRequest("/product/query", params={"productSku": sku})
                details = q_res.get("data")
            except Exception as err:
                print(f"  Warning: product/query with sku failed: {redact(str(err))}")

        if not details:
            details = {}

        title = details.get("productNameEn") or details.get("productName") or details.get("nameEn") or details.get("title") or ""
        image = normalize_image(details.get("productImage") or details.get("bigImage") or "")
        gallery_images = details.get("productImageSet") or (details.get("productImage") if isinstance(details.get("productImage"), list) else [image] if image else [])
        variants_raw = details.get("variants") or details.get("variantList") or []
        variants = []
        for v in variants_raw:
            variants.append({
                "vid": v.get("vid") or v.get("variantId"),
                "sku": v.get("variantSku") or v.get("sku"),
                "title": v.get("variantKey") or v.get("variantKeyEn") or v.get("variantName") or v.get("properties"),
                "price": v.get("variantSellPrice") if v.get("variantSellPrice") is not None else (v.get("variantPrice") if v.get("variantPrice") is not None else v.get("sellPrice")),
                "image": v.get("variantImage"),
                "weight": v.get("variantWeight"),
                "inventory": v.get("inventory") if v.get("inventory") is not None else (v.get("totalInventoryNum") if v.get("totalInventoryNum") is not None else v.get("storageNum")),
                "inventories": v.get("inventories") or v.get("variantInventories"),
            })

        print("  Looking up account-local product ID (myProduct/query)...")
        my_product_item = None
        search_terms = [sku, catalog_id, title]
        for term in search_terms:
            if not term:
                continue
            try:
                my_res = cjRequest("/product/myProduct/query", params={"keyword": term})
                list_res = extract_products(my_res.get("data"))
                for item in list_res:
                    item_pid = str(item.get("productId") or item.get("id") or item.get("pid") or "")
                    item_sku = str(item.get("productSku") or item.get("sku") or item.get("spu") or "")
                    item_cat_id = str(item.get("sourceId") or item.get("catalogId") or "")
                    if (
                        item_pid == catalog_id or
                        item_cat_id == catalog_id or
                        (sku and item_sku == sku) or
                        (item.get("nameEn") and title and item.get("nameEn").strip().lower() == title.strip().lower())
                    ):
                        my_product_item = item
                        break
                if my_product_item:
                    break
            except Exception as err:
                print(f"  Warning: myProduct/query error: {redact(str(err))}")

        if not my_product_item:
            try:
                my_res = cjRequest("/product/myProduct/query", params={})
                list_res = extract_products(my_res.get("data"))
                for item in list_res:
                    item_pid = str(item.get("productId") or item.get("id") or item.get("pid") or "")
                    item_sku = str(item.get("productSku") or item.get("sku") or "")
                    if item_pid == catalog_id or (sku and item_sku == sku):
                        my_product_item = item
                        break
            except Exception:
                pass

        account_id = my_product_item.get("productId") or my_product_item.get("id") if my_product_item else catalog_id
        verified = bool(my_product_item)

        if verify and not verified:
            print(f"Verification failed: product {catalog_id} was not found in My Products list.", file=sys.stderr)
            sys.exit(1)

        print(f"  ✓ Account ID: {account_id} (verified in My Products: {'yes' if verified else 'no'})")

        print("  Downloading and converting all product & variant images to WebP...")
        bundle_dir = out_dir / f"imported_cj_{account_id}"
        bundle_dir.mkdir(parents=True, exist_ok=True)

        img_result = download_and_convert_images(bundle_dir, image, gallery_images, variants)

        variants_with_local = []
        for i, v in enumerate(variants):
            v_copy = dict(v)
            v_copy["imageLocal"] = img_result["variantLocals"][i] if i < len(img_result["variantLocals"]) else None
            variants_with_local.append(v_copy)

        full_imported = {
            "provider": "cj",
            "catalogId": catalog_id,
            "accountId": account_id,
            "title": title,
            "sku": sku,
            "image": image,
            "imageLocal": img_result["heroLocal"],
            "galleryImages": gallery_images,
            "galleryImagesLocal": img_result["galleryLocals"],
            "description": details.get("description", ""),
            "variants": variants_with_local,
            "rawDetails": details,
            "myProduct": my_product_item,
            "importedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }

        bundle_product_file = bundle_dir / "product.json"
        bundle_product_file.write_text(json.dumps(full_imported, indent=2), "utf-8")

        root_product_file = out_dir / f"imported_cj_{account_id}.json"
        root_product_file.write_text(json.dumps(full_imported, indent=2), "utf-8")

        print(f"  ✓ Saved imported product bundle to: {bundle_dir}")
        print(f"    ├── product.json")
        print(f"    └── images/ ({img_result['downloaded']} WebP images downloaded)")
        print(f"  [{catalog_id} -> {account_id}] \"{title}\" ({len(variants)} variants)")

if __name__ == "__main__":
    import time
    main()
