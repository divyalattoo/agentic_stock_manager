# DistroIQ Lecture Notes: Index

DistroIQ is the capstone: an AI operations analyst for an FMCG distributor (one distributor, 3 brands, 45 SKUs, 120 retailers, 6 salesmen, 90 days of synthetic data). These notes cover the course from the start of the build to Lesson 2.1, synthesised from sessions between 2026-12-01 and 2026-12-06. They include the concept and code questions raised along the way.

## Files

| File | What it covers |
|---|---|
| 01 Foundations - Code Computes, Agents Reason | The iron rule, the agent loop picture, where AI adds value and where a report is better, how DistroIQ maps to the course |
| 02 Project Setup - Config, Model Switch and AWS | config.py, the get_llm() factory, fail fast, packages and `python -m`, pip extras, AWS identity, Regions, Bedrock access and control vs data plane |
| 03 Data Model - Masters, Transactions and the Stock Ledger | Masters vs transactions, ledger vs snapshot, orders vs invoices and fill rate, stock buckets, returns with NULL retailer, constraints, foreign keys, the JOIN vs WHERE trap |
| 04 Synthetic Data and Ground Truth | Planting truth, facts vs conclusions, the answer key, seeds and reproducibility, the simulator's day loop |
| 05 Stock Health - Business Logic in Code | The classification rule, as-of date, CTE SQL, brand resolution, share percentages, bugs met and their lessons |
| 06 What Is an Agent - create_agent vs the Hand-Written Loop | An agent = model + tools + instructions + loop; what ask.py, loop.py and plan.py each do and why; what create_agent adds; when to use which |
| 07 The Agent Loop by Hand | The hand-written loop, requests vs data, why models produce tool calls, bind_tools, allow-list, tool_call_id, step cap, token growth |
| 08 Tools and the First Agent | The four layers, connection handling, what the model sees (JSON Schema), tool rules, the create_agent version (ask.py), failures in traces and their fixes, the triage method |
| 09 Temperature and Sampling | Softmax with temperature and a worked example, top-k and top-p, what T = 0 does and does not guarantee, which temperature for which task |
| 10 Workflow vs Agent | Who decides the steps; the right-sizing ladder; why plan.py is a workflow; "is this just an app?" answered |
| 11 Structured Output | Pydantic forms, with_structured_output vs response_format, the stuck-stock workflow, model output as untrusted input, course sources |
| 12 Tokens, Cost and the Context Window | Tokens and tokenizers, input vs output pricing and speed, reasoning tokens, the context window vs rate limits, cost maths, measured runs, levers to cut tokens |
| 13 Your First Eval Set | Cases, one behaviour each, rule-based checks, pass rate over k runs, closures and functions as values, the grounded-amounts fact check, the first baseline and the curly-apostrophe check bug |
| 14 LangGraph - The Agent Loop as a Graph | State, nodes, edges, reducers; the loop as three arrows; proof that create_agent is this graph; which agent is the main one |
| 15 More Tools and Tool Choice | The five tools, allow-listed SQL columns, aggregate-then-join, raise vs return at the boundary, what the traces taught, SQL vs Python vs pandas |
| 16 Writing SQL the Human Way | Execution order, grain, anchor table, lookup vs fan-out joins, building FILL_SQL step by step, COALESCE, cheat-sheet and practice |

## Roadmap

The full lesson-by-lesson plan, checked against all course material, is in **Roadmap and Course Coverage**. Summary:

| Module | Content | Status |
|---|---|---|
| 1 | Data, synthetic data, first tool, first agent | Done |
| 2 | Agent loop by hand, workflow vs agent + structured output, tokens and cost, first eval set | Done |
| 3 | LangGraph, more tools, scoped tools, short and long-term memory, tracing on | 3.1 done, 3.2 nearly done |
| 4 | Guardrails (three layers), injection and PII, text-to-SQL with a repair loop, red-teaming | |
| 5 | RAG over scheme circulars: by hand, hybrid, rerank, agentic RAG, citations, RAG triad | |
| 6 | Discount-claim workflow: rules, documents to JSON, human approval, idempotency, self-consistency | |
| 7 | Multi-agent brief, reasoning patterns (self-refine, CRITIC, plan-execute, Reflexion) | |
| 8 | Evals: severity gates, judges and kappa, trajectories, simulated users, CI gate | |
| 9 | Production harness: tracing, reliability patterns, budgets, versioning, API, UI, Docker, MCP | |
| 10 | Deploy: ECS Fargate, OIDC CI/CD, Lambda vs ECS vs AgentCore | |
| 11 | Portfolio, model card, system design write-up, other frameworks, interviews | |
| Extra | Transfer project (NPS capstone) after Module 7; optional coding agent; context ledger rebuild | |

## Learning Path: By Hand First, Then the Library

Each module opens with a short by-hand step that shows the mechanism, then switches to the library used from then on. Notes follow the same order.

| Module | By hand first (to understand) | Then the library (what we keep) |
|---|---|---|
| 2 | Agent loop (`loop.py`) | `create_agent` (`ask.py`, `plan.py`) |
| 3 | The loop drawn as a LangGraph graph; passing the message history yourself | `create_agent` as the prebuilt graph; checkpointer memory with `thread_id` |
| 4 | Input and output checks in plain code; read-only SQL | Guardrail middleware |
| 5 | Chunking, embeddings, cosine search with numpy; BM25 + RRF | Chroma vector store; retriever as a tool |
| 6 | The idea of pausing and resuming a workflow | LangGraph workflow with `interrupt()` and a durable checkpointer |
| 7 | Specialists called one after another, then with `asyncio.gather` | LangGraph fan-out and fan-in |
| 8 | Eval loop, pass rate, confidence interval by formula | LLM judge, kappa, GitHub Actions gate |
| 9 | Timing and logging callbacks; an MCP client by hand | LangSmith or Langfuse tracing; FastMCP server; FastAPI, Streamlit, Docker |
| 10 | Container run locally; ECS deployed by hand | GitHub Actions with OIDC |

Default from now on: `create_agent` for tool-using agents, LangGraph `StateGraph` for workflows that need explicit control.

## Open Threads

- **"Stuck" stock reliability (Module 8).** The model sometimes checks only dead stock and miscomputes totals (it stated Rs 13,128 where the truth is 14,128.38). Planned code fix: a `stuck` filter (dead + non_moving) in the tool and `matching_stock_value_inr` / `matching_share_of_stock_value_pct` computed in code, then measured as a pass rate over repeated runs.
- **Data-quality checks (Module 8).** Invoices keep a copy of the order's retailer and salesman; a check that the copies always agree is deferred, along with ledger-vs-invoice balancing and no negative stock.
- **Bedrock access.** Every model call in ap-southeast-2 returns `Operation not allowed` (account-level hold on a new account). The code path is proven; switching is `LLM_PROVIDER=bedrock` once AWS unblocks the account.
- **Formatting consistency.** The model formats rupees loosely (decimals, symbols). Presentation should be done in code (Module 9).
- **Advice quality.** Suggestions such as promoting an already fast SKU are judgement calls; measuring advice quality is for LLM-judge evals (Module 8).
- **PJP and gaps tools.** The data already contains S05's missed beats and brand gaps; tools for them come later.
- **Actions with approval (Module 6).** The agent only advises today; creating returns or schemes requires a human approval step.
