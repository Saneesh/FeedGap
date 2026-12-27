# run-report Specification

## Purpose

Answers questions across many stored runs (how many, how they ended, what they used, what they cost,
how slow their model calls were), sliced by what changed between them, and shows any one run again.

## Requirements

### Requirement: Run totals
`feedgap runs` SHALL print, for the stored runs it selects: the number of runs; how many ended
`picked`, `no_pick`, `step_limit`, `budget` and `error`; the mean steps per run; the total input,
output, reasoning and cache-read tokens; how many model calls came from the cache; the total cost and
how many runs had no cost; and the median, 95th percentile and slowest model call duration. It reads
only the store and calls no model.

#### Scenario: Totals over three runs
- **WHEN** the store holds two picked runs and one error run
- **THEN** the report shows 3 runs, 2 `picked`, 1 `error`, and token and cost totals equal to the sums
  of their steps

#### Scenario: Empty store
- **WHEN** no runs are stored, or none match the filters
- **THEN** the report says no runs match and exits 0

#### Scenario: Budget runs and cached calls counted
- **WHEN** the store holds one run that ended `budget` and one run with 2 cached model calls
- **THEN** the report shows 1 `budget` run and 2 cached calls

### Requirement: Grouping
`feedgap runs --by FIELD` SHALL print the totals once per group, for the fields `prompt`, `provider`,
`model`, `mission`, `outcome`, `day` (UTC date), `persona`, `runner`, `batch` and `merchant`, and
SHALL accept `--by` twice for two-level groups. Runs with no persona or batch SHALL be grouped under
`none`.

#### Scenario: Cost by prompt version
- **WHEN** the store holds runs with prompts `shopper/v1` and `shopper/v2` and the report runs with
  `--by prompt`
- **THEN** it prints one row per prompt ID, each with that prompt's run count and total cost

#### Scenario: Outcomes by persona and runner
- **WHEN** the store holds runs of two personas on both runners and the report runs with
  `--by persona --by runner`
- **THEN** it prints one row per persona and runner pair, with its run count and outcomes

### Requirement: Filters
The report SHALL select runs with `--since` (a number of days, such as `28d`, or a UTC date),
`--outcome`, `--provider`, `--model`, `--prompt`, `--mission`, `--persona`, `--runner`, `--batch`,
`--merchant`, `--min-reasoning-tokens N` (runs whose reasoning tokens total at least N) and
`--min-call-seconds S` (runs with a model call of at least S seconds). Filters combine with "and".

#### Scenario: Error runs for one provider
- **WHEN** the report runs with `--outcome error --provider groq --by prompt`
- **THEN** only error runs on Groq are counted, grouped by prompt ID

#### Scenario: Long reasoning and a slow call
- **WHEN** the report runs with `--since 28d --min-reasoning-tokens 10000 --min-call-seconds 120`
- **THEN** it counts only runs started in the last 28 days that used at least 10,000 reasoning tokens
  and had a model call of at least 120 seconds

#### Scenario: One batch, one persona
- **WHEN** the report runs with `--batch B1 --persona hurried/v1`
- **THEN** it counts only that batch's runs with that persona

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

### Requirement: Provider cache share
`feedgap runs` SHALL print, next to the token totals, the share of input tokens the provider read from
its prompt cache, as a percentage, or `none` when no input tokens are known.

#### Scenario: A quarter of the input cached
- **WHEN** the selected runs' steps have 4000 input tokens, 1000 of them cache reads
- **THEN** the report shows the provider cache share as 25%
