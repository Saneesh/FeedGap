# swarm Specification

## Purpose

Runs many shoppers at once (personas × missions × repeats × runners) as one batch within a budget,
saves every run and the batch, and lets a stopped batch be finished later.

## Requirements

### Requirement: Batch plan
`feedgap swarm` SHALL plan one cell per persona, mission, repeat and runner, from `--personas`
(default every persona folder), `--missions` (`core` by default, `all`, or a comma-separated list of IDs),
`--repeats N` (default 1) and `--runner agent|workflow|both` (default `agent`). An unknown persona or
mission SHALL fail before any model call, naming it.

#### Scenario: Default plan
- **WHEN** `feedgap swarm --dry-run` runs with no other options on the three shipped personas
- **THEN** it plans 18 cells: 3 personas × 6 core missions × 1 repeat × the agent runner

#### Scenario: Both runners, two repeats
- **WHEN** it runs with `--missions slim-quiet-dishwasher --repeats 2 --runner both --dry-run`
- **THEN** it plans 12 cells: 3 personas × 1 mission × 2 repeats × 2 runners

### Requirement: Missions follow the feed
The plan SHALL keep only missions whose category has products in the feed. With `core` or `all`, a
mission of a category the feed lacks SHALL be skipped and the skip printed. A mission named in a list
whose category the feed lacks SHALL fail before any model call, naming it and the category. A plan
left with no mission SHALL fail before any model call.

#### Scenario: A feed with one category
- **WHEN** `feedgap swarm --dry-run` runs on a feed of dishwashers only, with the three shipped
  personas
- **THEN** it plans 6 cells (3 personas × the 2 core dishwasher missions) and says it skipped 4
  missions because the feed has no refrigerator or washing machine products

#### Scenario: A named mission of a missing category
- **WHEN** `--missions narrow-fridge-freezer` is given on a feed of dishwashers only
- **THEN** the command fails before any model call, naming `narrow-fridge-freezer` and `refrigerator`

### Requirement: Dry run
`feedgap swarm --dry-run` SHALL print the cell count, the most model calls the batch could make, an
estimated cost, the run and batch caps, and the configured rate limits, then exit 0 without any model
call and without saving a batch. The estimate SHALL use the mean cost of stored runs on the same
model when there are any, and say so; otherwise the run cap per cell, labelled as an upper bound.

#### Scenario: Estimate from stored runs
- **WHEN** the store holds runs on the same model with a mean cost of $0.0012
- **THEN** the dry run for 18 cells estimates $0.0216 and says the estimate comes from stored runs

#### Scenario: No stored runs
- **WHEN** the store holds no runs on the model
- **THEN** the estimate is 18 × the run cap, labelled as an upper bound

### Requirement: Parallel runs
The swarm SHALL run cells in parallel on `--workers N` threads (default 4), sharing one gateway, so
the rate limits hold for the whole batch. Each finished run SHALL be saved at once, and a progress
line printed with its cell, outcome and cost.

#### Scenario: Four cells on two workers
- **WHEN** a batch of 4 cells runs with scripted models on 2 workers
- **THEN** all 4 runs are saved with the batch ID and their cells, and 4 progress lines are printed

### Requirement: Batch budget cap
The swarm SHALL start a cell only while the batch's cost so far, plus the run cap of every run still
going, plus this run's cap, stays within `FEEDGAP_BATCH_BUDGET` (US dollars, default 0.50). When the
next cell can't start, the batch SHALL stop with status `budget` after the running cells finish.

#### Scenario: Batch stopped by its cap
- **WHEN** the batch cap is $0.05, the run cap $0.02, and each run costs $0.015
- **THEN** the batch never passes $0.05, stops with status `budget`, and leaves the remaining cells
  unrun

### Requirement: Batch record
The run store SHALL keep each batch: its ID, when it started, its plan (personas, missions, repeats,
runners, prompt, model, feed fingerprint), its caps, its status (`running`, `done`, `budget`, `rate_limited` or
`stopped`) and its cost. A run of a batch SHALL record the batch ID and its cell.

#### Scenario: Finished batch
- **WHEN** every cell of a batch is saved
- **THEN** the batch's status is `done` and its cost is the sum of its runs' costs

### Requirement: A daily rate limit stops the batch
When a call fails because the provider asks to wait longer than the gateway waits, the swarm SHALL
start no new cell, save the runs already finished, and end the batch with status `rate_limited`,
printing the wait and the resume command. The run whose call failed SHALL NOT be saved, so resume
runs it again.

#### Scenario: Daily limit mid-batch
- **WHEN** the fifth call of a batch fails with `retry-after` 3600 seconds
- **THEN** the batch ends `rate_limited`, the finished runs are saved, the failed run is not, and the
  output says `feedgap swarm resume <batch-id>`

### Requirement: Resume
`feedgap swarm resume BATCH` SHALL run only the batch's cells that have no saved run, with the batch's
stored plan and prompt, and add them to the same batch. Resuming a batch whose cells all have runs
SHALL say so and make no model call. An unknown batch ID SHALL fail, naming it.

#### Scenario: Resume after a stop
- **WHEN** a batch of 6 cells stopped after 4 were saved, and it is resumed
- **THEN** only the 2 missing cells run, the batch has 6 runs, and its status becomes `done`

#### Scenario: Nothing left to run
- **WHEN** a batch with all its runs saved is resumed
- **THEN** the command says the batch is complete and makes no model call

#### Scenario: Another model or feed
- **WHEN** a batch is resumed with a persona model or a feed that differs from the batch's
- **THEN** the command fails before any model call, naming the batch's model or feed and the current
  one

### Requirement: Batch summary
After a batch, the swarm SHALL print its status, cell count, runs saved, outcomes, total cost, the
share of input tokens the provider read from its prompt cache, and the loss summary for its runs, and exit 0 for `done`, `budget` and `rate_limited`, and 1 when any run
ended `error`.

#### Scenario: Summary of a finished batch
- **WHEN** a batch of 4 scripted runs finishes with 3 `picked` and 1 `no_pick`
- **THEN** the summary shows status `done`, 4 runs, those outcomes, the total cost, the provider
  cache share and the loss classes, and the command exits 0
