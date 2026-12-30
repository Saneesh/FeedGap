# Decisions

One entry per real decision: what was chosen, what else was considered, and why. Entries marked
**draft** were written during implementation and are waiting to be rewritten by the project owner.

## Stage 0: Setup

### Python 3.13 (draft)

- **Chosen:** Python 3.13, pinned in `.python-version` and installed by uv.
- **Considered:** 3.12, which works but gains nothing; 3.14, which LangGraph 1.3.3 doesn't list as
  supported yet.
- **Why:** the newest version every library planned for later stages supports.

### uv with a `src/` layout (draft)

- **Chosen:** uv for Python, dependencies and the lock file; code in `src/feedgap/`.
- **Considered:** Poetry; pip with a virtual environment.
- **Why:** one fast tool with a lock file. The `src/` layout makes tests run against the installed
  package, so packaging mistakes show up early.

### Model reference as `<provider>:<model-id>` (draft)

- **Chosen:** one string per setting, such as `groq:some-model`. The model ID may itself contain
  colons; only the first colon splits. Provider names are case-sensitive.
- **Considered:** separate provider and model settings for every role.
- **Why:** half as many settings, no half-configured roles, and the same form LangChain's model loader
  uses from stage 2.

### Settings from environment variables and `.env` (draft)

- **Chosen:** pydantic-settings, with the environment overriding `.env`. Provider keys use each
  provider's standard name, such as `GROQ_API_KEY`. An empty value counts as not set. Setting names are
  case-insensitive.
- **Considered:** a YAML or TOML file; environment variables only.
- **Why:** keys must come from the environment anyway, and `.env` is the easiest place for a learner to
  edit. Standard key names mean each key is set once for FeedGap and the provider libraries alike.
- **Detail:** pydantic-settings silently ignores names it doesn't know, so a typo such as
  `FEEDGAP_MODEL_CRITC` would vanish. FeedGap scans every `FEEDGAP_MODEL_*` name itself, reading the
  `.env` file with python-dotenv, and rejects unknown roles.

### Validation that reports every problem at once (draft)

- **Chosen:** small pure functions that each return a new immutable value, and one `ConfigError`
  carrying a list of problems.
- **Considered:** pydantic validators on the settings class, which stop at the first failing field.
- **Why:** a learner fixes everything in one pass, and each rule can be tested on its own.

### Keys never appear in output (draft)

- **Chosen:** keys are held as `SecretStr`, and every configuration error is scrubbed of all
  configured key values before it is raised.
- **Considered:** relying on `SecretStr` alone.
- **Why:** a test found that a key pasted into a model setting by mistake was echoed back in the "must
  have the form" error. `SecretStr` only protects the key where it is stored.

### Typer for the command line (draft)

- **Chosen:** Typer, with `feedgap config check` as the first command.
- **Considered:** argparse, which needs no dependency but is verbose for nested commands; Click, which
  Typer is built on.
- **Why:** commands are declared with type hints, and later stages add commands beside this one.

### CI with actions pinned to commit SHAs (draft)

- **Chosen:** GitHub Actions running format check, lint, type check and tests, with no secrets.
  `actions/checkout` and `astral-sh/setup-uv` are pinned to the commit of a release, with the version in
  a comment.
- **Considered:** version tags such as `@v7`.
- **Why:** a tag can be moved to different code; a commit SHA can't. The tests never call a real
  model, so CI needs no keys.

### Ruff ignores OpenSpec's generated files (draft)

- **Chosen:** exclude `.agents/` and `.claude/` from ruff.
- **Why:** ruff 0.17 also formats code blocks inside Markdown, and those files belong to OpenSpec.
  Our own docs and specs are still checked.

## Stage 1: Data

### A synthetic catalog with an answer key (draft)

- **Chosen:** a seeded generator that builds clean products, plants at most one known problem in about
  two thirds of them, and writes an answer key while it plants.
- **Considered:** hand-written fixtures, which are too few and easy to overfit; Amazon Berkeley Objects
  listings labelled by hand, which are realistic but slow to label and never certain.
- **Why:** every later stage needs exact ground truth to be measured against. Planting the problems
  ourselves makes the answer key right by construction. ABO comes in stage 8 as a realism check.

### Category packs as JSON data files (draft)

- **Chosen:** one JSON file per category in `src/feedgap/packs/data/`, validated with pydantic into
  frozen models. Each field has a name, kind, unit, plausible range and text labels. A pack also has a
  `description`, because JSON has no comments, and its category must match its file name.
- **Considered:** Python constants; YAML files.
- **Why:** adding a category should mean adding a file, not code. YAML would be a new dependency and a
  second format, which stage 0 chose to avoid.

### Our own unit table (draft)

- **Chosen:** a table of ten units in six kinds, with exact `Decimal` factors. Counts use the unit
  `pcs`, so an empty unit is always an error in the gap scan.
- **Considered:** Pint.
- **Why:** Pint is complete but heavy for ten units. Exact decimals mean 600 mm is exactly 60 cm.

### An immutable product format (draft)

- **Chosen:** frozen pydantic `Product` and `Attribute` models. Attributes sit in a read-only mapping,
  and `with_attribute` returns a new product. `merchant_id` defaults to `demo`.
- **Considered:** frozen dataclasses with hand-written validation.
- **Why:** pydantic is already a dependency and gives field-level errors for free. A frozen model alone
  still lets a dict field change in place, so the mapping is read-only too.

### JSON Lines feeds (draft)

- **Chosen:** one product per line, sorted by ID, with keys in a fixed order and numbers written as
  exact decimal strings. Import gathers every bad line, duplicate ID and unknown category into one
  error. Unknown keys on a product are rejected.
- **Considered:** CSV, which is closer to what merchants upload but flattens bullet points and images;
  both formats; ignoring unknown keys.
- **Why:** the same catalog always gives the same file, which keeps tests and diffs exact. Rejecting
  unknown keys catches typos; a real merchant importer may need to relax this.

### Plan the listing, then render it (draft)

- **Chosen:** each product is first a draft (true values, feed attributes, and which source states
  which field). Planting changes the draft; rendering turns it into listing text. Titles contain no
  digits.
- **Considered:** generating text first and editing it to plant problems.
- **Why:** the text can never disagree with the plan, and a stated value is never confused with a
  model number.

### Planting rules (draft)

- **Chosen:** a third of products stay clean. The rest get one problem each, rotating through the five
  kinds. `wrong_unit` problems state the true value only in the image. A conflict's wrong value is
  about 10% away (at least one step, never below 3%) and stays inside the plausible range.
  `missing_text` for width or depth always uses the compact `W600×D650mm` form.
- **Considered:** several problems per product; stating the true value in the text for `wrong_unit`;
  a fixed 10% for conflicts.
- **Why:** one problem per product keeps each finding traceable to one answer-key entry. True text for
  `wrong_unit` would also raise a conflict, two findings for one problem. A fixed 10% didn't fit narrow
  ranges, such as a dishwasher's 80-90 cm height, or steps larger than 10%, such as 200 rpm.

### Answer key format (draft)

- **Chosen:** `answer_key.json` with `format_version` 1, the seed, the count, and one entry per problem:
  true value, value as written in the feed, the sources that state the truth, and both stated values
  for conflicts. Reading refuses other versions and unknown problem kinds.
- **Considered:** no key file, with tests re-deriving the planted problems.
- **Why:** later stages need the key as a file anyway. The version lets them refuse an old key
  instead of misreading it.

### Spec images with Pillow (draft)

- **Chosen:** Pillow renders a plain spec-sheet PNG per product with its built-in Aileron font.
  Fields planted as `missing_nowhere` are left out. Tests check the inputs and the size, not the
  pixels.
- **Considered:** SVG files, which need no dependency; rendering images in stage 8.
- **Why:** facts hidden in images are the core of the problem, and the catalog shouldn't change
  between stages. Vision models expect raster images.

### Gap scan and conflict check as two passes (draft)

- **Chosen:** the gap scan judges each attribute (missing, then unit, then range, one gap per field).
  The conflict check compares values across the title, bullets, description and attribute, ignoring
  attributes the gap scan flags. Values more than 1% apart conflict.
- **Considered:** one combined pass.
- **Why:** "the feed field is bad" and "the listing contradicts itself" lead to different actions
  later: the loss classifier in stage 5 separates data loss from conflict.

### Only labelled values count in listing text (draft)

- **Chosen:** a value counts when it follows a field label (`Height: 85 cm`), or appears as compact
  dimensions (`W600×D650mm`) or a labelled triple. A number without a label is ignored.
- **Considered:** guessing the field from the unit or the size of the number.
- **Why:** guessing would make the scan wrong in ways the answer key can't explain. Working out which
  field a bare "86 cm" belongs to is the Fixer's job in stage 7.

### Measuring the scan against the answer key (draft)

- **Chosen:** each planted kind maps to the finding it should cause, and the scan's findings are
  compared as sets of (product, field, kind): found, missed and found in addition. `feedgap scan
  --answer-key` prints the table.
- **Considered:** checking the scan only with unit tests.
- **Why:** this is FeedGap's first measurement of code against a golden set. Stage 6 grows it into
  evals.

### Command layout (draft)

- **Chosen:** `feedgap data generate` as a Typer sub-command beside `config`, and `feedgap scan FEED`
  at the top level. Both are thin wrappers over pure functions. `scan` exits 0 whenever the feed
  imports, whatever it finds.
- **Considered:** `feedgap data scan`; making `scan` exit non-zero when it finds gaps.
- **Why:** scanning is something a merchant does to any feed, not only generated data. Findings are the
  expected result of a scan, not a failure, so a script can tell "the feed is broken" (exit 1) from
  "the feed has problems" (exit 0).

## Stage 2: First agent

### The first agent is a shopper (draft)

- **Chosen:** one AI shopper that reads a customer's request, searches the feed with tools and submits
  a pick.
- **Considered:** the Fixer first.
- **Why:** every later measurement (the swarm, evals, the proof) runs through shoppers. The Fixer needs
  evidence quoting and a Critic to be trustworthy, and without shoppers nothing shows that a fix
  matters.

### Our own loop over LangChain chat models (draft)

- **Chosen:** a plain Python loop, about one screen long, over langchain-core's `BaseChatModel`,
  `bind_tools`, `AIMessage` and `ToolMessage`.
- **Considered:** LangChain 1.x's `create_agent`, which is less code but hides the loop and adds the
  `langchain` package; a LangGraph `StateGraph` now.
- **Why:** the loop is this stage's concept. Written by hand, the step limit, the reminder and the
  rejected pick are each visible and testable. Stage 5 compares it with a LangGraph workflow.

### langchain-core and langchain-groq, with our own client factory (draft)

- **Chosen:** `chat_model_for(role, settings)` builds a `ChatGroq` client from stage 0's resolved
  model and key: temperature 0, a 60-second timeout, 2 client retries, at most 1024 output tokens.
  Other providers fail with a message naming the package to add.
- **Considered:** `init_chat_model` from the `langchain` package (not approved for this stage); all
  four provider packages now; the Groq SDK directly.
- **Why:** two small dependencies, no code for providers nobody has configured, and a loop that isn't
  tied to one provider's message format. Temperature 0 makes runs repeat as far as the provider
  allows; the token cap bounds the cost of a call.

### The final answer is a tool call (draft)

- **Chosen:** a `submit_pick` tool whose arguments are the pick, defined as a pydantic model. An
  invalid pick, or one naming a product outside the feed or the mission's category, goes back to the
  model as an error result.
- **Considered:** `with_structured_output` after the loop; asking for JSON in the reply text.
- **Why:** the model can correct a bad answer inside the same loop, and models break tool arguments
  less often than free-text JSON.

### What the tools show and hide (draft)

- **Chosen:** `list_fields`, `search_products` (attribute filters only, in the pack's unit),
  `get_product` (title, bullet points, description and attributes; images only counted, "not
  viewable") and `submit_pick`. A search silently leaves out every product whose filtered attribute
  the gap scan would flag. Results, including errors, are JSON text.
- **Considered:** letting search match description text; telling the shopper how many products were
  left out.
- **Why:** this is the mechanism of a data loss. Matching text would hide exactly the problem FeedGap
  measures, and reporting left-out products would be kinder than real feeds are. Keyword search comes
  in stage 4 as a measured change. Errors as results let a bad call teach the model instead of ending
  the run.

### Keep "searches structured attributes only" in the search tool's description (draft)

- **Chosen:** keep the sentence "It searches structured attributes only, not titles or descriptions."
  in `search_products`' description, and test its effect in stage 6.
- **Considered:** leaving the limit unstated, for a more naive shopper.
- **Why:** it is true, and a tool description should not hide how the tool works. The risk is that it
  nudges a strong model to read every product and work around a gap, so a gap costs less in the
  simulation. Stage 6 runs the same missions with and without it and compares how often a product with
  a gap is still picked and how many runs reach the step limit. Changing a tool description is treated
  like a prompt change: a new version and an eval run.

### One step is one model call; four outcomes (draft)

- **Chosen:** `max_steps` defaults to 8. A step is one model call and the tool calls it asks for. A
  reply with no tool call gets a reminder and counts as a step. Outcomes: `picked`, `no_pick`,
  `step_limit`, `error`. A failed model call ends the run `error` and keeps its steps.
- **Considered:** counting tool calls instead of model calls.
- **Why:** model calls cost time, tokens and rate limit, so they are what the limit should bound. Every
  way a run can stop has a name, so stage 5 can count them.

### Prompts in versioned files (draft)

- **Chosen:** `src/feedgap/prompts/<name>/v<n>.md`, whose first line repeats the ID (`prompt:
  shopper/v1`), checked by the loader. A new prompt is a new file; old versions never change. Each run
  records the prompt ID.
- **Considered:** prompts as Python strings; a prompt registry service.
- **Why:** a recorded prompt ID always means the same text, and the repeated ID catches a file copied
  to a new version without updating it.

### Missions as data (draft)

- **Chosen:** `src/feedgap/shop/data/missions.json`, two missions per category. Each requirement has
  the shape of a search filter and is validated against the pack. The model sees only the request
  text.
- **Considered:** missions generated from the catalog.
- **Why:** six hand-written missions are enough to build and test one shopper, and each was checked to
  match at least one product. The structured requirements let us check a pick now and classify losses
  in stage 5, which generates missions for coverage.

### The run record (draft)

- **Chosen:** frozen dataclasses `RunRecord` (run ID, mission, provider, model, prompt ID, start time,
  outcome, pick, error, steps) and `Step` (reply ID, start time, duration, finish reason, tool calls
  and results, input, output, reasoning and cache-read tokens). A count the provider doesn't report is
  `None`, not 0. Start times are UTC wall-clock; durations come from a monotonic timer; both are
  passed into the loop so tests get exact values.
- **Considered:** adding timing and tokens in stage 3 with tracing; recording time to first token.
- **Why:** the project owner wants to debug runs by slicing on prompt version, provider, outcome, date,
  tokens and latency. Recording the fields from the first run means stage 3's traces carry them
  without changing the loop twice. There is no time to first token because the loop doesn't stream,
  and for a batch simulation the whole call's duration is what matters.
- **Limitation:** langchain-groq 1.2.1 doesn't pass on Groq's own response ID (`chatcmpl-...`), so a
  step's reply ID is LangChain's per-call ID: unique, but not searchable in Groq's console. Getting
  Groq's ID would mean overriding ChatGroq's private methods.

### A scripted fake model for tests (draft)

- **Chosen:** `ScriptedChatModel`, a test helper on langchain-core's `BaseChatModel` that returns
  prepared replies (or raises prepared errors) in order, records every list of messages it receives,
  and returns itself from `bind_tools`. The command test swaps it in for the real client.
- **Considered:** langchain-core's own fake chat models, which don't support `bind_tools`; recorded
  provider responses.
- **Why:** every reply in these tests is written by the test, so no test calls a real model or opens a
  network connection. Recorded responses become useful for evals in stage 6.

### `feedgap shop` exits 1 only when a model call fails (draft)

- **Chosen:** the command checks the mission, the feed and the configuration before building a client,
  and exits 1 if any is invalid. After a run it exits 0 for `picked`, `no_pick` and `step_limit`, and
  1 for `error`.
- **Considered:** exiting 0 for every finished run; exiting non-zero for anything but `picked`.
- **Why:** a shopper that finds nothing has still answered, as a scan that finds gaps has (stage 1).
  Only a failed model call is a failed command, and a script needs to tell the two apart.

### Comments for readers new to Python (draft)

- **Chosen:** code in this stage explains why it does what it does, the purpose of each library and
  agent tool where it is first used, and Python features a newcomer won't infer (decorators, frozen
  dataclasses, `NoReturn`, pydantic validators). It doesn't explain Python basics.
- **Considered:** docstrings only, as in stages 0 and 1; comments on every line.
- **Why:** the repository is a learning path for a reader new to Python. The first, heavier comments
  were found to bury the useful ones, so they were trimmed. Adding comments to stages 0 and 1 is a
  separate change.

## Stage 3: Tracing

### Three signals from one record (draft)

- **Chosen:** traces, logs and metrics all come from the run record. The loop reports each event once;
  the same event becomes a span and a log line, the finished record is stored, and metrics are
  computed from stored records by `feedgap runs`.
- **Considered:** the OpenTelemetry metrics and logs SDKs; traces only, with Phoenix's UI for totals.
- **Why:** each signal answers a different question (one run in detail, events across runs, totals
  sliced by what changed), and one source means they can't disagree. The OpenTelemetry metrics and
  logs SDKs need a collector and Prometheus, so containers; Phoenix ingests traces only. Metrics
  counted at run time can't be re-sliced by a field nobody thought to count, while stored records can.
  Phoenix's totals can't be sliced by FeedGap's own fields, and vanish when its database is cleared.

### Local stand-ins for a production telemetry pipeline (draft)

- **Chosen:** keep the production shape (record every model call once, send it to raw events,
  metrics, logs and traces) with local stand-ins: the loop's one model-call point and telemetry
  interface for the gateway, SQLite for raw events, `feedgap runs` for metrics and the dashboard, a
  JSON lines file for logs, and Phoenix for traces. Document the mapping in the stage doc; build a
  gateway module in stage 5 and a cost and steps alert in stage 6; describe the full version,
  including many merchants, in stage 13's production doc.
- **Considered:** running a gateway service (LiteLLM proxy or Portkey), an OpenTelemetry Collector,
  and Prometheus with Grafana locally.
- **Why:** they need containers on an 8 GB machine, and a single-user tool on one provider gets no new
  answers from them. Each stand-in can be swapped for its production piece: traces are plain OTLP,
  and the stored record is the row a warehouse table would hold.

### Phoenix, started with `uvx`, as a licence exception (draft)

- **Chosen:** Arize Phoenix as the trace viewer, run as its own tool with
  `uvx --from arize-phoenix phoenix serve`. FeedGap only sends it spans.
- **Considered:** Langfuse self-hosted (seven containers; its guide asks for 16 GiB of memory);
  Langfuse Cloud (spans leave the machine, another key, and its free tier is too small for stage 5);
  Phoenix as a dev dependency (about 85 more packages in the lock file and CI); Phoenix Cloud.
- **Why:** one Python process with SQLite, free and offline, built for LLM traces and later for evals.
- **Licence:** Phoenix is under the Elastic License 2.0, source-available rather than open source. It
  allows running Phoenix locally and forbids offering it as a hosted service. Because it is a tool the
  developer runs, not a library FeedGap imports, it is a deliberate exception to "open-source
  libraries throughout". FeedGap's spans are plain OTLP, so another viewer is a change of endpoint.

### Our own spans, with OpenInference names (draft)

- **Chosen:** FeedGap writes its spans with the OpenTelemetry SDK, using the attribute names from
  `openinference-semantic-conventions`: `shopper_run` (AGENT), one `model_call` (LLM) per step, and one
  span per tool call (TOOL) under the model call that asked for it. Fields with no standard name (run
  ID, mission, outcome, finish reason) go in `metadata`.
- **Considered:** `openinference-instrumentation-langchain`, which patches LangChain to emit spans;
  OpenTelemetry's GenAI conventions (`gen_ai.*`).
- **Why:** the patching library's spans come from library internals, we'd still need our own run span,
  and the patching breaks on upgrades. The GenAI conventions are the vendor-neutral standard but still
  marked as in development, and Phoenix reads OpenInference. A test checks the names against the
  package's constants, since it is a 0.x package.

### The loop reports to a telemetry interface (draft)

- **Chosen:** `run_shopper` takes a `telemetry` argument following a small `Protocol`, with a context
  manager per run, per model call and per tool call. The default does nothing. Only
  `src/feedgap/telemetry/` imports OpenTelemetry.
- **Considered:** OpenTelemetry calls directly in the loop.
- **Why:** the loop keeps its one-screen shape, one set of events drives spans and log lines, and loop
  tests check events with a recording fake instead of parsing spans.

### A tracer always exists; "off" means no exporter (draft)

- **Chosen:** FeedGap always creates a tracer provider, so every run has a trace ID that its record and
  log lines share. `FEEDGAP_TRACING=on`, the default, adds the OTLP exporter; `off` adds none. A failed
  export gives one warning naming the endpoint and how to start Phoenix; OpenTelemetry's own repeated
  errors are silenced; each export gives up after 5 seconds and the command waits at most 5 seconds for
  the last spans.
- **Considered:** no tracer when tracing is off.
- **Why:** without a tracer a run would have no trace ID, so its log lines could be matched only by run
  ID. Phoenix not running must never fail or slow a run.
- **Detail:** OpenTelemetry's batch processor ignores the time limit on flushing and has none on
  shutdown, so the shutdown runs on a background thread that the command waits for at most 5 seconds.

### Our own price file, with cost fixed at record time (draft)

- **Chosen:** `src/feedgap/pricing/data/prices.json`, with a version, the date checked and the source,
  and prices per million tokens as `Decimal`. Prices are Groq's models page's for its tool-use models;
  "Contact Sales" models are left out, so their cost stays empty. Cached input costs half the input
  price for the gpt-oss models, from Groq's prompt-caching page. Cost is computed when the step is
  recorded, and the run keeps the price file version.
- **Considered:** Phoenix's built-in prices only; LiteLLM's price list; computing cost only in the
  report.
- **Why:** the report needs cost too, LiteLLM is a large dependency whose prices aren't versioned in
  this repository, and computing cost later would change old runs' costs whenever prices changed.
  `Decimal`, because floating point turns sums of tiny prices into values like 0.00047000000000000004.
- **Assumption:** output tokens include reasoning tokens. Groq's documentation doesn't say; the first
  live run checks that each step's output tokens are at least its reasoning tokens.

### Phoenix shows FeedGap's cost (draft)

- **Chosen:** FeedGap sends `llm.cost.total` on each model call span, and `feedgap prices` prints each
  model's exact-match name pattern (`^<model-id>$`), provider and prices to enter as custom prices in
  Phoenix, which take precedence over its built-in prices.
- **Considered:** letting Phoenix show its own estimate.
- **Why:** the trace and the report should show one cost. Phoenix's custom prices cover prompt and
  completion tokens only, so a run with cache reads may still differ; the first live run checks this.

### Fingerprints and code version in the record (draft)

- **Chosen:** each run records the SHA-256 of its prompt text and of its tool descriptions as sent
  (their JSON schemas with sorted keys), and the code version: the package version plus, in a git
  checkout, the short commit and `+dirty`.
- **Considered:** the prompt ID alone.
- **Why:** a change in behaviour has three causes, the prompt, the tools and the code, and each needs
  its own marker. The prompt ID relies on a rule (never edit a version); the fingerprint checks it, and
  the report warns when one prompt ID has two texts. The tool descriptions have no version of their own.

### Logs as JSON lines through the standard library (draft)

- **Chosen:** Python's `logging` with a `feedgap` logger and a small formatter writing one JSON object
  per line (UTC time, level, event, run ID, trace ID and the event's fields), appended to
  `feedgap.log.jsonl` beside the run store.
- **Considered:** `structlog`; the OpenTelemetry logs SDK; plain text lines.
- **Why:** each line can be filtered by any field with `grep` or `jq`, or read by a collector later,
  and the trace ID links it to its trace. `structlog` is a dependency for what a short formatter does;
  the logs SDK needs a collector; plain text can't be sliced. Lines carry event fields only, never
  settings, so a key can't reach them.

### Run store in SQLite (draft)

- **Chosen:** Python's built-in `sqlite3`, one file `data/runs/runs.sqlite`, with tables `meta`,
  `runs`, `steps` and `tool_calls`. A run is saved in one transaction, saving the same run ID twice
  fails, and the file records format version 1; a FeedGap that finds another version refuses the file
  without changing it. Times are stored as UTC text, always with microseconds, so text order is time
  order; costs as decimal text.
- **Considered:** a JSON Lines file of records; DuckDB; SQLAlchemy.
- **Why:** no dependency, one file, and SQL for the report's filters. Stage 4 plans SQLite for the
  merchant database anyway. A JSON Lines file makes every report read everything and can't stop
  duplicates; DuckDB and SQLAlchemy are new dependencies.

### The report: SQL to select, Python to summarise (draft)

- **Chosen:** SQL selects runs by the filters; a pure function summarises each group. `--by` takes up
  to two fields. Percentiles use the nearest-rank method, the value at position ⌈p × n⌉ of the sorted
  call durations, computed in `Decimal` so float rounding can't move the position.
- **Considered:** pandas; Phoenix's UI.
- **Why:** pandas is a large dependency for a few sums; Phoenix can't slice by FeedGap's fields
  offline. SQLite has no percentile function, and a nearest-rank percentile is always a real call's
  duration, so it can be checked by hand. Personas (stage 5) become one more `--by` field.

### `feedgap shop`: run, save, then print (draft)

- **Chosen:** check the mission, feed and every setting first; set up logging and tracing; run; save
  the run; print it with its cost and trace ID; send the last spans. A run that can't be saved is still
  printed, and the command then exits 1 naming the store.
- **Considered:** opening the store before the run, so a bad store path fails before any model call.
- **Why:** a run that has already been paid for should never be lost from the screen. Opening the
  store early would catch only some failures (a full disk still fails at save), so the save is checked
  where it happens.

### Time to first token left out (draft)

- **Chosen:** no time-to-first-token measure. `--min-call-seconds` (a model call at least that long)
  stands in for "a first token within 2 minutes". Cache-write tokens are left out too.
- **Considered:** streaming replies to time the first token.
- **Why:** replies aren't streamed, so only the whole call's duration is known; measuring the first
  token would change the model client and the loop. For a whole-reply call, a slow first token means a
  slow call. Groq doesn't report cache writes.

## Stage 4: Retrieval

### SQLite in memory as the product index (draft)

- **Chosen:** each `FeedView.of(...)` builds an in-memory SQLite database with `products`,
  `attribute_values` and an FTS5 `listing_text` table. `search_products` becomes one `SELECT` with one
  `EXISTS` per filter, ordered by product ID.
- **Considered:** keeping the Python loop with a separate text index; SQLite on disk; DuckDB,
  Elasticsearch or OpenSearch.
- **Why:** one engine for filters and text keeps both searches over the same data, so a difference
  in what they find comes from the method. A file on disk would need rules to keep it in step with
  the feed, and 60 products rebuild in milliseconds. DuckDB is a new dependency, and the search
  engines are servers.

### Normalised values, with NULL for rejected ones (draft)

- **Chosen:** each attribute is stored once as a REAL in the pack's unit, or NULL when the gap scan
  rejects it. An equivalence test over every mission and a grid of filters proves the SQL search
  equals the stage 2 search.
- **Considered:** decimals as text compared in Python; scaled integers.
- **Why:** `NULL <= 45` is never true, so the stage 2 rule (filters see only accepted values) holds
  by construction. Text loses the point of SQL filters; integers need a scale for every unit, and
  REAL is enough at this precision, as the equivalence test checks.

### FTS5 with stemming, BM25 and word-only queries (draft)

- **Chosen:** `porter unicode61` tokenizing, `bm25()` ranking, and a query reduced to its words
  (`\w+`), each quoted and joined with OR.
- **Considered:** `LIKE '%word%'`; the `rank-bm25` package; joining words with AND.
- **Why:** FTS5 ships with Python's SQLite. `LIKE` has no ranking or stemming, `rank-bm25` is a
  dependency for what FTS5 already does, and AND hides a good listing that lacks one word. Quoting
  each word keeps FTS5's query syntax out of the shopper's text.

### fastembed as an optional local embedder (draft)

- **Chosen:** an `Embedder` protocol with plain-tuple vectors; `FastEmbedder` imports fastembed
  inside its constructor; `BAAI/bge-small-en-v1.5`, off by default, behind the `embeddings` extra.
- **Considered:** sentence-transformers; a hosted embedding API; no embeddings.
- **Why:** fastembed runs ONNX models with no PyTorch, which matters on 8 GB. A hosted API needs a
  second paid key. Without embeddings, hybrid search has nothing to combine. The protocol keeps numpy
  out of the rest of FeedGap and lets tests use a fake.

### Reciprocal rank fusion with k = 60 (draft)

- **Chosen:** hybrid ranking scores each product Σ 1 / (60 + rank) over the keyword and embedding
  rankings, ties by ID.
- **Considered:** a weighted sum of min-max normalised scores; keyword retrieval reranked by
  embeddings.
- **Why:** BM25 and cosine aren't on one scale, and RRF uses only ranks, so it needs no tuning. It's
  the default hybrid method in Elasticsearch, OpenSearch and Azure AI Search. Reranking keyword
  results can never surface a product that shares no word with the query.

### Optional cross-encoder reranking of the top 20 (draft)

- **Chosen:** a `Reranker` protocol; `FastReranker` with fastembed's `TextCrossEncoder` and
  `Xenova/ms-marco-MiniLM-L-6-v2`, off by default; the top 20 of either text ranking are rescored and
  the rest follow.
- **Considered:** an LLM as reranker; `BAAI/bge-reranker-base`; `jina-reranker-v2`; reranking the
  whole category.
- **Why:** an LLM costs a paid call per search and isn't reproducible; the bge reranker is about 1 GB;
  jina's licence is non-commercial. 20 is the usual "retrieve many, rerank few" cut. The stage's run
  showed that with 20 products per category, the reranker sees each whole category anyway, so the
  first stage stops mattering on this catalog.

### A separate `search_text` tool (draft)

- **Chosen:** a fifth tool, `search_text(query, category?, limit)`, returning the method and the
  ranked products without scores; `search_products` unchanged.
- **Considered:** an optional `query` argument on `search_products`; not exposing text search yet.
- **Why:** a trace then shows which search the shopper chose and when, a stage 5 question. Scores
  mean nothing to the model and invite false precision.

### `shopper/v2` as the default, with the same tools for every prompt (draft)

- **Chosen:** `shopper/v2` adds `search_text` and one instruction to use it when filters find few
  products. It is the default; `feedgap shop --prompt` loads any version, and every version gets all
  five tools.
- **Considered:** editing v1 in place; giving v1 only four tools.
- **Why:** a prompt ID must always mean one text. With the same tools, a v1 against v2 comparison
  changes one thing and shares one tool fingerprint. The eval run is proposed, not yet run.

### Ground truth from true values, and recall on hidden facts (draft)

- **Chosen:** a field's true value is the answer key's where the key lists a problem, the feed's
  elsewhere. A product is relevant when its true values meet every requirement (binary relevance). A
  relevant product has a hidden fact when the key lists a problem on a required field and the feed's
  value isn't the true one. 30 queries, written before any result was seen.
- **Considered:** relevance from the feed as it is; hand-labelled relevance; graded relevance;
  counting every conflict as hidden.
- **Why:** relevance from the feed would call hidden-fact products irrelevant and hide FeedGap's
  problem. Hand labels are slow and untestable, while the key already holds the truth. Requirements
  pass or fail, so grades would be invented. A conflict whose feed value is right hides nothing from
  a filter: counting the 9 such conflicts made `filters` look like it recovered hidden facts, and the
  user chose to leave them out.

### Production mapping for retrieval (draft)

- **Chosen:** local stand-ins, each named against a production component: SQL filters for
  Elasticsearch, OpenSearch or Postgres filters; FTS5 for BM25 in a search engine; in-memory vectors
  for pgvector or Qdrant; RRF in Python for a search engine's hybrid query; the fastembed
  cross-encoder for a reranking service; `feedgap retrieval` for an offline retrieval eval.
- **Considered:** running a real search engine or vector database.
- **Why:** each needs a server or container, which the 8 GB machine can't spare, and 60 products need
  none. The mapping says what each piece would become.

### Retrieval as agentic RAG, with no chunking or vector database (draft)

- **Chosen:** the standard data and RAG pipeline mapped step by step, with retrieval as tools the
  shopper calls. Query rewriting and context assembly are done by the agent; one listing is one
  document; vectors stay in memory.
- **Considered:** a fixed one-pass pipeline (rewrite, retrieve, rerank, then answer); chunking
  listings.
- **Why:** the shopper already turns a request into filters and words, and chooses what to read, so
  separate rewrite and assembly steps would duplicate its job. A listing is about 100 words, and
  splitting it would separate a product's facts.

### Richer listing text in the generator (draft)

- **Chosen:** for a value in the bottom or top third of the pack's range, the description gets one
  descriptive sentence, picked by `crc32` of the product ID and field. No phrase has a digit, and no
  planted field gets one.
- **Considered:** keeping the template text and reporting the limit; writing listings with an LLM;
  phrases with values ("only 42 dB").
- **Why:** with one template, text search measured the template, not the methods. An LLM needs paid
  calls and isn't reproducible. Values in phrases would change what the gap scan and the conflict
  check see, and so the stage 1 answer key; a phrase on a planted field would give a hidden fact away.

### Retrieval code in `src/feedgap/retrieval/` (draft)

- **Chosen:** one small module per idea: `index`, `embeddings`, `local_models`, `fusion`, `rerank`,
  `text_search`, `settings`, `queries` (with `data/queries.json`), `truth`, `metrics`, `evaluate` and
  `report`. The index is built from products and packs, and `FeedView` carries it.
- **Considered:** putting search into `shop/`; building the index from a `FeedView`.
- **Why:** each piece can be read in one sitting and tested alone. Building from a `FeedView` would
  make `retrieval` and `shop` import each other. `evaluate.py` was added beside `report.py`, so the
  report holds only text.

## Stage 5: Swarm

### A gateway module, not a gateway service (draft)

- **Chosen:** `src/feedgap/gateway/`, one `Gateway` per process shared by every run. Every model call
  goes through `Gateway.call`, which holds the retries, the rate limiter, the response cache, the
  prices and each run's budget. The model client is built with `max_retries=0`, so only the gateway
  retries. Its clock, sleep and random source are injected.
- **Considered:** a LiteLLM proxy or Portkey; LangChain's `InMemoryRateLimiter` and `set_llm_cache`;
  `tenacity` for retries.
- **Why:** a swarm makes hundreds of calls from several threads on a rate-limited free tier, so it
  needs one place that retries, limits and records each call. A proxy is a server on an 8 GB machine
  for one user. LangChain's limiter counts requests but not tokens, and its global cache can't put the
  repeat number in the key. `tenacity` is a dependency for about 30 lines, and its waits are harder to
  test with a fake clock. Injected time makes every gateway test instant and repeatable.

### Retries that read the provider's error (draft)

- **Chosen:** retry on HTTP 429, on 5xx and on timeouts, reading `status_code` and the `retry-after`
  header from the exception, without importing `groq`. The wait is `max(retry-after, 1 s × 2^n)` with
  up to 25% jitter, and there are at most 3 retries. If `retry-after` asks for more than 60 s, that
  is a daily limit: the call fails at once with `RateLimited`, and the swarm stops for resume.
- **Considered:** waiting out a daily limit; retrying every error; a fixed backoff that ignores
  `retry-after`.
- **Why:** waiting out a daily limit leaves the terminal hanging for hours. A 400 fails the same way
  every time and wastes attempts. The provider knows when its window frees, so its `retry-after`
  beats our guess. Reading attributes, not classes, means any SDK that builds its errors the same way
  works unchanged. The stage's live batch hit Groq's daily request limit twice, after 29 runs and
  after 31 more, and each time stopped cleanly as `rate_limited`. Resume finished it on the third
  day. No call needed a retry. The one 400, `output_parse_failed`, was not retried; one retry for it
  is a candidate spec change.

### A sliding-window rate limiter for requests and tokens (draft)

- **Chosen:** for the last 60 seconds, the limiter keeps each call's start time and tokens. A call
  waits until both the requests and the tokens in the window, plus its own, fit
  `FEEDGAP_RATE_RPM` and `FEEDGAP_RATE_TPM`. The pre-call estimate is replaced by the reported tokens
  when the reply arrives.
- **Considered:** a token bucket; reacting to 429s only; a limit on requests only.
- **Why:** Groq states its limits "per minute", and a 60-second window matches that directly. A
  bucket is about the same code but harder to check against those numbers. Reacting to 429s means
  every batch starts by being refused. The tokens-per-minute limit was expected to bind first.
  - **What the live batch showed:** the 100-requests-a-day limit stopped the batch first.
  - **A follow-up:** the token estimate counts serialised message metadata and the full 1,024 output
    tokens. It runs several times high, so the batch made about one call a minute. Estimating from
    what the model reads, with an output figure from recent replies, would fix it.
  - **A second follow-up:** a waiting thread sleeps outside the lock and has no place in a queue.
    When it wakes, another thread may have taken the room first. The longest wait in the batch was
    782 seconds. A fair queue would fix it. Neither problem breaks a cap.

### A SQLite response cache, keyed by repeat (draft)

- **Chosen:** `data/cache/responses.sqlite`. The key is a SHA-256 over:
  - the provider, the model and the call settings;
  - the tools' fingerprint;
  - the messages;
  - the run's repeat number.

  A cached hit records the reply's original tokens, cost 0 and `cached`, and reports count cached
  calls apart.
- **Considered:** no cache; a semantic (embedding) cache; one JSON file per call; a key without the
  repeat number.
- **Why:** temperature 0 is not fully deterministic on Groq, and repeats exist to measure that. A key
  without the repeat number would make every repeat a copy of the first. Within one repeat, the
  cache makes a resumed batch free, which is what resume needs. A near-match reply is wrong for a
  simulation. Thousands of small files have no atomic write.

### Budget caps with a pre-call estimate and batch reservation (draft)

- **Chosen:**
  - **Per run:** before each call, the gateway estimates its worst cost. That is input at one token
    per three characters, plus the 1,024-token output cap. It refuses the call if the run's spend
    plus that estimate would pass `FEEDGAP_RUN_BUDGET` ($0.02).
  - **Per batch:** the swarm reserves one run cap per running cell. It starts a cell only if spent,
    plus reserved, plus one more run cap, fits `FEEDGAP_BATCH_BUDGET` ($0.50).
  - **Unpriced models:** refused unless `--allow-unpriced` is given.
- **Considered:** checking spend after each call; counting exactly with a tokenizer.
- **Why:** a cap checked after a call can be passed by that call, and by one run per busy worker.
  With the estimate and the reservation, both caps hold before money is spent. A tokenizer is a
  dependency per model family, for an estimate that only needs to be safe. The 72-cell live batch
  spent $0.056. Its most expensive run cost $0.0018, under a tenth of the run cap.

### Personas as prompt files (draft)

- **Chosen:** shopping styles in `src/feedgap/personas/<name>/v1.md`, loaded with the prompt loader
  and appended to the shopper prompt under "Your shopping style". There are three to start:
  `careful`, `hurried` and `text_first`. Personas are found by listing the folder. The run records
  the persona ID and fingerprint.
- **Considered:** customer profiles with reworded missions; a step limit or model per persona;
  personas listed in code.
- **Why:** real AI shoppers differ in how hard they check, and a feed that loses only to a careful
  shopper costs the merchant less than one that loses to a hurried one. Rewording missions would
  change the request as well as the shopper, mixing two causes. A step limit or model per persona
  changes two things at once. A folder per persona means a new persona is a new file and nothing
  else, under the same versioned-prompt rule as the shopper prompt.

### One missions file (draft)

- **Chosen:** stage 4's 24 retrieval queries join the 6 missions in `shop/data/missions.json`, 30 in
  all, with a `core` flag on the original 6. `queries.json` and `RetrievalQuery` go, and retrieval
  takes `Mission`. A test checks that `feedgap retrieval` gives stage 4's exact numbers. The swarm
  runs the `core` missions by default.
- **Considered:** keeping two files; generating missions from the catalog.
- **Why:** the queries already had customer wording, structured requirements and a relevant product
  each. Two files would define the same thing twice and drift apart. Generated missions have
  templated wording. The `core` default keeps a default batch near a free-tier day.

### The workflow shopper as a LangGraph `StateGraph` (draft)

- **Chosen:** a fixed graph with these steps:
  - **plan:** one forced `make_plan` call;
  - **search:** filters, then text search if fewer than 3 match;
  - **read:** up to 5 listings;
  - **decide:** one `submit_pick` call;
  - **check:** a pick that isn't a valid candidate gets one retry.

  That is at most 3 model calls, with its own prompt `workflow/v1`. `--runner agent|workflow|both`
  chooses the shopper. The workflow writes the same record, spans and logs as the agent.
- **Considered:** plain Python functions; rewriting the agent loop in LangGraph as well.
- **Why:** "workflow or agent" is a real design choice for an AI shopper, and the swarm measures what
  each loses on the same feed. LangGraph is the roadmap's orchestrator, and stage 11's pause and
  resume build on it. Plain functions need no dependency, but would hide the fixed shape. Rewriting
  the working, tested agent would change two things. The live batch shows the trade-off:
  - **Workflow:** 2.0 calls and about $0.0006 a run, 36 of 36 runs right.
  - **Agent:** 4.7 calls and about $0.0010 a run, 35 of 35 judged runs right.

### The swarm on threads with a main-thread writer (draft)

- **Chosen:**
  - **Cells:** a cell is a persona, mission, repeat and runner.
  - **Threads:** a `ThreadPoolExecutor` runs the cells. The main thread schedules them under the
    batch cap and is the only writer to SQLite. Each run builds its own in-memory `FeedView`.
  - **Feed:** missions are kept only for categories the feed has.
  - **The plan:** it is stored on the batch.
  - **How a batch ends:** `done`, `rate_limited`, `stopped` (Ctrl-C) or `budget`.
  - **Resume:** it runs the cells with no saved run and refuses a different model or feed.
- **Considered:** asyncio; processes; a job queue (Celery, RQ); LangGraph checkpoints for resume.
- **Why:** model calls wait on the network, so threads give the parallelism without rewriting the
  loop, tools and telemetry as async. Processes each need their own memory on 8 GB and a
  cross-process limiter. A queue needs a broker server. One writer means SQLite never sees two.
  Checkpoints are stage 11's, and the response cache already makes a resumed run cheap.

### The loss classes, with `shopper_miss` (draft)

- **Chosen:** a pure function over a run record, its mission and stage 4's truth.
  - **The run's verdict:** `right_pick`, `wrong_pick`, `missed`, `right_no_pick` or `not_judged`.
    Only an `error` run is `not_judged`, since a step-limit or budget run gave the customer nothing.
  - **Each product's class:** `won`, `conflict`, `data_loss`, `fair_loss`, `shopper_miss` or
    `genuine_misfit`. `conflict` comes before `data_loss`.
  - **The report:** `feedgap losses` reports both, and lists the products losing most to the feed.
- **Considered:** a model judging each loss; only the roadmap's four classes.
- **Why:** the answer key already knows which facts are hidden, so a model judge would be paid,
  unrepeatable and no better. With only four classes, `fair_loss` would also hold fully described
  products that lost because the shopper picked nothing. `shopper_miss` keeps the shopper's failures
  apart from the feed's. A conflict comes first because the merchant must say which value is right
  before anything can be fixed. The list of products losing most is stage 7's work list for the
  Fixer.

### Run store version 2 with an in-place upgrade (draft)

- **Chosen:** these additions:
  - **On `runs`:** persona, runner, batch, repeat, merchant and feed fingerprint.
  - **On `steps`:** attempts, rate-limit wait and cached.
  - **A new table:** `batches`.

  Opening a version 1 file copies it to `runs.sqlite.v1.bak`, then upgrades it in one transaction. A
  newer version is refused.
- **Considered:** refusing version 1 and asking for it to be deleted; a separate file for batches.
- **Why:** the stage 3 and 4 runs hold the only measured costs, and an upgrade keeps them. The backup
  makes the upgrade safe to undo. A second file would make every report join two databases.

### The call context and `merchant_id` (draft)

- **Chosen:** a per-run context goes with every gateway call. It holds the run, batch, persona,
  runner, repeat and merchant, plus the model and tools' fingerprint for the cache key. It goes onto
  the run span, every log line and the record. The merchant is the feed's single `merchant_id`, and a
  feed with several is refused.
- **Considered:** leaving `merchant_id` out until a stage uses it.
- **Why:** the roadmap asks for it now. With it on every call and record, cost and losses per
  merchant are a report away, and stage 13 can describe attribution per merchant without changing
  the schema.

### The provider's prompt cache: a stable prefix, measured (draft)

- **Chosen:** keep tool schemas and the shopper prompt first and unchanged, then the persona, the
  mission and the history, with no ID or time in any of them. Tests check that each call extends the
  last unchanged. `feedgap runs` and the batch summary show the share of input read from Groq's
  cache.
- **Considered:** moving the persona out of the system message; a routing key like OpenAI's
  `prompt_cache_key`; compacting the history.
- **Why:** Groq bills cached input at half price. The prefix is the only part FeedGap controls.
  Moving the persona could change the shopper's behaviour, and needs an eval, not a guess. Groq
  documents no routing key. A run is at most 8 steps, too short to need compacting. The live batch
  read 38% of the agent's input from the cache, and 6% of the workflow's, whose two calls share
  less.

### Production mapping for the swarm (draft)

- **Chosen:** local stand-ins, each named against a production component:

  | FeedGap now | Production stand-in |
  |---|---|
  | The gateway module | An LLM gateway: LiteLLM, Portkey or Kong AI Gateway |
  | The in-process limiter | Gateway quotas, or a token bucket in Redis |
  | The SQLite response cache | An exact-match cache in Redis, keyed per tenant |
  | Run and batch caps | Per-key or per-team budgets with spend alerts |
  | The call context | Request metadata for attribution |
  | The thread pool and scheduler | Workers on a job queue: Celery, Temporal or Ray |
  | Batches and resume | Durable workflow state with idempotent jobs |
  | `feedgap losses` | An offline analytics job |
- **Considered:** running a real gateway, Redis or a job queue locally.
- **Why:** each is a server or container that the 8 GB machine can't spare, for one user on one
  provider. The mapping says what each piece would become, and the code keeps the same seams (one
  call point, one context, one writer).

## Stage 6: Evals

### A clean feed from the existing generator (draft)

- **Chosen:** `feedgap data generate --clean` writes the synthetic catalog with no planted problems
  into `data/generated/clean/`, from the same seed and count. Its answer key lists no problems, so
  every product's true value is its feed value. The gate builds the same catalog in memory.
- **Considered:** the planted feed, counting only runs whose products hide nothing; a hand-made
  clean feed.
- **Why:** on the planted feed a miss can be the feed's fault, which is what FeedGap measures. To
  judge the shopper itself, the feed must hide nothing. Few planted-feed runs would qualify, and a
  hand-made feed is a second dataset that no seed can rebuild.

### What counts as a pass (draft)

- **Chosen:** `right_pick`, or `right_no_pick` when nothing fits. `wrong_pick`, `missed` and
  `not_judged` (an `error` run) fail, and the report counts the errors.
- **Considered:** leaving `not_judged` out of the rate; partial credit for a pick that meets most
  requirements.
- **Why:** a shopper that errors hasn't helped the customer. Leaving errors out rewards a setup that
  fails loudly. Requirements pass or fail (stage 4), so a partial grade would be invented.

### Cost per completed mission (draft)

- **Chosen:** a setup's total cost divided by its passing runs. Cached calls count at the cost they
  had when first made.
- **Considered:** cost per run; cost per call.
- **Why:** this is the project's goal, the lowest cost that meets the bar. Cost per run rewards a
  setup that gives up early and cheaply. Cost per call ignores the number of calls, which is what
  effort and max steps change.

### The interval is shown; the point estimate decides (draft)

- **Chosen:** each pass rate is printed with its 95% Wilson interval (about 10 lines of math). A
  setup clears the bar when its point estimate reaches the bar.
- **Considered:** the interval's lower bound decides; a bootstrap interval.
- **Why:** with 18 runs, 17 of 18 has an interval of 0.74 to 0.99. A lower-bound rule would need
  35 or more runs per setup to clear 0.9, which is days of free quota for each one. The interval
  stops the reader over-reading small differences. A bootstrap is more code and no better at
  n = 18. Stage 12 revisits the rule.

### The quality bar is a versioned file that the human writes (draft)

- **Chosen:** `src/feedgap/evals/data/quality_bar.json` with `id`, `min_pass_rate`, `reason` and
  `set_on`, written after the baseline. A new bar gets a new ID. `bar/v1` is 0.9, set on
  2026-12-28 after the baseline passed 17 of 18.
- **Considered:** the baseline minus a margin; a bar per persona.
- **Why:** "the right level of quality" is a product decision, not something the code computes. A
  file makes it reviewable in git, and the ID ties each choice to the bar it cleared. A bar from the
  baseline moves whenever the shopper does. Per-persona bars are more knobs than the evidence
  supports yet.

### Reasoning effort, checked against a capabilities file (draft)

- **Chosen:** `FEEDGAP_REASONING_EFFORT`, overridden by `shop --effort` and the sweep's cells,
  sent as `ChatGroq(reasoning_effort=...)` and recorded in the cache key, the run and the span.
  `src/feedgap/models/data/capabilities.json` lists each model's efforts, and a model without one
  is refused before any call. An unset effort is recorded as "provider default".
- **Considered:** sending the effort and letting the provider refuse it; the list in code.
- **Why:** effort sets how many reasoning tokens a call spends, so it is the main cost lever for a
  fixed model. A refusal from the provider would come mid-batch, on every call. A data file grows
  without code changes.

### The sweep is a swarm batch with two more dimensions (draft)

- **Chosen:** the batch plan gains `efforts` and `max_steps`. `feedgap evals sweep` builds such a
  plan over the clean feed and runs it as an ordinary batch: the same caps, threads, writer, dry run
  and `feedgap swarm resume`. Older plans read them as `default` and 8.
- **Considered:** one batch per setup; a separate sweep runner.
- **Why:** the swarm already runs cells in parallel within a budget and across days. Nine batches
  would mean nine IDs to resume, with elimination spanning them. A second runner would duplicate the
  scheduling and resume.

### The default grid, sized to the free tier (draft)

- **Chosen:** the agent × efforts low, medium and high × max steps 4 and 8, plus the workflow ×
  the same efforts: 9 setups, each over 3 personas × 6 core missions × 1 repeat.
- **Considered:** 2 repeats per cell; max steps 2, 4, 6 and 8; sweeping models; adding the default
  effort so the baseline is in the same batch.
- **Why:** effort and step limit are the cost levers for a fixed model and prompt. 4 against 8
  steps shows the step limit's effect, and the workflow tests whether a loop is needed at all. Two
  repeats double a 6-day sweep. Models are stage 9. The default effort would add about a day; the
  baseline's own batch stands beside the sweep instead.

### Cheapest setups first, and elimination (draft)

- **Chosen:** setups run in order of estimated cost per run, measured from the store where it can
  be. With a bar `b`, a setup with `n` cells may fail `floor((1 − b) × n)` of them; past that, its
  unrun cells are skipped and it is reported as eliminated. Resume recomputes this from saved runs.
- **Considered:** the full grid with no elimination; stopping at the first setup that clears;
  successive halving.
- **Why:** 100 requests a day is the scarce resource, and a setup that can no longer clear the bar
  would only spend it. Stopping at the first pass trusts the estimate too far: a dearer run can
  still be cheaper per completed mission. Successive halving suits larger grids; at 18 cells the
  bar's failure count decides early anyway.

### The human chooses, and the file records it (draft)

- **Chosen:** `feedgap evals report` recommends; only `feedgap evals choose` writes
  `chosen_setup.json`, with the setup, scores, eval set, feed fingerprint, bar ID, batch and a cost
  tolerance (10% by default).
- **Considered:** the report writes the file; the choice in `.env`.
- **Why:** the choice sets what CI enforces, so it should be a reviewed commit, not a side effect of
  a report. `.env` isn't committed, so CI couldn't read it.

### Recordings come from the response cache, in a JSON Lines file (draft)

- **Chosen:** `feedgap evals record` reruns the chosen setup with the response cache, so every call
  is a hit, and writes each call's key and reply to `recordings.jsonl`, sorted by key. A miss stops
  it unless `--allow-live` is given (a paid run needing approval). A value shaped like an API key
  is refused.
- **Considered:** HTTP cassettes (`vcrpy`, `pytest-recording`); committing the SQLite cache.
- **Why:** the cache already holds exactly the chosen setup's replies, so recording costs no quota,
  and JSON Lines diffs cleanly. Cassettes are a new dependency, hold request headers where the key
  lives, and replay below the gateway. The SQLite cache is binary and holds every reply ever made.

### Replay is a gateway mode, keyed by the cache key (draft)

- **Chosen:** `Gateway(replay=...)` computes the cache key as usual and answers from the
  recordings, with no wait, no retry and today's prices. A missing key raises `Unrecorded`. The
  gate's model is a placeholder that raises if called, so no key is read.
- **Considered:** a scripted fake that returns replies in order; replay at the HTTP layer.
- **Why:** the key covers everything the model reads, so a replayed run behaves as recorded until
  FeedGap changes what the model sees, and then the gate says "out of date" instead of giving a
  wrong score. A scripted fake would hand the next reply to a changed message.

### What the gate checks, and how it alerts (draft)

- **Chosen:** `feedgap evals gate` replays the chosen setup on the in-memory clean catalog, judges
  the runs, and fails on an unrecorded call, a pass rate below the bar, or a cost per completed
  mission above the chosen cost plus its tolerance. In GitHub Actions each failure is also an
  `::error::` annotation. With no chosen setup it passes, saying there is nothing to check.
- **Considered:** a warning instead of a failure; an absolute cost ceiling; a live eval in CI.
- **Why:** warnings get ignored, and the roadmap asks for an alert. A fixed ceiling doesn't move
  with the chosen setup. A live eval needs a key in CI, spends quota on every push, and varies
  between runs. The gate catches FeedGap's own changes; model drift needs a scheduled live eval,
  which is out of scope.

### Run store format version 3 (draft)

- **Chosen:** `runs` gains `reasoning_effort` and `max_steps`. Opening a version 2 file copies it to
  `runs.sqlite.v2.bak` and adds the columns in one transaction.
- **Considered:** reading both from the batch plan.
- **Why:** the report groups by them, and single `feedgap shop` runs have no batch plan.

### The daily request limit, for estimates only (draft)

- **Chosen:** `FEEDGAP_RATE_RPD` (default 100) turns the dry run's requests into days. The limiter
  doesn't enforce it; the provider's long `retry-after` already stops a batch as `rate_limited`.
- **Considered:** enforcing it in the limiter.
- **Why:** stage 5 showed this limit sets how long a batch takes, and its estimates were wrong for
  lack of it. Enforcing it needs a count that survives across processes and days, for no gain over
  the provider's own refusal.

### One retry for a reply the provider couldn't parse (draft)

- **Chosen:** an HTTP 400 with the code `output_parse_failed` is retried once, within the retry
  limit; a second on the same call ends it. Other 400s still fail at once.
- **Considered:** no retry; retrying it like a 5xx, up to 3 times; retrying in the shopper.
- **Why:** it was the baseline's one failure: `gpt-oss-20b` wrote a tool call Groq couldn't parse,
  and since the model's output varies, a second try often works. One retry costs at most one call
  (about $0.0003) and still lets a model that keeps failing show in the pass rate. Three retries
  spend more on a failure that may not pass, and a shopper-level retry would be needed in every
  runner. The baseline was not rerun, so its failure stays recorded.

### Where the code lives (draft)

- **Chosen:** `src/feedgap/evals/` with one module per idea: `setups.py`, `scores.py`, `bar.py`,
  `sweep.py`, `report.py`, `chosen.py`, `recording.py`, `replay.py`, `gate.py` and `command.py`.
  The data files sit in `src/feedgap/evals/data/`, inside the package, so CI reads the committed
  copies.
- **Considered:** extending `shop/` or `swarm/`; data files under the top-level `data/`.
- **Why:** each module can be read and tested alone, and the evals depend on the swarm and the
  shopper, not the other way round. The top-level `data/` holds generated files that aren't
  committed.

### Production mapping for evals (draft)

- **Chosen:** a table in the stage doc:

  | FeedGap now | Production stand-in |
  |---|---|
  | Clean feed and eval set | A golden dataset of tasks with known answers |
  | `quality_bar.json` | A quality SLO, reviewed like code |
  | `evals sweep` with elimination | A config sweep with early stopping on an experiment platform |
  | Cost per completed mission | Unit economics per successful task |
  | `chosen_setup.json` | A pinned model and parameter config, deployed by review |
  | Recordings and replay | A regression suite over recorded traces |
  | `evals gate` in CI | A deploy gate on quality and cost |
  | Not here | Scheduled live evals and online monitoring for model drift |
- **Considered:** an eval platform (Braintrust, LangSmith datasets, promptfoo).
- **Why:** each is a service or dependency for one user, and the gate must run in CI with no key.
  The mapping says what each piece would become.

## Stage 7: Fixer and Critic

### Fix jobs come from the gap scan

- **Chosen:** each `missing`, `invalid_unit` or `implausible` gap from the stage 1 scan is one job,
  (product, field), in product then pack field order. Conflicts aren't jobs.
- **Considered:** only the fields that stage 5's loss classifier blamed in a Run A batch; every
  required field of every product.
- **Why:** the scan is code-only, instant and exact, and spends none of the free tier's quota. A
  loss-driven list needs a live swarm batch first, and fixes only what that batch happened to hit
  (stage 12 links losses to fixes). Every field would mostly re-confirm values already there. In a
  conflict both values are in the listing, so only the merchant knows which is right.

### One forced tool call per Fixer step

- **Chosen:** the Fixer binds one tool, `submit_answer`, with `tool_choice` set to it. Its
  arguments are a pydantic model: `found`, then `value`, `unit`, `source` and `quote`, or a
  `reason`. Arguments that don't validate fail the evidence check with pydantic's message, so round
  2 can correct them.
- **Considered:** the provider's JSON-schema response format; an agent with tools to read fields;
  free text parsed by a regular expression.
- **Why:** it reuses the path the workflow already proved: cache keys, replay, token counts and
  tool calls through `langchain-core`. A JSON response format avoids `tool_use_failed`, but needs a
  new client path and new replay handling. One message holds the whole listing, so an agent only
  adds calls. A regular expression over free text is fragile.

### The evidence check is code, and runs before the Critic

- **Chosen:** four rules, all reported: the quote is in its source (case and whitespace ignored,
  within one bullet point); the number is a whole number token in the quote, compared as a
  `Decimal`; the unit is of the field's kind and the value is in the field's range; and the
  text-value parser doesn't label that number as a different field.
- **Considered:** the Critic alone; fuzzy quote matching.
- **Why:** each rule catches a known way a model invents evidence: quoting from memory, the right
  sentence with the wrong number, or depth quoted as width. Code is free and deterministic, so a
  claim that fails it never costs a Critic call. The Critic is itself a model. Fuzzy matching would
  let a paraphrase count as evidence.

### The Critic sees the claim, not the Fixer's reasoning

- **Chosen:** a fresh conversation with `critic/v1`: the field, the claim and the product's title,
  bullets and description. One tool, `submit_verdict(accept, reason)`. A verdict that can't be read
  is a reject.
- **Considered:** showing the Critic the Fixer's conversation; a different model by default.
- **Why:** a judge that reads the argument tends to agree with it. Judging the claim against the
  text alone makes it a second, independent reading. A second model needs another provider or key;
  `FEEDGAP_MODEL_CRITIC` already allows one, and stage 9 compares them. When a verdict is unclear,
  the safe failure is no proposal.

### A LangGraph StateGraph with two rounds

- **Chosen:** the nodes `fix`, `check` and `critique`, with conditional edges that route on the
  last answer and the round number. A refused claim gets one more round, which is told every reason
  it was refused, the check's or the Critic's. After that the job is `rejected`.
- **Considered:** a plain Python loop; looping until the Critic accepts; a fresh conversation for
  round 2.
- **Why:** LangGraph is FeedGap's one orchestrator, the shopper workflow already uses it, and stage
  11 needs its pause and resume for human approval. An unbounded loop has no cost ceiling, and a
  model that can't find the value keeps guessing. One correction catches the common slip at most
  doubling a job's cost. Keeping round 1 in the conversation lets the Fixer correct the exact claim
  rather than start again.

### The proposals file is the record

- **Chosen:** `data/fixes/proposals.jsonl`, one line per finished job (`format_version: 1`),
  appended and flushed after each. Each line holds the job, outcome, evidence, run and trace IDs,
  and every round's calls with role, prompt, model, tokens, cost, latency and answer. Resume skips
  the jobs already in it. `feedgap fix --report` slices it by role, prompt and gap kind.
- **Considered:** new tables in the run store; one file per job.
- **Why:** stage 11's approval screen needs exactly this: the change, its evidence and how it was
  decided. New tables would mean run store format version 4 and a migration while the stage 6 sweep
  is still writing to it. Stage 11 can import the file. One file per job is harder to read as a
  whole.

### Jobs one at a time, the batch cap checked before each job

- **Chosen:** each job is one run for the gateway's per-run cap (`FEEDGAP_RUN_BUDGET`). A job
  starts only when the spending so far plus one job's cap still fits under `FEEDGAP_BATCH_BUDGET`,
  the swarm's rule. A daily rate limit stops the run with the command to finish it later.
- **Considered:** the swarm scheduler with workers; checking the batch cap before each call.
- **Why:** on the free tier the daily limit, not concurrency, decides how long a run takes, and one
  at a time keeps the order deterministic. Checking before each call would leave a job half done
  and `error`. The first spec said that; it was changed before task 4.3 was coded.

### No reasoning effort for the Fixer and the Critic

- **Chosen:** both clients are built for their roles (`fixer`, `critic`) with no reasoning effort,
  whatever `FEEDGAP_REASONING_EFFORT` says.
- **Considered:** reusing the shopper's setting; a new `FEEDGAP_FIXER_EFFORT` setting.
- **Why:** the stage 6 sweep showed high effort with a forced tool failing with `tool_use_failed`.
  The shopper's setting comes from the shopper's sweep, and coupling it to roles measured
  separately would be a mistake. A new setting would have no measurement behind it; stage 9 adds
  one per role if it helps.

### Proposals counted against the answer key, with no bar

- **Chosen:** `--answer-key` counts right, wrong, missed, right not found, unkeyed and not judged
  (jobs that ended `error`), and lists each wrong proposal. A proposal is wrong if the value differs
  after unit conversion, or if the answer key says the text doesn't state it.
- **Considered:** no comparison until stage 9; a pass threshold now.
- **Why:** it reuses stage 1's golden set and shows invented values now, on the 24 jobs whose value
  isn't in the text. A threshold needs the rates and human labels that stage 9 adds. Counting
  errors apart keeps a failed call from looking like a careful "not found".

### A dry run that bounds calls, cost and days

- **Chosen:** `--dry-run` lists the jobs and gives upper bounds: 4 calls a job, each at the output
  cap, with round 2's input counted as twice round 1's, priced with the price file, plus the
  free-tier days at `FEEDGAP_RATE_RPD`.
- **Considered:** an average estimate; no estimate.
- **Why:** the human approves a live run on the dry run's numbers, so they must be a ceiling, not a
  guess. On the generated feed it shows 32 jobs, at most 128 requests and $0.0698, 2 days.

### The live runs went before the stage 6 sweep finished

- **Chosen:** run the 32 fix jobs on a day the stage 6 sweep wasn't resumed, by the human's choice,
  instead of waiting for the sweep to end.
- **Considered:** waiting for the sweep, as the first plan said.
- **Why:** both share the free tier's 100 requests a day, and the fix runs needed at most 128. A
  day given to them delays the sweep by a day but doesn't change its result, while waiting would
  have held stage 7 for about a week. The plan was changed before the runs.

### The unit-conversion misses are reported, not fixed

- **Chosen:** keep `fixer/v1` and the evidence check as they are. The live run's 4 misses, each a
  compact millimetre dimension that the Fixer converted to centimetres itself, are written up in the
  stage doc with two proposed cures: a refusal reason that says what to do, and a `fixer/v2` rule not
  to convert units.
- **Considered:** changing the prompt or the reason now; letting the check accept a converted value.
- **Why:** a prompt change needs an eval run to show it helps, which is stage 9's job, and the
  stage's spec says to report wrong and missed proposals without changing the prompts. Accepting
  converted values would make a claim no longer checkable against its own quote. Nothing wrong
  reached the merchant: the misses cost recall, not correctness.

### Production mapping for the Fixer and Critic

- **Chosen:** a table in the stage doc:

  | FeedGap now | Production stand-in |
  |---|---|
  | Gap scan to fix jobs | A data-quality rule engine that opens enrichment tasks |
  | Fixer with a verbatim quote | Grounded extraction with citations |
  | Evidence check | Deterministic validators on model output |
  | Critic | An LLM judge, or a second annotator |
  | Two rounds | Bounded self-correction |
  | Proposals file | An enrichment queue awaiting review |
  | Budget per job and per run | Per-task and per-tenant spend limits |
- **Considered:** an extraction service or a labelling platform.
- **Why:** each is a service for one user. The mapping says what each piece would become.

## Stage 8: Vision and model per role

### Transcribe, then quote

- **Chosen:** the vision model first copies the spec image into text, and the Fixer quotes that
  text as a fourth source, `image`. The evidence check then runs on the transcript. The human chose
  this.
- **Considered:** a vision Fixer that reads the image and quotes it directly; OCR software such as
  Tesseract.
- **Why:** stage 7's strongest guarantee is that code checks the quote against its source, and code
  can't read an image. A transcript gives the check something to read, and keeps the Fixer on the
  text model: one vision call per image instead of one per Fixer round. A vision Fixer would leave
  the quote's existence to the Critic. Tesseract is a system dependency and no help with photos.

### The transcription is plain text, and doesn't know the field

- **Chosen:** `transcriber/v1` asks for the image's text as written, one line per table row, with
  no tool and no mention of the job's field. The reply's text is the transcript; an empty one ends
  the job `not_found`.
- **Considered:** a tool returning label and value pairs; asking for only the job's field.
- **Why:** copying text needs no structure, and one line per row matches the check's rule that an
  image quote sits in one line. A transcription that knows the field could bend its reading towards
  an answer, and one transcript serves every field of the product.

### The image Critic sees the image, not the transcript

- **Chosen:** `image_critic/v1` gets the field, the claim and its quote, and the image, on the
  `vision` role's model. It records its calls under the role `critic`.
- **Considered:** the stage 7 Critic on the transcript; a Critic that sees both.
- **Why:** the transcript is what a misread would corrupt, so a fresh reading of the image is the
  one independent check of the step code can't check. The stage 7 Critic on the transcript would
  confirm it against itself, and a Critic with both would tend to trust the text. Both vision calls
  share a model and so can share a blind spot; stage 9 compares a second vision model.

### A forced verdict tool, after a one-request probe

- **Chosen:** the image Critic forces `submit_verdict`, as stage 7's does. A probe of one request on
  2026-12-30 showed Groq accepts a forced tool with an image (HTTP 200, a correct verdict, $0.00215).
- **Considered:** `tool_choice: "auto"`, the only form Groq documents with images, with a reply
  that has no tool call counted as a reject; JSON mode.
- **Why:** deciding both ways before the probe meant its answer changed one setting, not the
  design, and the safe failure is the same either way. Forcing the tool means every call gets a
  verdict. JSON mode would need a new client path and a new kind of replayed reply.

### Image jobs come from the text pass's `not_found` jobs

- **Chosen:** `--images` reads `--text-results` and takes the jobs that ended `not_found`, in file
  order. The human chose this.
- **Considered:** every gap job; only the gap kinds whose truth is in images.
- **Why:** text is about a fifth of the price per call, so text goes first and nothing it settled
  is paid for twice. A `rejected` text job's miss belongs to stage 9's cure, and giving it to the
  image would hide it. Choosing gap kinds by where the truth is uses the answer key's knowledge,
  which a real run doesn't have.

### `fixer/v2` for image jobs, `fixer/v1` kept for text

- **Chosen:** `fixer/v2` is `fixer/v1` with the transcript described as one more source. The tool
  accepts `source: image` in image jobs only.
- **Considered:** moving the text pass to `fixer/v2` too.
- **Why:** a used prompt file is never edited, and stage 7's results were made with `fixer/v1`.
  Keeping it for text keeps those results reproducible from the response cache.

### Capabilities per model, checked per role

- **Chosen:** `capabilities.json` gains `vision` and `image_tokens`, with `groq:qwen/qwen3.8-27b`
  listed at 2,048 tokens per image. Building the `vision` role's client on a model without `vision`
  fails, naming `FEEDGAP_MODEL_VISION`. `feedgap config check` shows it and still exits 0.
- **Considered:** asking the provider's models API at startup; trusting the setting.
- **Why:** trusted, a misconfigured run fails at the first job with a provider error. Checked when
  the client is built, it fails before any call, saying what to change. The file already records
  what each model accepts. Groq's models API doesn't report vision. The shopper and the text pass
  need no vision model, so only `--images` refuses.

### Images in the estimate, with text left exactly as it was

- **Chosen:** `estimated_input_tokens` counts each image block as the model's `image_tokens`, and
  the rest by characters as before. A test pins a text-only shopper call's estimate to its earlier
  value.
- **Considered:** raising `FEEDGAP_RUN_BUDGET` for image runs; a tokenizer per model.
- **Why:** counted by characters, one 30 KB image is about 13,700 tokens against Groq's 2,048. The
  $0.02 job cap would refuse a job's second vision call, and the limiter would run each call alone.
  Raising the budget hides the error. The pinned estimate keeps the stage 6 sweep's resumes
  behaving exactly as before.

### Images in messages as data URLs, and in traces as a reference

- **Chosen:** the image goes in a `HumanMessage` as LangChain's standard image block with a base64
  data URL. Span attributes write it as `[image <path>, <bytes> bytes, sha256 <hex>]`, and the
  proposals file records the path.
- **Considered:** a URL to the image; the data in the spans.
- **Why:** a URL needs a server for local files. 41 KB of base64 per call would make Phoenix hard
  to read; the SHA-256 still ties a span to the exact image. The response cache's key keeps the
  data, so a changed image is a new key.

### One transcription per job, made free by the response cache

- **Chosen:** each image job makes its own transcription call before round 1, reused in round 2. A
  second job on the same image is a cache hit, recorded as cached.
- **Considered:** a transcripts file shared by jobs.
- **Why:** each job's trace and line then hold all their own evidence, and the cache makes repeats
  free with no new state to keep in step with it.

### A separate image proposals file, at format version 2

- **Chosen:** `data/fixes/image_proposals.jsonl`. Every new line is format version 2 with `pass`;
  an image line adds `image`, `transcript` and `reason`. Version 1 lines read as `pass: text`.
  Stage 7's test of the format version was changed from 1 to 2 to match.
- **Considered:** one file with the pass in the resume key; rewriting stage 7's file to version 2.
- **Why:** an image job has the same (merchant, product, field) key as its text job. One file per
  pass keeps resume, the answer-key counts and `--report` working per pass unchanged, and leaves
  stage 7's file untouched. One file would make each of them filter by pass.

### The answer key and the dry run per pass and per model

- **Chosen:** in the image pass a value counts as stated when the answer key's sources include the
  image or a text source. The dry run bounds each model separately: on Qwen 1 transcription and 2
  image Critic calls a job, on the Fixer's model 2 calls, each with its own days, plus the vision
  tokens. It adds a line saying that a claim from the listing's text moves up to 2 of a job's
  requests from the vision model to the text Critic's.
- **Considered:** one total for the run; assigning the Critic calls to whichever model is likelier.
- **Why:** Groq limits each model separately, so one total would mislead. The spec's 72 and 48
  assume every Critic call is on Qwen; the extra line keeps the bound true either way without
  guessing, and the 5 calls a job stay the total.

### `--images` refuses bad text results before any call

- **Chosen:** besides a missing file and a vision model that can't read images, `--images` refuses
  text results that name products the feed doesn't have, before the first call.
- **Considered:** skipping such jobs, or failing when the job is reached.
- **Why:** text results from another feed mean the wrong file was given. Failing early, with the
  file named, costs nothing; finding out at a job costs the calls before it.

### No reasoning effort, as in stage 7

- **Chosen:** the vision model is called with no reasoning effort.
- **Considered:** a low effort to keep Qwen's thinking mode cheap.
- **Why:** a setting needs a measurement behind it. The live run reports reasoning tokens by role,
  and Groq reported none for Qwen, whose replies were 35 to 100 tokens.

### The live image runs shared the sweep's daily requests

- **Chosen:** run the image jobs on 2026-12-30, the same day as a stage 6 sweep resume, by the
  human's choice, and resume the jobs that the Fixer's daily limit stopped as Groq's rolling
  24-hour window freed requests. The last of the 24 finished the same morning.
- **Considered:** waiting for the sweep to finish.
- **Why:** Qwen's limits are separate from `gpt-oss-20b`'s, so only the Fixer's at most 48 calls
  compete with the sweep. That delays the sweep by part of a day and doesn't change its result,
  while waiting would hold stage 8 for days.

### The doubled transcripts are reported, not fixed

- **Chosen:** keep `transcriber/v1` and the evidence check as they are. Three transcripts
  (RF-020, RF-035, WM-060) copied the table correctly, then added a jumbled second copy with labels
  and values on separate lines. The stage doc reports it with two proposed cures: a code rule that
  an image quote must carry a label, and a `transcriber/v2` rule to copy the table once.
- **Considered:** changing the prompt or the check now.
- **Why:** all three proposals from those images were right, because their quotes came from the
  clean lines. But a lone `75 cm` line passes the code check as any field's value, leaving the image
  Critic as the only guard. A prompt or rule change needs stage 9's evals to show it helps, and the
  stage's spec says to report without changing the prompts.

### The ABO realism check moves to stage 9

- **Chosen:** stage 8 reads the generated spec images only. The Amazon Berkeley Objects check, on
  real listings' text and photos, moves to stage 9's roadmap row. The human chose this.
- **Considered:** reading ABO photos in stage 8, as the roadmap first said.
- **Why:** ABO's small photos are 256 px, too small to read, and no source confirms it has
  appliance listings. A realism check belongs with stage 9's evals, which can measure how the
  pipeline holds up on real text and photos.

### Where the code lives

- **Chosen:** `fix/vision.py` for the image path, message, transcription and its result; changes in
  `fix/fixer.py`, `fix/claim.py`, `fix/evidence.py`, `fix/critic.py`, `fix/loop.py`,
  `fix/proposals.py`, `fix/jobs.py`, `fix/report.py` and `fix/command.py`; `models/clients.py` and
  `models/images.py`; `gateway/estimate.py`; `telemetry/attributes.py`; and the prompts
  `transcriber/v1`, `image_critic/v1` and `fixer/v2`.
- **Considered:** a separate `vision` package with its own loop.
- **Why:** an image job is a fix job with one more source and a different Critic. Reusing the
  stage 7 loop keeps one graph, one proposals format and one report.

### Production mapping for vision

- **Chosen:** a table in the stage doc:

  | FeedGap now | Production stand-in |
  |---|---|
  | Spec image transcription | Document AI or OCR on product media |
  | Quote checked against a transcript | Grounding against extracted text spans |
  | Image Critic on the image | A second model or a human checking the source document |
  | Capabilities file per model | A model registry with declared capabilities |
  | Per-role model settings | Model routing by task |
- **Considered:** naming one vendor's document service.
- **Why:** the mapping says what each piece would become, not which product to buy.
