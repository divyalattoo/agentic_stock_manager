# Workflow vs Agent

> In a workflow, code decides the steps and the model only fills judgement slots inside them; in an agent, the model decides the steps as it goes. Use a workflow whenever the steps are known in advance, and an agent only when the next step depends on what was just found.

Sessions covered: 2026-12-06 (the doubt "plan.py fetches the data twice; if we define all analysis in advance, is this just an app?", and the redesign of Lesson 2.2).

---

## Why This Exists

The first version of the stuck-stock plan used `create_agent` with the `stock_health` tool. The model decided whether and how to fetch the data, and then code fetched the same data again to check the answer. Two problems followed:

1. The data was fetched twice, once for the model and once for the check.
2. The model's freedom added only failure modes: in earlier runs it fetched only dead stock and missed non_moving stock entirely.

The steps of that task never change, so the model should never have been choosing them.

## Mental Model

| | Workflow | Agent |
|---|---|---|
| Who decides the steps | Code, in a fixed order | The model, step by step |
| The model's job | Fill judgement slots inside fixed steps | Plan the investigation and judge |
| Use when | The steps are known in advance | The next step depends on what was found |
| DistroIQ | Stuck-stock plan (`plan.py`), claim approval (Module 6), weekly brief (Module 7) | Ask DistroIQ (`ask.py`), "why did Beat 4 drop?" (Module 7) |

> Use code for every fixed step and every number. Use a workflow when the steps are known and you only need the model's judgement. Use an agent only when the steps themselves cannot be known in advance.

The course's right-sizing guide (KB-09) puts these on one ladder: no LLM at all (SQL, rules) → one call with structured output → one call with retrieval → fixed workflow with the LLM inside steps → single agent with tools → specialists → plan-execute-validate → debate. Move one row down only when a trace or eval shows the current row failing for a reason the next row fixes.

## How It Works

The stuck-stock plan as a workflow:

```
Step 1  CODE   get the stuck SKUs, once
Step 2  MODEL  choose an action and a reason per SKU, returned as a validated form
Step 3  CODE   check the form against the SAME facts; add quantities and rupee values
```

The model never decides what to fetch, so it cannot forget non_moving stock, and nothing is fetched twice.

### Where the pattern comes from in the course

- Inventory agent step 07 and Trip Buddy step 07: a **fixed pipeline** where code fetches the record, code runs the calculation tool, and an explain chain is told "calculations done by trusted tool, do NOT redo them". Step 08 is the agent.
- ClaimSense, Brown, the finance relay: fixed workflows with the LLM inside steps.

## The Details That Matter: "Is This Just an App?"

We do not define all the analysis in advance. We define the building blocks. Tools are like spreadsheet functions (SUM, VLOOKUP, a pivot table): fixed and reliable. The agent is the analyst who decides which to use, in what order, for a question nobody wrote a report for.

What code alone cannot do and the model can:

| Need | Why code alone cannot |
|---|---|
| Unplanned questions ("is Beat 4 down because of the salesman or stock?") | No report exists; which tool comes next depends on the last result |
| Vague language ("the stuff not moving in the south beats") | Code needs exact parameters |
| Unstructured input (claim letters, invoice photos, scheme PDFs) | SQL cannot read them |
| Judgement with an explanation (grey-area claims, which action fits this SKU) | Rules cover the clear cases only |
| Writing (the weekly brief) | Templates cannot prioritise |

Honest limit: in `plan.py`, a rule could make most action choices (dead and high value → return to company). If a rule can decide, a rule should decide; the model then adds reasons and handles edge cases. The agent's real value grows from Module 3, when it has several tools and must choose between them.

## Tradeoffs

| | Workflow | Agent |
|---|---|---|
| Reliability | High: steps cannot be skipped | Lower: the model may skip or repeat steps |
| Cost and latency | Predictable, usually fewer calls | Varies per question |
| Flexibility | Only the questions it was built for | Open-ended questions |

## Connected Concepts

See: What Is an Agent, Structured Output, Tools and the First Agent, Right-sizing guide (KB-09 §2).
