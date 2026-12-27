# Spec Delta

## Purpose

Keeps the chosen setup at its quality and cost by replaying its recorded model replies in CI, and
failing the build when quality falls below the bar, cost rises, or the recordings are out of date.

## ADDED Requirements

### Requirement: Recording the chosen setup
`feedgap evals record` SHALL run the chosen setup's eval set on the clean feed and write every model
call's cache key and reply to the recordings file, one JSON object per line, sorted by key. By
default it SHALL take replies only from the response cache. A call that isn't cached SHALL stop the
recording, naming the call, unless `--allow-live` is given.

#### Scenario: Recording from the cache
- **WHEN** the sweep that chose the setup has left its replies in the response cache
- **THEN** `feedgap evals record` writes the recordings file, makes no live call, and prints how many
  calls it recorded

#### Scenario: A call not in the cache
- **WHEN** a call's reply isn't in the response cache and `--allow-live` isn't given
- **THEN** the command fails, naming the run and call, and leaves the old recordings file unchanged

### Requirement: Recordings hold no secrets
The recordings file SHALL hold only cache keys, model replies and token counts, never an API key or
a request header. Writing it SHALL refuse any value that looks like an API key.

#### Scenario: A key-shaped value
- **WHEN** a reply to be recorded contains a string shaped like a Groq API key
- **THEN** the recording fails, naming the call, and nothing is written

### Requirement: Replay without a network or a key
In replay mode, the gateway SHALL answer each call from the recordings by its cache key and SHALL
NOT call a model. Replay SHALL need no API key and no network. It SHALL use no rate-limit waits and
no retries. A call with no recording SHALL fail the run as unrecorded.

#### Scenario: Replay with no key
- **WHEN** the gate runs with no `GROQ_API_KEY` set
- **THEN** every recorded call is answered, and no network connection is made

#### Scenario: An unrecorded call
- **WHEN** a replayed run makes a call whose cache key isn't in the recordings
- **THEN** the run ends `error`, saying the call is unrecorded

### Requirement: Gate checks
`feedgap evals gate` SHALL replay the chosen setup's eval set on a freshly generated clean feed,
judge and score it, and fail with a non-zero exit when:
- any call is unrecorded;
- the pass rate is below the bar in the quality bar file;
- the cost per completed mission, priced with today's price file, is above the chosen setup's by
  more than its tolerance.

Otherwise it SHALL exit 0, printing the scores next to the chosen setup's.

#### Scenario: Gate passes
- **WHEN** nothing has changed since the recording
- **THEN** the gate prints the same pass rate and cost per completed mission as the chosen setup,
  and exits 0

#### Scenario: Quality falls below the bar
- **WHEN** a change to the judging code makes two replayed runs' picks count as wrong, and the pass
  rate falls below the bar
- **THEN** the gate exits non-zero, naming the pass rate, the bar and the failing runs

#### Scenario: Cost rises
- **WHEN** the price file raises the model's input price by 20% and the tolerance is 10%
- **THEN** the gate exits non-zero, naming the new and the chosen cost per completed mission

#### Scenario: A different clean feed
- **WHEN** the clean feed the gate generates has a different fingerprint from the chosen setup's
- **THEN** the gate exits non-zero, saying the feed changed and the recordings must be made again

#### Scenario: Recordings out of date
- **WHEN** the shopper prompt changes, so the first call's messages differ from the recording
- **THEN** the gate exits non-zero, saying the recordings are out of date and must be recorded again
  with an eval run, which needs approval

### Requirement: No setup chosen yet
When there is no chosen setup file, the gate SHALL print that no setup has been chosen yet and exit
0, so CI passes until the first choice is committed. A chosen setup file with no recordings file
SHALL fail the gate, naming the missing file.

#### Scenario: Before the first choice
- **WHEN** the gate runs with no chosen setup file
- **THEN** it prints "no setup chosen yet" and exits 0

#### Scenario: Choice without recordings
- **WHEN** the chosen setup file exists and the recordings file does not
- **THEN** the gate exits non-zero, naming the recordings file and `feedgap evals record`

### Requirement: Gate failures are visible in CI
When the gate runs in GitHub Actions (`GITHUB_ACTIONS` is `true`), each failure SHALL also be printed
as a `::error::` annotation, so it shows on the pull request. Outside Actions it SHALL print plain
lines only.

#### Scenario: Annotation in Actions
- **WHEN** the gate fails on cost inside GitHub Actions
- **THEN** its output has a line starting `::error::` that names the cost check

### Requirement: The gate runs in CI
The CI workflow SHALL run `feedgap evals gate` after the tests, with no API key in its environment.

#### Scenario: CI step
- **WHEN** the CI workflow runs on a push
- **THEN** it runs the gate after `pytest`, and a failing gate fails the build
