create table if not exists brands(
    brand_id text primary key,
    brand_name text not null unique
);

create table if not exists skus(
    sku_id text primary key,
    brand_id text not null references brands(brand_id),
    sku_name text not null,
    category text not null,
    pack_size text not null,
    mrp real not null check (mrp>0),
    ptr real not null check (ptr > 0 and ptr <= mrp),
    launch_date text not null,
    is_active integer not null default 1 check (is_active IN (0,1))
);

create table if not exists managers(
    manager_id text primary key,
    name text not null
);

CREATE TABLE IF NOT EXISTS salesmen (
    salesman_id TEXT PRIMARY KEY,               -- 'S01'
    name        TEXT NOT NULL,
    manager_id  TEXT NOT NULL REFERENCES managers(manager_id),
    joined_on   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS beats (
    beat_id     TEXT PRIMARY KEY,               -- 'B01'
    beat_name   TEXT NOT NULL,
    area        TEXT NOT NULL                   -- locality, e.g. 'Jayanagar'
);

CREATE TABLE IF NOT EXISTS retailers (
    retailer_id   TEXT PRIMARY KEY,             -- 'R001'
    name          TEXT NOT NULL,
    channel       TEXT NOT NULL CHECK (channel IN ('grocery', 'chemist', 'modern_trade')),
    beat_id       TEXT NOT NULL REFERENCES beats(beat_id),
    onboarded_on  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS pjp (
    salesman_id TEXT NOT NULL REFERENCES salesmen(salesman_id),
    weekday     INTEGER NOT NULL CHECK (weekday BETWEEN 0 AND 6),
    beat_id     TEXT NOT NULL REFERENCES beats(beat_id),
    PRIMARY KEY (salesman_id, weekday),         -- one beat per salesman per day
    UNIQUE (beat_id, weekday)                   -- one salesman per beat per day
);

-- Transactions

CREATE TABLE IF NOT EXISTS sales_orders (
    order_id    TEXT PRIMARY KEY,             -- 'INV-000001'
    order_date  TEXT NOT NULL,
    retailer_id   TEXT NOT NULL REFERENCES retailers(retailer_id),
    salesman_id   TEXT NOT NULL REFERENCES salesmen(salesman_id)
);

CREATE TABLE IF NOT EXISTS order_lines (
    order_id     TEXT NOT NULL REFERENCES sales_orders(order_id),
    sku_id         TEXT NOT NULL REFERENCES skus(sku_id),
    qty            INTEGER NOT NULL CHECK (qty > 0),
    rate           REAL NOT NULL CHECK (rate > 0),          -- price per unit charged
    discount_value REAL NOT NULL DEFAULT 0 CHECK (discount_value >= 0),
    PRIMARY KEY (order_id, sku_id),
    CHECK (discount_value <= qty * rate)                    -- can't discount past zero
);

CREATE TABLE IF NOT EXISTS sales_invoices (
    order_id TEXT NOT NULL REFERENCES sales_orders(order_id),
    invoice_id    TEXT PRIMARY KEY,             -- 'INV-000001'
    invoice_date  TEXT NOT NULL,
    retailer_id   TEXT NOT NULL REFERENCES retailers(retailer_id),
    salesman_id   TEXT NOT NULL REFERENCES salesmen(salesman_id)
);

CREATE TABLE IF NOT EXISTS sales_lines (
    invoice_id     TEXT NOT NULL REFERENCES sales_invoices(invoice_id),
    sku_id         TEXT NOT NULL REFERENCES skus(sku_id),
    qty            INTEGER NOT NULL CHECK (qty > 0),
    rate           REAL NOT NULL CHECK (rate > 0),          -- price per unit charged
    discount_value REAL NOT NULL DEFAULT 0 CHECK (discount_value >= 0),
    PRIMARY KEY (invoice_id, sku_id),
    CHECK (discount_value <= qty * rate)                    -- can't discount past zero
);

CREATE TABLE IF NOT EXISTS sales_returns (
    return_id    TEXT PRIMARY KEY,                                 -- 'RET-000001'
    return_date  TEXT NOT NULL,
    salesman_id  TEXT NOT NULL REFERENCES salesmen(salesman_id),   -- who collected it
    retailer_id  TEXT REFERENCES retailers(retailer_id),           -- NULL allowed on purpose
    reason       TEXT NOT NULL CHECK (reason IN ('expiry', 'damaged', 'unsold', 'wrong_supply'))
);

CREATE TABLE IF NOT EXISTS return_lines (
    return_id     TEXT NOT NULL REFERENCES sales_returns(return_id),
    sku_id        TEXT NOT NULL REFERENCES skus(sku_id),
    condition     TEXT NOT NULL CHECK (condition IN ('saleable', 'non_saleable')),
    qty           INTEGER NOT NULL CHECK (qty > 0),
    credit_value  REAL NOT NULL DEFAULT 0 CHECK (credit_value >= 0),   -- credit note value; 0 if no retailer to credit
    PRIMARY KEY (return_id, sku_id, condition)
);

create table if not exists stock_ledger (
    entry_id integer primary key,
    entry_date text not null,
    sku_id text not null references skus(sku_id),
    stock_bucket text not null default 'saleable' check (stock_bucket IN ('saleable', 'non_saleable')),
    movement_type text not null check (movement_type IN ('opening', 'grn', 'sale', 'sales_return', 'damage', 'purchase_return', 'adjustment')),
    qty_change integer not null check (qty_change <> 0),
    ref_id text not null,
    check (
        (movement_type IN ('opening', 'grn', 'sales_return') AND qty_change > 0) OR
        (movement_type IN ('sale', 'damage','purchase_return') AND qty_change < 0) OR
        (movement_type = 'adjustment')
    )
);

CREATE TABLE IF NOT EXISTS visits (
    visit_id      INTEGER PRIMARY KEY,
    visit_date    TEXT NOT NULL,
    salesman_id   TEXT NOT NULL REFERENCES salesmen(salesman_id),
    retailer_id   TEXT NOT NULL REFERENCES retailers(retailer_id),
    outcome       TEXT NOT NULL CHECK (outcome IN ('order', 'no_order', 'shop_closed'))
);


-- Indexes
CREATE INDEX IF NOT EXISTS ix_orders_date ON sales_orders (order_date);
create index if not exists ix_invoice_date on sales_invoices(invoice_date);
CREATE INDEX IF NOT EXISTS ix_lines_sku          ON sales_lines (sku_id);
CREATE INDEX IF NOT EXISTS ix_ledger_sku_date    ON stock_ledger (sku_id, entry_date);
CREATE INDEX IF NOT EXISTS ix_visits_salesman    ON visits (salesman_id, visit_date);


-- Views

create view if not exists current_stock as 
select s.sku_id, s.sku_name, coalesce (sum(l.qty_change),0) as qty_on_hand
from skus s
left join stock_ledger l on l.sku_id = s.sku_id and l.stock_bucket = 'saleable'
group by s.sku_id, s.sku_name;