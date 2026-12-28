# Design

## Context

See proposal.md for why. The state this stage starts from:

- **The generator:** it already has `generate_clean_catalog(seed, count)` (stage 1), tested but not
  reachable from the CLI.
- **The model client:** it sets temperature 0, no retries and a 1,024-token output cap, and no
  reasoning effort. The installed `langchain-groq` 1.2.1 `ChatGroq` has a `reasoning_effort: str |
  None` field and sends it as the request's top-level `reasoning_effort`.
  - **Checked on 2026-12-23** against Groq's reasoning docs and API reference: only the GPT-OSS
    models accept it, with values `low`, `medium` and `high`, default `medium`. Any other value is a
    400. Reasoning tokens are billed as output tokens.
- **The response cache:** its key hashes the provider, model, call settings, tools fingerprint,
  repeat number and what the model reads of each message, including the tool-call IDs of earlier
  replies. Replaying the same replies therefore reproduces the same keys, call after call.
- **The swarm:** a batch plan is personas × missions × repeats × runners, with resume. Its
  scheduler, its main-thread writer and its loss judge are reused here unchanged.
- **Measured in stage 5:** the first 29 runs of batch 7273f0fb, on the planted feed, all
  `right_pick`.
  - **The agent:** 4.7 calls and $0.0011 a run.
  - **The workflow:** 2.0 calls and $0.0006 a run.
- **The binding limit:** Groq's free tier allows 100 requests a day over a rolling 24 hours. That
  is about 29 runs a day at stage 5's mix. The per-minute token limit is not what binds.
- **CI:** it runs format, lint, types and tests on every push, with no API key.

## Goals / Non-Goals

**Goals:**

- Every number that decides the setup comes from runs on a clean feed, so a failure is the
  shopper's.
- The cheapest setup that clears the bar is found with as few free-tier requests as the evidence
  allows.
- After the choice, CI fails when FeedGap's own code, prompts or prices push quality below the bar or
  cost above the choice, without a key, the network or money.

**Non-Goals:**

- Detecting model drift at the provider. That needs scheduled live runs, and is named in the
  production mapping.
- Statistical tests between setups. The Wilson interval is shown for honesty; stage 12 brings
  confidence intervals into decisions.
- Tuning prompts or personas to pass the bar. They stay as stage 5 left them.

## The flow

```mermaid
flowchart LR
    CLEAN[feedgap data generate --clean] --> BASE[baseline<br/>evals sweep: agent/default/8]
    BASE --> BAR[human writes<br/>quality_bar.json bar/v1]
    BAR --> SWEEP[evals sweep<br/>9 setups, cheapest first,<br/>eliminate hopeless ones]
    SWEEP --> REPORT[evals report<br/>cheapest setup clearing the bar]
    REPORT --> CHOOSE[evals choose<br/>chosen_setup.json]
    CHOOSE --> RECORD[evals record<br/>recordings.jsonl from the cache]
    RECORD --> GATE[CI: evals gate<br/>replay, judge, compare]
```

The baseline (`agent/default/8`) runs as its own batch. The default grid sets an effort on every
setup, so it doesn't include the baseline, and its report has no baseline in the same batch to
compare against: the baseline batch's report stands beside it instead. Adding the default effort
to the grid would give the comparison for about one more day of free-tier quota; the human chose
the shorter sweep.

## Decisions

### 1. A clean feed from the existing generator

`feedgap data generate --clean` calls `generate_clean_catalog` with the same seed and count options,
and writes into `data/generated/clean/` by default. The answer key it writes lists no problems, so
stage 4's truth (the true value is the feed's, unless the key lists a problem) makes every product's
true value its feed value. The gate builds the same clean catalog in memory from the seed, so CI
writes no files and needs no images.

**Why the problem needs it:** on the planted feed a failure can be the feed's fault, which is what
FeedGap measures. To judge the shopper itself, the feed must hide nothing. Then every miss is a
`shopper_miss` or `wrong_pick`.

Alternatives considered:

- **The planted feed, counting only runs whose relevant products have no hidden facts:** few runs
  qualify, and missions would no longer be comparable across setups.
- **A hand-made clean feed:** not reproducible from a seed, and a second dataset to maintain.

### 2. What counts as a pass

A run passes when the customer got the right outcome: `right_pick`, or `right_no_pick` when nothing
fits. `wrong_pick` and `missed` fail. `not_judged` (an `error` run) also fails, and the report says
how many there were. On the clean feed every core mission has a relevant product, and the eval set
checks this before any call.

**Why:** a shopper that errors hasn't helped the customer, and leaving errors out would reward a
setup that fails loudly.

Alternatives considered:

- **Leaving `not_judged` out of the rate:** it hides errors, for example rate-limit failures on a bad
  day.
- **Partial credit, such as picking a product that meets most requirements:** the requirements pass
  or fail (stage 4), so a grade would be invented.

### 3. Cost per completed mission

A setup's cost is its total cost divided by its passing runs. Cached calls count at the cost they had
when first made. The steps already store their tokens, and the price file prices them.

**Why:** a setup that is cheap per call but needs more calls, or fails more often, isn't cheaper for
the merchant. The roadmap and the project's goal both measure cost per completed task.

Alternatives considered:

- **Cost per run:** it rewards a setup that gives up early and cheaply.
- **Cost per call:** it ignores the number of calls, which is exactly what effort and max steps
  change.

### 4. The interval is shown; the point estimate decides

The report shows each pass rate with its 95% Wilson interval, which is about 10 lines of math with
no dependency. A setup clears the bar when its point estimate is at least the bar.

**Why:** with 18 runs, a 17-of-18 rate has an interval of about 0.74 to 0.99. Making the lower bound
decide would need at least 35 runs with no failure to clear a 0.9 bar, and more with any, which is
two days or more of free quota per setup. Showing the interval keeps the reader from over-reading a small difference.

Alternatives considered:

- **The lower bound decides:** statistically safer, but not affordable on the free tier. Stage 12
  revisits it.
- **A bootstrap interval:** more code, and no better at n = 18.

### 5. The quality bar is a versioned file that the human writes

`src/feedgap/evals/data/quality_bar.json` holds:
- `id`, such as `bar/v1`;
- `min_pass_rate`;
- `reason`;
- `set_on`.

The human writes it after seeing the baseline. Changing the bar means a new ID, as for prompts, and
the chosen setup records the bar ID it cleared.

**Why:** "the right level of quality" is a product decision, not something the code can compute. A
file makes the decision reviewable in git, and the ID ties each choice to the bar it was made
against.

Alternatives considered:

- **The bar is the baseline minus a margin:** it bakes today's shopper into the standard and moves
  every time the baseline moves.
- **A bar per persona:** more knobs before there's evidence for them. The report shows per-persona
  scores, so a later bar version can add them.

### 6. Reasoning effort, checked against a capabilities file

- **The setting:** `FEEDGAP_REASONING_EFFORT`, which `shop --effort` and the sweep's cells override.
  It goes to `ChatGroq(reasoning_effort=...)`, into the cache key's call settings, onto the run
  record and onto the run span.
- **The capabilities file:** `src/feedgap/models/data/capabilities.json` lists the efforts each
  model accepts. It starts with the GPT-OSS models from Groq's docs.
- **A model without efforts:** refused before any call.
- **Checked on 2026-12-27:** the installed `langchain-groq` 1.2.1 has `ChatGroq.reasoning_effort: str |
  None`, sent with every request. Groq's reasoning docs list `low`, `medium` and `high` for both GPT-OSS
  models, and other values for other models (Qwen 3.8 27B also takes `none` and `default`; Muse Spark
  Open also takes `xhigh`). They don't say what the GPT-OSS models default to, so an unset effort is
  recorded as "provider default", never as a level.

**Why:** effort changes how many reasoning tokens a call spends, and so its cost and maybe its
quality. That makes it the main cost lever for a fixed model. A model that rejects the field fails
with a 400 after the batch has started; the file makes that a configuration error instead.

Alternatives considered:

- **Sending the effort and letting the provider refuse it:** the failure comes mid-batch, on every
  call.
- **The list in code:** a data change would need a code change. Stage 8's capability checks can
  grow the same file.

### 7. The sweep is a swarm batch with two more dimensions

The plan gains `efforts` and `max_steps`, and a cell carries both. A workflow cell always uses its
fixed 3 calls. `feedgap evals sweep` builds such a plan over the clean feed and the eval set. From
there it is an ordinary batch:
- the same caps, threads and writer;
- the same dry run, now with requests and days;
- the same `feedgap swarm resume`.

A plan saved without the new lists reads them as `default` and 8, so stage 5's batch still resumes.

**Why:** the swarm already solves running cells in parallel under a budget on a rate-limited tier,
across days. A sweep is many cells, so a second runner would duplicate all of it.

Alternatives considered:

- **One batch per setup:** nine batch IDs to resume, and elimination and reporting would span
  batches.
- **A separate sweep runner:** the same scheduling and resume, written twice.

### 8. The default grid, sized to the free tier

- **The grid:** the agent × efforts low, medium and high × max steps 4 and 8, plus the workflow ×
  low, medium and high. That is 9 setups.
- **The eval set:** 3 personas × 6 core missions × 1 repeat, 18 runs per setup.
- **The cost:** about 540 requests before elimination, 3 to 6 days with resume, or minutes on a paid
  plan.

**Why:** effort and step limit are the two levers that change cost for a fixed model and prompt.
Max steps 4 tests whether the agent's 4.7 calls a run are needed, and the workflow tests whether a
loop is needed at all. One repeat per cell keeps the sweep within days. Stage 5's repeats already
showed how much a run varies at temperature 0.

Alternatives considered:

- **2 repeats per cell:** twice the quota, 6 to 12 days.
- **Max steps 2, 4, 6 and 8:** two more agent setups for a lever whose effect 4 against 8 shows.
- **Sweeping models:** that is stage 9's model comparison.

### 9. Cheapest setups first, and elimination

- **The order:** setups run cheapest-estimated first. The estimate is the store's measured average
  cost per run for that runner and max steps, or the price estimate when the store has none.
- **Elimination:** with a bar of `b`, a setup with `n` cells may fail at most `floor((1 − b) × n)`
  of them. When a setup's failures pass that number, its unrun cells are skipped. The batch summary
  and the report name it as eliminated, with its runs so far. Resume recomputes elimination from the
  saved runs, so it never reruns them.

**Why:** the free tier's 100 requests a day are the scarce resource. A setup that has already
failed twice at a 0.9 bar can't clear it, and its remaining runs would only spend quota. Running the
cheap setups first means the setups most likely to be chosen are measured first.

Alternatives considered:

- **The full grid with no elimination:** the most data, but days of quota spent on setups that are
  already out.
- **Stop at the first setup that clears the bar:** the cheapest-estimated order is a guess. A
  setup that costs more per run can still be cheaper per completed mission.
- **Successive halving, where every setup runs a few cells and the best half continues:** better at
  larger scale. With 18 cells a setup, the bar's failure count already decides early.

### 10. The human chooses, and the file records it

`feedgap evals report` recommends the cheapest setup that clears the bar. Only `feedgap evals
choose` writes `src/feedgap/evals/data/chosen_setup.json`, holding:
- the setup;
- the scores;
- the bar ID;
- the batch;
- a cost tolerance, 10% by default.

**Why:** the choice sets what CI enforces, so it should be a reviewed commit, not a side effect of a
report. The file is also where stage 13's docs read the real numbers.

Alternatives considered:

- **The report writes the file:** a report run would then change what CI checks, unreviewed.
- **The choice in `.env`:** not committed, so CI couldn't see it.

### 11. Recordings come from the response cache, in a JSON Lines file

`feedgap evals record` reruns the chosen setup's eval set through the gateway with the response
cache on. Every call is then a cache hit, because the sweep made the same calls with the same
repeat. The command writes each call's key and reply to `src/feedgap/evals/data/recordings.jsonl`,
sorted by key. The reply is written with LangChain's `messages_to_dict`, with its token usage.

- **A cache miss:** recording stops, unless `--allow-live` is given, which is a paid live run needing
  approval.
- **The secret check:** before writing, the recorder refuses a value shaped like an API key.

The file is about 18 runs × 3 to 5 calls, roughly 100 to 300 KB.

**Why:** the cache already holds exactly the replies the chosen setup got, so recording costs no
quota. A JSON Lines file diffs cleanly in review, and it's synthetic data with no secrets.

Alternatives considered:

- **HTTP-level cassettes (`vcrpy`, `pytest-recording`):** a new dependency. Cassettes hold request
  headers, where the API key lives, and they replay below the gateway, so the key and network checks
  would still run.
- **Committing the SQLite cache:** a binary file that can't be reviewed, holding every reply ever
  made.

### 12. Replay is a gateway mode, keyed by the cache key

In replay mode, `Gateway.call` computes the cache key as usual and answers from the recordings,
never calling the bound model. A missing key raises an `Unrecorded` error, which ends the run
`error`. There is no limiter wait and no retry. Cost is computed from the recorded tokens with
today's price file. The gate builds its model from the chosen setup with a placeholder client that
raises if it is ever invoked, so no API key is read.

**Why:** the key covers everything the model reads. A replayed run therefore behaves exactly as
recorded until FeedGap's own code changes something the model sees. At that point the key misses,
and the gate reports "recordings out of date" instead of a wrong score.

Alternatives considered:

- **A scripted fake that returns replies in order:** a changed message would still get the next
  reply, and the gate would score a conversation that never happened.
- **Replay at the HTTP layer:** see decision 11.

### 13. What the gate checks, and how it alerts

`feedgap evals gate` generates the clean catalog in memory, then replays the chosen setup's eval set
with 1 worker, judges the runs, scores them, and fails on any of:
- an unrecorded call;
- a pass rate below the bar;
- a cost per completed mission above `chosen × (1 + tolerance)`.

In GitHub Actions each failure is also an `::error::` annotation. CI runs it after `pytest`.

**What it catches:** changes to FeedGap's own code that turn the same model replies into a different
result, such as the pick rule, the judge or the truth, and changes to the price file. Any change to a
prompt, a tool schema or a tool's output changes what the model reads, so it fails as "recordings
out of date". That is the point where CLAUDE.md asks for an eval run. **What it can't catch:** the
model answering differently today. That needs a scheduled live eval, which is out of scope.

**Why the problem needs it:** without a gate, a cheaper-looking change could quietly drop the
shopper below the bar, and every later stage's Run A and Run B numbers would rest on it.

Alternatives considered:

- **A warning instead of a failure:** warnings are ignored, and the roadmap asks for an alert.
- **An absolute cost ceiling:** it doesn't move with the chosen setup. The tolerance is relative to
  the measured cost.
- **A live eval in CI:** it needs a key in CI, costs quota on every push, and varies at temperature
  0.

### 14. Run store format version 3

- **New `runs` columns:** `reasoning_effort` (NULL when unset) and `max_steps` (NULL for older runs).
- **The upgrade:** opening a version 2 file copies it to `runs.sqlite.v2.bak` and adds the columns
  in one transaction. A version 1 file goes through version 2 first.

**Why:** the sweep's report groups by these, and a run's setup must be in its record, not inferred
from the batch plan.

Alternatives considered:

- **Reading them from the batch plan:** single runs from `feedgap shop` have no batch.

### 15. The daily request limit, for estimates only

`FEEDGAP_RATE_RPD` (default 100) is used by the dry run to turn requests into days. The limiter
doesn't enforce it. The provider's own refusal, a `retry-after` longer than the 60-second maximum
wait, already stops the batch cleanly as `rate_limited`.

**Why:** stage 5 showed that this is the number that sets how long a batch takes. The planning
numbers in the README and in stage 5's design were wrong for that reason, and the dry run should get
it right.

Alternatives considered:

- **Enforcing it in the limiter:** that needs a count that survives across processes and days, with
  no clear gain over the provider's own `retry-after`.

### 16. Production mapping

| FeedGap now | Production stand-in |
|---|---|
| Clean feed and eval set | A golden dataset of tasks with known answers |
| `quality_bar.json` | A quality SLO, reviewed like code |
| `evals sweep` with elimination | An experiment platform's config sweep with early stopping |
| Cost per completed mission | Unit economics per successful task |
| `chosen_setup.json` | A pinned model and parameter config, deployed by review |
| Recordings and replay | A regression suite over recorded traces |
| `evals gate` in CI | A deploy gate on quality and cost |
| Not here | Scheduled live evals and online monitoring for model drift |

### 17. Where the code lives

- `src/feedgap/evals/`:
  - `setups.py`: setup IDs and the grid;
  - `scores.py`: pass rate, Wilson interval, cost per completed mission, per persona;
  - `bar.py`: the quality bar file;
  - `sweep.py`: the plan, the order, elimination;
  - `chosen.py`: the chosen setup file;
  - `recording.py`: writing and reading recordings;
  - `gate.py`: the gate's checks and annotations;
  - `report.py`.
- `src/feedgap/evals/data/`: `quality_bar.json` (written by the human in task 8.3),
  `chosen_setup.json` and `recordings.jsonl`.
- `src/feedgap/models/data/capabilities.json`.
- The CLI gains `data generate --clean`, `shop --effort`, and the `evals` group: `sweep`, `report`,
  `choose`, `record` and `gate`.

### 18. One retry for a reply the provider couldn't parse

The baseline's one failure was Groq's HTTP 400 `output_parse_failed`: `gpt-oss-20b` wrote a tool
call that Groq couldn't parse. Unlike other 400s, the same request can succeed on a second try,
because the model's output varies. The gateway retries it once, inside the existing retry limit, and
a second one ends the call, so a model that keeps failing this way still shows up in the pass rate.

- **Alternatives:** no retry (the failure counts against the setup, as in the baseline); treating
  it like a 5xx, with up to 3 retries (more paid calls on a failure that may not pass); retrying in
  the shopper instead of the gateway (every runner would need it).
- **Cost:** at most one more call when it happens, about $0.0003 at the baseline's prices.
- **The baseline isn't run again:** its failure stays recorded. Retried calls in later batches show
  2 attempts, so the effect can be counted.

## Risks / Trade-offs

- [The sweep takes days of free quota] → Elimination and cheapest-first ordering cut it, and resume
  spreads it. The dry run states the days up front. On a paid plan it takes minutes.
- [18 runs per setup is a small sample] → The interval is shown next to every rate. The choice is
  reviewed by the human. Stage 12 adds proper intervals.
- [Many harmless code changes alter what the model reads, so the gate asks for re-recording] →
  That is correct, since the recorded conversation no longer happens. Re-recording the chosen setup
  costs about 36 to 85 requests, under one day of free quota, and needs approval. The message says
  so.
- [Temperature 0 still varies, so a re-recording may score differently] → The new score is checked
  against the bar like any other. A change in the chosen setup's cost moves `chosen_setup.json` only
  through `evals choose`.
- [Elimination judges runs during the batch, so a bug in judging could stop a good setup] → The
  judge is stage 5's tested pure function. The report lists eliminated setups with their runs, so the
  human can resume them with elimination off (`--no-eliminate`).
- [The capabilities file goes stale] → It's one JSON file, checked by a test against the price file's
  models, and stage 8 extends it.
- [The recordings file grows] → It holds only the chosen setup, and is rewritten whole on each
  recording.

## Migration Plan

1. Let stage 5's batch finish, then archive stage 5 before this change is archived.
2. The first command that opens the run store upgrades it to version 3, after writing
   `runs.sqlite.v2.bak`. To roll back, check out `stage-05` and restore the backup.
3. New settings in `.env.example`: `FEEDGAP_REASONING_EFFORT` and `FEEDGAP_RATE_RPD`. Both have
   defaults, so an existing `.env` keeps working.
4. CI gains the gate step. Until `chosen_setup.json` and the recordings exist, the gate prints "no
   setup chosen yet" and exits 0. It starts enforcing with the commit that adds them.

## Open Questions

- **The bar's value:** the human sets it after the baseline. A suggested starting point is 0.9, which
  allows 1 failure in 18. The code doesn't depend on the value.
- **Whether to run the sweep on Groq's paid Developer plan:** the grid and the code are the same
  either way; only the wall time changes.
