# Tools and the First Agent

> A tool is a function the model can request by name; the model sees only its name, description and argument schema, so those are written for the model, and the tool must return JSON, never crash, clamp what the model chooses, and keep its output small.

Sessions covered: 2026-12-06 (Lesson 1.4, trace analysis, the architecture discussion, the brand and grounding fixes).

---

## Why This Exists

`compute_stock_health` produces correct facts, but a model cannot call Python directly. A tool wraps the function in a contract the model understands, and an agent connects the model, the tools and the instructions.

## Mental Model

### The four layers

```
4. AGENT (ask.py)            role, policy and behaviour across all tools
3. TOOL ADAPTER (@tool)      contract with the model: name, description, schema;
                             clamps inputs, turns errors into JSON, trims output
2. BUSINESS LOGIC            the truth: classification, money, brand lookup;
   (compute_stock_health)    knows nothing about models; testable without AI
1. DATA ACCESS (db.py)       how to reach the database, in one place
```

Logic is separate from the tool because the agent is not its only user: the API and UI (Module 9), the weekly brief agent (Module 7), and tests and evals (Module 8) all call it. The logic is the product; the tool is one adapter onto it. Web applications use the same split: logic in a service layer, a thin route on top.

### Who opens the database connection

Each call to `compute_stock_health` opens and closes its own connection, so ten tool calls open ten connections. With SQLite that is microseconds (opening a file). Open-per-call is the safest pattern: every connection is closed (`try/finally`), and parallel tool calls never share one connection, which matters because SQLite connection objects are not safe to share across threads by default. The tool itself should not open connections, or database code would leak into layer 3 and every other caller would repeat it.

With PostgreSQL, opening a connection is slow (network plus login). The standard answer is a **connection pool** created at startup, from which each call borrows. Because everything goes through `connect()`, adopting a pool changes one file. An alternative design is to pass the connection in (`compute_stock_health(conn, brand)`), called **dependency injection**, which makes testing with a separate database easy.

## How It Works

### What the model sees

| The model sees | Comes from | So write it for the model |
|---|---|---|
| Name | Function name | Clear and specific |
| Description | Docstring above `Args:` | When to use it, what it returns |
| Arguments with types and meanings | Type hints and `Args:` lines | Allowed values spelled out |

The `@tool` decorator builds this when the file is imported, not when the function is called. That is why a mistake in the tool's definition blocks importing anything from the same file. The result is **JSON Schema**, the same format OpenAI, Groq, Bedrock (`toolSpec`) and MCP (`inputSchema`) use:

| Python | JSON Schema |
|---|---|
| `status: Literal["fast", ...] \| None = None` | `enum` of allowed values, plus `null`, default `null` (optional) |
| `limit: int = 10` | `"type": "integer", "default": 10` |
| `Args:` line | the argument's `"description"` |

`stock_health.args` reads the stored schema; `json.dumps(..., indent=2)` only displays it.

### Four tool rules

1. Return JSON, so the model reads structured facts.
2. Never raise. A crash ends the run; an error message lets the model correct itself.
3. Clamp what the model chooses: a request for `limit=100` is capped at 25.
4. Keep results small. The full result is about 11,000 characters; Groq's free tier allows about 8,000 tokens per minute.

## Code

### The tool (layer 3)

```python
Status = Literal["fast", "slow", "non_moving", "dead", "new"]


@tool(parse_docstring=True)
def stock_health(status: Status | None = None, brand: str | None = None, limit: int = 10) -> str:
    """Classify the distributor's SKUs by how well they sell and show the money tied up in stock.

    Use this for questions about dead, non-moving, slow or fast stock, stock value,
    days of cover, or which SKUs to clear, return to the company or stop reordering.

    Args:
        status: Only list SKUs with this status. Leave empty to list all statuses.
        brand: Only one brand, by name or ID, e.g. "CleanWave" or "BR02". Leave empty for all brands.
        limit: How many SKUs to list, largest stock value first (1-25).
    """
    try:
        limit = max(1, min(int(limit), 25))                      # rule 3: clamp
        result = compute_stock_health(brand)                     # code computes
        skus = [s for s in result["skus"] if status is None or s["status"] == status]
        skus.sort(key=lambda s: s["stock_value_inr"], reverse=True)
        return json.dumps({                                      # rules 1 and 4
            "as_of": result["as_of"], "rule": result["rule"], "summary": result["summary"],
            "skus_matching": len(skus), "skus": skus[:limit],
        })
    except ValueError as e:                                      # rule 2: expected problems
        return json.dumps({"error": str(e)})
    except Exception as e:                                       # rule 2: anything else, no internals
        return json.dumps({"error": f"stock_health failed: {type(e).__name__}"})
```

1. `parse_docstring=True` requires every argument to have an `Args:` line in this format, and every documented argument to exist in the signature.
2. `Literal` becomes an enum, so the model cannot invent `status="stuck"`.
3. The tool adds no logic: all maths stays in the tested function.

### The agent (layer 4)

```python
SYSTEM_PROMPT = """You are DistroIQ, an operations analyst for an FMCG distributor in Bengaluru.
...
Rules:
- Every number you state must be copied exactly from a tool result.
  Never add, subtract, average or work out percentages yourself.
- "Stuck", "blocked" or "not moving" stock means BOTH dead and non_moving SKUs.
- If a tool says something does not exist (a brand, SKU or salesman), tell the user that
  directly and stop. Never answer a different question instead.
- If no tool can answer the question, say so plainly instead of guessing.
..."""

agent = create_agent(model=get_llm(), tools=[stock_health], system_prompt=SYSTEM_PROMPT)
result = agent.invoke({"messages": [{"role": "user", "content": question}]})
```

1. `invoke` takes the starting state, a dictionary with a `messages` list (a list because a conversation is a list; memory in Module 3 will carry earlier turns).
2. It returns the same shape with every step appended: Human, AI with tool calls, Tool result, ..., final AI with no tool calls.
3. `sys.argv[1:]` holds the words typed after the command; `" ".join(...)` rebuilds the question, and `or` supplies a default when nothing was typed.

## The Details That Matter

### Reading a trace

A trace shows what the model decided (`MODEL : calls ...`), what the code returned (`TOOL : ...`), and the answer. Every number in the answer must be traceable to a tool result. A number that is not is a hallucination.

### Failures observed, and their fixes

| Test | What happened | Root cause | Fix and layer |
|---|---|---|---|
| Default question | Total "Rs 13,128" (truth 14,128) and an invented "9% of inventory"; "stuck" read as dead only | Model did arithmetic despite the rule; business vocabulary unknown | Share percentages computed in code (2); stricter prompt and "stuck" definition (4) |
| "How healthy is CleanWave's stock?" | Passed the name; error listed codes only; model guessed BR01 | The error message lacked what the model needed | Logic accepts names (2); argument renamed `brand` and described (3) |
| "Dead stock of Dettol?" | After "unknown brand", answered a different question and invented Dettol advice | Model works around errors unless told not to | Clear "we do not carry it" error (2); "tell the user and stop" rule (4) |
| S05 skipped days | Honest refusal | Working as designed: no tool covers it | None |
| "List 100 fast SKUs" | Clamped; said only 22 exist | Working as designed | None |

After the fixes: CleanWave took one call with correct figures; Dettol got "we do not carry a brand called Dettol". The stuck question passed once and failed on another run.

### The triage method for any agent bug

Read the trace, find the first wrong step, fix the layer that owns it:

| First wrong step | Layer to fix |
|---|---|
| Wrong tool or no tool | 3 (description), then 4 (prompt glossary) |
| Right tool, bad arguments | 3 (schema) and 2 (accept what users naturally say) |
| The tool's numbers are wrong | 2 (test without the model) |
| Unhelpful error or too much data | 3, plus the error text in 2 |
| Correct output, misused by the model | 4, plus return the figures it was tempted to compute (3) |

> A code fix is deterministic; a prompt fix is probabilistic. If a fix can be made in code, make it in code. Use the prompt for judgement and behaviour.

After any fix, re-run the failing test and the earlier ones (regression testing). A prompt fix that worked once has only been observed once.

### Errors are prompts too

An error message is read by the model. If it does not contain what the model needs to correct the mistake (brand names, not only codes), the model guesses.

## Tradeoffs

| Aspect | Detail |
|---|---|
| Fix in prompt | Quick, flexible, but followed only most of the time |
| Fix in code | Reliable every time and for every caller; requires a tool change |
| Strong prompt rules | Can overcorrect: after "never compute", the model omitted totals it was allowed to copy |

## Connected Concepts

See: What Is an Agent (create_agent vs the hand-written loop), Stock Health Business Logic, The Agent Loop by Hand, Temperature and Sampling.
