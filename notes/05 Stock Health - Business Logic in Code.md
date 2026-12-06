# Stock Health: Business Logic in Code

> `compute_stock_health` classifies every SKU as new, dead, non_moving, slow or fast from facts in the database, values the stock tied up in each class, and returns the rule it used, all deterministically and testable without any model.

Sessions covered: 2026-12-06 (Lesson 1.3 and the debugging that followed).

---

## Why This Exists

Before any agent exists, the business logic is written as a plain function. It gives the same answer every time, it can be tested for free without calling a model, and in the agent the model only calls it and explains the result. The model never classifies a SKU itself.

## Mental Model

```
compute_stock_health()   ---->   @tool wrapper   ---->   agent
SQL facts + Python rule          (JSON, errors,          (chooses when to call,
deterministic, testable           limits)                 explains, suggests)
```

## How It Works

### The business rule

My domain rule was: dead = no sale in 90 days, launched more than 30 days ago. Applying it to the data exposed a gap: three SKUs that stopped selling on 1 October (60 days earlier) would have counted as healthy, yet they held Rs 49,882 of stock, 3.5 times all dead stock combined. So the "in between" group was split:

| Status | Rule |
|---|---|
| new | launched 30 days ago or less (not judged yet) |
| dead | no sale in the last 90 days |
| non_moving | sold in the last 90 days, but not in the last 30 |
| fast | at least 5 units/day over the last 30 days |
| slow | selling, but below 5 units/day |

The threshold 5 came from the data: fast SKUs sell 12-46 units/day, slow ones 0.3-2.3. All thresholds are named constants, so changing a line means changing a number, not the logic.

### Three design decisions

1. **"Today" is the last date in the data**, not the calendar date. The data ends on 30 November; using the calendar date would make every SKU look staler and shift the 30 and 90-day windows.
2. **The rule lives in constants and is returned as text**, so the agent can explain why something is dead, not just that it is.
3. **Money, not just units.** Stock is valued at PTR: a manager acts on "Rs 31,556 stuck in Power Wash 1 kg", not "299 units".

## Code

### The SQL: facts only

```sql
WITH sales AS (
    SELECT l.sku_id,
           SUM(CASE WHEN i.invoice_date > date(:as_of, '-30 days') THEN l.qty ELSE 0 END) AS units_30d,
           SUM(CASE WHEN i.invoice_date > date(:as_of, '-90 days') THEN l.qty ELSE 0 END) AS units_90d,
           MAX(i.invoice_date) AS last_sale_date
    FROM sales_lines l
    JOIN sales_invoices i ON i.invoice_id = l.invoice_id
    WHERE i.invoice_date <= :as_of
    GROUP BY l.sku_id
),
stock AS (
    SELECT sku_id, SUM(qty_change) AS qty_on_hand
    FROM stock_ledger
    WHERE stock_bucket = 'saleable' AND entry_date <= :as_of
    GROUP BY sku_id
)
SELECT s.sku_id, s.sku_name, b.brand_name, s.ptr, s.launch_date,
       COALESCE(st.qty_on_hand, 0) AS qty_on_hand,
       COALESCE(sa.units_30d, 0)   AS units_30d,
       COALESCE(sa.units_90d, 0)   AS units_90d,
       sa.last_sale_date
FROM skus s
JOIN brands b ON b.brand_id = s.brand_id
LEFT JOIN sales sa ON sa.sku_id = s.sku_id
LEFT JOIN stock st ON st.sku_id = s.sku_id
WHERE (:brand IS NULL OR s.brand_id = :brand)
ORDER BY s.sku_id
```

1. **CTE** (`WITH name AS (...)`): a named temporary result used like a table later. Shape: `WITH part1 AS (...), part2 AS (...) SELECT ...`. A CTE has no alias of its own; the short name is given where it is used (`LEFT JOIN sales sa`).
2. `SUM(CASE WHEN ... THEN qty ELSE 0 END)` counts units in a time window; one pass produces both the 30 and 90-day totals.
3. `date(:as_of, '-30 days')` turns `2026-11-30` into `2026-10-31`; `>` that means 1-30 November, exactly 30 days.
4. `LEFT JOIN` plus `COALESCE(..., 0)` keeps dead SKUs, which have no sales rows. A plain `JOIN` would drop exactly the SKUs the tool exists to find.
5. `(:brand IS NULL OR s.brand_id = :brand)` makes the filter optional with one query.
6. Named placeholders pass values separately from the SQL text. When an agent supplies an argument, this is what prevents SQL injection.

### The Python: judgement, brand resolution, and the summary

```python
def classify(row, as_of: date) -> str:
    """Order of the checks matters: 'new' must come first."""
    if (as_of - date.fromisoformat(row["launch_date"])).days <= NEW_SKU_DAYS:
        return "new"
    if row["units_90d"] == 0:
        return "dead"
    if row["units_30d"] == 0:
        return "non_moving"
    if row["units_30d"] / 30 >= FAST_UNITS_PER_DAY:
        return "fast"
    return "slow"


def compute_stock_health(brand: str | None = None) -> dict:
    conn = connect()
    try:
        # Step 1: turn whatever the user/model said into a real brand_id, or refuse clearly.
        brand_id = None
        if brand is not None:
            brands = conn.execute("SELECT brand_id, brand_name FROM brands ORDER BY brand_id").fetchall()
            wanted = brand.strip().lower()
            matches = [r["brand_id"] for r in brands
                       if r["brand_id"].lower() == wanted or r["brand_name"].lower() == wanted]
            if not matches:
                carried = ", ".join(f"{r['brand_id']} {r['brand_name']}" for r in brands)
                raise ValueError(f"We do not carry a brand called {brand!r}. Brands we carry: {carried}.")
            brand_id = matches[0]

        # Step 2: fetch the facts for every SKU in one query.
        as_of = latest_data_date(conn)
        rows = conn.execute(STOCK_HEALTH_SQL, {"as_of": as_of.isoformat(), "brand": brand_id}).fetchall()
    finally:
        conn.close()

    # Step 3: classify each SKU and add value and days of cover.
    skus = []
    for row in rows:
        avg_daily = row["units_30d"] / 30
        skus.append({
            "sku_id": row["sku_id"], "sku_name": row["sku_name"], "brand": row["brand_name"],
            "status": classify(row, as_of),
            "qty_on_hand": row["qty_on_hand"],
            "stock_value_inr": round(row["qty_on_hand"] * row["ptr"], 2),
            "units_sold_30d": row["units_30d"], "units_sold_90d": row["units_90d"],
            "days_of_cover": round(row["qty_on_hand"] / avg_daily, 1) if avg_daily > 0 else None,
            "last_sale_date": row["last_sale_date"],
        })

    # Step 4: per-status totals and shares, computed in code so the model never has to.
    total_value = sum(s["stock_value_inr"] for s in skus)
    summary = {}
    for status in ["fast", "slow", "non_moving", "dead", "new"]:
        group = [s for s in skus if s["status"] == status]
        group_value = sum(s["stock_value_inr"] for s in group)
        summary[status] = {
            "sku_count": len(group),
            "stock_value_inr": round(group_value, 2),
            "share_of_stock_value_pct": round(100 * group_value / total_value, 1) if total_value else 0.0,
        }
    return {"as_of": as_of.isoformat(), "rule": RULE_TEXT, "summary": summary, "skus": skus}
```

1. `classify` checks "new" first: a SKU launched 10 days ago also has no 90-day sales and would otherwise be called dead.
2. Brand resolution accepts an ID or a name in any case. The comprehension shape is `[WHAT for ITEM in COLLECTION if CONDITION]`; the condition must use the loop variable (`r["brand_id"]`), because a list of rows cannot be indexed by a column name.
3. `if not matches:` works because an empty list counts as false. The error message is built from the database, so a new brand appears automatically.
4. `days_of_cover` is `None` when nothing sells. Dividing by zero is not "infinite cover"; it means "does not sell", and `None` tells the agent to read it that way.
5. The share percentages were added after the agent invented "9% of inventory". Putting the number in the output removes the reason for the model to calculate.

## The Details That Matter

### Bugs met while typing it, and what they teach

| Error | Cause | Lesson |
|---|---|---|
| `UnboundLocalError: ... 'known'` | The second `if` was at the same indentation as the first, so it ran even when no brand was given | In Python, indentation is the logic |
| `near "s": syntax error` | `WITH sales AS s (`: an alias added to a CTE; also a missing CTE and a table-name typo | SQL inside a Python string is not checked until SQLite runs it; look just before the word the error names |
| `Arg brand in docstring not found in function signature` | Docstring renamed, signature not | Signature, docstring `Args:` and body must use the same names |
| `if tool in None` | `in` (membership) used instead of `is` (identity); "not iterable" means you tried to look inside something with no items | Check for `None` with `is None` |
| `"__manin__"` (no output, no error) | A typo inside quotes is valid Python; the comparison was simply false | No output and no error means: which line should have run, and why didn't it? |

### Printing aligned tables

In f-strings, `{value:<11}` left-aligns in 11 characters, `{value:>3}` right-aligns, `,` adds thousands separators, and `.0f` drops decimals. `{x:>10,.0f}` turns `563847.0` into `   563,847`. Two string literals next to each other inside brackets are joined, which splits long lines.

## In Practice

Verified output (as of 2026-11-30): fast 22 SKUs Rs 563,847; slow 12 Rs 19,574; non_moving 3 Rs 49,882; dead 4 Rs 14,128; new 4 Rs 8,546. This matched the answer key exactly. Layers 2 and 3 were tested without calling the model once, which is free, instant and repeatable: test the deterministic layers first, then the agent.

## Connected Concepts

See: Tools and the First Agent, Data Model, Synthetic Data and Ground Truth.
