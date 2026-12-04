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

client = genai.Client()

interaction = client.interactions.create(
    model="gemma-4-31b-it",
    input= "what are the top reviews concerns and feedback from people with knee pain on existing solutions. use google search. format ecom ad hooks failed solutions",
    tools=[{"type": "google_search"}]
)

print(interaction.output_text)
