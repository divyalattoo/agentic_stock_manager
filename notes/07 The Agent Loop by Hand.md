# The Agent Loop by Hand

> An agent loop sends the whole conversation and the tool menu to the model, runs whatever tools the model requests, appends the results tagged with each request's id, and repeats until the model replies without a tool call or a step cap is reached.

Sessions covered: 2026-12-06 (Lesson 2.1 and the questions about what the model returns).

---

## Before You Read: What a Tool Is

The loop runs **tools**. A tool is a Python function the model may request by name. The model never sees the code; it sees a tool definition with three parts: the **name**, a **description** (from the docstring), and the **arguments** as JSON Schema (from the type hints). DistroIQ's tool is `stock_health(status, brand, limit)`, which classifies SKUs as fast, slow, non_moving, dead or new and returns JSON. How tools are written, and the rules they follow, is covered in the next note, Tools and the First Agent. For this note, one fact is enough: the loop sends tool definitions to the model, the model replies with a request naming a tool and its arguments, and your code runs it.

## Why This Exists

`create_agent` hides the loop. Writing it by hand shows exactly what an agent is and answers a common interview question: what happens between "the model asks for a tool" and "the answer"?

## Mental Model

```
messages = [system prompt, user question]
repeat at most MAX_STEPS times:
    reply = model(messages + tool menu)
    add reply to messages
    if reply has no tool calls: done, reply is the answer
    for each tool call: run it in YOUR code, add the result tagged with the call's id
cap reached: stop with an honest "could not finish"
```

The analyst analogy: an analyst (the model) cannot open the warehouse system; you can. The analyst writes "please run report X with filter dead"; you run it and hand over the printout; the analyst reads it and asks for another, or writes the answer.

## How It Works

### A tool-calling reply contains a request, not data

On a step where the model needs information, the reply is only an order slip:

```python
AIMessage(
    content="",                         # nothing to say yet
    tool_calls=[{"name": "stock_health",
                 "args": {"status": "dead"},
                 "id": "fc_123"}],
)
```

No SKUs, no numbers. The data appears only when your code runs the tool and appends a `ToolMessage`. The model reads it on the next pass. That is why an agent needs a loop: one model call can only ask; using a tool takes at least two calls.

How `messages` grows:

| After | messages contains |
|---|---|
| Start | System, Human |
| Step 1 invoke | + AI with tool_calls (the request) |
| Step 1 tools run | + Tool result with id fc_123 (the data) |
| Step 2 invoke | model sees the data, may request more: + AI with tool_calls |
| Step 2 tools run | + Tool result |
| Step 3 invoke | + AI with text and no tool_calls: the loop stops |

### Why the model replies this way

Tool calling is trained into modern models. Model makers train on many examples where, given a tool menu and a question that needs data, the right output is a tool request. Internally the model writes special marker text; the provider's API recognises it and returns a structured `tool_calls` field; LangChain turns that into `AIMessage.tool_calls`. Your part is supplying the tools, running requests, returning results, and deciding when to stop. Not every model can do this well: small models ignore tools or call them badly.

Before native tool calling, the ReAct pattern did this by hand: the prompt asked the model to write `Action: ...` / `Action Input: ...` lines and the developer parsed the text, which broke whenever the model phrased it differently.

### What bind_tools does

```python
llm = get_llm().bind_tools(list(TOOLS.values()))
```

It returns a new model object that attaches the tool definitions (name, description, JSON Schema parameters, as built by `@tool`) to every request. Without it, the model has no menu and can never produce a tool call. The outer wrapping differs by provider (`"type": "function"` for OpenAI and Groq, `toolSpec` for Bedrock); the inner JSON Schema is the same.

`llm.invoke(messages)` returns an `AIMessage` with `.tool_calls` (a list, empty when answering), `.text`, `.type` (`"ai"`) and `.usage_metadata` (token counts for that step).

## Code

```python
TOOLS = {t.name: t for t in [stock_health]}   # lookup table AND allow-list
MAX_STEPS = 6


def run_tool(call: dict) -> str:
    """Run one requested tool call. Always returns text, never raises."""
    # Step 1: only tools in our toolbox can run.
    tool = TOOLS.get(call["name"])
    if tool is None:
        return json.dumps({"error": f"Unknown tool {call['name']!r}. Available: {', '.join(TOOLS)}"})
    # Step 2: tool.invoke validates arguments against the schema first; bad ones raise.
    try:
        return tool.invoke(call["args"])
    except Exception as e:
        return json.dumps({"error": f"Bad arguments for {call['name']}: {e}"})


def run_agent(question: str) -> list:
    llm = get_llm().bind_tools(list(TOOLS.values()))               # Step 1: the menu
    messages = [SystemMessage(SYSTEM_PROMPT), HumanMessage(question)]

    for step in range(1, MAX_STEPS + 1):
        reply = llm.invoke(messages)                               # Step 3: whole conversation
        messages.append(reply)
        print(f"[step {step}] model replied with {len(reply.tool_calls)} tool call(s)")

        if not reply.tool_calls:                                   # Step 4: answer, stop
            return messages

        for call in reply.tool_calls:                              # Step 5: fulfil requests
            result = run_tool(call)
            messages.append(ToolMessage(content=result, tool_call_id=call["id"], name=call["name"]))

    messages.append(AIMessage(f"I could not finish within {MAX_STEPS} steps, so I stopped."))
    return messages
```

1. `TOOLS` turns the requested name (text) into a function and doubles as an allow-list: a request for `delete_database` is refused.
2. `run_tool` never raises: an unknown tool or bad arguments become JSON errors the model can read. The loop must survive anything the model asks for.
3. `tool_call_id` links each result to its request. When the model makes parallel calls (several in one step), the ids keep results apart. A missing or wrong id makes the provider reject the next request.
4. The step cap stops a confused model from calling tools forever, burning money and rate limits.
5. `if tool is None`, not `if tool in None`: `is` checks identity; `in` checks membership and fails on `None` with "not iterable".

## The Details That Matter

- **Cost grows each step**, because every step re-sends the whole conversation, including earlier tool results. `usage_metadata["input_tokens"]` rises step by step.
- **The model never runs anything.** It returns a request; your code decides whether and how to run it. "The model asks, code decides", literally.
- The same question gave different behaviour in `ask.py` and `loop.py`. That was run-to-run variation, not the loop: both send the same prompt and messages.

## Connected Concepts

See: What Is an Agent (create_agent vs the hand-written loop), Tools and the First Agent, Temperature and Sampling, Structured Output (Lesson 2.2).
