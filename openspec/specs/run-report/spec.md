# run-report Specification

## Purpose

Answers questions across many stored runs (how many, how they ended, what they used, what they cost,
how slow their model calls were), sliced by what changed between them, and shows any one run again.

## Requirements

### Requirement: Run totals
`feedgap runs` SHALL print, for the stored runs it selects: the number of runs; how many ended
`picked`, `no_pick`, `step_limit` and `error`; the mean steps per run; the total input, output,
reasoning and cache-read tokens; the total cost and how many runs had no cost; and the median, 95th
percentile and slowest model call duration. It reads only the store and calls no model.

#### Scenario: Totals over three runs
- **WHEN** the store holds two picked runs and one error run
- **THEN** the report shows 3 runs, 2 `picked`, 1 `error`, and token and cost totals equal to the sums
  of their steps

#### Scenario: Empty store
- **WHEN** no runs are stored, or none match the filters
- **THEN** the report says no runs match and exits 0

### Requirement: Grouping
`feedgap runs --by FIELD` SHALL print the totals once per group, for the fields `prompt`, `provider`,
`model`, `mission`, `outcome` and `day` (UTC date), and SHALL accept `--by` twice for two-level
groups.

#### Scenario: Cost by prompt version
- **WHEN** the store holds runs with prompts `shopper/v1` and `shopper/v2` and the report runs with
  `--by prompt`
- **THEN** it prints one row per prompt ID, each with that prompt's run count and total cost

### Requirement: Filters
The report SHALL select runs with `--since` (a number of days, such as `28d`, or a UTC date),
`--outcome`, `--provider`, `--model`, `--prompt`, `--mission`, `--min-reasoning-tokens N` (runs whose
reasoning tokens total at least N) and `--min-call-seconds S` (runs with a model call of at least S
seconds). Filters combine with "and".

#### Scenario: Error runs for one provider
- **WHEN** the report runs with `--outcome error --provider groq --by prompt`
- **THEN** only error runs on Groq are counted, grouped by prompt ID

#### Scenario: Long reasoning and a slow call
- **WHEN** the report runs with `--since 28d --min-reasoning-tokens 10000 --min-call-seconds 120`
- **THEN** it counts only runs started in the last 28 days that used at least 10,000 reasoning tokens
  and had a model call of at least 120 seconds

### Requirement: Prompt fingerprint warning
When the selected runs include one prompt ID recorded with more than one prompt fingerprint, the
report SHALL warn, naming the prompt ID, because its text changed without a new version.

#### Scenario: A prompt edited in place
- **WHEN** two stored runs record `shopper/v1` with different prompt fingerprints
- **THEN** the report warns that `shopper/v1` has two different texts

### Requirement: Show one run
`feedgap runs show RUN_ID` SHALL print a stored run as `feedgap shop` printed it, plus its trace ID,
prompt and tool fingerprints, code version and price file version. An unknown run ID SHALL exit
non-zero, naming it.

#### Scenario: Show a stored run
- **WHEN** `feedgap runs show` is given the ID of a stored picked run
- **THEN** it prints each step, the pick, the run's cost and its trace ID, and exits 0
