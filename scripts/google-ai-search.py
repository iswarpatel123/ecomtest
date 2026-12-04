#!/usr/bin/env python3
"""
AI Web Search Script

Usage:
    python3 scripts/ai-web-search.py "Your search query here"
    # Or run without args for interactive input
    python3 scripts/ai-web-search.py
"""
import sys
from google import genai
from google.genai import types
from pathlib import Path
from dotenv import load_dotenv

sys.path.append(str(Path(__file__).resolve().parents[1]))

"""Load .env from the project root."""
root_dir = Path(__file__).resolve().parents[1]
env_path = root_dir / ".env"
if env_path.exists():
    load_dotenv(dotenv_path=env_path)

def ask_gemini_with_search(query: str, output: str | None = None, model: str = "gemma-4-26b-a4b-it"):
    # 1. Initialize the client. It automatically grabs GEMINI_API_KEY from your environment.
    client = genai.Client()

    if not query.strip():
        print("Query cannot be empty.")
        return

    print("\nSearching Google and generating answer...")
    print(f"Query: {query}")
    query = query + " Use web search"

    try:
        # 2. Call the API using the standard flash model and enable Google Search grounding
        # response = client.models.generate_content(
        #     model=model,
        #     contents=query,
        #     config=types.GenerateContentConfig(
        #         tools=[types.Tool(google_search=types.GoogleSearch())],
        #     ),
        # )

        response = client.interactions.create(
            model=model,
            input= query,
            tools=[{"type": "google_search"},{"type": "url_context"}]
        )

        # 3. Print the query back out and show the AI's final answered text
        print("\n" + "="*60)
        print(f"QUERY: {query}")
        print("="*60)
        print(f"AI ANSWER:\n{response.output_text}")
        print("="*40)

        if output:
            import json
            with open(output, "w", encoding="utf-8") as f:
                json.dump({"query": query, "answer": response.output_text}, f, indent=2, ensure_ascii=False)
            print(f"\n[+] Saved answer to {output}")
        return response.text

    except Exception as e:
        print(f"\nAn error occurred: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    # gemma-4-26b-a4b-it
    import argparse
    parser = argparse.ArgumentParser(description="Gemini AI web search with Google grounding")
    parser.add_argument("query", nargs="*", help="Search query")
    parser.add_argument("--output", help="Optional JSON file to save the answer (for agent chaining)")
    parser.add_argument("--model", default="gemma-4-31b-it", help="Gemini model name")
    args = parser.parse_args()

    if args.query:
        # Strip a trailing --output value already handled by argparse; join the rest
        query = " ".join(args.query)
    else:
        query = input("Enter search query for Gemini: ")

    ask_gemini_with_search(query, output=args.output, model=args.model)
