#!/usr/bin/env python3
"""Reddit voice-of-customer scrape via PRAW (read-only, OAuth).

Creds from env (.env):
    REDDIT_CLIENT_ID, REDDIT_CLIENT_SECRET, REDDIT_USER_AGENT

Usage:
    venv/Scripts/python scripts/reddit/reddit_scrape.py "earplugs sleep" --subreddits AskReddit sleep --limit 20 --output reddit_sleep.json
    venv/Scripts/python scripts/reddit/reddit_scrape.py "Loop Earplugs" --mode subreddit --subreddits tinnitus misophonia --limit 20
"""
import argparse
import json
import os
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[1]))
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")


def get_reddit():
    import praw
    cid = os.getenv("REDDIT_CLIENT_ID", "")
    secret = os.getenv("REDDIT_CLIENT_SECRET", "")
    ua = os.getenv("REDDIT_USER_AGENT", "market-research/1.0")
    if not cid or not secret:
        print("error: set REDDIT_CLIENT_ID and REDDIT_CLIENT_SECRET in .env "
              "(create a script-type app at https://www.reddit.com/prefs/apps/)",
              file=sys.stderr)
        sys.exit(2)
    return praw.Reddit(client_id=cid, client_secret=secret, user_agent=ua)


def submission_to_dict(s, max_comments=50):
    s.comments.replace_more(limit=0)
    comments = []
    for c in s.comments.list()[:max_comments]:
        try:
            comments.append({"author": str(c.author), "score": c.score,
                             "body": c.body[:2000]})
        except Exception:
            continue
    return {"id": s.id, "subreddit": str(s.subreddit), "title": s.title,
            "score": s.score, "num_comments": s.num_comments,
            "url": f"https://www.reddit.com{s.permalink}",
            "selftext": (s.selftext or "")[:3000], "comments": comments}


def main():
    ap = argparse.ArgumentParser(description="Reddit VOC scrape (PRAW)")
    ap.add_argument("query", help="search keywords")
    ap.add_argument("--subreddits", nargs="+",
                    default=["sleep", "tinnitus", "misophonia", "autism", "ADHD",
                             "concerts", "motorcycles", "Hunting", "audiophile"],
                    help="subreddits to search (or to pull hot from with --mode subreddit)")
    ap.add_argument("--mode", choices=["search", "subreddit"], default="search",
                    help="search: keyword search per subreddit; subreddit: hot posts mentioning query")
    ap.add_argument("--limit", type=int, default=15)
    ap.add_argument("--comments", type=int, default=30)
    ap.add_argument("--output", default=None)
    args = ap.parse_args()

    reddit = get_reddit()
    out, seen = [], set()
    for sub in args.subreddits:
        try:
            sr = reddit.subreddit(sub)
            results = (sr.search(args.query, limit=args.limit) if args.mode == "search"
                       else sr.hot(limit=args.limit * 2))
            n = 0
            for s in results:
                if args.mode == "subreddit" and args.query.lower() not in (
                        s.title + " " + (s.selftext or "")).lower():
                    continue
                if s.id in seen:
                    continue
                seen.add(s.id)
                out.append(submission_to_dict(s, args.comments))
                n += 1
                if n >= args.limit:
                    break
            print(f"r/{sub}: {n} threads")
        except Exception as e:
            print(f"r/{sub}: error {e}", file=sys.stderr)
    print(f"total: {len(out)} threads")
    if args.output:
        Path(args.output).write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
        print(f"[+] Saved to {args.output}")


if __name__ == "__main__":
    main()
