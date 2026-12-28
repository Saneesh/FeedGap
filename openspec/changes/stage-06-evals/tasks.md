# Tasks

Stop for review at three checkpoints:

1. After group 3: the clean feed, the reasoning effort from setting to record, and run store version
   3 with its report.
2. After group 6: scores, the quality bar, the sweep with elimination and its dry run, the evals
   report and `evals choose`, all tried on fake runs, with no model call.
3. After group 8: recordings, replay and the CI gate, the live baseline and sweep, the chosen setup,
   and the stage docs.

Live runs (group 8) start only after stage 5's batch has finished, since both share the free tier's
100 requests a day. Each live run needs the human's approval, with the model and caps stated first.

Every file written in this stage explains itself for a reader new to Python, and each new idea (the
Wilson interval, replay by cache key) states its purpose where it is first used. No unit test calls a
chat model, sleeps for real, or opens a network connection.

## 1. The clean feed and the eval set

- [x] 1.1 First failing tests, with Typer's test runner: `feedgap data generate --clean --out DIR`
  writes a feed, an answer key with 0 problems and the images, and prints "0 planted problems"; two
  runs with `--seed 7` give byte-identical feeds; the default folder is `data/generated/clean/`.
  Implement the option on top of `generate_clean_catalog`. Verify: the tests pass, and every
  synthetic-catalog test passes unchanged.
- [x] 1.2 First failing tests: the eval set with no options on the default clean feed has 3 personas
  × 6 core missions × 1 repeat = 18 cells; a test mission whose requirements no clean product meets
  fails the build naming it; on the clean feed every core mission has at least one relevant product
  under stage 4's truth. Implement the eval set in `src/feedgap/evals/setups.py`. Verify: the tests
  pass.

## 2. Reasoning effort

- [x] 2.1 First failing tests: with no settings the reasoning effort is unset and `FEEDGAP_RATE_RPD`
  is 100; `FEEDGAP_REASONING_EFFORT=low` is read; `max` fails naming `low`, `medium` and `high`;
  `FEEDGAP_RATE_RPD=0` fails; `feedgap config check` shows "provider default" and "100 requests a
  day, for estimates only". Implement both settings and document them in `.env.example`. Verify: the
  tests pass.
- [x] 2.2 Check the installed `langchain-groq` `ChatGroq.reasoning_effort` field and Groq's current
  reasoning docs, and note the date in design decision 6. First failing tests: with effort `low` on
  `groq:openai/gpt-oss-20b`, the built client has `reasoning_effort="low"`; with no effort it has
  none; effort `low` on a model the capabilities file doesn't list fails naming the model and that it
  accepts no effort; every model in the capabilities file is in the price file. Write
  `src/feedgap/models/data/capabilities.json` and implement the check in `models/clients.py`.
  Verify: the tests pass, and the file is in the built wheel.
- [x] 2.3 First failing tests: the same messages at effort `low` and `high` give different cache keys;
  no effort is hashed as `null`, so its key differs from any set effort. Add the effort to the call settings the gateway hashes. Verify: the tests pass, and every
  gateway test passes.
- [x] 2.4 First failing tests, with the scripted model and Typer's test runner: `feedgap shop MISSION
  --effort low` builds its model with effort `low`, shows it in the header, and records effort `low`
  and max steps 8; a workflow run with effort `low` sends it on both calls and records max steps 3;
  the run span carries both. Implement the option, the record fields and the span attributes.
  Verify: the tests pass, and no other shop test changes.

## 3. Run store version 3 and the report

- [x] 3.1 First failing tests: a version 2 store (built in the test with stage 5's schema, a batch and
  two runs) opens as version 3 with a `runs.sqlite.v2.bak` copy, every run and the batch load
  unchanged with no effort or max steps, and the batch still resumes; a version 1 store opens as
  version 3; a run with effort `high` and max steps 4 round-trips; a version 4 store is refused
  naming both versions. Implement format version 3 and the upgrade in one transaction. Verify: the
  tests pass, and every run-store test passes.
- [x] 3.2 First failing tests: `feedgap runs --by effort` groups runs as `effort=low`, `effort=high`
  and `effort=default`; `--by max_steps` shows `unknown` for older runs; `--effort low --max-steps 4`
  selects only those. Implement the group fields and the filters. Verify: the tests pass, and
  `README.md` mentions `--effort` under the shop section.

## 4. Scores and the quality bar

- [x] 4.1 First failing tests: an agent with effort low and 4 steps is `agent/low/4`; a workflow with no
  effort is `workflow/default/3`, whatever max steps it is given; the default grid is 9 setups (6
  agent, 3 workflow). Implement setups and the grid in `evals/setups.py`. Verify: the tests pass.
- [x] 4.2 First failing tests, on prepared runs: `right_pick` and `right_no_pick` pass, `wrong_pick`,
  `missed` and `not_judged` fail, and `not_judged` is counted; 3 passes in 4 runs costing $0.004 give
  pass rate 0.75, a Wilson interval of about 0.30 to 0.95, and $0.00133 per completed mission; no
  passes give cost "none"; a cached run counts at its original cost; scores are also given per
  persona; median calls and the median and p95 latency are computed. Implement `evals/scores.py`.
  Verify: the tests pass, with the interval checked against a hand-worked value.
- [x] 4.3 First failing tests: a bar file with ID `bar/v1`, a minimum of 0.9 and a reason loads; 17 of
  18 clears it and 16 of 18 doesn't; a file with no ID and a minimum of 1.5 fails naming both; a
  missing file is reported as "no bar set". Implement `evals/bar.py`, with no shipped bar file yet.
  Verify: the tests pass.

## 5. The sweep

- [x] 5.1 First failing tests: a plan with runners agent and workflow, efforts low and high, and max
  steps 4 and 8 has 4 agent and 2 workflow setups per persona, mission and repeat; a cell carries its
  effort and max steps, and its label shows them; a stage 5 plan mapping with no efforts or max steps
  reads as `default` and 8, and its cells are unchanged. Extend `Plan` and `Cell`. Verify: the tests
  pass, and every swarm test passes.
- [x] 5.2 First failing tests: the dry run estimates requests from the store's average calls per run
  for each runner and max steps, falling back to the step limit; 540 requests at 100 a day print
  "about 6 days at 100 requests a day"; the dry run makes no model call. Implement the estimate.
  Verify: the tests pass, and `feedgap swarm --dry-run` shows the days.
- [x] 5.3 First failing tests: with the store showing the workflow cheaper per run than the agent, the
  workflow setups' cells are scheduled first; with an empty store, setups are ordered by their price
  estimate; ties keep the grid's order. Implement the order. Verify: the tests pass.
- [x] 5.4 First failing tests, with fake runs: with a 0.9 bar and 18 cells, the second failure of a
  setup skips its remaining cells, and the summary names it as eliminated with its runs so far; runs
  already in flight finish and are saved; resume skips the same cells; `--no-eliminate` runs them;
  with no bar file nothing is skipped. Implement elimination in the scheduler, judging each finished
  run with stage 5's judge against the clean answer key. Verify: the tests pass, and the test with 4
  cells on 2 workers still passes.
- [x] 5.5 First failing tests, with Typer's test runner: `feedgap evals sweep --dry-run` lists 9 setups
  and 162 cells on the clean feed; `--runners agent --efforts default --max-steps 8` gives one setup
  of 18 cells; it uses `data/generated/clean/` by default and, when that feed is missing, fails naming
  `feedgap data generate --clean`; it uses the batch caps. Implement the command. Verify: the tests pass, and `feedgap evals
  --help` lists the commands.

## 6. The evals report and the choice

- [x] 6.1 First failing tests, on a prepared batch: `feedgap evals report --batch ID` prints one line
  per setup (ID, runs, pass rate and interval, cost per completed mission, calls, latency, cleared or
  eliminated), then each persona's scores, marks `agent/default/8` as the baseline with the others'
  difference from it, and recommends the cheapest setup that clears the bar; with none clearing, it
  names the best pass rate and recommends nothing; with no bar, it says so. Implement
  `evals/report.py` and the command. Verify: the tests pass, with no model created.
- [x] 6.2 First failing tests: `feedgap evals choose --batch ID --setup workflow/low/3` writes the chosen
  setup file with the setup, scores, bar ID, batch and a 10% tolerance; an eliminated setup or one not
  in the batch is refused and nothing is written. Implement `evals/chosen.py` and the command.
  Verify: the tests pass.

## 7. Recordings, replay and the gate

- [x] 7.1 First failing tests: a recording round-trips a reply's content, tool calls and token usage;
  the file is sorted by key, one JSON object per line; a reply holding a string shaped like a Groq key
  is refused naming the call, and nothing is written. Implement `evals/recording.py`. Verify: the
  tests pass.
- [x] 7.2 First failing tests: in replay mode a recorded call returns its reply with 1 attempt, 0 wait
  and the cost of its tokens at today's prices; an unrecorded call raises `Unrecorded` and ends the
  run `error`; the bound model is never invoked; no limiter wait or retry happens; no API key is read.
  Implement replay in the gateway. Verify: the tests pass, and every gateway test passes.
- [x] 7.3 First failing tests: `feedgap evals record` with a filled test cache writes the recordings
  and prints the count, with no live call; a call missing from the cache stops it, naming the run
  and call, and leaves the old file unchanged; `--allow-live` is accepted only with a confirmation
  line naming the model and caps. Implement the command. Verify: the tests pass.
- [x] 7.4 First failing tests, with a prepared chosen setup, bar and recordings:
  - **Pass:** the gate exits 0 and prints the scores next to the chosen ones.
  - **Pass rate below the bar:** a patched judge that counts two picks as wrong fails it, naming the
    rate, the bar and the runs.
  - **Cost up:** a price file raised 20% fails it on cost.
  - **Out-of-date recordings:** a changed prompt fails it, saying the recordings are out of date.
  - **No chosen setup:** it prints "no setup chosen yet" and exits 0.
  - **No recordings:** a chosen setup with no recordings fails, naming the file.
  - **Annotations:** with `GITHUB_ACTIONS=true`, failures also print `::error::` lines.
  - **No key:** no API key is needed.

  Implement `evals/gate.py` and the command. Verify: the tests pass.
- [x] 7.5 Add the gate step to `.github/workflows/ci.yml` after `pytest`, with no key in its
  environment. Add a "Quality bar and the CI gate" section to `README.md`: what the gate catches and
  what it can't, and how to re-record. Verify: `uv run feedgap evals gate` exits 0 locally with no
  chosen setup yet, and every check passes.

## 8. Live runs and close the stage

- [x] 8.1 After stage 5's batch is done, and with the human's go-ahead and the model and caps stated
  first, run the baseline:
  - generate the clean feed;
  - run `feedgap evals sweep --runners agent --efforts default --max-steps 8 --dry-run`, then the
    same live, which is about 85 requests;
  - run `feedgap evals report --batch <id>`.

  Keep the output. Verify: the batch ends `done`, resuming the next day if needed.
- [x] 8.2 First failing tests: an HTTP 400 with the error code `output_parse_failed` is retried once
  and the call records 2 attempts; a second one on the same call ends it after 2 attempts, even with
  retries to spare; a 400 with any other code is still not retried. Then the gateway's retry check.
  The baseline is not run again. Verify: the retry tests and the existing gateway tests pass.
- [x] 8.3 The human writes `src/feedgap/evals/data/quality_bar.json` (`bar/v1`) from the baseline.
  Commit it as given. Verify: `feedgap evals report --batch <baseline>` shows the bar and whether the
  baseline clears it.
- [ ] 8.4 With the human's go-ahead, and the model, caps and dry-run days stated first, run the default
  sweep, resuming across days. The grid doesn't include the baseline (see design.md, "The flow"),
  so its report shows no baseline lines. Verify: the batch ends `done`, and the outputs of `feedgap evals report` and `feedgap runs --batch <id> --by effort --by max_steps` are
  saved in the scratchpad.
- [ ] 8.5 Show the human the report's recommendation. Once they name the setup, run `feedgap evals
  choose`, then `feedgap evals record`, which takes the replies from the cache with no live call, then
  `feedgap evals gate`. Commit `chosen_setup.json` and `recordings.jsonl`. Verify: the gate exits 0,
  and the recordings hold no key-shaped value.
- [ ] 8.6 Write `docs/stages/06-evals.md`. Cover:
  - why the shopper needs a clean feed, a bar, a sweep and a gate;
  - the flow as a Mermaid diagram;
  - how scores, the Wilson interval, cost per completed mission and elimination work;
  - the baseline and the sweep results as a table per setup and per persona, with quota used, days,
    eliminated setups and what effort and max steps changed;
  - the chosen setup and why;
  - what the gate catches and what it can't, with the production mapping;
  - how to run it, what was left out, and one exercise (for example, add max steps 6 to the grid and
    resume).

  Verify: the steps that need no chat model run as written.
- [ ] 8.7 Add draft entries to `docs/decisions.md` for each design decision, each with the alternatives
  considered. Verify: every decision in design.md has an entry.
- [ ] 8.8 Run `uv run ruff format`, `uv run ruff check`, `uv run pyright`, `uv run pytest`, `uv run
  feedgap evals gate` and `openspec validate stage-06-evals --strict`, then summarise the stage and
  suggest the tag `stage-06`. Verify: all checks pass.

## Workflow follow-up

- Stage 5 is archived before this change is archived, since this change's deltas build on its
  `swarm`, `model-gateway` and `run-store` requirements.
- The human reviews and pushes at each checkpoint, and checks that CI is green, the gate included.
- Making the chosen setup the default for `feedgap shop` and `feedgap swarm` is a `.env` change for the
  human, not part of this change.
- Archive the change once stage 6 is reviewed, before the `stage-06` tag is created.
