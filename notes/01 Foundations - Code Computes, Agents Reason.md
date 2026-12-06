# Foundations: Code Computes, Agents Reason

> An agent is a language model placed in a loop where it can ask your code to run tools; the model decides what it needs and explains results, while deterministic code produces every fact and number.

Sessions covered: 2026-12-01 (capstone choice, first concepts), 2026-12-04 to 2026-12-06 (Module 1 build, "where is the AI?" discussion).

---

## Why This Exists

A language model is very good at understanding a question, choosing what information it needs, and writing a clear explanation. It is unreliable at arithmetic, counting rows, and applying a business rule the same way every time. If an area manager asks "which SKUs are dead?" and the model decides from raw rows, two runs can give two different lists. Nobody can audit that, and nobody should act on it.

The course's central rule exists to prevent exactly this:

> The model asks; code decides. Code computes, agents reason.

The model chooses which tool to call and with which arguments. Your code runs the tool and returns exact facts. The model then explains those facts and suggests actions. It never produces a number of its own.

## Mental Model

```
User question --> MODEL decides what it needs --> asks for a TOOL
                     ^                               |
                     |                      YOUR CODE runs it
                     |                     (SQL, Python rules)
                     +---- tool result (JSON) <------+
          ... repeat until the model has enough ...
                     v
               MODEL writes the answer
```

This is the **agent loop**. In Section 1 of the course I saw it with `current_time` and the calculator: for the GST question the model asked for the calculator; it did not multiply by itself.

The split of work in DistroIQ:

| Task | Model | Code |
|---|---|---|
| Understand "dead stock in Beat 4 for Brand X" | Chooses the tool and its arguments | |
| Classify SKUs as fast / slow / dead | | SQL plus fixed thresholds |
| Eligible discount on a claim | | Scheme rules in Python |
| Approve or reject a claim | Recommends only | Code routes it; a human decides |
| Explain why a beat is underperforming | Reasons over tool outputs | |

## How It Works

### Why the data model comes first

Every DistroIQ answer is a SQL query underneath. If the tables are badly designed, every answer built on them is wrong, regardless of how good the model is. So Module 1 started with the schema, then data, then the first tool, and only then the agent.

### Where the AI actually adds value

For most of Module 1 the project looked like plain scripting. That was deliberate: the tools are the agent's hands, and hands must be deterministic. The AI's job is different:

| Situation | A script or dashboard | The agent |
|---|---|---|
| "Show dead stock" | Perfect. Use a report, not an agent | Adds nothing |
| "Why did Jayanagar sales drop last week?" | You must know which four reports to open and connect them yourself | Decides to check sales, then PJP adherence, then fill rate, and writes one explanation |
| A discount claim arrives as a letter or photo against a scheme circular PDF | SQL cannot read a PDF | Reads the circular (RAG), extracts claim details; code computes the eligible amount; a manager approves |
| Monday brief for the area manager | Fixed template | Specialist agents look at stock, sales and field force; a writer composes; a fact check re-verifies numbers |
| "Same as last week, only Glow Care, in value not units" | Rebuild the filter by hand | Remembers context and preferences |

The AI is for open-ended questions, multi-step investigation, documents and language. The tools are for every number.

## The Details That Matter

- Knowing when not to use an agent is itself a strong design answer. "Dead stock alone is a report" is the right call; the course's decision guide (KB-09) is built around right-sizing like this.
- The agent's capability boundary is its toolbox. When asked "how many days did S05 skip his beat?", the first agent correctly said it had no data source, because its only tool was about stock. The data existed in the database; no tool exposed it.

## Tradeoffs

| Aspect | Detail |
|---|---|
| Advantage | Answers are auditable and repeatable; the model cannot silently change a business rule |
| Limitation | Every capability needs a tool to be written first; the agent can only do what its tools allow |
| When to use an agent | Open-ended questions, multi-step reasoning across several tools, unstructured documents |
| When not to | A fixed question with a fixed answer shape: build a report |

## In Practice: How DistroIQ Maps to the Course

| Course topic | Where in DistroIQ |
|---|---|
| Tool calling, agent loop, structured output | Modules 1-2 |
| LangGraph agent, short and long-term memory, checkpointer | Module 3 |
| Guardrails, prompt injection, PII, safe SQL | Module 4 |
| RAG: chunking, embeddings, hybrid BM25 + vector, RRF, citations | Module 5 (scheme circulars) |
| Human-in-the-loop with `interrupt()`, rules decide money (ClaimSense pattern) | Module 6 (discount claims) |
| Parallel specialists, writer, fact check (analyst in a box) | Module 7 (weekly brief) |
| Evals: labelled cases, LLM judge, kappa, release gate | Module 8 |
| Observability, MCP server, API, UI, Docker | Module 9 |
| ECS Fargate, CI/CD with OIDC, secrets | Module 10 |

Topics with a weak fit: A2A (possible as a manufacturer's scheme agent), debate or swarm (possible for disputed claims), web research. The coding agent (Mini Cursor) does not fit and would be a separate small project.

## Connected Concepts

See: Project Setup, The Agent Loop by Hand, Tools and the First Agent, Stock Health Business Logic.
