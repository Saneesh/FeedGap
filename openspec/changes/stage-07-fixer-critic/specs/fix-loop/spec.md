# Spec Delta

## Purpose

Runs each fix job through the Fixer, the evidence check and the Critic, with at most two rounds,
and writes every outcome with its evidence and trail to a proposals file that the merchant's
approval step reads.

## ADDED Requirements

### Requirement: Rounds
Each job SHALL run at most 2 rounds. A round is a Fixer call, the evidence check and, when the check
passes, a Critic call. When the check fails or the Critic rejects in round 1, round 2's Fixer call
SHALL include that round's claim and every reason it was refused.

#### Scenario: A second round after a reject
- **WHEN** the Critic rejects round 1's claim, saying the quote gives the depth
- **THEN** round 2's Fixer call includes the claim and that reason

#### Scenario: No third round
- **WHEN** round 2's claim also fails the evidence check
- **THEN** the job ends with no further call

### Requirement: Outcomes
Each job SHALL end with exactly one outcome:
- `proposed`: a claim passed the evidence check and the Critic accepted it;
- `not_found`: the Fixer answered not found;
- `rejected`: round 2 ended with a failed check or a reject;
- `error`: a call failed, or a budget cap stopped the job.

#### Scenario: Accepted in round 1
- **WHEN** round 1's claim passes the check and the Critic accepts it
- **THEN** the job ends `proposed` after 2 calls

#### Scenario: Not found
- **WHEN** the Fixer answers not found in round 1
- **THEN** the job ends `not_found` after 1 call, with no Critic call

### Requirement: The proposals file
Each finished job SHALL be appended to the proposals file as one JSON object per line. The object
SHALL hold the product ID, merchant ID, field, gap kind and outcome. A `proposed` job SHALL also
hold the value, unit, source and quote. Every round SHALL be listed with its calls.

#### Scenario: A proposed job's line
- **WHEN** a job ends `proposed`
- **THEN** its line holds the value, unit, source and quote, and its rounds

### Requirement: Each call in the trail
Each call in a round SHALL record its role (`fixer` or `critic`), prompt ID, model, input, output and
reasoning tokens, cost, latency, whether it came from the cache, and its answer. A round SHALL also
record the evidence check's result.

#### Scenario: Slicing by prompt and model
- **WHEN** a run's proposals file is read
- **THEN** each call's cost and tokens can be summed by role, prompt ID and model

### Requirement: Resume
A fix run SHALL skip every job already in the proposals file, matched by merchant, product and field,
and SHALL print how many it skipped. A line that can't be read SHALL stop the run, naming its line
number.

#### Scenario: An interrupted run
- **WHEN** a run stopped after 10 of 32 jobs and is started again with the same file
- **THEN** it skips 10 jobs and runs the other 22

### Requirement: Budgets
Each job SHALL be a run for the gateway's budget, kept within `FEEDGAP_RUN_BUDGET`. A job SHALL
start only when the fix run's cost so far plus `FEEDGAP_RUN_BUDGET` is within
`FEEDGAP_BATCH_BUDGET`, so the whole run stays within it. Otherwise no further job SHALL start, and
the command SHALL say the cap was reached and exit non-zero. With an unpriced model, neither cap
applies.

#### Scenario: The run's cap is reached
- **WHEN** the run has spent $0.49, the job cap is $0.02 and the run cap is $0.50
- **THEN** no further job starts, and the message names `FEEDGAP_BATCH_BUDGET`

### Requirement: The fix command
`feedgap fix <feed>` SHALL make the jobs, run them, write the proposals file (default
`data/fixes/proposals.jsonl`, or `--out`) and print a count of each outcome and the total cost.
`--limit N` SHALL run only the first N jobs not yet done.

#### Scenario: A small run
- **WHEN** `feedgap fix data/generated/feed.jsonl --limit 3` runs
- **THEN** 3 jobs are written and the summary counts their outcomes and cost

### Requirement: Dry run
`feedgap fix --dry-run` SHALL print the jobs it would run, the most calls they could make and an
estimate of their cost, and SHALL make no model call and write no file.

#### Scenario: Dry run on the default catalog
- **WHEN** `feedgap fix data/generated/feed.jsonl --dry-run` runs
- **THEN** it lists 32 jobs and at most 128 calls, and makes no model call

### Requirement: Checking against the answer key
With `--answer-key`, the summary SHALL compare each job with the answer key's problem for that
product and field, and count:
- right: proposed, with the true value in the pack's unit;
- wrong: proposed, with a different value or for a value the text doesn't state;
- missed: not found or rejected, while the text states the value;
- right not found: not found or rejected, while the text doesn't state it.

A job with no problem in the answer key SHALL be counted as unkeyed.

#### Scenario: A hallucination
- **WHEN** a job whose value is only in the spec image ends `proposed`
- **THEN** it counts as wrong, and the summary lists it

### Requirement: A report from the file
`feedgap fix --report <file>` SHALL read a proposals file and print the count of each outcome, and
the calls, tokens and cost grouped by role, by prompt ID and by gap kind. It SHALL make no model
call.

#### Scenario: Cost by role
- **WHEN** a file holds 3 jobs with 2 Fixer calls and 1 Critic call each
- **THEN** the report shows 6 Fixer calls and 3 Critic calls, each with its total cost

### Requirement: A daily limit stops the run
When the gateway stops a call on a daily rate limit, the job SHALL NOT be written, no later job
SHALL start, and the command SHALL print how to resume it.

#### Scenario: Stopped by the daily limit
- **WHEN** the provider asks to wait longer than `FEEDGAP_GATEWAY_MAX_WAIT` during job 12
- **THEN** 11 jobs are in the file, and the message gives the same command to run again
