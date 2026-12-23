# More Tools and Tool Choice

> With several tools the agent must choose and combine them, and the next tool can depend on what the last one returned; most failures then come from a missing fact in a tool's output, an unclear tool description, or vague business vocabulary, and each is fixed in the layer that owns it.

Sessions covered: 2026-12-21 to 2026-12-24 (Lessons 3.2a and 3.2b: `sales.py`, `field.py`, `fill.py`, `gaps.py`, `registry.py`, and the traces that followed).

---

## Why This Exists

With one tool, the agent could only decide "call it or not", which made it feel like "just an app". Five tools turn questions like "How is Imran doing?" or "Which beats are declining, and is the salesman the reason?" into real decisions: which tools, in what order, based on what each one showed.

## Mental Model: The Five Tools

| Tool | Answers | Finding in the data |
|---|---|---|
| `stock_health` | Fast, slow, non-moving, dead, new SKUs and stock value | 4 dead, 3 non-moving SKUs |
| `sales_performance` | Net sales vs the previous period, by salesman, beat or brand | S05 Imran -21.8%; Rajajinagar beat -55.0% |
| `pjp_adherence` | Planned beat days vs days actually worked | S05 52/77 = 67.5% over 90 days (planted 0.65) |
| `fill_rate` | Units invoiced / units ordered, sales lost to stock-outs | Overall 95.7%; Masala Chips 30 g at 49.9% |
| `distribution_gaps` | Active retailers buying nothing of a brand | Sunrise Foods 33, CleanWave 26, Glow Care 6 gaps (exactly the answer key) |

All five live in one list, `ALL_TOOLS` in `distroiq/tools/registry.py`, which every agent imports. A separate file, not `distroiq/tools/__init__.py`, avoids circular imports, because tool files import each other.

## How It Works: New Techniques

### Column names come from an allow-list

The model chooses `group_by` ("salesman", "beat", "brand"), which changes which column the SQL groups by. Placeholders carry values only, never column names, so code maps the model's word to a fixed column:

```python
GROUP_COLUMNS = {"salesman": "i.salesman_id", "beat": "r.beat_id", "brand": "s.brand_id"}
sql = SALES_SQL.format(group_column=GROUP_COLUMNS[group_by])
```

Model text never enters the SQL string; an unknown word is refused before any SQL runs.

### Aggregate one side before joining two "many" tables

`fill_rate` compares ordered units (order lines) with invoiced units (invoice lines). Joining them directly would repeat an order line once per invoice if an order ever had two invoices, double-counting ordered units. Invoiced units are summed per order and SKU first in a CTE, then joined with `LEFT JOIN` (an order line with no invoice still counts as ordered) and `COALESCE(inv.qty, 0)`.

### Business rules written as plain Python

PJP adherence walks every day of the window in Python: on a planned working day, did the salesman visit his planned beat? SQL supplies plain lists (the plan, the visits as a set of `(date, salesman, beat)` tuples); Python applies the rule so it reads like the definition. Gaps work the same way: a set of `(retailer, brand)` pairs, then `if (retailer_id, brand_id) not in bought`.

### Layer 2 raises, layer 3 catches and returns

`resolve_salesman` must `raise ValueError(...)` when no name matches: its caller treats the return value as a salesman ID and cannot tell an error string from a real ID. A `try/except` inside it cannot produce that error, because `except` only catches what something raised; with no match the function would fall off the end and return `None`, which meant "everyone". The tool at the boundary catches the error and returns `{"error": ...}`: the model can tell that labelled value is an error, and the agent never crashes. `except ValueError` (our helpful messages) comes before `except Exception` (unexpected bugs, reported by type name only).

## The Details That Matter: What the Traces Taught

| Observed | First wrong step | Fix and layer |
|---|---|---|
| "How is Imran doing?" called only sales and guessed "indicating fewer visits" | A needed tool not called; a cause stated without evidence | Prompt (4): a salesman's performance means sales AND PJP; never state a cause the tools do not show |
| "How many days did S05 skip?" answered "the tool does not report skipped days" | The model correctly refused to subtract 25 - 16 | Tool output (2): `missed_days` computed in code |
| "Which beats are declining, and is the salesman the reason?" said no beat-to-salesman mapping exists | True: the link was missing (the edit had not been saved) | Tool output (2): `covered_by` for beats from the PJP |
| `non_moving` eval case fell from 3/3 to 0/3 after adding tools | Wrong tool chosen: "stopped selling" sounded like a sales question | Descriptions (3): `stock_health` owns SKU-level questions; `sales_performance` says it lists no SKUs |
| An amount written as "41 K" | Format rule broken | Prompt (4): never abbreviate amounts |

> When the model needs a number, code puts it in the tool output. When the model needs a link between facts, code puts the link in the tool output.

Further lessons from the same stretch:

- **An agent saying "the data doesn't contain X" may be right.** Check before blaming the model; here it named the exact missing fact and the next call it would make.
- **Strict prompt rules make models literal.** "Never subtract" produced a correct but unhelpful refusal; the fix is to compute in code, not to relax the rule.
- **The model sees only the decorated function's docstring.** A sentence added to the module docstring at the top of the file never reaches it. Verify with `tool.description`.
- **Adding tools can break unrelated questions.** That is what the regression run is for.
- **Errors are not failures.** A run of 39 cases where 26 hit a rate limit (HTTP 429) scored 41%, which says nothing about the agent. The runner must count errors separately and pause between runs (deferred to the next eval run).
- **Sanity checks catch silent bugs.** A coverage of 150.8% exposed counters created once outside the brand loop instead of fresh per brand.
- **Aliasing**: `gaps.append(retailer_info)` stores a reference to the same dictionary that is in `active`; harmless while nothing modifies it, but `dict(retailer_info)` makes an independent copy.

## Tradeoffs: SQL, Plain Python or pandas

| Tool | Best for | In DistroIQ |
|---|---|---|
| SQL | Filtering, joining and summing data that lives in a database; push computation to the data | All five tools' queries |
| Plain Python | Business rules that must read like the rule; small results turned into JSON | PJP calendar walk, gaps, classification |
| pandas | Analysis on tables: pivots, rolling trends, statistics, CSV or Excel input | Weekly brief (Module 7), eval analysis (Module 8), NPS transfer project |

A pandas `crosstab` is a natural fit for the gaps matrix, but for 120 retailers by 3 brands the plain loop reads like the rule, needs no extra dependency in the core, and still needs the separate "active retailers" step.

## Connected Concepts

See: LangGraph, Tools and the First Agent (triage table), Writing SQL the Human Way, Your First Eval Set, Safe SQL (Module 4).

## Open Threads

- Next eval run: count errors separately and throttle; add cases for `fill_rate` and `distribution_gaps`; re-measure `non_moving` and `brand_by_name`.
- Distinguish facts (must come from tools) from suggested targets (for example "+10% uplift") in the prompt.
- Advice quality ("shift SKUs to another salesman's beat") needs an LLM judge (Module 8).
