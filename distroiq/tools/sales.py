"""Sales performance: net sales now vs the period before, grouped by salesman, beat or brand.
Use this for questions about sales totals, revenue, growth or decline by salesman, beat(route) or brand.
It does not list individual SKUs; for SKU-level questions use stock_health.

Layer 2 (compute_sales) is pure business logic, testable without a model.
Layer 3 (the sales_performance tool) is the adapter the agent calls.

"""

import json
from datetime import timedelta
from typing import Literal

from langchain.tools import tool

from distroiq.db import connect
from distroiq.tools.stock import latest_data_date

# 1. RULES AND LIMITS
MIN_DAYS = 7
MAX_DAYS = 45

# The model chooses a grouping by NAME; code maps the name to a SQL column.
# Column names can't be passed as "?" placeholders, so they come only from this allow-list.
GROUP_COLUMNS = {
    "salesman": "i.salesman_id",
    "beat": "r.beat_id",
    "brand": "s.brand_id",
}

# 2. THE SQL -- facts only: net sales per group, in this window and the one before
SALES_SQL = """
SELECT {group_column} AS group_id,
       SUM(CASE WHEN i.invoice_date >  :window_start THEN l.qty * l.rate - l.discount_value ELSE 0 END) AS net_now,
       SUM(CASE WHEN i.invoice_date <= :window_start AND i.invoice_date > :previous_start
                THEN l.qty * l.rate - l.discount_value ELSE 0 END) AS net_before,
       COUNT(DISTINCT CASE WHEN i.invoice_date > :window_start THEN i.invoice_id END) AS invoices_now
FROM sales_lines l
JOIN sales_invoices i ON i.invoice_id = l.invoice_id
JOIN retailers r      ON r.retailer_id = i.retailer_id
JOIN skus s           ON s.sku_id = l.sku_id
WHERE i.invoice_date <= :as_of
GROUP BY group_id
ORDER BY group_id
"""

NAME_SQL = {
    "salesman": "SELECT salesman_id AS id, name FROM salesmen",
    "beat": "SELECT beat_id AS id, beat_name AS name FROM beats",
    "brand": "SELECT brand_id AS id, brand_name AS name FROM brands",
}

# 3. BUSINESS LOGIC
def compute_sales(group_by: str, days: int = 30) -> dict:
    """Net sales per group for the last `days` days, compared with the `days` before that."""
    if group_by not in GROUP_COLUMNS:
        raise ValueError(f"Unknown group_by {group_by!r}. Use one of: {', '.join(GROUP_COLUMNS)}")

    conn = connect()
    try:
        # the two windows, measured back from the last date we have data for.
        as_of = latest_data_date(conn)
        window_start = as_of - timedelta(days=days)
        previous_start = window_start - timedelta(days=days)
        # the facts. The column comes from the allow-list; the values are placeholders.
        sql = SALES_SQL.format(group_column=GROUP_COLUMNS[group_by])
        rows = conn.execute(sql, {
            "as_of": as_of.isoformat(),
            "window_start": window_start.isoformat(),
            "previous_start": previous_start.isoformat(),
        }).fetchall()

        # readable names for each group.
        names = {}
        for row in conn.execute(NAME_SQL[group_by]):
            names[row["id"]] = row["name"]

        beat_salesman = {}
        if group_by == "beat":
            for row in conn.execute(
                """SELECT DISTINCT p.beat_id, s.salesman_id, s.name
                   FROM pjp p JOIN salesmen s ON s.salesman_id = p.salesman_id"""
            ):
                beat_salesman[row["beat_id"]] = f"{row['salesman_id']} {row['name']}"
    finally:
        conn.close()

    # change vs the period before, computed in code.
    groups = []
    for row in rows:
        net_now = round(row["net_now"], 2)
        net_before = round(row["net_before"], 2)
        if net_before > 0:
            change_pct = round(100 * (net_now - net_before) / net_before, 1)
        else:
            change_pct = None
        group = {
            "id": row["group_id"],
            "name": names.get(row["group_id"], row["group_id"]),
            "net_sales_inr": net_now,
            "previous_period_inr": net_before,
            "change_pct": change_pct,
            "invoices": row["invoices_now"],
        }
        if group_by == "beat":
            group["covered_by"] = beat_salesman.get(row["group_id"])
        groups.append(group)

    # biggest drop first, so problems lead.
    def change_for_sorting(group):
        if group["change_pct"] is None:
            return 0
        return group["change_pct"]
    groups.sort(key=change_for_sorting)

    return {
        "as_of": as_of.isoformat(),
        "window": f"last {days} days ({window_start + timedelta(days=1)} to {as_of})",
        "compared_with": f"the {days} days before ({previous_start + timedelta(days=1)} to {window_start})",
        "group_by": group_by,
        "groups": groups,
    }

# 4. THE TOOL (layer 3) - the adapter the agent calls

GroupBy = Literal["salesman", "beat", "brand"]
@tool(parse_docstring=True)
def sales_performance(group_by : GroupBy, days: int = 30) -> str:
    """
    Net sales (after discounts) for the last N days compared with the N days before, per salesman, beat or brand.

    Use this for questions about sales, revenue, growth or decline, and which salesman,
    beat (route) or brand is doing better or worse. Groups are sorted biggest drop first.
    It does not list individual SKUs; for SKU-level questions use stock_health.

    Args:
        group_by: Compare sales by "salesman", "beat" or "brand".
        days: Length of each period in days (7-45). Default 30.
    """

    try:
        days = max(MIN_DAYS, min(int(days), MAX_DAYS))
        return json.dumps(compute_sales(group_by, days))
    except ValueError as e:
        return json.dumps({"error": str(e)})
    except Exception as e:
        return json.dumps({"error": f"sales_performance failed: {type(e).__name__}"})

# MAIN
if __name__ == "__main__":
    for grouping in ["salesman", "beat"]:
        result = compute_sales(grouping, 30)
        print(f"\nby {grouping}: {result['window']} vs {result['compared_with']}")
        for g in result["groups"]:
            print(f"  {g['id']:<5} {g['name']:<20} Rs {g['net_sales_inr']:>10,.0f}   "
                  f"before Rs {g['previous_period_inr']:>10,.0f}   change {g['change_pct']}%")

