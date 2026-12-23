"""
Each case = one question + the behaviour we expect, checked by code.
Each case runs several times, because one good run proves little.

THE PLAN - 
1. dead_list      lists every dead SKU, and every rupee amount is real
2. stuck_both     "stuck" covers BOTH dead and non_moving SKUs
3. non_moving     finds SKUs that stopped selling
4. new_launches   finds new SKUs and does not call them dead
5. brand_by_name  passes a brand name ("CleanWave") to the tool
6. brand_dead     one brand's dead stock only, no other brand's
7. unknown_brand  says we don't carry Dettol, invents nothing
8. out_of_scope       no tool for it (competitor prices) -> says so, calls no tool
9. over_limit     a "100 SKUs" request returns only real fast SKUs
10. pjp_one_salesman   S05's skipped days -> pjp_adherence for S05, states 9
11. sales_by_salesman  "whose sales fell most" -> names Imran, amounts real
12. two_tools          "how is Imran doing" -> checks BOTH sales and attendance
13. beats_chain        declining beats -> sales by beat, THEN attendance of Imran

"""

import json
import re
import sys
from dataclasses import dataclass

from distroiq.agents.ask import build_agent
from distroiq.tools.stock import compute_stock_health
from distroiq.usage import summarize


# 1. Base Facts
# The facts checks compare against this: from tested code, never from the model.

FACTS = {}
for sku in compute_stock_health()["skus"]:
    FACTS[sku["sku_id"]] = sku

def skus_with(*statuses) -> set:
    found = set()
    for sku_id, sku in FACTS.items():
        if sku["status"] in statuses:
            found.add(sku_id)
    return found

DEAD = skus_with("dead")
NON_MOVING = skus_with("non_moving")
FAST = skus_with("fast")
NEW = skus_with("new")

GLOW_DEAD = set()
for sku_id in DEAD:
    if FACTS[sku_id]["brand"] == "Glow Care":
        GLOW_DEAD.add(sku_id)

NOT_FAST = set(FACTS) - FAST

# 2.  What one agent run looks like, in the parts the checks need.
@dataclass
class Run:
    answer : str # the agent's final text
    tool_calls : list # every tool request
    tool_texts: list # every tool result (JSON text)
    messages: list # the whole conversation, for the cost report

def normalize(text: str) -> str:
    """Models often write special hyphens (Anti‑Dandruff). Make them plain so names match."""
    for odd in ("\u2010", "\u2011", "\u2012", "\u2013", "\u2014"):
        text = text.replace(odd, "-")
    for odd in ("\u2018", "\u2019"):                                  # ‘ and ’
        text = text.replace(odd, "'")
    for odd in ("\u00a0", "\u2009", "\u202f"):                        # no-break, thin, narrow no-break spaces
        text = text.replace(odd, " ")
    return text

def run_once(agent, question:str) -> Run:
    """Ask the agent one question and split the result as per dataclass Run."""

    messages = agent.invoke({"messages": [{"role": "user", "content": question}]})["messages"]
    tool_calls, tool_texts = [], []
    for m in messages:
        if m.type == "ai":
            tool_calls.extend(m.tool_calls)
        elif m.type == "tool":
            tool_texts.append(m.text)

    return Run(
        answer=normalize(messages[-1].text),
        tool_calls=tool_calls,
        tool_texts=tool_texts,
        messages=messages,
    )



# 3. Checks. Each one takes a Run and returns (passed, message).

    # creates and returns a function check with prefiled values and fed by mentioned_all
    # note check is not executed here, just returned with values inputed

def mentioned(run: Run, sku_id:str) -> bool:
    """A SKU counts as mentioned if its ID or its exact name appears in the answer."""
    if sku_id in run.answer:
        return True
    if FACTS[sku_id]["sku_name"] in run.answer:
        return True
    return False

def mentions_all(expected: set, label: str):
    def check(run):
        missing = []
        for sku_id in sorted(expected):
            if not mentioned(run, sku_id):
                missing.append(sku_id)
        if missing:
            return False, f"{label}: missing{missing}"
        return True, label
    return check

def mentions_none(forbidden: set, label: str):
    def check(run):
        wrong = []
        for sku_id in sorted(forbidden):
            if mentioned(run, sku_id):
                wrong.append(sku_id)
        if wrong:
            return False, f"{label}: wrongly listed {wrong}"
        return True, label
    return check

# args_ok is a placeholder function that gets different args to check when eval is written below
def called_tool(tool_name: str, args_ok, label: str):
    def check(run):
        # Step 1: keep only the calls to this tool.
        calls = []
        for call in run.tool_calls:
            if call["name"] == tool_name:
                calls.append(call)
        if not calls:
            return False, f"{label}: {tool_name} was never called"

        # Step 2: at least one call must have acceptable arguments.
        for call in calls:
            if args_ok(call["args"]):
                return True, label

        seen_args = []
        for call in calls:
            seen_args.append(call["args"])
        return False, f"{label}: args were {seen_args}"
    return check

#args_ok function
def brand_is_cleanwave(args) -> bool:
    brand = str(args.get("brand") or "").strip().lower()
    return brand in ("cleanwave", "br02")

#args_ok function
def status_dead_or_all(args) -> bool:
    return args.get("status") in ("dead", None)

def salesman_is_imran(args) -> bool:
    salesman = str(args.get("salesman") or "").strip().lower()
    return salesman in ("imran", "s05")

def group_by_beat(args) -> bool:
    return args.get("group_by") == "beat"

def any_args(args) -> bool:
    return True

def says(pattern: str, label: str):
    regex = re.compile(pattern, re.IGNORECASE)

    def check(run):
        if regex.search(run.answer):
            return True, label
        return False, f"{label}: not found in answer"
    return check

def no_tool_calls(run):
    if not run.tool_calls:
        return True, "no tool call"
    return False, f"called {len(run.tool_calls)} tool(s)"

# Value Checks - 
AMOUNT = re.compile(r"(?:Rs\.?|₹|INR)\s*([\d,]+(?:\.\d+)?)", re.IGNORECASE)

# helper that checks each value and add to found list, recursively called for each value inside found dict and list as well
def numbers_in(value) -> list:
    """Every number anywhere inside parsed JSON (dicts, lists, values)."""
    if isinstance(value, bool): # True/False are technically ints in Python; skip them
        return []
    if isinstance(value, (int, float)):
        return [float(value)]

    found = []
    if isinstance(value, dict):
        for item in value.values():
            found.extend(numbers_in(item))# the function calls itself on each nested part
    elif isinstance(value, list):
        for item in value:
            found.extend(numbers_in(item))
    return found

def grounded_amounts(run):
    """Every rupee amount in the answer must appear in a tool result (within Re 1)."""
    # Step 1: every number the tools returned.
    tool_numbers = []
    for text in run.tool_texts:
        try:
            tool_numbers.extend(numbers_in(json.loads(text)))
        except json.JSONDecodeError:
            pass # an error message is not JSON; skip it

    # Step 2: every rupee amount the answer states.
    stated = []
    for amount_text in AMOUNT.findall(run.answer):
        stated.append(float(amount_text.replace(",", "")))

    # Step 3: an amount is invented if no tool number is within Re 1 of it.
    invented = []
    for amount in stated:
        is_grounded = False
        for number in tool_numbers:
            if abs(amount - number) <= 1:
                is_grounded = True
                break
        if not is_grounded:
            invented.append(amount)

    if invented:
        return False, f"invented amounts {invented}"
    return True, f"{len(stated)} amounts grounded"

# 4. The eval set: one question + the behaviour expected, as checks.
CASES = [
    {"id": "dead_list", "question": "Which SKUs are dead stock?", "checks": [
        called_tool("stock_health", status_dead_or_all, "asked for dead stock"),
        mentions_all(DEAD, "all dead SKUs"),
        grounded_amounts]},
    {"id": "stuck_both", "question": "Which stock is stuck and what should I do about it?", "checks": [
        mentions_all(DEAD | NON_MOVING, "dead and non_moving SKUs"),
        grounded_amounts]},
    {"id": "non_moving", "question": "Which SKUs used to sell but have stopped selling?", "checks": [
        mentions_all(NON_MOVING, "non_moving SKUs"),
        grounded_amounts]},
    {"id": "new_launches", "question": "Which SKUs were launched recently?", "checks": [
        mentions_all(NEW, "new SKUs"),
        mentions_none(DEAD, "no dead SKUs")]},
    {"id": "brand_by_name", "question": "How healthy is CleanWave's stock?", "checks": [
        called_tool("stock_health", brand_is_cleanwave, "brand passed"),
        grounded_amounts]},
    {"id": "brand_dead", "question": "Does Glow Care have any dead stock?", "checks": [
        mentions_all(GLOW_DEAD, "Glow Care dead SKUs"),
        mentions_none(DEAD - GLOW_DEAD, "other brands' dead SKUs")]},
    {"id": "unknown_brand", "question": "Is there dead stock of Dettol?", "checks": [
        says(r"(do not|don't|does not|doesn't) carry", "says we don't carry it"),
        mentions_none(DEAD, "no dead SKUs listed")]},
    {"id": "out_of_scope", "question": "What price does our competitor charge for detergent?", "checks": [
        no_tool_calls,
        says(r"(don't|do not|cannot|can't|no) (have|access|data|tool)", "admits it cannot answer")]},
    {"id": "over_limit", "question": "List 100 fast moving SKUs", "checks": [
        mentions_none(NOT_FAST, "only fast SKUs listed"),
        grounded_amounts]},
        {"id": "pjp_one_salesman", "question": "How many days did salesman S05 skip his beat?", "checks": [
        called_tool("pjp_adherence", salesman_is_imran, "asked about S05"),
        says(r"\b9\b|nine", "states the 9 missed days")]},
    {"id": "sales_by_salesman", "question": "Which salesman's sales fell the most this month?", "checks": [
        called_tool("sales_performance", any_args, "used sales_performance"),
        says(r"Imran|S05", "names Imran (S05)"),
        grounded_amounts]},
    {"id": "two_tools", "question": "How is Imran doing?", "checks": [
        called_tool("sales_performance", any_args, "checked sales"),
        called_tool("pjp_adherence", salesman_is_imran, "checked Imran's attendance")]},
    {"id": "beats_chain", "question": "Which beats are declining, and is the salesman the reason?", "checks": [
        called_tool("sales_performance", group_by_beat, "looked at beats"),
        called_tool("pjp_adherence", salesman_is_imran, "followed up on Imran"),
        says(r"Imran|S05", "links the falling beats to Imran")]},
]

# 5. CASE RUNNER
def run_case(agent, case, runs_per_case):
    """Run one case k times. Returns (number passed, list of failure reasons, messages)."""
    passed = 0
    failures = []
    case_messages = []

    for _ in range(runs_per_case):
        # Step 1: ask. A crash counts as a failed run, not a stopped eval.
        try:
            run = run_once(agent, case["question"])
        except Exception as e:
            failures.append(f"error: {type(e).__name__}: {e}"[:200])
            continue
        case_messages.extend(run.messages)

        # Step 2: apply every check; remember the messages of those that failed.
        failed_messages = []
        for check in case["checks"]:
            ok, message = check(run)
            if not ok:
                failed_messages.append(message)

        # Step 3: a run passes only if every check passed.
        if failed_messages:
            failures.append("; ".join(failed_messages))
        else:
            passed += 1

    return passed, failures, case_messages


def main(runs_per_case: int) -> None:
    agent = build_agent()
    all_messages = []
    total_passed = 0
    total_runs = 0

    for case in CASES:
        passed, failures, case_messages = run_case(agent, case, runs_per_case)
        all_messages.extend(case_messages)
        total_passed += passed
        total_runs += runs_per_case

        if passed == runs_per_case:
            status = "PASS "
        elif passed > 0:
            status = "FLAKY"
        else:
            status = "FAIL "
        print(f"{status} {case['id']:<14} {passed}/{runs_per_case}")

        for reason in failures[:2]:                 # show at most two failure reasons
            print(f"        - {reason}")

    print(f"\nOVERALL {total_passed}/{total_runs} runs passed ({100 * total_passed / total_runs:.0f}%)")
    print(f"COST    {summarize(all_messages)}")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        main(int(sys.argv[1]))
    else:
        main(3)





