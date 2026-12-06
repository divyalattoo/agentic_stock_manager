# Synthetic Data and Ground Truth

> To test an agent you need data whose correct answers you already know: plant the truth first, generate evidence that follows it, build the tool that reads only the evidence, then grade the tool against the planted truth.

Sessions covered: 2026-12-06 (Lessons 1.2a and 1.2b, and the "where does fast/slow come from?" discussion).

---

## Why This Exists

How do you know the dead-stock tool is right? With real company data you cannot: nobody hands you a verified list of dead SKUs. With synthetic data you planted the answer, so you can check. Purely random data would be useless too: it has no patterns for tools to find.

## Mental Model

The exam analogy:

- The **database** is the question paper: raw facts only.
- `data/ground_truth.json` is the **answer key**: "SKU017 was designed to be dead".
- The **tool** is the student: it must reach "dead" from the facts alone.

```
1.2a  plant the truth         SKU017 = dead, S05 skips beats       (ground_truth.json)
1.2b  generate the evidence   90 days of orders and stock behaving that way   (DB)
1.3   build the detective     a tool that reads ONLY the DB and concludes
8     grade the detective     tool answers vs planted truth -> score
```

The same idea in industry: test fixtures (known inputs with known outputs), planted fraud cases to check a fraud system catches them, fire drills.

## How It Works

### Facts versus conclusions

"Fast", "slow" and "dead" are not columns in the database, deliberately.

| | Facts (in the database) | Conclusions (worked out) |
|---|---|---|
| Examples | "SKU007 sold 4 units on 12 Sep", launch date, stock 180 | "SKU007 is slow-moving" |
| Who creates it | The business, as events happen | Analysis: the tool |
| Stored | Yes | No, calculated when asked |

If the profile were a column, the tool could read the answer instead of working it out, and the test would prove nothing. The answer key stays outside the database.

### Hidden personalities

| Trait | What the data shows | Tool that should find it |
|---|---|---|
| SKU profile: fast / slow / dying / dead / new | Sales speed | Stock health |
| Salesman PJP adherence (S05 = 0.65) | Missed beats: S05 worked 52 days vs 69-75 for others | PJP adherence (later) |
| Retailer brands bought (most chemists only Glow Care) | Brands missing at some shops | Distribution gaps (later) |

The planted truth is not the business rule. The generator decides how a SKU behaves ("dead = never ordered"). The tool needs a definition that works on any data. And the evidence is noisy on purpose (stock-outs, lucky weeks), so tool and answer key may disagree on borderline cases; Module 8 measures how often they agree.

### Reproducibility with a seed

`random.Random(42)` produces the same "random" sequence on every run and every machine. Same seed plus a fixed `END_DATE` (2026-11-30, not "today") gives an identical database, so tests can expect exact numbers. Proof: the file fingerprint (`shasum data/ground_truth.json`) was identical before and after re-running. Sets and dictionaries do not promise an order, so the code sorts before random picks to stay reproducible.

## Code

### Dealing profiles to SKUs

Each SKU gets a hidden profile, a launch date consistent with it, and a selling weight. Shuffled positions plus a fixed deck gives a random but reproducible assignment.

```python
# Step 1: shuffle the POSITIONS of the 45 SKUs (rows stays in SKU order).
order = list(range(len(rows)))          # [0, 1, ..., 44]
rng.shuffle(order)

# Step 2: a fixed deck of 45 profiles: 4 new, 4 dead, 3 dying, 12 slow, 22 fast.
profiles = (["new"] * 4 + ["dead"] * 4 + ["dying"] * 3 + ["slow"] * 12
            + ["fast"] * (len(rows) - 23))

# Step 3: deal: zip pairs the i-th shuffled position with the i-th profile.
for index, profile in zip(order, profiles):
    row = rows[index]
    # A new SKU must have a recent launch date, or the simulation is inconsistent.
    if profile == "new":
        launch = END_DATE - timedelta(days=rng.randint(10, 25))
    else:
        launch = START_DATE - timedelta(days=rng.randint(200, 1000))
    row[7] = launch.isoformat()          # launch_date IS a real column: a fact

    # weight = relative popularity when retailers pick SKUs; 0 = never picked.
    weight = {"fast": rng.uniform(3.0, 6.0), "slow": rng.uniform(0.3, 0.8),
              "dying": rng.uniform(2.0, 4.0), "new": rng.uniform(1.5, 3.0),
              "dead": 0.0}[profile]
    traits[row[0]] = {"profile": profile, "weight": round(weight, 2)}   # -> answer key only
```

1. `zip(order, profiles)` pairs items position by position, so whichever SKUs land first in the shuffle become "new".
2. `launch_date` is stored because the business knows it. The profile is not stored.
3. Weight works through `rng.choices(candidates, weights=...)` in the simulator: weight 5 is picked about ten times as often as 0.5, and weight 0 is never picked. That is how "dead" becomes real: it never appears in any order.
4. Building the weight dictionary evaluates all five random draws even though one is used. Still reproducible, but it shows why you cannot predict which random number each line consumes.

### The simulator in one picture

```
opening stock (2 Sep)
for each day:
    new SKU launched today?  -> GRN
    Monday?                  -> reorder to ~21 days of cover (15% chance supply fails)
    not Sunday?              -> each salesman works his PJP beat (or skips the day)
                                each shop: visit -> order? -> invoice what is in stock
                                maybe collect a return note (30% bulk, retailer NULL)
    random warehouse damage
    month end?               -> purchase return of all non-saleable stock
```

Design points worth keeping:

1. `ledger()` is the single door for stock changes: it writes the ledger row and updates in-memory stock together, so they can never drift apart. Same idea as `get_llm()` and `connect()`.
2. Invoices bill `min(ordered, in stock)`. The gap is lost sales, which creates fill rate below 100%.
3. A run-twice guard refuses to add transactions on top of existing ones, because a second run would silently double every sale.
4. Every INSERT names its columns, so the code does not depend on the column order in the table.

## The Details That Matter

- Grading the tool later worked exactly: the stock tool found the 4 dead, 3 dying (as non_moving), 4 new, 12 slow and 22 fast SKUs from facts alone.
- The `fill_rate` query needed `1.0 *` to force decimal division; integer division in SQLite returns 0.

## Connected Concepts

See: Data Model, Stock Health Business Logic, Evals (Module 8, where the answer key becomes an automated test).
