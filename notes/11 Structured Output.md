# Structured Output

> Structured output makes the model fill in a typed form you define (a Pydantic class) instead of writing free text, so code can validate the result, check it against known facts, act on it, and add every number itself.

Sessions covered: 2026-12-06 (Lesson 2.2, `distroiq/agents/plan.py`).

---

## Why This Exists

Free text is readable by a person and useless to code. Code cannot reliably extract "which SKU, which action" from a paragraph, and free text lets invented numbers slip in. A typed object can be validated, stored, checked and acted on. This is the foundation for the claim-approval workflow in Module 6, where a decision must be an object (`decision`, `eligible_amount`, `reason`).

```
free text:   "...return Anti-Dandruff 180 ml (Rs 7,701)..."    code cannot use it; number may be wrong
structured:  SkuAction(sku_id="SKU041", action="return_to_company", reason="No sale in 90 days")
```

## Mental Model

The form is a schema the model must fill in. It is the same JSON Schema idea as a tool's arguments: types, allowed values and descriptions, which are instructions to the model.

| Term | Meaning |
|---|---|
| Pydantic `BaseModel` | A class describing a data shape that validates what is put in it |
| `Field(description=...)` | An instruction to the model, like a tool's `Args:` line |
| `Literal[...]` | A fixed list of allowed values |
| `llm.with_structured_output(Form)` | A model whose reply is a `Form` object, not text; no agent, no tools |
| `create_agent(..., response_format=ToolStrategy(Form))` | The same idea for an agent that must end by filling a form; `ToolStrategy` adds a hidden "submit" tool whose arguments are the form, and feeds validation errors back for correction |

## Code

### The form

```python
class SkuAction(BaseModel):
    """One recommended action for one stuck SKU."""

    sku_id: str = Field(description="SKU ID exactly as given, e.g. SKU020")
    action: Literal["return_to_company", "retailer_scheme", "liquidate", "stop_reorder"] = Field(
        description="The single best action for this SKU"
    )
    reason: str = Field(description="One sentence based on the SKU's facts. No quantities or rupee values.")


class StockActionPlan(BaseModel):
    """An action plan covering every stuck SKU."""

    summary: str = Field(description="Two sentences for the manager. No numbers: the system adds them.")
    actions: list[SkuAction] = Field(description="Exactly one entry per SKU given")
```

1. Class docstrings and field descriptions are sent to the model as part of the schema. "No quantities or rupee values" is a rule written into the form itself.
2. `Literal` blocks invented actions: `SkuAction(action="burn_it")` raises a `ValidationError` listing the four allowed values.
3. `StockActionPlan` holds a list of `SkuAction`: a form inside a form, every item validated.

### The workflow

```python
def get_stuck_skus() -> list[dict]:
    """Step 1 (code): the facts, fetched once."""
    return [s for s in compute_stock_health()["skus"] if s["status"] in STUCK]


def choose_actions(stuck: list[dict]) -> StockActionPlan:
    """Step 2 (model): judgement only, as a validated form."""
    keep = ("sku_id", "sku_name", "brand", "status", "last_sale_date", "stock_value_inr")
    facts_for_model = [{k: s[k] for k in keep} for s in stuck]
    llm = get_llm().with_structured_output(StockActionPlan)
    return llm.invoke([("system", PLAN_PROMPT), ("human", json.dumps(facts_for_model))])


def verify_and_enrich(plan: StockActionPlan, stuck: list[dict]) -> tuple[list[dict], list[str]]:
    """Step 3 (code): check the form against the SAME facts, add the numbers."""
    facts = {s["sku_id"]: s for s in stuck}
    rows, problems = [], []
    for item in plan.actions:
        sku = facts.get(item.sku_id)
        if sku is None:                                   # typo, invented, or a name instead of an ID
            problems.append(f"{item.sku_id}: not one of the stuck SKUs")
            continue
        rows.append({"sku_id": item.sku_id, "sku_name": sku["sku_name"], "status": sku["status"],
                     "action": item.action, "qty_on_hand": sku["qty_on_hand"],
                     "stock_value_inr": sku["stock_value_inr"], "reason": item.reason})
    planned = {item.sku_id for item in plan.actions}
    for sku_id in facts:                                  # completeness
        if sku_id not in planned:
            problems.append(f"{sku_id}: stuck, but the plan has no action for it")
    return rows, problems
```

1. `keep` sends only what the decision needs. The model sees `stock_value_inr` (high value favours returning to the company) but is forbidden to write numbers.
2. Messages as tuples, `("system", ...)` and `("human", ...)`, are LangChain's short form for `SystemMessage` and `HumanMessage`.
3. The check uses the same `stuck` list the model received: one source of truth.
4. The final total is computed by code from verified rows.

## The Details That Matter

### Model output is untrusted, even when the input was correct

The model does not copy text; it regenerates it token by token. An ID like `SKU044` can come back as `SKU44`, a neighbouring `SKU042`, a SKU the model "thinks also looks risky", or a product name. Pydantic only checks that `sku_id` is a string. So:

- `if sku is None` catches IDs that are not in the input (typo, invented, name instead of ID).
- The completeness check catches SKUs the model skipped.
- One typo shows up as two problems: `SKU44: not one of the stuck SKUs` and `SKU044: stuck, but the plan has no action for it`.

Tested without any model by handing `verify_and_enrich` a deliberately bad plan (SKU999, SKU037, SKU041): 1 verified, 2 rejected, 6 missing.

### Warnings can mean a rule was silently dropped

A typo `Field(discription=...)` ran without error but produced a Pydantic deprecation warning ("Extra keys: 'discription'"). The schema then carried an unknown `"discription"` key instead of `"description"`, so that instruction never reached the model as an instruction. Read every warning once before dismissing it.

### Course sources for this pattern

| Piece | Course source |
|---|---|
| Workflow with LLM inside fixed steps | Inventory agent step 07 (KB-02 M4), KB-09 shape 3 |
| Form instead of free text | AI Harness S2-04 `response_format` (KB-03); capstone `output_type` (KB-07a) |
| Code checks model output | Capstone `fact_check.py`, "the auditor" (KB-01); CRITIC (KB-07b); compliance gate (KB-07c §9) |
| Numbers from code only | Capstone iron rule (KB-01); ClaimSense `rules.py` (KB-08b) |

`fact_check.py` lets the writer include numbers, extracts them with regex and compares, and sends a failed brief back for up to two retries. `plan.py` is stricter and simpler (no numbers allowed, so only IDs and completeness are checked) and does not retry yet; the full version is Lesson 7.5.

## In Practice

Verified run (as of 2026-11-30): 7 stuck SKUs, total Rs 64,010, `PROBLEMS: none` on every run. The actions varied between runs (the model's judgement); the numbers never did (code). High-value dead stock went to `return_to_company`, low-value dead stock to `liquidate`, non_moving stock to `retailer_scheme`.

## Connected Concepts

See: Workflow vs Agent, Tools and the First Agent (JSON Schema), Claim workflow (Module 6), CRITIC fact check (Lesson 7.5).
