# Design

## Context

See proposal.md for why. The state this stage starts from:

- The agent loop (`shop/agent.py`) calls `bound.invoke(messages)` directly. The Groq client retries
  twice by itself (`MAX_RETRIES = 2`), so a retry is invisible to the record, the trace and the logs.
- Every run builds its own `FeedView`. Its index is an in-memory SQLite connection, which by default
  may only be used by the thread that created it.
- The run store is format version 1, and refuses any other version.
- Telemetry is one interface (`run → model_call → tool_call`) that feeds both spans and log lines.
- Measured on 4 stored runs on `openai/gpt-oss-20b`: about 5,700 input tokens and $0.0012 a run.
- Groq's free tier for `openai/gpt-oss-20b` is 8K tokens a minute and 200K a day. Sources disagree on
  the requests: 10 or 30 a minute, 100 or 1,000 a day. The daily token cap allows about 35 runs a day,
  so a real batch takes more than one day, and resume is a necessity. (Measured in task 8.1: the
  limit that bound was 100 requests a day. The 72-cell batch made 221 requests over three days.)
- `langgraph` isn't installed yet. The user chose it for the workflow shopper.

## Goals / Non-Goals

**Goals:**

- Every model call, agent or workflow, goes through one gateway, so that retries, waits, cache hits,
  cost and budget stops are each visible in the record, the trace and the logs.
- A batch is safe to start on the free tier: it can't pass its budget, it never hammers a rate limit,
  and it can be stopped and resumed without paying twice.
- Persona, runner and the agent against workflow choice each change one thing, so a difference in the
  numbers has one cause.
- The loss classes come from the answer key, as stage 4's relevance does, so they are checkable.

**Non-Goals:**

- Async code. Threads give parallel HTTP calls without rewriting the loop or the tools.
- Resume inside a run. A run is cheap (about 5 calls); resume works at run level, and the cache makes
  a re-run's finished calls free.
- Exact token counting before a call. The budget uses a conservative estimate (decision 5).

## Decisions

### 1. A gateway module, not a gateway service

`src/feedgap/gateway/` holds one `Gateway` object per process, shared by every run:

- `Gateway.call(model, messages, context)` returns the reply with its cost, attempts, wait and cache
  flag;
- it holds the retry policy, the rate limiter, the cache, the prices and each run's budget ledger;
- its clock, sleep and random source are injected, so every test runs instantly and repeats exactly.

The loop's `bound.invoke(messages)` becomes `gateway.call(bound, messages, context)`. The client is
built with `max_retries=0`, so only the gateway retries, and every retry is recorded.

**Why the problem needs it:** a swarm makes hundreds of calls from several threads at once on a
rate-limited free tier. Without one call point, each run would retry on its own, the rate limit would
be hit by all of them together, and a retry or a cache hit would leave no trace. This is the
production LLM gateway pattern, kept as a module.

Alternatives considered:

- **A LiteLLM proxy or Portkey:** a server or container on an 8 GB machine, for one user on one
  provider. The production mapping (decision 13) names them.
- **LangChain's `InMemoryRateLimiter` and `set_llm_cache`:** the limiter counts requests only, not
  tokens, and the global cache can't include the repeat number in its key (decision 4).
- **`tenacity` for retries:** a new dependency for about 30 lines, and its waits are harder to test
  with a fake clock.

### 2. Retries that read the provider's error

A failure is retried when its HTTP status is 429 or 5xx, or it is a timeout. The status and the
`retry-after` header are read from the exception's `status_code` and `response` attributes, which
the Groq SDK's errors carry. Checked against the installed `groq` 1.7.0: `APIStatusError` (with
`RateLimitError`, `InternalServerError`, `BadRequestError` and the rest under it) sets
`status_code` and `response`, an `httpx.Response` whose headers hold `retry-after` (and
`retry-after-ms`, which the SDK prefers when both are there). A timeout is `APITimeoutError`, under
`APIConnectionError`, with no status. The gateway reads these attributes and the class names,
without importing `groq`, so another provider's SDK built the same way works unchanged.

- The wait is `max(retry-after, base × 2^attempt)` with a small random jitter, base 1 second, at most 3
  retries (`FEEDGAP_GATEWAY_RETRIES`).
- A `retry-after` longer than `FEEDGAP_GATEWAY_MAX_WAIT` (60 s) means a daily limit. The call fails at
  once with a `RateLimited` error naming the wait, and the swarm stops the batch for resume
  (decision 9).
- Each retry is a `model_call_retried` log line, and the attempt count goes on the step and the span.

Alternatives considered:

- **Waiting out a daily limit:** a terminal left hanging for hours, and nothing to show for it.
- **Retrying every error:** a bad request (400) fails the same way every time and costs attempts.

### 3. A sliding-window rate limiter for requests and tokens

The limiter keeps, for the last 60 seconds, each call's start time and tokens. Before a call it
waits until both of these hold:

- the requests in the window, plus this one, are at most `FEEDGAP_RATE_RPM`;
- the tokens in the window, plus this call's estimate, are at most `FEEDGAP_RATE_TPM`.

The estimate (decision 5) is replaced by the reported tokens once the reply arrives. One lock guards
the window, and the wait is recorded on the step (`rate_limit_wait_seconds`) and logged.

**Why:** Groq's free tier limits tokens a minute as well as requests, and the tokens limit is the
tighter one: 8K tokens a minute is about 6 calls. A request-only limiter would be refused by Groq
anyway.

Alternatives considered:

- **A token bucket:** about the same code, but its refill rate is harder to explain against Groq's
  "per minute" numbers than a 60-second window.
- **Reacting to 429s only:** every batch would start by hitting the limit, and each 429 still counts
  against the limit.

### 4. A SQLite response cache, keyed by repeat

The cache file is `data/cache/responses.sqlite` (git-ignored). The key is a SHA-256 of a canonical
JSON of:

- the provider and model;
- the call settings (temperature, output token cap);
- the tool schemas;
- the messages, serialised with LangChain's message-to-dict functions;
- the run's repeat number.

The value is the reply message, with its token usage. On a hit, the step records the reply's
original token counts, cost 0, 0 attempts and `cached`. The report counts cached calls separately,
so a cached batch doesn't look like a free one.

**Why the repeat number:** temperature 0 is not fully deterministic on Groq, and measuring that
variance is what repeats are for. A cache shared across repeats would make every repeat a copy of the
first. Within one repeat, the cache makes a resumed or re-run batch free, and stage 6 can use it as
recorded responses.

Alternatives considered:

- **No cache:** a resumed batch repays every call of each run that was cut short.
- **A semantic (embedding) cache:** a near-match reply to a different request would be wrong for a
  simulation.
- **JSON files per call:** thousands of small files, and no atomic write.

### 5. Budget caps with a conservative pre-call estimate

- **Run cap** (`FEEDGAP_RUN_BUDGET`, default $0.02). Before each call, the gateway computes the most
  the call could cost: input tokens estimated at one per three characters of the serialised messages
  and tool schemas (English text averages about four), plus the output token cap (1024), at the
  model's prices. If the run's spending so far plus that would pass the cap, it raises `BudgetReached`,
  and the loop ends the run `budget` with its steps.
- **Batch cap** (`FEEDGAP_BATCH_BUDGET`, default $0.50). The swarm reserves one run cap for each
  running cell. It starts a cell only if spent + reserved + one run cap ≤ the batch cap, so the batch
  can't pass its cap even with every worker busy. When a cell can't start, the scheduler waits for a running cell to
  finish (its reservation becomes its real, lower cost) and checks again. The batch ends `budget`
  when a cell can't start with no cell running.
- **An unpriced model** can't be capped. The header and the dry run say "cost unknown, uncapped", and
  the swarm refuses to start a batch on an unpriced model unless `--allow-unpriced` is given.

**Why:** a cap that is checked after a call can be passed by that call. With the estimate and the
reservation, both caps hold before money is spent. At today's $0.0012 a run, the defaults leave
about 16 times headroom per run, and allow about 400 runs a batch, more than a free-tier day allows.

Alternatives considered:

- **A post-call check:** simpler, but it overshoots by one call per run and by one run per worker per
  batch.
- **A tokenizer for an exact count:** a new dependency per model family, for an estimate that only
  needs to be safe.

### 6. Personas as prompt files, appended to the shopper prompt

Persona files live in `src/feedgap/personas/<name>/v1.md` and load with the prompt loader (its
`folder` argument), so they get the same ID-line rule and the same error listing the versions that
exist. Personas are found by listing `src/feedgap/personas/`, never from a list in the code, so a
new persona is a new folder and nothing else. Tests of the shipped personas check rules (an ID line,
a short non-empty text), not how many there are; tests that need a fixed set build their own persona
folder. The system message is the shopper prompt, a heading "Your shopping style", then the persona
text.

- **`careful/v1`:** reads every candidate's listing, confirms each requirement from a stated value,
  and picks no product rather than an unconfirmed one.
- **`hurried/v1`:** searches once or twice, reads at most two listings, and picks the first product
  that seems to fit.
- **`text_first/v1`:** starts with `search_text` in the customer's own words, then checks with
  filters.

The run records `persona_id` and a persona fingerprint, like the prompt's.

**Why the problem needs it:** real AI shoppers differ in how hard they check. A feed that only loses
against a careful shopper costs a merchant less than one that loses against a hurried one, and
hidden facts should hurt the careful shopper most, because it refuses what it can't confirm. Personas
make that measurable.

These are new prompt texts, so an eval run is proposed: the stage's own swarm run (task 8.1).

Alternatives considered:

- **Customer profiles with reworded missions:** that changes the missions, not the shopper, and
  mixes two causes.
- **A step limit or model per persona:** two things change at once. The user chose styles only.

### 7. One missions file of 30

`src/feedgap/shop/data/missions.json` gains the 24 stage 4 queries (`text` becomes `request`) and a
`core` flag, true on the original six. `src/feedgap/retrieval/data/queries.json` and
`retrieval/queries.py` go, and the retrieval code takes `Mission` where it took `RetrievalQuery`. The
missions loader already reports every problem, including duplicate IDs and bad units together.

A test checks that `feedgap retrieval` on the default catalog gives exactly stage 4's numbers, so the
merge changes nothing it measures.

**Why:** the queries already had customer wording and structured requirements, with a relevant
product each. Keeping two files would let them drift apart. The swarm's default stays the six `core`
missions, so a default batch fits a free-tier day.

Alternatives considered:

- **Keeping two files:** two definitions of the same thing.
- **Missions generated from the catalog:** templated wording, which the user didn't choose.

### 8. The workflow shopper as a LangGraph `StateGraph`

`src/feedgap/shop/workflow.py` builds a compiled graph. Its state is a `TypedDict`: the mission, the
plan, the candidates, their listings, the pick and the steps so far.

```mermaid
flowchart LR
    START([start]) --> PLAN[plan<br/>model call: make_plan]
    PLAN --> SEARCH[search<br/>search_products, then search_text]
    SEARCH --> READ[read<br/>get_product × up to 5]
    READ --> DECIDE[decide<br/>model call: submit_pick]
    DECIDE --> CHECK{pick valid?}
    CHECK -- yes --> END([end])
    CHECK -- no, first time --> DECIDE
    CHECK -- no, second time --> END
```

- **plan** binds one tool, `make_plan` (the category, filters in the `Filter` shape, and search
  words), with `tool_choice` forcing it. Its message gives the request and each category's fields,
  from the same `list_fields` function the agent's tool calls, since the plan step has no other way
  to learn the field names. A plan the tool rejects (an unknown category or field) is searched by
  its words alone, in its category when that is known.
- **search** runs `search_products`, and if it matches fewer than 3 products, `search_text` with the
  words. It keeps at most 5 candidates, filter matches first.
- **read** runs `get_product` for each candidate.
- **decide** binds `submit_pick` alone and sends the request with the listings read.
- **check** uses the agent's pick rule, plus "must be a candidate".

`feedgap shop --runner workflow` takes `--prompt` for the workflow's prompt (`workflow/v1` by
default). In `feedgap swarm`, `--prompt` is the agent's prompt and workflow cells always run
`workflow/v1`, so one batch with `--runner both` compares the two shoppers each on its own prompt.
A workflow run makes at most 3 model calls (plan, decide, one retry), which the header shows as its
step limit. `feedgap runs show` prints a run's runner with its versions. The swarm dry run names each
runner's prompt and counts at most 3 calls for a workflow cell.

The tool calls made by code are recorded under the plan step, so a workflow run has the same record,
spans and log lines as an agent run. The prompt is one file, `src/feedgap/prompts/workflow/v1.md`,
with a `## Plan` and a `## Decide` section, and its ID `workflow/v1` is recorded. A persona's text is
appended to both system messages.

The LangGraph API, checked on 2026-12-23 against the Graph API docs
(docs.langchain.com/oss/python/langgraph/graph-api) and the installed `langgraph` 1.3.6:

- `from langgraph.graph import END, START, StateGraph`.
- The state is a `TypedDict`. A node returns a partial update, a dict of only the keys it changes; a
  key is replaced unless it has a reducer, such as `Annotated[list[str], operator.add]`, which adds
  the update to the list.
- `add_node(name, function)`; the name may be left out, and is then the function's name.
- `add_edge(START, "plan")` sets the entry, `add_edge("check", END)` a finish; `set_entry_point` is
  not used in the docs.
- `add_conditional_edges(source, routing_function, path_map=None)`: the routing function takes the
  state and returns the next node's name (or `END`); the optional dict maps its return values to
  nodes. A node has either static edges or conditional ones, never both.
- `compile()` must run before `invoke`. `invoke(input, config=None)` returns the final state as a
  dict. `recursion_limit` is a top-level config key, 10,007 super-steps by default since 1.1.4;
  passing it raises `GraphRecursionError`. The workflow's own retry rule ends a run long before that.

**Why the problem needs it:** "workflow or agent" is a real design choice for an AI shopper. A
workflow is cheaper and predictable (2 to 3 calls), but can't adapt, for example by searching again
with other words. The swarm measures what each one loses on the same feed. LangGraph is the roadmap's
one orchestrator, and stage 11's pause and resume build on it.

Alternatives considered:

- **Plain Python functions:** no dependency, but stage 11 needs LangGraph, and a graph makes the fixed
  shape visible.
- **Rewriting the agent loop in LangGraph too:** it changes working, tested code, and a hand-written
  agent next to a framework workflow is the clearer comparison.

### 9. The swarm: threads, a main-thread writer, and cells

- A **cell** is (persona ID or none, mission ID, repeat, runner).
- **Missions follow the feed.** A mission searches one category, so on a feed without products in
  that category its runs can only fail, cost money, and count as losses the merchant didn't have.
  `core` and `all` keep only missions of categories the feed has, and the plan prints what it
  skipped; a mission named outright of a missing category is an error, since the user asked for
  it. Personas are shopping styles, not categories, so every persona runs every kept mission.
- The **plan** is stored as JSON on the batch, with the prompt ID, the model and the feed
  fingerprint.
- `concurrent.futures.ThreadPoolExecutor(workers)` runs cells. The main thread is the scheduler: it
  submits a cell only when the batch cap allows (decision 5) and the batch isn't stopping. It saves
  each finished run, updates the batch, and prints a progress line.
- Only the main thread writes to the run store, so SQLite never sees two writers.
- **Each run builds its own `FeedView`,** whose in-memory index belongs to that run's thread, in a few
  milliseconds. The embedding index, if on, is built once and shared, since it is read-only Python
  data.
- **The batch statuses:**
  - a `RateLimited` error stops new cells and ends the batch `rate_limited` once the running cells
    finish; the failed run is not saved, so resume repeats it;
  - Ctrl-C ends it `stopped`, after the running cells finish;
  - a blocked batch cap ends it `budget`;
  - otherwise it ends `done`.
- **Resume** recomputes the plan's cells, takes away those with a saved run, and runs the rest. It
  refuses a different model or feed. It uses the current caps, so a batch stopped at its cap can be
  finished by raising `FEEDGAP_BATCH_BUDGET`; the batch's cost so far still counts against the cap.
  The batch record keeps the caps it started with.

**Why the problem needs it:** one run per mission can't separate a feed's effect from chance and
shopper style. Repeats and personas can, but only at a scale that needs parallel runs, a budget and
resume on a free tier.

Alternatives considered:

- **asyncio:** the loop, the tools and the telemetry would all need async versions.
- **Processes:** each needs its own memory on an 8 GB machine, and the rate limiter would have to be
  shared across processes.
- **A job queue (Celery, RQ):** a broker server; the production mapping names it.
- **Resume inside a run (LangGraph checkpoints):** stage 11; the cache covers the cost.

### 10. The loss classifier: a pure function over a record and the truth

`src/feedgap/losses/classify.py` takes a run record, its mission and stage 4's `Truth`, and returns
the run's verdict and each product's class (see the loss-classifier spec). It changes `truth.py` only
to take a `Mission`. A run that stopped at the step limit or the budget cap picked nothing, so it
is judged as `missed` or `right_no_pick`: the customer got no product either way. Only an `error`
run is `not_judged`.

`feedgap losses` loads the feed, the answer key and the missions, selects runs with the run report's
filters, leaves out runs whose feed fingerprint differs, and prints:

- the verdict and class counts per group;
- the products losing most to `data_loss` and `conflict`, with their hidden fields and kinds. That
  list is stage 7's work list for the Fixer.

The swarm's batch summary adds the verdict and class counts. It reads the answer key
(`--answer-key`) only after the batch, and without one it prints that the runs are not judged rather
than failing: the batch has already run, and a feed need not have a key.

The **feed fingerprint** is a SHA-256 of the products' canonical JSON, not of the file's bytes, so
the same products give the same fingerprint however the file is formatted.

The `conflict` class comes before `data_loss` when a product has both, because a conflict needs the
merchant to say which value is right before anything can be fixed.

**Why the problem needs it:** the roadmap's claim is about losses the feed causes. Without the
classes, a lost sale due to a hidden width looks the same as one lost to a better product.

Alternatives considered:

- **A model judging each loss:** paid, not reproducible, and the answer key already knows.
- **Only the roadmap's four classes:** "fair loss" would then include a fully described product that
  lost because the shopper picked nothing. `shopper_miss` keeps the shopper's failures apart from the
  feed's.

### 11. Run store format version 2

- New `runs` columns: `persona_id`, `persona_fingerprint`, `runner` (default `agent`), `batch_id`,
  `repeat`, `merchant_id`, `feed_fingerprint`.
- New `steps` columns: `attempts`, `rate_limit_wait_seconds`, `cached` (default 0).
- A new table `batches`.
- Opening a version 1 file copies it to `runs.sqlite.v1.bak`, then adds the columns and the table and
  sets the version to 2, in one transaction. A newer version is still refused.

**Why:** stage 3 runs are evidence too (they're the only measured cost). An upgrade keeps them, and
the backup makes it safe.

Alternatives considered:

- **Refusing version 1 and asking the user to delete it:** loses the measured runs.
- **A second store file for batches:** the report would then join two files.

### 12. The call context and `merchant_id`

A `CallContext` (run ID, batch ID, persona ID, runner, repeat, merchant ID) is made per run and
passed with each gateway call. In code it is the run's ID and its `RunContext` (persona, runner,
batch, repeat, merchant), plus the model and the tools' fingerprint, which the cache key needs
(decision 4). It goes on the run span, on every log line of the run, and into the
record. The merchant is the feed's single `merchant_id`; a feed with several is refused, because
version 1 has one merchant. The field is there so stage 13's production doc can describe attribution
per merchant without a schema change.

Alternatives considered:

- **Leaving `merchant_id` out until it's used:** the roadmap asks for it now, so cost per merchant is
  a report away later.

### 13. Production mapping

| FeedGap now | Production stand-in |
|---|---|
| `gateway/` module | An LLM gateway: LiteLLM proxy, Portkey, Kong AI Gateway |
| Sliding-window limiter in one process | Gateway quotas, or a token bucket in Redis shared by every worker |
| SQLite response cache keyed by repeat | An exact-match cache in Redis, keyed per tenant |
| Run and batch caps | Per-key or per-team budgets in the gateway, with spend alerts |
| `CallContext` with `merchant_id` | Request metadata (tenant, user, feature) on every call, for attribution |
| Thread pool and scheduler | Workers on a job queue (Celery, Temporal, Ray) |
| Batch table and resume | Durable workflow state: idempotent jobs retried from where they stopped |
| `feedgap losses` | An offline analytics job over the event store |
| Stable prefix for the provider's prompt cache | The same, plus a routing key such as OpenAI's `prompt_cache_key`, and longer cache lifetimes where the provider sells them |

```mermaid
flowchart LR
    SW[feedgap swarm<br/>scheduler] --> W1[worker thread]
    SW --> W2[worker thread]
    W1 --> R1[agent or workflow run]
    W2 --> R2[agent or workflow run]
    R1 --> GW[Gateway]
    R2 --> GW
    GW --> RL[rate limiter<br/>RPM + TPM]
    GW --> CA[(response cache)]
    GW --> BU[budget ledger]
    GW --> PROV[Groq API]
    SW --> ST[(run store<br/>runs + batches)]
    ST --> LOSS[feedgap losses]
    KEY[Answer key] --> LOSS
```

### 14. Where the code lives

- `src/feedgap/gateway/`: `gateway.py`, `retry.py`, `rate_limit.py`, `cache.py`, `budget.py`,
  `settings.py`.
- `src/feedgap/personas/`: one folder per persona; the three shipped ones to start.
- `src/feedgap/prompts/workflow/v1.md` and `src/feedgap/shop/workflow.py`.
- `src/feedgap/swarm/`: `plan.py`, `runner.py` (scheduler and threads), `report.py`.
- `src/feedgap/losses/`: `classify.py`, `report.py`.
- The CLI gains `swarm`, `swarm resume`, `losses`, `shop --persona --runner`, and `retrieval
  --missions`.

### 15. The provider's prompt cache: keep the prefix stable and measure it

Two caches sit in front of a model call, and they are different things:

- **The response cache** (decision 4) is FeedGap's own. An identical call returns the stored reply
  and costs nothing. It helps only when the same run is made again.
- **The provider's prompt cache** is Groq's. When a request starts with the same tokens as a recent
  one, Groq reuses the work it already did on that beginning (the keys and values computed during
  prefill, kept in its KV cache) and bills those tokens at half price. Its documentation says it is
  automatic for `openai/gpt-oss-20b`, needs an exact match from the first token, has a minimum
  length of 128 to 1024 tokens depending on the model, expires after 2 hours unused, does not count
  cached tokens towards the rate limits, and is not guaranteed. Usage reports the cached count, which
  each step already stores as `cache_read_tokens` and prices at the cached rate.

The agent's calls are already in cache-friendly order: tool schemas and the shopper prompt are the
same for every mission, the persona comes after the prompt, then the mission, then the history,
and no ID or time is in any of them. Each call repeats the whole of the previous one and adds to the
end. Even so, the 7 runs stored before this decision read 256 of 43,178 input tokens from the cache,
on 1 of 33 calls, with calls under a second apart. The cause is on the provider's side (the minimum
length or which server answers), not in the prompt, so no code change raises the rate today.

So this stage does two things:

- **Guard the prefix with tests.** Each call must extend the last unchanged, and runs with the same
  prompt, persona and tools must send the same system message and tool schemas. A later change that
  puts a timestamp or run ID in the system message fails these tests.
- **Show the share of input read from the cache,** in `feedgap runs` and the batch summary, so a
  paid tier, a larger model or a longer prompt shows whether caching starts to work.

Considered and left out:

- **Moving the persona out of the system message**, so that every persona shares the prompt and
  tools. Where Groq puts the tool schemas when it renders the request isn't documented, and the
  persona's place in the prompt can change how the shopper behaves. That needs an eval, not a guess.
- **A routing key** (OpenAI's `prompt_cache_key` sends related requests to the same servers). The
  Groq caching page lists no such parameter.
- **Compacting the history.** A run is at most 8 steps and about 2,000 tokens.

## Risks / Trade-offs

- [The daily token cap stops most real batches] → `rate_limited` status, resume, and the cache keep
  every finished call. The stage's run is planned across days.
- [Temperature 0 still varies on Groq, so repeats differ] → That's measured, not hidden: the cache
  key includes the repeat.
- [Cached steps carry tokens that weren't sent] → They have cost 0 and the `cached` flag, and the
  report counts them separately.
- [The one-per-three-characters estimate is too low for some text] → It is about 30% above the usual
  four characters per token, and the output side uses the full cap. The stage doc compares estimates
  with reported tokens.
- [LangGraph's API changes between versions] → Check the docs when adding it, pin a lower bound, and
  keep the graph in one module behind `run_workflow(...)`, whose record type is ours.
- [SQLite connections used from the wrong thread] → One `FeedView` per run, and only the main thread
  writes to the store. A test runs 4 cells on 2 workers.
- [Upgrading the store is one-way] → A `.v1.bak` copy is made first.
- [Persona texts are prompts that can be tuned to the result] → Written before the swarm runs, versioned,
  and changed only with a new version.

## Migration Plan

1. The first `feedgap` command that opens `data/runs/runs.sqlite` upgrades it to version 2, after
   writing `runs.sqlite.v1.bak`. To roll back, check out `stage-04` and restore the backup.
2. `feedgap retrieval --queries` is gone. Use `--missions` with a missions-format file.
3. New settings in `.env.example`: `FEEDGAP_RUN_BUDGET`, `FEEDGAP_BATCH_BUDGET`, `FEEDGAP_RATE_RPM`,
  `FEEDGAP_RATE_TPM`, `FEEDGAP_GATEWAY_RETRIES`, `FEEDGAP_GATEWAY_MAX_WAIT`, `FEEDGAP_CACHE`,
  `FEEDGAP_CACHE_PATH`. Every one has a default, so an existing `.env` keeps working.

## Open Questions

- The exact free-tier request limits on the user's account (10 or 30 a minute). The defaults (30 and
  8000) are settings, and the user can read the real ones in the GroqCloud console before the stage's
  live run. This changes no code. Answered by task 8.1: 100 requests a day bound first.
