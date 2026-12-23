"""Field force: PJP adherence -- did each salesman actually work the beats his plan says?

Layer 2 (compute_pjp_adherence) is pure business logic, testable without a model.
Layer 3 (the pjp_adherence tool) is the adapter the agent calls.

"""

import json
from datetime import timedelta

from langchain.tools import tool

from distroiq.db import connect
from distroiq.tools.stock import latest_data_date

# 1. RULES AND LIMITS
MIN_DAYS = 7
MAX_DAYS = 90
GOOD_ADHERENCE_PCT = 90.0      # at or above: on plan; below: flag for the area manager
SHOW_MISSED_DATES = 5          # list only the most recent missed days, to keep the result small

# 2. BUSINESS LOGIC (layer 2)
def sqlite_weekday(day) -> int:
    """0=Sunday ... 6=Saturday, the numbering the pjp table uses."""
    return day.isoweekday() % 7

def resolve_salesman(conn, salesman: str) -> str:
    """Turn an ID ("S05") or a name ("Imran"), any letter case, into a salesman_id, or refuse clearly."""
    rows = conn.execute("SELECT salesman_id, name FROM salesmen ORDER BY salesman_id").fetchall()
    wanted = salesman.strip().lower()
    for row in rows:
        if row['name'].strip().lower() == wanted or row['salesman_id'].strip().lower() == wanted:
            return str(row['salesman_id'])
    team = []
    for row in rows:
        team.append(f"{row['salesman_id']} {row['name']}")
    raise ValueError(f"No salesman called {salesman!r}. Salesmen: {', '.join(team)}.")

def compute_pjp_adherence(days: int = 30, salesman: str | None = None) -> dict:
    """For each salesman: planned working days vs days he actually visited his planned beat."""
    conn = connect()
    try:
        # Step 1: who to look at -- everyone, or one resolved salesman.
        only_id = None
        if salesman is not None:
            only_id = resolve_salesman(conn, salesman)

        # Step 2: the window.
        as_of = latest_data_date(conn)
        start = as_of - timedelta(days = days-1)

        # Step 3: the plan -- (salesman, weekday) -> planned beat.
        plan = {}
        for row in conn.execute("SELECT salesman_id, weekday, beat_id FROM pjp"):
            plan[(row["salesman_id"], row["weekday"])] = row["beat_id"]

        # Step 4: what happened -- every (date, salesman, beat) with at least one visit.
        visited = set()
        for row in conn.execute(
            """SELECT DISTINCT v.visit_date, v.salesman_id, r.beat_id
            from visits v JOIN retailers r ON r.retailer_id = v.retailer_id
            WHERE v.visit_date between ? and ?""",
            (start.isoformat(), as_of.isoformat()),
        ):
            visited.add((row["visit_date"], row["salesman_id"], row["beat_id"]))
        names = {}
        for row in conn.execute("SELECT salesman_id, name FROM salesmen ORDER BY salesman_id"):
            names[row["salesman_id"]] = row["name"]
    finally:
        conn.close()

    # Step 5: walk every day in the window and compare plan with reality, per salesman.
    results = []
    for salesman_id, name in names.items():
        if only_id is not None and salesman_id != only_id:
            continue
        planned_days = 0
        on_plan_days = 0
        missed_dates = []
        day = start
        while day <= as_of:
            planned_beat = plan.get((salesman_id, sqlite_weekday(day)))
            if planned_beat is not None:
                planned_days += 1
                if (day.isoformat(), salesman_id, planned_beat) in visited:
                    on_plan_days += 1
                else:
                    missed_dates.append(day.isoformat())
            day += timedelta(days=1)

        if planned_days > 0:
            adherence_pct = round(100 * on_plan_days / planned_days, 1)
        else:
            adherence_pct = None

        results.append({
            "salesman_id": salesman_id,
            "name": name,
            "planned_days": planned_days,
            "days_on_plan": on_plan_days,
            "adherence_pct": adherence_pct,
            "below_target": adherence_pct is not None and adherence_pct < GOOD_ADHERENCE_PCT,
            "recent_missed_dates": missed_dates[-SHOW_MISSED_DATES:],
            "missed_days": planned_days - on_plan_days,
        })

    return {
        "as_of": as_of.isoformat(),
        "window": f"last {days} days ({start} to {as_of})",
        "rule": f"adherence = days the salesman visited his planned beat / planned working days; "
                f"below {GOOD_ADHERENCE_PCT}% is flagged",
        "salesmen": results,
    }

@tool(parse_docstring=True)
def pjp_adherence(days:int = 30, salesman:str | None = None) -> str:
    """Check whether salesmen followed their PJP (permanent journey plan): planned beat days vs days actually worked.

    Use this for questions about salesman discipline, missed or skipped beats, field
    coverage, or whether a salesman is doing his rounds.

    Args:
        days: How many recent days to check (7-90). Default 30.
        salesman: One salesman by ID or name, e.g. "S05" or "Imran". Leave empty for everyone.
    """
    try:
        days = max(MIN_DAYS, min(int(days), MAX_DAYS)) 
        return json.dumps(compute_pjp_adherence(days, salesman))
    except ValueError as e:
        return json.dumps({"error": str(e)})
    except Exception as e:
        return json.dumps({"error": f"pjp_adherence failed: {type(e).__name__}"})

# 4. QUICK CHECK
if __name__ == "__main__":
    result = compute_pjp_adherence(90)
    print(f"{result['window']}\n{result['rule']}")
    for s in result["salesmen"]:
        flag = "  <-- below target" if s["below_target"] else ""
        print(f"  {s['salesman_id']} {s['name']:<8} {s['days_on_plan']:>3}/{s['planned_days']:<3} "
              f"= {s['adherence_pct']}%{flag}")