import json
import sys

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from distroiq.agents.ask import SYSTEM_PROMPT, print_trace
from distroiq.llm import get_llm
from distroiq.tools.stock import stock_health

# The toolbox: name -> tool. The model can only ask for names in here.
TOOLS = {t.name: t for t in [stock_health]}
MAX_STEPS = 6

def run_tool(call: dict) -> str:
    """Run one tool call the model asked for. Always returns text, never raises."""

    # get tool
    tool = TOOLS.get(call["name"])
    if tool is None:
        return json.dumps({"error": f"Unknown tool {call['name']!r}. Available: {', '.join(TOOLS)}"})

    # run tool
    # get the args from call, call gets it via run agent (later)
    try:
        return tool.invoke(call["args"])
    except Exception as e:
        return json.dumps({"error": f"Bad arguments for {call['name']}: {e}"})

def run_agent(question: str) -> list:
    # give modelpython -m distroiq.agents.loop
    # bind_tools - the @tool decorator use args and dogstring
    # to create a json that can be attached to agent so agent knows the args and what tool does and needs
    llm = get_llm().bind_tools(list(TOOLS.values()))

    # the conversation so far = instructions + the question.
    messages = [SystemMessage(SYSTEM_PROMPT), HumanMessage(question)]

    for step in range(1, MAX_STEPS + 1):
        reply = llm.invoke(messages)
        messages.append(reply)
        print(f"[step {step}] model replied with {len(reply.tool_calls)} tool call(s)")

        # no tool calls = the model has its answer. Stop.
        if not reply.tool_calls:
            return messages

        # the ai message we get in reply by model is designed in a way it sends back the request for tool
        # the invoke cant run tool and only sends request to run it
        # call is each tool_call in AI message with content = reply, id and name
        # we append the result ans toolmessage (system message and humanmessage already there)
        for call in reply.tool_calls:
            result = run_tool(call)
            messages.append(ToolMessage(content=result, tool_call_id=call["id"], name=call["name"]))

    # we are finally appending the AI message as we have not hit "if not reply.toolcalls:" in max steps range
    messages.append(AIMessage(f"I could not finish within {MAX_STEPS} steps, so I stopped."))
    return messages

if __name__ == "__main__":
    question = " ".join(sys.argv[1:]) or "Which stock is stuck and what should I do about it?"
    # takes question and include it in message with system prompt inside run_agent function
    print_trace(run_agent(question))