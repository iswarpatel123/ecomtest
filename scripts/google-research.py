import sys
from google import genai
from google.genai import types
from pathlib import Path
from dotenv import load_dotenv
import time

sys.path.append(str(Path(__file__).resolve().parents[1]))

"""Load .env from the project root."""
root_dir = Path(__file__).resolve().parents[1]
env_path = root_dir / ".env"
if env_path.exists():
    load_dotenv(dotenv_path=env_path)

client = genai.Client(http_options={"api_version": "v1beta"})

# First interaction: request a research plan
plan_interaction = client.interactions.create(
    agent="antigravity-preview-09-2026",
    input="what are the top reviews concerns and feedback from people with knee pain on existing solutions. use google. format ecom ad hooks failed solutions",
    environment="remote",
    tools=[{"type": "google_search"},{"type": "url_context"}],
    service_tier="flex",
    model_config={
        "type": "deep-research",
        "thinking_summaries": "auto",
        "collaborative_planning": True,
    },
    background=True,
)

# Wait for and retrieve the plan
while (result := client.interactions.get(id=plan_interaction.id)).status != "completed":
    time.sleep(30)
# print(result.steps[-1].content[0].text)
print(result.output_text)
