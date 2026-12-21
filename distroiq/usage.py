from distroiq import config


def cost_inr(input_tokens: int, output_tokens: int) -> float:
    """Price one call (or a whole run) in rupees from token counts."""
    usd = (input_tokens / 1_000_000) * (config.PRICE_IN_USD_PER_M) \
        + (output_tokens / 1_000_000) * config.PRICE_OUT_USD_PER_M
    return usd * config.USD_TO_INR


def summarize(messages) -> dict:
    calls = [m for m in messages if m.type == "ai" and m.usage_metadata]
    input_tokens = sum(m.usage_metadata["input_tokens"] for m in calls)
    output_tokens = sum(m.usage_metadata["output_tokens"] for m in calls)

    return {
        "model_calls": len(calls),
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "cost_inr": round(cost_inr(input_tokens, output_tokens), 4),
    }