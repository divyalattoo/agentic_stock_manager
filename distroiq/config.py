import os
from pathlib import Path
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent

load_dotenv(PROJECT_ROOT / ".env")

LLM_PROVIDER = os.getenv("LLM_PROVIDER", "groq").strip().lower()
GROQ_MODEL_ID = os.getenv("GROQ_MODEL_ID", "openai/gpt-oss-120b")
BEDROCK_MODEL_ID = os.getenv("EDROCK_MODEL_ID", "openai.gpt-oss-120b-1:0")
AWS_REGION = os.getenv("AWS_REGION", "ap-southeast-2")


DB_PATH = PROJECT_ROOT / "data" / "distroiq.db"