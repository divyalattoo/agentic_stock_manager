# setup
import os
from pathlib import Path
from dotenv import load_dotenv

# Langchain framework
from langchain.agents import create_agent
from langchain.chat_models import init_chat_model
from langchain.tools import tool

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
model = init_chat_model(MODEL_ID, model_provider="groq", max_retries=5)

# Creating tool
@tool
def current_time(timezone: str = "Asia/Kolkata") -> str:
    """Get the current date and time in a given IANA timezone.

    Args:
        timezone: IANA timezone name, for example "Asia/Kolkata" or "America/New_York".
    """
    return datetime.now(ZoneInfo(timezone)).strftime("%A, %d %B %Y %I:%M %p %Z")

# Creating agent
agent = create_agent(model=model, tools=[current_time],system_prompt="You are a friendly assistant.")

# prompt 1
result = agent.invoke({"messages": [{"role": "user", "content": "What time is it right now in Bangalore and in New York?"}]})

# Print every message in the conversation: user -> AI (tool calls) -> tool results -> AI answer
for message in result["messages"]:
    print(f"{message.type}: {message.text}")