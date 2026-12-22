# Proposal

Learning-path stage: **Stage 3, Tracing** (see `docs/ROADMAP.md`).

## Why

Stage 2's shopper prints one run and forgets it. To debug an LLM application you need to answer
questions across many runs, such as "how much did error runs cost per prompt version, for one
provider?" or "how many runs in the last 28 days used over 10,000 reasoning tokens and had a model
call slower than 2 minutes?", and then open any one of those runs and see every step. That needs all
three signals: traces (one run, step by step), logs (timestamped events, linked to the trace) and
metrics (numbers summed and sliced across runs), plus a cost for every call. Stage 5 runs hundreds of
shoppers at once, so the signals have to exist before then.

## What Changes

- **Traces:** every shopper run becomes one OpenTelemetry trace: a span for the run, one for each
  model call and one for each tool call, with OpenInference attributes (model, provider, prompt
  version, tokens including reasoning and cache reads, cost, messages, tool arguments and results).
  Spans are sent over OTLP to a local Phoenix server, which FeedGap doesn't install: you start it with
  `uvx`. Tracing can be turned off, and a run never fails because Phoenix isn't running.
- **Cost per call:** a versioned price file (list prices per million input, cached input and output
  tokens, with the date they were checked). Each step records its cost, computed from its tokens; a
  model with no price has an empty cost, never a guessed one. Phoenix shows the same cost:
  `feedgap prices` prints the prices to enter in Phoenix, whose custom prices replace its own.
- **Prompt versions you can trust:** each run records, beside the prompt ID, a fingerprint of the
  prompt text and of the tool descriptions the model saw, and the code version. A prompt ID that ever
  appears with two fingerprints is reported.
- **Logs:** structured JSON lines for each run event (run started, model call finished or failed,
  tool call finished, run finished, trace export failed), each carrying the run ID and trace ID.
- **A run store:** every `feedgap shop` run is saved to a local SQLite file, so runs outlive the
  terminal.
- **A run report:** `feedgap runs` counts runs, outcomes, steps, tokens, cost and model call latency
  across stored runs, grouped by prompt version, provider, model, mission, outcome or day, and
  filtered by time window, outcome, reasoning tokens and call latency. `feedgap runs show <run-id>`
  prints one stored run.
- **The shop command** saves the run, prints its trace ID and cost, and sends its spans before it
  exits.

Out of scope for this stage:

- Personas and cohorts (stage 5 adds the persona to every span and to the report).
- Evals, annotations and datasets in Phoenix (stage 6).
- OpenTelemetry metrics and logs exporters, collectors, Prometheus or Grafana: nothing on the
  development machine would read them without containers. The run store and report are the metrics.
- Time to first token: the loop doesn't stream replies.
- Installing Phoenix as a project dependency, Phoenix Cloud, and Langfuse.
- Deleting or expiring stored runs, and more than one merchant.

## Capabilities

### New Capabilities

- `tracing`: turning a shopper run into an OpenTelemetry trace with OpenInference attributes, sending
  it to Phoenix over OTLP, and the setting that turns it off.
- `model-pricing`: the versioned price file and the cost of a model call from its tokens.
- `run-logs`: structured JSON log lines for run events, linked to the run and its trace.
- `run-store`: saving run records to a local SQLite file and reading them back.
- `run-report`: the `feedgap runs` report and `feedgap runs show`.

### Modified Capabilities

- `shopper-agent`: the run record gains the trace ID, the prompt and tool fingerprints, the code
  version and the price file version; the step record gains the cost; the shop command saves the run,
  prints its trace ID and cost, and sends its spans.

## Impact

- New code: `src/feedgap/telemetry/` (tracing setup, spans, logs), `src/feedgap/pricing/` (price file
  and cost), `src/feedgap/runs/` (store and report), changes to the agent loop and the shop command,
  and tests for each.
- New dependencies, approved for this stage: `opentelemetry-sdk` (spans and their export),
  `opentelemetry-exporter-otlp-proto-http` (sends spans to Phoenix over HTTP) and
  `openinference-semantic-conventions` (the attribute names Phoenix reads). The run store uses Python's
  built-in `sqlite3`.
- Phoenix (`arize-phoenix`, Elastic License 2.0) is a tool you run, not a dependency; its licence is
  recorded as a deliberate exception to "open-source libraries throughout".
- A new git-ignored folder, `data/runs/`, holds the run store and the log file.
- Unit tests never call a model and never open a network connection, including to Phoenix: they
  collect spans in memory.
