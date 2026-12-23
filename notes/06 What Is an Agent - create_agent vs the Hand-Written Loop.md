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
| 3 | `distroiq/agents/plan.py` | No agent: a workflow with `with_structured_output` | Fixed steps where code fetches facts and the model only fills a typed form |

The lessons were built in a different order (`ask.py` in Lesson 1.4, `loop.py` in Lesson 2.1), but the concepts read best mechanism first, shortcut second.

`ask.py` and `loop.py` are the same agent built two ways. `plan.py` is deliberately not an agent: its steps never change, so code runs them and the model only judges (see Workflow vs Agent). A first version of `plan.py` used `create_agent` with a tool; it was redesigned because the model's freedom to choose steps added only failure modes and fetched the data twice.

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

### plan.py (Lesson 2.2): not every task needs an agent

The goal was structured output: a validated `StockActionPlan` object instead of prose. Because the steps are fixed, `plan.py` uses no loop at all: code fetches the stuck SKUs, `get_llm().with_structured_output(StockActionPlan)` returns the form, and code verifies it. When an agent does need to finish with a form, `create_agent(..., response_format=ToolStrategy(Form))` provides that; doing it in the hand loop would mean writing the form submission, validation and retry logic yourself.

## The Details That Matter: What create_agent Adds

`create_agent` runs on LangGraph, so beyond the basic loop it brings features the hand loop does not have:

| Feature | loop.py | create_agent |
|---|---|---|
| Call model, run tools, repeat | Yes | Yes |
| Step cap | `MAX_STEPS` | Recursion limit |
| Structured output (`response_format`) | Would have to be written | Built in (for agents that must end with a form) |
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

The main Ask DistroIQ agent is `ask.py`, built with `create_agent`; new tools are added there. `loop.py` (Lesson 2.1) and `graph.py` (Lesson 3.1) are kept as lesson files that show what `create_agent` does inside: the same loop, by hand and then drawn as a LangGraph graph. Hand-built LangGraph graphs are used for workflows that need their own nodes and arrows, such as the claim approval in Module 6 and the weekly brief in Module 7.

## Connected Concepts

See: Tools and the First Agent (ask.py), The Agent Loop by Hand (loop.py), Structured Output (Lesson 2.2, plan.py), LangGraph (Module 3).
