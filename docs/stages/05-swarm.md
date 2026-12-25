# Stage 5: Swarm

Git tag: `stage-05`. OpenSpec change: `stage-05-swarm`.

## What this stage adds

- **Personas:** three shopping styles (`careful/v1`, `hurried/v1`, `text_first/v1`), each a short
  versioned prompt file added to the shopper's prompt. The tools and the step limit stay the same.
- **One missions file:** stage 4's 24 retrieval queries join the six original missions in
  `src/feedgap/shop/data/missions.json`, 30 in all. The original six are marked `core`.
- **A model gateway:** one object every model call goes through. It handles retries, rate limits,
  the response cache, cost, and a budget cap per run and per batch.
- **The swarm:** `feedgap swarm` runs personas × missions × repeats × runners as one batch, several
  runs at once. It has a dry run, a batch cap, and `feedgap swarm resume` for a batch that a daily
  limit stopped.
- **A workflow shopper:** a LangGraph graph with fixed steps (plan, search, read, decide), next to
  the stage 2 agent. `--runner agent|workflow|both` chooses between them.
- **A loss classifier:** `feedgap losses` gives every run a verdict and every product a loss class,
  from the answer key. It calls no model.
- **Telemetry for a batch:** each call's attempts, rate-limit wait and cache hit go on the step, the
  span and the log line. Each run also records its persona, runner, batch, repeat, merchant and feed
  fingerprint (run store version 2, upgraded in place).

## Why the problem needs each piece

FeedGap claims that AI shoppers pass over products because the feed hides facts they need. One run
per mission can't show that: a single pick may be chance, or the shopper's style. This stage adds
what a fair test needs:

| Piece | Without it |
|---|---|
| Personas | Every result would come from one shopping style. A feed that only fails careful shoppers costs less than one that fails hurried ones. |
| Repeats | Temperature 0 still varies on Groq. One run can't separate a feed's effect from noise. |
| Workflow runner | Workflow or agent is a real design choice for an AI shopper. Without both, a loss could just be how the shopper was built. |
| Gateway | Hundreds of calls from four threads would each retry on their own, hit the rate limit together, and leave no trace of retries or cache hits. |
| Budgets | A batch is a loop of paid calls; a bug or a long run could spend far more than planned. |
| Resume | The free tier allows about 100 requests a day; the stage's batch needed 221, over three days. |
| Loss classes | A product lost to a hidden width would look the same as one lost to a better product. |

## How this maps to a production pipeline

| FeedGap now | Production stand-in |
|---|---|
| `gateway/` module | An LLM gateway: LiteLLM proxy, Portkey, Kong AI Gateway |
| Sliding-window limiter in one process | Gateway quotas, or a token bucket in Redis shared by every worker |
| SQLite response cache keyed by repeat | An exact-match cache in Redis, keyed per tenant |
| Run and batch caps | Per-key or per-team budgets in the gateway, with spend alerts |
| Call context with `merchant_id` | Request metadata (tenant, user, feature) on every call, for attribution |
| Thread pool and scheduler | Workers on a job queue (Celery, Temporal, Ray) |
| Batch table and resume | Durable workflow state: idempotent jobs retried from where they stopped |
| `feedgap losses` | An offline analytics job over the event store |
| Stable prompt prefix | The same, plus a routing key such as OpenAI's `prompt_cache_key` |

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

## How the gateway works

Every model call, agent or workflow, is `gateway.call(model, messages, context)`. The model client
is built with `max_retries=0`, so only the gateway retries, and each retry is recorded. The clock,
the sleep and the random source are passed in, so the tests run instantly and repeat exactly. The
call goes through four pieces in turn:

```mermaid
flowchart LR
    CALL[gateway.call] --> CACHE{in the cache?}
    CACHE -- yes --> HIT[reply, cost 0, cached]
    CACHE -- no --> BUDGET{run cap allows<br/>the most it could cost?}
    BUDGET -- no --> STOP[BudgetReached:<br/>run ends budget]
    BUDGET -- yes --> LIMIT[wait for the<br/>60-second window]
    LIMIT --> SEND[call the provider]
    SEND -- 429 / 5xx / timeout --> RETRY{retry-after<br/>over 60 s?}
    RETRY -- no --> LIMIT
    RETRY -- yes --> RL[RateLimited:<br/>batch stops]
    SEND -- reply --> SAVE[record tokens and cost,<br/>store in the cache]
```

**Retries read the provider's error.** A call is retried when its status is 429 or 5xx, or when it
timed out. The gateway reads the error's `status_code` attribute and its `retry-after` header (or
`retry-after-ms`), as the Groq SDK sets them, without importing `groq`. The wait is
`max(retry-after, 1 s × 2^(attempt − 1))`, plus up to 25% random jitter so that four threads don't
retry at the same instant. It retries at most 3 times (`FEEDGAP_GATEWAY_RETRIES`). A `retry-after`
over 60 seconds (`FEEDGAP_GATEWAY_MAX_WAIT`) means a daily limit. Waiting it out would leave the
terminal hanging for hours, so the call fails at once and the swarm stops the batch for resume. A
400 is never retried: it would fail the same way again.

**The rate limiter is a sliding 60-second window** of each call's start time and tokens. Before a
call it waits until the window holds fewer than `FEEDGAP_RATE_RPM` requests (default 30), and the
window's tokens plus this call's estimate fit in `FEEDGAP_RATE_TPM` (default 8,000). On Groq's free
tier for `openai/gpt-oss-20b`, the token limit was expected to be the tight one, at about four agent
calls a minute. In the live batch, the 100-requests-a-day limit bound first (see Results). Once the reply arrives, its reported tokens replace the estimate. The wait is recorded
on the step as `rate_limit_wait_seconds` and logged as `rate_limit_waited`.

**The response cache key** is a SHA-256 of the provider, the model, the call settings, the tools'
fingerprint, the messages (their type, content, tool calls and tool-call IDs, but no reply IDs) and
the run's **repeat number**. Repeats exist to measure how much temperature-0 runs still vary. A
cache shared across repeats would make every repeat a copy of the first. Within one repeat, a
resumed or re-run batch costs nothing. A hit records the original tokens, with cost 0 and `cached`,
so a cached batch never looks like a cheap one.

**The budget estimate is deliberately high.** Before each call the gateway works out the most the
call could cost: one input token per three characters of messages and tool schemas (English text
averages about four), plus the full 1,024-token output cap, all at the uncached input price. If the
run's spending plus that would pass `FEEDGAP_RUN_BUDGET` ($0.02), the run ends `budget` before the
call. The swarm reserves one run cap for each running cell, and starts a cell only while spent +
reserved + one run cap fits `FEEDGAP_BATCH_BUDGET` ($0.50). So neither cap can be passed, even with
every worker busy. A model without a price can't be capped, and the swarm refuses it unless you give
`--allow-unpriced`.

**The provider's own prompt cache** is a different thing from FeedGap's cache. When a request starts
with the same tokens as a recent one, Groq reuses its work on that prefix and bills it at half
price. The agent's calls are already in cache-friendly order (tools, shopper prompt, persona,
mission, then history, with no ID or time), and tests guard that order. The batch summary and
`feedgap runs` show the share of input tokens read from that cache.

## The workflow shopper

```mermaid
flowchart LR
    START([start]) --> PLAN[plan<br/>model call: make_plan]
    PLAN --> SEARCH[search<br/>search_products, then search_text]
    SEARCH --> READ[read<br/>get_product × up to 5]
    READ --> DECIDE[decide<br/>model call: submit_pick]
    DECIDE --> CHECK{pick is a<br/>candidate?}
    CHECK -- yes --> END([end])
    CHECK -- no, first time --> DECIDE
    CHECK -- no, second time --> END
```

- **plan:** one model call that may only call `make_plan`, which names the category, the filters
  and the search words. The message lists each category's fields, from the same function as the
  agent's `list_fields` tool. A plan the tool rejects is searched by its words alone.
- **search:** code runs `search_products` with the plan's filters, and `search_text` with its words
  when fewer than 3 products match. It keeps at most 5 candidates, filter matches first.
- **read:** code runs `get_product` on each candidate.
- **decide:** one model call that may only call `submit_pick`, given the request and the listings.
  A pick that isn't one of the candidates is rejected with the candidates named, and the model
  decides once more.

So a workflow run makes at most 3 model calls, where the agent makes up to 8. The tool calls that
code makes are recorded under the plan step, so a workflow run has the same record, spans and log
lines as an agent run. `feedgap runs`, `feedgap losses` and Phoenix read both runners the same way.
The prompt is one file, `src/feedgap/prompts/workflow/v1.md`, with `## Plan` and `## Decide`
sections. A persona's text is added to both system messages.

The workflow is cheaper and predictable, but it can't change course: if its one plan misses, it
can't search again with other words. The swarm measures what each one loses on the same feed.

## The loss classes

Each run gets a **verdict**:

| Verdict | Meaning |
|---|---|
| `right_pick` | it picked a product that truly fits |
| `wrong_pick` | it picked a product that doesn't |
| `missed` | it picked nothing while a product fitted |
| `right_no_pick` | it picked nothing, and nothing fitted |
| `not_judged` | it ended `error` |

A run stopped at the step limit or the budget cap counts as picking nothing: the customer got no
product either way.

Then every product in the mission's category gets one **class** in that run:

| Class | The product | Who can fix it |
|---|---|---|
| `won` | fits, and was picked | nobody needs to |
| `conflict` | fits, but the feed states a required fact wrongly against its own text | the merchant must say which value is right |
| `data_loss` | fits, but the feed hides a required fact (text or image only, wrong unit, or nowhere) | a feed fix |
| `fair_loss` | fits and is fully described; another product that fits was picked | nobody: a fair choice |
| `shopper_miss` | fits and is fully described; nothing that fits was picked | the shopper |
| `genuine_misfit` | doesn't fit | nobody: passing it over is right |

"Fits" is stage 4's relevance: the product's true values, from the answer key, meet every
requirement. `conflict` comes before `data_loss` on a product with both, because nothing can be
fixed until the merchant says which value is right. The roadmap's original four classes had no
`shopper_miss`. Without it, a fully described product lost because the shopper gave up would count
as a fair loss, mixing the shopper's failures with the feed's.

`feedgap losses` leaves out runs on another feed, comparing the feed fingerprint each run records,
since their products' true values could differ. It then lists the products that lose most to
`conflict` and `data_loss`, with the fields the feed hides and how. That list is the Fixer's work in
stage 7.

An example from the stage's batch: one `careful/v1` agent run of `family-dishwasher` ("a
full-size dishwasher, at least 55 cm wide, that holds at least 12 place settings"). Its verdict was
`right_pick`, and its 20 dishwashers fell into these classes:

| Product | Class | Why |
|---|---|---|
| DW-052 | `won` | fits, and the run picked it |
| DW-007, DW-019 | `fair_loss` | fit and are fully described; DW-052 was picked |
| DW-010 | `data_loss` | fits, but the width field is empty and the width is only in the description and the image (`missing_text`) |
| DW-034 | `data_loss` | fits, but the place settings are only in the description and the image (`missing_text`) |
| DW-001 and 14 more | `genuine_misfit` | don't fit; DW-001's width is hidden too, but its true width is too narrow, so passing it over is right |

The batch had no `conflict` and no `shopper_miss`: no run picked a product that doesn't fit, and none
gave up while a fully described product fitted. Across the batch, `feedgap losses --batch <id>`
ends with this list:

```text
Losing most to data_loss and conflict:
  DW-010: 12 runs (data_loss 12); hidden: width (missing_text)
  DW-034: 12 runs (data_loss 12); hidden: place_settings (missing_text)
  RF-011: 12 runs (data_loss 12); hidden: width (missing_image)
```

`missing_image` means the field is empty and the value appears only in the image.

## Results

One live batch, `7273f0fb`, on `groq:openai/gpt-oss-20b`, with caps of $0.02 a run and $0.50 for
the batch: 3 personas × 6 core missions × 2 repeats × both runners, 72 cells.

**It took three days.** Groq's free tier stopped it twice, and each time it ended cleanly, ready to
resume:

| Sitting | Runs | Ended |
|---|---|---|
| 23 Dec | 29 | `rate_limited`: the provider asked for an 864-second wait |
| 24 Dec | 31 | `rate_limited`, the same way |
| 25 Dec | 11 | `stopped`, with one cell left |
| 25 Dec | 1 | `done` |

The limit that bound was **100 requests a day**, not the 200,000 tokens a day this stage was planned
around. The batch used about 375K tokens in all, but made 221 requests, 9 of them refused or failed.
Runs cut off mid-way by the limit started again on resume, and 29 of their calls came from the
response cache at no cost.

**Outcomes and verdicts:**

| | Runs | Picked | Error | `right_pick` | `not_judged` |
|---|---|---|---|---|---|
| `careful/v1` | 24 | 23 | 1 | 23 | 1 |
| `hurried/v1` | 24 | 24 | 0 | 24 | 0 |
| `text_first/v1` | 24 | 24 | 0 | 24 | 0 |
| agent | 36 | 35 | 1 | 35 | 1 |
| workflow | 36 | 36 | 0 | 36 | 0 |

Every judged run picked a product that truly fits. No run picked a wrong product, gave up, or hit
the step limit or a cap. The one error was the agent's sixth call in a `careful/v1` run of
`big-drum-washer`. Groq refused it with HTTP 400 `output_parse_failed`: the model's reply could not
be parsed. The gateway never retries a 400, so the run was saved as `error` and counts as
`not_judged`.

**Loss classes**, over every product in each run's category: `won` 71, `conflict` 0, `data_loss`
36, `fair_loss` 153, `shopper_miss` 0, `genuine_misfit` 1,160. Each persona and each runner lost
the same products to `data_loss`: 12 by each persona, 18 by each runner.

**What it says about hidden facts:** three fitting products lost in every one of the 12 runs of
their mission, whatever the persona or the runner. Telling a shopper to read listing text (`text_first/v1`) didn't save them:
- DW-010 and DW-034, in `family-dishwasher`, appeared in no tool result in any of that mission's
  runs. Their facts were in the description, but no search found them to read.
- RF-011, in `narrow-fridge-freezer`, never reached the agent. The workflow's text search found it in
  all 6 of its runs on that mission, yet each run picked another fitting product: the width is
  stated only in the image, and the shopper has no tool that reads images.

A fact missing from a field cost the product the sale for every shopping style. That makes it a
feed problem, not a shopper problem, and it is the Fixer's work in stage 7.

**Cost and calls:**

| | Calls a run | Cost a run | Most for one run | Prompt cache |
|---|---|---|---|---|
| agent | 4.7 | $0.00097 | $0.0018 | 38% of input |
| workflow | 2.0 | $0.00060 | $0.00084 | 6% of input |
| batch | 3.3 | $0.00078 | | 30% of input |

The batch cost $0.0563. Its most expensive run used under a tenth of the run cap. On these missions
the workflow matched the agent's quality for 40% less. Six missions are too few to make that a
rule: stage 6 measures it properly. The agent's calls share a long prefix (tools, prompt, persona,
mission), so 38% of its input came from Groq's cache at half price. The workflow's two calls share
only the start of the system message.

**Retries and waits:** no call needed a retry. The rate limiter made 114 of the 212 sent calls wait,
for 3.2 hours in all across the 4 threads. Most waits were under a minute, but 6 were over 400
seconds, and the longest was 782 seconds. Two causes:
- **The estimate runs high.** It counts one token per three characters and the full 1,024-token
  output cap. A sent agent call actually used about 1,480 input and 135 output tokens, and a
  workflow call about 1,150 and 300. So a call is held for twice the tokens it uses or more, and the
  8,000-token window holds two or three calls at a time.
- **Threads don't take turns.** A waiting thread sleeps outside the lock, and when it wakes another
  thread may already have taken the room. One run of bad luck becomes a 13-minute wait.

Neither cause breaks a cap. Both only slow the batch, and the daily request limit bound first
anyway. A fair queue and a closer estimate are follow-ups.

**Findings for later stages:**
- The free tier's real limit is requests a day. Stage 6's sweep plans around 100 a day.
- `output_parse_failed` is a provider-side parse failure. A second try would likely succeed, so it is
  a candidate for one retry. That is a spec change, not made here.
- All 71 judged runs were right, on a planted feed. The quality bar needs a clean feed and more
  runs: that is stage 6.

## Try it

These need no chat model:

```bash
git checkout stage-05
uv sync
uv run feedgap data generate
uv run feedgap swarm --dry-run
uv run feedgap swarm --dry-run --runner both --repeats 2
uv run feedgap losses --by persona
uv run feedgap runs --by runner
uv run pytest tests/gateway tests/swarm tests/losses -v
```

These call the persona model. Each one shows its caps first:

```bash
uv run feedgap shop slim-quiet-dishwasher --persona careful/v1
uv run feedgap shop slim-quiet-dishwasher --runner workflow
uv run feedgap swarm                       # 18 cells: 3 personas × 6 core missions
uv run feedgap swarm resume <batch-id>     # after a daily limit
uv run feedgap losses --batch <batch-id> --by runner
```

## Left out on purpose

- **Async code:** threads give parallel HTTP calls without rewriting the loop, the tools or the
  telemetry.
- **A gateway server** (LiteLLM proxy, Portkey): a container on an 8 GB machine, for one user on one
  provider.
- **Resume inside a run:** a run is a few calls, and the response cache makes a re-run's finished
  calls free. LangGraph checkpoints arrive in stage 11.
- **Exact token counting before a call:** a tokenizer per model family, for an estimate that only
  needs to be safe.
- **Provider fallback, difficulty routing and virtual keys:** one provider and one user, for now.
- **Moving the persona out of the system message** so personas share a cacheable prefix: it may
  change how the shopper behaves, which needs an eval, not a guess.
- **Tuning the persona texts to the results:** they were written before the batch ran, and change
  only with a new version.

## Exercise

Add a persona: copy `src/feedgap/personas/careful/v1.md` to `src/feedgap/personas/sceptic/v1.md`,
change its first line to `prompt: sceptic/v1`, and write a style that trusts only filters and never
reads listing text. Check that `uv run feedgap swarm --dry-run` lists it, with no code change. Then
run it alone on the core missions, with both runners:

```bash
uv run feedgap swarm --personas sceptic/v1 --runner both   # 12 cells, about $0.01, about 40 requests
uv run feedgap losses --batch <id> --by runner
```

Compare with the stage's batch, where every persona lost the same three products to `data_loss` in
every run. `data_loss` can't rise above that, so look elsewhere: does the sceptic lose a product the
others won, end any run with nothing picked, or produce a `shopper_miss`?
