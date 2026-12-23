"""
Same agent as loop.py and ask.py, but each step is an explicit NODE and each
decision an explicit EDGE.
"""
import json
import sys
from typing import Annotated, TypedDict

from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages

from distroiq.llm import get_llm
from distroiq.tools.stock import stock_health
from distroiq.tools.field import pjp_adherence
from distroiq.tools.sales import sales_performance
from distroiq.tools.registry import ALL_TOOLS

# 1. INSTRUCTIONS AND TOOLS -- what the agent is told, and what it may use

SYSTEM_PROMPT = """You are DistroIQ, an operations analyst for an FMCG distributor in Bengaluru.
You answer questions from the distributor's owner and area managers.

Rules:
- Every number you state must be copied exactly from a tool result.
  Never add, subtract, average or work out percentages yourself.
  If a figure you want is not in a tool result, leave it out.
- "Stuck", "blocked" or "not moving" stock means BOTH dead and non_moving SKUs.
- If a tool says something does not exist (a brand, SKU or salesman), tell the user that
  directly and stop. Never answer a different question instead.
- If no tool can answer the question, say so plainly instead of guessing.
- Mention the date the data is "as of".
- Show money in rupees with thousands separators, e.g. Rs 31,556.
- After the facts, suggest 2-3 practical actions a distributor would take
  (for example: push with a retailer scheme, return to the company, stop reordering).
- Keep answers short: a few lines, and a small table if it helps.
- "How is <salesman> doing?" or any question about a salesman's performance means BOTH:
  call sales_performance (group_by "salesman") AND pjp_adherence for that salesman.
- Never state a cause the tool results do not show. If another tool can check the cause,
  call it; otherwise say the cause is unknown.
"""


TOOLS = {}
for tool in ALL_TOOLS:
    TOOLS[tool.name] = tool

def run_tool(call: dict) -> str:
    """Run one tool call the model asked for. Always returns text, never raises."""
    # Step 1: only tools in our toolbox can run. A made-up name gets a helpful error.
    tool = TOOLS.get(call["name"])
    if tool is None:
        available = ", ".join(TOOLS)
        return json.dumps({"error": f"Unknown tool {call['name']!r}. Available: {available}"})

    # Step 2: run it. Bad arguments raise inside tool.invoke; turn that into a message too.
    try:
        return tool.invoke(call["args"])
    except Exception as e:
        return json.dumps({"error": f"Bad arguments for {call['name']}: {e}"})

# 2. STATE -- the shared notebook every node reads and updates
class AgentState(TypedDict):
    # add_messages is the REDUCER: a node's returned messages are APPENDED to this list.
    messages: Annotated[list, add_messages]


# 3. NODES -- one step each: read the state, return an update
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


# 4. EDGE DECISION -- after the model speaks: run tools, or stop?

def next_step(state: AgentState) -> str:
    last_message = state["messages"][-1]
    if last_message.tool_calls:
        return "tools"
    return END

# 5. THE GRAPH -- nodes + arrows, compiled into something you can run
def build_graph():
    graph = StateGraph(AgentState)
    graph.add_node("model", call_model)
    graph.add_node("tools", call_tools)
    graph.add_edge(START, "model") # always begin with the model
    graph.add_conditional_edges("model", next_step, ["tools", END]) # model -> tools, or -> END
    graph.add_edge("tools", "model") # after tools, always back to the model

    return graph.compile()

# 6. STDOUT -- show every step of a run: question -> tool calls -> results -> answer
def print_trace(messages) -> None:
    for msg in messages:
        if msg.type == "human":
            print(f"\nYOU   : {msg.text}")
        elif msg.type == "ai" and msg.tool_calls:
            for call in msg.tool_calls:
                print(f"MODEL : calls {call['name']}({call['args']})")
        elif msg.type == "tool":
            print(f"TOOL  : {msg.name} returned {len(msg.text)} characters: {msg.text[:120]}...")
        elif msg.type == "ai":
            print(f"\nDISTROIQ:\n{msg.text}")

# 7. MAIN
if __name__ == "__main__":
    app = build_graph()

    if sys.argv[1:] == ["--draw"]:
        print(app.get_graph().draw_mermaid())
    else:
        question = " ".join(sys.argv[1:]) or "Which stock is stuck and what should I do about it?"
        # recursion_limit = the step cap: each node run counts as one step.
        result = app.invoke({"messages": [HumanMessage(question)]}, config={"recursion_limit": 12})
        print_trace(result["messages"])

