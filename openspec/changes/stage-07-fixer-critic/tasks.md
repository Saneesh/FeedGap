# Tasks

Stop for review at three checkpoints:

1. After group 2: fix jobs, the evidence check, both prompts and the Fixer's and the Critic's
   messages and answers, all pure code with no model call.
2. After group 4: the loop, traces, the proposals file with resume, and `feedgap fix` with its dry
   run, answer-key comparison and report, all tried with fake models.
3. After group 5: the live runs, the stage doc and the decisions.

Live runs (group 5) go before the stage 6 sweep has finished, by the human's choice (2026-12-28).
Both share the free tier's 100 requests a day, so the sweep isn't resumed on a day the fix runs use.
Each live run needs the human's approval, with the model and caps stated first.

Every file written in this stage explains itself for a reader new to Python, and each new idea (the
evidence check, the Critic's independence, the graph's rounds) states its purpose where it is first
used. No unit test calls a chat model, sleeps for real, or opens a network connection. No file in
`shop/`, `swarm/` or the gateway's call path changes while the sweep is running, except to widen the
runner labels (task 3.3).

## 1. Fix jobs and the evidence check

- [x] 1.1 First failing tests: on the default generated catalog, the jobs are one per planted
  `missing_text`, `missing_image`, `missing_nowhere` and `wrong_unit` problem (32), and none comes
  from a conflict. A product with no gaps has no job, an `invalid_unit` gap makes a job, and the
  order is product ID, then pack field order. Implement `src/feedgap/fix/jobs.py` on top of
  `scan_feed_gaps`. Verify: the tests pass.
- [x] 1.2 First failing tests: a quote is found in its source after lowercasing and collapsing
  whitespace (`w600 ×  d650mm` matches `W600 × D650mm`); a quote that isn't there fails, naming the
  source; a bullets quote must sit within one bullet; an unknown source fails. Implement the quote
  rule in `src/feedgap/fix/evidence.py`. Verify: the tests pass.
- [x] 1.3 First failing tests: the number rule. `600` matches `600.0` and `W600`, `60` doesn't match
  `600` or `W600`, and `86` matches `86 cm`. Implement it. Verify: the tests pass.
- [x] 1.4 First failing tests: the unit and range rule. `kg` for a width fails, saying it isn't a
  length; `mm` converts to the pack's `cm`; a value outside the range fails, naming the range.
  Implement it with `packs/units`. Verify: the tests pass.
- [x] 1.5 First failing tests: the other-field rule. A width claim quoting `Height: 85 cm` fails,
  naming height; a width claim quoting `W600×D650mm` passes; an unlabelled `86 cm` passes this rule.
  Implement it with `find_values`. Verify: the tests pass.
- [x] 1.6 First failing tests: the check's result. All reasons are listed in rule order; not found
  passes with nothing checked; the same input twice gives equal results. Implement `check_claim`.
  Verify: the tests pass, and pyright is clean on `fix/`.

## 2. Prompts, the Fixer and the Critic, without a model

- [x] 2.1 First failing tests: `fixer/v1` and `critic/v1` load through the prompt loader, each with
  its ID on the first line. `fixer/v1` says to answer not found rather than guess and to quote
  exactly; `critic/v1` says to judge only the quote and the text. Write both prompt files. Verify:
  the tests pass, and every prompt-files test passes unchanged.
- [x] 2.2 First failing tests: the Fixer's messages show the field's name, kind and unit and the
  product's ID, category, title, bullets and description. They don't show other attribute values,
  the gap's detail or any answer-key value (a test plants a distinctive true value and searches
  every message). Round 2's messages add round 1's tool call and a tool result with every reason.
  Implement the messages in `src/feedgap/fix/fixer.py`. Verify: the tests pass.
- [x] 2.3 First failing tests: the `submit_answer` tool's schema. A found answer needs a value,
  unit, source and quote; a not found answer needs a reason. A scripted reply with missing or
  ill-typed arguments becomes a failed check whose reason is pydantic's message; a reply with no
  tool call becomes the same. Implement the answer parsing. Verify: the tests pass.
- [x] 2.4 First failing tests: the Critic's messages hold the field, the claim and the product's
  text, and none of the Fixer's reasoning (a test puts a marker in the Fixer's reply text and
  searches the Critic's messages). `submit_verdict` parses accept and reject with a reason; an
  unreadable verdict is a reject saying it couldn't be read. Implement `src/feedgap/fix/critic.py`.
  Verify: the tests pass.
- [x] 2.5 Checks: ruff format, ruff check, pyright, pytest. **Stop for review (checkpoint 1).**

## 3. The loop

- [x] 3.1 First failing tests, with scripted fake models: accepted in round 1 → `proposed` after 2
  calls; not found in round 1 → `not_found` after 1 call; check fails in round 1, then round 2 is
  accepted → `proposed` after 3 calls, with round 2's messages holding the reason; the Critic
  rejects twice → `rejected` after 4 calls; not found in round 2 → `not_found`. Implement the
  `StateGraph` in `src/feedgap/fix/loop.py`. Verify: the tests pass, with no third round in any
  test.
- [x] 3.2 First failing tests: a call that raises ends the job `error`, naming the error; a run
  budget that would be passed ends it `error` naming `FEEDGAP_RUN_BUDGET`, before the call. Implement
  the error paths. Verify: the tests pass.
- [x] 3.3 First failing tests: a job's calls share one run ID with runners `fixer` and `critic` and
  the feed's merchant; the Fixer uses the `fixer` role's model and the Critic the `critic` role's;
  neither client sends a reasoning effort when `FEEDGAP_REASONING_EFFORT=high` is set. Implement
  it, widening the runner label where it is checked or documented. Update the model-gateway spec
  delta first if the change reaches further. Verify: the tests pass, and every gateway, shopper and
  swarm test passes unchanged.
- [x] 3.4 First failing tests, with an in-memory span exporter: one CHAIN span per job with the
  product, field, gap kind, merchant and outcome; one LLM span per call, with role, round and prompt
  ID, in order; the trace ID is on the job's result. Implement the spans. Verify: the tests pass,
  and the tracing tests pass unchanged.

## 4. The proposals file and `feedgap fix`

- [x] 4.1 First failing tests: a finished job is appended as one line with `format_version: 1`,
  the job, outcome, trace and run IDs, the evidence when proposed, and every round's calls with
  role, prompt ID, model, tokens, cost, latency and cached. Reading the file back gives the done
  jobs. An unreadable line stops with its line number. Implement `src/feedgap/fix/proposals.py`.
  Verify: the tests pass.
- [x] 4.2 First failing tests, with Typer's runner and a fake gateway: `feedgap fix FEED` writes
  the file (default `data/fixes/proposals.jsonl`, or `--out`) and prints each outcome's count and
  the total cost. `--limit 3` runs 3 jobs. A second run skips the done jobs and says how many. A
  feed with two merchants is refused before any call. Implement `src/feedgap/fix/command.py` and
  the CLI entry. Verify: the tests pass.
- [x] 4.3 First failing tests: a daily rate limit during job 12 leaves 11 jobs in the file, starts
  no later job and prints the command to run again; a job whose full cap would take the run past
  `FEEDGAP_BATCH_BUDGET` doesn't start, nor does any later job, and the message names the setting.
  Implement both stops. Verify: the tests pass.
- [x] 4.4 First failing tests: `--dry-run` on the default catalog lists 32 jobs and at most 128
  calls, estimates the cost and the free-tier days, makes no model call and writes no file.
  Implement it. Verify: the tests pass.
- [x] 4.5 First failing tests: with `--answer-key`, the summary counts right, wrong, missed, right
  not found and unkeyed. A proposal for a `missing_image` problem counts as wrong and is listed; a
  correct value in `mm` for a `cm` field counts as right. Implement it in
  `src/feedgap/fix/report.py`. Verify: the tests pass.
- [x] 4.6 First failing tests: `feedgap fix --report FILE` prints the outcome counts, and the calls,
  tokens and cost by role, by prompt ID and by gap kind, with no model call. Implement it. Verify:
  the tests pass.
- [x] 4.7 Try it with no model: run `feedgap fix data/generated/feed.jsonl --dry-run` and save its
  output in the scratchpad. Run ruff format, ruff check, pyright and pytest. **Stop for review
  (checkpoint 2).**

## 5. Live runs and docs

- [x] 5.1 On a day the stage 6 sweep isn't resumed, and with the human's approval (model and caps
  stated): run `feedgap fix data/generated/feed.jsonl --limit 3 --answer-key
  data/generated/answer_key.json`. Verify: 3 jobs in the file, a trace per job, and the summary's
  counts. Report any `tool_use_failed` and propose, without making, a change for it.
- [x] 5.2 With the human's approval: run all 32 jobs with `--answer-key`, resuming across days if
  the daily limit stops it. Verify: every job is in the file, and the summary and the `--report`
  output are saved in the scratchpad. Report the wrong proposals one by one, without changing the
  prompts.
- [x] 5.3 Write `docs/stages/07-fixer-critic.md`: what the stage adds and why the problem needs
  each piece, the flow (Mermaid), the evidence rules, the live results, the production mapping, Try
  it, Left out on purpose, and an exercise.
- [ ] 5.4 Add a "Stage 7: Fixer and Critic" section to `docs/decisions.md`, one entry for each
  design decision, with the alternatives considered.
- [ ] 5.5 Run ruff format, ruff check, pyright, pytest and `openspec validate stage-07-fixer-critic
  --strict`. Summarise the stage and suggest the git tag `stage-07`; the human creates it.
  **Stop for review (checkpoint 3).**

## Workflow follow-up

- Archive stage 6 before archiving this change.
- Archive this change after the human has reviewed and tagged it.
