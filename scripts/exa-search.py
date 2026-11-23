#!/usr/bin/env python3
"""
Exa agent search - generic web research helper.

Usage:
    python3 scripts/exa-search.py "Find facebook page ID for loop earplugs"
    python3 scripts/exa-search.py "top DTC earplug brands running Meta ads" --effort low --output out.json

Env:
    EXA_API_KEY must be set in .env (project root) or environment.
"""
import argparse
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

root_dir = Path(__file__).resolve().parents[1]
env_path = root_dir / ".env"
if env_path.exists():
    load_dotenv(dotenv_path=env_path)


def main():
    parser = argparse.ArgumentParser(description="Exa agent search")
    parser.add_argument("query", nargs="+", help="Research query")
    parser.add_argument("--effort", default="minimal", help="Agent effort level")
    parser.add_argument("--output", help="Optional JSON file to save structured output")
    args = parser.parse_args()

    api_key = os.getenv("EXA_API_KEY")
    if not api_key:
        print("[!] EXA_API_KEY not set. Add it to .env in project root.", file=sys.stderr)
        sys.exit(1)

    from exa_py import Exa

    query = " ".join(args.query)
    exa = Exa(api_key=api_key)

    try:
        run = exa.agent.runs.create(
            query=query,
            output_schema={"type": "object"},
            effort=args.effort,
        )
        completed_run = exa.agent.runs.poll_until_finished(run.id)
        output = completed_run.output.structured if completed_run.output else None
    except Exception as e:
        print(f"[!] Exa request failed: {e}", file=sys.stderr)
        sys.exit(1)
    print(json.dumps(output, indent=2, ensure_ascii=False))

    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            json.dump({"query": query, "output": output}, f, indent=2, ensure_ascii=False)
        print(f"\n[+] Saved results to {args.output}")


if __name__ == "__main__":
    main()
