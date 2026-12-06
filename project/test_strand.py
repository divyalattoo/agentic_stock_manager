# setup
import os
from pathlib import Path
from dotenv import load_dotenv

# strands framework
from strands import Agent
from strands.models.openai import OpenAIModel
from strands import tool
from strands_tools import calculator

# for tools
from datetime import datetime
from zoneinfo import ZoneInfo

# loading api key and model
env_path = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(dotenv_path=env_path)
MODEL_ID = os.getenv("GROQ_MODEL_ID", "openai/gpt-oss-120b")
print(f"Model  : {MODEL_ID}")
print(f"API key: {'set' if os.getenv('GROQ_API_KEY') else 'MISSING - set GROQ_API_KEY'}")

# Creating model
model = OpenAIModel(
    client_args={
        "api_key": os.getenv("GROQ_API_KEY"),
        "base_url": "https://api.groq.com/openai/v1",
        "max_retries":5,
    },
    model_id=MODEL_ID,
    params={
        "reasoning_effort":"low",
        "extra_body": {"include_reasoning": False},
    },
)

# Creating agent
agent = Agent(model=model, callback_handler=None)

# prompt 0
result = agent("Reply with 'Groq agent online' and nothing else.")
print(result)
print("Stop reason:", result.stop_reason)
print("Tokens used:", result.metrics.accumulated_usage)


# Giving agent a tool
# custom tool
@tool
def current_time(timezone: str = "Asia/Kolkata") -> str:
    """Get the current date and time in a given IANA timezone.

    Args:
        timezone: IANA timezone name, for example "Asia/Kolkata" or "America/New_York".
    """
    return datetime.now(ZoneInfo(timezone)).strftime("%A, %d %B %Y %I:%M %p %Z")

# giving agent the custom and pre built tool
# giving agent personality
agent = Agent(
    model=model,
    tools=[calculator, current_time],
    system_prompt=(
        "You are a friendly assistant."
        ),
    callback_handler=None,
)


# prompt 1
result = agent("What time is it right now in Bangalore and in New York?")
print(result)
print("Stop reason:", result.stop_reason)
print("Tokens used:", result.metrics.accumulated_usage)

# prompt 2
result = agent("What is 18% GST on a laptop that costs Rs 84,999? Give me the final price too.")
print(result)
print("Stop reason:", result.stop_reason)
print("Tokens used:", result.metrics.accumulated_usage)

