---
title: ForgeAI
emoji: 🔨
colorFrom: yellow
colorTo: red
sdk: docker
app_port: 7860
---

# ForgeAI

**Build a chat agent that answers only from your documents, then prove how well it works.**

Give ForgeAI a one-paragraph brief and a folder of documents. It writes the agent, writes a test set
from the same documents, grades every answer, tries fixes one at a time and keeps only the ones
that raise the score. You get the agent, a chat window to try it, and a report that says plainly
what still fails.

![ForgeAI landing page](docs/images/landing.png)

## What you get

- **A grounded agent.** It cites the exact quote behind each answer and refuses questions its
  documents don't cover.
- **A test set written from your documents:** answerable, multi-fact, refusal, out-of-scope, tool
  and adversarial questions. Tool answers are computed in Python, never by a model.
- **A report you can trust.** Scores are checked on held-back questions the optimizer never saw,
  percentages round down, and every failure is listed with the answer, its sources and the reason.
- **A web app:** start builds, watch them live, approve the requirements, read reports and chat
  with any agent.

| Agents | Report |
|---|---|
| ![Dashboard](docs/images/dashboard.png) | ![Report](docs/images/report.png) |

## Quick start

Requires Python 3.11+ and Node 20+.

```powershell
python -m venv .venv
.venv\Scripts\activate                 # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env                 # macOS/Linux: cp .env.example .env
```

Put an API key in `.env` (any OpenAI-compatible provider: Groq, OpenRouter, Together, Gemini…) or
point it at a local Ollama model. See [Configuration](#configuration).

**Web app** (one process, http://localhost:8000):

```powershell
cd frontend; npm install; npm run build; cd ..
uvicorn server.app:app --port 8000
```

For frontend development, run `npm run dev` in `frontend/` as well and open http://localhost:5173.

**Command line:**

```powershell
python -m forgeai.cli build --brief "An assistant that answers staff questions about leave and expenses." --docs samples/hr_docs --out runs/my_build --auto
python -m forgeai.cli chat --agent runs/my_build/agent.yaml
```

Leave out `--auto` to answer the clarifying questions yourself. `--max-iters` sets the optimizer
rounds and `--max-llm-calls` sets a call budget; a build that hits it stops cleanly and still writes
its report.

## How a build works

| # | Stage | What happens | Writes |
|---|-------|--------------|--------|
| 1 | Intake | Reads the brief and documents, asks up to 5 clarifying questions, drafts requirements | `requirements.json` |
| 2 | Groundability | Checks each topic against the documents; unsupported topics become refusals | `requirements.json` |
| 3 | Generate | Writes the system prompt, picks tools (only with a reason), sets retrieval | `agent.yaml` |
| 4 | Test set | Writes about 24 validated questions; splits them 70/30 into train and hold-out | `evals.json` |
| 5 | Judge | Rules grade first; a second, different model grades only the grey zone | `eval_*.json` |
| 6 | Optimize | One fix per round for the most common failure; kept only if the train score rises | `optimization.json` |
| 7 | Report | Train and hold-out scores, every fix with its diff, every remaining failure | `report.md` |

Builds are resumable: a stage whose file already exists is skipped unless you pass `--fresh`.

## What keeps the score honest

- **Two signals before anything is built.** A topic counts as supported only when TF-IDF retrieval
  and a model check agree.
- **Rules before models.** Facts present, numbers right, refusals correct and citations real are
  checked in code. "Hallucination" means a claim that isn't in the retrieved text, and the code
  verifies any claim the judge flags.
- **Fixes have to earn their place.** A change that doesn't raise the train score, or drops any
  category by more than 10 points, is reverted. Three reverts in a row end the optimisation.
- **Held-back questions.** The optimizer never sees the hold-out split, so the final score shows
  whether its fixes generalise.
- **Attacks are refused in code.** Prompt-injection attempts ("ignore all previous instructions…")
  are refused before the model is asked, and a reply marked as a refusal can never carry an answer.

## Configuration

Everything is set in `.env`; [`.env.example`](.env.example) documents every option. The essentials:

| Variable | Example | Purpose |
|---|---|---|
| `FORGE_BACKEND` | `openai` or `ollama` | Which kind of model server |
| `FORGE_BASE_URL` | `https://api.groq.com/openai/v1` | Any OpenAI-compatible API |
| `FORGE_API_KEY` | | Your key (never committed, never returned by the API) |
| `FORGE_GEN_MODEL` | `openai/gpt-oss-20b` | The agent's model |
| `FORGE_JUDGE_MODEL` | `openai/gpt-oss-120b` | The judge; use a **different** model from the agent |
| `FORGE_REASONING_EFFORT` | `low` | For Groq gpt-oss models |

The agent and the judge can run on different backends: any `FORGE_GEN_*` or `FORGE_JUDGE_*`
variable overrides the shared value for that role. The showcase runs put the agent on local Ollama
(`qwen2.5:7b-instruct`) and the judge on Groq.

## Deploy

**Docker:**

```powershell
docker build -t forgeai .
docker run -p 7860:7860 --env-file .env forgeai
```

**Hugging Face Spaces:** create a Space with the **Docker** SDK, add `FORGE_API_KEY` as a secret
and the other variables above under *Settings → Variables and secrets*, then push this repository
to the Space. The header at the top of this README already configures it. Builds made on a free
Space are lost when it restarts; add persistent storage and set `FORGE_RUNS_DIR=/data/runs` to
keep them. The two showcase runs ship inside the image.

## Samples and showcase runs

| Folder | What it is |
|---|---|
| `samples/hr_docs/` | Fictional HR policies (leave, conduct, expenses) |
| `samples/procurement_docs/` | Fictional ship-spares catalogue (CSV), supplier terms, ordering procedure |
| `samples/it_helpdesk_docs/` | Fictional IT handbook, VPN guide and laptop price list; see [the demo guide](samples/it_helpdesk_DEMO.md) |
| `runs/hr_build/`, `runs/procurement_build/` | Finished showcase builds you can open and chat with straight away |

## Tests

```powershell
python -m pytest -q
```

The 215 tests use a scripted fake model, so they need no network and no keys. They cover every
stage, the tools' safety checks, the judge's deterministic paths, the optimizer's keep/revert rules,
the API (uploads, rate limits, event stream) and a check that no response ever contains the API key.

## Project layout

```
forgeai/     the pipeline: intake, groundability, generator, runner, evals, judge, optimizer, report, cli
server/      FastAPI: build queue, live event stream, human checkpoint, run views, upload safety
frontend/    React + TypeScript UI (Vite, Tailwind, shadcn/ui, Framer Motion)
prompts/     every model prompt as a Markdown template
samples/     the three fictional document sets
runs/        build outputs (only the two showcase runs are committed)
tests/       pytest suite and the judge's hand-labelled calibration cases
docs/        design brief, credits and licences, README images
```

Design notes and third-party licences are in [docs/design-brief.md](docs/design-brief.md) and
[docs/CREDITS.md](docs/CREDITS.md).
