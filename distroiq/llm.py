from langchain.chat_models import init_chat_model
from distroiq import config

SUPPORTED_PROVIDERS = ("groq", "bedrock")

def get_llm(provider:str | None = None):
    """Return a LangChain chat model for the chosen provider.

    provider: leave as None to use LLM_PROVIDER from config. Pass a value
    only when you deliberately want to override it (e.g. in a test).
    """

    provider = provider or config.LLM_PROVIDER

    if provider == "groq":
        return init_chat_model(
            config.GROQ_MODEL_ID,
            model_provider = "groq",
            temperature=0,
            max_retries = 5,
        )

    if provider == "bedrock":
        return init_chat_model(
            config.BEDROCK_MODEL_ID,
            model_provider="bedrock_converse",
            region_name=config.AWS_REGION,
            temperature=0,
        )

    raise ValueError(
        f"Unknown LLM_PROVIDER={provider!r}. "
        f"Use one of: {', '.join(SUPPORTED_PROVIDERS)}"
    )

if __name__ == "__main__":
    llm = get_llm()
    print(f"provider = {config.LLM_PROVIDER}")
    reply = llm.invoke("Reply with the single word: ready")
    print(f"reply    = {reply.text}")