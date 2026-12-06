# Data Model: Masters, Transactions and the Stock Ledger

> DistroIQ's database separates lists of things (masters) from records of events (transactions), keeps stock as an append-only ledger of movements rather than a stored balance, and encodes business rules as constraints so bad data cannot get in.

Sessions covered: 2026-12-06 (Lesson 1.1 and the schema review that followed).

---

## Why This Exists

Every tool the agent uses is a SQL query over these tables. A design mistake here produces confident wrong answers later, no matter how good the model is. The schema is the foundation the "code computes" rule stands on.

## Mental Model

| | Masters | Transactions |
|---|---|---|
| Plain words | Lists of things | Records of events |
| DistroIQ examples | Brands, SKUs, managers, salesmen, beats, retailers, PJP | Orders, invoices, stock movements, returns, visits |
| How they change | Rarely, edited in place | Constantly, only ever added |
| Industry term | Master data (keeping it clean is MDM) | Transactional, append-only data |

```
brands --< skus ----------------+------< order_lines >-- sales_orders --< sales_invoices --< sales_lines
                                +------< stock_ledger
managers --< salesmen --< pjp >-- beats --< retailers
                 |                              |
                 +----------< visits >----------+
sales_returns --< return_lines        (--< means one-to-many)
```

DistroIQ serves one distributor with one warehouse. The stock ledger is the distributor's own stock. A retailer is traceable through the ledger's `ref_id` (an invoice number) to the invoice, and from there to the order. Making DistroIQ serve many distributors would need a `distributor_id` on almost every table and a rule that every query filters on it; that is called **multi-tenancy** and is out of scope.

## How It Works

### Stock as a ledger, not a snapshot

| | Snapshot (qty per SKU per day) | Ledger (every movement in or out) |
|---|---|---|
| Stock today | Read one row | `SUM(qty_change)` |
| Stock on 8 September | Only if that day was saved | `SUM(...) WHERE entry_date <= '2026-09-08'`, for any date |
| Auditor finds 12 units missing | Totals differ, cause unknown | Every unit traces to a GRN, invoice, damage note or adjustment |
| A bug wrote wrong numbers | Overwritten; history lost | Nothing is edited; fix with a correcting entry |

This is double-entry thinking from accounting: you never edit a balance; you add entries, and the balance is their sum.

Dry run for one SKU:

| entry_date | movement_type | qty_change | ref_id |
|---|---|---|---|
| 2026-09-01 | opening | +100 | OPEN |
| 2026-09-05 | grn | +240 | GRN-0042 |
| 2026-09-06 | sale | -36 | INV-1187 |
| 2026-09-07 | damage | -2 | DMG-003 |
| 2026-09-12 | sale | -60 | INV-1302 |

Stock on 8 September = 100 + 240 - 36 - 2 = 302. Stock today = 302 - 60 = 242. The two missing units on the 7th are explained by `DMG-003`.

### Orders before invoices, and fill rate

A salesman books an order; the warehouse invoices what is actually in stock. Orders do not move stock; invoices do. A ledger `sale` row is written at invoicing and its `ref_id` is the invoice number. The gap between ordered and invoiced quantity gives **fill rate** = invoiced units / ordered units, a classic FMCG metric. In the generated data it is 0.957.

### Two stock buckets, and returns

Expired or damaged goods that come back must not count as sellable stock, or the dead-stock tool would see stock that can never be sold. The ledger has `stock_bucket` in (`saleable`, `non_saleable`). Non-saleable stock leaves through `purchase_return` when sent back to the company.

The design principle behind returns:

> The ledger records what happened to the stock. The document records who and why.

A "bulk return" (goods returned without knowing which retailer) is not a separate movement type. It is a normal `sales_return` whose return document has `retailer_id` set to NULL, meaning "unknown". Unattributed returns are then simply `WHERE retailer_id IS NULL`.

Scoping rule used: model a document as its own table when a tool needs its details. Returns qualified (reason, retailer, salesman matter for analysis); GRNs and damage notes stay as plain reference numbers for now.

## Code

The tables central to later tools (full file: `distroiq/schema.sql`).

```sql
-- Stock ledger: every movement in or out. Stock on any date = SUM(qty_change) up to it.
CREATE TABLE IF NOT EXISTS stock_ledger (
    entry_id      INTEGER PRIMARY KEY,
    entry_date    TEXT NOT NULL,
    sku_id        TEXT NOT NULL REFERENCES skus(sku_id),
    stock_bucket  TEXT NOT NULL DEFAULT 'saleable'
                  CHECK (stock_bucket IN ('saleable', 'non_saleable')),
    movement_type TEXT NOT NULL CHECK (movement_type IN
                  ('opening', 'grn', 'sale', 'sales_return', 'damage', 'purchase_return', 'adjustment')),
    qty_change    INTEGER NOT NULL CHECK (qty_change <> 0),
    ref_id        TEXT NOT NULL,
    -- direction must match the type: goods in are +, goods out are -
    CHECK (
        (movement_type IN ('opening', 'grn', 'sales_return') AND qty_change > 0) OR
        (movement_type IN ('sale', 'damage', 'purchase_return') AND qty_change < 0) OR
        (movement_type = 'adjustment')
    )
);

-- A return note. retailer_id NULL = bulk / unattributed return, allowed on purpose.
CREATE TABLE IF NOT EXISTS sales_returns (
    return_id    TEXT PRIMARY KEY,
    return_date  TEXT NOT NULL,
    salesman_id  TEXT NOT NULL REFERENCES salesmen(salesman_id),
    retailer_id  TEXT REFERENCES retailers(retailer_id),
    reason       TEXT NOT NULL CHECK (reason IN ('expiry', 'damaged', 'unsold', 'wrong_supply'))
);

-- Current saleable stock per SKU, calculated, never stored.
CREATE VIEW IF NOT EXISTS current_stock AS
SELECT s.sku_id, s.sku_name, COALESCE(SUM(l.qty_change), 0) AS qty_on_hand
FROM skus s
LEFT JOIN stock_ledger l
       ON l.sku_id = s.sku_id
      AND l.stock_bucket = 'saleable'      -- in the JOIN, not in WHERE
GROUP BY s.sku_id, s.sku_name;
```

1. `PRIMARY KEY` makes rows unique. `REFERENCES` is a foreign key: a row must point at a parent that exists, which prevents orphans.
2. `CHECK` encodes business rules in the database: PTR cannot exceed MRP, a discount cannot exceed line value, a sale cannot add stock. Even buggy code cannot insert data that breaks them.
3. The direction `CHECK` catches a classic bug: a sale recorded as +36 instead of -36 would silently inflate stock.
4. When a list of allowed values appears in two places (the type list and the direction CHECK), adding to one and forgetting the other makes that value impossible to insert. Update both together.
5. `LEFT JOIN` plus `COALESCE(..., 0)` keeps SKUs with no movements, showing 0 rather than dropping them.
6. The bucket condition sits in the `ON` clause. In `WHERE`, it would run after the join: SKUs without saleable rows would have NULL there, fail the test, and vanish from the result. The gaps tool would never see the SKUs it exists to find.

## The Details That Matter

- **SQLite foreign keys are off by default**, per connection, in Python and in the `sqlite3` CLI. A rule in the schema protects you only on connections that switch it on. That is why every DistroIQ tool opens the database through `connect()`, which runs `PRAGMA foreign_keys = ON`. Experiment: inserting a retailer on a non-existent beat succeeded silently in the CLI, and failed once the pragma was set.
- **Dates are ISO text** (`'YYYY-MM-DD'`). SQLite has no date type; ISO text sorts in date order and works with SQLite's date functions.
- **Store facts; calculate everything else.** A sales line stores qty, rate and discount, not net value, because a stored copy of a calculation can disagree with its inputs one day.
- **SQLite needs no installation.** It is an embedded database: a library inside Python (`import sqlite3`) and one file on disk, created the first time you connect to a path that does not exist. PostgreSQL is a client-server database. Moving to it later mainly changes `db.py`.

## Tradeoffs: the invoice copy decision

The invoice table repeats the order's `retailer_id` and `salesman_id`. I chose to keep them.

| | Drop them (normalised) | Keep them (document snapshot) |
|---|---|---|
| Principle | Store each fact once | An invoice is a legal document that must stand alone; a GST invoice names the buyer |
| Risk | None; nothing can disagree | Invoice and order could disagree with no rule stopping it |
| Queries | One extra join | Direct |
| Common in | Analytics models | ERP and accounting systems |

The accepted risk is covered by a data-quality check (a query counting invoices whose retailer differs from their order's, which must return 0). That check is deferred to Module 8.

## Connected Concepts

See: Synthetic Data and Ground Truth, Stock Health Business Logic, Project Setup (`connect()`).
