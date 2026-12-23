"""Fill rate: how much of what retailers ORDERED did we actually INVOICE (deliver)?

(compute_fill_rate) is pure business logic, testable without a model.
(the fill_rate tool) is the adapter the agent calls.

python -m distroiq.tools.fill
"""

import json
from datetime import timedelta

from langchain.tools import tool

from distroiq.db import connect
from distroiq.tools.stock import latest_data_date

# 1. RULES AND LIMITS
MIN_DAYS = 7
MAX_DAYS = 90
MAX_SKUS = 20
GOOD_FILL_RATE_PCT = 95.0

# 2. THE SQL -- facts only: ordered vs invoiced units per SKU in the window

FILL_SQL = """
WITH invoiced AS (
    SELECT i.order_id, sl.sku_id, SUM(sl.qty) AS qty
    FROM sales_lines sl
    JOIN sales_invoices i ON i.invoice_id = sl.invoice_id
    GROUP BY i.order_id, sl.sku_id
)
SELECT ol.sku_id, s.sku_name, b.brand_name, s.ptr,
       SUM(ol.qty)                  AS ordered,
       SUM(COALESCE(inv.qty, 0))    AS invoiced
FROM order_lines ol
JOIN sales_orders o ON o.order_id = ol.order_id
JOIN skus s         ON s.sku_id = ol.sku_id
JOIN brands b       ON b.brand_id = s.brand_id
LEFT JOIN invoiced inv ON inv.order_id = ol.order_id AND inv.sku_id = ol.sku_id
WHERE o.order_date > :start AND o.order_date <= :as_of
GROUP BY ol.sku_id
"""

# 3. BUSINESS LOGIC

def compute_fill_rate(days: int = 30) -> dict:
    """Overall and per-SKU fill rate, with the sales lost to stock-outs valued at PTR."""
    conn = connect()
    try:
        as_of = latest_data_date(conn)
        start = as_of - timedelta(days=days)
        rows = conn.execute(FILL_SQL, {"start": start.isoformat(), "as_of": as_of.isoformat()}).fetchall()
    finally:
        conn.close()

    # Step 1: per SKU -- fill rate, units lost, and their value.
    skus = []
    total_ordered = 0
    total_invoiced = 0
    total_lost_value = 0.0

    for row in rows:
        lost_units = row["ordered"] - row["invoiced"]
        lost_value = round(lost_units * row["ptr"], 2)
        total_ordered += row["ordered"]
        total_invoiced += row["invoiced"]
        total_lost_value += lost_value
        skus.append({
            "sku_id": row["sku_id"],
            "sku_name": row["sku_name"],
            "brand": row["brand_name"],
            "units_ordered": row["ordered"],
            "units_invoiced": row["invoiced"],
            "units_lost": lost_units,
            "lost_sales_inr": lost_value,
            "fill_rate_pct": round(100 * row["invoiced"] / row["ordered"], 1),
        })

    # sorting function - 
    def lost_value_of(sku):
        return sku["lost_sales_inr"]
    skus.sort(key=lost_value_of, reverse=True)

    if total_ordered > 0:
        overall = round(100 * total_invoiced / total_ordered, 1)
    else:
        overall = None

    below_target = 0
    for sku in skus:
        if sku["fill_rate_pct"] < GOOD_FILL_RATE_PCT:
            below_target += 1

    return {
        "as_of": as_of.isoformat(),
        "window": f"orders placed in the last {days} days ({start + timedelta(days=1)} to {as_of})",
        "rule": f"fill rate = units invoiced / units ordered; below {GOOD_FILL_RATE_PCT}% is flagged; "
                f"lost sales valued at PTR",
        "overall_fill_rate_pct": overall,
        "units_ordered": total_ordered,
        "units_lost": total_ordered - total_invoiced,
        "lost_sales_inr": round(total_lost_value, 2),
        "skus_below_target": below_target,
        "skus": skus,
    }

# 4. THE TOOL
@tool(parse_docstring=True)
def fill_rate(days: int = 30, limit: int = 10) -> str:
    """Fill rate: how much of what retailers ordered was actually invoiced, and the sales lost to stock-outs.

    Use this for questions about stock-outs, unfulfilled or short-supplied orders, lost sales,
    service level, or why retailers are not getting what they ordered. SKUs are listed
    biggest lost sales first.

    Args:
        days: Orders placed in the last N days (7-90). Default 30.
        limit: How many SKUs to list (1-20). Default 10.
    """
    try:
        days = max(MIN_DAYS, min(int(days), MAX_DAYS))
        limit = max(1, min(int(limit), MAX_SKUS))
        result = compute_fill_rate(days)
        result["skus"] = result["skus"][:limit]
        return json.dumps(result)
    except ValueError as e:
        return json.dumps({"error": str(e)})
    except Exception as e:
        return json.dumps({"error": f"fill_rate failed: {type(e).__name__}"})

# 5. QUICK CHECK
if __name__ == "__main__":
    result = compute_fill_rate(90)
    print(f"{result['window']}\noverall fill rate {result['overall_fill_rate_pct']}%  "
          f"units lost {result['units_lost']}  lost sales Rs {result['lost_sales_inr']:,.0f}  "
          f"SKUs below target {result['skus_below_target']}")
    for s in result["skus"][:5]:
        print(f"  {s['sku_id']} {s['sku_name']:<22} fill {s['fill_rate_pct']:>5}%  "
              f"lost {s['units_lost']:>4} units  Rs {s['lost_sales_inr']:>8,.0f}")





























# SQL Notes - 

# checked header
# select * from order_lines limit 5;

# joined order and sales data for a date range

# select count(*)
# from order_lines ol
# join sales_orders o on o.order_id = ol.order_id
# where o.order_date > '2026-10-31' and o.order_date <= '2026-11-30';

# aggregated it to sku level and lost the order id and sales id level grain

# select ol.sku_id, sum(ol.qty) as ordered
# from order_lines ol
# join sales_orders o on o.order_id = ol.order_id
# where o.order_date > '2026-10-31' and o.order_date <= '2026-11-30'
# group by ol.sku_id

# got sku name and brand from 2 other table, wrote select at the end after all joins and naming the table like ol, o, s etc

# select ol.sku_id, s.sku_name, b.brand_name, s.ptr, SUM(ol.qty) AS ordered
# from order_lines ol
# JOIN sales_orders o ON o.order_id = ol.order_id
# JOIN skus s ON s.sku_id = ol.sku_id
# JOIN brands b ON b.brand_id = s.brand_id
# WHERE o.order_date > '2026-10-31' AND o.order_date <= '2026-11-30'
# GROUP BY ol.sku_id;

# intermidiate table that joins invoices (that have order id) on sales lines and then aggregate it order X SKU wise sales qty 
# did this because order id can have multiple invoices, so aggregated invoice level data to order id X sku level first

# select i.order_id, sl.sku_id, SUM(sl.qty) AS qty
# from sales_lines sl
# JOIN sales_invoices i ON i.invoice_id = sl.invoice_id
# GROUP BY i.order_id, sl.sku_id

# final - mixing all above queries for final result and creating cte for intermidiate table. wrote select at last

# WITH invoiced AS (
#     select i.order_id, sl.sku_id, SUM(sl.qty) AS qty
#     from sales_lines sl
#     JOIN sales_invoices i ON i.invoice_id = sl.invoice_id
#     GROUP BY i.order_id, sl.sku_id
# )
# select ol.sku_id, s.sku_name, b.brand_name, s.ptr, SUM(ol.qty) AS ordered, SUM(COALESCE(inv.qty, 0)) as invoiced
# from order_lines ol
# JOIN sales_orders o ON o.order_id = ol.order_id
# JOIN skus s ON s.sku_id = ol.sku_id
# JOIN brands b ON b.brand_id = s.brand_id
# LEFT JOIN invoiced as inv on inv.order_id = ol.order_id and inv.sku_id = ol.sku_id
# WHERE o.order_date > '2026-10-31' AND o.order_date <= '2026-11-30'
# GROUP BY ol.sku_id;


# making it usable for any date range and injection safe
# WITH invoiced AS (
#     select i.order_id, sl.sku_id, SUM(sl.qty) AS qty
#     from sales_lines sl
#     JOIN sales_invoices i ON i.invoice_id = sl.invoice_id
#     GROUP BY i.order_id, sl.sku_id
# )
# select ol.sku_id, s.sku_name, b.brand_name, s.ptr, SUM(ol.qty) AS ordered, SUM(COALESCE(inv.qty, 0)) as invoiced
# from order_lines ol
# JOIN sales_orders o ON o.order_id = ol.order_id
# JOIN skus s ON s.sku_id = ol.sku_id
# JOIN brands b ON b.brand_id = s.brand_id
# LEFT JOIN invoiced as inv on inv.order_id = ol.order_id and inv.sku_id = ol.sku_id
# WHERE o.order_date > :start AND o.order_date <= :as_of
# GROUP BY ol.sku_id;