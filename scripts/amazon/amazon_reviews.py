#!/usr/bin/env python3
"""Bounded Amazon review-text fetch (page 1 only, hard attempt cap).

Why this exists: scrape_amazon.get_reviews() loops ALL review pages with
`while True` retry loops in get_URL/extractPage -- it spins forever when
Amazon serves a CAPTCHA. This script fetches ONE page with max 3 attempts
and a hard timeout, then parses with the same BeautifulSoup hooks.

Usage:
    venv/Scripts/python scripts/amazon/amazon_reviews.py B0D4DFQTMJ --output amz_reviews_loop.json
"""
import argparse
import json
import re
import sys
import time
from pathlib import Path

import requests
from bs4 import BeautifulSoup

try:
    from my_fake_useragent import UserAgent
    _ua = UserAgent(family="chrome", os_family="windows")
    def _random_ua():
        return _ua.random()
except Exception:
    _FALLBACK = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                 "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
    def _random_ua():
        return _FALLBACK

MAX_ATTEMPTS = 3
TIMEOUT = 20


def fetch_page(url):
    """Fetch one review page. Returns (html, blocked_flag)."""
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            r = requests.get(url, headers={
                "User-Agent": _random_ua(),
                "Accept-Language": "en-US,en;q=0.9",
            }, timeout=TIMEOUT)
        except Exception as e:
            print(f"  attempt {attempt}: network error {e}", file=sys.stderr)
            time.sleep(2)
            continue
        low = r.text.lower()
        title = BeautifulSoup(r.text, "html.parser").title
        title_txt = title.get_text(strip=True).lower() if title else ""
        n_reviews = len(BeautifulSoup(r.text, "html.parser").find_all("div", {"data-hook": "review"}))
        if ("api-services-support" in r.text or "enter the characters you see below" in low
                or title_txt.startswith("sign in") or title_txt.startswith("robot check")
                or ("captcha" in low and n_reviews == 0)):
            print(f"  attempt {attempt}: bot-check page served, retrying...", file=sys.stderr)
            time.sleep(3)
            continue
        return r.text, False
    return None, True


def parse_reviews(html):
    soup = BeautifulSoup(html, "html.parser")
    divs = soup.find_all("div", {"data-hook": "review"})
    out = []
    for d in divs:
        def txt(hook=None, cls=None, tag="span"):
            el = d.find(tag, {"data-hook": hook}) if hook else d.find(tag, {"class": cls})
            return el.get_text(strip=True) if el else ""
        stars_raw = txt(hook="review-star-rating")
        m = re.search(r"([0-9.]+)", stars_raw)
        name_el = d.find("span", {"class": "a-profile-name"})
        out.append({
            "author": name_el.get_text(strip=True) if name_el else "",
            "stars": float(m.group(1)) if m else None,
            "title": txt(hook="review-title"),
            "date": txt(hook="review-date"),
            "body": d.find("span", {"data-hook": "review-body"}).get_text(" ", strip=True)
                    if d.find("span", {"data-hook": "review-body"}) else "",
            "verified": bool(d.find("span", {"data-hook": "avp-badge"})),
            "helpful": txt(hook="helpful-vote-statement"),
        })
    return out


def main():
    ap = argparse.ArgumentParser(description="Fetch Amazon review text, page 1 only")
    ap.add_argument("asin")
    ap.add_argument("--domain", default="com")
    ap.add_argument("--output", default=None)
    args = ap.parse_args()

    url = f"https://www.amazon.{args.domain}/dp/product-reviews/{args.asin}"
    print(f"fetching {url}", file=sys.stderr)
    html, blocked = fetch_page(url)
    if blocked or not html:
        print("BLOCKED: Amazon served bot-check on all attempts", file=sys.stderr)
        sys.exit(3)
    reviews = parse_reviews(html)
    print(f"parsed {len(reviews)} reviews from page 1", file=sys.stderr)
    payload = {"asin": args.asin, "url": url, "count": len(reviews), "reviews": reviews}
    if args.output:
        Path(args.output).write_text(json.dumps(payload, indent=1, ensure_ascii=False),
                                     encoding="utf-8")
        print(f"[+] Saved to {args.output}")
    else:
        print(json.dumps(payload, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
