# What Is an Agent: create_agent vs the Hand-Written Loop

> An agent is not a special object you have to create: it is a model, a set of tools, instructions, and a loop that runs them; `create_agent` packages those four for you, and writing the loop by hand shows what the package hides.

Sessions covered: 2026-12-06 (question raised between Lessons 2.1 and 2.2: "ask has create_agent, loop does not, plan does; are ask and loop the same thing?").

---

## Why This Exists

DistroIQ has three agent files that look different:

| Read in this order | File | Built with | Purpose |
|---|---|---|---|
| 1 | `distroiq/agents/loop.py` | A loop written by hand | The mechanism itself: exactly what happens between a question and an answer |
| 2 | `distroiq/agents/ask.py` | `create_agent` | The same agent using the shortcut, so attention goes to the agent's behaviour |
| 3 | `distroiq/agents/plan.py` | `create_agent` with `response_format` | An agent whose answer is a typed object that code can check |

The lessons were built in a different order (`ask.py` in Lesson 1.4, `loop.py` in Lesson 2.1), but the concepts read best mechanism first, shortcut second.

They are not three kinds of agent. `ask.py` and `loop.py` do the same job in two ways; `plan.py` uses the shortcut again because it needs a feature the hand-written loop lacks.

## Mental Model

```
agent = model + tools + instructions + a loop that runs them
```

`create_agent` is a function that assembles these four ingredients. In `loop.py` they are assembled by hand:

| Ingredient | ask.py (create_agent does it) | loop.py (written by hand) |
|---|---|---|
| Model | `model=get_llm()` | `get_llm()` |
| Tools (the menu) | `tools=[stock_health]` | `.bind_tools(list(TOOLS.values()))` |
| Instructions | `system_prompt=SYSTEM_PROMPT` | `SystemMessage(SYSTEM_PROMPT)` first in `messages` |
| The loop | Hidden inside `create_agent` | `for step in range(1, MAX_STEPS + 1)` with `run_tool` and `ToolMessage` |

So `loop.py` is an agent; it simply does not use the shortcut.

## How It Works: What We Do in Each File, and Why

### loop.py: the mechanism

The goal is understanding, not a new feature. Writing the loop by hand answers the questions `create_agent` hides:

- A tool-calling reply contains a request, not data; the data only arrives after your code runs the tool.
- The whole conversation is re-sent at every step, so cost grows with each step.
- `tool_call_id` links each result to its request.
- The allow-list (`TOOLS`), errors-as-messages (`run_tool`), and the step cap are what keep the loop safe.

Knowing this means that when a built agent misbehaves, you know which step to inspect. It is also a standard interview question.

### ask.py: the same agent with the shortcut

With the mechanism understood, `create_agent` replaces the hand-written loop with one call, so the code stays short and attention goes to the agent's behaviour: reading traces, spotting invented numbers, and fixing failures in the right layer. Everything learned there (tool rules, prompt rules, the triage method) applies regardless of how the loop is built.

### plan.py (Lesson 2.2): back to the shortcut, for a built-in feature

The goal was structured output: a validated `StockActionPlan` object instead of prose. `create_agent(..., response_format=ToolStrategy(StockActionPlan))` provides that directly. Doing it in the hand loop would mean writing the form submission, validation and retry logic yourself.

## The Details That Matter: What create_agent Adds

`create_agent` runs on LangGraph, so beyond the basic loop it brings features the hand loop does not have:

| Feature | loop.py | create_agent |
|---|---|---|
| Call model, run tools, repeat | Yes | Yes |
| Step cap | `MAX_STEPS` | Recursion limit |
| Structured output (`response_format`) | Would have to be written | Built in (used by `plan.py`) |
| Memory across turns (checkpointer) | No | Yes (Module 3) |
| Pause for human approval (`interrupt`) | No | Yes (Module 6) |
| Streaming steps to a UI | No | Yes (Module 9) |
| Middleware such as guardrails or history trimming | No | Yes (Module 4) |
| Running parallel tool calls concurrently | One after another | Yes |

## Tradeoffs

| | create_agent / LangGraph | Hand-written loop |
|---|---|---|
| Advantage | Tested features: memory, approval, streaming, structured output | Total visibility and control over every step |
| Limitation | The loop is hidden unless you know what it does | Every feature has to be written and maintained yourself |
| When to use | Real projects; DistroIQ from Module 3 on | Learning, interviews, and rare cases needing full control |

## In Practice

> Do not rebuild what a well-tested library already provides; do understand what it does underneath.

From Module 3, DistroIQ uses LangGraph directly. LangGraph lets you draw the loop yourself as a graph of nodes and arrows: the visibility of `loop.py` with the features of `create_agent`.

## Connected Concepts

See: Tools and the First Agent (ask.py), The Agent Loop by Hand (loop.py), Structured Output (Lesson 2.2, plan.py), LangGraph (Module 3).
