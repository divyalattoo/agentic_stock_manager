# Tokens, Cost and the Context Window

> Models read and write tokens, not words; every call is billed as input tokens plus output tokens, output is several times dearer and generated one token at a time, and an agent loop re-sends the whole conversation each step, so tool-result size and answer length drive both cost and speed.

Sessions covered: 2026-12-07 to 2026-12-21 (Lesson 2.3, with measured runs). Course source: KB-02 §1 (building blocks).

---

## Why This Exists

Three things met earlier without explanation all come down to tokens: `usage_metadata` showing input growing each loop step, Groq's free-tier limit of about 8,000 tokens per minute and 200,000 per day per model, and tool rule 4 ("keep results small"). Tokens decide what an agent costs, how fast it answers, and how much it can see at once.

## Mental Model

### Tokens

A **tokenizer** (most use BPE, byte-pair encoding) splits text into chunks from a fixed vocabulary. Rule of thumb: 1 token is about 4 characters of English, about three quarters of a word; 1,000 words is about 1,300 tokens. Hindi or Tamil need more tokens for the same meaning. An ID like `SKU044` is two or three tokens, which is one reason models occasionally miswrite IDs.

### Input and output

| | Input tokens | Output tokens |
|---|---|---|
| What | Everything sent: system prompt, tool definitions, history, tool results | Everything the model writes, including hidden reasoning |
| Speed | Read in parallel: fast | Generated one at a time: slow |
| Price | Lower | Several times higher |

> Shorter answers are the biggest speed lever. Smaller inputs are the biggest cost lever when an agent loops.

**Reasoning tokens**: gpt-oss is a reasoning model. Its hidden thinking is billed as output. `reasoning_effort="low"` (used in Section 1) reduces it.

### The context window

The maximum tokens one call can hold, input and answer together:

```
system prompt
tool definitions (the JSON Schema menu)     <- sent every step
conversation history
tool results                                <- grows every step
the model's answer (output)
```

gpt-oss-120b holds about 131,000 tokens. The binding limit on the free tier is the rate limit (about 8,000 tokens per minute), not the window. A single request over 8,000 tokens fails with `Request too large ... (TPM)`, and waiting does not help.

## How It Works: Cost Maths

```
cost = input_tokens / 1,000,000 x input price  +  output_tokens / 1,000,000 x output price
```

Course example (KB-02): 10,000 chats/day x (1,500 in + 300 out) at $1/M in and $4/M out gives $15 + $12 = $27/day, about $810/month. Adding a 3,000-token policy to every prompt roughly triples the input bill: anything added to every prompt is multiplied by every call.

## Code

Prices are settings, not code (`config.py`, placeholders until real prices are set in `.env`):

```python
PRICE_IN_USD_PER_M = float(os.getenv("PRICE_IN_USD_PER_M", "0.15"))
PRICE_OUT_USD_PER_M = float(os.getenv("PRICE_OUT_USD_PER_M", "0.75"))
USD_TO_INR = float(os.getenv("USD_TO_INR", "85"))
```

`distroiq/usage.py` measures from what the provider reports, rather than estimating:

```python
def cost_inr(input_tokens: int, output_tokens: int) -> float:
    usd = (input_tokens / 1_000_000) * config.PRICE_IN_USD_PER_M \
        + (output_tokens / 1_000_000) * config.PRICE_OUT_USD_PER_M
    return usd * config.USD_TO_INR


def summarize(messages) -> dict:
    # Only AI messages are model calls; human and tool messages cost nothing themselves.
    calls = [m for m in messages if m.type == "ai" and m.usage_metadata]
    input_tokens = sum(m.usage_metadata["input_tokens"] for m in calls)
    output_tokens = sum(m.usage_metadata["output_tokens"] for m in calls)
    return {"model_calls": len(calls), "input_tokens": input_tokens,
            "output_tokens": output_tokens, "cost_inr": round(cost_inr(input_tokens, output_tokens), 4)}
```

1. It takes only a message list, so it works for the hand-written loop and for `create_agent` alike.
2. `loop.py` also times each call with `time.perf_counter()` and prints per-step tokens.
3. `with_structured_output(Form, include_raw=True)` returns `{"parsed": ..., "raw": AIMessage}`, so a workflow call's token counts can be read from `raw.usage_metadata`.

## In Practice: Measured Runs

| Run | Calls | Input | Output | Cost (placeholder prices) | Notes |
|---|---|---|---|---|---|
| Agent, "which stock is stuck?" | 2 | 1,678 | 558 | Rs 0.057 | Step 1 input 502 = fixed cost per step; step 2 input 1,176 |
| Agent, "25 biggest fast SKUs" | 2 | 3,504 | 975 | Rs 0.107 | Tool result 6,210 chars, about 2,450 tokens |
| Workflow, `plan.py` | 1 | 772 | 704 (322 reasoning) | about Rs 0.055 | Covered all 7 stuck SKUs; the agent covered 4 |

What the numbers showed:

1. **A fixed cost per step.** Step 1 input was 502 tokens for every question: system prompt, tool definition and question.
2. **The loop re-sends everything.** Step 2 input = step 1 input + the model's step-1 message + the tool result.
3. **JSON costs more tokens than the 4-characters rule suggests**: about 3.2 characters per token for one result and 2.5 for a number-heavy one.
4. **Output dominates cost even with fewer tokens**: 975 output tokens cost more than 3,504 input tokens, because output is priced about five times higher.
5. **A workflow is not automatically cheaper in total**, but it is cheaper per unit of useful work: half the input, one call, all SKUs covered.
6. **Hidden reasoning was 46% of the workflow's output.** Billed, invisible, and adjustable with `reasoning_effort`.
7. **Rate limits bite before the window.** One 3,500-token question means about two such questions per minute on the free tier, across all users.

Business projection, from one question at Rs 0.057: 8 users x 20 questions/day gives Rs 9.12/day, about Rs 237/month at 26 working days. Caveats: placeholder prices, one question is not an average (the second run cost twice as much), and more tools and memory will raise it.

## Tradeoffs: How to Keep Tokens Down

| Lever | Where used |
|---|---|
| Small, filtered tool results | `limit` clamp and `status` filter in `stock_health` |
| Fewer model calls | Workflow for fixed steps (`plan.py`) |
| Send only what a decision needs | `keep` fields in `choose_actions` |
| Shorter answers | "Keep answers short" in the system prompt |
| Trim or summarise history | Module 3 |
| Cache repeated answers | Module 9 |
| Cheaper model or lower reasoning for easy steps | Module 9 (routing) |

## The Details That Matter

A tool result stays in the conversation history. In a multi-turn chat (Module 3), a 2,450-token result is re-sent with every follow-up question, which is why memory must trim or summarise old tool results.

## Connected Concepts

See: The Agent Loop by Hand, Workflow vs Agent, Temperature and Sampling, Memory (Module 3), Production harness and routing (Module 9).
