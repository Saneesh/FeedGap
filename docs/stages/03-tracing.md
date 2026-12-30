# Stage 3: Tracing

Git tag: `stage-03`. OpenSpec change: `stage-03-tracing`.

## What this stage adds

- **Prices and cost:** a versioned price file for Groq's tool-use models, the cost of every model call
  in exact decimals, and `feedgap prices` to print the prices for Phoenix.
- **Fingerprints and code version:** every run records a SHA-256 of its prompt text and of its tool
  descriptions, the code version (package version, commit, `+dirty`) and the price file version.
- **Traces:** one OpenTelemetry trace per run, with OpenInference attribute names, sent to Phoenix
  over OTLP. A run never fails or waits long because Phoenix isn't running.
- **Logs:** one JSON line per run event in `data/runs/feedgap.log.jsonl`, carrying the run ID and the
  trace ID.
- **A run store:** every run's whole record in `data/runs/runs.sqlite`.
- **A report:** `feedgap runs` counts, sums and times stored runs, grouped and filtered by what
  changed between them; `feedgap runs show` prints one run again.
- **`feedgap shop` records everything:** it saves, logs and traces each run, and prints its cost and
  trace ID.

## Why the problem needs it

An agent's behaviour changes when its prompt, its tools, its model or its code changes, and the same
mission can give a different run each time. To say a change helped (stage 6's evals, stage 12's
proof), runs must be comparable, their cost known, and any odd run open to inspection afterwards.
Each of the three signals answers a different question:

| Signal | Question it answers | Where it lives |
|---|---|---|
| Trace | What exactly happened in this one run, in what order, with what inputs? | Phoenix |
| Log | What happened, and when, across all runs, including failures to export? | `data/runs/feedgap.log.jsonl` |
| Metric | How many, how much, how slow, sliced by what changed? | run store + `feedgap runs` |

All three come from one record. The loop reports each event to a telemetry interface; the same
event becomes a span and a log line, and the finished record is stored. So the trace, the log and
the report can never disagree about a run.

## How this maps to a production pipeline

In production, every model call is usually recorded once, at an LLM gateway, and sent on to several
stores. FeedGap keeps that shape with local stand-ins:

```mermaid
flowchart LR
    APP[Shopper agent] --> GW[Model call point<br/>telemetry interface]
    GW --> PROV[Groq API]
    GW --> RAW[(Run store<br/>SQLite)]
    GW --> LOG[Logs<br/>JSON lines]
    GW --> TR[Traces<br/>Phoenix over OTLP]
    RAW --> MET[Metrics<br/>feedgap runs]
    MET --> DASH[Dashboard<br/>text report]
    MET -.-> ALERT[Alert<br/>stage 6]
```

| Production piece | Examples | FeedGap's stand-in | When |
|---|---|---|---|
| LLM gateway | LiteLLM proxy, Portkey | The loop's one model-call point and the telemetry interface | Now; a gateway module in stage 5 |
| Raw events | ClickHouse, BigQuery, Postgres | SQLite run store | Now |
| Metrics | Prometheus, Datadog | `feedgap runs`, computed from stored runs | Now |
| Dashboards and alerts | Grafana, Datadog monitors | Text report; a cost and steps check in CI | Now; the alert in stage 6 |
| Logs | Loki, CloudWatch Logs | JSON lines file | Now |
| Traces | Langfuse, Jaeger, Datadog APM | Phoenix over OTLP | Now |

Only the stand-ins are built: a gateway service, a collector and Prometheus would need containers on
an 8 GB machine, and a single-user tool on one provider gets no new answers from them. Each stand-in
can be swapped for its production piece: the traces are plain OTLP, so another viewer is a change of
endpoint, and the run store's record is the row a warehouse table would hold. Stage 13's production
doc will cover the full version, including running FeedGap for many merchants.

## A trace, span by span

Each run is one trace. Its spans nest like this, for a search, read and pick run:

```mermaid
flowchart TD
    RUN["shopper_run (AGENT)<br/>run ID, mission, prompt, outcome, request, pick"]
    RUN --> M1["model_call (LLM), step 1<br/>messages, tokens, cost, finish reason"]
    RUN --> M2["model_call (LLM), step 2"]
    RUN --> M3["model_call (LLM), step 3"]
    M1 --> T1["search_products (TOOL)<br/>arguments in, result out"]
    M2 --> T2["get_product (TOOL)"]
    M3 --> T3["submit_pick (TOOL)"]
```

In Phoenix, open the `feedgap` project and find the trace by the ID `feedgap shop` printed:

- The **AGENT** span shows the customer's request as input and the pick as output; its metadata holds
  the run ID, mission, prompt ID and outcome. A run that ended in `error` is marked as an error.
- Each **LLM** span shows the messages the model received and the reply, with prompt, completion,
  reasoning and cache-read tokens, the cost, the model, the provider and the prompt version.
- Each **TOOL** span shows the arguments the model chose and the result it got back. A result that is
  an error (an unknown product, a rejected pick) is marked as an error.

A tool span starts after its model call's span ends, so the LLM span's duration is the model call
alone.

## How cost is computed

The price file, `src/feedgap/pricing/data/prices.json`, lists prices per million tokens for each
`<provider>:<model-id>`, with a version, the date checked and the source (Groq's models page). For
one model call:

```text
cost = ((input − cache_read) × input_price + cache_read × cached_input_price + output × output_price)
       / 1,000,000
```

Cached input costs half the input price for the gpt-oss models, from Groq's prompt-caching page, and
the full input price when no cached price is listed. Output tokens are assumed to include reasoning
tokens; the first live run checks this. A model the file doesn't list, or a call with a missing
token count, gets no cost rather than a guess, and the report counts such runs separately.

Cost is fixed when the step is recorded, and the run keeps the price file version, so changing prices
later never rewrites old costs. Phoenix is given the same prices (`feedgap prices` prints them), so
both show the same cost.

## Two questions, answered with `feedgap runs`

The design was checked against two questions of the kind a team asks when debugging an LLM
application.

**"How much did a new prompt version change the cost of failed runs on one provider?"**

```bash
uv run feedgap runs --outcome error --provider groq --by prompt
```

One block per prompt version, each with its run count, tokens and total cost. Use
`--outcome step_limit` for runs that never finished.

**"How many runs in the last 28 days used over 10,000 reasoning tokens and waited at least two
minutes for the model?"**

```bash
uv run feedgap runs --since 28d --min-reasoning-tokens 10000 --min-call-seconds 120
```

The original question asked about time to first token, which isn't recorded because replies aren't
streamed; a slow first token means a slow call, so `--min-call-seconds` stands in. It also asked
about a user cohort: personas arrive in stage 5, as one more `--by` field and one more filter.

Over four prepared runs (made with the test builders, not a model), `feedgap runs --by prompt`
prints:

```text
All runs: 4 runs
  outcomes: 2 picked, 0 no_pick, 1 step_limit, 1 error
  steps:    2.2 per run
  tokens:   10800 in, 540 out, 104 reasoning, 2000 cache read
  cost:     $0.00358 (1 run without cost)
  calls:    median 1.25 s, p95 3.00 s, slowest 3.00 s

prompt=shopper/v1: 3 runs
  outcomes: 1 picked, 0 no_pick, 1 step_limit, 1 error
  steps:    2.0 per run
  tokens:   7200 in, 360 out, 52 reasoning, 1000 cache read
  cost:     $0.00239 (1 run without cost)
  calls:    median 1.25 s, p95 3.00 s, slowest 3.00 s

prompt=shopper/v2: 1 run
  outcomes: 1 picked, 0 no_pick, 0 step_limit, 0 error
  steps:    3.0 per run
  tokens:   3600 in, 180 out, 52 reasoning, 1000 cache read
  cost:     $0.00119
  calls:    median 1.25 s, p95 2.50 s, slowest 2.50 s
```

Percentiles use the nearest-rank method: the value at position ⌈p × n⌉ of the sorted durations, so
each one is a real call's duration and can be checked by hand. If one prompt ID was recorded with two
different texts, the report warns first: the prompt was edited without a new version.

## Concepts

| Concept | Where to look |
|---|---|
| Prices as versioned data, cost in `Decimal` | `src/feedgap/pricing/` |
| Fingerprints and code version | `src/feedgap/telemetry/fingerprints.py`, `code_version.py` |
| The loop reports to an interface (a `Protocol`) | `src/feedgap/shop/run_telemetry.py` |
| Spans with OpenInference names | `src/feedgap/telemetry/spans.py`, `attributes.py` |
| Tracing setup that tolerates a missing Phoenix | `src/feedgap/telemetry/tracing.py` |
| JSON lines through `logging` | `src/feedgap/telemetry/logs.py` |
| A SQLite store with a format version | `src/feedgap/runs/store.py` |
| Grouping, summaries and percentiles | `src/feedgap/runs/report.py`, `summary.py` |
| Spans collected in memory for tests | `tests/shop/test_run_spans.py`, `tests/shop/test_shop_records.py` |

## Try it

Without a live model, the tests run every part with the scripted model and spans collected in memory,
and the commands below read only local files:

```bash
git checkout stage-03
uv sync
uv run pytest tests/runs tests/telemetry tests/pricing tests/shop -v
uv run feedgap prices
uv run feedgap runs            # "No runs match." until a run is stored
uv run feedgap runs --help
```

With a live model, start Phoenix in a second terminal, then run a mission. The "Trace and compare
runs" section of [usage.md](../usage.md) gives each step:

```bash
uvx --from arize-phoenix phoenix serve
uv run feedgap shop family-dishwasher
uv run feedgap runs show <run-id>
```

This makes at most 8 model calls of at most 1024 output tokens each. To run without Phoenix, set
`FEEDGAP_TRACING=off`: the run is still logged and stored, and still has a trace ID.

## Live run checks

The first live run with Phoenix checks two things the documentation doesn't settle:

- Whether Phoenix shows the same cost as `feedgap runs show`, including for a run with cache reads.
- Whether each step's output tokens are at least its reasoning tokens, as the cost formula assumes.

Not run yet: the results are recorded here after the first live run.

## Left out on purpose

- **Time to first token.** Replies aren't streamed, so only the whole call's duration is known.
- **Cache-write tokens.** Groq doesn't report them.
- **OpenTelemetry metrics and logs SDKs.** Phoenix ingests traces only; metrics would need a collector
  and Prometheus, which need containers. Metrics computed from stored runs can also be re-sliced by a
  field nobody thought to count.
- **A dashboard and alerts.** The report is text; a cost and steps check that fails CI comes in
  stage 6.
- **A model gateway module, budget caps and attribution per merchant:** stage 5.
- **Sampling or trimming spans for hundreds of runs:** stage 5 measures first.

## Exercise

Add `--by finish_reason` to `feedgap runs`. A finish reason belongs to a step, not a run, so decide
first what a run's finish reason is: its last step's, or "length" if any step was cut off by the token
cap? Add the field to `GroupField` and `_GROUP_KEYS` in `src/feedgap/runs/report.py`, with a test in
`tests/runs/test_run_selection.py` that builds runs with `a_step(finish_reason="length")`. Which choice
would better show that the 1024-token cap is too low?
