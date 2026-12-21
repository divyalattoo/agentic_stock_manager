import os
from pathlib import Path
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent

load_dotenv(PROJECT_ROOT / ".env")

LLM_PROVIDER = os.getenv("LLM_PROVIDER", "groq").strip().lower()
GROQ_MODEL_ID = os.getenv("GROQ_MODEL_ID", "openai/gpt-oss-120b")
BEDROCK_MODEL_ID = os.getenv("BEDROCK_MODEL_ID", "openai.gpt-oss-120b-1:0")
AWS_REGION = os.getenv("AWS_REGION", "ap-southeast-2")


DB_PATH = PROJECT_ROOT / "data" / "distroiq.db"


PRICE_IN_USD_PER_M = float(os.getenv("PRICE_IN_USD_PER_M", "0.15"))
PRICE_OUT_USD_PER_M = float(os.getenv("PRICE_OUT_USD_PER_M", "0.75"))
USD_TO_INR = float(os.getenv("USD_TO_INR", "85"))