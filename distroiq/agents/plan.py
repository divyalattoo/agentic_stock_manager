"""
The model chooses an action per SKU; code verifies every SKU and adds the numbers.

"""
import json
from typing import Literal

from langchain.agents import create_agent
from langchain.agents.structured_output import ToolStrategy
from pydantic import BaseModel, Field

from distroiq.llm import get_llm
from distroiq.tools.stock import compute_stock_health, stock_health

STUCK = ("dead", "non_moving")

# The form the model must fill in. Field descriptions are instructions to it.

class SkuAction (BaseModel):
    """One recommended action for one stuck SKU."""
    sku_id: str = Field(description="sku id exactly as it appears in the tool results, e.g. SKU020 ")
    action: Literal["return_to_company", "retailer_scheme", "liquidate", "stop_reorder"] = Field(
        description="The single best action for this SKU"
    )
    reason: str = Field(description="One sentence based on the tool result. Do not include quantities or rupee values.")

class StockActionPlan (BaseModel):
    """An action plan covering every stuck (dead or non_moving) SKU."""
    summary: str = Field(description="Two sentences for the manager. No numbers: the system adds them.")
    actions: list[SkuAction] = Field(description="Exactly one entry per dead or non_moving SKU")

PLAN_PROMPT = """You are DistroIQ, preparing an action plan for stuck stock at an FMCG distributor.
You receive the stuck SKUs as JSON. For EVERY SKU choose exactly one action:
- return_to_company: the company may take it back (dead stock, especially high value)
- retailer_scheme: push it through retailers with a scheme or extra margin
- liquidate: clear it at a discount (low value, little chance of selling)
- stop_reorder: it still sells a little; just stop buying more
Base each reason on the SKU's facts. Never write quantities or rupee values:
the system adds verified numbers itself."""

# Step 1 (code): the facts, fetched once.

def get_stuck_skus() -> list[dict]:
    return [s for s in compute_stock_health()["skus"] if s["status"] in STUCK]

# Step 2 (model): judgement only, returned as a validated form.

def choose_actions(stuck: list[dict]) -> StockActionPlan:
    # Send only the facts the decision needs, in compact JSON.
    keep = ("sku_id", "sku_name", "brand", "status", "last_sale_date", "stock_value_inr")
    facts_for_model = [{k: s[k] for k in keep} for s in stuck]

    # with_structured_output: the reply comes back as a StockActionPlan object, not text.
    llm = get_llm().with_structured_output(StockActionPlan)
    return llm.invoke([("system", PLAN_PROMPT), ("human", json.dumps(facts_for_model))])

# Step 3 (code): check the form against the SAME facts, add the numbers.
def verify_and_enrich(plan: StockActionPlan, stuck: list[dict]) -> tuple[list[dict], list[str]]:
    facts = {s["sku_id"]: s for s in stuck}
    rows, problems = [], []
    for item in plan.actions:
        sku = facts.get(item.sku_id)
        # this step is only because model is generative, so it can add random sku or write wronge code in the plan
        # we are just vetting the plan generated for clealyness via checking sku_ids of input vs plan output
        if sku is None:
            problems.append(f"{item.sku_id}: not one of the stuck SKUs")
            continue
        # correct results some from input facts some from iyem.plan - clean data
        rows.append({
            "sku_id": item.sku_id, "sku_name": sku["sku_name"], "status": sku["status"],
            "action": item.action, "qty_on_hand": sku["qty_on_hand"],
            "stock_value_inr": sku["stock_value_inr"], "reason": item.reason,
        })

    planned = {item.sku_id for item in plan.actions}
    for sku_id in facts:
        if sku_id not in planned:
            problems.append(f"{sku_id}: stuck, but the plan has no action for it")

    return rows, problems

# main - 

if __name__ == "__main__":
    stuck = get_stuck_skus()
    plan = choose_actions(stuck)
    rows, problems = verify_and_enrich(plan, stuck)

    print(f"SUMMARY: {plan.summary}\n")
    for r in sorted(rows, key=lambda r: r["stock_value_inr"], reverse=True):
        print(f"{r['sku_id']}  {r['sku_name']:<22} {r['status']:<11} {r['action']:<18} "
              f"qty {r['qty_on_hand']:>4}  Rs {r['stock_value_inr']:>9,.0f}  {r['reason']}")
    print(f"\nTotal stock covered by the plan: Rs {sum(r['stock_value_inr'] for r in rows):,.0f}")
    print("PROBLEMS:" if problems else "PROBLEMS: none")
    for p in problems:
        print(f"  - {p}")



