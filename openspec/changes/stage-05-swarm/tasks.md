# Tasks

Stop for review at three checkpoints:

1. After group 3: one missions file, run store version 2 with the new record fields, personas, and
   `feedgap shop --persona`.
2. After group 5: the model gateway (retries, rate limits, cache, cost, run cap, call context) and
   `feedgap swarm` with dry run, batch cap and resume.
3. After group 8: the LangGraph workflow shopper, the loss classifier and `feedgap losses`, the live
   swarm run, and the stage docs.

Every file written in this stage explains itself for a reader new to Python, and each new library
states its purpose where it is first used. No unit test calls a chat model, sleeps for real, or opens
a network connection: clocks, sleeps, random sources and models are fakes.

## 1. One missions file

- [x] 1.1 First failing tests: the shipped missions file has 30 missions, 10 per category, with exactly the six original IDs marked `core`, 2 per category; a mission without `core` loads as not core; each of stage 4's 24 queries is a mission with its text as the request and the same requirements. Move the 24 queries into `src/feedgap/shop/data/missions.json` with `core: false`, mark the six `core: true`, and add `core` to `Mission`. Verify: the tests pass, and every existing mission and shop test passes, changed only where the spec changed (the count per category).
- [x] 1.2 First failing test: `feedgap retrieval` on the default catalog prints exactly the stage 4 numbers for `filters` and `keyword` (recall@10 0.866 and 0.646, nDCG@10 0.902 and 0.573, MRR 0.967 and 0.702, hidden facts 0/19 and 4/19). Make the retrieval code take `Mission` (request as text), remove `retrieval/queries.py` and `retrieval/data/queries.json`, and rename `--queries` to `--missions`. Move the query loader tests to the missions tests. Verify: the tests pass, and `feedgap retrieval --help` shows `--missions`.

## 2. Run record and store version 2

- [x] 2.1 First failing tests: a run's record has runner `agent`, no persona or batch, merchant `demo`, and a feed fingerprint; two feeds from different seeds give different fingerprints; the same products in another order give the same one; a feed with merchants `demo` and `acme` is refused naming both. Each step has `attempts`, `rate_limit_wait_seconds` and `cached`, for now 1, 0 and false. Implement the fields in `RunRecord` and `Step`, the feed fingerprint (SHA-256 of the products' canonical JSON) and the merchant check. Verify: the tests pass, with the scripted model.
- [x] 2.2 First failing tests: a version 1 store (built in the test with stage 3's schema and two runs) opens as version 2, with a `runs.sqlite.v1.bak` copy, and both runs load with runner `agent` and no persona; a workflow run with persona, batch `B1`, repeat 2 and merchant `demo` round-trips; a batch saved `running` and marked `budget` loads with its plan; a version 3 store is refused naming both versions. Implement format version 2, the upgrade in one transaction, and the `batches` table. Verify: the tests pass, and every run-store test passes.
- [x] 2.3 First failing tests: `feedgap runs` counts a `budget` run and cached calls; `--by persona --by runner` groups runs, with `none` for no persona; `--batch B1 --persona hurried/v1` selects only those runs; `--by merchant` and `--by batch` work. Implement the outcome, the counts, the four group fields and the four filters. Verify: the tests pass, with no other run-report test changed.

## 3. Personas

- [x] 3.1 Write `src/feedgap/personas/careful/v1.md`, `hurried/v1.md` and `text_first/v1.md`, each starting `prompt: <id>`, as described in design decision 6. First failing tests: every shipped persona loads by ID with the prompt loader's folder argument, its file starts with its ID line, and its text is non-empty and shorter than 800 characters (no test counts the shipped personas); `picky/v1` fails naming every persona that exists; a persona folder `bargain/v1.md` added in a test folder is found and listed with no code change. Verify: the tests pass, and the files are inside the built wheel.
- [x] 3.2 First failing tests, with the scripted model: a run with `hurried/v1` sends a system message that is the shopper prompt, the heading "Your shopping style" and the persona text, and records the persona ID and its fingerprint; a run without a persona sends the prompt alone; both are given the same five tools and step limit; two persona texts differing by one word give different fingerprints. Implement the persona in `run_shopper`. Verify: the tests pass.
- [x] 3.3 First failing tests, with Typer's test runner: `feedgap shop --persona careful/v1` prints the persona in its header and records it; `--persona picky/v1` exits non-zero naming every persona that exists, with no model call; a test persona folder `bargain/v1.md` is accepted by `--persona` with no code change. The run span and every log line of a run carry the persona, the runner and the merchant, and leave the persona out when there is none. Implement the option and the telemetry fields. Verify: the tests pass, and `README.md` gains a short "Personas" section (how to add one: a new folder, nothing else) whose commands that need no model run as written.

## 4. The model gateway

- [x] 4.1 First failing tests: with no settings, the run cap is $0.02, the batch cap $0.50, the rate limits 30 requests and 8000 tokens a minute, 3 retries, a 60-second longest wait, and the cache on at `data/cache/responses.sqlite`; each setting replaces its default from the environment or `.env`; a negative budget, a rate of 0 and `FEEDGAP_CACHE=maybe` each fail, all problems named together. Implement `gateway/settings.py`, document the settings in `.env.example`, and git-ignore `data/cache/`. Verify: the tests pass.
- [x] 4.2 First failing tests: a run's calls go through the gateway, which returns the reply with its cost, 1 attempt, 0 wait and not cached; the client is built with no retries of its own. Implement `Gateway.call(model, messages, context)`, the `CallContext`, and the loop's use of it; set `max_retries=0` in `models/clients.py`. Verify: the tests pass, and every existing agent and shop test passes unchanged.
- [x] 4.3 Check the installed Groq SDK's exception classes for the status code and the `retry-after` header, and record them in design decision 2. First failing tests, with a fake model raising fake errors, a fake sleep and a fixed random source: two 429s then a reply give 3 attempts and growing waits, each at least `retry-after`; a 400 is not retried; a 503 past the retry limit ends the run `error` naming the attempts; a `retry-after` of 3600 raises `RateLimited` at once, naming 3600. Implement `gateway/retry.py`. Verify: the tests pass, and no test sleeps for real.
- [x] 4.4 First failing tests, with a fake clock: at 2 requests a minute, three calls at once go 2 then 1 a minute after the first; at 1000 tokens a minute with 900 used, the next call waits until enough tokens are older than a minute; the wait is recorded on the step; four threads calling at once never pass the limit. Implement `gateway/rate_limit.py`. Verify: the tests pass.
- [x] 4.5 First failing tests: the same model, messages, tools and repeat called twice reach the fake model once, and the second step is cached with cost 0, 0 attempts and the first reply's tokens; another repeat number misses; `FEEDGAP_CACHE=off` calls twice; the cache survives reopening the file. Check langchain-core's current message-to-dict functions first. Implement `gateway/cache.py`. Verify: the tests pass.
- [x] 4.6 First failing tests: with a run cap of $0.001 and a first call costing $0.0008, the second call isn't made and the run ends `budget` with one step; the estimate is one token per three characters plus the output cap at the model's prices; an unpriced model has no cap and the header says "cost unknown, uncapped"; `feedgap shop` exits 0 on `budget`. Implement `gateway/budget.py` and the `budget` outcome. Verify: the tests pass.
- [x] 4.7 First failing tests: a retried call writes `model_call_retried`, a wait writes `rate_limit_waited`, a cache hit writes `cache_hit`, and a budget stop writes `budget_reached`; model call spans carry cached, attempts and wait; a budget stop makes no model call span. Implement the telemetry. Verify: the tests pass, with the in-memory span exporter.

## 5. The swarm

- [x] 5.1 First failing tests: the default plan is 18 cells (3 personas × 6 core missions × 1 repeat × agent); `--missions slim-quiet-dishwasher --repeats 2 --runner both` is 12; `--missions all` is 90; an unknown persona or mission fails naming it; with a test persona folder of four personas, the default plan is 24 cells, with no code change. The dry run prints the cell count, the most calls (cells × step limit), the estimate (the mean cost of stored runs on the model, or the run cap per cell labelled as an upper bound), the caps and the rate limits, saves nothing, and creates no model. Implement `swarm/plan.py` and `feedgap swarm --dry-run`. Verify: the tests pass. (`--runner workflow` is accepted in the plan here and fails with "not available yet" until group 6.)
- [x] 5.2 First failing tests, with a scripted model per cell: 4 cells on 2 workers save 4 runs with the batch ID and their cells, print 4 progress lines, and end the batch `done` with the sum of their costs; each run has its own `FeedView`; only the main thread writes to the store. Implement `swarm/runner.py` with a thread pool. Verify: the tests pass, 10 times in a row.
- [x] 5.3 First failing tests: with a batch cap of $0.05, a run cap of $0.02 and runs costing $0.015, the batch never passes $0.05 and ends `budget`, with the remaining cells unrun; a batch on an unpriced model is refused unless `--allow-unpriced` is given. Implement the reservation. Verify: the tests pass.
- [x] 5.4 First failing tests: a call raising `RateLimited` on the fifth call ends the batch `rate_limited`, saves the finished runs but not the failed one, and prints `feedgap swarm resume <batch-id>`; an interrupt ends it `stopped` after the running cells finish. Implement the stop handling. Verify: the tests pass.
- [x] 5.5 First failing tests: a batch of 6 cells stopped after 4 resumes only the 2 missing cells and ends `done` with 6 runs; resuming a complete batch says so and creates no model; another model or feed is refused naming both; an unknown batch ID fails naming it. Implement `feedgap swarm resume`. Verify: the tests pass.
- [x] 5.6 First failing tests: the summary prints the status, the cell count, the runs saved, the outcomes and the total cost, and the command exits 0 for `done`, `budget` and `rate_limited` and 1 when a run ended `error`; the log has `batch_started`, one `cell_finished` per run and `batch_finished`. Implement the summary and the batch events. Verify: the tests pass, and `README.md` gains a "Run a swarm" section (dry run, caps, resume, free-tier limits) whose dry-run command runs as written.
- [x] 5.7 First failing tests: on a feed of dishwashers only, the default plan is 6 cells and the dry run says it skipped 4 missions with no refrigerator or washing machine products; `--missions all` keeps the 10 dishwasher missions; `--missions narrow-fridge-freezer` fails naming the mission and `refrigerator`, with no model built; a plan with no mission left fails. Implement the feed filter in `swarm/plan.py`. Verify: the tests pass.
- [x] 5.8 First failing tests, with the scripted model: each of a run's model calls begins with all of the previous call's messages, unchanged; two runs of different missions with the same persona, in different batches and repeats, send the same system message and tool schemas; `feedgap runs` shows a provider cache share of 25% for steps with 4000 input tokens and 1000 cache reads, and `none` with no input tokens known; the batch summary shows the share. Implement the share in `runs/summary.py`, `runs/report.py` and `swarm/report.py`, and record design decision 15. Verify: the tests pass.

## 6. The workflow shopper

- [x] 6.1 Add `langgraph` with `uv add langgraph` (approved for this stage). Check its current documentation for `StateGraph`, `add_node`, `add_edge`, `add_conditional_edges`, `START`, `END`, `compile` and `invoke`, and record what it says in design decision 8. Verify: `uv sync --locked` succeeds and a three-node example graph from the docs runs in a test.
- [ ] 6.2 Write `src/feedgap/prompts/workflow/v1.md` with a `## Plan` and a `## Decide` section. First failing tests: it loads with its ID and both sections; the `make_plan` tool's schema has the category, a list of filters in the `Filter` shape and the words; a plan with an unknown field is an error result. Verify: the tests pass.
- [ ] 6.3 First failing tests, with a scripted model: a plan of width at most 45 cm and "slim quiet", then a pick of a candidate, gives 2 model calls, the searches and reads recorded under the plan step, and outcome `picked`; filters matching nothing take the candidates from text search; at most 5 candidates are read, filter matches first; a persona's text is appended to both system messages; the record has runner `workflow` and prompt `workflow/v1`. Implement `shop/workflow.py` as a `StateGraph` calling the gateway. Verify: the tests pass.
- [ ] 6.4 First failing tests: a first pick of `DW-999` then a candidate gives 3 model calls and `picked`; two rejected picks end `step_limit`; a budget stop in the decide step ends `budget`. Implement the check node and its conditional edge. Verify: the tests pass.
- [ ] 6.5 First failing tests: `feedgap shop --runner workflow` records a workflow run and prints its steps; `feedgap swarm --runner both` plans and runs both runners; `feedgap runs --by runner` counts each; the workflow run's spans and log lines match the agent's shape. Wire the runner into both commands. Verify: the tests pass, and `README.md` explains `--runner`.

## 7. The loss classifier

- [ ] 7.1 First failing tests, on a small prepared catalog and answer key: a pick of a truly 44 cm dishwasher for width at most 45 cm is `right_pick`; a pick of a 60 cm one is `wrong_pick`; `no_pick` with a relevant product is `missed`; `no_pick` with none relevant is `right_no_pick`; an `error` run is `not_judged`. Make `truth.py` take a `Mission`, and implement the verdict in `losses/classify.py`. Verify: the tests pass, and the retrieval numbers are unchanged.
- [ ] 7.2 First failing tests: a relevant product whose width is only in the description is `data_loss`; one whose feed width is wrong and contradicted in the text is `conflict`, and `conflict` wins over `data_loss` on a product with both; a fully described relevant product is `fair_loss` when another relevant product was picked and `shopper_miss` when none was; an irrelevant product is `genuine_misfit`, picked or not; a relevant pick is `won`. Implement the classes. Verify: the tests pass.
- [ ] 7.3 First failing tests, with Typer's test runner: `feedgap losses --batch <id> --by persona` prints each persona's verdicts and classes, then the products losing most to `data_loss` and `conflict` with their hidden fields and kinds, and exits 0; runs on another feed are left out and counted; a missing answer key exits non-zero naming the file and `feedgap data generate`; no model is created. Implement the command and `losses/report.py`, and add the loss summary to the swarm's batch summary. Verify: the tests pass, and `README.md` gains a "Why products lose" section.

## 8. Close the stage

- [ ] 8.1 With the human's go-ahead, and the model and caps stated first: run `feedgap swarm --dry-run`, then a live batch of 3 personas × 6 core missions × 2 repeats × both runners (72 cells, at most $0.50, about 400K tokens), resuming across days when the free tier's daily limit stops it. Then `feedgap losses --batch <id> --by persona` and `--by runner`, and `feedgap runs --batch <id> --by persona --by outcome`. Keep the outputs for the stage doc. Verify: the batch ends `done` (or `budget`, reported as such), and the outputs are saved in the scratchpad.
- [ ] 8.2 Write `docs/stages/05-swarm.md`. Cover:
  - what the stage adds, and why the problem needs personas, repeats, a workflow, a gateway, budgets, resume and loss classes;
  - the production mapping, as a table and a Mermaid diagram;
  - how each gateway piece works (retry policy, sliding-window limits, cache key, budget estimate), with the free-tier numbers;
  - the workflow graph as a Mermaid diagram, and how its record matches the agent's;
  - the loss classes, with an example of each from the batch;
  - the results from 8.1: outcomes and loss classes by persona and runner, cost, cache hits, retries and waits, estimate against reported tokens, and what they say about hidden facts;
  - how to run it, what was left out, and one exercise (for example, add a persona and compare its losses).

  Verify: the steps that need no chat model run as written.
- [ ] 8.3 Add draft entries to `docs/decisions.md` for this stage's decisions, each with the alternatives considered:
  - a gateway module, not a service;
  - retries that read the provider's error;
  - the sliding-window limiter;
  - the cache keyed by repeat;
  - budget caps with a pre-call estimate and batch reservation;
  - personas as prompt files;
  - one missions file;
  - the LangGraph workflow;
  - the swarm on threads with a main-thread writer;
  - the loss classes, with `shopper_miss`;
  - store version 2 with an in-place upgrade;
  - the call context and `merchant_id`;
  - the production mapping.

  Verify: every decision in design.md has an entry.
- [ ] 8.4 Run `uv run ruff format`, `uv run ruff check`, `uv run pyright`, `uv run pytest` and `openspec validate stage-05-swarm --strict`, then summarise the stage and suggest the tag `stage-05`. Verify: all checks pass.

## Workflow follow-up

- The persona files and `workflow/v1` are new prompts, so task 8.1's batch is the proposed eval run.
  It runs only with the human's approval, with the model and caps stated first.
- The v1 against v2 shopper prompt eval from stage 4 is still open; a batch with `--prompt shopper/v1`
  can answer it later.
- The human reviews and pushes at each checkpoint, and checks that CI is green.
- Archive the change once stage 5 is reviewed, before the `stage-05` tag is created.
