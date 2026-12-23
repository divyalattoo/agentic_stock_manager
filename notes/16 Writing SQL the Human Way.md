# Writing SQL the Human Way

> Write a query in the order the database runs it (FROM, JOIN, WHERE, GROUP BY, then SELECT), starting from the grain of the result and the table holding the main measure, adding one join at a time and checking the row count after each, so every step is a working query.

Sessions covered: 2026-12-24 (the diversion "how does a person start writing a query like FILL_SQL?", and the COALESCE question).

---

## Why This Exists

Reading a finished query top to bottom gives no clue how to write one. Beginners start at `SELECT ...` and get stuck, because SELECT is the last thing the database actually does.

## Mental Model: Written Order vs Execution Order

| Written order | Execution order |
|---|---|
| SELECT | 1. FROM: which table |
| FROM | 2. JOIN: bring in other tables |
| JOIN | 3. WHERE: keep some rows |
| WHERE | 4. GROUP BY: collapse rows into groups |
| GROUP BY | 5. SELECT: choose and calculate columns |
| ORDER BY | 6. ORDER BY: sort |

Build in execution order and write the SELECT columns last, once you know what is available.

## How It Works: The Six Steps

0. **Question in words, then the grain.** The grain is what one row of the result stands for ("one row per SKU"). Decide it before any SQL; GROUP BY will be the grain.
1. **Map where each fact lives** (on paper): ordered qty in `order_lines`, order date in `sales_orders`, invoiced qty in `sales_lines`, invoice-to-order link in `sales_invoices`, names in `skus` and `brands`.
2. **Start from the anchor table**, the one holding the main measure. `SELECT * ... LIMIT 5` and `SELECT COUNT(*)` to see it.
3. **Add one join at a time.** Before each, ask: for one row on the left, how many rows match on the right?
   - Exactly one: a **lookup join** (order line to order, SKU, brand). Safe; the count stays the same.
   - Possibly many: a **fan-out join** (order to invoices). Rows multiply and any SUM of the left side is counted more than once.
   Recount after every join; an unexpected jump reveals a fan-out.
4. **Filter with WHERE, then GROUP BY the grain.**
5. **Aggregate fan-out tables first**: build that piece as its own query, test it, wrap it in `WITH name AS (...)`, and join the result, with `LEFT JOIN` when rows may have no match.
6. **SELECT columns, aggregates and COALESCE last**; replace literal dates with placeholders when the query moves into Python.

Aliases are added with each table as it joins, using its initials (`order_lines` as `ol`, `sales_orders` as `o`).

## Code: FILL_SQL Built Step by Step

Each step is a complete, runnable query in `sqlite3 data/distroiq.db`, using literal dates while building.

```sql
-- Step 2: the anchor
SELECT COUNT(*) FROM order_lines;                                  -- 7752

-- Step 3a: lookup join for the date, then the filter
SELECT COUNT(*)
FROM order_lines ol
JOIN sales_orders o ON o.order_id = ol.order_id
WHERE o.order_date > '2026-10-31' AND o.order_date <= '2026-11-30'; -- 2500: the join did not multiply rows

-- Step 4: group to the grain
SELECT ol.sku_id, SUM(ol.qty) AS ordered
FROM order_lines ol
JOIN sales_orders o ON o.order_id = ol.order_id
WHERE o.order_date > '2026-10-31' AND o.order_date <= '2026-11-30'
GROUP BY ol.sku_id;

-- Step 5: the fan-out piece built alone first: one row per (order, SKU)
SELECT i.order_id, sl.sku_id, SUM(sl.qty) AS qty
FROM sales_lines sl
JOIN sales_invoices i ON i.invoice_id = sl.invoice_id
GROUP BY i.order_id, sl.sku_id;

-- Steps 3b, 5 and 6 together: lookup joins for names, the CTE, LEFT JOIN, COALESCE
WITH invoiced AS (
    SELECT i.order_id, sl.sku_id, SUM(sl.qty) AS qty
    FROM sales_lines sl
    JOIN sales_invoices i ON i.invoice_id = sl.invoice_id
    GROUP BY i.order_id, sl.sku_id
)
SELECT ol.sku_id, s.sku_name, b.brand_name, s.ptr,
       SUM(ol.qty)               AS ordered,
       SUM(COALESCE(inv.qty, 0)) AS invoiced
FROM order_lines ol
JOIN sales_orders o ON o.order_id = ol.order_id
JOIN skus s         ON s.sku_id = ol.sku_id
JOIN brands b       ON b.brand_id = s.brand_id
LEFT JOIN invoiced inv ON inv.order_id = ol.order_id AND inv.sku_id = ol.sku_id
WHERE o.order_date > '2026-10-31' AND o.order_date <= '2026-11-30'
GROUP BY ol.sku_id;
```

1. The core (Step 4) worked before anything clever was added; everything after extends a working query.
2. The fan-out piece was tested alone before joining it.

## The Details That Matter: COALESCE

`COALESCE(a, b)` returns the first value that is not NULL. NULL means "no value at all", which is different from 0.

A `LEFT JOIN` keeps every left row; where nothing matches on the right, every right-side column is NULL. `SUM` skips NULLs, but if every row in a group is NULL (a SKU that was out of stock for all its orders), `SUM` returns NULL, not 0. That arrives in Python as `None`, and `ordered - None` raises `TypeError`, on exactly the most important SKU.

| SKU's order lines | inv.qty per row | SUM(inv.qty) | SUM(COALESCE(inv.qty, 0)) |
|---|---|---|---|
| Some invoiced | 10, NULL, 6 | 16 | 16 |
| None invoiced | NULL, NULL | NULL | 0 |

> Whenever a LEFT JOIN can produce "no match", decide what "no match" should count as, and say it with COALESCE.

## Cheat-Sheet

```
0. Question in words. GRAIN = one row per ____.
1. Map: where does each fact live?
2. FROM the anchor. SELECT * LIMIT 5. COUNT(*).
3. JOIN one table at a time. "One row left -> how many right?"
      one = lookup (safe)      many = fan-out (aggregate first in a CTE)
   Recount after every join.
4. WHERE, then GROUP BY the grain.
5. Fan-out tables: build alone, test, wrap in WITH, LEFT JOIN if rows may be missing.
6. SELECT + aggregates + COALESCE last. Placeholders when moving into Python.
```

## Practice

"For each salesman: how many different retailers did he invoice in November, and how many units in total?" Grain: one row per salesman; `COUNT(DISTINCT ...)` for different retailers. Expected: S01 21/3492, S02 21/2935, S03 21/3067, S04 21/3654, S05 18/1888, S06 18/2331.

## Connected Concepts

See: More Tools and Tool Choice (aggregate-then-join in `fill_rate`), Stock Health (CTE, LEFT JOIN and COALESCE), Data Model.
