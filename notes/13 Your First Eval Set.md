# Your First Eval Set

> An eval set is a fixed list of questions, each with the behaviour you expect, checked by code and run several times, so the agent's quality becomes a measured pass rate instead of an impression from one run.

Sessions covered: 2026-12-21 (Lesson 2.4, `distroiq/evals/run.py`, the first baseline, and the check bug it exposed). Course sources: KB-05b D3, KB-06, KB-07d §11.

---

## Why This Exists

The "stuck" question passed once and failed on another run with identical code. A prompt fix that worked once has only been observed once, and every fix risks breaking something that used to work. The course's rule is to decide what "good" means before looking at results, so evals start early and small, and Module 8 grows the same harness.

## Mental Model

| Idea | Meaning |
|---|---|
| Eval case | One question plus one expected behaviour |
| One behaviour per case | A failure says exactly what broke |
| Rule-based checks first | Code checks what code can check; an LLM judge (Module 8) is for what it cannot |
| Pass rate over k runs | 3/3 solid, some passes = flaky, 0/3 broken |
| Regression | Re-run the set after every change |
| Baseline | The score recorded before fixing anything; fixes must raise it |

## How It Works: Build It in Thinking Order

The file follows the order a person designs an eval, each part using only what came before:

| Section | Question answered | Contents |
|---|---|---|
| 0. Plan (docstring) | Which behaviours matter? | Nine behaviours in plain words |
| 1. Facts | What is actually true? | `FACTS` from `compute_stock_health()`, sets `DEAD`, `NON_MOVING`, `FAST`, `NEW`, `GLOW_DEAD`, `NOT_FAST` |
| 2. One run | What did the agent do? | `Run` dataclass, `normalize`, `run_once`, `mentioned` |
| 3. Checks | How is a run judged? | `mentions_all`, `mentions_none`, `called_tool`, `says`, `no_tool_calls`, `grounded_amounts` |
| 4. Cases | The plan as code | `CASES`: id, question, checks |
| 5. Runner | Run everything and report | `run_case`, `main` |

Per case: ask the agent once, apply all of that case's checks to the same answer, repeat k times. Only `run_once` calls the model; checks are plain Python and cost nothing. A run passes only if every check passes.

## Code: The Patterns Worth Remembering

### A check maker (closure)

```python
def mentions_none(forbidden: set, label: str):
    def check(run):
        wrong = []
        for sku_id in sorted(forbidden):
            if mentioned(run, sku_id):
                wrong.append(sku_id)
        if wrong:
            return False, f"{label}: wrongly listed {wrong}"
        return True, label
    return check
```

1. Two moments. When the file loads, `mentions_none(DEAD, "...")` builds `check` and stores it in `CASES`; no run exists yet, `run` is an empty slot. During the eval, the runner calls `check(run)` with a real answer.
2. The inner function remembers `forbidden` and `label` from the call that built it: a **closure**. Analogy: a printed inspection form with the rule filled in; the answer to inspect is handed over later.
3. Every check has the same shape (take a run, return `(passed, message)`), so the runner can call any check the same way.

### Passing a function as a value

`called_tool(status_dead_or_all, "...")` passes the function itself, without brackets. Inside `called_tool`, the parameter `args_ok` is whichever rule was handed in, and it is called later on each tool call's arguments. With brackets it would run immediately and pass its result instead.

### The mini fact check

```python
def grounded_amounts(run):
    tool_numbers = []
    for text in run.tool_texts:
        try:
            tool_numbers.extend(numbers_in(json.loads(text)))
        except json.JSONDecodeError:
            pass
    stated = []
    for amount_text in AMOUNT.findall(run.answer):
        stated.append(float(amount_text.replace(",", "")))
    invented = []
    for amount in stated:
        is_grounded = False
        for number in tool_numbers:
            if abs(amount - number) <= 1:
                is_grounded = True
                break
        if not is_grounded:
            invented.append(amount)
    if invented:
        return False, f"invented amounts {invented}"
    return True, f"{len(stated)} amounts grounded"
```

1. A regular expression finds every rupee amount in the answer.
2. `numbers_in` walks the tool JSON recursively. `isinstance(value, type)` is a built-in that answers "is this value of that type?"; booleans are excluded first because `True` counts as an `int` in Python. Each call handles one level and calls itself on nested parts.
3. An amount more than Re 1 from every tool number is invented. This would have caught the earlier "Rs 13,128".

## In Practice: The First Baseline

`run 3` before any fix: 20/27 runs passed (74%), 51 model calls, about 62,000 tokens, Rs 1.41 at placeholder prices.

| Case | Result | Diagnosis |
|---|---|---|
| stuck_both | 0/3 | Real agent failure: "stuck" read as dead only, consistently at temperature 0. Fix planned in Module 8 |
| brand_by_name | 2/3 | Real but minor: an amount abbreviated ("41 K") broke the copy-exactly rule. Display formatting in code later |
| out_of_scope | 0/3 | **A bug in the check**: the agent refused correctly, but wrote `don’t` (curly apostrophe U+2019) and a narrow no-break space (U+202F); the keyword check searched for plain characters |

`repr(answer)` exposed the cause: `print` shows text as a person sees it; `repr` shows the characters the computer compares. The fix was **text normalisation** before checking: hyphens and dashes to `-`, curly quotes to `'`, no-break and thin spaces to a plain space. The bug and its fix were committed separately so the history shows both.

## The Details That Matter

> When a case fails, read the actual answer before blaming the agent. A check that fails correct answers is a bug in the measuring tool.

- Keyword checks (`says`) are cheap and exact but brittle for language; Module 8 adds a calibrated LLM judge for things code cannot judge.
- A check you have never seen fail is not yet verified: removing a prompt rule and watching its case fail proves the check works.
- Evals are not free. One `run 3` used about 30% of Groq's free daily budget (about 200,000 tokens). Use `run 1` while changing things and `run 3` for the measurement.
- Every failure met from now on should become a new case.

## Connected Concepts

See: Tools and the First Agent (the triage table), Structured Output (model output is untrusted), Tokens and Cost, Evals and the release gate (Module 8).
