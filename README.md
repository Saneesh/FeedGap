# FeedGap

**Find the product facts AI shoppers can't see.**

AI assistants can now shop for customers, reading the product feeds that merchants send them. Facts a
person would read on the website, such as a width printed in a spec image, "W600×D650mm" in a
description, or a title that contradicts its bullet points, often never reach the feed's structured
fields. The assistant can't confirm them, so a better product loses to a worse one.

FeedGap simulates AI shoppers against a merchant's feed, shows which products lose and why, and
proposes each missing or wrong value with a quote as evidence. Later stages add merchant approval
and a re-run that measures the difference. It is a simulation on a synthetic catalog: it does not
know how any real assistant ranks products.

**The design goal is the lowest cost that meets a measured quality bar, and no more.** Every model
call is priced, capped and traced, and setups are compared by their cost per completed task.

## At a glance

- **Built in tagged stages,** one AI engineering concept each, with a written design, live results
  and decision records for every stage. Stages 0 to 8 are built: see [Status](#status).
- **Agents, retrieval, evals, grounded extraction and vision,** all run live on Groq's free tier,
  each live command behind a dry run and a budget cap.
- **1,582 tests,** pyright in strict mode, and a CI quality gate that replays recorded model replies
  with no API key.
- **Spec-driven:** each stage is an [OpenSpec](https://github.com/Fission-AI/OpenSpec) change
  written before the code, and each design choice is in [docs/decisions.md](docs/decisions.md) with
  the alternatives considered.

## How it works

```mermaid
flowchart LR
    GEN[Synthetic catalog<br/>planted problems<br/>+ answer key] --> FEED[(Merchant feed)]
    FEED --> SCAN[Gap scan<br/>code only]
    FEED --> SWARM[Shopper swarm<br/>personas × missions]
    SWARM --> LOSS[Loss classifier<br/>data loss or shopper miss]
    SCAN --> FIX[Fixer<br/>quote the text]
    FIX --> CHECK[Evidence check<br/>code]
    CHECK --> CRIT[Critic<br/>second model]
    FIX -. not found .-> VIS[Vision<br/>transcribe the spec image]
    VIS --> FIX
    CRIT --> PROP[Proposed fixes<br/>with evidence]
    PROP -. stages 10 to 12 .-> APPR[Merchant approval<br/>and re-run]
    GW[[Model gateway<br/>caps · cache · retries · rate limits]] --- SWARM
    GW --- FIX
    GW --- VIS
    OBS[[Traces · logs · run store]] --- GW
```

Every model call goes through one gateway, which prices it, enforces the run and batch budgets,
waits for rate limits, retries what is worth retrying, caches replies and emits a trace span.

## AI engineering in this project

| Technique | What FeedGap does | Measured result | Read more |
|---|---|---|---|
| **Tool-calling agent vs workflow** | A shopper agent chooses its own tool calls under a step limit; a fixed LangGraph `StateGraph` workflow makes at most 3 calls | On 72 live runs, the workflow matched the agent's quality (every judged pick right) for about 40% less cost per run | [stage 2](docs/stages/02-first-agent.md), [stage 5](docs/stages/05-swarm.md) |
| **Retrieval and its evaluation** | SQL filters, SQLite FTS5 (BM25), local embeddings, hybrid search by reciprocal rank fusion and a cross-encoder reranker, scored by recall@k, nDCG and MRR against the answer key | Reranking raised nDCG@10 from 0.587 to 0.621 but cut hidden-fact recall from 0.26 to 0.16: better ordering buries the products whose facts are hidden | [stage 4](docs/stages/04-retrieval.md) |
| **Model gateway** | Budget caps per run and per batch, token and request rate limiting, retries by error type, a response cache, cost per call from a price file, resumable batches | A 72-run batch cost $0.0563, its dearest run under a tenth of the run cap; 38% of the agent's input came from the provider's prompt cache | [stage 5](docs/stages/05-swarm.md) |
| **Observability** | OpenTelemetry spans with OpenInference conventions in Phoenix, JSON logs, and a run store that `feedgap runs` slices by prompt, model, persona, effort, outcome and more | One trace per run or fix job, with tokens, cost, latency and prompt version on every call | [stage 3](docs/stages/03-tracing.md) |
| **Multi-agent simulation and failure analysis** | Personas × missions × repeats in parallel, and a loss classifier that uses the answer key to tell a feed problem from a shopper mistake | Three fitting products lost in all 12 runs of their mission, whatever the persona or runner: a feed problem, not a shopper one | [stage 5](docs/stages/05-swarm.md) |
| **Evals, a quality bar and a CI gate** | A clean feed, a pass-rate bar with Wilson 95% intervals, and a sweep of runner × reasoning effort × step limit that eliminates hopeless setups early and picks the cheapest that clears the bar. A CI gate then replays recorded replies | Baseline pass rate 0.94 (95% range 0.74 to 0.99) at $0.00122 per completed mission, against a bar of 0.9. The sweep is still running | [stage 6](docs/stages/06-evals.md) |
| **Grounded extraction (generator and verifier)** | The Fixer must quote its source verbatim in a forced tool call; code checks the quote, number, unit and field; a second model, the Critic, sees only the claim and the text | 32 live jobs: 0 invented values, 4 right proposals, 24 correct "not found", 4 refused by the check. $0.0059 in all | [stage 7](docs/stages/07-fixer-critic.md) |
| **Vision and a model per role** | A vision model transcribes each spec image once; the cheap text model quotes the transcript; an image Critic checks the claim against the image. Each role has its own model, and a capabilities file refuses a role on a model that lacks what it needs | 24 live jobs: 16 of 16 values found with the true value, 8 of 8 "not found" where the value is nowhere, 0 wrong. $0.072, about 14% of the dry run's ceiling | [stage 8](docs/stages/08-vision.md) |
| **Cost control by design** | Every live command has a dry run with a worst-case ceiling and states its models and caps before the first call; setups are compared by cost per completed task, not per call | In the vision pass, the text-model Fixer is 5% of the cost, because only the transcription and the image Critic see the image | [stage 8](docs/stages/08-vision.md) |
| **Prompt versioning** | Prompts live in files with a version ID (`shopper/v2`, `fixer/v2`, `transcriber/v1`); every call records the prompt it used, so runs compare by prompt | A changed prompt makes the CI recordings out of date, so the gate catches a prompt change that wasn't measured | [stage 3](docs/stages/03-tracing.md), [stage 6](docs/stages/06-evals.md) |
| **Synthetic data with a golden set** | A seeded catalog of 60 appliances with planted problems (facts only in the text, only in an image, in a wrong unit, conflicting, or nowhere), and an answer key holding every true value | The answer key scores retrieval, shopper picks and proposed fixes without any hand labelling | [stage 1](docs/stages/01-data.md) |

## Status

| Stage | What it adds | State |
|---|---|---|
| 0 | Setup: spec-driven development, tooling, CI, typed config | Done |
| 1 | Synthetic catalog, planted problems, gap scan, conflict check | Done |
| 2 | First agent: tool calling, structured output, step limit | Done |
| 3 | Tracing: OpenTelemetry, Phoenix, cost per call, prompt versions | Done |
| 4 | Retrieval: filters, FTS5, embeddings, hybrid, reranker, metrics | Done |
| 5 | The swarm: personas, workflow vs agent, model gateway, loss classifier | Done |
| 6 | Evals I: clean feed, quality bar, setup sweep, CI gate | Built; the live sweep is finishing on the free tier |
| 7 | Fixer and Critic: evidence-based extraction from text | Done |
| 8 | Vision and a model per role | Done |
| 9 | Evals II: Fixer traps, hallucination rate, Critic against human labels, model comparison | Planned |
| 10 | Guardrails: least privilege, injection detection, PII masking, red-teaming | Planned |
| 11 | Human approval: LangGraph pause and resume, API, approval screen, audit | Planned |
| 12 | Proof: a control group and confidence intervals on the improvement | Planned |
| 13 | Ship: system card, production doc, demo | Planned |

The full plan is in [docs/ROADMAP.md](docs/ROADMAP.md).

## Quick start

You need [uv](https://docs.astral.sh/uv/). These commands call no model:

```bash
git clone https://github.com/Saneesh/FeedGap.git
cd FeedGap
uv sync
cp .env.example .env
uv run feedgap data generate
uv run feedgap scan data/generated/feed.jsonl --answer-key data/generated/answer_key.json
uv run feedgap retrieval
uv run feedgap swarm --dry-run
uv run pytest
```

To run the shoppers and the Fixer, put a model ID and a free Groq key in `.env`, then follow
[docs/usage.md](docs/usage.md), which gives each command, what it calls and what it costs.

## Where the code lives

| Folder | What it holds |
|---|---|
| [`src/feedgap/shop/`](src/feedgap/shop/) | The shopper agent, the workflow shopper and their tools |
| [`src/feedgap/gateway/`](src/feedgap/gateway/) | The model gateway: budget, rate limits, retries, cache |
| [`src/feedgap/fix/`](src/feedgap/fix/) | The Fixer, the evidence check, the Critics, the vision pass and their loop |
| [`src/feedgap/evals/`](src/feedgap/evals/) | Scores, the quality bar, the sweep, recordings and the gate |
| [`src/feedgap/retrieval/`](src/feedgap/retrieval/) | Keyword, embedding and hybrid search, reranking and the retrieval metrics |
| [`src/feedgap/telemetry/`](src/feedgap/telemetry/) | Tracing, logging and span attributes |
| [`src/feedgap/prompts/`](src/feedgap/prompts/), [`src/feedgap/personas/`](src/feedgap/personas/) | Versioned prompts and personas |
| [`src/feedgap/synth/`](src/feedgap/synth/) | The synthetic catalog, its spec images and the answer key |

## Documentation

- [docs/usage.md](docs/usage.md): the step-by-step guide to every command.
- [docs/stages/](docs/stages/): one page per stage, with its design, live results and an exercise.
- [docs/decisions.md](docs/decisions.md): every design decision, with the alternatives considered.
- [docs/ROADMAP.md](docs/ROADMAP.md): the plan.
- [CLAUDE.md](CLAUDE.md): the working rules for coding assistants (test-first, spec-first, no real
  model in tests, approval for every paid run).

## Licence

[MIT](LICENSE)
