# Design

## Context

Stage 2's `run_shopper` already returns a full `RunRecord`: run ID, provider, model, prompt ID, start
time, outcome, pick, and for each step the reply ID, start time, duration, finish reason, tool calls
and results, and input, output, reasoning and cache-read tokens. Nothing is kept after the command
exits, and nothing is sent anywhere. See `proposal.md` for why that isn't enough, and `specs/` for the
required behaviour.

Constraints: an 8 GB development machine with no containers; Groq's free tier by default; unit tests
never open a network connection.

Libraries, checked when this design was written: `opentelemetry-sdk` and
`opentelemetry-exporter-otlp-proto-http` 1.46.2, `openinference-semantic-conventions` 0.1.48, and
Phoenix (`arize-phoenix`) 23.2.0. Phoenix's documentation says: `phoenix serve` starts the UI at
`http://127.0.0.1:6006` and accepts OTLP over HTTP at `/v1/traces` (and gRPC on 4317); it stores data
in SQLite under `~/.phoenix/` unless told otherwise; it ingests traces only, not metrics or logs; it
reads OpenInference attributes (`llm.token_count.prompt`, `llm.model_name`, ...) and computes its own
cost from a built-in price table at ingest. The OpenInference attribute names this design uses were
checked in the package: `openinference.span.kind` (`AGENT`, `LLM`, `TOOL`), `llm.model_name`,
`llm.provider`, `llm.prompt_template.version`, `llm.input_messages`, `llm.output_messages`,
`llm.token_count.prompt`, `.completion`, `.total`, `.completion_details.reasoning`,
`.prompt_details.cache_read`, `llm.cost.total`, `tool.name`, `input.value`, `output.value`,
`metadata`.

## Goals / Non-Goals

**Goals:**

- One record of a run feeds all three signals, so the trace, the log lines and the stored run never
  disagree about what happened.
- Every question of the form "how many runs, what did they use and cost, how slow were they, sliced
  by prompt version, provider, model, mission, outcome and date" is answered by `feedgap runs`, offline.
- Any run in the report can be opened in Phoenix by its trace ID, or printed again from the store.
- The agent loop stays readable: tracing and logging code lives outside it.

**Non-Goals:**

- Sampling, trimming or batching spans for hundreds of runs (stage 5 measures first).
- A dashboard. The report is text; Phoenix is the visual tool for single runs.
- Alerts. A check on cost and steps per run that fails CI belongs to stage 6's CI gate.
- A model gateway module. Stage 5 adds one, when retries, rate limits and caching give it real work.
- Changing what the shopper does. This stage only observes it.
- Time to first token. Replies aren't streamed, so only the whole call's duration is known; "a first
  token within 2 minutes" becomes "a model call of at least 2 minutes" (`--min-call-seconds`).
  Measuring it would mean streaming replies, a change to the model client and the agent loop.
  Cache-write tokens are left out too: Groq doesn't report them.

## Decisions

### Three signals from one record

Each signal answers a different debugging question, which is why the problem needs all three:

| Signal | Question it answers | Where it lives |
|---|---|---|
| Trace | What exactly happened in this one run, in what order, with what inputs? | Phoenix |
| Log | What happened, and when, across all runs, including failures to export? | `data/runs/feedgap.log.jsonl` |
| Metric | How many, how much, how slow, sliced by what changed? | run store + `feedgap runs` |

- Chosen: the loop builds the run record as before; spans and log lines are emitted from the same
  step data as it is recorded; metrics are computed from stored records, not counted separately.
- Alternative: OpenTelemetry metrics (counters, histograms) and the OpenTelemetry logs SDK. Rejected
  for now: Phoenix ingests traces only, so these need a collector and Prometheus or Grafana, which
  need containers. Metrics counted at run time also can't be re-sliced by a field nobody thought to
  count, while stored records can.
- Alternative: traces only, using Phoenix's UI for totals. Rejected: Phoenix can't slice by our own
  fields offline, and its totals vanish when its database is cleared.

### Mapping to a production telemetry pipeline

A production setup usually records every model call once, at an LLM gateway, and sends it on to four
places. FeedGap keeps that shape with local stand-ins, so each piece can be swapped later:

| Production piece | Examples | FeedGap's stand-in | When |
|---|---|---|---|
| LLM gateway | LiteLLM proxy, Portkey | The agent loop's one model-call point and the telemetry interface | Stage 3; a gateway module in stage 5 |
| Raw events | ClickHouse, BigQuery, Postgres | SQLite run store | Stage 3 |
| Metrics | Prometheus, Datadog | `feedgap runs`, computed from stored runs | Stage 3 |
| Dashboards and alerts | Grafana, Datadog monitors | Text report; a cost and steps check in CI | Stage 3; the alert in stage 6 |
| Logs | Loki, CloudWatch Logs | JSON lines file | Stage 3 |
| Traces | Langfuse, Jaeger, Datadog APM | Phoenix over OTLP | Stage 3 |

- Chosen: document the mapping in the stage doc and `docs/decisions.md`; build only the stand-ins.
- Alternative: run a gateway service, an OpenTelemetry Collector and Prometheus with Grafana locally.
  Rejected: they need containers on an 8 GB machine, and a single-user tool with one provider gets no
  new answers from them.
- The full production version is written up in stage 13's production doc.

### Phoenix, started with `uvx`

- Chosen: Phoenix runs as its own tool, `uvx --from arize-phoenix phoenix serve`, in an environment
  uv manages separately. FeedGap only sends spans to it.
- Why Phoenix: one Python process with SQLite, which fits the 8 GB machine without containers; free
  and offline; built for LLM traces and, later, evals (stages 6 and 9).
- Alternatives: Langfuse self-hosted (seven containers; its Docker Compose guide asks for 16 GiB of
  memory); Langfuse Cloud (spans leave the machine, needs another key, and its free tier of 50,000
  units a month is about 2,500 runs at about 20 spans each, too few for stage 5); Phoenix as a dev
  dependency (about 85 more packages in the lock file and in CI); Phoenix Cloud.
- Licence: Phoenix is under the Elastic License 2.0, which is source-available rather than open
  source. It allows running Phoenix locally; it forbids offering it as a hosted service. Because it is
  a tool the developer runs, not a library FeedGap imports, this is recorded as a deliberate exception
  to "open-source libraries throughout". FeedGap's spans are plain OTLP, so moving to another viewer
  is a change of endpoint.

### Our own spans, with OpenInference names

- Chosen: the spans are written by FeedGap with the OpenTelemetry SDK, using OpenInference attribute
  names from `openinference-semantic-conventions`, so Phoenix shows tokens, messages and cost.
- Span tree: `shopper_run` (AGENT) → one `model_call` (LLM) per step → one span per tool call (TOOL),
  named after the tool, under the model call that asked for it. A tool call belongs to the reply that
  requested it, so it nests there.
- Model call spans carry the messages sent and the reply as `llm.input_messages` and
  `llm.output_messages` (flattened attributes, as OpenInference defines them), so Phoenix shows the
  conversation. At 8 steps the history stays small.
- The finish reason, run ID, mission ID and outcome go in `metadata`, since OpenInference has no
  standard name for them.
- Alternative: `openinference-instrumentation-langchain`, which patches LangChain to emit spans. Less
  code, but the spans come from library internals, we'd still need our own run span, and the patching
  is one more thing that breaks on upgrades.
- Alternative: OpenTelemetry's GenAI semantic conventions (`gen_ai.usage.input_tokens`, ...). They are
  the vendor-neutral standard, but still marked as in development, and Phoenix reads OpenInference.

### The loop reports to a telemetry interface

- Chosen: `run_shopper` takes a `telemetry` argument following a small `Protocol` with a context
  manager per run, per model call and per tool call. The default does nothing. The OpenTelemetry and
  logging implementation lives in `src/feedgap/telemetry/`, which is the only code that imports
  OpenTelemetry.
- Why: the loop keeps its one-screen shape, and the same events drive spans and log lines, so they
  can't drift apart. Tests can check the loop's events without parsing spans.
- Alternative: OpenTelemetry calls directly in the loop. Fewer files, but the loop would mix three
  concerns and every loop test would need a tracer.

### A tracer always exists; "off" means no exporter

- Chosen: FeedGap always creates an SDK `TracerProvider`, so every run gets a real trace ID that the
  record and the log lines share. `FEEDGAP_TRACING=on` (the default) adds a `BatchSpanProcessor` with
  the OTLP HTTP exporter; `off` adds none. The resource sets `service.name` and
  `openinference.project.name` to `feedgap`, which Phoenix uses as the project.
- Unreachable Phoenix: the exporter has a 5-second timeout and is wrapped so that a failed export
  writes one `trace_export_failed` warning (to the log and the terminal) instead of OpenTelemetry's
  repeated error output, which is silenced. The command flushes spans with a 5-second limit before it
  exits.
- Settings: `FEEDGAP_TRACING` and `FEEDGAP_TRACES_ENDPOINT`, read from the environment and `.env` like
  stage 0's settings, in their own small settings class, so `feedgap config check` and the model
  settings don't change.
- Alternative: no tracer when off. Then a run without Phoenix would have no trace ID, and logs from
  those runs couldn't be matched to anything but the run ID.

### Our own price file

- Chosen: `src/feedgap/pricing/data/prices.json` with `version`, `checked_on`, `source`, `currency`
  (USD) and, per `<provider>:<model-id>`, prices per million input, cached input and output tokens, as
  strings parsed into `Decimal`. Prices for Groq's tool-use models are copied from Groq's models page
  (the pricing page lists none), with the date. Models marked "Contact Sales" are left out, so their
  cost stays empty. No cached-input price is printed; Groq's prompt-caching page gives a 50% discount
  on cached input tokens for the gpt-oss models only, so those get half the input price.
- Cost is computed when the step is recorded, from the price of the run's model, and the run records
  the price file version. Changing prices later doesn't rewrite old costs, the same choice Phoenix
  makes ("pricing at ingest").
- Output tokens are assumed to include reasoning tokens, as in the OpenAI-style usage Groq returns and
  as LangChain reports them (reasoning is a breakdown of output tokens). Groq's documentation doesn't
  say either way: its reasoning page says only that reasoning is "part of the token output". The first
  live run checks that each step's output tokens are at least its reasoning tokens.
- `Decimal`, not `float`: a cost is a sum of many tiny products, and binary floating point would
  print values like 0.00047000000000000004.
- Phoenix shows FeedGap's cost, for consistency between the trace and the report. Phoenix's
  documentation says it computes cost at ingest from its price table, says nothing about cost values
  sent on the span, and says custom prices entered under Settings → Models take precedence over its
  built-in ones. So FeedGap sends `llm.cost.total` anyway, and `feedgap prices` prints each model's
  exact-match name pattern (`^<model-id>$`), provider and prices for those settings. Phoenix's custom
  prices are documented as prompt and completion prices only, so a run with cache reads may still
  differ in Phoenix if it has no cached-input price; the first live run checks this.
- Alternatives: Phoenix's built-in prices only (cost would exist only in Phoenix, so the report
  couldn't show it); LiteLLM's price list (a large dependency, and its prices aren't versioned in our
  repository); computing cost only in the report (old runs would change cost whenever prices change).

### Fingerprints and code version in the record

- Chosen: the record holds the SHA-256 of the prompt text and of the tool descriptions exactly as
  sent (the tools' JSON schemas, with sorted keys), and the code version: FeedGap's package version
  plus, inside a git checkout, the short commit and `+dirty` when there are uncommitted changes.
- Why: a change in the shopper's behaviour has three possible causes (the prompt, the tools, the
  code), and each needs its own marker. The prompt ID relies on a rule (never edit a version); the
  fingerprint checks it. The tool descriptions change in stage 6's planned experiment and have no
  version of their own.
- Alternative: the prompt ID alone. Rejected: an edited file would be invisible.

### Logs as JSON lines through the standard library

- Chosen: Python's `logging`, a `feedgap` logger, and a small formatter that writes one JSON object
  per line with `time` (UTC), `level`, `event`, `run_id`, `trace_id` and the event's fields. The shop
  command attaches a file handler appending to `feedgap.log.jsonl` beside the run store.
- Why JSON lines: each line can be filtered by any field (`grep`, `jq`, or a later collector), and the
  trace ID links an event to its trace. Log lines carry only event fields, never settings, so a key
  can't reach them.
- Alternatives: `structlog` (a new dependency for what a 20-line formatter does); the OpenTelemetry
  logs SDK (needs a collector to read it); plain text lines (can't be sliced).

### Run store in SQLite

- Chosen: Python's built-in `sqlite3`, one file `data/runs/runs.sqlite` (git-ignored), with tables
  `meta` (format version 1), `runs`, `steps` and `tool_calls`. Times are ISO-8601 UTC text, costs
  decimal text, the pick JSON text. A run is saved in one transaction; `run_id` is the primary key,
  so saving twice fails.
- Why: no dependency, one file, and SQL filters for the report. Stage 4 already plans SQLite for the
  merchant database, so it's one technology, not two.
- Alternatives: a JSON Lines file of records (simple, but every report reads everything and nothing
  stops duplicates); DuckDB or SQLAlchemy (new dependencies).
- Stage 5's parallel runs may need SQLite's write-ahead log mode; that is decided there, with
  measurements.

### The report: SQL to select, Python to summarise

- Chosen: SQL selects runs by the filters; a pure function summarises a list of runs into rows, one
  per group. Percentiles use the nearest-rank method (the value at position ⌈p × n⌉ of the sorted
  durations), because SQLite has no percentile function and the method is easy to check by hand.
- `--min-call-seconds` stands in for "time to first token", which isn't recorded (no streaming): for
  a whole-reply call, a slow first token means a slow call.
- Personas and cohorts (stage 5) become one more `--by` field and one more filter.
- Alternatives: pandas (a large dependency); Phoenix's UI (can't slice by our fields offline).

### Shop command flow

- Order: check mission, feed and configuration (stage 2); set up logging and tracing; run; save to
  the store; print the report, the cost and the trace ID; flush spans. A run that can't be saved is
  still printed, then the command exits 1.
- Tests swap in tracing that collects spans in memory, the same way they swap in the scripted model.

## Risks / Trade-offs

- [The OTLP exporter retries for a long time when Phoenix isn't running] → A 5-second export timeout
  and a 5-second flush limit; a test uses an exporter that always fails and checks the run completes
  and one warning appears.
- [OpenTelemetry prints its own errors on failed exports] → Its exporter logger is silenced; FeedGap
  writes one warning of its own.
- [Phoenix uses memory on an 8 GB machine] → It runs only when the developer starts it, and
  `FEEDGAP_TRACING=off` skips it entirely.
- [Phoenix's licence isn't open source] → It stays a tool, not a dependency, and FeedGap's spans are
  plain OTLP. Recorded in `docs/decisions.md`.
- [List prices change] → Each run records the price file version; the file holds the date checked;
  unknown models get an empty cost, never a guess.
- [Phoenix shows its own cost estimate instead of ours] → `feedgap prices` gives the custom prices
  that replace Phoenix's own; the first live run checks that the two costs agree, and the stage doc
  says what to do when cache reads make them differ.
- [The run record grows a field per question] → Fields are added only for questions the report
  answers; stage 5 reviews them with real volumes.
- [`openinference-semantic-conventions` is a 0.x package whose names may change] → The lock file pins
  it, and one test checks the attribute names Phoenix needs.

## Migration Plan

No stored runs exist yet. `RunRecord` and `Step` gain fields, so tests that build records directly are
updated. Turning tracing off (`FEEDGAP_TRACING=off`) restores stage 2's behaviour apart from the store
and the log file.

## Open Questions

- Whether Phoenix's custom prices include a cached-input price, and whether it uses the `llm.cost.*`
  values FeedGap sends. Neither changes what FeedGap records; the first live run answers both and the
  stage doc reports them.
- Whether Groq bills reasoning tokens as output tokens, as assumed above. The first live run checks
  the token counts; the stage doc reports the result.
