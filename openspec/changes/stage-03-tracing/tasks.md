# Tasks

Stop for review at three checkpoints:

1. After group 3: settings, the price file, `feedgap prices`, and cost in the run record.
2. After group 5: traces in Phoenix and JSON logs.
3. After group 9: the run store, `feedgap runs`, the shop command, and the stage docs.

Every file written in this stage explains itself for a reader
new to Python, and each new library states its purpose where it is first used. No test opens a network
connection: tests that need spans collect them in memory.

## 1. Dependencies and settings

- [x] 1.1 Add `opentelemetry-sdk`, `opentelemetry-exporter-otlp-proto-http` and `openinference-semantic-conventions` with `uv add` (approved for this stage), checking their current documentation for `TracerProvider`, `BatchSpanProcessor`, `OTLPSpanExporter`, `InMemorySpanExporter` and the OpenInference attribute names in `design.md`. Verify: `uv sync --locked` succeeds, and the three packages import.
- [x] 1.2 First failing tests: with no settings, tracing is on with endpoint `http://127.0.0.1:6006/v1/traces` and log level `info`; `FEEDGAP_TRACING=off` turns it off; `FEEDGAP_TRACING=maybe` fails naming the setting and `on`, `off`; `FEEDGAP_TRACES_ENDPOINT` replaces the endpoint; `FEEDGAP_LOG_LEVEL=loud` fails naming the allowed levels; values come from `.env` as well as the environment. Implement the telemetry settings. Verify: the tests pass.
- [x] 1.3 Add `data/runs/` to `.gitignore`, and document `FEEDGAP_TRACING`, `FEEDGAP_TRACES_ENDPOINT` and `FEEDGAP_LOG_LEVEL` in `.env.example`. Verify: `git check-ignore data/runs/feedgap.log.jsonl` prints the path.

## 2. Prices and cost

- [x] 2.1 First failing tests, with price files in a temporary folder: a valid file loads with its version, date, source and models; a file with a negative output price for one model and no input price for another fails naming both; a model written without `<provider>:` fails. Implement the price model and loader with `Decimal` prices. Verify: the tests pass.
- [x] 2.2 First failing tests: 1,200 input tokens with 1,000 cache reads and 60 output tokens at $0.50 / $0.25 / $2.00 per million cost exactly $0.00047; with no cached price, cache reads cost the input price; an unpriced model or missing token counts give an empty cost. Implement the cost function. Verify: the tests pass.
- [x] 2.3 Write `src/feedgap/pricing/data/prices.json` from Groq's models page for the Groq tool-use models it prices, with today's date and the page as source, and the 50% cached-input discount from Groq's prompt-caching page for the models it names. First failing test: the shipped file loads and lists at least one `groq:` model. Verify: the test passes, and the file is inside the built wheel.
- [x] 2.4 First failing test, with Typer's test runner: `feedgap prices` prints the price file's version and date, and one line per model with the pattern `^<model-id>$` (with regex characters such as `.` escaped, so it matches only that ID), the provider and the three prices; it makes no network connection. Implement the command. Verify: the test passes.

## 3. Fingerprints, code version and cost in the record

- [x] 3.1 First failing tests: prompt texts that differ by one word have different fingerprints and identical texts equal ones; the tool fingerprint is the same for the same tools and changes when one tool's description changes; the code version is the package version, plus the short commit and `+dirty` from a fake git lookup, and the package version alone when git is unavailable. Implement the fingerprint and code version functions. Verify: the tests pass.
- [x] 3.2 First failing tests: a scripted run with a price gives each step the cost of its tokens and records the price file version; without a price every step's cost is empty; the record holds the prompt and tool fingerprints and the code version. Add the fields to `RunRecord` and `Step`, pass the price into `run_shopper`, and update tests that build records directly. Verify: the tests pass, including all stage 2 tests.

## 4. Traces

- [x] 4.1 First failing tests, with a recording fake: the loop reports run start, each model call with its step, each tool call with its result, and run end with the record, in order; a failed model call is reported with its error; the record's trace ID comes from the telemetry; with the default telemetry a run behaves exactly as in stage 2. Implement the telemetry `Protocol`, the no-op default, and the loop changes. Verify: the tests pass.
- [x] 4.2 First failing tests, with spans collected in memory: a search, read and pick run gives one AGENT span with three LLM children and one TOOL span under each, named after the tools; the record's trace ID is the trace's; the run span has the run ID, mission ID, prompt ID, outcome, request and pick; an error run's span has error status and the error text. Implement the OpenTelemetry telemetry's spans. Verify: the tests pass.
- [x] 4.3 First failing tests: a model call span has the OpenInference token counts (prompt, completion, total, reasoning, cache read), `llm.cost.total`, model name, provider, prompt template version, input and output messages, and the finish reason in its metadata; a reply without reasoning tokens has no reasoning attribute; a tool span has its arguments as input and result as output, and a rejected pick is marked as an error result; the attribute names used equal the `openinference-semantic-conventions` constants. Implement the attributes. Verify: the tests pass.
- [x] 4.4 First failing tests: tracing off adds no exporter and opens no connection; tracing on adds an OTLP HTTP exporter for the configured endpoint and a resource with project name `feedgap`; with an exporter that always fails, a run completes, exactly one warning names the endpoint and says how to start Phoenix, and flushing returns within the 5-second limit. Implement tracing setup and the failure-tolerant exporter. Verify: the tests pass.

## 5. Logs

- [x] 5.1 First failing tests: the formatter writes one JSON object per line with UTC time, level, event, run ID and trace ID and the event's fields; a search, read and pick run logs `run_started`, three `model_call_finished` and three `tool_call_finished`, then `run_finished` with outcome, steps, tokens and cost; a failed model call logs `model_call_failed` at level error; at level `warning` a clean run logs nothing; a configured API key never appears in a line. Implement the formatter, the events (from the same telemetry as the spans) and the file handler setup. Verify: the tests pass.

## 6. Run store

- [x] 6.1 First failing tests, with a store in a temporary folder: a picked run with three steps, costs, reasoning tokens and empty values saves and loads equal, with UTC times and exact decimals; the folder is created when missing; an unknown ID fails naming it; saving the same run twice fails and leaves one copy. Implement the SQLite store. Verify: the tests pass.
- [x] 6.2 First failing tests: a new store records format version 1; a store with a higher version fails to open naming both versions and is left unchanged. Implement the version check. Verify: the tests pass.

## 7. Run report

- [x] 7.1 First failing tests on the summary function: three runs (two picked, one error) give their counts, mean steps, token and cost sums, the number of runs without cost, and nearest-rank median and 95th-percentile call durations checked by hand; no runs give an empty summary. Implement the summary. Verify: the tests pass.
- [x] 7.2 First failing tests over a store with prepared runs: `--by prompt` gives one row per prompt ID; two `--by` fields give two-level rows; `--by day` groups by UTC date; `--outcome error --provider groq --by prompt` and `--since 28d --min-reasoning-tokens 10000 --min-call-seconds 120` count exactly the expected runs; a prompt ID with two fingerprints is warned about. Implement selection and grouping. Verify: the tests pass.
- [x] 7.3 First failing tests, with Typer's test runner: `feedgap runs` prints the totals and exits 0, also for an empty store; `feedgap runs show <id>` prints the steps, pick, cost, trace ID, fingerprints, code version and price version; an unknown ID exits non-zero naming it; neither command calls a model. Implement the commands. Verify: the tests pass.

## 8. Shop command

- [x] 8.1 First failing tests, with the scripted model and spans collected in memory: `feedgap shop` saves the run under its ID, prints its cost and trace ID, appends its events to the log file, and the collected spans belong to the printed trace; with an unwritable store the run is printed and the command exits 1 naming the store; with a failing exporter the run is printed and saved, the exit code is unchanged and one warning names the endpoint. Implement the command changes. Verify: the tests pass, and no test opens a network connection.
- [x] 8.2 Update `README.md`: a "Trace and compare runs" section that starts Phoenix with `uvx --from arize-phoenix phoenix serve`, enters the prices from `feedgap prices` in Phoenix's model settings, runs a mission, opens the trace in Phoenix, and shows `feedgap runs` with `--by` and filters; how to turn tracing off; Phoenix's licence. Verify: the commands that need no model run as written.

## 9. Close the stage

- [x] 9.1 Write `docs/stages/03-tracing.md`: what this stage adds, why the problem needs traces, logs and metrics, the mapping from a production telemetry pipeline (gateway, raw events, metrics, logs, traces, dashboards and alerts) to FeedGap's stand-ins, the span tree and how to read a trace in Phoenix, how cost is computed, the two example questions answered with `feedgap runs`, how to run it with and without a live model, what was left out, and one exercise (for example, `--by finish_reason`). Verify: the steps that need no model run as written.
- [ ] 9.2 Add draft entries to `docs/decisions.md` for this stage's decisions (three signals from one record, Phoenix with `uvx` and its licence exception, our own spans with OpenInference names, the telemetry interface, a tracer that always exists, our own price file and cost at record time, Phoenix showing our cost, fingerprints and code version, JSON logs through the standard library, the SQLite run store, the report's design, the production pipeline mapping, time to first token left out), each with the alternatives considered. Verify: every decision in design.md has an entry.
- [ ] 9.3 Run `uv run ruff format`, `uv run ruff check`, `uv run pyright`, `uv run pytest` and `openspec validate stage-03-tracing --strict`; summarise the stage and suggest the tag `stage-03`. Verify: all checks pass.

## Workflow follow-up

- A live run against Groq with Phoenix happens only when the human asks: state the model and the
  budget (at most 8 model calls of at most 1024 output tokens) first, enter the prices from
  `feedgap prices` in Phoenix, run one mission, open its trace, and check that Phoenix's cost equals
  `feedgap runs show`'s; check that each step's output tokens are at least its reasoning tokens; note
  both results, including any difference from cache reads, in the stage doc.
- The human reviews and pushes at each checkpoint, and checks that CI is green.
- Archive the change once stage 3 is reviewed, before the `stage-03` tag is created.
