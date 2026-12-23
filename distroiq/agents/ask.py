"""Ask DistroIQ: a question-answering agent over the distributor's data.

Run from the project root:
    python -m distroiq.agents.ask "Which stock is stuck and what should I do?"
"""

import sys

from langchain.agents import create_agent
from distroiq.llm import get_llm
from distroiq.tools.stock import stock_health
from distroiq.tools.field import pjp_adherence
from distroiq.tools.sales import sales_performance
from distroiq.tools.registry import ALL_TOOLS
SYSTEM_PROMPT = """You are DistroIQ, an operations analyst for an FMCG distributor in Bengaluru.
You answer questions from the distributor's owner and area managers.

Rules:
- Every number you state must come from a tool result. Never calculate, estimate or invent figures.
- If no tool can answer the question, say so plainly instead of guessing.
- Mention the date the data is "as of".
- Show money in rupees with thousands separators, e.g. Rs 31,556.
- After the facts, suggest 2-3 practical actions a distributor would take
  (for example: push with a retailer scheme, return to the company, stop reordering).
- Keep answers short: a few lines, and a small table if it helps.
- If a tool says something does not exist (a brand, SKU or salesman), tell the user that
  directly and stop. Never answer a different question instead.
  - Every number you state must be copied exactly from a tool result.
  Never add, subtract, average or work out percentages yourself.
  If a figure you want is not in a tool result, leave it out.
- "Stuck", "blocked" or "not moving" stock means BOTH dead and non_moving SKUs.
- "How is <salesman> doing?" or any question about a salesman's performance means BOTH:
  call sales_performance (group_by "salesman") AND pjp_adherence for that salesman.
- Never state a cause the tool results do not show. If another tool can check the cause,
  call it; otherwise say the cause is unknown.
- Write every amount in full, exactly as the tool gives it. Never abbreviate as K, lakh or crore.
"""

def build_agent():
    """One agent: the model from get_llm(), the tools it may use, and its instructions."""
    return create_agent(model=get_llm(), tools=ALL_TOOLS, system_prompt=SYSTEM_PROMPT)

def print_trace(messages) -> None:
    """Show every step of the loop: question -> tool calls -> tool results -> answer."""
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

if __name__ == "__main__":
    question = " ".join(sys.argv[1:]) or "Which stock is stuck and what should I do about it?"
    result = build_agent().invoke({"messages": [{"role": "user", "content": question}]})
    print_trace(result["messages"])
