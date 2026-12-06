"""
Creates brands, SKUs, managers, salesmen, beats, retailers and the PJP, and writes
the agent's tools never read the file.
"""

import json
import random
from datetime import date, timedelta

from distroiq import config
from distroiq.db import connect, create_schema


# Fixed settings. Same SEED -> exactly the same data on every run and every laptop.

SEED = 42
END_DATE = date(2026, 11, 30)
DAYS = 90
START_DATE = END_DATE - timedelta(days=DAYS - 1)  # 2026-09-02
GROUND_TRUTH_FILE = config.PROJECT_ROOT / "data" / "ground_truth.json"

# brand_id -> (brand name, {category: ([product names], [(pack size, MRP)])})
CATALOGUE = {
    "BR01": ("Sunrise Foods", {
        "biscuits": (["Marie", "Cream Bites", "Butter Crunch", "Digestive"],
                     [("75 g", 10), ("200 g", 30), ("400 g", 55)]),
        "snacks": (["Masala Chips", "Salted Chips", "Namkeen Mix"],
                   [("30 g", 10), ("90 g", 30)]),
    }),
    "BR02": ("CleanWave", {
        "detergent": (["Power Wash", "Lemon Fresh", "Matic"],
                      [("500 g", 65), ("1 kg", 120), ("2 kg", 230)]),
        "dishwash": (["Lime Bar", "Gel"],
                     [("250 g", 30), ("500 g", 55)]),
    }),
    "BR03": ("Glow Care", {
        "soap": (["Neem", "Sandal", "Aloe"], [("75 g", 25), ("125 g", 40)]),
        "shampoo": (["Silk", "Anti-Dandruff"], [("80 ml", 50), ("180 ml", 110)]),
        "toothpaste": (["Fresh Gel", "Clove Shield"], [("100 g", 55), ("150 g", 80)]),
    }),
}

MANAGERS = [("AM01", "Ravi Kumar"), ("AM02", "Sunita Rao")]

SALESMEN = [
    ("S01", "Arun", "AM01", 0.97),
    ("S02", "Bhavana", "AM01", 0.95),
    ("S03", "Chetan", "AM01", 0.90),
    ("S04", "Deepa", "AM02", 0.92),
    ("S05", "Imran", "AM02", 0.65),
    ("S06", "Farah", "AM02", 0.85),
]

AREAS = [
    "Jayanagar", "Koramangala", "BTM Layout", "HSR Layout", "Banashankari", "JP Nagar",
    "Basavanagudi", "Wilson Garden", "Indiranagar", "Domlur", "Ulsoor", "Frazer Town",
    "Malleswaram", "Rajajinagar", "Yeshwanthpur", "Hebbal", "RT Nagar", "Vijayanagar",
]


BEAT_DAYS = [(1, 4), (2, 5), (3, 6)]  # beat 1: Mon+Thu, beat 2: Tue+Fri, beat 3: Wed+Sat

RETAILER_COUNT = 120
SHOP_NAMES = ["Sri Lakshmi", "Balaji", "Ganesh", "New Krishna", "Annapoorna", "Om Sai",
              "Raghavendra", "Venkateshwara", "Mahalakshmi", "Royal", "Sagar", "Durga"]
CHANNEL_SUFFIX = {"grocery": "General Stores", "chemist": "Medicals", "modern_trade": "Supermart"}



# SKUs: build the catalogue, then give each SKU a hidden sales profile.

def build_skus(rng: random.Random) -> tuple[list[tuple], dict]:
    """Return SKU rows for the skus table, plus each SKU's hidden sales profile."""
    # one row per brand x category x product x pack size.
    rows = []
    for brand_id, (_, categories) in CATALOGUE.items():
        for category, (products, packs) in categories.items():
            for product in products:
                for pack_size, mrp in packs:
                    sku_id = f"SKU{len(rows) + 1:03d}"
                    # retailer margin 12-20%: PTR is that much below MRP
                    ptr = round(mrp * (1 - rng.uniform(0.12, 0.20)), 2)
                    rows.append([sku_id, brand_id, f"{product} {pack_size}", category,
                                 pack_size, mrp, ptr, None])  # launch_date filled below

    # give each SKU a sales profile. Shuffle first so profiles are spread
    # across brands instead of the first SKUs all being "new".
    order = list(range(len(rows)))
    rng.shuffle(order)
    profiles = (["new"] * 4 + ["dead"] * 4 + ["dying"] * 3 + ["slow"] * 12
                + ["fast"] * (len(rows) - 23))

    traits = {}
    for index, profile in zip(order, profiles):
        row = rows[index]
        if profile == "new":
            # launched 10-25 days before the end: too new to judge as dead
            launch = END_DATE - timedelta(days=rng.randint(10, 25))
        else:
            launch = START_DATE - timedelta(days=rng.randint(200, 1000))
        row[7] = launch.isoformat()

        # weight = how strongly retailers pick this SKU when they order
        weight = {
            "fast": rng.uniform(3.0, 6.0),
            "slow": rng.uniform(0.3, 0.8),
            "dying": rng.uniform(2.0, 4.0),   # sells normally, then stops
            "new": rng.uniform(1.5, 3.0),
            "dead": 0.0,                      # stock sitting, never sells
        }[profile]
        traits[row[0]] = {"profile": profile, "weight": round(weight, 2)}
        if profile == "dying":
            traits[row[0]]["stops_selling_on"] = (START_DATE + timedelta(days=30)).isoformat()

    return [tuple(row) + (1,) for row in rows], traits



# Beats and PJP: who covers which route on which day.

def build_beats_and_pjp() -> tuple[list[tuple], list[tuple]]:
    """18 beats (3 per salesman) and the weekly plan that covers them."""
    beats, pjp = [], []
    for s_index, (salesman_id, *_rest) in enumerate(SALESMEN):
        for b_index, weekdays in enumerate(BEAT_DAYS):
            n = s_index * 3 + b_index          # 0..17
            beat_id = f"B{n + 1:02d}"
            area = AREAS[n]
            beats.append((beat_id, f"{area} Beat", area))
            for weekday in weekdays:
                pjp.append((salesman_id, weekday, beat_id))
    return beats, pjp



# Retailers: shops on each beat, and which brands each one buys.

def build_retailers(rng: random.Random, beats: list[tuple]) -> tuple[list[tuple], dict]:
    """120 retailers spread across the beats, plus which brands each one buys."""
    rows, traits = [], {}
    for i in range(RETAILER_COUNT):
        retailer_id = f"R{i + 1:03d}"
        beat_id = beats[i % len(beats)][0]          # round-robin: 6-7 shops per beat
        channel = rng.choices(["grocery", "chemist", "modern_trade"], weights=[65, 25, 10])[0]
        name = f"{rng.choice(SHOP_NAMES)} {CHANNEL_SUFFIX[channel]}"
        onboarded = START_DATE - timedelta(days=rng.randint(60, 1500))
        rows.append((retailer_id, name, channel, beat_id, onboarded.isoformat()))

        # Which brands this shop buys. Chemists rarely stock food; a few grocery
        # shops skip a brand entirely -> real "distribution gaps" for the gaps tool.
        brands = {"BR01", "BR02", "BR03"}
        if channel == "chemist":
            brands = {"BR03"} if rng.random() < 0.7 else {"BR02", "BR03"}
        elif rng.random() < 0.15:
            brands.discard(rng.choice(sorted(brands)))
        traits[retailer_id] = {"channel": channel, "brands_bought": sorted(brands)}
    return rows, traits



# Main: build everything, write it to the database, save the answer key.

def main() -> None:
    # Step 1: one random generator with a fixed seed, passed to every builder.
    rng = random.Random(SEED)

    # Step 2: build every master table in memory.
    brands = [(brand_id, name) for brand_id, (name, _) in CATALOGUE.items()]
    skus, sku_traits = build_skus(rng)
    salesmen = [(sid, name, mid, (START_DATE - timedelta(days=rng.randint(90, 1200))).isoformat())
                for sid, name, mid, _ in SALESMEN]
    beats, pjp = build_beats_and_pjp()
    retailers, retailer_traits = build_retailers(rng, beats)

    # Step 3: start from an empty database, then insert parents before children
    # (brands before skus, beats before retailers), or foreign keys would reject rows.
    create_schema(reset=True)
    conn = connect()
    try:
        conn.executemany("INSERT INTO brands VALUES (?, ?)", brands)
        conn.executemany("INSERT INTO skus VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", skus)
        conn.executemany("INSERT INTO managers VALUES (?, ?)", MANAGERS)
        conn.executemany("INSERT INTO salesmen VALUES (?, ?, ?, ?)", salesmen)
        conn.executemany("INSERT INTO beats VALUES (?, ?, ?)", beats)
        conn.executemany("INSERT INTO retailers VALUES (?, ?, ?, ?, ?)", retailers)
        conn.executemany("INSERT INTO pjp VALUES (?, ?, ?)", pjp)
        conn.commit()

        # Step 4: count what landed, straight from the database.
        for table in ["brands", "skus", "managers", "salesmen", "beats", "retailers", "pjp"]:
            count = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            print(f"{table:<10} {count:>4}")
    finally:
        conn.close()

    # Step 5: save the answer key next to the database.
    ground_truth = {
        "seed": SEED,
        "start_date": START_DATE.isoformat(),
        "end_date": END_DATE.isoformat(),
        "skus": sku_traits,
        "salesmen": {sid: {"pjp_adherence": adh} for sid, _, _, adh in SALESMEN},
        "retailers": retailer_traits,
    }
    GROUND_TRUTH_FILE.write_text(json.dumps(ground_truth, indent=2))
    print(f"answer key -> {GROUND_TRUTH_FILE}")


if __name__ == "__main__":
    main()