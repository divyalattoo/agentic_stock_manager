"""Distribution gaps: active retailers who buy nothing of a brand -- a missed selling opportunity.

Layer 2 (compute_gaps) is pure business logic, testable without a model.
Layer 3 (the distribution_gaps tool) is the adapter the agent calls.

Run a quick check from the project root:
    python -m distroiq.tools.gaps
"""

import json
from datetime import timedelta

from langchain.tools import tool

from distroiq.db import connect
from distroiq.tools.stock import latest_data_date

# 1. RULES AND LIMITS
MIN_DAYS = 30
MAX_DAYS = 90
MAX_RETAILERS = 15

# 2. THE SQL -- facts only
# Active retailers: bought anything in the window. Each comes with its beat and channel.
ACTIVE_SQL = """
SELECT DISTINCT r.retailer_id, r.name, r.channel, r.beat_id, bt.beat_name
FROM sales_invoices i
JOIN retailers r ON r.retailer_id = i.retailer_id
JOIN beats bt    ON bt.beat_id = r.beat_id
WHERE i.invoice_date > :start AND i.invoice_date <= :as_of
"""

# Which brands each retailer bought in the window.
BOUGHT_SQL = """
SELECT DISTINCT i.retailer_id, s.brand_id
FROM sales_lines sl
JOIN sales_invoices i ON i.invoice_id = sl.invoice_id
JOIN skus s           ON s.sku_id = sl.sku_id
WHERE i.invoice_date > :start AND i.invoice_date <= :as_of
"""

# 3. BUSINESS LOGIC (layer 2)
def compute_gaps(days:int = 90) -> dict:
    """Per brand: how many active retailers buy it, and which active retailers do not."""
    conn = connect()
    try:
        as_of = latest_data_date(conn)
        start = as_of - timedelta(days=days)
        params = {"start": start.isoformat(), "as_of": as_of.isoformat()}
        active = {}
        for row in conn.execute(ACTIVE_SQL, params):
            active[row["retailer_id"]] = dict(row)

        bought = set()
        for row in conn.execute(BOUGHT_SQL, params):
            bought.add((row["retailer_id"], row["brand_id"]))

        brands = []
        for row in conn.execute("SELECT brand_id, brand_name FROM brands ORDER BY brand_id"):
            brands.append(dict(row))
    finally:
        conn.close()

    # who did not buy and count of buyers for each brand for each active retailer
    results = []

    for brand in brands:
        gaps = []
        buyers = 0
        brand_id = brand["brand_id"]
        for retailer_id, retailer_info in active.items():
            if (retailer_id, brand_id) not in bought:
                gaps.append(dict(retailer_info)) # dict - appends a copy
            else:
                buyers += 1

        # Coverage
        if active:
            coverage_pct = round(100 * buyers / len(active), 1)
        else:
            coverage_pct = None

        gaps_by_channel = {}
        for gap in gaps:
            channel = gap["channel"]
            gaps_by_channel[channel] = gaps_by_channel.get(channel, 0) + 1

        # sorting function
        def retailer_id_of(gap):
            return gap["retailer_id"]
        gaps.sort(key=retailer_id_of)

        results.append({
            "brand_id": brand["brand_id"],
            "brand": brand["brand_name"],
            "active_retailers": len(active),
            "retailers_buying": buyers,
            "coverage_pct": coverage_pct,
            "gap_count": len(gaps),
            "gaps_by_channel": gaps_by_channel,
            "gap_retailers": gaps,
        })

    return {
        "as_of": as_of.isoformat(),
        "window": f"last {days} days ({start + timedelta(days=1)} to {as_of})",
        "rule": "a gap = a retailer who bought something in the window, but nothing of this brand",
        "brands": results,
    }

# 4. THE TOOL
@tool(parse_docstring=True)
def distribution_gaps(days: int = 90, limit: int = 10) -> str:
    """Distribution gaps: active retailers who bought nothing of a brand, per brand, with coverage %.

    Use this for questions about distribution, coverage, reach, which shops do not stock or buy
    a brand, and where to extend a brand. Counts by channel show which kind of shop is missing.

    Args:
        days: Look at the last N days (30-90). Default 90.
        limit: How many gap retailers to list per brand (1-15). Default 10.
    """
    try:
        days = max(MIN_DAYS, min(int(days), MAX_DAYS))
        limit = max(1, min(int(limit), MAX_RETAILERS))
        result = compute_gaps(days)
        for brand in result["brands"]:
            brand["gap_retailers"] = brand["gap_retailers"][:limit]
        return json.dumps(result)
    except ValueError as e:
        return json.dumps({"error": str(e)})
    except Exception as e:
        return json.dumps({"error": f"distribution_gaps failed: {type(e).__name__}"})

# 5. QUICK CHECK
if __name__ == "__main__":
    result = compute_gaps(90)
    print(f"{result['window']}")
    for b in result["brands"]:
        print(f"  {b['brand']:<14} {b['retailers_buying']:>3}/{b['active_retailers']} retailers  "
              f"coverage {b['coverage_pct']}%  gaps {b['gap_count']}  by channel {b['gaps_by_channel']}")


