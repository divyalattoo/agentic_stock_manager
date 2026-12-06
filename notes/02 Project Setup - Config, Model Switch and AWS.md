# Project Setup: Config, Model Switch and AWS

> A project that will grow to dozens of files needs one place for settings, one place that builds the model, and one place that opens the database, so that changing provider or database is a configuration change rather than a hunt through the code.

Sessions covered: 2026-12-04 to 2026-12-06 (Lesson 1.0, AWS account setup, Bedrock access testing).

---

## Why This Exists

In Section 1, every script built its own model with `init_chat_model(...)`. That works for one file. With many files (tools, agents, an API, tests), building the model in each one means switching from Groq to Bedrock requires editing every file and inevitably missing one, and different files silently end up on different models.

The fix is a **single source of truth**: settings live in one file, the model is built in one function, and everything else asks that function.

## Mental Model

```
.env  -->  config.py  -->  llm.py: get_llm()  -->  every tool, agent, API file
(values)   (reads them)    (builds the model)       (just call get_llm())
```

The same pattern repeats for the database: `db.py: connect()` is the only place that opens SQLite.

## How It Works

### Terms

- **Environment variable**: a named setting outside the code (`LLM_PROVIDER=groq`). Behaviour changes by changing a setting, not code.
- **Config module**: the one file that reads all settings.
- **Factory function**: a function whose job is to build and return an object. `get_llm()` is a model factory.
- **Package**: a folder Python can import from, marked by an `__init__.py` file. It is why `from distroiq.llm import get_llm` works.

### Running modules

`python -m distroiq.llm` means "run the `llm` module inside the `distroiq` package". This form makes package imports work. Running `python distroiq/llm.py` directly fails with `ModuleNotFoundError: No module named 'distroiq'`, and so does running `-m` from a subfolder: Python searches for packages starting from the current folder. Rule: always run DistroIQ from the project root.

## Code

### config.py: every setting in one place

This file locates the project root from its own position, loads `.env`, and exposes typed settings with safe defaults.

```python
import os
from pathlib import Path

from dotenv import load_dotenv

# Step 1: find the project root from THIS file's location, not from the
# folder the terminal happens to be in. config.py is in <root>/distroiq/.
PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Step 2: load <root>/.env. load_dotenv does NOT overwrite variables that are
# already set, so a value typed on the command line wins over .env.
load_dotenv(PROJECT_ROOT / ".env")

# Step 3: model settings, each with a safe default. strip().lower() forgives "Groq ".
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "groq").strip().lower()
GROQ_MODEL_ID = os.getenv("GROQ_MODEL_ID", "openai/gpt-oss-120b")
BEDROCK_MODEL_ID = os.getenv("BEDROCK_MODEL_ID", "openai.gpt-oss-120b-1:0")
AWS_REGION = os.getenv("AWS_REGION", "ap-southeast-2")

# Step 4: where the database lives; every tool agrees on this one file.
DB_PATH = PROJECT_ROOT / "data" / "distroiq.db"
```

1. `PROJECT_ROOT` from `__file__` prevents the "works only from one folder" bug.
2. Precedence: a variable already in the environment beats `.env`. So `LLM_PROVIDER=bedrock python -m ...` overrides `.env` for that one command.
3. The API key never appears in code. `langchain-groq` reads `GROQ_API_KEY` from the environment; Bedrock uses the `aws login` session.

### llm.py: the only place that builds a model

```python
from langchain.chat_models import init_chat_model

from distroiq import config

SUPPORTED_PROVIDERS = ("groq", "bedrock")


def get_llm(provider: str | None = None):
    # Step 1: an explicit argument wins, otherwise the setting.
    provider = provider or config.LLM_PROVIDER

    # Step 2: Groq, same call as Section 1. max_retries handles free-tier rate limits.
    if provider == "groq":
        return init_chat_model(config.GROQ_MODEL_ID, model_provider="groq", max_retries=5)

    # Step 3: Bedrock via the Converse API. Credentials come from `aws login`.
    if provider == "bedrock":
        return init_chat_model(
            config.BEDROCK_MODEL_ID,
            model_provider="bedrock_converse",
            region_name=config.AWS_REGION,
        )

    # Step 4: fail fast on a configuration mistake.
    raise ValueError(f"Unknown LLM_PROVIDER={provider!r}. Use one of: {', '.join(SUPPORTED_PROVIDERS)}")
```

1. The Groq and Bedrock branches differ by one line. That is the point of LangChain: agent, tools and prompt do not change when the provider changes.
2. **Fail fast**: a typo such as `LLM_PROVIDER=bedrok` stops the program at startup with a clear message, instead of failing confusingly halfway through an agent run.
3. Groq's `openai/gpt-oss-120b` and Bedrock's `openai.gpt-oss-120b-1:0` are the same model, so switching later should not change behaviour.

## The Details That Matter

### Reading a traceback

Read from the bottom. The last lines say what went wrong; everything above is the path to it. When an error names a value, compare it character by character with what was expected. The `penai.gpt-oss-120b-1:0` error came from a typo in `.env`, visible in the warning line before any traceback.

### Package extras and installing into the right Python

- `pip install "botocore[crt]"` installs `botocore` plus its optional `crt` extra (`awscrt`, the AWS Common Runtime). The credentials saved by `aws login` can only be read by Python when `awscrt` is present. Square brackets mean "also install this optional part"; quotes stop zsh from treating the brackets as a file pattern.
- Install with `python -m pip install ...`, never bare `pip`. `python -m pip` is the pip belonging to the exact Python that runs your code. With both conda `(base)` and `.venv` active, bare `pip` can install into the wrong one.
- `pip install` never updates `requirements.txt`. Keeping the list in step with what you install is your job; otherwise a rebuild of the project breaks. Prefer listing the packages you actually need over `pip freeze`, which dumps every transitive dependency.

### AWS concepts met during setup

| Concept | What I learned |
|---|---|
| Identity types | People log in with MFA; programs get short-lived credentials; running services use roles. Long-lived access keys are a last resort |
| New-experience account | No root user (an AWS Builder ID owns it); the owner already has admin rights; Team invites are for other people |
| `aws login` | Gives the CLI and SDKs temporary credentials through the browser; no access key on disk |
| Home Region | AWS chose `ap-southeast-2` (Sydney) and it cannot be changed; regional services outside it are denied. The `us-east-1` in the sign-in URL was only the sign-in page |
| Model ID prefixes | No prefix = runs in that Region; `au.` = Australian Regions; `apac.` = Asia-Pacific; `global.` = any Region (cross-Region, may be blocked on this account) |
| Control plane vs data plane | Listing models (control plane) worked; invoking them (data plane, costs money) returned `Operation not allowed`, an account-level hold on new accounts, not a code problem |
| Activate advanced features | Requires the Paid plan and cannot be undone; not needed until deployment at the earliest |

### Debugging by layers

Getting a Bedrock call to work exposed four layers, each fixed in turn: settings (model ID typo), credentials (missing `awscrt`), network, and AWS permissions (account hold). Each fix moved the error one layer further. The final error coming from `self.client.converse(...)` proved the code, model name and credentials were all correct.

## Tradeoffs

| Aspect | Detail |
|---|---|
| Advantage | Changing provider or model is one line in `.env`; no code changes |
| Limitation | One more level of indirection to read when debugging |
| When to use | Any project with more than one or two files calling a model |

## In Practice

The interview phrase is "change config, not code". The same design also prepares for production: in Module 10, environment variables come from AWS's secret store instead of `.env`, with no code changes.

## Connected Concepts

See: Foundations, Tools and the First Agent (which call `get_llm()`), Data Model (which uses `connect()`).
