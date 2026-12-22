# Proposal

Learning-path stage: **stage 5, the swarm** (docs/ROADMAP.md). Git tag `stage-05` when done.

## Why

One shopper on one mission says little about a merchant's feed: a loss can be chance, a prompt quirk
or the shopper's style. FeedGap's claim, that the feed loses sales by hiding facts, needs many
shoppers with different styles, on many missions, repeated, and each loss sorted by its cause. Doing
that safely on a free-tier API needs one place that every model call goes through, with retries,
rate limits, a cache, cost, budget caps and telemetry, and batches that survive being stopped.

## What Changes

- **Personas:** shopping styles as versioned files (`careful/v1`, `hurried/v1`, `text_first/v1`),
  added to the shopper prompt. Every persona keeps the same five tools and step limit, so comparing
  personas changes one thing. `feedgap shop --persona ID`.
- **One missions file:** the six missions and stage 4's 24 retrieval queries become 30 missions, 10
  per category, with the six marked `core`. The retrieval report reads the same file.
  **BREAKING:** `src/feedgap/retrieval/data/queries.json` is removed, and `feedgap retrieval
  --queries` becomes `--missions`.
- **A model gateway module:** every model call (agent and workflow) goes through it.
  - It retries rate limits and server errors with backoff, and the client no longer retries on its
    own.
  - It waits for a request and token rate limit shared by all parallel runs.
  - It caches replies in SQLite, so a repeated batch or a resumed run doesn't pay twice.
  - It computes each call's cost, and enforces a budget cap per run (default $0.02, new outcome
    `budget`) and per batch (default $0.50).
  - It carries a call context (run, batch, persona, runner, repeat and an optional `merchant_id`)
    into the record, the spans and the logs.
- **A workflow shopper:** the same job as a fixed LangGraph `StateGraph`: plan the search (one model
  call), search with filters and text (code), read the candidates (code), and pick (one model call).
  It is recorded like an agent run, with `runner` set to `workflow`. **New dependency:** `langgraph`,
  chosen by the user.
- **The swarm:** `feedgap swarm` runs personas × missions × repeats × runners in parallel threads, and
  saves each run and the batch to the run store. `--dry-run` prints the plan and a cost estimate
  without any model call. `feedgap swarm resume BATCH` runs only the cells with no saved run. A daily
  rate limit stops the batch cleanly, so it can be resumed later.
- **The loss classifier (code only):** each run gets a verdict (right pick, wrong pick, missed), and
  each product in the mission's category gets a class:
  - **data loss**: relevant, not picked, a required fact hidden or wrong in the feed;
  - **conflict**: relevant, not picked, a required fact in conflict and wrong in the feed;
  - **fair loss**: relevant and fully described, but not picked;
  - **genuine misfit**: not relevant.

  The classes come from the answer key's true values, as in stage 4. `feedgap losses` reports them by
  persona, runner and mission, and lists the products that lose most to data loss.
- **Run store and report:** store format version 2 (persona, persona fingerprint, runner, batch,
  repeat and merchant on each run, and a batches table). A version 1 file is upgraded in place.
  `feedgap runs` gains `--by persona|runner|batch|merchant` and matching filters.

## Capabilities

### New Capabilities
- `model-gateway`: the one call point for model calls: retries, shared rate limits, the response
  cache, cost, budget caps per run and per batch, and the call context in records, spans and logs.
- `shopper-personas`: versioned persona files, combined with the shopper prompt, recorded on each run.
- `shopper-workflow`: the fixed LangGraph workflow shopper, recorded like an agent run.
- `swarm`: batches of personas × missions × repeats × runners in parallel, the dry-run estimate, the
  batch budget, and resume.
- `loss-classifier`: verdicts per run and loss classes per product from the answer key, and the
  `feedgap losses` report.

### Modified Capabilities
- `shopper-agent`: missions become one file of 30 with `core` marked; the run record gains persona,
  runner, batch, repeat and merchant; new outcome `budget`; a model error ends the run after the
  gateway's retries; `feedgap shop --persona`.
- `retrieval-evals`: queries are read from the missions file; `--queries` becomes `--missions`.
- `run-store`: format version 2 with the new run fields and batches; a version 1 store is upgraded in
  place.
- `run-report`: grouping and filters by persona, runner, batch and merchant; the `budget` outcome is
  counted.
- `tracing`: run spans carry persona, runner, batch, repeat and merchant; model call spans carry cache
  hits, attempts and rate-limit waits.
- `run-logs`: events for retries, rate-limit waits, cache hits, budget stops and batch progress.
- `model-clients`: the client makes no retries of its own; the gateway retries.

## Impact

- New packages `src/feedgap/gateway/`, `src/feedgap/personas/` (persona files),
  `src/feedgap/swarm/` and `src/feedgap/losses/`; `src/feedgap/shop/workflow.py`.
- Changed: the agent loop (calls the gateway), the run record, the run store and report, telemetry,
  the CLI (`swarm`, `swarm resume`, `losses`, `shop --persona`, `retrieval --missions`), the missions
  file, and `.env.example` (rate limits, cache, caps).
- New dependency: `langgraph`. No other new dependency: retries, the rate limiter and the cache are
  plain Python and `sqlite3`.
- Live use: a batch on Groq's free tier (`openai/gpt-oss-20b`: 8K tokens a minute and 200K a day,
  about 35 runs a day at today's 5,700 tokens a run). The stage's own swarm run needs the human's
  approval, with the model and the cap stated, and is spread over days with resume.

## Out of scope

- Personas with their own step limits, models or tools (stage 8 brings a model per role).
- Persona evals on a clean feed, a baseline, the CI gate and the cost and steps alert: stage 6.
- LangGraph checkpoints and pause and resume inside a run: stage 11. Resume here works at run level.
- Async model calls; missions generated from the catalog; several merchants in one batch (the
  `merchant_id` is carried, not used to separate data); the paid Groq tier.
- Fixing any loss: stage 7.
