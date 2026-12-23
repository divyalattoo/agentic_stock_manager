"""
Stock Health : Classify every SKU as new/ dead/ non_moving / slow/ fast

"""
# base code
from datetime import date
from distroiq.db import connect
# agent tool
import json
from typing import Literal
from langchain.tools import tool


NEW_SKU_DAYS = 30
DEAD_DAYS = 90
NON_MOVING_DAYS = 30
FAST_UNITS_PER_DAY = 5

STOCK_HEALTH_SQL = """
with sales as (
    select l.sku_id,
    sum(case when i.invoice_date > date(:as_of, '-30 days') then l.qty else 0 end) as units_30d,
    sum(case when i.invoice_date > date(:as_of, '-90 days') then l.qty else 0 end) as units_90d,
    max(i.invoice_date) as last_sale_date
    from sales_lines l
    join sales_invoices i on i.invoice_id = l.invoice_id
    where i.invoice_date <= :as_of
    group by l.sku_id
),
stock as (
    select sku_id, sum(qty_change) as qty_on_hand
    from stock_ledger
    where stock_bucket = 'saleable' and entry_date <= :as_of
    group by sku_id
)
select s.sku_id, s.sku_name, b.brand_name, s.ptr, s.launch_date,
    COALESCE(st.qty_on_hand, 0) AS qty_on_hand,
    COALESCE(sa.units_30d, 0)   AS units_30d,
    COALESCE(sa.units_90d, 0)   AS units_90d,
    sa.last_sale_date
from skus s
join brands b on b.brand_id = s.brand_id
LEFT JOIN sales sa ON sa.sku_id = s.sku_id
LEFT JOIN stock st ON st.sku_id = s.sku_id
WHERE (:brand IS NULL OR s.brand_id = :brand)
ORDER BY s.sku_id
"""

def latest_data_date(conn) -> date:
    """'Today' for analysis = the last date we have data for, not the calendar date."""
    return date.fromisoformat(conn.execute("select max(entry_date) from stock_ledger").fetchone()[0])

def classify (row, as_of: date) -> str:
    """Apply the business rule to one SKU's facts. Order of the checks matters."""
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
    """
    Classify every SKU (optionally one brand) and total the money tied up in each class.
    brand: a brand ID ("BR02") or brand name ("CleanWave"), any letter case.
    """

    conn = connect()
    try:
        brand_id = None
        if brand is not None:
            brands = conn.execute("SELECT brand_id, brand_name FROM brands ORDER BY brand_id").fetchall()
            wanted = brand.strip().lower()
            matches = [r["brand_id"] for r in brands if r["brand_id"].lower() == wanted or r["brand_name"].lower() == wanted]
            if not matches:
                carried = ", ".join(f"{r['brand_id']} {r['brand_name']}" for r in brands)
                raise ValueError(f"We do not carry a brand called {brand!r}. Brands we carry: {carried}.")
            brand_id = matches[0]
        as_of = latest_data_date(conn)
        rows = conn.execute(STOCK_HEALTH_SQL, {"as_of": as_of.isoformat(), "brand": brand_id}).fetchall()
    finally:
        conn.close()

    skus = []
    for row in rows:
        avg_daily = row["units_30d"] / 30
        skus.append({
            "sku_id": row["sku_id"],
            "sku_name": row["sku_name"],
            "brand": row["brand_name"],
            "status": classify(row, as_of),
            "qty_on_hand": row["qty_on_hand"],
            "stock_value_inr": round(row["qty_on_hand"] * row["ptr"], 2),   # valued at PTR
            "units_sold_30d": row["units_30d"],
            "units_sold_90d": row["units_90d"],
            "days_of_cover": round(row["qty_on_hand"] / avg_daily, 1) if avg_daily > 0 else None,
            "last_sale_date": row["last_sale_date"],
        })
    # Summary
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

    return {
        "as_of": as_of.isoformat(),
        "rule": {
            "new": f"launched within the last {NEW_SKU_DAYS} days (not judged yet)",
            "dead": f"no sale in the last {DEAD_DAYS} days",
            "non_moving": f"sold in the last {DEAD_DAYS} days but not in the last {NON_MOVING_DAYS}",
            "fast": f"averaging at least {FAST_UNITS_PER_DAY} units/day over the last 30 days",
            "slow": f"selling, but below {FAST_UNITS_PER_DAY} units/day",
        },
        "summary": summary,
        "skus": skus,
    }

Status = Literal["fast", "slow", "non_moving", "dead", "new"]
@tool(parse_docstring=True)
def stock_health(status: Status | None = None, brand: str | None = None, limit: int = 10) -> str:
    """Classify the distributor's SKUs by how well they sell and show the money tied up in stock.

    Use this for questions about individual SKUs: dead, non-moving, slow or fast stock, SKUs
    that have stopped selling, stock value, days of cover, or which SKUs to clear, return to
    the company or stop reordering.

    Args:
        status: Only list SKUs with this status. Leave empty to list all statuses.
        brand: Only one brand, by name or ID, e.g. "CleanWave" or "BR02". Leave empty for all brands.
        limit: How many SKUs to list, largest stock value first (1-25).
    """
    try:
        # lamp what the model chose. It asks, code decides.
        limit = max(1, min(int(limit), 25))
        # every number comes from the tested function.
        result = compute_stock_health(brand)
        skus = [s for s in result["skus"] if status is None or s["status"] == status]
        skus.sort(key=lambda s: s["stock_value_inr"], reverse=True)
        # send only what is needed.
        return json.dumps({
            "as_of": result["as_of"],
            "rule": result["rule"],
            "summary": result["summary"],
            "skus_matching": len(skus),
            "skus": skus[:limit],
        })
    except ValueError as e:
        # expected problems (bad brand) go back as a message the model can act on.
        return json.dumps({"error": str(e)})
    except Exception as e:
        # anything unexpected still must not crash the agent. Name it, don't dump internals.
        return json.dumps({"error": f"stock_health failed: {type(e).__name__}"})
    



if __name__ == "__main__":
    result = compute_stock_health()
    print(f"as of {result['as_of']}")
    for status, totals in result["summary"].items():
        print(f"  {status:<11} {totals['sku_count']:>3} SKUs   Rs {totals['stock_value_inr']:>10,.0f}")
    print("dead + non_moving:")
    for s in result["skus"]:
        if s["status"] in ("dead", "non_moving"):
            print(f"  {s['sku_id']}  {s['sku_name']:<22} {s['status']:<11} "
                  f"qty {s['qty_on_hand']:>4}  Rs {s['stock_value_inr']:>8,.0f}  last sale {s['last_sale_date']}")