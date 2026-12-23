# LangGraph: The Agent Loop as a Graph

> LangGraph describes a program as a shared state plus nodes that update it and edges that decide what runs next; the agent loop is three arrows (start to model, model to tools or end, tools back to model), and `create_agent` is exactly that graph, prebuilt.

Sessions covered: 2026-12-21 to 2026-12-23 (Lesson 3.1, `distroiq/agents/graph.py`, and the decision about which agent is the main one).

---

## Why This Exists

Two versions of the same agent existed: `loop.py`, where every step is visible but every feature must be hand-written, and `create_agent`, which has features (memory, approval, streaming, structured output) but hides the loop. LangGraph, the library `create_agent` is built on, offers both: you draw the steps yourself, and the library supplies the features. Every workflow from Module 6 on (claim approval, weekly brief) is a hand-built LangGraph graph, so this lesson is its foundation.

## Mental Model

| Part | Plain words | In loop.py it was |
|---|---|---|
| State | The shared notebook every step reads and writes | The `messages` list |
| Node | One step: a function that reads the state and returns an update | "call the model", "run the tools" |
| Edge | An arrow: which node runs next | The order of lines in the `for` loop |
| Conditional edge | An arrow that chooses, by looking at the state | `if not reply.tool_calls: return` |

```
          +---------+
 START -->|  model  |---- no tool calls ---> END
          +---------+
             ^    |
             |    | tool calls
             |    v
          +---------+
          |  tools  |
          +---------+
```

**Reducer**: a node does not modify the state directly; it returns what to add (`{"messages": [new_message]}`), and a reducer merges it. For messages the reducer is `add_messages`, which appends. It replaces every `messages.append(...)` in `loop.py`.

## Code

The file is arranged in build order: instructions and tools, state, nodes, edge decision, graph, display, run.

```python
class AgentState(TypedDict):
    # add_messages is the REDUCER: a node's returned messages are APPENDED to this list.
    messages: Annotated[list, add_messages]


llm_with_tools = get_llm().bind_tools(list(TOOLS.values()))


def call_model(state: AgentState) -> dict:
    """Ask the model what to do next, sending the instructions + the whole conversation."""
    reply = llm_with_tools.invoke([SystemMessage(SYSTEM_PROMPT)] + state["messages"])
    return {"messages": [reply]}


def call_tools(state: AgentState) -> dict:
    """Run every tool the model's last message asked for; return the results."""
    last_message = state["messages"][-1]
    results = []
    for call in last_message.tool_calls:
        result_text = run_tool(call)
        results.append(ToolMessage(content=result_text, tool_call_id=call["id"], name=call["name"]))
    return {"messages": results}


def next_step(state: AgentState) -> str:
    last_message = state["messages"][-1]
    if last_message.tool_calls:
        return "tools"
    return END


def build_graph():
    graph = StateGraph(AgentState)
    graph.add_node("model", call_model)
    graph.add_node("tools", call_tools)
    graph.add_edge(START, "model")
    graph.add_conditional_edges("model", next_step, ["tools", END])
    graph.add_edge("tools", "model")
    return graph.compile()


app = build_graph()
result = app.invoke({"messages": [HumanMessage(question)]}, config={"recursion_limit": 12})
```

1. `TypedDict` declares the state's keys and types; `Annotated[list, add_messages]` attaches the reducer.
2. `call_model` prepends the system prompt on every call instead of storing it in the state, so the state holds only the conversation. `create_agent` does the same.
3. `call_tools` reuses `run_tool`, so the allow-list and errors-as-messages carry over.
4. `next_step` returns the name of the next node; `END` is the built-in finish marker.
5. `compile()` checks the graph (no unknown names, no stranded nodes) and returns a runnable app.
6. `recursion_limit` is the step cap: every node run counts as one step. Exceeding it raises `GraphRecursionError`; unlike `loop.py`'s polite message, the caller decides what to show.

## The Details That Matter

- **Proof that `create_agent` is this graph**: `app.get_graph().draw_mermaid()` printed `__start__ --> model`, `model -.-> tools`, `model -.-> __end__`, `tools --> model` for the hand-built graph, and the same shape for `build_agent()` from `ask.py`. Solid arrows are fixed edges; dotted arrows are conditional. Mermaid text can be viewed as a picture at mermaid.live.
- **Every arrow is a control-flow decision**: removing `tools -> model` made the graph end right after running tools, with no answer.
- **Self-contained vs shared**: `graph.py` was made a complete reference file by copying the agent-specific pieces (prompt, toolbox, `run_tool`, `print_trace`) while still importing shared infrastructure (`get_llm`, the tools). Copying shared pieces would break single source of truth; copying agent-specific ones is acceptable for a frozen lesson file, with the known cost that its prompt copy can drift.

## Tradeoffs: Which Agent Is the Main One

| File | What it is | Role |
|---|---|---|
| `loop.py` | The loop by hand | Lesson file: the mechanism |
| `graph.py` | The same loop drawn as a LangGraph graph | Lesson file: the structure `create_agent` builds |
| `ask.py` | `create_agent`, which builds that graph plus extras | **The main Ask DistroIQ agent**; new behaviour goes here |

Hand-built graphs are for workflows that need their own nodes and arrows (Module 6 claims, Module 7 brief); `create_agent` only builds the model-and-tools loop.

## Connected Concepts

See: The Agent Loop by Hand, What Is an Agent, Workflow vs Agent, More Tools and Tool Choice.
