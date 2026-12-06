# Temperature and Sampling

> Temperature controls how a model draws each next token from its ranked candidates: low temperature almost always takes the top candidate, high temperature gives lower-ranked ones a real chance, which changes variety but not correctness.

Sessions covered: 2026-12-06. Course sources: KB-02 (foundations), KB-07b (self-consistency), KB-05a and KB-06 (non-determinism in agents and evals), KB-06 and KB-07c (models that reject temperature).

---

## Why This Exists

The same question to the same agent gave different answers on different runs: one checked dead and non_moving stock and stated no wrong total; another checked only dead stock and stated a wrong total. Temperature is the main knob behind that variation.

## Mental Model

A model writes one token (a word or part of a word) at a time. At each step it has a list of candidates with scores, and it draws one. Temperature decides how the draw works. The course analogy: mother's dal (low temperature, the same reliable taste) versus an experimenting chef (high temperature, sometimes brilliant, sometimes odd).

Terms: the model produces **logits** (raw scores) per candidate token; **softmax** turns scores into probabilities; **sampling** draws one token by those probabilities; **temperature T** divides the scores before softmax:

> probability = softmax(score / T)

## How It Works

Algorithm:

1. Divide each candidate's score by T.
2. Compute e to the power of each result.
3. Add them up.
4. Each candidate's probability = its value divided by the total.
5. Draw one candidate using those probabilities.

Dry run for "Dead stock should be ___" with scores returned 2.0, discounted 1.5, cleared 1.0:

| T | returned | discounted | cleared |
|---|---|---|---|
| 0 (greedy) | 100% | 0% | 0% |
| 0.5 | 67% | 24% | 9% |
| 1 | 51% | 31% | 19% |
| 2 | 42% | 33% | 25% |

At T = 1: scores/1 = 2.0, 1.5, 1.0; e^x = 7.39, 4.48, 2.72; total 14.59; probabilities 51%, 31%, 19%. Dividing by T = 0.5 doubles the gaps; dividing by T = 2 halves them. T = 0 cannot divide, so providers treat it as "always take the top candidate" (**greedy decoding**).

An answer is hundreds of draws in a row. One different early word sends the rest of the answer down another path, which is why runs differ.

### Top-k and top-p

These cut the candidate list before the draw. **Top-k = 2** keeps the two best candidates. **Top-p = 0.8** (nucleus sampling) keeps the smallest group of top candidates whose probabilities sum to at least 80%. Usually only temperature is changed; some providers reject requests that set both temperature and top-p (the course notes this caused errors with Claude models via Bedrock through Mem0).

## Code

Setting temperature 0 for both providers in `llm.py`:

```python
    if provider == "groq":
        return init_chat_model(
            config.GROQ_MODEL_ID,
            model_provider="groq",
            temperature=0,        # most likely token every time: repeatable, not guaranteed correct
            max_retries=5,
        )

    if provider == "bedrock":
        return init_chat_model(
            config.BEDROCK_MODEL_ID,
            model_provider="bedrock_converse",
            region_name=config.AWS_REGION,
            temperature=0,
        )
```

1. The setting lives in the factory, so every agent gets it.
2. If a provider rejects temperature for a reasoning model, the error mentions `temperature`; remove it and rely on code-level fixes.

## The Details That Matter

1. **T = 0 is not fully deterministic.** GPU rounding, batching with other requests and provider updates can still change answers. Tests should check meaning and structure ("covers dead and non_moving", "dead total is 14,128.38"), never exact wording, and should run several times.
2. **Low temperature does not stop hallucination.** At T = 0 the model gives its most likely answer; if that answer adds numbers wrongly, it does so consistently. Temperature reduces variety, not errors. Grounding (code computes, fact checks) addresses errors.
3. **Some models refuse temperature.** Many reasoning models reject or ignore it, as do some newer Claude models.
4. **Retrying broken JSON at T = 0 usually fails identically.** Raise T slightly (for example 0.3) on retry to get a different attempt.

## Tradeoffs

| Task | Temperature | Why | In DistroIQ |
|---|---|---|---|
| Tool choice, extraction, JSON, classification, numbers | 0 to 0.2 | Same, most likely answer every time | The agent, claim extraction |
| LLM judge in evals | 0 | A judge that changes its mind is useless | Module 8 |
| Self-consistency vote (several independent opinions) | about 0.7 to 0.9 | At T = 0 all paths agree, so there is no real vote | Optional claim-approval vote |
| Brainstorming, copywriting | 0.7 to 1.0 | Variety is the goal | Scheme ideas |

## In Practice

Measure, do not guess: run the same question several times before and after a change and count passes. A consistent failure at T = 0 is still useful, because a reliable mistake is easier to fix than a random one. Module 8 formalises this as pass rates over repeated runs.

## Connected Concepts

See: The Agent Loop by Hand, Tools and the First Agent, Evals (Module 8), Self-Consistency (finance course, KB-07b).
