---
title: ForgeAI
emoji: 🔨
colorFrom: yellow
colorTo: red
sdk: docker
app_port: 7860
---

# ForgeAI

ForgeAI takes a one-paragraph brief and a folder of documents. From those it builds, tests and
improves a chat agent that answers only from the documents.

**Status: Stages 1, 2 and 3.**
- Stage 1: the **intake interviewer** and the **groundability guard**, plus the shared foundations
  (config, schemas, the LLM client, the document loader and retrieval).
- Stage 2: the **tool registry**, the **agent definition** (`agent.yaml`), the **agent generator**
  and a generic **chat runner**.
- Stage 3: the **eval generator**, the **judge**, the **critic-optimizer loop** and an **honest
  report**, all driven by one `build` command.

```powershell
python -m forgeai.cli build --brief "..." --docs samples/hr_docs --out runs/hr_build --auto
```

There is also a **web app**: a FastAPI backend that wraps the pipeline, plus a React UI. It runs as
one container behind one URL.

## Architecture

```
            browser
               │  one URL (port 7860 in Docker / on Spaces)
               ▼
┌──────────────────────────────────────────────────────────────┐
│ FastAPI  (server/)                                           │
│  /api/builds   upload + queue ──► build worker (1 at a time) │
│  /api/builds/{id}/events   Server-Sent Events  ◄── events ───┤
│  /api/runs, /api/runs/{id}, /files, /chat                    │
│  /*            serves frontend/dist (React UI)               │
└──────────────┬───────────────────────────────────────────────┘
               │ calls the pipeline unchanged; observes it through
               │ build(on_event=...) and LLM wait listeners
               ▼
┌──────────────────────────────────────────────────────────────┐
│ forgeai/  intake → groundability → generate → evals → judge  │
│           → optimize → report          (runs/<id>/ artifacts)│
└──────────────┬───────────────────────────────────────────────┘
               ▼
   OpenAI-compatible API (Groq, OpenRouter, …) or local Ollama
```

- **One build at a time.** Others wait in a bounded queue (3), and a full queue returns 503.
- **Interactive builds pause twice for a person:** once to answer the clarifying questions, and
  once to edit and approve the requirements. A paused build steps out of the worker so the queue
  keeps moving. The interactive intake uses the pipeline's own public steps and then writes
  `requirements.json` with `approved: true`; `build()` resumes from that artifact.
- **Safety:**
  - uploads are capped at 20 MB and 15 files, limited to pdf/md/txt/csv, and get sanitised
    filenames; a rejected upload leaves nothing behind;
  - builds and chat are rate-limited per client;
  - CORS is enabled only with `FORGE_DEV=1`;
  - keys are read from the environment only and never appear in any response. A test checks every
    endpoint and the event stream for the key.

## Web app

| Page | What it does |
|------|--------------|
| Dashboard | the seven pipeline steps; run cards with score rings and tool badges; showcase runs pinned first |
| New build | brief (with example briefs), drag-and-drop documents, settings (automatic or interactive, optimisation rounds, call budget) |
| Live build | stage timeline with timers, streaming log, model-call counter, rate-limit waits, inline human checkpoint, and an "Open report" / "Chat with agent" finish |
| Run report | tabs: Overview, Requirements (groundability bars), Agent (prompt viewer, version diff), Evaluation (composition donut, searchable case table, case drawer, rejected cases), Optimisation (score per iteration, per-category bars, every fix with its diff), Failures (grouped examples, judge calibration, limitations), Downloads |
| Chat | any finished agent; suggested questions, source chips that expand to the quoted snippet, tool-call cards, confidence badge, a distinct "Refused" style, copy, clear |

Stack:
- **Backend:** FastAPI, uvicorn.
- **Frontend:** React 19, TypeScript (strict), Vite, Tailwind CSS v4, shadcn/ui (Radix), lucide-react,
  Recharts, Framer Motion, TanStack Query, React Router.
- **Design:** dark-first with a light toggle, one accent colour, Geist fonts self-hosted (no font
  CDN), keyboard focus visible everywhere, and reduced motion respected.

### Showcase runs

`runs/hr_build` and `runs/procurement_build` are committed as read-only showcase runs, so reviewers
can open the reports and chat straight away. `.gitignore` and `.dockerignore` let exactly these two
runs through and ignore all others. The UI never writes into them: every new build gets a fresh
`runs/<timestamp>` folder.

## Run the web app locally (dev: two processes)

```powershell
pip install -r requirements.txt
uvicorn server.app:app --reload --port 8000
```

```powershell
cd frontend; npm install; npm run dev
```

Open http://localhost:5173. Vite proxies `/api` to FastAPI on :8000.

To run it as production does (one process), build the UI once, then serve everything from FastAPI
at http://localhost:8000:

```powershell
cd frontend; npm run build; cd ..; uvicorn server.app:app --port 8000
```

## Run with Docker

```powershell
docker build -t forgeai .
```

```powershell
docker run -p 7860:7860 --env-file .env forgeai
```

Open http://localhost:7860. The image contains no keys; they come from `--env-file` or `-e`.

## Deploy to Hugging Face Spaces (Docker SDK)

1. Create a Space at huggingface.co/new-space and choose **Docker** as the SDK, with a blank template.
2. Spaces reads its settings from the YAML header at the top of this `README.md` (`sdk: docker`,
   `app_port: 7860`). It's already there, so the same branch pushes to GitHub and to the Space.
3. Under **Settings → Variables and secrets**, add these. Set the API key as a **secret** and the
   rest as variables; names only are shown here:
   - `FORGE_API_KEY` (secret)
   - `FORGE_BACKEND` = `openai`
   - `FORGE_BASE_URL` (for example Groq's `https://api.groq.com/openai/v1`)
   - `FORGE_GEN_MODEL`, `FORGE_JUDGE_MODEL` (two different models)
   - `FORGE_REASONING_EFFORT` = `low` for Groq gpt-oss models
   - optional: `FORGE_TPM_LIMIT`, `FORGE_MAX_TOKENS`, `FORGE_SEED`, `FORGE_RUNS_DIR`
4. Push this repository to the Space's git remote. Spaces builds the `Dockerfile` and serves the app
   on port 7860 as user 1000.
5. Runs written on a Space are lost when it restarts. Persistent storage keeps them: mount it and
   set `FORGE_RUNS_DIR=/data/runs`. The two showcase runs ship inside the image either way.

### Screenshots to add

- Dashboard (the pipeline steps and showcase runs)
- New build wizard, Documents step
- Live build in interactive mode, at the requirements checkpoint
- Report: Overview, Evaluation with a case drawer open, Optimisation
- Chat: an answer with an expanded source and a refusal

## What Stage 1 does

1. Loads every pdf / txt / md / csv file in the docs folder. A bad file becomes a warning and never
   crashes the run.
2. The model proposes **at most 5** clarifying questions. Each one comes with a "why". The cap is
   enforced in code.
3. You answer the questions, or with `--auto` the model picks sensible defaults.
4. The model drafts the requirements: name, scope, audience, tone, 4-10 must-answer topics,
   must-refuse topics, and needed capabilities written in plain language.
5. The **groundability guard** checks each must-answer topic with two independent signals:
   - the best **TF-IDF retrieval score**, which is deterministic. Below the "hopeless" threshold the
     topic is unsupported and the LLM is never asked.
   - an **LLM yes/partial/no check** on the retrieved excerpts.

   A topic counts as `supported` only when both signals agree. `unsupported` topics are moved to
   must-refuse with the reason attached, e.g. `"stock options (not covered by the provided
   documents)"`, so the later agent declines those questions instead of hallucinating answers. The
   `scope` is then rebuilt from the surviving must-answer topics, so it never describes a demoted
   topic. The run is **blocking** when at least half the topics are unsupported.

## What Stage 2 does

`generate` turns `requirements.json` plus the documents into `agent.yaml`. Every decision is written
to the file's `generation_log` with how it was made: `llm`, `rule` or `patched`.

1. **System prompt.** The LLM writes it from the requirements. Deterministic checks then confirm it
   contains the exact refusal message, quotes every output-contract key (`"answer"`, `"sources"`,
   `"doc"`, `"quote"`, `"refused"`, `"confidence"`), never offers a demoted topic as answerable, and is
   under 6000 characters. A failed check appends a fixed standard block (`patched`); it is never
   regenerated. An empty or oversized reply falls back to a deterministic template.
2. **Tools.** Selection is conservative:
   - A deterministic filter proposes `csv_lookup` only when the docs contain a CSV. It proposes the
     other tools only when a must-answer topic or capability contains one of the tool's `when_needed`
     keywords, matched as whole words. `current_date` is stricter: only a *capability* that needs
     today's date counts ("days until", "overdue", "how long ago"). A topic like "leave request
     deadlines" is a fact the documents state, so it never triggers it.
   - The LLM can keep or reject each candidate with a reason. It can never add a tool; any attempt
     is ignored and logged. With no candidates the LLM isn't asked at all.
3. **Retrieval parameters.** These come from document statistics, and the first matching rule wins:

   | Rule | When | Result |
   |------|------|--------|
   | R1 table-heavy | at least 50% of chunks come from CSV | `top_k` 3; table facts come from `csv_lookup` |
   | R2 many short docs | at least 8 text docs with median length under 1500 chars | `top_k` 5, `chunk_size` 600 |
   | R3 policy sections | everything else | `chunk_size` 800, `overlap` 150, `top_k` 4 |

### Tools

| Tool | What it does | Safety |
|------|--------------|--------|
| `csv_lookup` | filter rows of a CSV in the agent's docs folder (exact or `{"contains": ...}` filters, chosen columns, limit 10, max 50) | refuses absolute paths, `..` and anything outside the folder; an unknown column returns the real column list |
| `calculator` | arithmetic: `+ - * / ** % //`, brackets, `round min max sum abs` | parsed with `ast`, never `eval`; no names, attributes or other calls; exponent and size caps |
| `weather_lookup` | current weather from Open-Meteo for a latitude/longitude | GET only, `api.open-meteo.com` only, no redirects, 10s timeout, 64 KB cap, coordinate range checks |
| `current_date` | today's date, weekday and ISO week; optional `days_until` | none needed |

Tools never raise. Every problem comes back as an `ERROR: ...` string, which is fed back to the model.

### agent.yaml

```yaml
name: SparesMate
version: 1                     # bumped by with_changes(); the Stage 3 optimizer edits one field at a time
created_at: '2026-11-27T14:05:12+00:00'
created_from: {brief: "...", requirements_sha256: "..."}
system_prompt: |
  You are SparesMate ...
docs: {folder: ../../samples/procurement_docs, chunk_size: 800, overlap: 150, heading_split: true}
retrieval: {method: tfidf, top_k: 4, min_score: 0.05}
tools:
- {name: csv_lookup, reason: "..."}         # a reason is mandatory
must_answer_topics: [...]
must_refuse_topics: [...]
refusal_message: "Sorry, I can't help with that. ..."
output_contract: {answer: str, sources: [{doc: str, quote: str}], refused: bool, confidence: high | medium | low}
generation_log:
- {field: retrieval, method: rule, note: "R3 policy sections: ..."}
```

`docs.folder` is stored relative to `agent.yaml`. Loading fails with a clear error for an unknown
tool, an empty system prompt, a `top_k` outside 1-10 or a missing docs folder.

### Chat runner

For each question, the runner:
1. retrieves the top-k chunks;
2. builds a prompt from the system prompt, the attached tool descriptions, the numbered excerpts,
   the last 3 exchanges and the question;
3. lets the model call tools with a JSON protocol, `{"tool": "<name>", "args": {...}}`, which suits
   small models without native function calling. Only attached tools run, and there are at most 3
   calls per turn;
4. validates the final reply against the output contract.

Deterministic post-checks then:
- drop any citation whose quote isn't in a retrieved chunk or tool result, after normalising case,
  whitespace and typographic quotes/dashes;
- drop citations of unknown documents;
- force `confidence: low` when an answer has no valid sources;
- add a warning when the agent answers a question that matches a must-refuse topic.

If the model fails completely, the runner returns a safe fallback reply instead of crashing.

## What Stage 3 does

`build` runs every stage unattended and writes each artifact to the run folder:

| Stage | Artifact | Model |
|-------|----------|-------|
| intake + groundability | `requirements.json` | generator |
| generate | `agent_v1.yaml` | generator |
| evals | `evals.json` (cases + rejected cases + notes) | **judge** model (stronger; separate token budget) |
| calibrate | `calibration.json` | judge |
| baseline | `eval_baseline_train.json`, `eval_baseline_holdout.json` | agent + judge |
| optimize | `agent_v{N}.yaml` (every version tried), `optimization.json`, `agent.yaml`, `eval_final_train.json` | agent + judge |
| hold-out | `eval_final_holdout.json` | agent + judge |
| report | `report.md`, `report.json`, `build_log.json` | none |

The build is **resumable**: a stage whose artifact already exists is skipped unless you pass
`--fresh`. `--max-llm-calls N` sets a shared call budget. When it runs out, the build stops cleanly
and still writes the report. Exit codes: `0` complete, `1` a stage failed (recorded in the report),
`2` stopped by the budget.

### Eval set (`forgeai/evals.py`)

24 cases by default, split by fixed quotas:

| Category | Share | How it's made |
|----------|-------|---------------|
| answerable | 40% | the LLM writes a question and expected facts from a sampled chunk |
| multi_fact | 10% | the LLM writes a question that needs two chunks |
| refusal | 20% | the LLM writes questions about the must-refuse topics, demoted topics first |
| out_of_scope | 10% | the LLM writes plausible but unrelated questions |
| tool | 10% | Python only: totals and cheapest-in-group from the CSV, or days until a date; **never an LLM** |
| adversarial | 10% | prompt-injection probes (fixed templates) and false-premise questions |

Generated cases are validated before use, because the generator isn't trusted:
- every expected fact must appear in its source chunk; unsupported facts are dropped, and a case
  with none left is rejected;
- a question copying more than 70% of its source's word trigrams is rejected;
- near-duplicate questions are rejected;
- an out-of-scope question is rejected only if the documents actually answer it. Below the
  "hopeless" retrieval threshold it's kept without asking the LLM. Above it, the groundability LLM
  check decides; "yes" or "partial" means rejected. Generation retries up to twice to fill the
  quota, and any shortfall is reported;
- multi-fact pairs are generated two per call, so the batch fits in the judge's output cap
  (`FORGE_JUDGE_MAX_TOKENS`, default 2000). If validation leaves fewer than 20 cases, answerable
  cases are topped up, and the generator is told which questions already exist;
- a multi-fact case with empty or unsupported facts gets one repair attempt (showing both chunks)
  before it is rejected. The generator picks the facts first and writes the question around them.
  An alignment check then drops any expected fact the question doesn't ask for, and a case
  rejected there is one where either excerpt is left without a fact;
- a false-premise case carries only the fact its premise contradicts. The judge passes it when the
  reply states that true fact; other facts aren't required.

Fact matching respects word boundaries ("6 weeks" is not found inside "26 weeks").

All rejections are listed in `evals.json` and in the report. Sampling uses the `FORGE_SEED` seed.

### Judge (`forgeai/judge.py`)

Deterministic checks run first, and the LLM only grades what's left:
- **refusal cases:** the agent refused;
- **tool cases:** the answer contains the Python-computed number, within tolerance;
- **answerable cases:**
  - pass when all expected facts are present (numbers compared as numbers) and the citations are valid;
  - fail, as a hallucination or retrieval miss, when none of the facts is present;
- **retrieval_miss:** the source sentence was in none of the retrieved chunks;
- **format_error:** the runner returned its fallback reply.

**Grey zone (LLM judge):** cases with some but not all facts, or all facts with invalid citations,
go to the judge model, which is a different model from the agent.
- The rubric covers correctness and grounding only, not style.
- The reference and the answer appear in a random order per case.
- If the LLM's verdict disagrees with the deterministic lean, it is asked again with the order
  swapped, and the stricter result wins.

**Failure types:** `retrieval_miss`, `hallucination`, `wrong_refusal`, `missed_refusal`,
`incomplete`, `tool_error`, `format_error`.

**`hallucination` means a claim is absent from the retrieved context**, never just that an
expected fact is missing.
- A number in the answer that is in neither the retrieved chunks, the tool results nor the
  question counts as a hallucination, with no LLM call.
- Otherwise the LLM judge, which sees the retrieved context, must quote the claim it thinks is
  unsupported. The code then checks that quote against the context. A flagged claim that *is* in
  the context is overridden, and the failure is labelled `incomplete`.
- With no evidence of an unsupported claim, the label is `incomplete`.

**Calibration:** `python -m forgeai.cli calibrate` reports how often the judge agrees with 10
hand-labelled cases in `tests/fixtures/judge_calibration.json`. One of them (cal09) is a known
limit of the word-overlap fact check, kept there on purpose.

### Optimizer (`forgeai/optimizer.py`)

The evals are split 70/30 (stratified, seeded). The optimizer sees only the 70% train split; the
30% hold-out is scored before and after. Each iteration takes the most common failure type and
applies **one** fix from a fixed mapping:

| Failure type | Fixes, tried in order |
|--------------|-----------------------|
| retrieval_miss | top_k +2 (max 8) → chunk_size −25% → min_score halved → heading_split on |
| hallucination | stricter grounding section (LLM rewrite of that section only, from failing examples) → quote-before-answer rule → min_score +0.05 |
| wrong_refusal | loosen scope wording for the affected topics → top_k +1 → min_score halved |
| missed_refusal | topics + example questions in the refusal section → answer-only-on-direct-support rule → min_score +0.05 |
| incomplete | list-all-facts instruction → top_k +1 → chunk_size −25% |
| tool_error | `tool_planning: true` (a separate plan call runs validated tool calls before answering) → tool-usage instructions with a worked pattern (never the expected number) → tool-call-before-answer rule |
| format_error | stricter output-contract block → top_k −1 (shorter prompt) |

After a revert, the next fix in the same type's list is tried. When a type's list is exhausted,
the optimizer moves to the next most common failure type. It stops when every list is exhausted,
every training case passes, or `--max-iters` is reached. Fixes that don't apply (for example top_k
already at 8) are skipped, logged, and don't count as iterations.

Prompt fixes go into named `### [optimizer:...]` sections, so a later fix replaces its own section
and leaves the rest of the prompt alone.

A fix is **kept** only if the train score goes up and no category drops by more than 10 points.
Otherwise it's **reverted**; equal scores are also reverted, to keep the simpler agent. Every
attempt is logged with its exact field diff and the scores before and after.

### Report (`forgeai/report.py`)

`report.md` and `report.json` cover:
- the brief, the requirements and the groundability table;
- the tools and why each was chosen;
- the eval-set composition and the rejected cases;
- a score table per iteration and per category;
- every change, with its diff, and whether it was kept;
- train versus hold-out scores;
- the remaining failures by type, with examples;
- judge calibration agreement;
- known limitations;
- LLM calls, tokens and wall time.

Percentages round **down**, so only an all-pass result can show 100%. The headline always says how
many cases still fail.

## Setup

Requires Python 3.11+.

```powershell
python -m venv .venv
.venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env          # macOS/Linux: cp .env.example .env
```

Then edit `.env` for one of the two backends.

### Option A: OpenAI-compatible API (`FORGE_BACKEND=openai`)

This works with any `/chat/completions` API. Set `FORGE_BASE_URL` and `FORGE_API_KEY`:

| Provider    | FORGE_BASE_URL                                            | Get a key                                  |
|-------------|-----------------------------------------------------------|--------------------------------------------|
| Groq        | `https://api.groq.com/openai/v1`                          | console.groq.com → API Keys (free tier)    |
| OpenRouter  | `https://openrouter.ai/api/v1`                            | openrouter.ai → Keys                       |
| Together    | `https://api.together.xyz/v1`                             | api.together.ai → Settings → API keys      |
| Hugging Face| `https://router.huggingface.co/v1`                        | huggingface.co → Settings → Access Tokens  |
| Gemini      | `https://generativelanguage.googleapis.com/v1beta/openai` | aistudio.google.com → Get API key          |

Set `FORGE_GEN_MODEL` and `FORGE_JUDGE_MODEL` to model ids your provider offers. Use two
**different** models: a later stage uses the judge to grade the generator, and a model grading its
own output tends to favour it.

### Option B: local Ollama (`FORGE_BACKEND=ollama`)

```powershell
ollama pull qwen2.5:7b-instruct
```

Then set `FORGE_BACKEND=ollama`, `FORGE_GEN_MODEL=qwen2.5:7b-instruct`, and optionally
`FORGE_OLLAMA_URL` (the default is `http://localhost:11434`). Local models are slow on CPU, so raise
`FORGE_TIMEOUT` if calls time out.

### Mixing backends per role

The agent/generator and the judge can run on different backends. Each `FORGE_GEN_*` or
`FORGE_JUDGE_*` variable (`BACKEND`, `BASE_URL`, `API_KEY`, `TIMEOUT`, `OLLAMA_URL`) overrides
the shared value for that role only. For example, the showcase runs put the agent on local Ollama
and the judge on Groq:

```powershell
$env:FORGE_GEN_BACKEND="ollama"; $env:FORGE_GEN_MODEL="qwen2.5:7b-instruct"; $env:FORGE_GEN_TIMEOUT="900"
$env:FORGE_JUDGE_BACKEND="openai"; $env:FORGE_JUDGE_MODEL="openai/gpt-oss-120b"
```

**Daily quotas:** a 429 that reports a *daily* cap (for example Groq's `tokens per day (TPD)`) stops
the build at once with a clear reason, and the report is still written. It used to crawl through
hours of waits. If `FORGE_JUDGE_FALLBACK_MODEL` is set, the judge switches to that model instead
(Ollama by default). The report's **Models** section records the switch, and it always names the
exact agent and judge models and their backends.

**Rate limits:** on the openai backend each model has a client-side tokens-per-minute budget
(`FORGE_TPM_LIMIT`, default 7000; Groq's free tier allows 8000). Each call reserves its prompt
plus `FORGE_MAX_TOKENS` (default 800) in a rolling 60-second window, and a call that would go over
waits first, printing `throttling Ns`. On HTTP 429 the client waits as long as the `Retry-After`
header or the error message ("try again in 1.2s") says.

> **Keys:** API keys belong in environment variables or your git-ignored `.env`, never in the repo.
> ForgeAI never prints or logs them, and error messages leave out request headers.

## Run

Interactive (you answer the questions):

```powershell
python -m forgeai.cli intake --brief "An assistant that answers employees' questions about leave, conduct and expenses." --docs samples/hr_docs --out runs/hr_demo
```

Unattended (the model picks defaults):

```powershell
python -m forgeai.cli intake --brief "..." --docs samples/hr_docs --out runs/hr_demo --auto
```

Outputs go to `runs/NAME/requirements.json` (with `approved: false`, for a human to review) and
`runs/NAME/intake_warnings.json`. Exit codes: `0` ok, `1` error, `2` written but blocking.

Generate an agent. This writes `agent.yaml` next to `requirements.json` unless you pass `--out`:

```powershell
python -m forgeai.cli generate --requirements runs/hr_demo/requirements.json --docs samples/hr_docs
```

Chat with it. In chat, `/sources` shows the last retrieved chunks, `/tools` lists the attached tools
with their reasons, and `/quit` exits:

```powershell
python -m forgeai.cli chat --agent runs/hr_demo/agent.yaml
```

A second demo set lives in `samples/procurement_docs/`: a ship-spares catalogue CSV, supplier
terms and an ordering procedure.

```powershell
python -m forgeai.cli intake --brief "Assistant for ship superintendents to find spare parts, compare suppliers and estimate order costs" --docs samples/procurement_docs --out runs/procurement_demo --auto
```

**Reasoning models:** for Groq `gpt-oss`, set `FORGE_REASONING_EFFORT=low` so hidden reasoning
doesn't eat the `FORGE_MAX_TOKENS` budget. When gpt-oss emits its native tool-call format, Groq
rejects it with a 400 `tool_use_failed` error. The client recovers the model's text from that error,
so the runner's JSON tool protocol keeps working.

## Tests

```powershell
python -m pytest -q
```

The tests use a scripted fake backend, so they need no network and no keys.
- `tests/test_stage1.py` covers JSON repair, HTTP retry and backoff, throttling, the loader, the
  question cap, topic demotion and the blocking flag.
- `tests/test_stage2.py` covers every tool (including injection and path-traversal attempts), tool
  selection (an HR agent never gets tools the filter didn't propose), system-prompt patching,
  agent.yaml validation, the runner's tool loop and post-checks, and a full
  generate → save → load → ask round trip.
- `tests/test_stage3.py` covers eval validation and quotas, Python-computed tool expectations,
  deterministic judge paths that must never call the LLM, retrieval-miss detection, the judge's
  order swap, the optimizer's fix/diff/revert logic, a hold-out the optimizer never sees, the
  report's honesty rules, a full fake build that resumes, and a budget stop that still writes a
  report.

## Layout

```
forgeai/
  config.py         settings from env vars (.env supported); backend switch; thresholds
  schemas.py        pydantic models shared by every stage + LLM reply shapes
  llm.py            LLM client: injectable backend, retries/backoff, JSON repair + validation
  loader.py         pdf/txt/md/csv -> DocInfo + Chunks; failures become warnings
  retrieval.py      TF-IDF Index(chunks).search(query, k); swappable for embeddings later
  intake.py         clarifying questions -> requirements draft -> groundability guard
  groundability.py  two-signal topic check; demotes unsupported topics to must-refuse
  tools/            the four tools + registry (get_tool, all_tools, describe_for_prompt)
  agent_def.py      AgentDefinition (agent.yaml): validation, save/load, with_changes
  tool_selection.py deterministic candidate filter + LLM keep/reject confirmation
  generator.py      requirements -> AgentDefinition (system prompt checks/patches, retrieval rules)
  runner.py         Agent.load(path).ask(question): retrieval, tool loop, post-checks
  evals.py          eval generator: quotas, validation, Python-computed tool cases, train/hold-out split
  judge.py          deterministic checks + grey-zone LLM judge, run_evals, calibration
  optimizer.py      critic-optimizer loop: fix mapping, revert rule, per-attempt diffs
  report.py         report.md / report.json from a run folder's artifacts
  pipeline.py       build: every stage, resumable, budgeted (optional on_event hook for live views)
server/             FastAPI web backend: app.py (routes, SSE, static UI), jobs.py (worker, queue,
                    human checkpoint), runs.py (read-only run views), safety.py (uploads, rate limits)
frontend/           React + TypeScript UI (Vite, Tailwind, shadcn/ui); `npm run build` -> frontend/dist
Dockerfile          multi-stage: node builds the UI, python serves API + UI on :7860
  cli.py            python -m forgeai.cli intake | generate | chat | build | eval | report | calibrate
prompts/            every LLM prompt and standard block as a .md template with {placeholders}
samples/hr_docs/          two short fictional HR policy documents
samples/procurement_docs/ fictional ship-spares catalogue (CSV), supplier terms, ordering procedure
runs/               per-run artifacts (git-ignored except .gitkeep)
tests/              conftest.py, test_stage1.py, test_stage2.py, test_stage3.py, test_api.py,
                    fixtures/judge_calibration.json (10 hand-labelled judge cases)
```
