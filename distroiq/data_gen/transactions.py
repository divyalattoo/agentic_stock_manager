"""
Reads the masters from the database and the hidden personalities from
data/ground_truth.json, then writes orders, invoices, stock movements, visits
and returns.
"""

import json
import math
import random
from collections import defaultdict, deque
from datetime import date, timedelta

from distroiq.data_gen.masters import GROUND_TRUTH_FILE
from distroiq.db import connect

SEED = 4242                  # a different seed from masters, still fixed
SUPPLY_MISS_CHANCE = 0.15    # company fails to deliver a weekly GRN -> stock-outs
RETURN_CHANCE = 0.08         # chance a working salesman brings back a return note
DAMAGE_CHANCE = 0.03         # chance of warehouse damage on a given day
CASE_SIZE = 12               # GRNs come in whole cases of 12


def sqlite_weekday(day: date) -> int:
    """0=Sunday ... 6=Saturday, the same numbering the pjp table uses."""
    return day.isoweekday() % 7      # isoweekday: Monday=1 ... Sunday=7 -> 7 % 7 = 0


def is_month_end(day: date) -> bool:
    return (day + timedelta(days=1)).month != day.month


class Simulator:
    """Holds the running state (stock, history, document numbers) and the rows to save."""

    def __init__(self, conn, truth: dict):
        self.rng = random.Random(SEED)
        self.start = date.fromisoformat(truth["start_date"])
        self.end = date.fromisoformat(truth["end_date"])
        self.sku_traits = truth["skus"]
        self.adherence = {s: t["pjp_adherence"] for s, t in truth["salesmen"].items()}
        self.brands_bought = {r: set(t["brands_bought"]) for r, t in truth["retailers"].items()}

        # Masters, read from the database: the simulator obeys what is stored there.
        self.skus = {row["sku_id"]: dict(row) for row in conn.execute("SELECT * FROM skus")}
        self.pjp = defaultdict(list)                      # weekday -> [(salesman, beat)]
        for row in conn.execute("SELECT salesman_id, weekday, beat_id FROM pjp"):
            self.pjp[row["weekday"]].append((row["salesman_id"], row["beat_id"]))
        self.beat_retailers = defaultdict(list)           # beat -> [retailer]
        for row in conn.execute("SELECT retailer_id, beat_id FROM retailers ORDER BY retailer_id"):
            self.beat_retailers[row["beat_id"]].append(row["retailer_id"])

        # Running state.
        self.saleable = defaultdict(int)                  # sku -> units we can sell
        self.non_saleable = defaultdict(int)              # sku -> expired/damaged returns
        self.recent_sales = defaultdict(lambda: deque([0] * 14, maxlen=14))  # last 14 days
        self.ever_sold = set()
        self.counters = defaultdict(int)                  # 'ORD' -> 41 ...

        # Rows waiting to be written, one list per table.
        self.rows = defaultdict(list)

        # ---------------------------------------------------------------- helpers
    def next_id(self, prefix: str) -> str:
        self.counters[prefix] += 1
        return f"{prefix}-{self.counters[prefix]:06d}"

    def ledger(self, day, sku, movement, qty, ref, bucket="saleable"):
        """Record one stock movement AND keep the in-memory stock in step with it."""
        self.rows["stock_ledger"].append((day.isoformat(), sku, bucket, movement, qty, ref))
        if bucket == "saleable":
            self.saleable[sku] += qty
        else:
            self.non_saleable[sku] += qty

    def selling_weight(self, sku: str, day: date) -> float:
        """How likely this SKU is to be ordered today. 0 = cannot be ordered."""
        trait = self.sku_traits[sku]
        if date.fromisoformat(self.skus[sku]["launch_date"]) > day:
            return 0.0                                    # not launched yet
        if "stops_selling_on" in trait and day >= date.fromisoformat(trait["stops_selling_on"]):
            return 0.0                                    # a dying SKU after it dies
        return trait["weight"]

        # ---------------------------------------------------------------- stock in
    def opening_stock(self):
        ranges = {"fast": (150, 300), "slow": (40, 80), "dying": (120, 200), "dead": (30, 90)}
        for sku, trait in self.sku_traits.items():
            if trait["profile"] in ranges:                # new SKUs arrive on launch day
                self.ledger(self.start, sku, "opening", self.rng.randint(*ranges[trait["profile"]]), "OPEN")

    def launches(self, day: date):
        for sku, info in self.skus.items():
            if info["launch_date"] == day.isoformat():
                self.ledger(day, sku, "grn", self.rng.randint(5, 10) * CASE_SIZE, self.next_id("GRN"))

    def weekly_replenishment(self, day: date):
        """Every Monday: top stock up to ~21 days of recent sales, in whole cases."""
        for sku in self.skus:
            if self.selling_weight(sku, day) == 0:        # dead, dying-after-stop, unlaunched
                continue
            avg_daily = sum(self.recent_sales[sku]) / 14
            target = max(24, math.ceil(avg_daily * 21))
            shortfall = target - self.saleable[sku]
            if shortfall <= 0 or self.rng.random() < SUPPLY_MISS_CHANCE:
                continue                                  # enough stock, or the company missed supply
            cases = math.ceil(shortfall / CASE_SIZE)
            self.ledger(day, sku, "grn", cases * CASE_SIZE, self.next_id("GRN"))

        # ---------------------------------------------------------------- selling
    def take_order(self, day, salesman, retailer, today_sales):
        """Book an order, then invoice whatever stock allows."""
        candidates = [s for s in self.skus
                      if self.skus[s]["brand_id"] in self.brands_bought[retailer]
                      and self.selling_weight(s, day) > 0]
        if not candidates:
            return
        weights = [self.selling_weight(s, day) for s in candidates]

        # Pick 2-6 different SKUs; popular ones come up more often.
        wanted = min(self.rng.randint(2, 6), len(candidates))
        picked = []
        while len(picked) < wanted:
            sku = self.rng.choices(candidates, weights=weights)[0]
            if sku not in picked:
                picked.append(sku)

        order_id = self.next_id("ORD")
        self.rows["sales_orders"].append((order_id, day.isoformat(), retailer, salesman))
        invoice_id, invoice_lines = self.next_id("INV"), []

        for sku in picked:
            rate = self.skus[sku]["ptr"]
            qty = self.rng.randint(3, 12) if self.sku_traits[sku]["weight"] >= 2 else self.rng.randint(1, 4)
            discount_pct = self.rng.uniform(0.02, 0.05) if self.rng.random() < 0.15 else 0.0
            self.rows["order_lines"].append((order_id, sku, qty, rate, round(qty * rate * discount_pct, 2)))

            # Invoice only what is in stock. The gap is lost sales (fill rate < 100%).
            billed = min(qty, self.saleable[sku])
            if billed > 0:
                invoice_lines.append((invoice_id, sku, billed, rate, round(billed * rate * discount_pct, 2)))
                self.ledger(day, sku, "sale", -billed, invoice_id)
                today_sales[sku] += billed
                self.ever_sold.add(sku)

        if invoice_lines:
            # Kept on purpose: the invoice repeats the order's retailer and salesman.
            self.rows["sales_invoices"].append((order_id, invoice_id, day.isoformat(), retailer, salesman))
            self.rows["sales_lines"].extend(invoice_lines)
        else:
            self.counters["INV"] -= 1                      # nothing billed: give the number back

    def field_day(self, day: date, today_sales):
        for salesman, beat in self.pjp[sqlite_weekday(day)]:
            if self.rng.random() > self.adherence[salesman]:
                continue                                  # skipped the planned beat: no visits at all
            for retailer in self.beat_retailers[beat]:
                roll = self.rng.random()
                outcome = "shop_closed" if roll < 0.05 else "no_order" if roll < 0.30 else "order"
                self.rows["visits"].append((day.isoformat(), salesman, retailer, outcome))
                if outcome == "order":
                    self.take_order(day, salesman, retailer, today_sales)
            if self.rng.random() < RETURN_CHANCE:
                self.collect_return(day, salesman, beat)

        # ---------------------------------------------------------------- returns and losses
    def collect_return(self, day, salesman, beat):
        if not self.ever_sold:
            return
        retailer = None if self.rng.random() < 0.30 else self.rng.choice(self.beat_retailers[beat])
        reason = self.rng.choices(["expiry", "damaged", "unsold", "wrong_supply"], weights=[40, 25, 25, 10])[0]
        condition = "non_saleable" if reason in ("expiry", "damaged") else "saleable"
        return_id = self.next_id("RET")
        self.rows["sales_returns"].append((return_id, day.isoformat(), salesman, retailer, reason))
        for sku in self.rng.sample(sorted(self.ever_sold), k=min(2, len(self.ever_sold))):
            qty = self.rng.randint(1, 6)
            credit = round(qty * self.skus[sku]["ptr"], 2) if retailer else 0.0   # no shop to credit
            self.rows["return_lines"].append((return_id, sku, condition, qty, credit))
            self.ledger(day, sku, "sales_return", qty, return_id, bucket=condition)

    def warehouse_damage(self, day: date):
        if self.rng.random() < DAMAGE_CHANCE:
            in_stock = sorted(s for s in self.skus if self.saleable[s] >= 3)
            if in_stock:
                sku = self.rng.choice(in_stock)
                self.ledger(day, sku, "damage", -self.rng.randint(1, 3), self.next_id("DMG"))

    def month_end_purchase_return(self, day: date):
        """Send every expired/damaged pack back to the company."""
        for sku in sorted(self.non_saleable):
            if self.non_saleable[sku] > 0:
                self.ledger(day, sku, "purchase_return", -self.non_saleable[sku],
                            self.next_id("PR"), bucket="non_saleable")

        # ---------------------------------------------------------------- the day loop
    def run(self):
        self.opening_stock()
        day = self.start
        while day <= self.end:
            today_sales = defaultdict(int)
            self.launches(day)
            if sqlite_weekday(day) == 1:
                self.weekly_replenishment(day)
            if sqlite_weekday(day) != 0:                  # no field work on Sunday
                self.field_day(day, today_sales)
            self.warehouse_damage(day)
            if is_month_end(day):
                self.month_end_purchase_return(day)
            for sku in self.skus:                         # slide every SKU's 14-day window
                self.recent_sales[sku].append(today_sales[sku])
            day += timedelta(days=1)


INSERTS = {
    "sales_orders": "INSERT INTO sales_orders (order_id, order_date, retailer_id, salesman_id) VALUES (?, ?, ?, ?)",
    "order_lines": "INSERT INTO order_lines (order_id, sku_id, qty, rate, discount_value) VALUES (?, ?, ?, ?, ?)",
    "sales_invoices": "INSERT INTO sales_invoices (order_id, invoice_id, invoice_date, retailer_id, salesman_id) VALUES (?, ?, ?, ?, ?)",
    "sales_lines": "INSERT INTO sales_lines (invoice_id, sku_id, qty, rate, discount_value) VALUES (?, ?, ?, ?, ?)",
    "sales_returns": "INSERT INTO sales_returns (return_id, return_date, salesman_id, retailer_id, reason) VALUES (?, ?, ?, ?, ?)",
    "return_lines": "INSERT INTO return_lines (return_id, sku_id, condition, qty, credit_value) VALUES (?, ?, ?, ?, ?)",
    "stock_ledger": "INSERT INTO stock_ledger (entry_date, sku_id, stock_bucket, movement_type, qty_change, ref_id) VALUES (?, ?, ?, ?, ?, ?)",
    "visits": "INSERT INTO visits (visit_date, salesman_id, retailer_id, outcome) VALUES (?, ?, ?, ?)",
}


def main() -> None:
    truth = json.loads(GROUND_TRUTH_FILE.read_text())
    conn = connect()
    try:
        # Refuse to run twice on the same database: that would double every sale.
        if conn.execute("SELECT COUNT(*) FROM stock_ledger").fetchone()[0] > 0:
            raise SystemExit("Transactions already exist. Run distroiq.data_gen.masters first to reset.")

        sim = Simulator(conn, truth)
        sim.run()

        # Parents before children: orders -> lines -> invoices -> ...
        for table, sql in INSERTS.items():
            conn.executemany(sql, sim.rows[table])
            print(f"{table:<15} {len(sim.rows[table]):>6}")
        conn.commit()
    finally:
        conn.close()


if __name__ == "__main__":
    main()