#!/usr/bin/env python3
"""
AI Web Search Script

Usage:
    python3 scripts/google-ai-search.py "Your search query here"
    python3 scripts/google-ai-search.py "Your search query here" --output notes.json
"""
import argparse
import json
import sys
from pathlib import Path
from dotenv import load_dotenv
from google import genai

sys.path.append(str(Path(__file__).resolve().parents[1]))

"""Load .env from the project root."""
root_dir = Path(__file__).resolve().parents[1]
env_path = root_dir / ".env"
if env_path.exists():
    load_dotenv(dotenv_path=env_path)


def main():
    parser = argparse.ArgumentParser(description="Gemini AI web search with Google grounding")
    parser.add_argument("query", nargs="+", help="Search query")
    parser.add_argument("--output", help="Optional JSON file to save the answer")
    parser.add_argument("--model", default="gemma-4-31b-it", help="Gemini model name")
    args = parser.parse_args()

    query = " ".join(args.query)

    client = genai.Client()

    print("\nSearching Google and generating answer...")
    print(f"Query: {query}")

    try:
        interaction = client.interactions.create(
            model=args.model,
            input=query,
            tools=[{"type": "google_search"}],
        )
        output_text = interaction.output_text

        print("\n" + "=" * 60)
        print(f"QUERY: {query}")
        print("=" * 60)
        print(f"AI ANSWER:\n{output_text}")
        print("=" * 40)

        if args.output:
            with open(args.output, "w", encoding="utf-8") as f:
                json.dump({"query": query, "answer": output_text}, f, indent=2, ensure_ascii=False)
            print(f"\n[+] Saved answer to {args.output}")

    except Exception as e:
        print(f"\nAn error occurred: {e}", file=sys.stderr)
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
