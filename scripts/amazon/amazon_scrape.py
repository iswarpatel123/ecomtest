#!/usr/bin/env python3
"""Amazon search scraper wrapper around amzpy with retry-on-empty.

Amzpy's search_products() sometimes gets a hollow page from Amazon
(status 200, zero containers). This wrapper retries with a fresh
session until containers parse or attempts run out.

Usage:
    venv/Scripts/python scripts/amazon/amazon_scrape.py "sleep earplugs" --pages 2 --output amz_sleep.json
"""
import argparse
import json
import sys
import time
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[1]))

from amzpy import AmazonScraper
from amzpy.parser import parse_search_page


def search_with_retry(query, max_pages=1, attempts=4, country_code="com"):
    base_url = f"https://www.amazon.{country_code}"
    last_n = 0
    for i in range(1, attempts + 1):
        scraper = AmazonScraper(country_code=country_code)  # fresh session/UA each try
        url = f"{base_url}/s?k={query.replace(' ', '+')}"
        all_products, seen = [], set()
        page_url, page = url, 1
        while page_url and page <= max_pages:
            resp = scraper.session.get(page_url)
            if not resp or not resp.text:
                break
            from amzpy.parser import parse_pagination_url
            products = parse_search_page(resp.text, base_url, country_code=country_code)
            for p in products:
                if p.get("asin") and p["asin"] not in seen:
                    seen.add(p["asin"])
                    all_products.append(p)
            if page >= max_pages:
                break
            page_url = parse_pagination_url(resp.text, base_url)
            page += 1
            time.sleep(3)
        last_n = len(all_products)
        print(f"attempt {i}/{attempts}: {last_n} products")
        if last_n:
            return all_products
        time.sleep(5)
    print(f"warning: hollow pages on all attempts (last parse: {last_n})", file=sys.stderr)
    return []


def main():
    ap = argparse.ArgumentParser(description="Amazon search scrape with retry-on-empty")
    ap.add_argument("query", help="search query, e.g. 'sleep earplugs'")
    ap.add_argument("--pages", type=int, default=1)
    ap.add_argument("--attempts", type=int, default=4)
    ap.add_argument("--output", default=None)
    args = ap.parse_args()

    products = search_with_retry(args.query, args.pages, args.attempts)
    print(f"total: {len(products)} unique products")
    for p in products[:10]:
        print(f"  {p.get('asin')} | {(p.get('title') or '')[:70]} | "
              f"{p.get('currency', '')}{p.get('price')} | rating {p.get('rating')} | reviews {p.get('reviews_count')}")
    if args.output:
        Path(args.output).write_text(json.dumps(products, indent=1, ensure_ascii=False), encoding="utf-8")
        print(f"[+] Saved {len(products)} products to {args.output}")


if __name__ == "__main__":
    main()
